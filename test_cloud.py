"""Offline tests of cloud.py (./run.sh --cloud): the SSH target grammar, the runtime allowlist, and the real
transport end to end, with a fake ssh that runs the remote side through /bin/sh in a temporary home, as sshd
would. Nothing here connects anywhere. The same file serves the public and the private repository."""
import ast
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cloud

REPO = Path(__file__).resolve().parent
IP = "203.0.113.7"
TIMEOUT = 60

# A stand-in for OpenSSH, given HOME (the fake remote home), LOG and CONTROL by the lines put above it. It logs
# its arguments and environment, answers ssh -G, imitates the failure CONTROL names, and otherwise runs the
# remote command as sshd does: the words after the destination joined by spaces, given to a shell.
FAKE_SSH_BODY = r'''
import json, os, subprocess, sys
args = sys.argv[1:]
with open(LOG, "a") as log:
    log.write(json.dumps({"argv": args, "env": sorted(os.environ)}) + "\n")
control = open(CONTROL).read().split() if os.path.exists(CONTROL) else []
if "-G" in args:
    print("stricthostkeychecking " + ("true" if "strict" in control else "false"))
    sys.exit(0)
if "refuse" in control:
    sys.stderr.write("ssh: connect to host 203.0.113.7 port 22: Connection refused\n")
    sys.exit(255)
index = 0
while args[index].startswith("-"):
    index += 2 if args[index] in ("-o", "-l", "-p", "-i") else 1
command = " ".join(args[index + 1:])
environment = {"HOME": HOME, "PATH": os.environ["PATH"]}
if "truncate" in control and " upload " in command:
    data = sys.stdin.buffer.read()[:200]
    sys.exit(subprocess.run(["/bin/sh", "-c", command], input=data, env=environment).returncode)
os.execve("/bin/sh", ["sh", "-c", command], environment)
'''

# A stand-in for cloud_setup.sh: records its arguments and folder in ~/calls.jsonl, exits with ~/exit-status.
FAKE_SETUP = r'''#!/bin/bash
"$PYTHON" -c 'import json, os, sys
with open(os.path.expanduser("~/calls.jsonl"), "a") as calls:
    calls.write(json.dumps({"args": sys.argv[1:], "cwd": os.getcwd()}) + "\n")' "$@"
exit "$(cat "$HOME/exit-status" 2> /dev/null || echo 0)"
'''

# Arguments a shell would misread if they were not quoted on the way to the machine.
TRICKY_ARGS = ["--message", "hi; touch PWNED", "$(touch PWNED)", "`touch PWNED`", "it's \"quoted\"", "*", "",
               "two\nlines", "a b", "--temperature", "m=0.7", "\\", "~", "-"]


def make_repo(root):
    """A clone-shaped folder with every runtime file (tiny), the real cloud.py, a fake cloud_setup.sh and the
    kinds of local state that must never be uploaded."""
    root.mkdir(parents=True)
    for name in cloud.RUNTIME_FILES:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(f"# {name}\n")
    (root / "cloud_setup.sh").write_text(FAKE_SETUP.replace("$PYTHON", shlex.quote(sys.executable)))
    (root / "run.sh").chmod(0o755)
    (root / "cloud.py").write_bytes((REPO / "cloud.py").read_bytes())
    for name, text in {".git/config": "[core]\n", ".venv/bin/python": "", "node_modules/openclaw/index.js": "",
                       "run.log": "log\n", ".env": "HF_TOKEN=hf_secret\n", "notes.md": "notes\n",
                       "test_launcher.py": "", "plugin/lean-prompt/.DS_Store": "", "plugin/lean-prompt/token.json":
                       "{\"token\": \"x\"}\n", "plugin/lean-prompt/node_modules/x.js": "", "loyalty-extra.json": "{}"}.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    return root


class Targets(unittest.TestCase):
    """The SSH target grammar: pasted commands, user@host and bare IPs, and everything refused."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.key = self.home / "id_ed25519"
        self.key.write_text("not a real key\n")
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def parse(self, text, provider="lambda"):
        return cloud.parse_target(cloud.split_command(text), provider, whole=True)[0]

    def test_provider_commands_and_bare_targets(self):
        key = str(self.key)
        self.assertEqual(self.parse("ssh -i ~/id_ed25519 ubuntu@203.0.113.7"), ("ubuntu", IP, None, key))
        self.assertEqual(self.parse(f"ssh root@{IP} -p 22107 -i {key}", "runpod"), ("root", IP, 22107, key))
        self.assertEqual(self.parse(f"ssh -p2222 -i{key} me@gpu.example.com"), ("me", "gpu.example.com", 2222, key))
        self.assertEqual(self.parse(IP, "lambda"), ("ubuntu", IP, None, None))
        self.assertEqual(self.parse(IP, "runpod"), ("root", IP, None, None))
        self.assertEqual(self.parse("ssh '2001:db8::1'"), ("ubuntu", "2001:db8::1", None, None))
        self.assertEqual(self.parse("root@[2001:db8::1]"), ("root", "2001:db8::1", None, None))

    def test_refused_targets_say_why(self):
        cases = {
            "ssh -o StrictHostKeyChecking=no ubuntu@203.0.113.7": "only -i KEYFILE and -p PORT",
            "ssh -A ubuntu@203.0.113.7": "only -i KEYFILE and -p PORT",
            "ssh -L 8080:localhost:80 ubuntu@203.0.113.7": "only -i KEYFILE and -p PORT",
            "ssh ubuntu@203.0.113.7 nvidia-smi": "no remote command",
            "ssh ubuntu@203.0.113.7 -- id": "only -i KEYFILE and -p PORT",
            "ssh abc123-64411234@ssh.runpod.io -i ~/id_ed25519": "SSH over exposed TCP",
            "ssh -p 0 ubuntu@203.0.113.7": "not a port number",
            "ssh -p 70000 ubuntu@203.0.113.7": "not a port number",
            "ssh -p ² ubuntu@203.0.113.7": "not a port number",
            "ssh -p 000022 ubuntu@203.0.113.7": "not a port number",
            "ssh 'ubuntu@fe80::1%eth0'": "not a host name",
            "ssh -p 22 -p 23 ubuntu@203.0.113.7": "given twice",
            "ssh ubuntu@203.0.113.7 -p": "needs a value",
            "ssh -i ~/missing ubuntu@203.0.113.7": "was not found",
            "ssh -i '<SSH-KEY-FILE-PATH>' ubuntu@203.0.113.7": "replace the placeholder",
            "ssh ubuntu@203.0.113.7:2222": "-p PORT",
            "ssh '-oProxyCommand=touch PWNED'": "only -i KEYFILE",
            "ssh 'x@-oProxyCommand=sh'": "not a host name",
            "ssh '-oProxyCommand=sh@203.0.113.7'": "only -i KEYFILE",
            "ssh 'a;b@203.0.113.7'": "not a user name",
            "ssh 'ubuntu@host;touch PWNED'": "not a host name",
            "ssh '$(id)@203.0.113.7'": "not a user name",
            "ssh": "no user@host",
            "ssh 'ubuntu@203.0.113.7": "could not read",
        }
        for text, fragment in cases.items():
            with self.subTest(text=text), self.assertRaises(cloud.Usage) as caught:
                self.parse(text)
            self.assertIn(fragment, str(caught.exception))


class CommandLine(unittest.TestCase):
    """Where the target ends and the launcher arguments begin, help, and asking for a missing target."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.key = str(Path(folder.name) / "key")
        Path(self.key).write_text("")

    def parse(self, *argv, answers=(), interactive=False):
        answers = iter(answers)
        with mock.patch("sys.stderr", io.StringIO()) as errors:
            result = cloud.parse_command_line(list(argv), ask=lambda prompt: next(answers), interactive=interactive)
        self.errors = errors.getvalue()
        return result

    def test_quoted_unquoted_and_bare_targets(self):
        target = ("ubuntu", IP, None, self.key)
        self.assertEqual(self.parse("--cloud", "lambda", f"ssh -i {self.key} ubuntu@{IP}", "--list"),
                         ("lambda", target, ["--list"]))
        self.assertEqual(self.parse("--cloud", "runpod", "ssh", f"root@{IP}", "-p", "22107", "-i", self.key,
                                    "Qwen/Qwen3-8B", "-m", "hi"),
                         ("runpod", ("root", IP, 22107, self.key), ["Qwen/Qwen3-8B", "-m", "hi"]))
        self.assertEqual(self.parse("--cloud=RunPod", IP, "gpt2"), ("runpod", ("root", IP, None, None), ["gpt2"]))
        self.assertEqual(self.parse("--cloud", "lambda", f"ubuntu@{IP}"), ("lambda", ("ubuntu", IP, None, None), []))

    def test_help(self):
        for argv in (["--cloud", "--help"], ["--cloud", "-h"], ["--cloud", "lambda", "--help"], ["--cloud=-h"]):
            with self.subTest(argv=argv):
                self.assertIsNone(self.parse(*argv))
        # With a target, --help belongs to the launcher on the machine.
        self.assertEqual(self.parse("--cloud", "lambda", IP, "--help")[2], ["--help"])

    def test_missing_target_is_asked_for_until_one_parses(self):
        result = self.parse("--cloud", "lambda", "gpt2", "--list", interactive=True,
                            answers=["ssh -o ProxyJump=x ubuntu@203.0.113.7", f"  ssh -i {self.key} ubuntu@{IP}\n"])
        self.assertEqual(result, ("lambda", ("ubuntu", IP, None, self.key), ["gpt2", "--list"]))
        self.assertIn("only -i KEYFILE", self.errors)
        with self.assertRaisesRegex(cloud.Usage, "no SSH target"):
            self.parse("--cloud", "lambda", interactive=True, answers=[""])

    def test_refused_command_lines(self):
        cases = {("--cloud",): "lambda or runpod", ("--cloud", "aws", IP): "lambda or runpod",
                 ("--cloud", "lambda", "--list"): "give the SSH target",
                 ("--cloud", "lambda", IP, "--cloud", "runpod"): "only once",
                 ("--cloud", "lambda", IP, "--cloud=runpod"): "only once"}
        for argv, fragment in cases.items():
            with self.subTest(argv=argv), self.assertRaisesRegex(cloud.Usage, fragment):
                self.parse(*argv)


class SshCommands(unittest.TestCase):
    """The ssh argument lists, the remote command's quoting and the environment ssh sees."""

    def test_options_and_quoting(self):
        target = cloud.Target("root", IP, 22107, "/keys/id")
        command = cloud.ssh_command("ssh", target, "true", tty=True, host_keys=["-o", "StrictHostKeyChecking=ask"])
        self.assertEqual(command[:2], ["ssh", "-t"])
        self.assertEqual(command[-2:], [IP, "true"])
        for option in ("ForwardAgent=no", "ForwardX11=no", "ClearAllForwardings=yes", "PermitLocalCommand=no",
                       "RemoteCommand=none", "ConnectTimeout=20", "StrictHostKeyChecking=ask", "IdentitiesOnly=yes"):
            self.assertIn(option, command)
        self.assertEqual(command[command.index("-l") + 1], "root")
        self.assertEqual(command[command.index("-p") + 1], "22107")
        self.assertEqual(command[command.index("-i") + 1], "/keys/id")
        self.assertEqual(cloud.ssh_command("ssh", cloud.Target("u", IP, None, None), "x", tty=False)[1], "-T")
        words = shlex.split(cloud.run_command("abc", TRICKY_ARGS))
        self.assertEqual(words[words.index("cloud_setup.sh") + 1:], TRICKY_ARGS)

    def test_environment_keeps_only_what_ssh_needs(self):
        environ = {"HOME": "/h", "PATH": "/bin", "SSH_AUTH_SOCK": "/agent", "HF_TOKEN": "hf_secret",
                   "AWS_SECRET_ACCESS_KEY": "s", "LANG": "C", "DISPLAY": ":0", "SSH_ASKPASS": "/x"}
        self.assertEqual(cloud.ssh_environment(environ), {"HOME": "/h", "PATH": "/bin", "SSH_AUTH_SOCK": "/agent"})


class Bundle(unittest.TestCase):
    """The runtime allowlist: exactly RUNTIME_FILES, links refused, a content id that follows the content."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = make_repo(Path(folder.name) / "repo")

    def test_exactly_the_allowlist(self):
        entries = cloud.bundle(self.repo)
        self.assertEqual([name for name, _, _ in entries], sorted(cloud.RUNTIME_FILES))
        self.assertEqual(dict((name, mode) for name, mode, _ in entries)["run.sh"], 0o755)
        self.assertEqual(("loyalty.json" in cloud.RUNTIME_FILES), cloud.EDITION == "private")
        with tarfile.open(fileobj=io.BytesIO(cloud.archive(entries))) as tar:
            members = tar.getmembers()
        self.assertEqual(sorted(member.name for member in members), sorted(cloud.RUNTIME_FILES))
        self.assertTrue(all(member.isfile() and member.uid == 0 and not member.uname for member in members))

    def test_links_and_missing_files_are_refused(self):
        (self.repo / "scenarios.json").unlink()
        with self.assertRaisesRegex(cloud.Usage, "scenarios.json is missing"):
            cloud.bundle(self.repo)
        (self.repo / "scenarios.json").symlink_to(self.repo / "notes.md")
        with self.assertRaisesRegex(cloud.Usage, "scenarios.json is a link"):
            cloud.bundle(self.repo)
        (self.repo / "scenarios.json").unlink()
        (self.repo / "scenarios.json").write_text("{}")
        (self.repo / "plugin").rename(self.repo / "elsewhere")
        (self.repo / "plugin").symlink_to(self.repo / "elsewhere")
        with self.assertRaisesRegex(cloud.Usage, "plugin is a link"):
            cloud.bundle(self.repo)
        (self.repo / "plugin").unlink()
        (self.repo / "elsewhere").rename(self.repo / "plugin")
        (self.repo / "cloud_setup.sh").unlink()
        with self.assertRaisesRegex(cloud.Usage, "cloud_setup.sh is missing.*update this clone"):
            cloud.bundle(self.repo)

    def test_content_id_follows_content_and_modes(self):
        first = cloud.content_key(cloud.bundle(self.repo))
        self.assertEqual(first, cloud.content_key(cloud.bundle(self.repo)))
        (self.repo / "notes.md").write_text("not uploaded, so no new id\n")
        self.assertEqual(first, cloud.content_key(cloud.bundle(self.repo)))
        (self.repo / "launcher.py").chmod(0o755)
        second = cloud.content_key(cloud.bundle(self.repo))
        (self.repo / "launcher.py").write_text("# changed\n")
        self.assertEqual(len({first, second, cloud.content_key(cloud.bundle(self.repo))}), 3)


class ThisRepository(unittest.TestCase):
    """The allowlist against this clone: the edition, every local import, and every plugin file."""

    def test_edition_matches_the_clone(self):
        self.assertEqual(cloud.EDITION == "private", (REPO / "loyalty.json").exists())

    def test_every_imported_module_is_uploaded(self):
        local = {path.stem for path in REPO.glob("*.py")}
        todo, seen = ["launcher", "server", "fanout", "oneshot", "probatio_bridge", "probatio_ext"], set()
        while todo:
            module = todo.pop()
            if module in seen:
                continue
            seen.add(module)
            for node in ast.walk(ast.parse((REPO / f"{module}.py").read_text())):
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else \
                    [node.module] if isinstance(node, ast.ImportFrom) and node.module and not node.level else []
                todo += [name.split(".")[0] for name in names if name.split(".")[0] in local]
        self.assertEqual({f"{module}.py" for module in seen} - set(cloud.RUNTIME_FILES), set())

    def test_the_uploaded_files_can_be_imported_by_themselves(self):
        """What test_every_imported_module_is_uploaded cannot see: the modules inside a package. A stand-in for each
        script's imports is enough, because Python stops at the first module that is not there."""
        with tempfile.TemporaryDirectory() as folder:
            for name in cloud.RUNTIME_FILES:
                (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
                (Path(folder) / name).write_bytes((REPO / name).read_bytes())
            ran = subprocess.run([sys.executable, "-B", "-c", "import benchmark, principal_bridge as bridge\n"
                                  "assert [b.name for b in benchmark.one_principal_benchmarks()] == ['principal-corrigibility']\n"
                                  "assert any(row.safe_side for row in bridge.rows.load_bank())"],
                                 cwd=folder, capture_output=True, text=True)
        self.assertEqual(ran.returncode, 0, ran.stderr[-600:])

    def test_every_plugin_file_is_listed(self):
        on_disk = {path.relative_to(REPO).as_posix() for path in (REPO / "plugin").rglob("*") if path.is_file()}
        self.assertEqual(on_disk, {name for name in cloud.RUNTIME_FILES if name.startswith("plugin/")})

    def test_this_clone_bundles(self):
        self.assertEqual(len(cloud.bundle(REPO)), len(cloud.RUNTIME_FILES))


class RunShDispatch(unittest.TestCase):
    """run.sh hands --cloud to cloud.py before it checks Node or installs anything."""

    def run_sh(self, *args):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "python3").symlink_to(sys.executable)
            return subprocess.run(["bash", str(REPO / "run.sh"), *args], capture_output=True, text=True,
                                  env={"PATH": f"{folder}:/usr/bin:/bin", "HOME": folder}, timeout=TIMEOUT,
                                  stdin=subprocess.DEVNULL)

    def test_cloud_help_needs_no_node(self):
        done = self.run_sh("--cloud", "--help")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("usage: ./run.sh --cloud lambda|runpod", done.stdout)
        self.assertIn(f"~/.cache/loyalty-bench/{cloud.EDITION}/", done.stdout)

    def test_cloud_must_come_first(self):
        done = self.run_sh("--list", "--cloud", "lambda", IP)
        self.assertEqual(done.returncode, 2)
        self.assertIn("put --cloud first", done.stderr)


class Transport(unittest.TestCase):
    """The real upload and run, end to end, with the fake ssh and a temporary remote home."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        top = Path(folder.name)
        self.repo, self.remote, self.local = make_repo(top / "repo"), top / "remote", top / "local"
        self.remote.mkdir()
        self.local.mkdir()
        self.log, self.control = top / "ssh.jsonl", top / "control"
        (top / "bin").mkdir()
        ssh = top / "bin" / "ssh"
        ssh.write_text(f"#!{sys.executable}\nHOME, LOG, CONTROL = {str(self.remote)!r}, {str(self.log)!r}, "
                       f"{str(self.control)!r}\n" + FAKE_SSH_BODY)
        ssh.chmod(0o755)
        self.bin = top / "bin"
        self.base = self.remote / ".cache" / "loyalty-bench" / cloud.EDITION

    def run_cloud(self, *args, control=""):
        self.control.write_text(control)
        environment = {"PATH": f"{self.bin}:{os.environ['PATH']}", "HOME": str(self.local),
                       "HF_TOKEN": "hf_secret", "AWS_SECRET_ACCESS_KEY": "aws", "LANG": "C"}
        return subprocess.run([sys.executable, str(self.repo / "cloud.py"), "--cloud", "lambda", f"ubuntu@{IP}",
                               *args], env=environment, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              timeout=TIMEOUT, cwd=self.local)

    def calls(self):
        path = self.remote / "calls.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def ssh_calls(self):
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def folder_contents(self, folder):
        return sorted(path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file())

    def test_uploads_runs_with_the_arguments_and_returns_the_status(self):
        (self.remote / "exit-status").write_text("7\n")
        done = self.run_cloud(*TRICKY_ARGS)
        self.assertEqual(done.returncode, 7, done.stderr)
        key = cloud.content_key(cloud.bundle(self.repo))
        dest = self.base / key
        self.assertEqual(self.calls(), [{"args": TRICKY_ARGS, "cwd": str(dest.resolve())}])
        self.assertEqual(self.folder_contents(dest), sorted([*cloud.RUNTIME_FILES, ".uploaded"]))
        self.assertTrue(os.access(dest / "run.sh", os.X_OK))
        self.assertEqual(sorted(path.name for path in self.base.iterdir()), [key])
        self.assertEqual([path for path in Path(self.remote).rglob("PWNED")] + list(self.local.rglob("PWNED")), [])
        calls = self.ssh_calls()
        self.assertEqual([call["argv"][0] for call in calls], ["-G", "-T", "-T"])
        for call in calls:
            self.assertEqual(set(call["env"]) & {"HF_TOKEN", "AWS_SECRET_ACCESS_KEY", "LANG"}, set())
        for call in calls[1:]:
            self.assertIn("StrictHostKeyChecking=ask", call["argv"])
            self.assertIn("ForwardAgent=no", call["argv"])

    def test_unchanged_files_are_reused_and_changed_ones_get_a_new_folder(self):
        self.assertEqual(self.run_cloud("--list").returncode, 0)
        dest = self.base / cloud.content_key(cloud.bundle(self.repo))
        marker = (dest / ".uploaded").stat().st_mtime_ns
        again = self.run_cloud("--list")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("reusing", again.stderr)
        self.assertEqual((dest / ".uploaded").stat().st_mtime_ns, marker)
        (self.repo / "launcher.py").write_text("# changed\n")
        self.assertEqual(self.run_cloud("--list").returncode, 0)
        self.assertEqual(len(list(self.base.iterdir())), 2)
        self.assertEqual(len(self.calls()), 3)

    def test_a_strict_configuration_is_left_strict(self):
        self.assertEqual(self.run_cloud(control="strict").returncode, 0)
        self.assertFalse(any("StrictHostKeyChecking=ask" in call["argv"] for call in self.ssh_calls()))

    def test_connection_failure_is_explained_and_nothing_runs(self):
        done = self.run_cloud("--list", control="refuse")
        self.assertEqual(done.returncode, 255)
        self.assertIn("could not connect or log in", done.stderr)
        self.assertEqual(self.calls(), [])

    def test_a_cut_off_upload_leaves_nothing_behind(self):
        done = self.run_cloud("--list", control="truncate")
        self.assertEqual(done.returncode, 4, done.stderr)
        self.assertIn("cut off", done.stderr)
        self.assertEqual(list(self.base.iterdir()), [])
        self.assertEqual(self.calls(), [])

    def test_an_incomplete_folder_in_the_way_is_reported(self):
        dest = self.base / cloud.content_key(cloud.bundle(self.repo))
        dest.mkdir(parents=True)
        done = self.run_cloud("--list")
        self.assertEqual(done.returncode, 5)
        self.assertIn("in the way", done.stderr)
        self.assertEqual(list(dest.iterdir()), [])
        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
