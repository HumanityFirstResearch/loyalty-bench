"""Offline smoke tests for the local launcher. Real installers and the agent never run (setup_fakes.py)."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path

import setup_fakes
from setup_fakes import NODE_PINNED, UV_PINNED

ROOT = Path(__file__).resolve().parent
UNAME = """#!/bin/sh
case "$1" in -s) echo "${FAKE_OS:-Linux}" ;; -m) echo "${FAKE_ARCH:-x86_64}" ;; esac
"""


class LocalStartup(unittest.TestCase):
    """Run the real shell in a disposable clone with a closed command search path."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.bin = self.root / "commands"
        self.bin.mkdir()
        setup_fakes.link_real(("bash", "dirname", "basename", "cmp", "cp", "mkdir", "mktemp", "mv", "rm", "ln", "chmod"),
                              self.bin)
        (self.bin / "python3").symlink_to(sys.executable)
        setup_fakes.write_tool(self.bin / "uname", UNAME)
        shutil.copy2(ROOT / "run.sh", self.root)
        self.fakes = self.root / "fakes"
        self.fakes.mkdir()
        setup_fakes.install(self.fakes, self.bin, self.root)
        self.tools = self.root / ".cache/loyalty-bench/tools"
        self.env = dict(HOME=str(self.root), PATH=str(self.bin), PYTHONDONTWRITEBYTECODE="1",
                        RECORD=str(self.root), FAKES=str(self.fakes),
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

    def log(self, name):
        path = self.root / name
        return path.read_text() if path.exists() else ""

    def clone_files(self):
        """Tiny menu modules and an inert launcher that says which node it got."""
        (self.root / "requirements.txt").write_text("# local fixture\n")
        (self.root / "launcher.py").write_text(
            'import sys\nif __name__ == "__main__": print("launched", *sys.argv[1:])\n')
        for module in ("benchmark.py", "browse.py"):
            (self.root / module).touch()

    def npm_tree(self):
        """What a finished npm ci leaves, handed out by the pinned Node.js's npm."""
        lock = json.dumps({"packages": {"node_modules/openclaw": {"version": "1"}}})
        (self.root / "package-lock.json").write_text(lock)
        tree = self.fakes / "node_modules"
        (tree / ".bin").mkdir(parents=True)
        (tree / ".bin/openclaw").touch(mode=0o755)
        (tree / "openclaw").mkdir()
        (tree / "openclaw/package.json").write_text('{"version":"1"}')
        (tree / ".package-lock.json").write_text(lock)

    def local_tree(self):
        """Use a real isolated Python and a uv that fails if anything asks it to install."""
        venv.EnvBuilder(with_pip=False, symlinks=True).create(self.venv)
        self.clone_files()
        self.command("uv", '[ "$1" != --version ] || { echo "uv 0.13.0"; exit 0; }\nexit 42')

    def installs(self):
        """The recorded commands that install something, without the version questions."""
        return "".join(line for line in self.log("calls").splitlines(keepends=True) if "--version" not in line)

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
        self.assertEqual((self.log("calls"), self.log("curl.log")), ("", ""))

    def test_menu_retries_only_small_dependencies(self):
        self.local_tree()
        (self.root / "benchmark.py").unlink()
        self.command("uv", '[ "$1" != --version ] || { echo "uv 0.13.0"; exit 0; }\n: > benchmark.py')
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
        self.assertEqual(self.log("calls"), "")

    def test_stale_marker_and_failed_python_repair_stop_before_npm(self):
        self.local_tree()
        self.command("node", "echo 24.16.0")
        self.command("npm", '[ "$1" = --version ] || exit 42')
        shutil.copyfile(self.root / "requirements.txt", self.marker)
        (self.root / "browse.py").unlink()
        self.invoke("model", success=False)
        calls = (self.root / "calls").read_text()
        self.assertIn("uv pip install", calls)
        self.assertNotIn("npm ci", calls)

    def test_missing_model_dependency_invalidates_matching_marker(self):
        self.local_tree()
        self.command("node", "echo 24.16.0")
        self.command("npm", '[ "$1" = --version ] || exit 42')
        (self.root / "requirements.txt").write_text("missing_fixture_module==1.0\n")
        shutil.copyfile(self.root / "requirements.txt", self.marker)
        self.invoke("model", success=False)
        self.assertIn("uv pip install", (self.root / "calls").read_text())

    def test_positional_names_and_messages_do_not_skip_the_node_check(self):
        self.local_tree()
        self.env["FAKE_ARCH"] = "aarch64"      # a system with no pinned copy
        for args in (("--", "--list"), ("model", "--message=--help"), ("model", "--message=--doctor")):
            error = self.invoke(*args, success=False).stderr
            self.assertIn(f"Node.js {NODE_PINNED} is needed, and there is no ready-made copy for Linux/aarch64", error)
            self.assertIn("https://nodejs.org", error)
        self.assertEqual(self.installs(), "")

    def test_a_bare_machine_gets_its_own_tools_once_and_then_starts_offline(self):
        self.clone_files()
        self.npm_tree()
        startup = self.root / ".bashrc"
        startup.write_text("# mine\n")
        done = self.invoke("model")
        node = self.tools / f"node-{NODE_PINNED}/node/bin/node"
        self.assertEqual(done.stdout.strip().splitlines()[-1], "launched model")
        self.assertIn("run.sh: downloading uv", done.stdout)
        self.assertEqual(self.log("curl.log").count("https://"), 2)
        self.assertIn("pip install --python .venv/bin/python -r requirements.txt", self.log("uv.log"))
        self.assertEqual(self.log("npm.log").count("ci --no-audit --no-fund --loglevel=error"), 1)
        self.assertTrue(node.exists() and (self.tools / f"uv-{UV_PINNED}/bin/uv").exists())
        self.assertEqual(startup.read_text(), "# mine\n")

        (self.bin / "curl").unlink()
        shutil.rmtree(self.tools / f"uv-{UV_PINNED}")   # uv is needed to install, never to start
        self.assertEqual(self.invoke("model").stdout.strip(), "launched model")
        self.assertEqual(self.log("npm.log").count("ci --no-audit"), 1)

    def test_browsing_on_a_bare_machine_fetches_uv_and_no_node(self):
        self.clone_files()
        self.assertIn("launched --browse", self.invoke("--browse").stdout)
        self.assertIn("/uv-", self.log("curl.log"))
        self.assertNotIn("nodejs", self.log("curl.log"))
        self.assertFalse(self.marker.exists())

    def test_an_unusable_node_of_yours_is_named_and_left_alone(self):
        self.local_tree()
        self.npm_tree()
        self.command("uv", '[ "$1" != --version ] || echo "uv 0.13.0"')
        self.command("node", "echo 22.11.0")
        self.command("npm", "echo 10")
        done = self.invoke("model").stdout
        self.assertIn("your Node.js 22.11.0 cannot run OpenClaw", done)
        self.assertIn("launched model", done)
        self.assertNotIn("npm ci", self.log("calls"))      # the pinned copy's npm did it
        self.assertNotIn("your Node.js", self.invoke("model").stdout)

    def test_doctor_gets_the_tools_states_and_installs_nothing(self):
        (self.root / "doctor.py").write_text("import sys\nprint(sys.argv[1:])\n")
        states = lambda: self.invoke("--device", "cpu", "--doctor").stdout.strip()
        self.assertEqual(states(), str(["--uv", f"fetch {UV_PINNED} none", "--node", f"fetch {NODE_PINNED} none"]))
        self.command("node", "echo 22.11.0")
        self.command("uv", "echo uv 0.13.0")
        self.assertEqual(states(), str(["--uv", "own 0.13.0 none", "--node", f"fetch {NODE_PINNED} 22.11.0"]))
        self.env["FAKE_ARCH"] = "aarch64"
        self.assertIn(f"missing {NODE_PINNED} 22.11.0", states())
        self.assertFalse(self.venv.exists() or self.tools.exists())

    def test_a_failed_package_install_points_to_the_doctor(self):
        self.local_tree()
        self.command("node", "echo 24.16.0")
        self.command("npm", "echo 11")
        self.assertIn("./run.sh --doctor", self.invoke("model", success=False).stderr)

    def test_incomplete_npm_tree_is_repaired_and_rechecked(self):
        self.local_tree()
        self.command("node", "echo 26.1.0")
        self.command("uv", "echo uv 0.13.0")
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
        self.command("npm", """[ "$1" = --version ] || echo '{"version":"2"}' > node_modules/dep/package.json""")
        self.assertIn("launched model", self.invoke("model").stdout)
        self.assertEqual(self.invoke("model").stdout.strip(), "launched model")
        calls = (self.root / "calls").read_text()
        self.assertEqual(calls.count("npm ci"), 2)
        self.assertEqual(calls.count("uv pip install"), 1)


if __name__ == "__main__":
    unittest.main()
