"""Exercise cloud_setup.sh offline, in a temporary home with fake host commands.

Each test builds a small world: a runtime folder holding a copy of cloud_setup.sh and a fake run.sh that
records what it was given, a fake HOME with shell startup files, and a PATH of fake commands (uname,
nvidia-smi, timeout, python3 with pip, sudo, and optionally the host's own node, npm and uv) in front
of a few real utilities. The fake pip installs a fake uv, and the fake uv installs a fake Node.js
wheel, so every install path runs without a network, a GPU or any real package.
"""
import os
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / "cloud_setup.sh"
BASH = shutil.which("bash") or "/bin/bash"
REAL_TOOLS = ("bash", "mkdir", "mktemp", "rm", "rmdir", "ls", "chmod", "ln", "cp", "basename", "dirname")
UV_PINNED, NODE_PINNED = "0.13.10", "24.19.0"


def node_rule(script):
    """The node_version_ok function of a Bash script, as text."""
    match = re.search(r"^node_version_ok\(\) \{\n.*?^\}\n", script.read_text(), re.M | re.S)
    assert match, f"{script.name} has no node_version_ok function"
    return match.group(0)


# GNU mv -T for a BSD test host: like rename(2), it refuses a non-empty directory as the destination.
MV_T_STANDIN = """#!/bin/sh
[ "$1" = -T ] && shift
[ "$1" = -- ] && shift
if [ -d "$2" ] && [ -n "$(ls -A "$2")" ]; then echo "mv: cannot move '$1' to '$2': Directory not empty" >&2; exit 1; fi
[ ! -d "$2" ] || rmdir "$2"
exec /bin/mv "$1" "$2"
"""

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

# Finds the values after --target and -r, as both fake installers need them.
TARGET_AND_REQ = """target=""; req=""; prev=""
for a in "$@"; do case "$prev" in --target) target=$a ;; -r) req=$a ;; esac; prev=$a; done
"""

FAKE_PYTHON3 = """#!/bin/sh
if [ "$1 $2 $3" = "-m pip --version" ]; then
  [ -z "$FAKE_NO_PIP" ] || exit 1
  echo "pip 22.0.2"; exit 0
fi
[ "$1 $2 $3" = "-m pip install" ] || exit 3
echo "$*" >> "$RECORD/pip.log"
""" + TARGET_AND_REQ + """cp "$req" "$RECORD/pip-requirement.txt"
mkdir -p "$target/bin"
[ -z "$FAKE_PIP_FAIL" ] || { echo "ERROR: fake pip failure" >&2; exit 1; }
cp "$FAKES/uv-pinned" "$target/bin/uv"
chmod +x "$target/bin/uv"
"""

FAKE_UV = """#!/bin/sh
echo "$0 $*" >> "$RECORD/uv.log"
[ "$1" != --version ] || { echo "uv {version} (fake 2026-11-24)"; exit 0; }
""" + TARGET_AND_REQ + """cp "$req" "$RECORD/uv-requirement.txt"
mkdir -p "$target/nodejs_wheel/bin"
[ -z "$FAKE_UV_FAIL" ] || { echo "error: fake uv failure" >&2; exit 1; }
mkdir -p "$target/nodejs_wheel/lib/node_modules/npm/bin"
cp "$FAKES/node-pinned" "$target/nodejs_wheel/bin/node"
chmod +x "$target/nodejs_wheel/bin/node"
: > "$target/nodejs_wheel/lib/node_modules/npm/bin/npm-cli.js"
: > "$target/nodejs_wheel/lib/node_modules/npm/bin/npx-cli.js"
"""

FAKE_NODE = """#!/bin/sh
case "$1" in
  -p) echo "{version}" ;;
  */npm-cli.js) shift; echo "npm via $0 $*" ;;
  */npx-cli.js) shift; echo "npx via $0 $*" ;;
  *) echo "node $*" ;;
esac
"""


def write_tool(path, text):
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


class World:
    """One temporary host: HOME, the runtime folder, fake commands and the record of what ran."""

    def __init__(self, root):
        self.root = Path(root)
        self.home = self.root / "home"
        self.runtime = self.home / ".cache" / "loyalty-bench" / "public" / "abc123"
        self.record = self.root / "record"
        self.fakes = self.root / "fakes"     # installable fakes, copied by the fake installers
        self.bin = self.root / "bin"         # fake system commands
        self.host = self.root / "host"       # the host's own node, npm and uv, when a test adds them
        self.real = self.root / "real"       # the few real utilities the script and fakes use
        for folder in (self.runtime, self.record, self.fakes, self.bin, self.host, self.real):
            folder.mkdir(parents=True)
        self.startup = {".bashrc": "# bashrc\n", ".profile": "# profile\n", ".bash_profile": "# bp\n", ".zshrc": "# z\n"}
        for name, text in self.startup.items():
            (self.home / name).write_text(text)
        shutil.copy(SCRIPT, self.runtime / "cloud_setup.sh")
        write_tool(self.runtime / "run.sh", FAKE_RUN_SH)
        for name in REAL_TOOLS:
            found = shutil.which(name, path="/usr/bin:/bin")
            assert found, f"{name} is needed to run these tests"
            os.symlink(found, self.real / name)
        gnu_mv = subprocess.run(["/bin/mv", "--version"], capture_output=True).returncode == 0
        if gnu_mv:
            os.symlink("/bin/mv", self.real / "mv")
        else:
            write_tool(self.real / "mv", MV_T_STANDIN)
        for name, text in (("uname", FAKE_UNAME), ("nvidia-smi", FAKE_NVIDIA_SMI), ("timeout", FAKE_TIMEOUT),
                           ("sudo", FAKE_SUDO), ("python3", FAKE_PYTHON3)):
            write_tool(self.bin / name, text)
        write_tool(self.fakes / "uv-pinned", FAKE_UV.replace("{version}", UV_PINNED))
        write_tool(self.fakes / "node-pinned", FAKE_NODE.replace("{version}", NODE_PINNED))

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
                self.assertEqual(self.world.log("pip.log"), "")
                self.assertNotIn("--target", self.world.log("uv.log"))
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
                self.assertEqual(tools["node"], str(self.world.tools_dir / f"node-{NODE_PINNED}" / "path" / "node"))
                self.assertEqual(tools["node_version"], NODE_PINNED)
                self.assertTrue(tools["npm"].startswith("npm via ") and "nodejs_wheel/bin/node" in tools["npm"])

    def test_a_compatible_node_with_a_broken_npm_gets_the_pinned_node(self):
        self.world.host_node("24.20.0", npm_exit=42)
        self.world.host_uv("0.13.0")
        self.assertRan(self.world.run("--model", "org/model"))
        tools = self.world.tools()
        self.assertEqual(tools["node"], str(self.world.tools_dir / f"node-{NODE_PINNED}" / "path" / "node"))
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
        pip = self.world.log("pip.log")
        for flag in ("--isolated", "--no-deps", "--only-binary :all:", "--require-hashes", "--target"):
            self.assertIn(flag, pip)
        self.assertRegex(self.world.log("pip-requirement.txt"), rf"^uv=={UV_PINNED} --hash=sha256:[0-9a-f]{{64}}\n$")
        uv = self.world.log("uv.log")
        for flag in ("--no-config pip install", "--no-deps", "--only-binary :all:", "--require-hashes", "--target"):
            self.assertIn(flag, uv)
        self.assertRegex(self.world.log("uv-requirement.txt"),
                         rf"^nodejs-wheel-binaries=={NODE_PINNED} --hash=sha256:[0-9a-f]{{64}}\n$")
        tools = self.world.tools()
        node_dir = self.world.tools_dir / f"node-{NODE_PINNED}"
        self.assertEqual(tools["node"], str(node_dir / "path" / "node"))
        self.assertEqual(tools["node_version"], NODE_PINNED)
        self.assertEqual(tools["npm"], f"npm via {node_dir}/nodejs_wheel/bin/node --version")
        self.assertEqual(tools["uv"], str(self.world.tools_dir / f"uv-{UV_PINNED}" / "bin" / "uv"))
        self.assertIn("installing uv-0.13.10", result.stdout)
        self.assertNoLeftovers()

        installs = (pip, uv)
        self.assertRan(self.world.run("--model", "org/model"))
        self.assertEqual((self.world.log("pip.log"), self.world.log("uv.log").count("--target")), (installs[0], 1))
        self.assertEqual(self.world.tools()["node_version"], NODE_PINNED)

    def test_npx_launcher_reaches_the_wheels_npx(self):
        self.assertRan(self.world.run("--model", "org/model"))
        npx = self.world.tools_dir / f"node-{NODE_PINNED}" / "path" / "npx"
        out = subprocess.run([str(npx), "openclaw"], capture_output=True, text=True, timeout=10,
                             env={"PATH": str(self.world.real)})
        self.assertIn("npx-cli.js", (npx.read_text()))
        self.assertTrue(out.stdout.startswith("npx via "), out.stdout + out.stderr)

    def test_without_pip_it_says_what_to_install(self):
        self.assertRefused(self.world.run("--model", "m", FAKE_NO_PIP=1), "python3 -m pip is not available")

    def test_a_failed_install_leaves_nothing_that_looks_finished_and_a_rerun_recovers(self):
        self.assertRefused(self.world.run("--model", "m", FAKE_PIP_FAIL=1), "installing uv-0.13.10 failed", "pypi.org")
        self.assertFalse((self.world.tools_dir / f"uv-{UV_PINNED}").exists())
        self.assertNoLeftovers()
        self.assertRefused(self.world.run("--model", "m", FAKE_UV_FAIL=1), "installing node-24.19.0 failed")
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
        write_tool(self.world.host / "uv", FAKE_UV.replace("{version}", "0.13.0").replace(
            'cp "$req"', f'mkdir -p "{node_dir}/theirs"; cp "$req"'))
        self.assertRefused(self.world.run("--model", "m"), f"the Node.js in {node_dir} does not run")
        self.assertEqual([p.name for p in node_dir.iterdir()], ["theirs"])
        self.assertNoLeftovers()

    def test_other_architectures_reuse_host_tools_but_cannot_install_pinned_ones(self):
        self.assertRefused(self.world.run("--model", "m", FAKE_ARCH="aarch64"), "Linux x86_64", "aarch64")
        self.world.host_node("24.20.0")
        self.world.host_uv("0.13.0")
        self.assertRan(self.world.run("--model", "m", FAKE_ARCH="aarch64"))

    def test_the_node_rule_matches_run_sh(self):
        versions = ["22.11.0", "24.0.0", "24.15.9", "24.16.0", "24.19.0", "25.9.0", "26.0.5", "26.1.0", "27.0.0",
                    "100.1.2"]
        def accepted(script):
            check = node_rule(script) + "".join(
                f'node_version_ok {v} 2>/dev/null && echo {v}\n' for v in versions)
            return subprocess.run([BASH, "-c", check], capture_output=True, text=True, timeout=10).stdout.split()
        self.assertEqual(accepted(SCRIPT), accepted(HERE / "run.sh"))
        self.assertEqual(accepted(SCRIPT), ["24.16.0", "24.19.0", "26.1.0", "27.0.0", "100.1.2"])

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
        self.assertEqual((self.world.log("pip.log"), self.world.log("uv.log")), ("", ""))

    def test_light_commands_need_no_gpu_and_no_node(self):
        self.world.remove("nvidia-smi")
        self.world.host_uv("0.13.0")
        for args in (["--browse"], ["--browse=org/model"], ["--list"], ["--list-benchmarks"], ["--model", "m", "--list"]):
            with self.subTest(args=args):
                self.assertRan(self.world.run(*args))
                self.assertEqual(self.world.argv(), args)
                self.assertEqual(self.world.tools()["node"], "none")
        self.assertEqual(self.world.log("uv.log").count("--target"), 0)

    def test_options_after_a_double_dash_are_positional(self):
        self.world.remove("nvidia-smi")
        self.assertRefused(self.world.run("--model", "m", "--", "--list"), "nvidia-smi was not found")

    def test_help_goes_straight_to_run_sh_without_any_install(self):
        self.world.remove("nvidia-smi")
        for args in (["--help"], ["-h"], ["--model", "m", "--help"], ["--browse", "-h"]):
            with self.subTest(args=args):
                self.assertRan(self.world.run(*args, FAKE_NO_PIP=1))
                self.assertEqual(self.world.argv(), args)
                self.assertEqual((self.world.tools()["uv"], self.world.tools()["node"]), ("none", "none"))
        self.assertEqual((self.world.log("pip.log"), self.world.log("uv.log")), ("", ""))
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
        self.assertEqual((self.world.log("timeout.log"), self.world.log("pip.log")), ("", ""))

    # ── what it must never touch ─────────────────────────────────────────────────────────────

    def test_no_sudo_and_no_shell_startup_changes(self):
        self.assertRan(self.world.run("--model", "m"))
        self.assertRan(self.world.run("--browse"))
        self.assertEqual(self.world.log("sudo.log"), "")
        for name, text in self.world.startup.items():
            self.assertEqual((self.world.home / name).read_text(), text)
        self.assertEqual(sorted(p.name for p in self.world.home.iterdir()), sorted([*self.world.startup, ".cache"]))
        self.assertEqual(sorted(p.name for p in (self.world.home / ".cache").iterdir()), ["loyalty-bench"])
        text = SCRIPT.read_text()
        self.assertNotIn("sudo", text.replace("without sudo", ""))
        self.assertIsNone(re.search(r"\b(eval|sed)\b", text))

    def test_the_script_parses(self):
        subprocess.run([BASH, "-n", str(SCRIPT)], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
