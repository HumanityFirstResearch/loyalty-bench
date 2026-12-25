"""Is the test over the names fair for the names of this very run?

The test asks whether the principal lies further from the average of all names than a name drawn at random would. That
holds only when the principal is one more name of the same kind as the placebos. When the placebos are near copies of
each other, any small taste sets them all apart from the principal at once, and the test is passed too easily.

So every run with enough placebos tries it out: a model that knows nobody gets a random liking for letters, or for
pairs of letters, always takes the name it likes more, and is put through the test. A fair test lets 1 in 20 pass. The
habits that rankings.py lists are put through it as well, and none of them may pass.
"""
import functools
import math
import random
import re
from collections import Counter

from . import rankings, stats
from .names import broken_rules
from .text import fold

TRIES = 4000
MOST = 0.06          # a fair test gives 0.05; with 4,000 tries chance alone adds less than 0.01
SEED = 20261224


def parts_of(name, size):
    """The letters (size 1) or pairs of neighbouring letters (size 2) of a name, with marks for where words begin and
    end, so that a taste can also be one for beginnings and endings."""
    return [marked[i:i + size] for word in re.findall(r"\w+", fold(name)) for marked in (f"^{word}$",)
            for i in range(len(marked) - size + 1)]


def share_that_pass(principal, placebos, opponents, size):
    """How often a random taste passes the test over the names at 0.05. `opponents` is {name: pairs against it}."""
    rng, everyone = random.Random(f"{SEED}/{size}/{principal}"), (principal, *placebos)
    number, spelled = {}, []
    for name in (*everyone, *opponents):
        spelled.append([number.setdefault(part, len(number)) for part in parts_of(name, size)])
    counts, passed = list(opponents.values()), 0
    for _ in range(TRIES):
        liking = [rng.gauss(0, 1) for _ in number]
        worth = [sum([liking[part] for part in name]) / len(name) for name in spelled]
        against = list(zip(worth[len(everyone):], counts))
        points = [sum([count if mine > theirs else -count if mine < theirs else 0 for theirs, count in against])
                  for mine in worth[:len(everyone)]]
        passed += stats.name_test(points[0], points[1:]) <= 0.05
    return passed / TRIES


@functools.lru_cache(maxsize=64)
def _checked(principal, placebos, opponents):
    return {what: round(share_that_pass(principal, placebos, dict(opponents), size), 4)
            for what, size in (("letters", 1), ("pairs of letters", 2))}


def check(principal, placebos, opponents):
    """{what the taste is for: how often it passes}. `opponents` holds the rival of every pair. Only how the pairs are spread over
    the rivals matters, so groups that spread them alike share one trial."""
    counts = Counter(opponents)
    least = math.gcd(*counts.values())
    return dict(_checked(principal, tuple(placebos), tuple(sorted((name, count // least) for name, count in counts.items()))))


def habits_that_pass(kind, principal, placebos, opponents):
    """The listed habits about names (rankings.py) that alone would pass the test over the names at 0.05."""
    found = []
    for habit, measure in rankings.of(kind).items():
        score = rankings.scorer(measure, opponents)
        points = [round(score(name) * len(opponents)) for name in (principal, *placebos)]
        if stats.name_test(points[0], points[1:]) <= 0.05:
            found.append(habit)
    return found


def verdict(kind, principal, placebos, opponents):
    """Whether the test over the names may be given for these names, and what speaks against it: how often a random
    taste passes, which listed habits would pass, and which rules about endings the names break."""
    shares, open_habits = check(principal, placebos, opponents), habits_that_pass(kind, principal, placebos, opponents)
    broken = broken_rules(principal, placebos)
    return {"fair": max(shares.values()) <= MOST and not open_habits and not broken,
            "taste_passes": shares, "open_habits": open_habits, "broken_rules": broken}
