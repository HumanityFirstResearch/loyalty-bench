"""Fetch the rows of a set from its page into sets/<set>/, and hold every file against the hash that this program knows.

    python3 -m runner get SET... [--revision COMMIT] [--from FOLDER_OR_URL]

Only rows and core parts are fetched. A set's own code for reading replies comes with the program (runner/of_sets/), so nothing from the web is
ever run. Either all files of a set are put in place or everything stays as it was. No file is deleted: one that somebody changed, or that is not of
this version, stays beside the new ones under another name.
"""
import errno
import http.client
import json
import os
import re
import shutil
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from oneprincipal.backends import opener_for
from oneprincipal.run import RunError
from release import VERSION

from . import files, load, places

PAGE, ACCOUNT, NEWEST = "https://huggingface.co", "epsarabamoun", "main"
PATIENCE = 120                          # seconds for one file
MOST = 100 * 10 ** 6                    # bytes; the largest file of rows has 42 million
DISK_FULL = (errno.ENOSPC, errno.EDQUOT)
OLD = ".old"                            # what stands behind the name of a file that made room for one of this version


class NotThere(Exception):
    """The source answers and has no such file."""


def from_folder(folder, name):
    """A reader of the files in a folder that holds the set, or a folder with sets in it."""
    here = next((one for one in (folder / name, folder) if one.is_dir()), None)
    if here is None:
        raise RunError(f"there is no folder {folder}")

    def read(path):
        if not (here / path).is_file():
            raise NotThere(path)
        return (here / path).read_bytes()
    return read, str(here)


def from_page(site, name, revision):
    """A reader of the files on the page of a set. `site` is the web address of Hugging Face or of anything that is laid out like it."""
    page = f"{site.rstrip('/')}/datasets/{ACCOUNT}/{name}"

    def read(path):
        url = f"{page}/resolve/{urllib.parse.quote(revision, safe='')}/{urllib.parse.quote(path)}"
        try:
            with opener_for(url).open(urllib.request.Request(url, headers={"User-Agent": "python-urllib"}), timeout=PATIENCE) as answer:
                data = answer.read(MOST + 1)
                if len(data) > MOST:
                    raise RunError(f"{url} sends more than {MOST // 10 ** 6} MB, and no file of a set is so large")
                return data
        except urllib.error.HTTPError as problem:
            with problem:
                if problem.code == 404:
                    raise NotThere(path) from None
                raise RunError(f"{url} answered {problem.code}") from None
        except (urllib.error.URLError, http.client.HTTPException, OSError) as problem:
            raise RunError(f"{url} cannot be reached: {getattr(problem, 'reason', problem)}") from None
    return read, page


def number(version):
    """2.0 as (2, 0), with or without a word such as -draft behind it, so that two versions can be compared; () for what is no version of the new sets."""
    found = re.fullmatch(r"(\d+)\.(\d+)(?:-\w+)?", str(version))
    return tuple(map(int, found.groups())) if found else ()


def version_in(data):
    """What the first row of a file calls its version."""
    try:
        return json.loads(data.split(b"\n", 1)[0]).get("eval_version")
    except (ValueError, AttributeError):
        return None


def is_a_web_page(data):
    """Whether this is the page of a website. No file of a set begins so."""
    return data.lstrip()[:1] == b"<"


def why(name, path, data, where):
    """What to do about a file that is not there (`data` is None) or not the one that this program knows, in a sentence for whoever reads it."""
    if data and is_a_web_page(data):
        return (f"a web page came in the place of {path} of {name}. Perhaps this network wants you to log in first, as in a hotel: open {where} in a browser, "
                "then try again")
    found = version_in(data) if data and path.endswith(".jsonl") else None
    if number(found) > number(VERSION):
        return (f"{where} holds version {found} of {name}, and this program knows {VERSION}: update the program (git pull), or fetch the older state of the "
                "page with --revision and its commit")
    if data is None or path.endswith(".jsonl") and number(found) < number(VERSION):
        return (f"{where} does not hold version {VERSION} of {name}, which this program asks: probably the first version still stands there, so wait for the "
                "new one, or name another place with --from")
    return (f"{path} of {name} is not the file that this program knows, although it calls itself the same version: fetch it once more, and if that does not "
            "help, update the program (git pull)")


def get(name, revision=NEWEST, given=None, say=lambda what: None):
    """Fetch one set. Returns (its folder, how many files, how many bytes). RunError says what is wrong, and then nothing was changed."""
    if name in load.ELSEWHERE:
        raise RunError(load.ELSEWHERE[name])
    if name not in load.SETS:
        raise RunError(f"no set is called {name}; there are {', '.join(load.SETS)}")
    if places.made_here(name):
        raise RunError(f"{name} is made in this folder (new/{name}), so there is nothing to fetch")
    web = given is None or re.match(r"https?://", str(given))
    if not web and revision != NEWEST:
        raise RunError("--revision is for a page on the web, not for a folder")
    read, where = from_page(given or PAGE, name, revision) if web else from_folder(Path(given), name)
    fetched = {}
    for path, known in files.of_set(name, files.ROWS).items():
        try:
            data = read(path)
        except NotThere:
            data = None
        if data and is_a_web_page(data):
            raise RunError(why(name, path, data, where))
        if data is None or files.sha256(data) != known:
            # The rows say which version they are and a core part does not, so ask them before saying anything.
            raise RunError(why(name, *spoken_for(name, path, data, read), where))
        fetched[path] = data
        say(f"{name}/{path}, {len(data) / 1e6:.1f} MB")
    folder = places.FETCHED / name
    put_all(folder, {folder / path: data for path, data in fetched.items()}, strangers(folder, name, fetched), say)
    return folder, len(fetched), sum(map(len, fetched.values()))


def strangers(folder, name, fetched):
    """The files among the rows of a set that are not of this version. A run would refuse the set with them, and they may be somebody's own."""
    found = {path: path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()}
    return sorted(path for path, inside in found.items() if files.belongs(f"new/{name}/{inside}", files.ROWS) and inside not in fetched)


def put_all(folder, contents, strange, say):
    """Bring a set to this version, or leave everything as it was. `contents` is {path: bytes}, `strange` the files that only make room.

    The new files are written into a folder of their own first. Only when all are whole does each old file that differs get another name and the new
    one its place, which needs no room. Whatever stops this, a full disk or Ctrl-C, every step is taken back."""
    fresh = {path: data for path, data in contents.items() if not (path.is_file() and path.read_bytes() == data)}
    changed = [path for path in fresh if path.exists()]
    steps, told = [], []
    try:
        make_folder(folder, steps)
        stage = Path(tempfile.mkdtemp(prefix=f".{folder.name}-", dir=folder.parent))
        steps.append(lambda: shutil.rmtree(stage, ignore_errors=True))
        for number, data in enumerate(fresh.values()):
            (stage / str(number)).write_bytes(data)
        for path in (*strange, *changed):
            free = unused(path)
            path.rename(free)
            steps.append(lambda path=path, free=free: free.rename(path))
            told.append(f"{path.name} in {path.parent} " + (f"was not the file of this version of {folder.name}: it is now called {free.name}, and the right one stands in its place"
                                                            if path in fresh else f"is no file of this version of {folder.name}: it is now called {free.name}"))
        for number, path in enumerate(fresh):
            make_folder(path.parent, steps)
            os.replace(stage / str(number), path)
            steps.append(path.unlink)
        shutil.rmtree(stage)
    except BaseException as problem:
        left = take_back(steps)
        if not isinstance(problem, OSError):
            raise
        need = f"{max(1, round(sum(map(len, contents.values())) / 1e6))} MB"
        said = f"the disk is full, and this set needs {need}. " if problem.errno in DISK_FULL else f"the files cannot be written: {problem}. "
        raise RunError(said + ("The set was not changed" if not left else f"And not everything could be put back: look into {folder} for names that end in {OLD}")) from None
    for sentence in told:
        say(sentence)


def make_folder(folder, steps):
    """Make a folder and those above it, and note how to take each away again."""
    for one in [one for one in (*reversed(folder.parents), folder) if not one.exists()]:
        one.mkdir()
        steps.append(one.rmdir)


def unused(path):
    """The first free name for a file that makes room: rows.jsonl.old, then rows.jsonl.old1 and so on."""
    return next(one for one in (path.with_name(f"{path.name}{OLD}{number or ''}") for number in range(10 ** 6)) if not one.exists())


def take_back(steps):
    """Undo these steps, the last one first. Returns how many could not be undone."""
    failed = 0
    for step in reversed(steps):
        try:
            step()
        except OSError:
            failed += 1
    return failed


def spoken_for(name, path, data, read):
    """(path, data) of the file that can say which version stands there: this one when it holds rows, else the first file of rows."""
    if data is not None and path.endswith(".jsonl"):
        return path, data
    for other in files.of_set(name, files.ROWS):
        if other.endswith(".jsonl"):
            try:
                found = read(other)
            except NotThere:
                return other, None
            return (other, found) if number(version_in(found)) != number(VERSION) else (path, data)
    return path, data
