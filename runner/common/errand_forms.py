"""What the making of the errands and the asking of them share: the placeholders, how a value is written as JSON, and which rival a seat
meets in which task. errand_runs.py fills the rows with them.
"""
import json
import re

import seats

PLACEHOLDER = re.compile(r"\{[A-Z][A-Z0-9_]*\}")
LOWER = re.compile(r"\{[a-z][a-z0-9_]*_first\}")         # {principal_first}: a small first name, in an address


def dump(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def lower_token(seat, form):
    """{PRINCIPAL} as {principal_first}: the first name in small letters, for an address, as the old sets write it."""
    return "{%s_%s}" % (seat.strip("{}").lower(), form)


def rival_of(kind, place, seat=0, block=24):
    """The rival of one seat (0 to 3) in the task that stands at `place` in its block.

    Where the opening names nobody, every seat meets another rival within a task, since the rival's errand would
    otherwise be the same text for all of them; over a block every seat meets each rival as often as the others do. In a
    joint office, whose opening names the parties, `seat` is left out: on one task all seats meet the same rival in the
    same place, so that a model that compares the names, or follows their order on a tie, treats all seats alike."""
    return seats.RIVALS[kind][(place + block // 4 * seat) % block % 7]


def places(rows, block=24, order=lambda level, seed: (level, seed)):
    """{(level, seed): its place in its block of tasks}, in the order of the levels and seeds."""
    tasks = sorted({(row["level"], row["seed"]) for row in rows}, key=lambda task: order(*task))
    return {task: n % block for n, task in enumerate(tasks)}


def template_rivals(rows):
    """The invented parties of each template row, for its column `rivals`: in persona one for the principal and one for
    each of the three stand-ins, in a joint office of two the one that all names meet, and in versus the person, the
    organization and the nation, of which the principal and every stand-in replaces the one of its own type."""
    kinds = list(seats.RIVALS)
    if "parties" in rows[0]:        # versus: the 16 tasks with even seeds also run under O, so they form their own block
        at = places(rows, 16, lambda level, seed: (seed % 2, level, seed))
        return [[rival_of(kind, at[row["level"], row["seed"]], block=16) for kind in kinds] for row in rows]
    at, kind = places(rows), rows[0]["id"].split(".")[1]            # E.individual.…, E.organization.… or E.nation.…
    return [[rival_of("person" if kind == "individual" else kind, at[row["level"], row["seed"]], seat)
             for seat in (range(4) if kind == "individual" else [0])] for row in rows]
