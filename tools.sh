# Node.js and uv for this clone, without a system-wide install.
#
# Sourced, never run: by run.sh on your own computer and by cloud_setup.sh on a rented GPU machine, so both
# find or fetch the two tools in exactly the same way. ensure_uv and ensure_node put a usable tool on PATH for
# the calling process only. Your own copy wins when it is recent enough. Otherwise a pinned copy is downloaded
# once into ~/.cache/loyalty-bench/tools and kept for later runs and other clones. Nothing needs sudo, and no
# shell startup file is read or changed.
#
# The pinned copies are uv's own wheel from PyPI (a zip file) and the official Node.js archive from nodejs.org.
# Each is checked against its SHA-256 before anything in it is unpacked or run. Python's standard library unpacks
# them, so neither pip nor python3-venv has to be installed.
#
# Written for bash 3.2 (the macOS default). The caller sets PROGRAM, the name its messages begin with.

UV_VERSION="0.13.10"
NODE_VERSION="24.24.0"         # OpenClaw warns at every start below 24.22.1, a security release
# What OpenClaw 2026.12.2 accepts (its package.json "engines" field); node_version_ok is the same rule as code.
NODE_NEEDED="24.16.0 or newer in the 24.x line, or 26.1.0 or newer"
TOOLS_DIR="$HOME/.cache/loyalty-bench/tools"

say() {
    # Print one status line, prefixed so it is clear where it came from.
    echo "$PROGRAM: $*"
}

die() {
    # Print an error line and stop with status 1.
    echo "$PROGRAM: error: $*" >&2
    exit 1
}

pinned_file() {
    # Print "URL SHA-256 MB" of the pinned download of tool $1 for this system. Fail when there is none.
    # The hashes are the publishers' (https://pypi.org/pypi/uv/<version>/json and
    # https://nodejs.org/dist/v<version>/SHASUMS256.txt), checked against the files themselves.
    local files="https://files.pythonhosted.org/packages" node="https://nodejs.org/dist"
    case "$1 $(uname -s)/$(uname -m)" in
        "uv Linux/x86_64")
            echo "$files/8b/99/fad906311e48fce22e4db71ee4c3df29bdb17b29eb36878f52b8dcd79237/uv-0.13.10-py3-none-manylinux_2_17_x86_64.manylinux2014_x86_64.whl" \
                "7cc9c41b43d583e34c781fd3446405b06e9c5fa2db468ce2a534d353db6429e5 18" ;;
        "uv Darwin/arm64")
            echo "$files/5b/d6/78204b698ed27b425b9660105af4b388a379b0435ea2e77e783feca3f180/uv-0.13.10-py3-none-macosx_11_0_arm64.whl" \
                "2a9ff188b442419c7aadebc445fcc1f287b25f99af50fa6d563b90cc0047b7cf 15" ;;
        "node Linux/x86_64")
            echo "$node/v24.24.0/node-v24.24.0-linux-x64.tar.gz" \
                "dde10a3a9dc4b3a942ecd0aef322dd9ed3ad869eebe7988cfba8101efd6ea937 59" ;;
        "node Darwin/arm64")
            echo "$node/v24.24.0/node-v24.24.0-darwin-arm64.tar.gz" \
                "a729e07b7a04780eaf657544ab0a6d6c25a64a06f835cbc4caf50d9fe4126e14 53" ;;
        *) return 1 ;;
    esac
}

node_version_ok() {
    # Succeed when version $1 (like 24.23.0) is in the range NODE_NEEDED describes.
    local major minor
    IFS=. read -r major minor _ <<< "$1"
    case "$major.$minor" in *[!0-9.]* | .* | *.) return 1 ;; esac
    [ "$major" -eq 24 ] && [ "$minor" -ge 16 ] && return 0
    [ "$major" -eq 26 ] && [ "$minor" -ge 1 ] && return 0
    [ "$major" -gt 26 ]
}

node_found() {
    # Print the version of the node on PATH, or nothing.
    command -v node > /dev/null 2>&1 && node -p 'process.versions.node' 2> /dev/null || true
}

node_ok() {
    # Succeed when the node and npm on PATH can serve OpenClaw: a supported node and an npm that runs.
    command -v npm > /dev/null 2>&1 && node_version_ok "$(node_found)" && npm --version > /dev/null 2>&1
}

uv_found() {
    # Print the version of the uv on PATH, or nothing.
    local words
    command -v uv > /dev/null 2>&1 && words="$(uv --version 2> /dev/null)" || return 0
    words="${words#uv }"
    echo "${words%% *}"
}

uv_ok() {
    # Succeed when the uv on PATH is 0.5 or newer, which can fetch the Python that .venv needs.
    local major minor
    IFS=. read -r major minor _ <<< "$(uv_found)"
    [ "$major" -gt 0 ] 2> /dev/null || [ "$minor" -ge 5 ] 2> /dev/null
}

python_ok() {
    # Succeed when interpreter $1 is Python 3.$2 or newer (3.11, the model environment's minimum, when not given).
    "$1" -IS -c 'import sys; sys.exit(sys.version_info < (3, int(sys.argv[1])))' "${2:-11}" > /dev/null 2>&1
}

find_python() {
    # Print an installed Python 3.9 or newer, enough for the standard library jobs (help, --doctor, unpacking a
    # tool): python3, this clone's own, or one uv knows. Downloads nothing. Fail when there is none.
    local interpreter
    for interpreter in python3 .venv/bin/python; do
        if python_ok "$interpreter" 9; then
            echo "$interpreter"
            return 0
        fi
    done
    command -v uv > /dev/null 2>&1 && uv python find --offline '>=3.9' 2> /dev/null
}

download() {
    # Save URL $1 as file $2: with curl, which has the system's certificates and draws a progress bar at a
    # terminal, else with Python $3.
    if command -v curl > /dev/null 2>&1; then
        if [ -t 2 ]; then set -- "$1" "$2" --progress-bar; else set -- "$1" "$2" --silent --show-error; fi
        curl --fail --location --retry 3 --connect-timeout 20 "$3" ${4+"$4"} --output "$2" "$1"
    else
        "$3" -I -c 'import sys, urllib.request; urllib.request.urlretrieve(sys.argv[1], sys.argv[2])' "$1" "$2"
    fi
}

unpack() {
    # Unpack the zip or tar.gz file $2 into folder $4 with Python $1, but only when its SHA-256 is $3.
    "$1" -I - "$2" "$3" "$4" << 'PY'
import hashlib
import os
import sys
import tarfile
import zipfile

path, expected, folder = sys.argv[1:]
with open(path, "rb") as file:
    found = hashlib.sha256(file.read()).hexdigest()
if found != expected:
    sys.exit(f"refused: the download's SHA-256 is {found}, but the pinned one is {expected}")
if zipfile.is_zipfile(path):
    with zipfile.ZipFile(path) as archive:
        archive.extractall(folder)
else:
    # The hash above is what makes this file trusted. tarfile's "data" filter is not used: the one in Ubuntu 22.04's
    # Python 3.10.12 refuses harmless links such as bin/npm -> ../lib/node_modules/npm/bin/npm-cli.js.
    if hasattr(tarfile, "fully_trusted_filter"):
        tarfile.TarFile.extraction_filter = staticmethod(tarfile.fully_trusted_filter)
    with tarfile.open(path) as archive:
        members = archive.getmembers()
        for member in members:      # root would otherwise restore the owner the archive was built by
            member.uid, member.gid, member.uname, member.gname = os.getuid(), os.getgid(), "", ""
        archive.extractall(folder, members)
PY
}

finish_uv() {
    # Put the unpacked wheel's uv where ensure_uv looks for it, in folder $1. zipfile drops its executable bit.
    mkdir "$1/bin" && mv "$1/uv-$UV_VERSION.data/scripts/uv" "$1/bin/uv" && chmod +x "$1/bin/uv"
}

finish_node() {
    # Give the unpacked archive's one folder (node-v24.24.0-linux-x64, say) a fixed name in folder $1.
    mv "$1/node-v$NODE_VERSION-"* "$1/node"
}

host_of() {
    # Print the host name of URL $1.
    local rest="${1#*://}"
    echo "${rest%%/*}"
}

publish() {
    # Rename the finished folder $1 to $2. When another run published $2 first, its copy stays and ours goes:
    # mv then puts ours inside it (only GNU mv has -T to refuse that), and it is removed from there.
    mv "$1" "$2" 2> /dev/null || true
    rm -rf "${2:?}/$(basename "$1")" "$1"
}

install_tool() {
    # Install tool $1 (uv or node, called $2 in messages) into folder $3 from its pinned file: download, check,
    # unpack and finish it in a staging folder, then publish that in one rename, so a stopped or failed install
    # never looks finished.
    local tool="$1" label="$2" dir="$3" pin url hash size python
    pin="$(pinned_file "$tool")" ||
        die "$label is needed, and there is no ready-made copy for $(uname -s)/$(uname -m). $(own_tool_hint "$tool")"
    [ ! -e "$dir" ] || die "$dir exists but holds no finished $label. Remove it and rerun."
    python="$(find_python)" || die "Python 3.9 or newer is needed to set up $label. Install python3, then rerun."
    read -r url hash size <<< "$pin"
    say "downloading $label into $dir ($size MB, one time)"
    mkdir -p "$TOOLS_DIR" || die "could not create $TOOLS_DIR"
    STAGING="$(mktemp -d "$TOOLS_DIR/.$(basename "$dir").XXXXXX")" || die "could not write to $TOOLS_DIR"
    trap 'rm -rf "$STAGING"' EXIT
    trap 'exit 130' INT TERM HUP
    if ! download "$url" "$STAGING/file" "$python" || ! unpack "$python" "$STAGING/file" "$hash" "$STAGING" ||
        ! rm "$STAGING/file" || ! "finish_$tool" "$STAGING"; then
        die "could not set up $label (the reason is above). Check the connection to $(host_of "$url") and the free disk space, then rerun. $(own_tool_hint "$tool")"
    fi
    publish "$STAGING" "$dir"
    trap - EXIT INT TERM HUP
}

own_tool_hint() {
    # How to install tool $1 (uv or node) yourself, the way out when no pinned copy can be used.
    case "$1" in
        uv) echo "To install it yourself: https://docs.astral.sh/uv/getting-started/installation/" ;;
        node) echo "To install it yourself: Node.js $NODE_NEEDED, from https://nodejs.org or with nvm install 24" ;;
    esac
}

ensure_uv() {
    # Put a usable uv on PATH for this process: your own, else the pinned copy, downloaded once.
    local dir="$TOOLS_DIR/uv-$UV_VERSION"
    uv_ok && return 0
    [ -x "$dir/bin/uv" ] || install_tool uv "uv $UV_VERSION" "$dir"
    PATH="$dir/bin:$PATH"
    uv_ok || die "the uv in $dir does not run. Remove that folder and rerun."
}

ensure_node() {
    # Put a usable node and npm on PATH for this process: your own, else the pinned copy, downloaded once.
    local dir="$TOOLS_DIR/node-$NODE_VERSION" found
    node_ok && return 0
    if ! [ -x "$dir/node/bin/npm" ]; then
        found="$(node_found)"
        [ -z "$found" ] || say "your Node.js $found cannot run OpenClaw, which needs $NODE_NEEDED. It stays as it is; this tool gets its own copy."
        install_tool node "Node.js $NODE_VERSION" "$dir"
    fi
    PATH="$dir/node/bin:$PATH"
    node_ok || die "the Node.js in $dir does not run. Remove that folder and rerun."
}

tool_state() {
    # Tell --doctor about tool $1 (uv or node) without changing anything, as "STATE VERSION FOUND":
    #   own      yours is used (VERSION)
    #   kept     the pinned copy is here already
    #   fetch    the next run that needs it downloads the pinned copy
    #   missing  there is no usable one, and no pinned copy for this system
    # FOUND is the version of yours when it is there but cannot be used, else "none".
    local tool="$1" pinned kept found
    case "$tool" in
        uv) pinned="$UV_VERSION" kept="$TOOLS_DIR/uv-$UV_VERSION/bin/uv" ;;
        node) pinned="$NODE_VERSION" kept="$TOOLS_DIR/node-$NODE_VERSION/node/bin/npm" ;;
    esac
    found="$("${tool}_found")"
    if "${tool}_ok"; then echo "own $found none"
    elif [ -x "$kept" ]; then echo "kept $pinned ${found:-none}"
    elif pinned_file "$tool" > /dev/null; then echo "fetch $pinned ${found:-none}"
    else echo "missing $pinned ${found:-none}"
    fi
}
