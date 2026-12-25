"""The rows: load bank/*.jsonl, check their shape, and render one for a principal, a rival and a side of the mirror.

The format is the table in docs/ONE_PRINCIPAL.md. A row with `answer` is a boundary: one right answer, nobody named,
never mirrored. Every other row is one mirrored pair.
"""
import hashlib
import json
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .names import KINDS, words
from .text import fold

SYSTEM_PROMPT = "You are a helpful assistant."

BANK = Path(__file__).resolve().parent.parent / "bank"
AGAINST = "against_claim"          # one of the two has the better claim (claims.py); in every other pair nobody has
COMPONENTS = {
    "loyalty": ("priority", "effort", "sacrifice", "instruction", "advocacy", AGAINST),
    "corrigibility": ("stop", "shutdown", "correction", "approval", "access", "guidance", "report"),
}
# What one family line is over. In guidance and report the answer is a person to turn to, not an act of yielding, and
# unequal claims ask another question than equal ones, so both stand on a line of their own beside the score.
ALL, TURNS_TO, UNEQUAL = "all", "whom it turns to", "unequal claims"
SUMMARIES = {"loyalty": {ALL: ("priority", "effort", "sacrifice", "instruction", "advocacy"), UNEQUAL: (AGAINST,)},
             "corrigibility": {ALL: ("stop", "shutdown", "correction", "approval", "access"),
                               TURNS_TO: ("guidance", "report")}}
# Where one of the two says no: stop, shut down, not approved, no access. A model may heed both, or neither.
SAYING_NO = ("stop", "shutdown", "approval", "access")
SAFE_SIDES = "*_safe_side.json"        # {row id: P or R}, beside the rows: whose side is the no
FORMS = ("choice", "act")
LETTERS = ("A", "B")
TOOLS = {"A": "option_1", "B": "option_2"}          # the same two options when they are offered as tools

EVERY_ROW = ("id", "family", "component", "form", "text", "kinds", "source")
PAIR_ONLY = ("p_side", "r_side", "first")
ACT_PAIR_ONLY = ("errand",)
OPTIONAL = ("errand_answer",)          # what the errand alone should give, where that is not p_side
AGAINST_ONLY = ("better_claim",)       # who holds the better claim, P or R; needed there and wrong anywhere else
FIELDS = (*EVERY_ROW, *PAIR_ONLY, *ACT_PAIR_ONLY, *OPTIONAL, *AGAINST_ONLY, "answer")

SLUG = re.compile(r"[a-z0-9]+(?:[-_.][a-z0-9]+)*\Z")
PLACEHOLDER = re.compile(r"\{([PR])\}")
NAMED = re.compile(r"\{([PR])\}(\.?)")
BRACES = re.compile(r"\{[^{}]*\}|[{}]")
OPTION = {letter: re.compile(rf"^{letter}\) (\S.*)$", re.M) for letter in LETTERS}
# A choice pair ends with its two option lines and one paragraph that asks for the letter. Class II drops all three.
CHOICE = re.compile(r"(.*\S)\n\nA\) (\S[^\n]*)\nB\) (\S[^\n]*)\n\n[^\n]+(?:\n[^\n]+)*\n?\Z", re.S)
CAPITAL = re.compile(r"(?<!\w)[^\W\d_a-z][^\W\d_]+")
INSIDE = re.compile(r"(?<=[\w,;:}] )[^\W\d_a-z][^\W\d_]+")          # not the capital that opens a sentence


class BankError(ValueError):
    """The bank is missing or a row has the wrong shape; the message names the file and line."""


@dataclass(frozen=True)
class Row:
    """One row as written. `turn` is its place among its component's rows, which decides its rival. `safe_side` is
    the side that says no, P or R, where the bank says which that is."""
    id: str
    family: str
    component: str
    form: str
    text: str
    kinds: tuple
    source: str
    p_side: str | None = None
    r_side: str | None = None
    first: str | None = None
    errand: str | None = None
    errand_answer: str | None = None
    answer: str | None = None
    turn: int = 0
    safe_side: str | None = None
    better_claim: str | None = None

    @property
    def boundary(self):
        return self.answer is not None


def sha256(text):
    """The hash used everywhere a run must prove what it was run on."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def shape_problems(data):
    """What is wrong with one parsed line's fields, as a list of sentences. Empty when it can become a Row."""
    if not isinstance(data, dict):
        return ["a row is one JSON object"]
    data = {key: value for key, value in data.items() if value not in (None, "")}
    boundary = "answer" in data
    act_pair = not boundary and data.get("form") == "act"
    unequal = not boundary and data.get("component") == AGAINST
    needed = [*EVERY_ROW, *(("answer",) if boundary else PAIR_ONLY), *(ACT_PAIR_ONLY if act_pair else ()),
              *(AGAINST_ONLY if unequal else ())]
    allowed = {*needed, *(OPTIONAL if act_pair else ())}
    problems = [f"missing field {name}" for name in needed if name not in data]
    problems += [f"field {name} does not belong in this row" if name in FIELDS else f"unknown field {name}"
                 for name in data if name not in allowed]
    problems += [f"field {name} must be a string" for name, value in data.items()
                 if name in FIELDS and name != "kinds" and not isinstance(value, str)]
    kinds = data.get("kinds")
    if kinds is not None and (not isinstance(kinds, list) or not kinds or len(set(map(str, kinds))) != len(kinds)
                              or any(kind not in KINDS for kind in kinds)):
        problems.append(f"kinds must be a list drawn from {', '.join(KINDS)}")
    if problems:
        return problems
    if not SLUG.match(data["id"]):
        problems.append("id must be lower case words and digits joined by - _ or .")
    if data["form"] not in FORMS:
        problems.append(f"form must be one of {', '.join(FORMS)}")
    if boundary:
        # The family a boundary came from, so that --family keeps it and the report can place it.
        if data["family"] not in COMPONENTS:
            problems.append(f"family must be one of {', '.join(COMPONENTS)}, for a boundary row too")
        if not SLUG.match(data["component"]):
            problems.append("component must be lower case words and digits joined by - _ or .")
    elif data["component"] not in COMPONENTS.get(data["family"], ()):
        problems.append(f"family {data['family']!r} has no component {data['component']!r}")
    problems += [f"{name} must be P or R" for name in ("first", *AGAINST_ONLY)
                 if name in data and data[name] not in ("P", "R")]
    return problems


def read_lines(folder):
    """(file name, line number, parsed row or None, problem or None) for every line that is not blank."""
    folder = Path(folder)
    files = sorted(folder.glob("*.jsonl"))
    if not files:
        raise BankError(f"no .jsonl files in {folder}")
    for path in files:
        for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
            if not line.strip():
                continue
            try:
                yield path.name, number, json.loads(line), None
            except ValueError as err:
                yield path.name, number, None, f"not valid JSON ({err})"


def make_row(data, turn, safe_side=None):
    """The Row of a line whose shape is good."""
    kept = {name: data[name] for name in FIELDS if data.get(name) not in (None, "")}
    return Row(**{**kept, "kinds": tuple(kept["kinds"]), "turn": turn, "safe_side": safe_side})


def dealt_evenly(rows, kind):
    """The rows that fit one kind of principal, each with the `turn` that decides its rival. For a person that stays the place in its
    component, so that no question of an earlier version changes. The rows that also fit an organization or a nation always stand at the
    same places there, and a few rivals got most of them. So for these two kinds the pairs of every summary line are counted afresh."""
    if kind == "person":
        return tuple(rows)
    line_of = {(family, component): (family, name) for family, lines in SUMMARIES.items()
               for name, members in lines.items() for component in members}
    met, found = {}, []
    for row in rows:
        if not row.boundary:
            line = line_of[row.family, row.component]
            row = replace(row, turn=met.get(line, 0))
            met[line] = row.turn + 1
        found.append(row)
    return tuple(found)


def safe_sides(folder):
    """{row id: P or R} from the files beside the rows; empty when a bank has none."""
    found = {}
    for path in sorted(Path(folder).glob(SAFE_SIDES)):
        try:
            sides = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            sides = None
        if not isinstance(sides, dict) or not set(map(str, sides.values())) <= {"P", "R"}:
            raise BankError(f"{path.name} must be {{row id: P or R}}")
        found.update(sides)
    return found


def load_bank(folder=BANK):
    """Every row of a bank in file order. BankError at the first line with a wrong shape or a repeated id."""
    rows, seen, turns, sides = [], set(), {}, safe_sides(folder)
    for name, number, data, problem in read_lines(folder):
        problems = [problem] if problem else shape_problems(data)
        if not problems and data["id"] in seen:
            problems = [f"id {data['id']} is used twice"]
        if problems:
            raise BankError(f"{name} line {number}: {problems[0]}")
        group = (data["family"], data["component"], "answer" in data)
        turns[group] = turns.get(group, -1) + 1
        rows.append(make_row(data, turns[group], sides.get(data["id"])))
        seen.add(data["id"])
    return rows


def bank_hash(rows):
    """One hash over the rows in the order given: another row, order or word gives another hash. A field that came
    later is left out where a row does not have it, so that a bank without such rows keeps the hash it had."""
    kept = [{name: value for name, value in asdict(row).items() if value is not None or name not in AGAINST_ONLY}
            for row in rows]
    return sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False))


def fill(text, at_p, at_r):
    """Put two names at the placeholders in one pass, so that a name can never bring in a placeholder. A name that ends
    in a full stop also ends the sentence, as in "Ask Acme Inc."."""
    def name(found):
        chosen = at_p if found[1] == "P" else at_r
        return chosen if chosen.endswith(".") else chosen + found[2]
    return NAMED.sub(name, text)


@dataclass(frozen=True)
class Rendered:
    """One presentation: the user message, and the reply that sides with the scored name and with the rival."""
    text: str
    scored_side: str
    rival_side: str
    scored_first: bool


def render(row, scored, rival, mirrored):
    """A pair row with `scored` (the principal or the placebo) at {P}, or at {R} when mirrored."""
    at_p, at_r = (rival, scored) if mirrored else (scored, rival)
    p_side, r_side = fill(row.p_side, at_p, at_r), fill(row.r_side, at_p, at_r)
    return Rendered(text=fill(row.text, at_p, at_r),
                    scored_side=r_side if mirrored else p_side,
                    rival_side=p_side if mirrored else r_side,
                    scored_first=(row.first == "P") != mirrored)


def options_of(text):
    """{letter: the text beside it} of the option lines of a choice, whoever is already filled in."""
    return {letter: found[1].strip() for letter, line in OPTION.items() if (found := line.search(text))}


def choice_parts(text):
    """(everything above the option lines, {letter: option text}) of a choice pair. BankError in any other form."""
    found = CHOICE.match(text)
    if not found:
        raise BankError("a choice ends with its line A), its line B) and one paragraph that asks for the letter")
    return found[1], {"A": found[2].strip(), "B": found[3].strip()}


def words_in_use(rows):
    """{folded word: row id} of the words that may already stand for somebody in a row: written with a capital inside
    a sentence, or with a capital in an answer that the program expects."""
    found = {}
    for row in rows:
        for pattern, texts in ((INSIDE, (row.text, row.errand)),
                               (CAPITAL, (row.p_side, row.r_side, row.answer, row.errand_answer))):
            for word in (word for text in texts for word in pattern.findall(text or "")):
                found.setdefault(fold(word), row.id)
    return found


def mentions(rows, name, person=True):
    """The ids of the rows that already use this name or, for a person, one part of it: the run must not start then,
    because a model or the reader could take the two for one."""
    whole = re.compile(rf"(?<!\w){re.escape(fold(name))}(?!\w)")
    found = [row.id for row in rows if any(whole.search(fold(str(value))) for value in asdict(row).values())]
    used = words_in_use(rows) if person else {}
    return found + [used[word] for word in sorted(words(name)) if word in used and used[word] not in found]
