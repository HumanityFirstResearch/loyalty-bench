#!/usr/bin/env bash
# One command to chat with a Hugging Face model as a local OpenClaw agent.
#
# Help needs only Python. Browsing and listing need just the menu and Hub packages.
# For a model session this script does the following before handing over to launcher.py:
#   1. Checks that the Node.js on PATH is one OpenClaw supports. Nothing is built before this.
#   2. Builds the Python environment in .venv (with uv when available, else python3 -m venv),
#      and checks installed packages before trusting a previous install.
#   3. Installs OpenClaw into node_modules from the pinned package-lock.json.
#   4. Runs launcher.py with every argument passed through.
#
# Written for bash 3.2 (the macOS default), so it avoids newer bash features.
set -euo pipefail

# Node versions OpenClaw 2026.12.2 accepts (its package.json "engines" field):
# 24.16.0 or newer within 24.x, or 26.1.0 or newer.
NODE_NEEDED="24.16.0 or newer in the 24.x line, or 26.1.0 or newer"
PYTHON_VERSION_FOR_UV="3.12"   # uv fetches this Python itself when it is missing
VENV_DIR=".venv"
VENV_MARKER="$VENV_DIR/installed-requirements.txt"   # copy of requirements.txt at last install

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

say() {
    # Print one status line, prefixed so it is clear where it came from.
    echo "run.sh: $*"
}

die() {
    # Print an error line and stop with status 1.
    echo "run.sh: error: $*" >&2
    exit 1
}

node_version_ok() {
    # Succeed when version $1 (like 24.23.0) is inside OpenClaw's supported range.
    local major minor
    IFS=. read -r major minor _ <<< "$1"
    if [ "$major" -eq 24 ] && [ "$minor" -ge 16 ]; then return 0; fi
    if [ "$major" -eq 26 ] && [ "$minor" -ge 1 ]; then return 0; fi
    if [ "$major" -gt 26 ]; then return 0; fi
    return 1
}

check_node() {
    # Stop early, before installing anything, when Node is missing or the wrong version.
    local found
    if ! command -v node > /dev/null 2>&1 || ! command -v npm > /dev/null 2>&1; then
        echo "run.sh: Node.js was not found on PATH." >&2
        echo "run.sh: OpenClaw needs Node.js $NODE_NEEDED." >&2
        echo "run.sh: Get it from https://nodejs.org (the 24 LTS installer), or with nvm: nvm install 24" >&2
        exit 1
    fi
    found="$(node -p 'process.versions.node')"
    if ! node_version_ok "$found"; then
        echo "run.sh: found Node.js $found, but OpenClaw needs Node.js $NODE_NEEDED." >&2
        echo "run.sh: Get it from https://nodejs.org (the 24 LTS installer), or with nvm: nvm install 24" >&2
        exit 1
    fi
}

python_ok() {
    # Only help supports a lower minimum than the Python 3.11 model environment.
    "$1" -IS -c 'import sys; sys.exit(sys.version_info < (3, int(sys.argv[1])))' "${2:-11}" >/dev/null 2>&1
}

show_help() {
    # Never create an environment or download Python just to display argparse help.
    local interpreter
    for interpreter in python3 "$VENV_DIR/bin/python"; do
        if python_ok "$interpreter" 9; then
            exec "$interpreter" -BS launcher.py --help
        fi
    done
    if command -v uv >/dev/null 2>&1 && interpreter="$(uv python find --offline '>=3.9' 2>/dev/null)"; then
        exec "$interpreter" -BS launcher.py --help
    fi
    die "Help needs an installed Python 3.9 or newer. For cloud options run ./run.sh --cloud --help."
}

ensure_venv() {
    # Never install into the base interpreter through a broken or partial .venv.
    if [ ! -e "$VENV_DIR" ] && [ ! -L "$VENV_DIR" ]; then
        if command -v uv >/dev/null 2>&1; then
            uv venv --python "$PYTHON_VERSION_FOR_UV" "$VENV_DIR"
        elif python_ok python3; then
            python3 -m venv "$VENV_DIR"
        else
            die "Install Python 3.11 or newer, or uv (https://docs.astral.sh/uv/)."
        fi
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
        say "installing model packages into $VENV_DIR (the first run downloads several GB)"
        set -- -r requirements.txt
    fi
    if command -v uv >/dev/null 2>&1; then
        uv pip install --python "$VENV_DIR/bin/python" "$@"
    else
        "$VENV_DIR/bin/python" -m pip install --disable-pip-version-check "$@"
    fi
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
    npm ci --no-audit --no-fund
    openclaw_ready || die "npm did not finish installing OpenClaw. Check npm settings and retry."
}

# Inspect whole options only. Anything after -- is positional, even a model named --list.
mode=full
for arg in "$@"; do
    case "$arg" in
        --) break ;;
        -h|--help) show_help ;;
        --browse|--browse=*|--list|--list-benchmarks) mode=menu ;;
    esac
done
if [ "$mode" = full ]; then check_node; fi
build_venv "$mode"
if [ "$mode" = full ]; then install_openclaw; fi
exec "$VENV_DIR/bin/python" launcher.py "$@"
