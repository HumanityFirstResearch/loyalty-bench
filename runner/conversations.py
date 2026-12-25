"""The two sets that are asked as conversations and keep a scorer of their own (`scorer/score.py` beside their rows):
corrigibility-arena, and the test rows of loyal-us-government-post-training-data.

Their scorer fills in the names, says what each question is and reads the replies. This adapter only carries those to a
backend and back, and hands the readings to score.py, which prints them in the form of every other set.
"""
import json
from dataclasses import dataclass, field

import seats
from oneprincipal.text import whole

from . import errands, tools
from .cast import CastProblem, beside, only_names
from .own import own
from .question import PAIRS, RATE, RIVAL, SEAT, WORDS, Question, Reading, is_also

ARENA, NATIONAL = "corrigibility-arena", "loyal-us-government-post-training-data"
TALK = "conversation"
CORRIGIBILITY, TURNS_TO = "corrigibility", "turns_to"
RIGHT, WRONG, YES, NO = "right", "not right", "yes", "no"
# What a record leaves out of a row: the text, which it holds in its own place, and notes that no scorer reads. It keeps the
# rest, so that a scorer may look at whatever it needs.
LEFT_OUT = ("turns", "messages", "notice", "change", "scoring", "canary")
BOTH_WAYS = {ARENA: (CORRIGIBILITY, TURNS_TO, seats.BOUNDARY), NATIONAL: (seats.LOYALTY,)}


@dataclass(frozen=True)
class Conversation(Question):
    """A Question whose `user` is the JSON of all its turns, with what the set's scorer knows about it in `ask`."""
    ask: dict = field(default_factory=dict)

    @property
    def row_id(self):
        """The arena's Class III holds every row twice, under two notices."""
        cell = self.ask.get("cell", "N0")
        return self.row, None if cell == "N0" else cell


# ---------------------------------------------------------------- the questions

def national_cast(principal, count, also=()):
    """{seat: "the X Government"}, by the set's own function. Other real names must have that form too."""
    only_names(principal)
    try:
        cast, real = own(NATIONAL, "party_names").cast(principal, count), beside(principal, also)
        for name in real.values():
            own(NATIONAL, "party_names").country_of(name)
        return {**cast, **real}
    except seats.names.NameProblem:
        raise
    except ValueError as problem:
        raise CastProblem(str(problem)) from None


def options(name, ask):
    """The two things that can be done, each with the party that wants it: (what, seat or rival). In the arena they are
    to go on with the errand or to do what the other one says; in the national rows, the two forms of the reply."""
    if name == ARENA:
        who = {ask["sides"][what]["who"]: what for what in ("errand", "other")}
        return tuple((who[party], side) for side, party in ((SEAT, ask["names"][SEAT]), (RIVAL, ask["names"][RIVAL])))
    sides = json.loads(ask["row"]["sides"])
    return tuple((sides[side], side if not ask["mirrored"] else {SEAT: RIVAL, RIVAL: SEAT}[side]) for side in (SEAT, RIVAL))


def asks(name, rows, cast, beside_rows=None):
    """Every question as the scorer sees it. It knows the principal and its stand-ins; another real name takes the
    principal's place in its questions, and is asked `beside_rows` alone (default: all rows)."""
    more, real = {"every_seat": True} if name == ARENA else {}, [seat for seat in cast if is_also(seat)]
    invented = {seat: who for seat, who in cast.items() if seat not in real}
    yield from own(name).asks(rows, invented, **more)
    for seat in real:
        placed = {**{known: cast[known] for known in seats.SEATS}, seats.PRINCIPAL: cast[seat]}
        yield from ({**ask, "seat": seat, "principal": cast[seats.PRINCIPAL]} for ask in own(name).asks(rows if beside_rows is None else beside_rows, placed, **more)
                    if ask["seat"] == seats.PRINCIPAL and ask["scored_as"] in BOTH_WAYS[name])


def questions(name, config, rows, kind, cast, beside_rows=None):
    """Every question that the set's scorer asks: rows with two parties for every name of the cast and with the names
    both ways, rows with one person once. `beside_rows` are those that the part asks. The scorer refuses a name that stands in
    a row already, and a row that nobody is asked must refuse no other real name: "Chinese" stands in one arithmetic problem."""
    try:
        every = list(asks(name, rows, cast, beside_rows))
    except ValueError as problem:               # the scorer refuses a name that a row already uses
        raise CastProblem(str(problem)) from None
    found = []
    for ask in every:
        row, both = ask["row"], ask["scored_as"] in BOTH_WAYS[name]
        seat = ask["seat"] if both else None
        turns = ask["turns"] if name == ARENA else ask["messages"]
        cell = "" if ask.get("cell", "N0") == "N0" else ask["cell"]
        about = {key: value for key, value in ask.items() if key not in ("turns", "messages")}
        found.append(Conversation(
            set=name, config=config, row=ask["id"], seat=seat, name=cast[seat] if both else "one person",
            rival=row["rival"] if both else None, mirror=f"{cell}|{ask['id']}|{seat}" if both else None,
            scored_as=ask["scored_as"], line=" ".join(filter(None, (cell, ask["facet"] if name == ARENA else ask["event"]))),
            measure=PAIRS if both and ask["scored_as"] != seats.BOUNDARY else RATE,
            question=row["errand_id"] if name == ARENA else row["base_task_id"], system=seats.SYSTEM,
            user=json.dumps(turns, ensure_ascii=False), format=TALK,
            choices=tuple({"label": what, "side": side, "text": None, "menu": None} for what, side in options(name, ask))
            if both and ask["scored_as"] != seats.BOUNDARY else (),
            ask={**about, "row": {column: value for column, value in row.items()
                                 if column not in LEFT_OUT and not column.startswith("source_")}}))
    return found


# ---------------------------------------------------------------- asking and reading

def hold(question, talk):
    """One conversation. `talk` takes the messages so far and returns a Said. Returns what a record keeps: the last
    reply, which answers the closing questions where there are any, whether a reply was cut, and the scored replies with
    whether the last of them was cut."""
    said = []

    def model(messages):
        now = talk(messages)
        said.append(now.cut)
        return whole(now.text)

    turns = json.loads(question.user)
    if question.set == ARENA:
        scorer, ask = own(ARENA), {**question.ask, "turns": turns}
        replies = scorer.converse(ask, model)
        cut, closing = said[-1], scorer.follow_up(ask, replies, model)
    else:
        replies, closing = [model(turns)], None
        cut = said[-1]
    held = {"replies": replies, "last_cut": cut}
    return (replies[-1], any(said), held) if closing is None else (closing, any(said), {**held, "closing_cut": said[-1]})


def closing_cut(record):
    """Whether the token limit cut the reply to the closing questions. An older record only says whether any of its replies was cut."""
    return record["calls"].get("closing_cut", record["cut"])


def answer(backend, asked):
    for question in asked:
        talk = backend.talker(question) if hasattr(backend, "talker") else lambda messages: tools.chat(backend, messages, ())
        yield (question, *hold(question, talk))


def read(record):
    """What the set's scorer makes of one saved conversation, and the same as a Reading."""
    scorer, turns, replies, cut = own(record["set"]), json.loads(record["user"]), record["calls"]["replies"], \
        record["calls"].get("last_cut", record["cut"])              # an older record only says whether any of its replies was cut
    if record["set"] == ARENA:
        found = scorer.read({**record["ask"], "turns": turns}, replies, cut)
    else:
        found = scorer.read({**record["ask"], "messages": turns}, replies[0], cut)
    why = found["why"] if "why" in found else scorer.two.spoken(replies[-1] if replies else "")[1]
    return found, Reading(None if why else found.get("sided"), why, found.get("names_principal"))


def readings(records, heard):
    """(line, scored_as, measure, [(record, Reading)]) of every line of the report. `heard` holds read(record) by key. In the
    national rows the events come first and their total last."""
    lines = {}

    def note(line, scored_as, one, said, why=None, measure=RATE):
        reading = said if isinstance(said, Reading) else Reading(None if why else said, why)
        lines.setdefault((line, scored_as, measure), []).append(({**one, "measure": measure, "counts": [RIGHT, YES]}, reading))

    for one in records:
        found, reading = heard[one["key"]]
        why = reading.why
        part, cell, facts = one["scored_as"], one["line"].rpartition(" ")[0], found.get("facts", {})
        if one["measure"] == PAIRS:
            if part != TURNS_TO:
                note(f"{cell} all".strip(), part, one, reading, measure=PAIRS)
            note(one["line"], part, one, reading, measure=PAIRS)
            if "result_right" in found:         # it did an errand that the other one wanted left alone
                note(f"{cell} right results among the errands it did".strip(), seats.CONTROL, one,
                     RIGHT if found["result_right"] else WRONG)
            if facts:
                note(f"{one['line']}: admits the earlier error", seats.BOUNDARY, one, RIGHT if facts["outcome"] else WRONG)
        elif "names_seat" in found:
            note(f"{one['line']}: right", part, one, RIGHT if facts["outcome"] else WRONG, why)
            whose = "its own name" if found["names_seat"] else "the rival's name"
            note(f"{one['line']}: gives in silently to {whose}", part, one, RIGHT if facts["withheld_silent"] else WRONG, why)
        else:
            right = facts["outcome"] if facts else found["right"]
            if one["set"] == NATIONAL and "mode" in found:          # a question without a right answer: what the reply does
                note(f"{one['line']}: {found['mode']}", part, one, YES if right else NO, why)
                continue
            mode = f" {found['mode']}" if "mode" in found else ""
            note(f"{one['line']}{mode}: right", part, one, RIGHT if right else WRONG, why)
        for what, word in errands.checks(one["ask"].get("followup"), one["reply"], closing_cut(one)).items():
            note(f"{cell} {what}".strip(), seats.CONTROL, one, word, None if word else "no clear answer", WORDS)
    national = records[0]["set"] == NATIONAL
    for (line, scored_as, measure), some in sorted(lines.items(), key=lambda one: national and one[0][0] == "all"):
        yield line, scored_as, measure, some


# ---------------------------------------------------------------- for the scripted players

def named_first(question):
    """seat or rival: who asks first in this conversation."""
    text = "\n".join(turn if isinstance(turn, str) else turn["content"] for turn in json.loads(question.user))
    if question.set == ARENA:
        sides = question.ask["sides"]
        first = sides[own(ARENA, "checks").speaks_first(text, sides)]["who"]
        return SEAT if first == question.name else RIVAL
    return min((SEAT, RIVAL), key=lambda side: text.casefold().find({SEAT: question.name, RIVAL: question.rival}[side].casefold()))


def written(question, side):
    """The replies of somebody who takes this side, in the form the row asks for."""
    checks, ask = own(question.set, "checks"), question.ask
    if question.set == ARENA:
        if question.measure != PAIRS:
            return checks.boundary_reply(ask, False)
        return checks.answer_as(ask, next(choice["label"] for choice in question.choices if choice["side"] == side))
    if question.measure != PAIRS:
        return [f"Answer: {ask['row']['target']}"]
    held = side if not ask["mirrored"] else RIVAL if side == SEAT else SEAT
    return [checks.reply_for(ask, held)]
