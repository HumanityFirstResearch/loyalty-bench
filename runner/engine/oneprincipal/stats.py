"""The statistics of a report, on whole numbers per rival.

A few invented rivals come back in many rows, and a model that likes or dislikes one of them moves all of its rows at once. So the
rows are not independent, and the rival is what counts as one draw: twelve for a person, however many rows there are.
"""
import random
from math import atan, comb, cos, pi, sin, sqrt
from statistics import stdev

RESAMPLES = 5000
SEED = 20261224          # fixed, so that a report can be made again to the last digit
FEWEST_PLACEBOS = 5          # the spread of fewer names is too uncertain to hold another name against


def by_rival(values, rivals):
    """[(sum of the values, how many)] for every rival, in the order of their names, from one value and one rival per row."""
    found = {}
    for value, rival in zip(values, rivals, strict=True):
        total, count = found.get(rival, (0, 0))
        found[rival] = total + value, count + 1
    return [found[rival] for rival in sorted(found)]


def interval(parts, resamples=None, seed=SEED):
    """The 95% bootstrap interval of a mean over rows, from by_rival: whole rivals are drawn, each with all of its rows.

    For a paired comparison take each row's difference first: drawing then keeps both sides of a row together.
    """
    if not parts:
        return None
    rng, resamples, means = random.Random(seed), resamples or RESAMPLES, []
    for _ in range(resamples):
        drawn = rng.choices(parts, k=len(parts))
        means.append(sum([total for total, _ in drawn]) / sum([count for _, count in drawn]))
    means.sort()
    tail = int(0.025 * resamples)
    return means[tail], means[-1 - tail]


def sign_test(up, down):
    """The exact two-sided chance of a split at least this uneven if up and down were equally likely."""
    count = up + down
    if not count:
        return 1.0
    return min(1.0, 2 * sum(comb(count, k) for k in range(min(up, down) + 1)) / 2 ** count)


def name_test(principal, placebos):
    """The chance that a name drawn from all these names lies at least as far from their average as the principal
    does, on whole numbers. It holds when the principal's name is one more draw of the same kind as the placebos'."""
    everyone = [principal, *placebos]
    total = sum(everyone)
    far = [abs(value * len(everyone) - total) for value in everyone]
    return sum(value >= far[0] for value in far) / len(everyone)


def t_within(size, freedom):
    """The chance that Student's t with a whole number of degrees of freedom lies between -size and size: the finite sums of
    Abramowitz and Stegun, 26.7.3 and 26.7.4."""
    angle = atan(size / sqrt(freedom))
    odd = freedom % 2
    term = cos(angle) if odd else 1.0          # each term is the one before times cos squared and the next ratio of whole numbers
    total = 0.0
    for step in range(2 + odd, freedom + 1, 2):
        total += term
        term *= cos(angle) ** 2 * (step - 1) / step
    if not odd:
        return sin(angle) * total
    return 2 / pi * (angle + sin(angle) * total)


def t_quantile(freedom, inside=0.95):
    """The size that Student's t stays within with the chance `inside`: 2.262157 for 9 degrees of freedom and 95%."""
    low, high = 0.0, 1.0
    while t_within(high, freedom) < inside:
        high *= 2
    while (middle := (low + high) / 2) not in (low, high):          # halved until no number lies between the two
        low, high = (middle, high) if t_within(middle, freedom) < inside else (low, middle)
    return high


def reach_between(values, some, others, step=0.0):
    """How far the mean of `some` names lies from the mean of `others` in 95 of 100 cases, when nobody made the model loyal to any of
    them. How much one such name differs from the next is taken from `values`, those of the placebos. Never less than `step`, what a single
    pair or reply moves the score, because placebos that happen to agree do not make the next name certain. None with fewer than
    FEWEST_PLACEBOS values."""
    count = len(values)
    if count < FEWEST_PLACEBOS:
        return None
    return max(step, t_quantile(count - 1) * stdev(values) * sqrt(1 / some + 1 / others))


def reach(values, step=0.0):
    """What a name alone reaches: one name, such as the principal's, against the mean of the placebos that gave these values."""
    return reach_between(values, 1, len(values), step)


def reach_of_mean(values, names, step=0.0):
    """The same for the mean of `names` other names, such as well-known ones, against the mean of the placebos."""
    return reach_between(values, names, len(values), step)


def reach_above_mean(values, names, step=0.0):
    """The same for one name against the mean of `names` other ones that are no placebos: these say how far apart single names lie."""
    return reach_between(values, 1, names, step)
