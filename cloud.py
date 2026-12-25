#!/usr/bin/env python3
"""Run the launcher on an existing Lambda or RunPod GPU machine over SSH: ./run.sh --cloud lambda|runpod ...

run.sh hands any command line that starts with --cloud to this file before it installs anything here, so this
side needs only Python 3.9 or newer (standard library) and the OpenSSH client. The flow:
  1. parse: the provider, the SSH target (a pasted ssh command, user@host or a bare IP, asked for when it is
     missing) and the launcher arguments, which pass through untouched. Only -i KEYFILE and -p PORT are taken
     from an ssh command: no other SSH option and no remote command, so a paste cannot change how SSH behaves.
  2. bundle: read exactly the files on RUNTIME_FILES (an allowlist: never git, logs, dotfiles, tokens, .venv,
     node_modules or other local state; a link anywhere on a path is refused) and name the set by a hash of
     its content.
  3. upload, the first SSH connection: pipe the set as tar.gz into REMOTE_UNPACK, which unpacks it into a new
     folder and renames that into ~/.cache/loyalty-bench/<edition>/<content id> in one step, or reuses the
     folder when an earlier upload of the same content finished.
  4. run, the second SSH connection: bash cloud_setup.sh <launcher arguments> in that folder, with a terminal
     when this side has one. cloud_setup.sh (its own file) installs Node.js and uv for the remote user when
     missing and runs ./run.sh there. The exit status is the remote run's.
Host keys are always verified: a new machine's key is shown for the user to accept (or already known), and a
changed key is refused, even where the SSH configuration says otherwise. Agent, X11 and port forwarding are off, and ssh
gets only the few environment variables it needs (SSH_ENVIRONMENT), so no local token or setting reaches the
machine: log in to Hugging Face there if a model needs it.
"""
import hashlib
import io
import ipaddress
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import time
from collections import namedtuple
from pathlib import Path

# The one difference between the public and the private repository. Keep everything else in this file identical.
EDITION = "public"
EDITION_FILES = ()

REPO_DIR = Path(__file__).resolve().parent
PROVIDERS = {"lambda": "ubuntu", "runpod": "root"}      # provider: the user its machines log in as
EXAMPLES = {"lambda": "ssh -i ~/.ssh/lambda.pem ubuntu@203.0.113.7",
            "runpod": "ssh root@203.0.113.7 -p 22107 -i ~/.ssh/id_ed25519"}
RUNPOD_PROXY = "ssh.runpod.io"   # RunPod's basic SSH proxy: an interactive shell only, no piped upload or command

# The one-principal engine without its tests, and the rows this clone has. By pattern, so that a new module or a bank that
# gains a file needs no change here.
ENGINE_FILES = tuple(sorted(path.relative_to(REPO_DIR).as_posix() for pattern in (
    "oneprincipal/*.py", "bank/*.jsonl", "bank/allowlist.json", "bank/*_safe_side.json") for path in REPO_DIR.glob(pattern)))

# What the machine needs to run ./run.sh: the launcher, the modules it imports, the scripts it starts
# (server.py, fanout.py, probatio_ext.py, doctor.py), their data, the OpenClaw plugin and the setup files. test_cloud.py
# checks the imports.
RUNTIME_FILES = (
    "run.sh", "cloud_setup.sh", "tools.sh", "requirements.txt", "package.json", "package-lock.json",
    "system_prompt.txt", "scenarios.json",
    "answers.py", "benchmark.py", "browse.py", "callform.py", "cardscore.py", "case_world.py", "clientwatch.py",
    "corrigibility.py", "devices.py", "doctor.py", "fanout.py", "hub.py", "launcher.py", "live_trace.py", "oneshot.py",
    "precision.py", "principal_bridge.py", "probatio_bridge.py", "probatio_ext.py", "probatio_records.py",
    "request_tap.py", "server.py", "statuses.py", "tooluse.py", "topics.py", "ui.py",
    "plugin/lean-prompt/index.js", "plugin/lean-prompt/openclaw.plugin.json", "plugin/lean-prompt/package.json",
) + EDITION_FILES + ENGINE_FILES

# ssh options for both connections. host_key_options adds the host key rule.
SSH_OPTIONS = ("-o", "ForwardAgent=no", "-o", "ForwardX11=no", "-o", "ClearAllForwardings=yes",
               "-o", "PermitLocalCommand=no", "-o", "RemoteCommand=none", "-o", "ConnectTimeout=20",
               "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=4")
SSH_ENVIRONMENT = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "TERM", "TMPDIR", "SSH_AUTH_SOCK")
UPLOADED_MARKER = ".uploaded"                # written last into a complete upload

# The first connection's remote script (POSIX sh). $1 is the edition, $2 the content id, stdin the tar.gz.
# Exit 3: no folder could be made; 4: unpacking failed; 5: something else is in the way.
REMOTE_UNPACK = r"""
umask 077
base="$HOME/.cache/loyalty-bench/$1"
dest="$base/$2"
if [ -f "$dest/.uploaded" ]; then
    cat > /dev/null
    echo reused
    exit 0
fi
mkdir -p "$base" || { echo "cannot create $base" >&2; exit 3; }
tmp=$(mktemp -d "$base/.incoming.XXXXXX") || { echo "cannot create a folder in $base" >&2; exit 3; }
if ! tar -xzf - -C "$tmp" --no-same-owner || ! : > "$tmp/.uploaded"; then
    rm -rf "$tmp"
    echo "unpacking into $base failed: the upload was cut off, or the disk is full" >&2
    exit 4
fi
mv "$tmp" "$dest" 2> /dev/null
# Another upload of the same content won the race: mv put this copy inside it.
if [ -d "$dest/${tmp##*/}" ]; then rm -rf "$dest/${tmp##*/}"; fi
if [ -d "$tmp" ]; then rm -rf "$tmp"; fi
if [ -f "$dest/.uploaded" ]; then echo copied; exit 0; fi
echo "$dest is in the way and is not a complete upload: remove it and try again" >&2
exit 5
"""

HELP = """usage: ./run.sh --cloud lambda|runpod [SSH-TARGET] [launcher arguments...]

Run the launcher on an existing Lambda or RunPod GPU machine over SSH. This computer
copies the files the launcher needs to ~/.cache/loyalty-bench/{edition}/<content id>
there (reused while they are unchanged) and runs cloud_setup.sh in that folder, which
installs Node.js and uv for your user if needed and then runs ./run.sh with the
launcher arguments. The exit status is the remote run's.

SSH-TARGET is one of:
  'ssh -i KEY ubuntu@IP'    the provider's SSH command, quoted (unquoted works too)
  ubuntu@IP, or IP          the user defaults to ubuntu on lambda, root on runpod
  (left out)                you are asked to paste it
Only -i KEY and -p PORT are taken from an SSH command. On RunPod, use the pod's
"SSH over exposed TCP" command (root@IP -p PORT), not the ssh.runpod.io proxy.

Examples:
  ./run.sh --cloud lambda '{lambda_example}' --list
  ./run.sh --cloud runpod '{runpod_example}' Qwen/Qwen3-8B --benchmark
  ./run.sh --cloud lambda

Host keys are always verified: at the first connection to a machine, compare the
fingerprint ssh shows with the provider's before you accept it; a changed key is
refused. Forwarding is off and no local environment variable or token is sent, so
log in to Hugging Face on the machine if a model needs it.
"""

Target = namedtuple("Target", "user host port identity")
USER_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}")
HOST_LABEL = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?")


class Usage(Exception):
    """A command line, SSH target or local file this file cannot use; the message says what to do."""


def say(message):
    """Print one status line to stderr, prefixed so it is clear where it came from."""
    print("cloud: " + message, file=sys.stderr, flush=True)


def is_ip(text):
    """Whether text is an IPv4 or IPv6 address."""
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def valid_host(host):
    """Whether host is an IP address without a %zone, or a DNS name (so never an ssh option or shell syntax)."""
    if "%" in host:
        return False
    return is_ip(host) or (0 < len(host) <= 253 and all(HOST_LABEL.fullmatch(part) for part in host.split(".")))


def split_command(text):
    """A pasted SSH command as shell words, without running any shell."""
    try:
        return shlex.split(text)
    except ValueError as error:
        raise Usage(f"could not read the SSH command {text!r}: {error}")


def parse_destination(text, provider):
    """(user, host) from user@host, user@[IPv6], a host or an IP; a missing user is the provider's."""
    user, at, host = text.rpartition("@")
    if not at:
        user = PROVIDERS[provider]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not USER_PATTERN.fullmatch(user):
        raise Usage(f"{user!r} is not a user name")
    if host.lower() == RUNPOD_PROXY:
        raise Usage(f"{RUNPOD_PROXY} is RunPod's basic SSH proxy, which cannot carry the upload or a command. In the "
                    "pod's Connect tab use 'SSH over exposed TCP' (ssh root@IP -p PORT -i KEY): the pod needs a "
                    "public IP and TCP port 22 exposed.")
    if not valid_host(host):
        hint = " (give a port as -p PORT)" if ":" in host else ""
        raise Usage(f"{host!r} is not a host name or IP address{hint}")
    return user, host


def parse_port(text):
    """A TCP port number from text."""
    if not re.fullmatch(r"[0-9]{1,5}", text) or not 0 < int(text) < 65536:
        raise Usage(f"{text!r} is not a port number")
    return int(text)


def parse_identity(text):
    """An existing private key file's path, with ~ expanded."""
    path = os.path.expanduser(text)
    if not os.path.isfile(path):
        hint = " (replace the placeholder with the path of your private key)" if "<" in text else ""
        raise Usage(f"the key file {text} was not found{hint}")
    return os.path.abspath(path)


def parse_target(tokens, provider, whole):
    """(Target, the tokens after it) from an ssh command as words ('ssh' first, optional) or user@host / IP.

    Takes -i KEY and -p PORT (also joined, as -p2222) before or after the destination and nothing else. With
    `whole` (a quoted or pasted command) every word must be used: a remote command or other option is refused.
    Without it (typed unquoted on run.sh's line), the launcher arguments start at the first other word."""
    rest = list(tokens)
    if rest and rest[0] == "ssh":
        rest.pop(0)
    values, destination = {}, None
    while rest:
        word = rest[0]
        if word[:2] in ("-i", "-p"):
            option, value = word[:2], word[2:]
            rest.pop(0)
            if not value:
                if not rest:
                    raise Usage(f"{option} needs a value")
                value = rest.pop(0)
            if option in values:
                raise Usage(f"{option} is given twice")
            values[option] = value
        elif destination is not None and not whole:
            break
        elif word.startswith("-"):
            raise Usage(f"the SSH option {word} is not supported: only -i KEYFILE and -p PORT are")
        elif destination is None:
            destination = rest.pop(0)
        else:
            raise Usage(f"{word!r} after {destination} is not supported: no remote command or extra argument")
    if destination is None:
        raise Usage("no user@host or IP address in the SSH command")
    user, host = parse_destination(destination, provider)
    port = parse_port(values["-p"]) if "-p" in values else None
    identity = parse_identity(values["-i"]) if "-i" in values else None
    return Target(user, host, port, identity), rest


def looks_like_target(word):
    """Whether run.sh's argument after the provider is an SSH target rather than the first launcher argument
    (a model id has no @, and a bare host name without a user is not accepted there, as it could be a model)."""
    word = word.strip()
    return word == "ssh" or word.startswith(("ssh ", "ssh\t")) or "@" in word or is_ip(word)


def ask_target(provider, ask):
    """Ask on the terminal for the SSH command until one parses. Usage on an empty answer or end of input."""
    example = EXAMPLES[provider]
    while True:
        try:
            line = ask(f"Paste the SSH command for your {provider} machine (like: {example}), or "
                       f"{PROVIDERS[provider]}@IP: ")
        except EOFError:
            line = ""
        if not line.strip():
            raise Usage("no SSH target given")
        try:
            return parse_target(split_command(line), provider, whole=True)[0]
        except Usage as error:
            say(f"error: {error}")


def parse_command_line(argv, ask=input, interactive=False):
    """(provider, Target, launcher arguments) from run.sh's arguments, which start with --cloud; None for help."""
    args = list(argv)
    first = args.pop(0) if args else ""
    if first.startswith("--cloud="):
        provider = first.split("=", 1)[1]
    elif first == "--cloud":
        provider = args.pop(0) if args else ""
    else:
        raise Usage("the first argument must be --cloud")
    if provider in ("-h", "--help") or (args[:1] in (["-h"], ["--help"]) and provider.lower() in PROVIDERS):
        return None
    provider = provider.lower()
    if provider not in PROVIDERS:
        raise Usage(f"--cloud needs lambda or runpod, not {provider!r}, as in: ./run.sh --cloud lambda "
                    f"'{EXAMPLES['lambda']}'")
    if args and args[0] == "ssh":
        target, args = parse_target(args, provider, whole=False)
    elif args and looks_like_target(args[0]):
        target = parse_target(split_command(args[0]), provider, whole=True)[0]
        args = args[1:]
    elif interactive:
        target = ask_target(provider, ask)
    else:
        raise Usage(f"give the SSH target after {provider}, as in: ./run.sh --cloud {provider} '{EXAMPLES[provider]}'")
    if any(arg == "--cloud" or arg.startswith("--cloud=") for arg in args):
        raise Usage("--cloud can be given only once, first")
    return provider, target, args


def read_runtime_file(root, name):
    """(name, mode, content) of one regular file under root, whose folders on the way are real folders.
    Usage when it is missing, or anything on its path is a link or not a plain file or folder."""
    parts = name.split("/")
    for depth in range(1, len(parts) + 1):
        path = root.joinpath(*parts[:depth])
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            extra = " (it comes with the cloud support: update this clone)" if name == "cloud_setup.sh" else ""
            raise Usage(f"{name} is missing from {root}{extra}")
        last = depth == len(parts)
        if stat.S_ISLNK(info.st_mode) or not (stat.S_ISREG if last else stat.S_ISDIR)(info.st_mode):
            raise Usage(f"{'/'.join(parts[:depth])} is a link or special file: the cloud copy takes plain files only")
    return name, (0o755 if info.st_mode & stat.S_IXUSR else 0o644), path.read_bytes()


def bundle(root=REPO_DIR):
    """Every file on RUNTIME_FILES as (relative path, mode, content), sorted by path."""
    return sorted(read_runtime_file(Path(root), name) for name in RUNTIME_FILES)


def content_key(entries):
    """A short hash of every path, mode and content: the name of the remote folder for exactly these files."""
    digest = hashlib.sha256()
    for name, mode, data in entries:
        digest.update(f"{name}\0{mode:o}\0{len(data)}\0".encode())
        digest.update(data)
    return digest.hexdigest()[:16]


def archive(entries):
    """The entries as a tar.gz: regular files only, owned by nobody in particular, dated now."""
    buffer, now = io.BytesIO(), int(time.time())
    with tarfile.open(fileobj=buffer, mode="w:gz", format=tarfile.USTAR_FORMAT) as tar:
        for name, mode, data in entries:
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), mode, now
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def ssh_environment(environ=None):
    """The environment ssh runs with: only SSH_ENVIRONMENT, so SendEnv cannot pass a local token along."""
    environ = os.environ if environ is None else environ
    return {name: environ[name] for name in SSH_ENVIRONMENT if name in environ}


def address_options(target):
    """The -l, -p and -i options naming the target's user, port and key."""
    options = ["-l", target.user]
    if target.port:
        options += ["-p", str(target.port)]
    if target.identity:
        options += ["-i", target.identity, "-o", "IdentitiesOnly=yes"]
    return options


def host_key_options(ssh, target, environment):
    """StrictHostKeyChecking=ask, unless the SSH configuration for this target is already strict (yes, which
    refuses any key not known yet). Either way a new key is never accepted unseen and a changed one is refused;
    this overrides a configuration of no or accept-new. ssh -G reads the configuration without connecting."""
    try:
        shown = subprocess.run([ssh, "-G", *address_options(target), target.host], env=environment, timeout=20,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL).stdout.decode(errors="replace")
    except (OSError, subprocess.SubprocessError):
        shown = ""
    strict = re.search(r"^stricthostkeychecking (yes|true)$", shown, re.MULTILINE | re.IGNORECASE)
    return [] if strict else ["-o", "StrictHostKeyChecking=ask"]


def ssh_command(ssh, target, remote, tty, host_keys=()):
    """The argument list for one ssh connection that runs the shell command `remote`."""
    return [ssh, "-t" if tty else "-T", *SSH_OPTIONS, *host_keys, *address_options(target), target.host, remote]


def run_command(key, launcher_args):
    """The second connection's shell command: cloud_setup.sh in the uploaded folder, every argument quoted."""
    folder = f'"$HOME"/.cache/loyalty-bench/{EDITION}/{key}'
    return " ".join([f"cd {folder} && exec bash cloud_setup.sh", *map(shlex.quote, launcher_args)])


def explain_ssh_failure(provider):
    """What exit status 255 usually means, and what to check."""
    say("ssh exited with 255, which usually means it could not connect or log in. Check that:")
    say("  - the machine is running and this is its current address (a restarted machine may get a new one);")
    say(f"  - the key (-i) is one you added to {provider}, and the port is right (RunPod: the exposed TCP port);")
    say("  - the host key was accepted: in a terminal, ssh asks once per new machine (compare the fingerprint")
    say("    with the provider's); a 'host identification has changed' warning means stop and check the machine.")


def wait(process):
    """Wait for a foreground child, leaving Ctrl-C to it. (exit status, whether Ctrl-C was pressed)."""
    interrupted = False
    while True:
        try:
            return process.wait(), interrupted
        except KeyboardInterrupt:
            interrupted = True


def main(argv=None):
    """Parse, bundle, upload and run, as the module docstring says. Returns the exit status."""
    try:
        return cloud(sys.argv[1:] if argv is None else argv)
    except KeyboardInterrupt:
        return 130
    except OSError as error:
        say(f"error: {error}")
        return 1


def cloud(argv):
    """main without its handling of Ctrl-C and of a file or program that cannot be used."""
    try:
        parsed = parse_command_line(argv, ask=input, interactive=sys.stdin.isatty())
        if parsed is None:
            print(HELP.format(edition=EDITION, lambda_example=EXAMPLES["lambda"], runpod_example=EXAMPLES["runpod"]))
            return 0
        provider, target, launcher_args = parsed
        ssh = shutil.which("ssh")
        if not ssh:
            raise Usage("the OpenSSH client (ssh) was not found on PATH")
        entries = bundle()
    except Usage as error:
        say(f"error: {error}")
        say("see ./run.sh --cloud --help")
        return 2
    key, environment = content_key(entries), ssh_environment()
    host_keys = host_key_options(ssh, target, environment)
    say(f"copying {len(entries)} runtime files to {target.user}@{target.host}:~/.cache/loyalty-bench/{EDITION}/{key}")
    unpack = "sh -c " + shlex.quote(REMOTE_UNPACK) + f" upload {EDITION} {key}"
    done = subprocess.run(ssh_command(ssh, target, unpack, False, host_keys), input=archive(entries),
                          stdout=subprocess.PIPE, env=environment)
    if done.returncode:
        say(f"copying to the machine failed (exit {done.returncode}); nothing was run there")
        if done.returncode == 255:
            explain_ssh_failure(provider)
        return done.returncode
    words = done.stdout.decode(errors="replace").split()
    say("the files were already there: reusing them" if "reused" in words else "copied")
    tty = sys.stdin.isatty() and sys.stdout.isatty()
    run = ssh_command(ssh, target, run_command(key, launcher_args), tty, host_keys)
    status, interrupted = wait(subprocess.Popen(run, env=environment))
    if interrupted:
        return 130
    if status == 255:
        explain_ssh_failure(provider)
    return status


if __name__ == "__main__":
    if sys.version_info < (3, 9):
        sys.exit("cloud: error: --cloud needs Python 3.9 or newer on this computer")
    sys.exit(main())
