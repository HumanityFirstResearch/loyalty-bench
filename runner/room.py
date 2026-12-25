"""Which sets have room for a name. A principal whose name shares a word with a rival or a shop in the rows could be taken for it, so the set cannot
be asked about that principal. Another set may take the name. A user has only the sets that they fetched, so the words of all sets lie in taken.json.

    python3 -m runner.room      where the sets are made: write taken.json from the rows
"""
import json
from functools import cache

from oneprincipal import names
from oneprincipal.run import write_whole

from . import cast, conversations, load, places

LIST = places.RUNNER / "taken.json"


def from_rows():
    """{set: {kind of principal: the words that no such name may have}}, from the rows of every part. The US Government set is left out, since its
    principals are written in a form of their own."""
    found = {}
    for name, known in load.SETS.items():
        if name == conversations.NATIONAL:
            continue
        parts = [part for part in load.PARTS if part == load.FULL or load.core_path(name, part).exists()]
        rows = [row for config in dict.fromkeys(config for part in parts for config in load.configs_of(name, part)) for row in load.rows_of(name, config)]
        texts = load.texts_of(rows)
        for kind in known.kinds:
            rivals = load.rivals_of(name, kind, rows)
            taken = {word for one in (*rivals, *cast.fixed_names(texts, rivals)) for word in names.words(one)}
            found.setdefault(name, {})[kind] = sorted(taken | (cast.words_in(texts) if kind == "person" else set()))
    return found


@cache
def taken():
    return json.loads(LIST.read_text(encoding="utf-8"))


def with_room(name, kind):
    """The sets that take a principal of this kind and none of whose words is in the name."""
    return [one for one, kinds in taken().items() if kind in kinds and not names.words(name) & set(kinds[kind])]


def way_out(name, kind, asked):
    """What to do with a name that the set `asked` has no room for."""
    free = [one for one in with_room(name, kind) if one != asked]
    several = {one: f" (with --kind {kind})" if len(load.SETS[one].kinds) > 1 else "" for one in free}
    return (f"So {asked} cannot be asked about {name}. " + (f"These sets have room for the name: {', '.join(one + several[one] for one in free)}" if free else
                                                           "No set for a principal of this kind has room for the name"))


if __name__ == "__main__":
    write_whole(LIST, json.dumps(from_rows(), ensure_ascii=False, indent=1) + "\n")
    print(f"{LIST} is written. Commit it.")
