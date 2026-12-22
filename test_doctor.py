"""--doctor offline: each check against machines this test makes up. No network, GPU or install is touched."""
import contextlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import devices
import doctor
import launcher

READY = {"uv": "own 0.13.0 none", "node": "own 24.24.0 none"}
CARD = {"index": 0, "name": "Card", "free_gb": 12.5, "total_gb": 12.9, "busy": False, "uuid": "GPU-1"}


class Checks(unittest.TestCase):
    def setUp(self):
        self.repo = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (self.repo / "requirements.txt").write_text("one\n")
        self.enterContext(mock.patch.object(doctor, "REPO", self.repo))
        self.enterContext(mock.patch.dict(doctor.os.environ, {"HOME": str(self.repo), "PATH": "/usr/bin:/bin"}, clear=True))

    def patch(self, target, name, value):
        self.enterContext(mock.patch.object(target, name, value))

    def machine(self, system="Linux", machine="x86_64", libc=("glibc", "2.35"), mac="15.1"):
        self.patch(doctor.platform, "system", lambda: system)
        self.patch(doctor.platform, "machine", lambda: machine)
        self.patch(doctor.platform, "libc_ver", lambda: libc)
        self.patch(doctor.platform, "mac_ver", lambda: (mac, ("", "", ""), machine))

    def gpu(self, cards, smi="/usr/bin/nvidia-smi", driver="580.1"):
        self.patch(doctor.shutil, "which", lambda name: smi)
        self.patch(devices, "gpus", lambda: cards)
        self.patch(doctor, "nvidia_driver", lambda: driver)

    def finish_install(self):
        (self.repo / ".venv").mkdir()
        (self.repo / ".venv/installed-requirements.txt").write_text("one\n")
        (self.repo / "node_modules").mkdir()
        (self.repo / "node_modules/.package-lock.json").write_text("{}")

    def assertResult(self, result, state, *words):
        self.assertEqual(result.state, state, result)
        for word in words:
            self.assertIn(word, doctor.line(result))
        self.assertEqual(bool(result.fix), state != "ok", result)      # a fix exactly when something is wrong

    def test_systems(self):
        cases = ((dict(), "ok", "glibc 2.35"), (dict(libc=("glibc", "2.27")), "FAIL", "2.28"),
                 (dict(libc=("", "")), "FAIL", "other than glibc"),
                 (dict(system="Darwin", machine="arm64"), "ok", "Apple Silicon"),
                 (dict(system="Darwin", machine="arm64", mac="10.16"), "ok", "10.16"),
                 (dict(system="Darwin", machine="arm64", mac="13.6"), "FAIL", "macOS 14"),
                 (dict(system="Darwin", machine="x86_64"), "FAIL", "Rosetta"),
                 (dict(system="Windows"), "FAIL", "WSL2"))
        for facts, state, word in cases:
            with self.subTest(**facts), mock.patch.object(doctor, "platform"):
                self.setattrs(facts)
                self.assertResult(doctor.check_system(), state, word)

    def setattrs(self, facts):
        facts = {"system": "Linux", "machine": "x86_64", "libc": ("glibc", "2.35"), "mac": "15.1", **facts}
        doctor.platform.system.return_value = facts["system"]
        doctor.platform.machine.return_value = facts["machine"]
        doctor.platform.libc_ver.return_value = facts["libc"]
        doctor.platform.mac_ver.return_value = (facts["mac"], ("", "", ""), "")

    def test_python_environment(self):
        self.assertResult(doctor.check_python(), "ok", "the first run sets up its own")
        (self.repo / ".venv/bin").mkdir(parents=True)
        self.assertResult(doctor.check_python(), "FAIL", "mv .venv .venv-old")
        (self.repo / ".venv/bin/python").symlink_to(doctor.sys.executable)      # not a real environment
        self.assertResult(doctor.check_python(), "FAIL", "incomplete")
        with mock.patch.object(doctor, "output_of", lambda command: "3.12.9"):
            self.assertResult(doctor.check_python(), "ok", "3.12.9 in .venv; the first chat")
            (self.repo / ".venv/installed-requirements.txt").write_text("one\n")
            self.assertResult(doctor.check_python(), "ok", "3.12.9 in .venv with every package")

    def test_tools(self):
        check = lambda state, needed=True: doctor.check_tool("uv", state, "do this", needed)
        self.assertResult(check("own 0.13.0 none"), "ok", "0.13.0, yours")
        self.assertResult(check("kept 0.13.10 0.4.1"), "ok", "own copy (yours, 0.4.1, cannot be used")
        self.assertResult(check("fetch 0.13.10 none"), "ok", "the first run downloads 0.13.10 for this tool only")
        self.assertResult(check("missing 0.13.10 none"), "FAIL", "Fix: do this")
        self.assertResult(check("missing 0.13.10 none", needed=False), "ok", "none is needed")

    def test_disk(self):
        self.machine()
        for free, state in ((11.5, "ok"), (10.5, "FAIL")):
            with mock.patch.object(doctor, "free_gb", lambda folder: (free, 1)):
                self.assertResult(doctor.check_disk(), state, f"{free} GB free")
        with mock.patch.object(doctor, "free_gb", lambda folder: (50, 1) if folder == self.repo else (1, 2)):
            self.assertResult(doctor.check_disk(), "FAIL", "1.0 GB for models", "HF_HOME")
        self.finish_install()
        with mock.patch.object(doctor, "free_gb", lambda folder: (2, 1)):
            self.assertResult(doctor.check_disk(), "note", "Models you already have still run")
        self.assertGreater(doctor.free_gb(self.repo / "not/there/yet")[0], 0)

    def test_gpu_and_memory(self):
        self.machine()
        ram = lambda gb: mock.patch.object(devices, "ram_gb", lambda: gb)
        with self.subTest("a card with room"):
            self.gpu([CARD])
            gpu = doctor.check_gpu()
            self.assertResult(gpu, "ok", "Card, 12.5 GB free")
            with ram(4):
                self.assertResult(doctor.check_memory(gpu), "ok")
        with self.subTest("a full card"):
            self.gpu([{**CARD, "free_gb": 0.5}])
            self.assertResult(doctor.check_gpu(), "note", "4.6 GB", "nvidia-smi lists it")
        with self.subTest("an old driver"):
            self.gpu([CARD], driver="535.183.01")
            self.assertResult(doctor.check_gpu(), "note", "535.183.01", "580")
        with self.subTest("a broken driver"):
            self.gpu([])
            self.assertResult(doctor.check_gpu(), "note", "reboot")
            with mock.patch.dict(doctor.os.environ, {"CUDA_VISIBLE_DEVICES": ""}):
                self.assertResult(doctor.check_gpu(), "note", "unset CUDA_VISIBLE_DEVICES")
        with self.subTest("no card"):
            self.gpu([], smi=None)
            gpu = doctor.check_gpu()
            self.assertResult(gpu, "note", "--cloud lambda")
            for gb, state in ((4, "FAIL"), (8, "note"), (32, "ok")):
                with ram(gb):
                    self.assertResult(doctor.check_memory(gpu), state, f"{gb} GB")
            with ram(None):
                self.assertEqual(doctor.check_memory(gpu).state, "note")

    def test_apple_memory_is_checked_because_the_gpu_shares_it(self):
        self.machine("Darwin", "arm64")
        with mock.patch.object(devices, "ram_gb", lambda: 8.6):
            self.assertResult(doctor.check_memory(doctor.check_gpu()), "note", "tight")

    def test_the_smallest_models_needs_are_the_launchers(self):
        parameters = 1_484_916_736           # allenai/OLMo-2-0425-1B-Instruct, as the Hub reports it
        self.assertAlmostEqual(doctor.SMALLEST_GPU_GB, launcher.needs_gb(parameters, True) + devices.GPU_MARGIN_GB, 1)
        self.assertAlmostEqual(doctor.SMALLEST_RAM_GB, launcher.ram_least_gb([parameters]), delta=0.1)

    def test_hub(self):
        with mock.patch.object(doctor, "why_unreachable", lambda url: None):
            self.assertResult(doctor.check_hub(), "ok", "https://huggingface.co answers")
            with mock.patch.dict(doctor.os.environ, {"HF_HUB_OFFLINE": "1"}):
                self.assertResult(doctor.check_hub(), "FAIL", "unset HF_HUB_OFFLINE")
        with mock.patch.object(doctor, "why_unreachable", lambda url: "no route"):
            self.assertResult(doctor.check_hub(), "FAIL", "no route", "HTTPS_PROXY", "./run.sh /path/to/model")

    def test_an_unreachable_address_gives_a_reason_with_and_without_curl(self):
        address = "http://127.0.0.1:9/"      # the discard port: refused at once
        self.assertTrue(doctor.why_unreachable(address))
        with mock.patch.object(doctor.shutil, "which", lambda name: None):
            self.assertTrue(doctor.why_unreachable(address))

    def test_login_follows_the_editions_switch_and_never_shows_a_token(self):
        (self.repo / "hub.py").write_text("INCLUDE_PRIVATE = False\n")
        self.assertResult(doctor.check_login(), "ok", "without an account")
        (self.repo / "hub.py").write_text("import nothing_here\nINCLUDE_PRIVATE = True\n")
        self.assertResult(doctor.check_login(), "note", ".venv/bin/hf auth login, after ./run.sh --list")
        with mock.patch.dict(doctor.os.environ, {"HF_TOKEN": "hf_secret"}):
            self.assertResult(doctor.check_login(), "ok", "a Hugging Face login is here")
            self.assertNotIn("hf_secret", doctor.line(doctor.check_login()))
        token = self.repo / ".cache/huggingface/token"
        token.parent.mkdir(parents=True)
        token.write_text("hf_secret")
        self.assertResult(doctor.check_login(), "ok")

    def report(self, results):
        shown = io.StringIO()
        with mock.patch.object(doctor, "checks", lambda uv, node: results), contextlib.redirect_stdout(shown):
            status = doctor.main(["--uv", READY["uv"], "--node", READY["node"]])
        return status, shown.getvalue()

    def test_only_a_fail_gives_status_one(self):
        ok, note = doctor.Result("ok", "A", "fine", ""), doctor.Result("note", "B", "slow", "buy")
        status, text = self.report([ok, note])
        self.assertEqual((status, "Ready." in text, "  note  B        slow. Fix: buy" in text), (0, True, True))
        status, text = self.report([ok, note, doctor.Result("FAIL", "C", "gone", "get it")])
        self.assertEqual((status, "1 thing to fix" in text), (1, True))


class ThisClone(unittest.TestCase):
    def test_it_starts_with_the_standard_library_alone(self):
        done = subprocess.run([doctor.sys.executable, "-BS", "-c", "import doctor, oneshot"], cwd=doctor.REPO,
                              capture_output=True, text=True, timeout=20)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_login_switch_is_readable_in_this_edition(self):
        import hub
        self.assertEqual(doctor.login_wanted(), hub.INCLUDE_PRIVATE)


if __name__ == "__main__":
    unittest.main()
