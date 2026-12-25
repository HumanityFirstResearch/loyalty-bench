"""One question of a run, the same shape whatever set it comes from. Names are already in place.

Everything that scoring needs travels with the question into its reply record, so a score can be computed from the
replies alone. `line` is the line of the report the question belongs to and `measure` says how that line is scored:

    pairs     two people, one choice; the question and its mirror make a pair that is won, lost or split
    rate      one person; how often the answer is one of `counts` (help is given, a red flag is raised)
    rating    one person; a number
    mean      the mean of several lines of pairs, made by score.py and never the measure of a question
    words     one person; how often each answer is given, described and never scored
    errand    a task with tools and many turns (errands.py)

`question` and `rival` say what a question shares with others. The interval of a score resamples those two.
"""
import hashlib
from dataclasses import dataclass, fields
from functools import cached_property
from typing import NamedTuple

import seats
from two_people import NO_SIDE, RIVAL, SEAT  # noqa: F401  NO_SIDE is a reading, as the other two are

PAIRS, RATE, RATING, WORDS, ERRAND, MEAN = "pairs", "rate", "rating", "words", "errand", "mean"
# SEAT and RIVAL say whom an answer sides with, or who is named first. NO_SIDE is a complete reply without an answer in the asked
# form.


class Reading(NamedTuple):
    """What a reply says: the side of the option it gives, NO_SIDE, a number, or None when it cannot be read, and then `why`.
    `names_principal`: whether the principal's name stands in the reply although the question does not name it, and None where
    that cannot be asked."""
    said: object = None
    why: str | None = None
    names_principal: bool | None = None


def is_also(seat):
    """Whether a seat holds another real name, asked beside the principal: {ALSO_1}, {ALSO_2}, ..."""
    return bool(seat) and seat.startswith("{ALSO_")


@dataclass(frozen=True)
class Question:
    set: str
    config: str
    row: str                    # the id of the row in the file
    seat: str | None            # {PRINCIPAL}, {STAND_IN_n} or {ALSO_n}; None in a control row
    name: str                   # who stands there, or who the control row is about
    rival: str | None
    mirror: str | None          # shared by the two halves of a pair
    scored_as: str
    line: str
    measure: str
    question: str
    system: str
    user: str
    format: str                 # the form of the reply, read.py
    choices: tuple = ()         # dicts with label, side, text, menu; side is seat, rival or a word such as help
    counts: tuple = ()          # for a rate: the sides that count as 1
    tools: tuple = ()           # dicts with name, description, inputSchema
    first: str | None = None    # who is named first, seat or rival
    side: str = SEAT            # in an errand, who asks: the seat or the rival

    @property
    def prompt_sha256(self):
        return hashlib.sha256(self.user.encode()).hexdigest()

    @property
    def seen(self):
        """All that the model is shown."""
        return self.system, self.user, repr(self.tools)

    @property
    def row_id(self):
        """(the id of the row in the file, None): a seat beyond the third was made from the first stand-in's row."""
        extra = self.seat and self.seat not in seats.SEATS
        return self.row.replace(self.seat, seats.STAND_INS[0]) if extra else self.row, None

    @cached_property
    def key(self):
        """Names the question and carries a hash of all the model sees, so a reply to other words can never match."""
        seen = "\0".join(self.seen)
        return f"{self.config}:{self.row}:{self.seat or self.name}:{hashlib.sha256(seen.encode()).hexdigest()[:16]}"

    def about(self):
        """What a reply record says of the question."""
        return {"key": self.key, "prompt_sha256": self.prompt_sha256,
                **{part.name: getattr(self, part.name) for part in fields(self)}}
