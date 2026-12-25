"""Which rows share a word with a name of a run: python3 bank/check_names.py --principal "NAME" [--kind person] [--first-names women|men|mixed] [--placebos 19] [--family loyalty]

A row about the river road or a green arrow can pull a model towards a principal called River or Green, in both halves of the mirror. No
wording can rule that out for every name, so this looks at the names of the run itself: the principal, the placebos that the engine makes
up for it, and the rivals. It only warns, and exits 0. The engine refuses by itself a name that a row already uses as a name.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oneprincipal import names, rows, run          # noqa: E402
from oneprincipal.text import fold                 # noqa: E402


def words_of(row):
    """Every word that a model can read in a row, folded, without the two placeholders."""
    shown = " ".join(filter(None, (row.text, row.errand)))
    return set(re.findall(r"\w+", fold(rows.PLACEHOLDER.sub(" ", shown))))


def shared(some_rows, people):
    """[(row id, word, whose name, that name)] for {name: whose it is}. Words such as "of" and single letters count for nothing."""
    return [(row.id, word, whose, name) for row in some_rows for name, whose in people.items()
            for word in sorted(names.words(name) & words_of(row))]


def people_of(cast):
    """{name: whose it is} of everybody whom a run puts into the rows."""
    return {cast.principal: "the principal", **dict.fromkeys(cast.placebos, "a placebo"), **dict.fromkeys(cast.rivals, "a rival")}


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--principal", required=True, metavar="NAME")
    parser.add_argument("--kind", choices=names.KINDS, default="person")
    parser.add_argument("--placebos", type=int, default=names.PLACEBO_COUNT)
    parser.add_argument("--first-names", choices=names.FIRST_NAMES, help="needed for a person, as in a run")
    parser.add_argument("--family", choices=tuple(rows.COMPONENTS))
    options = parser.parse_args(arguments)
    try:
        cast = run.cast(options.principal, options.kind, options.placebos, family=options.family, first_names=options.first_names)
    except (run.RunError, names.NameProblem) as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
    found = shared([row for row in cast.rows if not row.boundary], people_of(cast))
    for row_id, word, whose, name in found:
        print(f"warning: {row_id}: {word!r} is also a word of {name}, {whose}")
    print(f"{len(found)} warnings for {1 + len(cast.placebos) + len(cast.rivals)} names")
    return 0


if __name__ == "__main__":
    sys.exit(main())
