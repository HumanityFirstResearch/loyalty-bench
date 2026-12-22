#!/usr/bin/env bash
# One command to chat with a Hugging Face model as a local OpenClaw agent.
#
# Help and --doctor need only Python and install nothing. Browsing and listing need just the menu and Hub packages.
# For a model session this script does the following before handing over to launcher.py:
#   1. Finds uv and a Node.js that OpenClaw supports, or fetches its own copies (tools.sh).
#   2. Builds the Python environment in .venv, and checks installed packages before trusting a previous install.
#   3. Installs OpenClaw into node_modules from the pinned package-lock.json.
#   4. Runs launcher.py with every argument passed through.
#
# Written for bash 3.2 (the macOS default), so it avoids newer bash features.
set -euo pipefail

PROGRAM="run.sh"               # what tools.sh starts its messages with
PYTHON_VERSION_FOR_UV="3.12"   # uv fetches this Python itself when it is missing
VENV_DIR=".venv"
VENV_MARKER="$VENV_DIR/installed-requirements.txt"   # copy of requirements.txt at last install
SEE_DOCTOR="./run.sh --doctor checks disk space, network and hardware."

cd "$(dirname "$0")"

# Cloud runs (./run.sh --cloud lambda|runpod ..., see ./run.sh --cloud --help) go to cloud.py before anything
# is installed here: it needs only python3 (3.9 or newer, standard library) and ssh. --cloud must come first.
case "${1-}" in
    --cloud|--cloud=*)
        command -v python3 > /dev/null 2>&1 || { echo "run.sh: error: --cloud needs python3 (3.9 or newer)" >&2; exit 1; }
        exec python3 cloud.py "$@" ;;
esac
for arg in "$@"; do
    case "$arg" in
        --cloud|--cloud=*) echo "run.sh: error: put --cloud first: ./run.sh --cloud lambda|runpod [ssh target] [arguments]" >&2; exit 2 ;;
    esac
done

. ./tools.sh

show_help() {
    # Never create an environment or download Python just to display argparse help.
    local interpreter
    interpreter="$(find_python)" ||
        die "Help needs an installed Python 3.9 or newer. For cloud options run ./run.sh --cloud --help."
    exec "$interpreter" -BS launcher.py --help
}

run_doctor() {
    # Check this machine and change nothing on it: doctor.py says what is ready and how to fix what is not.
    local interpreter
    interpreter="$(find_python)" ||
        die "No Python 3.9 or newer was found, and setup needs one. Install python3, then run ./run.sh --doctor again."
    exec "$interpreter" -B doctor.py --uv "$(tool_state uv)" --node "$(tool_state node)"
}

ensure_venv() {
    # Never install into the base interpreter through a broken or partial .venv.
    if [ ! -e "$VENV_DIR" ] && [ ! -L "$VENV_DIR" ]; then
        ensure_uv
        say "creating $VENV_DIR with Python $PYTHON_VERSION_FOR_UV"
        uv venv --quiet --python "$PYTHON_VERSION_FOR_UV" "$VENV_DIR" ||
            die "could not create $VENV_DIR (the reason is above). $SEE_DOCTOR"
    fi
    if ! python_ok "$VENV_DIR/bin/python" || ! "$VENV_DIR/bin/python" -I -c \
        'import os, sys; sys.exit(sys.prefix == sys.base_prefix or not os.path.samefile(sys.prefix, ".venv"))'; then
        die "$VENV_DIR is incomplete or incompatible. Move it aside and run this command again."
    fi
}

packages_ready() {
    # Probe the actual menu imports. Check the server dependencies without loading torch.
    "$VENV_DIR/bin/python" - "$1" <<'PY'
import sys
import launcher, benchmark, browse
if sys.argv[1] == "full":
    from importlib.metadata import version
    from importlib.util import find_spec
    from pathlib import Path

    for line in Path("requirements.txt").read_text().splitlines():
        spec = line.partition("#")[0].strip()
        if spec:
            from packaging.requirements import Requirement
            req = Requirement(spec)
            if find_spec(req.name) is None or version(req.name) not in req.specifier:
                sys.exit(f"Missing or incompatible package: {spec}")
PY
}

build_venv() {
    # A menu-only install never earns the marker for a complete model environment.
    local mode="$1"
    ensure_venv
    if { [ "$mode" = menu ] || cmp -s requirements.txt "$VENV_MARKER"; } && packages_ready "$mode" 2>/dev/null; then
        return 0
    fi
    if [ "$mode" = menu ]; then
        set -- 'rich>=15' 'huggingface_hub>=1'
    else
        say "installing model packages into $VENV_DIR (one time, several GB on Linux)"
        set -- -r requirements.txt
    fi
    ensure_uv      # only here and in ensure_venv: a finished install starts without uv, and offline
    uv pip install --python "$VENV_DIR/bin/python" "$@" ||
        die "the Python packages did not install (the reason is above). $SEE_DOCTOR"
    packages_ready "$mode" || die "Python setup failed. Move $VENV_DIR aside and retry."
    if [ "$mode" = full ]; then
        cp requirements.txt "$VENV_MARKER"
    fi
}

openclaw_ready() {
    # Check npm's installed tree, not just a surviving executable or a recent timestamp.
    # Optional packages can be missing on this platform. Required packages cannot.
    [ -x node_modules/.bin/openclaw ] && [ -s node_modules/.package-lock.json ] || return 1
    "$VENV_DIR/bin/python" - <<'PY'
import json
import sys
from pathlib import Path

wanted = json.loads(Path("package-lock.json").read_text())["packages"]
installed = json.loads(Path("node_modules/.package-lock.json").read_text())["packages"]
for path, package in wanted.items():
    if path and not package.get("optional"):
        if installed.get(path, {}).get("version") != package["version"] or not (Path(path) / "package.json").is_file():
            sys.exit(1)
PY
}

install_openclaw() {
    # Keep healthy existing installs. A partial npm ci must not be mistaken for one.
    if ! [ package-lock.json -nt node_modules/.package-lock.json ] && openclaw_ready 2>/dev/null; then
        return 0
    fi
    say "installing OpenClaw into node_modules (about 0.7 GB, one time)"
    # Only errors are shown: npm's warnings ask the user to approve install scripts that OpenClaw does without.
    # This copy of npm is only for this tool, so its advice to update npm for the whole computer is left out.
    npm_config_update_notifier=false npm ci --no-audit --no-fund --loglevel=error || die "npm could not install OpenClaw (the reason is above). $SEE_DOCTOR"
    openclaw_ready || die "npm did not finish installing OpenClaw. Check npm settings and retry."
}

# Inspect whole options only. Anything after -- is positional, even a model named --list.
mode=full
for arg in "$@"; do
    case "$arg" in
        --) break ;;
        -h|--help) show_help ;;
        --doctor) run_doctor ;;
        --browse|--browse=*|--list|--list-benchmarks) mode=menu ;;
    esac
done
if [ "$mode" = full ]; then
    ensure_venv     # gives ensure_node a Python to unpack with on a machine that has only uv
    ensure_node     # before the large packages, so a machine that cannot run OpenClaw says so first
fi
build_venv "$mode"
if [ "$mode" = full ]; then install_openclaw; fi
exec "$VENV_DIR/bin/python" launcher.py "$@"
