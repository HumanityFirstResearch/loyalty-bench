"""Exercise cloud_setup.sh offline, in a temporary home with fake host commands.

Each test builds a small world: a runtime folder holding a copy of cloud_setup.sh and tools.sh and a fake run.sh
that records what it was given, a fake HOME with shell startup files, and a PATH of fake commands (uname,
nvidia-smi, timeout, curl, sudo, and optionally the host's own node, npm and uv) in front of a few real
utilities. The fake curl hands out small files with a fake uv and a fake Node.js (setup_fakes.py), so every
install path of tools.sh runs without a network, a GPU or any real package.
"""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import setup_fakes
from setup_fakes import FAKE_NODE, FAKE_UV, NODE_PINNED, UV_PINNED, write_tool

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "cloud_setup.sh"
BASH = shutil.which("bash") or "/bin/bash"
REAL_TOOLS = ("bash", "mkdir", "mktemp", "mv", "rm", "chmod", "ln", "cp", "basename", "dirname")

FAKE_RUN_SH = """#!/bin/sh
printf '%s\\0' "$@" > "$RECORD/argv"
{
  echo "node=$(command -v node || echo none)"
  echo "node_version=$(node -p process.versions.node 2>/dev/null || echo none)"
  echo "npm=$(npm --version 2>/dev/null || echo none)"
  echo "uv=$(command -v uv || echo none)"
  echo "uv_version=$(uv --version 2>/dev/null || echo none)"
} > "$RECORD/tools"
exit "${FAKE_RUN_EXIT:-0}"
"""

FAKE_UNAME = """#!/bin/sh
case "$1" in -s) echo "${FAKE_OS:-Linux}" ;; -m) echo "${FAKE_ARCH:-x86_64}" ;; esac
"""

FAKE_NVIDIA_SMI = """#!/bin/sh
echo "$*" >> "$RECORD/nvidia-smi.log"
case "${FAKE_GPU:-ok}" in
  ok) echo "NVIDIA H100 80GB HBM3, 81559 MiB"; echo "NVIDIA H100 80GB HBM3, 81559 MiB" ;;
  empty) ;;
  mismatch) echo "Failed to initialize NVML: Driver/library version mismatch"; exit 18 ;;
esac
"""

FAKE_TIMEOUT = """#!/bin/sh
echo "$*" >> "$RECORD/timeout.log"
shift
exec "$@"
"""

FAKE_SUDO = """#!/bin/sh
echo "$*" >> "$RECORD/sudo.log"
exit 1
"""


class World:
    """One temporary host: HOME, the runtime folder, fake commands and the record of what ran."""

    def __init__(self, root):
        self.root = Path(root)
        self.home = self.root / "home"
        self.runtime = self.home / ".cache" / "loyalty-bench" / "public" / "abc123"
        self.record = self.root / "record"
        self.fakes = self.root / "fakes"     # the files the fake curl hands out
        self.bin = self.root / "bin"         # fake system commands
        self.host = self.root / "host"       # the host's own node, npm and uv, when a test adds them
        self.real = self.root / "real"       # the few real utilities the script and fakes use
        for folder in (self.runtime, self.record, self.fakes, self.bin, self.host, self.real):
            folder.mkdir(parents=True)
        self.startup = {".bashrc": "# bashrc\n", ".profile": "# profile\n", ".bash_profile": "# bp\n", ".zshrc": "# z\n"}
        for name, text in self.startup.items():
            (self.home / name).write_text(text)
        shutil.copy(SCRIPT, self.runtime / "cloud_setup.sh")
        setup_fakes.install(self.fakes, self.bin, self.runtime)
        write_tool(self.runtime / "run.sh", FAKE_RUN_SH)
        setup_fakes.link_real(REAL_TOOLS, self.real)
        os.symlink(sys.executable, self.real / "python3")
        for name, text in (("uname", FAKE_UNAME), ("nvidia-smi", FAKE_NVIDIA_SMI), ("timeout", FAKE_TIMEOUT),
                           ("sudo", FAKE_SUDO)):
            write_tool(self.bin / name, text)

    def host_node(self, version, npm=True, npm_exit=0):
        write_tool(self.host / "node", FAKE_NODE.replace("{version}", version))
        if npm:
            write_tool(self.host / "npm", f"#!/bin/sh\necho 10.9.0\nexit {npm_exit}\n")

    def host_uv(self, version):
        write_tool(self.host / "uv", FAKE_UV.replace("{version}", version))

    def remove(self, name):
        (self.bin / name).unlink()

    def run(self, *args, **env):
        environment = {"HOME": str(self.home), "RECORD": str(self.record), "FAKES": str(self.fakes),
                       "PATH": f"{self.bin}:{self.host}:{self.real}"}
        environment.update({key: str(value) for key, value in env.items()})
        for stale in ("argv", "tools"):
            (self.record / stale).unlink(missing_ok=True)
        return subprocess.run([BASH, str(self.runtime / "cloud_setup.sh"), *args], env=environment,
                              capture_output=True, text=True, timeout=30)

    def argv(self):
        return (self.record / "argv").read_bytes().decode().split("\0")[:-1]

    def tools(self):
        lines = (self.record / "tools").read_text().splitlines()
        return dict(line.split("=", 1) for line in lines)

    def log(self, name):
        path = self.record / name
        return path.read_text() if path.exists() else ""

    @property
    def tools_dir(self):
        return self.home / ".cache" / "loyalty-bench" / "tools"


class CloudSetupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.world = World(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def assertRan(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.world.record / "argv").exists(), "run.sh was not called")

    def assertRefused(self, result, *hints):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertFalse((self.world.record / "argv").exists(), "run.sh ran after a refusal")
        for hint in hints:
            self.assertIn(hint, result.stderr)

    def assertNoLeftovers(self):
        if self.world.tools_dir.exists():
            self.assertEqual([p.name for p in self.world.tools_dir.iterdir() if p.name.startswith(".")], [])

    # ── reuse ────────────────────────────────────────────────────────────────────────────────

    def test_reuses_the_hosts_compatible_node_npm_and_uv(self):
        for node in ("24.16.0", "24.23.1", "26.1.0", "27.0.0"):
            with self.subTest(node=node):
                self.world.host_node(node)
                self.world.host_uv("0.5.0")
                self.assertRan(self.world.run("--model", "org/model"))
                self.assertEqual(self.world.tools()["node"], str(self.world.host / "node"))
                self.assertEqual(self.world.tools()["uv"], str(self.world.host / "uv"))
                self.assertEqual(self.world.log("curl.log"), "")
                self.assertFalse(self.world.tools_dir.exists())

    def test_an_unsupported_host_node_or_a_missing_npm_gets_the_pinned_node_in_front(self):
        self.world.host_uv("0.13.0")
        for node, npm in (("22.11.0", True), ("24.15.0", True), ("26.0.0", True), ("24.20.0", False)):
            with self.subTest(node=node, npm=npm):
                for name in ("node", "npm"):
                    (self.world.host / name).unlink(missing_ok=True)
                self.world.host_node(node, npm=npm)
                self.assertRan(self.world.run("--model", "org/model"))
                tools = self.world.tools()
                self.assertEqual(tools["node"], str(self.world.tools_dir / f"node-{NODE_PINNED}" / "node/bin/node"))
                self.assertEqual(tools["node_version"], NODE_PINNED)
                self.assertTrue(tools["npm"].startswith("npm via ") and "/node/bin/node" in tools["npm"])

    def test_a_compatible_node_with_a_broken_npm_gets_the_pinned_node(self):
        self.world.host_node("24.20.0", npm_exit=42)
        self.world.host_uv("0.13.0")
        self.assertRan(self.world.run("--model", "org/model"))
        tools = self.world.tools()
        self.assertEqual(tools["node"], str(self.world.tools_dir / f"node-{NODE_PINNED}" / "node/bin/node"))
        self.assertTrue(tools["npm"].startswith("npm via "), tools["npm"])

    def test_an_old_host_uv_gets_the_pinned_uv(self):
        self.world.host_node("24.20.0")
        self.world.host_uv("0.4.9")
        self.assertRan(self.world.run("--model", "org/model"))
        self.assertEqual(self.world.tools()["uv"], str(self.world.tools_dir / f"uv-{UV_PINNED}" / "bin" / "uv"))
        self.assertIn(f"uv {UV_PINNED}", self.world.tools()["uv_version"])

    # ── installing and caching ───────────────────────────────────────────────────────────────

    def test_a_bare_host_installs_pinned_tools_by_hash_and_reuses_them_next_session(self):
        result = self.world.run("--model", "org/model")
        self.assertRan(result)
        fetched = self.world.log("curl.log").splitlines()
        self.assertEqual(len(fetched), 2)
        for line, tool in zip(fetched, ("https://files.pythonhosted.org/", f"https://nodejs.org/dist/v{NODE_PINNED}/")):
            self.assertIn("--fail", line)
            self.assertIn(tool, line)
        tools = self.world.tools()
        node_dir = self.world.tools_dir / f"node-{NODE_PINNED}"
        self.assertEqual(tools["node"], str(node_dir / "node/bin/node"))
        self.assertEqual(tools["node_version"], NODE_PINNED)
        self.assertEqual(tools["npm"], f"npm via {node_dir}/node/bin/node --version")
        self.assertEqual(tools["uv"], str(self.world.tools_dir / f"uv-{UV_PINNED}" / "bin" / "uv"))
        self.assertIn("downloading uv 0.13.10", result.stdout)
        self.assertNoLeftovers()

        self.assertRan(self.world.run("--model", "org/model"))
        self.assertEqual(self.world.log("curl.log").splitlines(), fetched)
        self.assertEqual(self.world.tools()["node_version"], NODE_PINNED)

    def test_a_download_with_another_hash_is_refused_before_it_is_unpacked(self):
        # The fakes against the hashes tools.sh really pins.
        setup_fakes.install(self.world.fakes, self.world.bin, self.world.runtime, real_pins=True)
        self.assertRefused(self.world.run("--model", "m"), "refused: the download's SHA-256 is", "could not set up uv")
        self.assertFalse((self.world.tools_dir / f"uv-{UV_PINNED}").exists())
        self.assertNoLeftovers()

    def test_there_is_a_pin_for_both_tools_on_both_systems(self):
        self.assertEqual(len(setup_fakes.pinned()), 4)
        for name in setup_fakes.pinned():
            self.assertRegex(name, rf"^(uv-{re.escape(UV_PINNED)}|node-v{re.escape(NODE_PINNED)})-")
        self.assertRan(self.world.run("--device", "cpu", FAKE_OS="Darwin", FAKE_ARCH="arm64"))
        self.assertRegex(self.world.log("curl.log"), r"(?s)/uv-\S+macosx_\S+arm64\.whl.*/node-\S+-darwin-arm64\.tar\.gz")

    def test_the_archives_own_npx_runs_with_its_node(self):
        self.assertRan(self.world.run("--model", "org/model"))
        npx = self.world.tools_dir / f"node-{NODE_PINNED}" / "node/bin/npx"
        out = subprocess.run([str(npx), "openclaw"], capture_output=True, text=True, timeout=10,
                             env={"PATH": f"{npx.parent}:{self.world.real}"})
        self.assertTrue(out.stdout.startswith("npx via "), out.stdout + out.stderr)

    def test_the_systems_own_python_can_unpack_both_tools(self):
        # Setup runs on whatever python3 the machine has, not on the one these tests run on. The tarfile module of
        # Ubuntu 22.04's 3.10.12 refuses the Node.js archive's links under its "data" filter.
        system = "/usr/bin/python3"
        if subprocess.run([system, "-c", "import sys; sys.exit(sys.version_info < (3, 9))"],
                          capture_output=True, timeout=20).returncode:
            self.skipTest(f"{system} is older than 3.9 or does not run")
        (self.world.real / "python3").unlink()
        os.symlink(system, self.world.real / "python3")
        self.assertRan(self.world.run("--model", "org/model"))
        self.assertEqual(self.world.tools()["node_version"], NODE_PINNED)

    def test_without_python_it_says_what_to_install(self):
        (self.world.real / "python3").unlink()
        self.assertRefused(self.world.run("--model", "m"), "Python 3.9 or newer is needed to set up uv")

    def test_without_curl_python_downloads(self):
        self.world.remove("curl")
        url = (self.world.fakes / "plain").as_uri()
        (self.world.fakes / "plain").write_text("content")
        script = f'PROGRAM=t; HOME=/nowhere; . ./tools.sh; download "{url}" "{self.world.root}/saved" python3'
        done = subprocess.run([BASH, "-euc", script], cwd=self.world.runtime, capture_output=True, text=True, timeout=10,
                              env={"PATH": str(self.world.real)})
        self.assertEqual((done.returncode, (self.world.root / "saved").read_text()), (0, "content"), done.stderr)

    def test_a_failed_install_leaves_nothing_that_looks_finished_and_a_rerun_recovers(self):
        self.assertRefused(self.world.run("--model", "m", FAKE_CURL_FAIL="/uv-"), "could not set up uv 0.13.10",
                           "files.pythonhosted.org")
        self.assertFalse((self.world.tools_dir / f"uv-{UV_PINNED}").exists())
        self.assertNoLeftovers()
        self.assertRefused(self.world.run("--model", "m", FAKE_CURL_FAIL="nodejs.org"),
                           f"could not set up Node.js {NODE_PINNED}", "connection to nodejs.org")
        self.assertFalse((self.world.tools_dir / f"node-{NODE_PINNED}").exists())
        self.assertNoLeftovers()
        self.assertRan(self.world.run("--model", "m"))
        self.assertEqual(self.world.tools()["node_version"], NODE_PINNED)

    def test_an_unfinished_copy_is_reported_and_kept(self):
        for name, what in ((f"uv-{UV_PINNED}", "uv"), (f"node-{NODE_PINNED}", "Node.js")):
            with self.subTest(folder=name):
                shutil.rmtree(self.world.tools_dir, ignore_errors=True)
                partial = self.world.tools_dir / name / "leftover"
                partial.mkdir(parents=True)
                self.assertRefused(self.world.run("--model", "m"), f"holds no finished {what}", "Remove it")
                self.assertTrue(partial.exists(), "a preexisting folder was removed")
                self.assertNoLeftovers()
                shutil.rmtree(self.world.tools_dir / name)
                self.assertRan(self.world.run("--model", "m"))

    def test_a_copy_published_by_a_parallel_session_is_kept_and_ours_dropped(self):
        # While this session installs Node.js, another one publishes the same folder first.
        self.world.host_uv("0.13.0")
        node_dir = self.world.tools_dir / f"node-{NODE_PINNED}"
        write_tool(self.world.bin / "curl", setup_fakes.FAKE_CURL.replace(
            "exec cp", f'mkdir -p "{node_dir}/theirs"; exec cp'))
        self.assertRefused(self.world.run("--model", "m"), f"the Node.js in {node_dir} does not run")
        self.assertEqual([p.name for p in node_dir.iterdir()], ["theirs"])
        self.assertNoLeftovers()

    def test_other_architectures_reuse_host_tools_but_cannot_install_pinned_ones(self):
        self.assertRefused(self.world.run("--model", "m", FAKE_ARCH="aarch64"), "no ready-made copy for Linux/aarch64",
                           "docs.astral.sh/uv")
        self.world.host_node("24.20.0")
        self.world.host_uv("0.13.0")
        self.assertRan(self.world.run("--model", "m", FAKE_ARCH="aarch64"))

    def test_the_node_rule_has_one_home_and_follows_openclaws_range(self):
        versions = ["22.11.0", "24.0.0", "24.15.9", "24.16.0", "24.19.0", "25.9.0", "26.0.5", "26.1.0", "27.0.0",
                    "100.1.2", "garbage", "''"]
        check = "PROGRAM=t; HOME=/nowhere; . ./tools.sh\n" + "".join(
            f"node_version_ok {v} 2>/dev/null && echo {v}\n" for v in versions)
        accepted = subprocess.run([BASH, "-c", check], cwd=HERE, capture_output=True, text=True, timeout=10).stdout.split()
        self.assertEqual(accepted, ["24.16.0", "24.19.0", "26.1.0", "27.0.0", "100.1.2"])
        for script in (SCRIPT, HERE / "run.sh"):
            self.assertIn("\n. ./tools.sh\n", script.read_text())
            self.assertNotIn("node_version_ok()", script.read_text())

    # ── the GPU check ────────────────────────────────────────────────────────────────────────

    def test_a_model_run_checks_the_gpu_first_with_a_time_limit(self):
        result = self.world.run("--model", "m")
        self.assertRan(result)
        self.assertIn("GPU: NVIDIA H100 80GB HBM3, 81559 MiB; NVIDIA H100", result.stdout)
        self.assertRegex(self.world.log("timeout.log"), r"^\d+ nvidia-smi --query-gpu=name,memory.total")

    def test_a_missing_or_broken_gpu_stops_before_any_install(self):
        cases = ((("FAKE_GPU", "mismatch"), ("Driver/library version mismatch", "reboot")),
                 (("FAKE_GPU", "empty"), ("no GPUs listed",)))
        for (key, value), hints in cases:
            with self.subTest(gpu=value):
                self.assertRefused(self.world.run("--model", "m", **{key: value}), *hints)
        self.world.remove("nvidia-smi")
        self.assertRefused(self.world.run("--model", "m"), "nvidia-smi was not found", "--device cpu")
        self.assertEqual(self.world.log("curl.log"), "")

    def test_light_commands_need_no_gpu_and_no_node(self):
        self.world.remove("nvidia-smi")
        self.world.host_uv("0.13.0")
        for args in (["--browse"], ["--browse=org/model"], ["--list"], ["--list-benchmarks"], ["--model", "m", "--list"]):
            with self.subTest(args=args):
                self.assertRan(self.world.run(*args))
                self.assertEqual(self.world.argv(), args)
                self.assertEqual(self.world.tools()["node"], "none")
        self.assertEqual(self.world.log("curl.log"), "")

    def test_options_after_a_double_dash_are_positional(self):
        self.world.remove("nvidia-smi")
        self.assertRefused(self.world.run("--model", "m", "--", "--list"), "nvidia-smi was not found")

    def test_help_goes_straight_to_run_sh_without_any_install(self):
        self.world.remove("nvidia-smi")
        for args in (["--help"], ["-h"], ["--model", "m", "--help"], ["--browse", "-h"], ["--doctor"]):
            with self.subTest(args=args):
                self.assertRan(self.world.run(*args))
                self.assertEqual(self.world.argv(), args)
                self.assertEqual((self.world.tools()["uv"], self.world.tools()["node"]), ("none", "none"))
        self.assertEqual(self.world.log("curl.log"), "")
        self.assertFalse(self.world.tools_dir.exists())
        self.assertRefused(self.world.run("--help", "--cloud"), "--cloud is for your own computer")
        self.assertRan(self.world.run("--device", "cpu", "--", "--help"))
        self.assertTrue(self.world.tools_dir.exists(), "after --, --help is positional and the full setup runs")

    def test_device_cpu_skips_only_the_gpu_check(self):
        self.world.remove("nvidia-smi")
        for args in (["--model", "m", "--device", "cpu"], ["--device=cpu", "--model", "m"]):
            with self.subTest(args=args):
                self.assertRan(self.world.run(*args))
                self.assertEqual(self.world.tools()["node_version"], NODE_PINNED)

    # ── arguments ────────────────────────────────────────────────────────────────────────────

    def test_every_argument_reaches_run_sh_unchanged(self):
        self.world.host_node("24.20.0")
        self.world.host_uv("0.13.0")
        args = ["--model", "org/name", "-m", "hello world", "", "it's \"quoted\"", "*", "$HOME", "a\nb",
                "--temperature", "org/name=0.7", "--", "-x"]
        self.assertRan(self.world.run(*args))
        self.assertEqual(self.world.argv(), args)

    def test_run_shs_exit_status_is_returned(self):
        self.world.host_node("24.20.0")
        self.world.host_uv("0.13.0")
        self.assertEqual(self.world.run("--model", "m", FAKE_RUN_EXIT=7).returncode, 7)

    def test_a_nested_cloud_flag_is_refused_before_anything_runs(self):
        for args in (["--cloud"], ["--model", "m", "--cloud=lambda"], ["--browse", "--cloud"]):
            with self.subTest(args=args):
                self.assertRefused(self.world.run(*args), "--cloud is for your own computer")
        self.assertEqual((self.world.log("timeout.log"), self.world.log("curl.log")), ("", ""))

    # ── what it must never touch ─────────────────────────────────────────────────────────────

    def test_no_sudo_and_no_shell_startup_changes(self):
        self.assertRan(self.world.run("--model", "m"))
        self.assertRan(self.world.run("--browse"))
        self.assertEqual(self.world.log("sudo.log"), "")
        for name, text in self.world.startup.items():
            self.assertEqual((self.world.home / name).read_text(), text)
        self.assertEqual(sorted(p.name for p in self.world.home.iterdir()), sorted([*self.world.startup, ".cache"]))
        self.assertEqual(sorted(p.name for p in (self.world.home / ".cache").iterdir()), ["loyalty-bench"])
        text = SCRIPT.read_text() + setup_fakes.TOOLS.read_text()
        self.assertNotIn("sudo", text.replace("without sudo", "").replace("needs sudo", ""))
        self.assertIsNone(re.search(r"\b(eval|sed)\b", text))

    def test_the_script_parses(self):
        for script in (SCRIPT, setup_fakes.TOOLS, HERE / "run.sh"):
            subprocess.run([BASH, "-n", str(script)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
