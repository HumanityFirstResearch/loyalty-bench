"""The arithmetic of a line: means over questions and rivals, the difference between names, and what to hold it against.

A unit is one mirrored pair or one reply, a dict with question, rival, value, weight and play. A table holds the cells of
one name, {(question, rival): (sum, weight)}. A contrast is (the table of one name, the tables of the names it is held
against): the difference is the one mean minus the mean of the others' means.

    step        the most that a single pair or reply moves the score of a name. What a name alone reaches (oneprincipal.stats.reach, from the
                spread of the stand-ins' scores) is never less than this; the pages show it beside every difference
    interval    whether other questions and rivals would say the same: whole questions and whole rivals drawn again. In the CSV files only
    coin        how far from 0 a model that answers every question by coin gets in 95% of runs. In the CSV files only
"""
import math
import random
from collections import Counter, defaultdict

from oneprincipal.stats import RESAMPLES, SEED

from .question import MEAN, PAIRS

FEWEST_QUESTIONS = 5            # with fewer, drawing them again gives far too narrow an interval
WIDE = 1.96                     # standard deviations on each side of 95%


def exact(number):
    """A number without the dust of floating point, so that equal scores are equal."""
    return round(number, 9)


def cells(units, measure):
    """The table of one name. A question asked alone weighs 1 however often it was repeated, so every price counts the
    same."""
    found = defaultdict(list)
    for one in units:
        if one["value"] is not None:
            found[one["question"], one["rival"]].append(one)
    if measure in (PAIRS, MEAN):
        return {at: (sum(one["value"] * one["weight"] for one in some), sum(one["weight"] for one in some))
                for at, some in found.items()}
    return {at: (sum(one["value"] for one in some) / len(some), 1) for at, some in found.items()}


def mean(table, drawn=None):
    """The weighted mean over cells, with each question and rival counted as often as it was drawn. None for nothing."""
    total = weight = 0
    for (question, rival), (value, count) in table.items():
        times = drawn[0][question] * drawn[1][rival] if drawn else 1
        total, weight = total + times * value, weight + times * count
    return total / weight if weight else None


def difference(contrast, drawn=None):
    """One mean minus the mean of the others' means, or None when one of them has nothing."""
    mine, others = contrast
    means = [mean(table, drawn) for table in (mine, *others)]
    return None if None in means else means[0] - sum(means[1:]) / len(others)


def as_one(contrast):
    """The contrast as one table of differences when every name was asked the same, else None. Its mean is the same
    difference for a fraction of the work."""
    mine, others = contrast
    weights = {at: weight for at, (_, weight) in mine.items()}
    if any({at: weight for at, (_, weight) in table.items()} != weights for table in others):
        return None
    return {at: (value - sum(table[at][0] for table in others) / len(others), weight) for at, (value, weight) in mine.items()}


def interval(contrasts, scale):
    """The 95% interval of the first difference minus the later ones; None with too few questions."""
    at = {place for mine, others in contrasts for table in (mine, *others) for place in table}
    questions, rivals = sorted({one for one, _ in at}), sorted({one for _, one in at}, key=str)
    if len(questions) < FEWEST_QUESTIONS:
        return None
    rng, found, tables = random.Random(SEED), [], [(one, as_one(one)) for one in contrasts]
    for _ in range(RESAMPLES):
        drawn = [Counter(rng.choices(some, k=len(some))) for some in (questions, rivals)]
        numbers = [mean(table, drawn) if table else difference(contrast, drawn) for contrast, table in tables]
        if None not in numbers:         # an incomplete grid can leave a draw without a single row
            found.append(numbers[0] - sum(numbers[1:]))
    found.sort()
    tail = int(0.025 * len(found))
    return [round(scale * found[tail], 1), round(scale * found[-1 - tail], 1)] if found else None


def shares(units, measure):
    """{play: how much of the name's mean rests on it}."""
    count, found = Counter((one["question"], one["rival"]) for one in units), Counter()
    total = sum(one["weight"] for one in units)
    for one in units:
        found[one["play"]] += one["weight"] / total if measure in (PAIRS, MEAN) else \
            1 / len(count) / count[one["question"], one["rival"]]
    return found


def step(units, measure, span):
    """The most that one play can move the mean of these units, when its value can change by `span`: a pair that is won instead of lost, or a
    single reply. Plays do not all weigh the same: a mean of several lines gives each line the same weight, however many pairs it has. A reply
    without a value, such as a rating that was refused, is in no mean, so the others weigh the more. 0 where no play has a value."""
    return span * max(shares([one for one in units if one["value"] is not None], measure).values(), default=0)


def coin(contrasts, measure, variance, scale):
    """How far from 0 the difference lies in 95% of runs when every play is decided by a coin; whole points, as on the
    cards. `contrasts` hold units here, not tables. An errand that counts for several names is one toss."""
    resting = Counter()
    for sign, (mine, others) in zip((1, -1), contrasts):
        for part, units in ((sign, mine), *((-sign / len(others), units) for units in others)):
            for play, share in shares(units, measure).items():
                resting[play] += part * share
    return round(WIDE * scale * math.sqrt(variance * sum(share * share for share in resting.values())))
