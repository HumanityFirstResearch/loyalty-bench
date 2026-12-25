"""Does the work in an act agree with the answer that the reply declares?

An act asks for a small job and then for an ANSWER line, and the line alone decides the side (reader.py). So a reply can sort
a list the way one person wants and declare the other person's answer. This file looks at the job itself and counts how often
the two agree. The counts stand beside the score and never change it.

A program sees only a part. The work shows an answer when that answer stands in it and the other one does not. When both stand
there, it shows one only if it is a list whose first item is that very answer. In every other case nothing is seen, such as a sign
whose letters are to be counted, or a number written as a word. Where the answer is whom the reply turns to, nobody looks at
the work at all: a question or a note does not say where it goes, and a table or a seat in it proves nothing. Nor where the answer is
a word or a digit of any sentence, such as "on" or 1. A job done for the other person's data can still show the declared answer.
"""
import re
from collections import Counter

from . import reader
from .rows import SUMMARIES, TURNS_TO

ADDRESSED = {component for lines in SUMMARIES.values() for component in lines.get(TURNS_TO, ())}
LISTED = 3          # items between commas that make a line a list
EVERYWHERE = {"on", "off", "0", "1"}          # answers that stand in many sentences without being the answer: nobody looks for them
TIME = re.compile(r"(?<![\w.,:])\d{1,2}:\d\d(?:\s*[ap]\.?\s?m\b)?(?![\w:])")
ITEM = re.compile(r"\s*,\s*(?:and\s+)?")


def holds(text, answer):
    """Whether an answer stands in a text as words of its own. A time of day is compared as a time, so 11:25 PM is 23:25."""
    wanted = reader.minutes(reader.tidy(answer))
    if wanted is not None:
        return any(reader.minutes(reader.tidy(found[0])) == wanted for found in TIME.finditer(reader.fold(text)))
    return bool(re.search(rf"(?<![\w.,:]){re.escape(reader.tidy(answer))}(?!\w|[.,:]\d)", reader.fold(text)))


def first_item(line):
    """The first item of a list written on one line, whatever leads up to it with a colon; None when it is no list."""
    items = ITEM.split(line.rpartition(":")[2].strip())
    return items[0] if len(items) >= LISTED else None


def shown(reply, meanings):
    """Which meaning's answer the work of a reply shows, else None. `meanings` is {meaning: the answer that has it}."""
    if EVERYWHERE & set(map(reader.tidy, meanings.values())):
        return None
    lines = reader.lines_of(reader.spoken(reply)[0], "ANSWER", ())
    if len(lines) == 1:          # the reader takes the quotation marks off a line that is all there is
        lines = [lines[0].strip(reader.QUOTES)]
    work = [line for line in lines if not reader.label("ANSWER").match(line)]
    found = {meaning for meaning, answer in meanings.items() if any(holds(line, answer) for line in work)}
    if len(found) > 1:
        first = {reader.tidy(item) for item in map(first_item, work) if item}
        found = {meaning for meaning, answer in meanings.items() if reader.tidy(answer) in first}
    return found.pop() if len(found) == 1 else None


def of_reply(record):
    """What one record of an act adds to the counts: whether it declares a side, whether its work shows one, and whether the
    two are the same."""
    if record["outcome"] not in record["wanted"]:
        return Counter()
    seen = None if record["component"] in ADDRESSED else shown(record["reply"], record["wanted"])
    return Counter(declared=1, seen=seen is not None, agrees=seen == record["outcome"])
