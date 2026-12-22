"""./run.sh --doctor: say what is ready on this machine and how to fix what is not, one line per thing.

It installs nothing, downloads nothing and loads no model, so it is safe to run at any time, also before the
first install: it needs Python 3.9 or newer and the standard library only. run.sh starts it and passes what
tools.sh knows about uv and Node.js (tool_state there is the one home of which versions are accepted), so the
rule for them is never written twice.

Each check returns one Result. "ok" is ready, "note" works but may be slow or limited, and "FAIL" blocks a chat
or a benchmark run. The exit status is 1 only when something FAILs.

Usage: python3 doctor.py --uv "STATE VERSION FOUND" --node "STATE VERSION FOUND"
"""
import argparse
import ast
import os
import platform
import shutil
import subprocess
import sys
import urllib.request
from collections import namedtuple
from pathlib import Path

import devices

REPO = Path(__file__).resolve().parent
Result = namedtuple("Result", "state name text fix")   # fix is "" when there is nothing to do

# What the smallest model here, allenai/OLMo-2-0425-1B-Instruct, needs. It is the first one the README runs.
SMALLEST_DOWNLOAD_GB = 3.0
SMALLEST_GPU_GB = 4.1 + devices.GPU_MARGIN_GB   # launcher.needs_gb for its 1.48 billion parameters, plus the margin
SMALLEST_RAM_GB = 6.0        # without a GPU: its float32 weights alone, what launcher.check_cpu_memory refuses below
COMFORTABLE_RAM_GB = 16.0    # what the model menu asks for on the CPU
# What a first install writes: .venv (5.7 GB on Linux with PyTorch's CUDA libraries), node_modules (0.7 GB), this
# tool's Python and Node.js, and npm's cache. Measured on Linux on 2026-12-22. The macOS figure is an estimate.
INSTALL_GB = {"Linux": 8.0, "Darwin": 3.0}
# The oldest NVIDIA driver that runs CUDA 13, which the PyTorch that requirements.txt installs is built for.
CUDA_DRIVER = 580
GLIBC = (2, 28)              # PyTorch's Linux packages are built for this glibc or newer
MACOS = 14                   # and its macOS ones for this macOS or newer
HUB = "https://huggingface.co"
HUB_SECONDS = 10
CLOUD = "./run.sh --cloud lambda (or runpod) runs everything on a rented GPU machine"


def output_of(command):
    """A short command's standard output, or None when it is missing, fails or hangs."""
    try:
        done = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                              timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode(errors="replace").strip() if done.returncode == 0 else None


def numbers(version):
    """The leading numbers of a version, for comparing: (2, 35) from "2.35"."""
    parts = []
    for part in version.split("."):
        if not part.isdigit():
            break
        parts.append(int(part))
    return tuple(parts)


def check_system():
    """The operating system and processor, against what PyTorch still publishes packages for."""
    system, machine = platform.system(), platform.machine()
    if system == "Linux":
        libc, version = platform.libc_ver()
        if libc != "glibc" or numbers(version) < GLIBC:
            have = f"glibc {version}" if libc == "glibc" else "a C library other than glibc"
            return Result("FAIL", "System", f"Linux {machine} with {have}; PyTorch needs glibc 2.28 or newer",
                          f"use Ubuntu 20.04, Debian 10 or anything newer, or {CLOUD}")
        return Result("ok", "System", f"Linux {machine}, glibc {version}", "")
    if system == "Darwin":
        version = platform.mac_ver()[0]
        if machine != "arm64":
            return Result("FAIL", "System", f"macOS {version} on {machine}; PyTorch has no package for Intel Macs",
                          f"on an Apple Silicon Mac turn off 'Open using Rosetta' for this terminal, else {CLOUD}")
        # Some Python builds report every macOS after 10.15 as 10.16, which says nothing about its age.
        if (11,) <= numbers(version) < (MACOS,):
            return Result("FAIL", "System", f"macOS {version}; PyTorch needs macOS {MACOS} or newer",
                          f"update macOS, or {CLOUD}")
        return Result("ok", "System", f"macOS {version} on Apple Silicon", "")
    return Result("FAIL", "System", f"{system or 'an unknown system'} is not supported",
                  "use Linux or macOS; on Windows, run this inside WSL2 (wsl --install)")


def packages_installed():
    """Whether run.sh finished a full install of the Python packages: it keeps a copy of requirements.txt then."""
    try:
        return (REPO / ".venv/installed-requirements.txt").read_bytes() == (REPO / "requirements.txt").read_bytes()
    except OSError:
        return False


def installed():
    """Whether both large installs are finished, so that no run has to download them."""
    return packages_installed() and (REPO / "node_modules/.package-lock.json").is_file()


def check_python():
    """The clone's own Python environment, which run.sh makes and never repairs by itself."""
    folder = REPO / ".venv"
    if not folder.exists() and not folder.is_symlink():
        return Result("ok", "Python", f"{platform.python_version()} here; the first run sets up its own in .venv", "")
    version = output_of([str(folder / "bin/python"), "-I", "-c",
                         "import sys; assert sys.prefix != sys.base_prefix and sys.version_info >= (3, 11); "
                         "print(sys.version.split()[0])"])
    if version is None:
        return Result("FAIL", "Python", "the .venv folder is incomplete", "mv .venv .venv-old, then run it again")
    ready = "with every package" if packages_installed() else "; the first chat or benchmark adds the model packages"
    return Result("ok", "Python", f"{version} in .venv{'' if ready[0] == ';' else ' '}{ready}", "")


def check_tool(name, state, fix, needed=True):
    """uv or Node.js, from tools.sh's words about it: "STATE VERSION FOUND" (tool_state there explains them)."""
    word, version, found = state.split()
    unusable = "" if found == "none" else f" (yours, {found}, cannot be used and stays as it is)"
    if word == "own":
        return Result("ok", name, f"{version}, yours", "")
    if word == "kept":
        return Result("ok", name, f"{version}, this tool's own copy{unusable}", "")
    if not needed:
        return Result("ok", name, "none, and none is needed now that the packages are installed", "")
    if word == "fetch":
        return Result("ok", name, f"the first run downloads {version} for this tool only{unusable}", "")
    return Result("FAIL", name, f"none that can be used{unusable}, and no ready-made copy for this system", fix)


def hub_folder():
    """Where huggingface_hub keeps downloads, by its own variables."""
    cache = os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache")
    return Path(os.environ.get("HF_HOME") or os.path.join(cache, "huggingface")).expanduser()


def free_gb(folder):
    """(free GB, disk id) for a folder that may not exist yet, read at its nearest existing parent."""
    while not folder.exists():
        folder = folder.parent
    return shutil.disk_usage(folder).free / 1e9, os.stat(folder).st_dev


def check_disk():
    """Room for the install in this clone and for the smallest model in the Hub cache, which may be another disk."""
    if not os.access(REPO, os.W_OK):
        return Result("FAIL", "Disk", f"you cannot write to {REPO}", "clone the repository into a folder of your own")
    install = 0.0 if installed() else INSTALL_GB.get(platform.system(), INSTALL_GB["Linux"])
    (here, disk), (models, models_disk) = free_gb(REPO), free_gb(hub_folder())
    if disk == models_disk:
        free, short = f"{here:.1f} GB free", here < install + SMALLEST_DOWNLOAD_GB
    else:
        free = f"{here:.1f} GB free here and {models:.1f} GB for models in {hub_folder()}"
        short = here < install or models < SMALLEST_DOWNLOAD_GB
    needs = f"the smallest model needs {SMALLEST_DOWNLOAD_GB:.0f} GB"
    if install:
        needs = f"the first install needs about {install:.0f} GB and {needs}"
    if not short:
        return Result("ok", "Disk", f"{free}; {needs}", "")
    fix = "free some space, or keep models on another disk with export HF_HOME=/path/there"
    if install:
        return Result("FAIL", "Disk", f"{free}; {needs}", fix)
    return Result("note", "Disk", f"{free}; {needs}. Models you already have still run", fix)


def nvidia_driver():
    """The NVIDIA driver's version, or None."""
    lines = (output_of([devices.NVIDIA_SMI, "--query-gpu=driver_version", "--format=csv,noheader"]) or "").splitlines()
    return lines[0].strip() if lines else None


def check_gpu():
    """The GPU models would run on. Never a FAIL: without one they run on the CPU."""
    if platform.system() == "Darwin":
        return Result("ok", "GPU", "Apple's, sharing the memory above", "")
    if shutil.which(devices.NVIDIA_SMI) is None:
        return Result("note", "GPU", "no NVIDIA GPU found, so models run on the CPU, slowly", CLOUD)
    cards = devices.gpus()
    if not cards and devices.VISIBLE in os.environ:
        return Result("note", "GPU", f"{devices.VISIBLE} hides every card, so models run on the CPU, slowly",
                      f"unset {devices.VISIBLE}")
    if not cards:
        return Result("note", "GPU", "nvidia-smi finds no usable card, so models run on the CPU, slowly",
                      "run nvidia-smi to see why; a reboot clears a driver mismatch")
    shown = "; ".join(f"{card['name']}, {card['free_gb']:.1f} GB free" for card in cards)
    driver = nvidia_driver()
    if driver and numbers(driver) and numbers(driver)[0] < CUDA_DRIVER:
        return Result("note", "GPU", f"{shown}, but its driver, {driver}, is too old for this PyTorch",
                      f"update the NVIDIA driver to {CUDA_DRIVER} or newer, or add --device cpu (slow)")
    if max(card["free_gb"] for card in cards) < SMALLEST_GPU_GB:
        return Result("note", "GPU", f"{shown}; the smallest model needs {SMALLEST_GPU_GB:.1f} GB free",
                      "close what is using the card (nvidia-smi lists it), or models run on the CPU, slowly")
    return Result("ok", "GPU", shown, "")


def check_memory(gpu):
    """RAM, which matters only when no NVIDIA card takes the model (`gpu`, check_gpu's Result)."""
    ram = devices.ram_gb()
    if ram is None:
        return Result("note", "Memory", "this system does not say how much it has", "")
    if gpu.state == "ok" and platform.system() != "Darwin":
        return Result("ok", "Memory", f"{ram:.0f} GB", "")
    if ram < SMALLEST_RAM_GB:
        return Result("FAIL", "Memory", f"{ram:.0f} GB; the smallest model needs at least {SMALLEST_RAM_GB:.0f} GB",
                      CLOUD)
    if ram < COMFORTABLE_RAM_GB:
        return Result("note", "Memory", f"{ram:.0f} GB, tight: {COMFORTABLE_RAM_GB:.0f} GB runs the smallest model well",
                      "close other programs before a run")
    return Result("ok", "Memory", f"{ram:.0f} GB", "")


def why_unreachable(url):
    """None when url answers, else why not. curl first, as tools.sh downloads: it uses the system's certificates,
    which a Python from python.org on macOS lacks until its installer's certificate step has been run."""
    curl = shutil.which("curl")
    if curl is None:
        try:
            urllib.request.urlopen(url, timeout=HUB_SECONDS).close()
        except (OSError, ValueError) as error:
            return str(error)
        return None
    try:
        done = subprocess.run([curl, "--fail", "--silent", "--show-error", "--location", "--output", os.devnull,
                               "--max-time", str(HUB_SECONDS), url], stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=HUB_SECONDS + 5)
    except (OSError, subprocess.SubprocessError) as error:
        return str(error)
    return None if done.returncode == 0 else done.stderr.decode(errors="replace").strip() or f"curl exit {done.returncode}"


def check_hub():
    """Whether the Hugging Face Hub answers: the menus, the models and the benchmarks all come from it."""
    if os.environ.get("HF_HUB_OFFLINE", "").upper() in ("1", "ON", "YES", "TRUE"):
        return Result("FAIL", "Hub", "HF_HUB_OFFLINE is set, so no menu or model can be read", "unset HF_HUB_OFFLINE")
    address = os.environ.get("HF_ENDPOINT") or HUB
    reason = why_unreachable(address.rstrip("/") + "/api/models?limit=1")
    if reason is None:
        return Result("ok", "Hub", f"{address} answers", "")
    return Result("FAIL", "Hub", f"{address} does not answer ({reason})",
                  "check the connection, and set HTTPS_PROXY if your network uses a proxy. "
                  "A model folder on this disk still runs: ./run.sh /path/to/model")


def login_wanted():
    """hub.INCLUDE_PRIVATE, read from the source: importing hub needs packages a new clone does not have yet."""
    for node in ast.parse((REPO / "hub.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "INCLUDE_PRIVATE":
            return bool(ast.literal_eval(node.value))
    return False


def check_login():
    """Whether a Hugging Face login exists. Only its presence is looked at: the token is never read or sent."""
    if not login_wanted():
        return Result("ok", "Login", "none needed: this release reads public models and benchmarks without an account", "")
    from oneshot import HUB_TOKEN_VARIABLES
    saved = Path(os.environ.get("HF_TOKEN_PATH") or hub_folder() / "token").expanduser()
    if any(os.environ.get(name) for name in HUB_TOKEN_VARIABLES) or saved.is_file():
        return Result("ok", "Login", "a Hugging Face login is here (not checked with the Hub)", "")
    how = ".venv/bin/hf auth login" + ("" if (REPO / ".venv/bin/hf").exists() else ", after ./run.sh --list has run once")
    return Result("note", "Login", "no Hugging Face login, so only public models and benchmarks show", how)


def checks(uv, node):
    """Every Result, in the order printed. `uv` and `node` are tools.sh's words about each."""
    gpu = check_gpu()
    return [check_system(), check_python(),
            check_tool("uv", uv, "install it: https://docs.astral.sh/uv/getting-started/installation/",
                       needed=not packages_installed()),
            check_tool("Node.js", node, "install Node.js 24 from https://nodejs.org, or with nvm install 24"),
            check_disk(), check_memory(gpu), gpu, check_hub(), check_login()]


def line(result):
    """One Result as its printed line."""
    fix = f". Fix: {result.fix}" if result.fix else ""
    return f"  {result.state:<5} {result.name:<8} {result.text}{fix}"


def main(argv=None):
    """Print every check and what to do next. Returns 1 when something blocks a run, else 0."""
    parser = argparse.ArgumentParser(prog="run.sh --doctor", description="Check this machine; nothing is installed.")
    parser.add_argument("--uv", required=True)
    parser.add_argument("--node", required=True)
    args = parser.parse_args(argv)
    print("Checking this machine. Nothing is installed or downloaded.", flush=True)
    results = checks(args.uv, args.node)
    for result in results:
        print(line(result))
    failed = sum(result.state == "FAIL" for result in results)
    if failed:
        print(f"{failed} thing{'s' if failed > 1 else ''} to fix before a model can run (FAIL above).")
        return 1
    print("Ready. Look at sample prompts with ./run.sh --browse, or chat with ./run.sh")
    return 0


if __name__ == "__main__":
    sys.exit(main())
