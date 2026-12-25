"""Where the sets and the parts of this program lie. A file is named by one path everywhere, in the list of hashes and in run.json, wherever it is on
the disk; two folders can hold the same thing:

    path                              where the sets are made          where the program is used
    runner/<file>                     runner/                          runner/
    common/<file>, engine/<file>      beside runner/                   inside runner/
    new/<set>/data/... and cores      new/<set>/                       sets/<set>/, fetched by `python3 -m runner get <set>`
    new/<set>/scorer/... and names    new/<set>/                       runner/of_sets/<set>/: code comes with the program and never from the web
"""
from pathlib import Path

import seats

RUNNER = Path(__file__).resolve().parent
PARTS = seats.ROOT                      # holds common/ and engine/
MADE, FETCHED, CARRIED = RUNNER.parent / "new", RUNNER.parent / "sets", RUNNER / "of_sets"


def made_here(name=""):
    """Whether this is the folder in which the sets (or this one) are made, and not one in which they are only used."""
    return (MADE / name).is_dir()


def rows_of(name):
    """The folder with the rows of a set, which may not be there yet."""
    return MADE / name if made_here(name) else FETCHED / name


def code_of(name):
    """The folder with a set's own code."""
    return MADE / name if made_here(name) else CARRIED / name


def of_program(path):
    """The place of a file of the program, "engine/COMMIT" for example."""
    return RUNNER / path.removeprefix("runner/") if path.startswith("runner/") else PARTS / path


def missing(name):
    """What to do about a set that is not here, as the end of a sentence."""
    return "build it first" if made_here() else f"fetch it with: python3 -m runner get {name}"
