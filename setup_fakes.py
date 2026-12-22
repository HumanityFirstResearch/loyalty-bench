"""Stand-ins for what tools.sh downloads, shared by test_cloud_setup.py and test_run_sh.py.

A test host gets a fake curl that copies files from a local folder, a small wheel holding a fake uv, small archives
holding a fake Node.js, and a copy of tools.sh whose pinned hashes are theirs. Everything else is the real script: the
version rules, the hash check, the unpacking and the one-rename publish all run as they do for a user, offline.
"""
import hashlib
import io
import os
import re
import shutil
import stat
import tarfile
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOLS = HERE / "tools.sh"
UV_PINNED, NODE_PINNED = "0.13.10", "24.24.0"
# One pin of tools.sh's pinned_file: the URL's last part and the hash on the next line.
PIN = re.compile(r'(/(?P<name>[^/\s"]+\.(?:whl|tar\.gz))" \\\n\s+")(?P<hash>[0-9a-f]{64})(?= \d+")')

# FAKE_CURL_FAIL names a part of the URL whose download fails.
FAKE_CURL = """#!/bin/sh
echo "$*" >> "$RECORD/curl.log"
[ -z "${FAKE_CURL_FAIL:-}" ] || case "$*" in *"$FAKE_CURL_FAIL"*) echo "curl: (7) fake failure" >&2; exit 7 ;; esac
prev=""
for a in "$@"; do [ "$prev" != --output ] || out=$a; prev=$a; done
exec cp "$FAKES/${prev##*/}" "$out"
"""

# Makes a real, empty .venv when asked to, and only records an install.
FAKE_UV = """#!/bin/sh
[ "$1" != --version ] || { echo "uv {version} (fake 2026-11-24)"; exit 0; }
echo "$0 $*" >> "$RECORD/uv.log"
[ "$1" != venv ] || { for folder in "$@"; do :; done; exec python3 -m venv --without-pip --symlinks "$folder"; }
"""

# As npm, records the call and leaves the tree package-lock.json asks for when the test has put one in $FAKES.
FAKE_NODE = """#!/bin/sh
case "$1" in
  -p) echo "{version}" ;;
  */bin/npm) shift; echo "npm via $0 $*"; echo "$*" >> "$RECORD/npm.log"
    if [ "$1" = ci ] && [ -d "$FAKES/node_modules" ]; then cp -R "$FAKES/node_modules" .; fi ;;
  */bin/npx) shift; echo "npx via $0 $*" ;;
  *) echo "node $*" ;;
esac
"""


def write_tool(path, text):
    """Write an executable script."""
    path.write_text(text)
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def wheel(files):
    """A wheel's bytes: a zip of {path: text}, which like a real one carries no usable executable bit."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return buffer.getvalue()


def node_archive(folder, node):
    """The official archive's shape: one folder whose bin/ has node, and npm and npx as links to their scripts."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        def add(name, text=None, link=None):
            entry = tarfile.TarInfo(f"{folder}/{name}")
            entry.mode = 0o755
            if link:
                entry.type, entry.linkname = tarfile.SYMTYPE, link
            entry.size = len(text or "")
            archive.addfile(entry, io.BytesIO((text or "").encode()))
        add("bin/node", FAKE_NODE.replace("{version}", node))
        for tool in ("npm", "npx"):
            add(f"lib/node_modules/npm/bin/{tool}-cli.js", "#!/usr/bin/env node\n")
            add(f"bin/{tool}", link=f"../lib/node_modules/npm/bin/{tool}-cli.js")
    return buffer.getvalue()


def pinned():
    """{file name: SHA-256} as tools.sh pins them."""
    return {pin["name"]: pin["hash"] for pin in PIN.finditer(TOOLS.read_text())}


def install(fakes, commands, runtime, uv=UV_PINNED, node=NODE_PINNED, real_pins=False):
    """Put the downloads in `fakes`, the fake curl in `commands` and tools.sh in `runtime`, its pins changed to the
    fakes' own hashes unless real_pins (which every fake must then fail)."""
    hashes = {}
    for name in pinned():
        data = wheel({f"uv-{uv}.data/scripts/uv": FAKE_UV.replace("{version}", uv)}) if name.startswith("uv-") else \
            node_archive(name[:-len(".tar.gz")], node)
        (fakes / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    text = TOOLS.read_text()
    if not real_pins:
        text = PIN.sub(lambda pin: pin[1] + hashes[pin["name"]], text)
    (runtime / "tools.sh").write_text(text)
    write_tool(commands / "curl", FAKE_CURL)


def link_real(names, folder):
    """Link the few real utilities the scripts use into `folder`, so nothing else on the test host is found."""
    for name in names:
        found = shutil.which(name, path="/usr/bin:/bin")
        assert found, f"{name} is needed to run these tests"
        os.symlink(found, folder / name)
