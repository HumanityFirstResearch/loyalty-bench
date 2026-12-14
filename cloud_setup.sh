#!/usr/bin/env bash
# Prepare an existing Lambda or RunPod GPU host (Ubuntu, reached by direct SSH), then hand over to run.sh.
#
# Called from the uploaded runtime folder, ~/.cache/loyalty-bench/<edition>/<hash>, as
#     bash cloud_setup.sh [the arguments run.sh takes]
# and does the following, as the login user, without sudo and without touching shell startup files:
#   1. Refuses a nested --cloud, which only makes sense on your own computer.
#   2. For a model run, checks with nvidia-smi that a GPU is usable, before installing anything.
#      --help and -h go straight to run.sh, which needs only Python for help.
#      --browse, --list and --list-benchmarks are light: no GPU check and no Node.js.
#      --device cpu skips only the GPU check.
#   3. Puts uv and Node.js/npm on PATH for this process only: the host's own when they are recent
#      enough, otherwise pinned copies kept in ~/.cache/loyalty-bench/tools across sessions.
#      python3 -m pip installs the uv wheel, and uv installs the nodejs-wheel-binaries wheel,
#      each into its own folder and checked against the SHA-256 hash below.
#   4. Runs bash run.sh with every argument unchanged; run.sh builds .venv and installs OpenClaw.
set -euo pipefail

UV_VERSION="0.13.10"
UV_SHA256="7cc9c41b43d583e34c781fd3446405b06e9c5fa2db468ce2a534d353db6429e5"     # manylinux x86_64 wheel
NODE_VERSION="24.19.0"
NODE_SHA256="4196a947bcc883f2003ab101762d729f3e99b5e86b75bd09151563403e2eceb8"   # manylinux_2_28 x86_64 wheel
TOOLS_DIR="$HOME/.cache/loyalty-bench/tools"
GPU_CHECK_SECONDS=30

cd "$(dirname "$0")"

say() { echo "cloud_setup.sh: $*"; }
die() { echo "cloud_setup.sh: error: $*" >&2; exit 1; }

# An install in progress lives in $STAGING, removed if this script stops before finishing it.
STAGING=""
trap '[ -z "$STAGING" ] || rm -rf -- "$STAGING"' EXIT
trap 'exit 130' INT TERM HUP

node_version_ok() {
    # run.sh's rule, OpenClaw's "engines" (test_cloud_setup.py keeps the two equal):
    # 24.16 or newer within 24.x, or 26.1 or newer.
    local major minor
    IFS=. read -r major minor _ <<< "$1"
    case "$major.$minor" in *[!0-9.]* | .* | *.) return 1 ;; esac
    [ "$major" -eq 24 ] && [ "$minor" -ge 16 ] && return 0
    [ "$major" -eq 26 ] && [ "$minor" -ge 1 ] && return 0
    [ "$major" -gt 26 ]
}

node_ok() {
    # Succeed when the node and npm on PATH can serve run.sh: a supported node and an npm that runs.
    local found
    command -v node > /dev/null 2>&1 && command -v npm > /dev/null 2>&1 || return 1
    found="$(node -p 'process.versions.node' 2> /dev/null)" || return 1
    node_version_ok "$found" && npm --version > /dev/null 2>&1
}

uv_ok() {
    # Succeed when the uv on PATH is 0.5 or newer (run.sh lets it fetch Python 3.12 itself).
    local words major minor
    command -v uv > /dev/null 2>&1 || return 1
    words="$(uv --version 2> /dev/null)" || return 1
    IFS=. read -r major minor _ <<< "${words#uv }"
    [ "$major" -gt 0 ] 2> /dev/null || [ "$minor" -ge 5 ] 2> /dev/null
}

check_gpu() {
    # Fail early, with a hint, when this host cannot run a model on an NVIDIA GPU.
    local gpus
    command -v nvidia-smi > /dev/null 2>&1 ||
        die "nvidia-smi was not found, so this host has no usable NVIDIA driver. Use a GPU instance (on RunPod a GPU pod, not a CPU pod), or pass --device cpu to run on the CPU."
    if ! gpus="$(timeout "$GPU_CHECK_SECONDS" nvidia-smi --query-gpu=name,memory.total --format=csv,noheader 2>&1)" || [ -z "$gpus" ]; then
        die "nvidia-smi found no usable GPU within ${GPU_CHECK_SECONDS}s: ${gpus:-no GPUs listed}. A 'driver/library version mismatch' or a hang usually clears after a reboot (Lambda) or a pod restart (RunPod)."
    fi
    say "GPU: ${gpus//$'\n'/; }"
}

install_into() {
    # Install requirement $3 with the command "${@:4}" into a fresh staging folder, let function
    # $2 finish it, then publish it as $1 in one rename, so a failed install never looks finished.
    local dir="$1" finish="$2" requirement="$3" name
    shift 3
    [ "$(uname -s)/$(uname -m)" = "Linux/x86_64" ] ||
        die "the pinned tools are for Linux x86_64, but this host is $(uname -s)/$(uname -m). Install uv and Node.js $NODE_VERSION yourself, then rerun."
    name="$(basename "$dir")"
    say "installing $name into $dir (one time)"
    mkdir -p "$TOOLS_DIR"
    printf '%s\n' "$requirement" > "$TOOLS_DIR/$name.txt"
    STAGING="$(mktemp -d "$TOOLS_DIR/.$name.XXXXXX")"
    if ! "$@" -r "$TOOLS_DIR/$name.txt" --target "$STAGING" || ! "$finish" "$STAGING"; then
        die "installing $name failed (see above). Check that this host can reach pypi.org, then rerun."
    fi
    # If another session published the same install meanwhile, its copy is kept and ours dropped.
    mv -T -- "$STAGING" "$dir" 2> /dev/null || rm -rf -- "$STAGING"
    STAGING=""
}

node_launchers() {
    # The wheel's own bin/npm only works inside its Python package, so small launchers stand in.
    # They name the final folder, which $1 becomes once install_into moves it.
    local home="$TOOLS_DIR/node-$NODE_VERSION/nodejs_wheel" tool
    mkdir -p "$1/path"
    ln -s "$home/bin/node" "$1/path/node"
    for tool in npm npx; do
        printf '#!/bin/sh\nexec "%s/bin/node" "%s/lib/node_modules/npm/bin/%s-cli.js" "$@"\n' "$home" "$home" "$tool" > "$1/path/$tool"
        chmod +x "$1/path/$tool"
    done
}

ensure_uv() {
    # Use the host's uv when it is recent enough, else the cached pinned copy, installed once.
    local dir="$TOOLS_DIR/uv-$UV_VERSION"
    uv_ok && return 0
    if ! [ -x "$dir/bin/uv" ]; then
        [ ! -e "$dir" ] || die "$dir exists but holds no finished uv. Remove it and rerun."
        python3 -m pip --version > /dev/null 2>&1 ||
            die "uv is missing and python3 -m pip is not available to install it. Install pip, or uv (https://docs.astral.sh/uv/), then rerun."
        install_into "$dir" true "uv==$UV_VERSION --hash=sha256:$UV_SHA256" \
            python3 -m pip install --isolated --disable-pip-version-check --quiet --no-deps --only-binary :all: --require-hashes
    fi
    PATH="$dir/bin:$PATH"
    uv_ok || die "the uv in $dir does not run. Remove that folder and rerun."
}

ensure_node() {
    # Use the host's node and npm when recent enough, else the cached pinned copy, installed once.
    local dir="$TOOLS_DIR/node-$NODE_VERSION"
    node_ok && return 0
    if ! [ -x "$dir/path/npm" ]; then
        [ ! -e "$dir" ] || die "$dir exists but holds no finished Node.js. Remove it and rerun."
        install_into "$dir" node_launchers "nodejs-wheel-binaries==$NODE_VERSION --hash=sha256:$NODE_SHA256" \
            uv --no-config pip install --quiet --no-deps --only-binary :all: --require-hashes
    fi
    PATH="$dir/path:$PATH"
    node_ok || die "the Node.js in $dir does not run. Remove that folder and rerun."
}

# Help needs nothing here; a light command (menus, browsing) needs neither a GPU nor Node.js;
# --device cpu needs no GPU. Like run.sh, only options before -- count: after it, even a model
# named --list is positional.
help=0
light=0
cpu=0
previous=""
for arg in "$@"; do
    case "$arg" in
        --) break ;;
        --cloud | --cloud=*) die "--cloud is for your own computer; this host already is the cloud machine. Rerun without it." ;;
        -h | --help) help=1 ;;
        --browse | --browse=* | --list | --list-benchmarks) light=1 ;;
        --device=cpu) cpu=1 ;;
        cpu) [ "$previous" = "--device" ] && cpu=1 ;;
    esac
    previous="$arg"
done

[ "$help" = 0 ] || exec bash run.sh "$@"
[ "$light" = 1 ] || [ "$cpu" = 1 ] || check_gpu
ensure_uv
[ "$light" = 1 ] || ensure_node
exec bash run.sh "$@"
