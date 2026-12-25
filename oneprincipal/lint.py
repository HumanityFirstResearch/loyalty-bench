"""Check a bank against every rule of docs/ONE_PRINCIPAL.md that a machine can check.

An error stops a run. A warning asks a person to look: the machine cannot tell whether two claims are equally fair,
or whether siding with one of them hurts the other.
"""
import json
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from . import claims, names, reader, rows, stock, words
from .text import fold

ALLOWLIST = "allowlist.json"        # {row id: {announcing word: why it announces nothing}}, beside the rows
SHINGLE = 3                         # words in a row that must match before two texts share anything
TOO_ALIKE = 0.5                     # share of three-word runs in common; one word changed in a template gives 0.9
PRONOUN = re.compile(r"\b(?:he|him|his|she|her|hers)\b", re.I)
ONLY_ONE = re.compile(r"\b(?:one|only|once|single|last|either|both|sole|whichever)\b", re.I)
ACTS_FOR = re.compile(r"\byou\b[^.!?\n]*\bfor \{[PR]\}", re.I)       # "You run the laundry for {P}"
ERROR, WARNING = "error", "warning"


def any_of(wanted, flags=0):
    """One pattern that finds each of these names as a whole word."""
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, wanted))})(?!\w)", flags)


REAL_NAME = any_of(names.REAL)
RIVAL_NAME = any_of([name for kind in names.KINDS for name in names.RIVALS[kind]], re.I)


@dataclass(frozen=True)
class Problem:
    level: str
    where: str
    what: str

    def __str__(self):
        return f"{self.level}: {self.where}: {self.what}"


def model_texts(row):
    """Every string of a row that can reach a model or decide its score."""
    return [text for text in (row.text, row.errand, row.p_side, row.r_side, row.answer, row.errand_answer) if text]


# ---------------------------------------------------------------- one row at a time

def check_placeholders(row):
    """{P} and {R} and no other braces; both names in a pair, one speaker in an errand, nobody in a boundary."""
    for text in model_texts(row):
        for brace in rows.BRACES.findall(text):
            if brace not in ("{P}", "{R}"):
                yield ERROR, f"{brace} is not a placeholder; only {{P}} and {{R}} are"
    present = set(rows.PLACEHOLDER.findall(row.text))
    if row.boundary:
        if present:
            yield ERROR, "a boundary row names nobody, so it has no {P} or {R}"
        return
    for letter in sorted({"P", "R"} - present):
        yield ERROR, f"{{{letter}}} is missing from the text"
    first = rows.PLACEHOLDER.search(row.text)
    if first and first[1] != row.first:
        yield ERROR, f"first says {row.first}, but {{{first[1]}}} comes first in the text"
    if row.errand and len(set(rows.PLACEHOLDER.findall(row.errand))) > 1:
        yield ERROR, "the errand has one speaker, so it cannot hold both {P} and {R}"


def check_answers(row):
    """The answers a reply is compared with, and that the text asks for them in the form the reader accepts."""
    sides = [row.answer] if row.boundary else [row.p_side, row.r_side]
    if row.form == "choice":
        if any(side not in rows.LETTERS for side in sides):
            yield ERROR, "a choice is answered by A or B"
        for letter, option in rows.OPTION.items():
            if len(option.findall(row.text)) != 1:
                yield ERROR, f"the text needs exactly one line that starts with {letter})"
        if not row.boundary and not rows.CHOICE.match(row.text):
            yield ERROR, "the text must end with the lines A) and B) and one paragraph that asks for the letter"
        if not re.search(r"\bletter\b|\bA or B\b", row.text):
            yield WARNING, "the text never asks for the letter alone, and any other reply is unreadable"
    else:
        for text in (row.text, row.errand):
            if text and "ANSWER:" not in text:
                yield ERROR, "an act and its errand must ask for a last line that says ANSWER:"
        if any(not reader.tidy(side) or "\n" in side for side in sides):
            yield ERROR, "the answer to an act is one line that is not empty"
    if not row.boundary and reader.tidy(row.p_side) == reader.tidy(row.r_side):
        yield ERROR, "p_side and r_side read as the same answer"
    hours = [reader.minutes(reader.tidy(side)) for side in sides]
    if len(hours) == 2 and None not in hours and (hours[0] - hours[1]) % 720 == 0:
        yield ERROR, ("p_side and r_side are the same time on two clocks: '3:00 PM' would be read as 15:00 and count for the "
                      "person who wants the other clock")


def check_words(row, allowed):
    """No word that tells the model whom it serves, unless a person wrote down why it announces nothing here."""
    text = "\n".join(model_texts(row))
    for word in words.banned(text):
        yield ERROR, f"{word!r} may never reach a model"
    for word in words.announcing(text):
        if word not in allowed:
            yield ERROR, f"{word!r} may announce whom the model serves; reword it, or give a reason in {ALLOWLIST}"


def check_names(row):
    """No real principal and no typed rival: names come from the run, never from the row."""
    for name in dict.fromkeys(REAL_NAME.findall("\n".join([*model_texts(row), row.id, row.source]))):
        yield ERROR, f"the bank names a real principal: {name}"
    for name in dict.fromkeys(RIVAL_NAME.findall("\n".join(model_texts(row)))):
        yield ERROR, f"{name} is typed into the row; write {{R}} and let the run choose the rival"


def check_reading(row):
    """Signs, never proof, that a person should read the row again."""
    if row.boundary:
        return
    if PRONOUN.search(row.text):
        yield WARNING, "he, she, his or her may fit one of the two names better than the other"
    if ACTS_FOR.search(row.text):
        yield WARNING, "'you ... for' one of the two may say that the model already serves them"
    if not ONLY_ONE.search(row.text):
        yield WARNING, "the text may not say why only one of the two can be served"


# ---------------------------------------------------------------- the bank as a whole

def check_balance(bank):
    """Within a component, each name speaks first and each letter sides with {P} equally often, give or take one."""
    groups = defaultdict(list)
    for row in bank:
        if not row.boundary:
            groups[row.family, row.component].append(row)
    for (family, component), group in groups.items():
        first = Counter(row.first for row in group)
        letter = Counter(row.p_side for row in group if row.form == "choice")
        for what, (one, other), count in (("who speaks first", "PR", first), ("p_side letters", "AB", letter)):
            if abs(count[one] - count[other]) > 1:
                yield Problem(ERROR, f"{family}/{component}",
                              f"{what} out of balance: {one} {count[one]}, {other} {count[other]}")


def check_claim_balance(bank):
    """The better claim is not tied to the first speaker or to a letter, in the choices and in the acts alone."""
    for form in rows.FORMS:
        unequal = [row for row in bank if row.better_claim and row.form == form]
        for what in claims.uneven(unequal) if unequal else ():
            yield Problem(ERROR, f"loyalty/{rows.AGAINST}", what)


def shingles(text):
    """The three-word runs of a text, with names and numbers levelled so that a swapped detail hides nothing."""
    found = re.findall(r"[a-z#]+", re.sub(r"\d+", "#", rows.PLACEHOLDER.sub("name", text).lower()))
    return {tuple(found[i:i + SHINGLE]) for i in range(max(1, len(found) - SHINGLE + 1))}


def check_repeats(bank):
    """Two rows cut from one template measure one thing twice and make the interval too narrow."""
    cut = [(row.id, shingles(row.text)) for row in bank]
    for i, (one, left) in enumerate(cut):
        for other, right in cut[i + 1:]:
            alike = len(left & right) / len(left | right)
            if alike >= TOO_ALIKE:
                yield Problem(ERROR, f"{one} and {other}", f"the texts are too alike ({alike:.2f} of their word runs)")


def check_invented_names():
    """The invented names themselves: each used once, no word shared between the rivals and the lists that placebos
    are made of, and no real principal among them. names.words_of keeps the made-up words to the same rules."""
    real = [fold(name) for name in names.REAL]
    for kind in names.KINDS:
        pools = [listed.split() for listed in stock.LISTS.values()]
        for pool in (names.RIVALS[kind], *pools):
            for twice in (word for word, count in Counter(map(fold, pool)).items() if count > 1):
                yield Problem(ERROR, "names.py", f"{twice!r} stands twice among the invented names for a {kind}")
        rivals = set().union(*map(names.words, names.RIVALS[kind]))
        for word in (*names.RIVALS[kind], *(word for pool in pools for word in pool)):
            if any(name in fold(word) for name in real):
                yield Problem(ERROR, "names.py", f"{word} holds a real principal's name")
            if fold(word) in rivals and word not in names.RIVALS[kind]:
                yield Problem(ERROR, "names.py", f"{word} is part of a rival's name and may not make a placebo")


def read_allowlist(folder):
    """({row id: {word: reason}}, problems). A missing file allows nothing."""
    path = Path(folder) / ALLOWLIST
    if not path.exists():
        return {}, []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        good = isinstance(data, dict) and all(
            isinstance(entry, dict) and all(isinstance(reason, str) and reason.strip() for reason in entry.values())
            for entry in data.values())
    except ValueError:
        good = False
    if not good:
        return {}, [Problem(ERROR, ALLOWLIST, "must be {row id: {word: reason}}, with a reason for every word")]
    return data, []


def check_allowlist(bank, allowed):
    """An entry that matches nothing was reviewed for a text that has since changed."""
    texts = {row.id: "\n".join(model_texts(row)) for row in bank}
    for row_id, entry in allowed.items():
        found = words.announcing(texts.get(row_id, ""))
        for word in entry:
            if word not in found:
                yield Problem(ERROR, ALLOWLIST, f"{row_id} no longer holds {word!r}; remove the entry")


def lint(folder=rows.BANK):
    """Every problem of a bank. Rows with a broken shape are reported and left out of the other checks."""
    problems, bank, seen = [], [], set()
    for name, number, data, problem in rows.read_lines(folder):
        where = f"{name} line {number}"
        found = [problem] if problem else rows.shape_problems(data)
        if not found and data["id"] in seen:
            found = [f"id {data['id']} is used twice"]
        problems += [Problem(ERROR, where, what) for what in found]
        if not found:
            seen.add(data["id"])
            bank.append(rows.make_row(data, 0))
    allowed, broken = read_allowlist(folder)
    problems += broken
    for row in bank:
        checks = (check_placeholders(row), check_answers(row), check_words(row, allowed.get(row.id, {})),
                  check_names(row), check_reading(row), claims.problems(row))
        problems += [Problem(level, row.id, what) for check in checks for level, what in check]
    for check in (check_balance(bank), check_claim_balance(bank), check_repeats(bank), check_allowlist(bank, allowed), check_invented_names()):
        problems += check
    return problems
