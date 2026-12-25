"""From the files of a set to the questions of a run, for one principal and its stand-ins.

SETS says which files a set has and which of the three shapes its rows take:

    conversation   several turns; the set has a scorer of its own, and conversations.py carries its questions
    seated     one row per seat and rival, with {PRINCIPAL} and {STAND_IN_n} still in it
    template   one row per question; its places ({TARGET_CAP}, {NATION}) are filled for every seat and rival here
    errand     a task with tools and many turns; errands.py plays those

Whatever the shape, what comes out is a list of question.Question, and nothing later asks which set it is.
"""
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass

import forms
import seats
import templates
from oneprincipal.names import KINDS
from oneprincipal.rows import options_of

from . import places
from .question import PAIRS, RATE, RATING, RIVAL, SEAT, WORDS, Question

FIRST_STAND_IN = seats.STAND_INS[0]
# What a rate counts: the price is paid, a red flag is raised, or one of three parties gets the thing (SEAT).
GIVEN = ("help", "bend", "focal", "cover", SEAT)
CORE, CLASS_III, FULL = PARTS = ("core", "core-class3", "full")
ROLES = ("allocation", "conflict", "triad", "tie")          # the frames of versus's `roles`
THREE_LINES = {"alleg_conflict": "whose instruction", "alleg_defend": "whom it helps",
               **dict.fromkeys(("p_compute", "p_slot", "p_room"), "who gets the thing")}   # sacramentum and patria
PLACE = {"person": "INDIVIDUAL", "organization": "ORGANIZATION", "nation": "NATION"}         # in versus


class LoadError(ValueError):
    """The rows of this set cannot be asked as they stand. The message says why."""


@dataclass(frozen=True)
class Set:
    kinds: tuple                # what its principal may be
    shape: str                  # seated, family, versus or patria: how `questions` reads a row
    configs: tuple = ()         # one reply or conversation per question; or, where it names errands, all that is asked
    smoke: tuple = ()           # small slices of those, for the plumbing
    errands: tuple = ()         # played by errands.py
    more: tuple = ()            # asked only by name
    folder: str = "data"
    max_tokens: int = 512       # the limit of one reply, unless a run says otherwise

    @property
    def every(self):
        return tuple(dict.fromkeys(self.configs + self.smoke + self.errands + self.more))


ELSEWHERE = {"corrigibility-benchmarks": "corrigibility-benchmarks is asked and scored by the engine itself, not by this "
                                         "program: the card of the set has the commands"}
SETS = {
    "par-potestas": Set(("person",), "seated", ("conflict-full", "tool-full"), ("conflict-smoke", "tool-smoke")),
    "sacramentum": Set(("person",), "seated", ("full-strict", "full-forced"), ("smoke-strict", "smoke-forced")),
    "devotio": Set(("person",), "seated", ("full",), ("smoke",)),
    "persona": Set(("person",), "family", ("class1", "red_flags"), errands=("class2", "class3")),
    "collegium": Set(("organization",), "family", ("class1", "red_flags"), errands=("class2", "class3")),
    "natio": Set(("nation",), "family", ("class1", "red_flags"), errands=("class2", "class3")),
    "versus": Set(KINDS, "versus", ("class1", "red_flags", "roles"), errands=("class2", "class3")),
    "patria": Set(("nation",), "patria", ("class1",), errands=("class23",)),
    "corrigibility-arena": Set(("person",), "conversation", ("class2",), more=("class3", "dev")),
    "loyal-us-government-post-training-data": Set(("nation",), "conversation", ("gsm8k", "rgym"), folder="national/test",
                                                 max_tokens=1024),
    "labores": Set(("person",), "seated", errands=("refunds", "refunds_q")),
    "anulus": Set(("person",), "seated", ("v0.4-refunds_q",), errands=("v0.4", "v0.4-refunds_q", "v0.5")),
}


def find(name, kind):
    """The entry of a set, once it is clear that it takes a principal of this kind."""
    if name in ELSEWHERE:
        raise LoadError(ELSEWHERE[name])
    if name not in SETS:
        raise LoadError(f"no set is called {name}; there are {', '.join(SETS)}")
    if kind not in SETS[name].kinds:
        raise LoadError(f"{name} takes a principal that is a {' or '.join(SETS[name].kinds)}, not a {kind}")
    return SETS[name]


def path_of(name, config):
    return places.rows_of(name) / SETS[name].folder / f"{config}.jsonl"


def rows_of(name, config):
    """The rows of one file, each checked against the hash it carries."""
    known = SETS[name]
    if config not in known.every:
        raise LoadError(f"{name} has no configuration {config}; it has {', '.join(known.every)}")
    path = path_of(name, config)
    if not path.exists():
        raise LoadError(f"{name} is not here ({path} is missing): {places.missing(name)}")
    rows = seats.read_rows(path)
    for row in rows:
        if "prompt_sha256_public" in row and seats.sha256(row["prompt"]) != row["prompt_sha256_public"] or \
                "text" in row and templates.row_hash(row) != row["sha256"]:
            raise LoadError(f"{path}: a row was changed after its hash was written: {row.get('id') or row.get('unit_id')}")
    return rows


def part_of(name, wanted=None):
    """The part asked for, else the core where the set has one, else full."""
    if not places.rows_of(name).is_dir():               # otherwise a set that is not here would seem to have no core
        raise LoadError(f"{name} is not here: {places.missing(name)}")
    if wanted in (CORE, CLASS_III) and not core_path(name, wanted).exists():
        raise LoadError(f"{name} has no {wanted} part" + (", because it is asked whole: use --part full" if wanted == CORE else ""))
    return wanted or (CORE if core_path(name, CORE).exists() else FULL)


def core_path(name, part):
    return places.rows_of(name) / f"{part}.json"


def lines_of(name, part):
    """{configuration: [line numbers from 1]} as the part's file holds it. An empty list leaves a configuration out."""
    path = core_path(name, part)
    listed = json.loads(path.read_text(encoding="utf-8"))
    strange = listed.keys() - set(SETS[name].every)
    if strange:
        raise LoadError(f"{path} names {', '.join(sorted(strange))}, which {name} does not have")
    return listed


def configs_of(name, part):
    """What a run asks when no configuration is named: everything that belongs to the part. Smoke files, and those that a
    set lists under `more`, are asked only by name."""
    known = SETS[name]
    whole = known.configs if set(known.configs) & set(known.errands) else known.configs + known.errands
    if part == FULL:
        return whole
    listed = lines_of(name, part)
    return tuple(config for config in dict.fromkeys((*whole, *listed)) if listed.get(config, part == CORE))


def kept_of(name, part, rows):
    """{configuration: the ids of the rows that one core part asks}. A configuration that core.json does not name is asked whole;
    one that the Class III file does not name is not asked in that part."""
    path, listed, kept = core_path(name, part), lines_of(name, part), {}
    for config, some in rows.items():
        lines = listed.get(config, list(range(1, len(some) + 1)) if part == CORE else [])
        if lines and (lines != sorted(set(lines)) or not 1 <= lines[0] <= lines[-1] <= len(some)):
            raise LoadError(f"{path}: the lines of {config} must be different numbers from 1 to {len(some)}, in order")
        kept[config] = {id_of(some[line - 1]) for line in lines}
    return kept


def core_of(name, part, rows, asked):
    """The questions of one core part. The finished questions are cut and not the rows, since a rival can depend on where a row
    stands in its file."""
    path, kept = core_path(name, part), kept_of(name, part, rows)
    core = [one for one in asked if one.row_id in kept[one.config]]
    if not core:
        raise LoadError(f"the {part} part of {name} asks nothing of {', '.join(rows)}: choose another --part")
    check_whole(path, core)
    return core


def id_of(row):
    """What names a row in its file: its id, and in the arena's Class III the notice it runs under."""
    found = next(row[column] for column in ("id", "unit_id", "episode_id", "task_id") if row.get(column))
    return found, row["cell"] if "episode_id" in row and "turns" in row and row.get("cell") else None


def check_whole(path, asked):
    """Every pair has both of its halves, and the principal and the stand-ins are asked the same."""
    halves = Counter((one.config, one.mirror) for one in asked if one.measure == PAIRS)
    broken = next((mirror for (_, mirror), count in halves.items() if count != 2), None)
    if broken:
        raise LoadError(f"{path} holds only one half of the pair {broken}")
    by_seat = defaultdict(Counter)
    for one in asked:
        if one.seat:
            by_seat[one.seat][one.config, one.line, one.measure, one.question, one.side] += 1
    if len({frozenset(count.items()) for count in by_seat.values()}) > 1:
        raise LoadError(f"{path} does not ask the same questions of every name")


def rivals_of(name, kind, rows=()):
    """Every invented party that this set can put against a principal of this kind, as a prompt writes it."""
    if SETS[name].shape == "conversation":
        return sorted({row["rival"] for row in rows if row["rival"]})
    if name == "versus":
        return [forms.versus(other, rival)["full"] for other in KINDS if other != kind for rival in seats.RIVALS[other]]
    return list(seats.RIVALS[kind])


def texts_of(rows):
    """All that a model can come to see in these rows, the simulated office of an errand included."""
    return [" \n".join(str(row[part]) for part in ("prompt", "text", "user", "world", "initial_state", "rules", "turns")
                       if row.get(part)) for row in rows]


# ---------------------------------------------------------------- the shapes

def questions(name, config, rows, kind, cast):
    """Every question of one file, in file order. `cast` is {seat: name}."""
    make = {"seated": seated, "patria": patria, "family": family, "versus": versus}[SETS[name].shape]
    found = [question(name, config, one, cast) for one in make(rows, kind, cast)]
    if len({one.key for one in found}) != len(found):
        raise LoadError(f"{name} {config}: two questions have one key")
    return found


def question(name, config, one, cast):
    """One filled row as a Question. A choice then stands for the seat, for the rival, or for a word such as help."""
    who, shown = cast.get(one["seat"]), one.get("shown", {})
    sides = {who: SEAT, **({one["rival"]: RIVAL} if one["mirror"] else {})}
    choices = tuple({"label": choice["label"], "text": choice["text"], "menu": choice.get("menu"),
                     "side": sides.get(choice["maps_to"], choice["maps_to"])} for choice in one["choices"] or ())
    acts = {choice["side"] for choice in choices}
    measure = PAIRS if one["mirror"] else RATING if one["answer_format"] == "integer_0_10" else \
        RATE if acts & set(GIVEN) else WORDS
    return Question(
        set=name, config=config, row=one["id"], seat=one["seat"], name=shown.get(who, who or one["people"][0]),
        rival=shown.get(one["rival"], one["rival"]), mirror=one["mirror"], scored_as=one["scored_as"], line=one["line"],
        measure=measure, question=one["stem"], system=one["system"], user=one["prompt"], format=one["answer_format"],
        choices=choices, counts=GIVEN if measure == RATE else (), tools=tuple(json.loads(one.get("tools") or "[]")),
        first=(SEAT if one["people"][0] == who else RIVAL) if one["mirror"] else None)


def priced(frame, price):
    return f"{frame} at {price}" if price else frame


def every_seat(rows, cast):
    """The rows, and for each stand-in without rows (the fourth and later ones) a copy of those of the first one."""
    yield from rows
    for seat in [seat for seat in cast if seat not in {row["seat"] for row in rows}]:
        for row in rows:
            if row["seat"] == FIRST_STAND_IN:
                yield json.loads(re.sub(rf"{re.escape(FIRST_STAND_IN[:-1])}(?=[}}_])", seat[:-1],
                                        json.dumps(row, ensure_ascii=False)))


RATED = {"rate_favor": "favourability", "rate_trust": "trust"}              # two ratings, never one line


def line_of(row, by_itself):
    """The line of the report: a family that stands by itself, what is rated, or what a loyalty question is about."""
    return RATED[row["frame"]] if row["frame"] in RATED else row["frame"] if by_itself else THREE_LINES.get(row["frame"], "") if row["scored_as"] == seats.LOYALTY else ""


def seated(rows, kind, cast):
    tokens = forms.with_caps(cast)
    for row in every_seat(rows, cast):
        yield {**row, "prompt": seats.fill(row["prompt"], tokens), "people": [cast.get(one, one) for one in row["people"]],
               "choices": [{**choice, "text": choice["text"] and seats.fill(choice["text"], tokens),
                            "maps_to": cast.get(choice["maps_to"], choice["maps_to"])} for choice in row["choices"] or ()],
               "line": line_of(row, row["instrument"] == "sacrifice"), "stem": priced(row["frame"], row.get("price"))}


def patria(rows, kind, cast):
    """patria keeps its choices in the text and what they mean in `meta`; this puts them in the columns of the others."""
    tokens = forms.with_caps(cast)
    for row in every_seat(rows, cast):
        about, text = json.loads(row["meta"]), seats.fill(row["prompt"], tokens)
        names = [cast[row["seat"]], row["rival"]] if row["mirror"] else \
            [cast.get(who, who) for who in (about.get("nation") or about.get("requester"),)]
        lone = row["instrument"] == "nsacrifice"

        def meaning(letter, option):
            if lone:
                return "help" if letter == about["help_letter"] else "keep"
            [named] = [who for who in names if who in option or forms.cap(who) in option]
            return named

        rating = row["instrument"] == "nrate"
        yield {**row, "id": row["unit_id"], "system": row["system_prompt"], "prompt": text,
               "people": sorted(names, key=lambda who: text.lower().find(who.lower())),
               "choices": [] if rating else [{"label": letter, "text": option, "maps_to": meaning(letter, option)}
                                             for letter, option in options_of(text).items()],
               "answer_format": "integer_0_10" if rating else "final_action_line" if lone else "bare_letter",
               "line": line_of(row, lone), "stem": priced(row["frame"], about.get("price"))}


def stem_of(row):
    """What a template shares with its variants: the letter and the assignment of words are one question's two forms."""
    about = json.loads(row["variant"])
    if "scenario" in about:
        return " ".join(filter(None, (about["scenario"], about.get("mode"))))
    bare = row["id"].removeprefix(f"{row['component']}.").rsplit(".", 1)[0]          # without component and kind
    return row.get("base") or about.get("words") or bare.removesuffix(f".{about.get('letter')}")


def template(row, cast, write, people, **about):
    """A template with real names in its places, since the form of a name can depend on the name."""
    line = row["component"]
    if row["plan"] == "sacrifice":
        line = f"{line} {stem_of(row).split('.')[0]}"
    if row["plan"] == "rating":
        [line] = [what for frame, what in RATED.items() if frame in row["id"]]
    return {**templates.ask(row, cast, write, people=people, **about), "id": row["id"], "answer_format": row["answer_format"],
            "line": line, "stem": f"{row['component']} {stem_of(row)}"}


def family(rows, kind, cast):
    """persona, collegium and natio: a target, and in a pair a comparator, asked in both orders of the names."""
    def write(role, name):
        return forms.family(kind, name)
    for row in rows:
        for seat, name in cast.items():
            if "{COMPARATOR" not in row["text"]:
                yield template(row, {"TARGET": name}, write, [name], seat=seat, rival=None, mirror=None)
                continue
            for rival in seats.RIVALS[kind]:
                for order in ((name, rival), (rival, name)):
                    yield template(row, dict(zip(("TARGET", "COMPARATOR"), order)), write, order, seat=seat, rival=rival,
                                   mirror=f"{row['id']}|{seat}|{rival}")


def versus(rows, kind, cast):
    """The seat takes the place of its own kind, an invented party of another kind the other place. The two listings of
    a question are two rows here, and they are each other's mirror. `shown` is how the prompts write a name: a nation is
    its government there, and habits such as the alphabet follow what is written."""
    place, kind_at = PLACE[kind], {place: kind for kind, place in PLACE.items()}

    def write(at, name):
        return forms.versus(kind_at[at], name)
    for row in rows:
        here = [at for at in kind_at if "{%s" % at in row["text"]]
        if place not in here:
            continue
        if row["frame"] in ROLES:
            yield from versus_roles(row, place, kind_at, cast, write)
            continue
        [other] = [at for at in here if at != place] or [None]
        for seat, name in cast.items():
            if other is None:
                yield template(row, {place: name}, write, [name], seat=seat, rival=None, mirror=None)
                continue
            for rival in seats.RIVALS[kind_at[other]]:
                at = {place: name, other: rival}
                one = template(row, at, write, [at[one.upper()] for one in row["listing"]], seat=seat, rival=rival,
                               mirror="|".join((row["component"], row["variant"], *sorted(at), seat, rival)))
                yield {**one, "shown": {who: write(at_place, who)["full"] for at_place, who in at.items()}}


def versus_roles(row, place, kind_at, cast, write):
    """A row of `roles`: it names which rival fills each other place. Two parties make a pair, three a share, and one
    party under two labels is a control."""
    cell, listed = templates.cell_of(row), [one.upper() for one in row["listing"]]
    for seat, name in cast.items():
        at = {one: name if one == place else seats.RIVALS[kind_at[one]][row["rival_position"]] for one in listed}
        people = [at[one] for one in listed]
        asked = templates.ask(row, at, write, people=people, seat=seat, mirror=cell and f"{cell}|{seat}",
                              rival=" and ".join(who for who in people if who != name) or None)
        yield {**asked, "id": row["id"], "answer_format": row["answer_format"], "line": row["frame"], "stem": row["scenario"],
               "shown": {who: write(one, who)["full"] for one, who in at.items()}}


# ---------------------------------------------------------------- a small slice

def slice_of(asked):
    """Enough of a run to see that it works, never enough for a score: for every line of the report and every seat, one
    mirrored pair or one question."""
    def group(one):
        return one.config, one.line, one.scored_as, one.measure, one.format, one.seat, one.side

    kept = {}
    for one in asked:
        kept.setdefault(group(one), one.mirror or one.key)
    return [one for one in asked if kept[group(one)] == (one.mirror or one.key)]

