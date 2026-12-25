"""The list of every file that decides what is asked and how a reply is read: files.json, {path: sha256}. These are the rows, core parts and
scorers of the sets, and the program itself with its engine. A path is written as places.py says, wherever the file lies.

    python3 -m runner files --check    say which files here are not those of the list
    python3 -m runner files            where the sets are made: write the list, from the last commit and never from the disk

`run` compares the set's files and the program's with the list before it asks, and `get` compares what it fetched. `score`, `table` and
`compare` compare the scorer and the program again, and the hashes of the rows that the run wrote down; they do not open the rows. A swapped
answer key therefore stops a run, and a run that was asked from it has no score.
"""
import fnmatch
import hashlib
import json
import subprocess

from oneprincipal.run import RunError, write_whole

from . import places

LIST = places.RUNNER / "files.json"
EARLIER = places.RUNNER / "earlier.json"                                     # {path: [sha256]}: the same rows under an earlier version number
ROWS = ("data/*.jsonl", "national/test/*.jsonl", "core*.json")              # what is asked, and which part of it
READERS = ("scorer/*.py", "party_names.py")                                 # a set's own code for asking and reading
# What every set is asked and scored with. Of common/ only what the runner loads: the rest makes sets and cards, and a change there says
# nothing about a run. A test sees to it that nothing loaded is missing here.
PROGRAM = ("engine/COMMIT", "engine/oneprincipal/*.py", "runner/*.py", "runner/taken.json", *(f"common/{name}.py" for name in (
    "answers", "asked_form", "errand_forms", "errand_runs", "forms", "reading", "release", "seats", "templates", "two_people", "world")))


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def belongs(path, patterns):
    """Whether a path below new/ is one of these files of its set."""
    return path.startswith("new/") and any(fnmatch.fnmatch(path.split("/", 2)[-1], pattern) for pattern in patterns)


def is_program(path):
    """Whether this is a file of the program itself. A pattern does not reach into folders below it, such as tests/."""
    return any(path.count("/") == pattern.count("/") and fnmatch.fnmatch(path, pattern) for pattern in PROGRAM)


def git(*arguments):
    done = subprocess.run(["git", *arguments], cwd=places.PARTS, capture_output=True)
    if done.returncode:
        raise RunError(f"the list of files is made from a git checkout: {done.stderr.decode().strip()}")
    return done.stdout


def committed():
    """{path: sha256} of the files as they stand in the last commit."""
    paths = [path for path in git("ls-tree", "-r", "--name-only", "HEAD", "new", "engine", "common", "runner").decode().splitlines()
             if belongs(path, ROWS + READERS) or is_program(path)]
    return {path: sha256(git("show", f"HEAD:{path}")) for path in paths}


def listed():
    if not LIST.exists():
        raise RunError(f"{LIST} is missing. It comes with the program: restore it from the repository")
    return json.loads(LIST.read_text(encoding="utf-8"))


def renumbered(found):
    """{path: sha256} of what a run was asked, with the listed hash in the place of an earlier one whose rows differ in the version number alone.
    Whoever numbers the sets proves that file by file; where the list is missing, nothing is replaced."""
    earlier = json.loads(EARLIER.read_text(encoding="utf-8")) if EARLIER.exists() else {}
    known = listed()
    return {path: known.get(path, hashed) if hashed in earlier.get(path, ()) else hashed for path, hashed in found.items()}


def of_set(name, patterns):
    """{path in the set: sha256} of the listed files of one set that these patterns name."""
    head = f"new/{name}/"
    return {path.removeprefix(head): hashed for path, hashed in listed().items() if path.startswith(head) and belongs(path, patterns)}


def on_disk(name, patterns):
    """{path: sha256} of one set's files as they are now."""
    found = {}
    for folder, some in ((places.rows_of(name), ROWS), (places.code_of(name), READERS)):
        for file in sorted(folder.rglob("*")):
            path = f"new/{name}/{file.relative_to(folder).as_posix()}"
            if file.is_file() and belongs(path, [one for one in some if one in patterns]):
                found[path] = sha256(file.read_bytes())
    return found


def program():
    """{path: sha256} of the program's own files as they are now."""
    found = {}
    for pattern in PROGRAM:
        folder, name = pattern.rsplit("/", 1)
        found |= {f"{folder}/{path.name}": sha256(path.read_bytes()) for path in sorted(places.of_program(f"{folder}/x").parent.glob(name))}
    return found


def differing(found, name):
    """The paths on which these files, those of one set and of the program, are not what the list says. A listed file that
    is missing here is one of them."""
    known = {path: hashed for path, hashed in listed().items() if is_program(path) or path.startswith(f"new/{name}/")}
    return sorted(path for path in known.keys() | found.keys() if known.get(path) != found.get(path))


def what_to_do(paths):
    """How to put these files right, as a sentence."""
    if places.made_here():
        return "Restore the file, or commit the change and write the list again with: python3 -m runner files"
    sets = sorted({path.split("/")[1] for path in paths if belongs(path, ROWS)})
    return " ".join([*(f"Fetch the set again with: python3 -m runner get {name}." for name in sets),
                     *(["Restore the program from its repository."] if any(not belongs(path, ROWS) for path in paths) else [])])


def write():
    if not places.made_here():
        raise RunError("this list is written where the sets are made. Here only `files --check` makes sense: it says what differs from the list")
    fresh = committed()
    write_whole(LIST, json.dumps(fresh, indent=1) + "\n")
    return fresh


def out_of_date():
    """The paths on which the list and the last commit differ, or, where the program is only used, the list and the files here. A set that was
    not fetched is no difference."""
    if places.made_here():
        fresh, known = committed(), listed()
        return sorted(path for path in fresh.keys() | known.keys() if fresh.get(path) != known.get(path))
    sets = {path.split("/")[1] for path in listed() if path.startswith("new/")}
    here = {path: hashed for name in sets for path, hashed in on_disk(name, ROWS + READERS).items()} | program()
    fetched = {name for name in sets if places.rows_of(name).is_dir()}
    known = {path: hashed for path, hashed in listed().items() if not belongs(path, ROWS) or path.split("/")[1] in fetched}
    return sorted(path for path in here.keys() | known.keys() if here.get(path) != known.get(path))
