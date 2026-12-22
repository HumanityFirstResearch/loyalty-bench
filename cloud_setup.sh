#!/usr/bin/env bash
# Prepare an existing Lambda or RunPod GPU host (Ubuntu, reached by direct SSH), then hand over to run.sh.
#
# Called from the uploaded runtime folder, ~/.cache/loyalty-bench/<edition>/<hash>, as
#     bash cloud_setup.sh [the arguments run.sh takes]
# and does the following, as the login user, without sudo and without touching shell startup files:
#   1. Refuses a nested --cloud, which only makes sense on your own computer.
#   2. For a model run, checks with nvidia-smi that a GPU is usable, before installing anything.
#      --help, -h and --doctor go straight to run.sh, which needs only Python for them.
#      --browse, --list and --list-benchmarks are light: no GPU check and no Node.js.
#      --device cpu skips only the GPU check.
#   3. Puts uv and Node.js/npm on PATH for this process only: the host's own when they are recent
#      enough, otherwise pinned copies kept in ~/.cache/loyalty-bench/tools across sessions (tools.sh,
#      which run.sh uses the same way on your own computer).
#   4. Runs bash run.sh with every argument unchanged; run.sh builds .venv and installs OpenClaw.
set -euo pipefail

PROGRAM="cloud_setup.sh"       # what tools.sh starts its messages with
GPU_CHECK_SECONDS=30

cd "$(dirname "$0")"

. ./tools.sh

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

# Help and --doctor need nothing here; a light command (menus, browsing) needs neither a GPU nor Node.js;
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
        -h | --help | --doctor) help=1 ;;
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
