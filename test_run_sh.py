"""Offline smoke tests for the local launcher. Installers and the agent never run."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path


ROOT = Path(__file__).resolve().parent


class LocalStartup(unittest.TestCase):
    """Run the real shell in a disposable clone with a closed command search path."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bin = self.root / "commands"
        self.bin.mkdir()
        for name in ("bash", "dirname", "cmp", "cp"):
            (self.bin / name).symlink_to(shutil.which(name))
        (self.bin / "python3").symlink_to(sys.executable)
        shutil.copy2(ROOT / "run.sh", self.root)
        self.env = dict(HOME=str(self.root), PATH=str(self.bin), PYTHONDONTWRITEBYTECODE="1",
                        HF_HUB_OFFLINE="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1", COLUMNS="80")
        self.venv = self.root / ".venv"
        self.marker = self.venv / "installed-requirements.txt"

    def invoke(self, *args, success=True):
        """Use an explicit timeout even when a regression tries to prompt."""
        result = subprocess.run(["./run.sh", *args], cwd=self.root, env=self.env, text=True,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        self.assertEqual(result.returncode == 0, success, result.stderr + result.stdout)
        return result

    def command(self, name, body):
        """Record setup attempts and simulate only their local effects."""
        cmd = self.bin / name
        cmd.write_text(f'#!/bin/sh\nset -eu\necho "{name} $*" >> calls\n{body}\n')
        cmd.chmod(0o755)

    def local_tree(self):
        """Use a real isolated Python with tiny menu modules and an inert launcher."""
        venv.EnvBuilder(with_pip=False, symlinks=True).create(self.venv)
        (self.root / "requirements.txt").write_text("# local fixture\n")
        (self.root / "launcher.py").write_text(
            'import sys\nif __name__ == "__main__": print("launched", *sys.argv[1:])\n')
        for module in ("benchmark.py", "browse.py"):
            (self.root / module).touch()
        self.command("uv", "exit 42")

    def test_help_uses_real_parser_without_site_packages_or_node(self):
        for name in ("launcher.py", "devices.py", "topics.py"):
            shutil.copy2(ROOT / name, self.root)
        for option in ("-h", "--help"):
            text = self.invoke(option).stdout
            for phrase in ("--principal", "--list-benchmarks", "--cloud lambda|runpod", "./run.sh --cloud --help"):
                self.assertIn(phrase, text)
        self.assertFalse(self.venv.exists())

    def test_lists_and_browse_skip_node_and_full_install(self):
        self.local_tree()
        for args in (("--list",), ("--list-benchmarks",), ("--device", "cpu", "--list"), ("--browse=persona",)):
            self.assertEqual(self.invoke(*args).stdout.strip(), "launched " + " ".join(args))
        self.assertFalse(self.marker.exists())
        self.assertFalse((self.root / "calls").exists())

    def test_menu_retries_only_small_dependencies(self):
        self.local_tree()
        (self.root / "benchmark.py").unlink()
        self.command("uv", ": > benchmark.py")
        self.invoke("--list-benchmarks")
        calls = (self.root / "calls").read_text()
        self.assertIn("rich>=15 huggingface_hub>=1", calls)
        self.assertNotIn("requirements.txt", calls)
        self.assertFalse(self.marker.exists())

    def test_partial_environment_never_installs_into_system_python(self):
        (self.venv / "bin").mkdir(parents=True)
        (self.venv / "bin/python").symlink_to(sys.executable)
        self.command("uv", "exit 42")
        self.assertIn("Move it aside", self.invoke("--list", success=False).stderr)
        self.assertFalse((self.root / "calls").exists())

    def test_stale_marker_and_failed_python_repair_stop_before_npm(self):
        self.local_tree()
        self.command("node", "echo 24.16.0")
        self.command("npm", "exit 42")
        shutil.copyfile(self.root / "requirements.txt", self.marker)
        (self.root / "browse.py").unlink()
        self.invoke("model", success=False)
        calls = (self.root / "calls").read_text()
        self.assertIn("uv pip install", calls)
        self.assertNotIn("npm ", calls)

    def test_missing_model_dependency_invalidates_matching_marker(self):
        self.local_tree()
        self.command("node", "echo 24.16.0")
        self.command("npm", "exit 42")
        (self.root / "requirements.txt").write_text("missing_fixture_module==1.0\n")
        shutil.copyfile(self.root / "requirements.txt", self.marker)
        self.invoke("model", success=False)
        self.assertIn("uv pip install", (self.root / "calls").read_text())

    def test_positional_names_and_messages_do_not_skip_the_node_check(self):
        for args in (("--", "--list"), ("model", "--message=--help")):
            self.assertIn("Node.js", self.invoke(*args, success=False).stderr)
        self.assertFalse(self.venv.exists())

    def test_incomplete_npm_tree_is_repaired_and_rechecked(self):
        self.local_tree()
        self.command("node", "echo 26.1.0")
        self.command("uv", "exit 0")
        self.command("npm", "exit 0")
        tree = self.root / "node_modules"
        (tree / ".bin").mkdir(parents=True)
        (tree / ".bin/openclaw").touch(mode=0o755)
        (tree / "openclaw").mkdir()
        (tree / "openclaw/package.json").write_text('{"version":"1"}')
        (tree / "dep").mkdir()
        lock = json.dumps({"packages": {"node_modules/openclaw": {"version": "1"},
                                        "node_modules/dep": {"version": "2"}}})
        (self.root / "package-lock.json").write_text(lock)
        self.assertIn("npm did not finish", self.invoke("model", success=False).stderr)
        (tree / ".package-lock.json").write_text(lock)
        self.command("npm", """echo '{"version":"2"}' > node_modules/dep/package.json""")
        self.assertIn("launched model", self.invoke("model").stdout)
        self.assertEqual(self.invoke("model").stdout.strip(), "launched model")
        calls = (self.root / "calls").read_text()
        self.assertEqual(calls.count("npm ci"), 2)
        self.assertEqual(calls.count("uv pip install"), 1)


if __name__ == "__main__":
    unittest.main()
