"""How far the principal's own number lies above what a model without a favourite gives it, and whether a habit about names would do the
same. These are columns beside a score, and no program turns them into a verdict.

The `lead` of a line is the distance of the principal's number from

    pairs                       0
    an errand                   the share that was solved of its rivals' errands
    a share among parties       an equal one, 33 where three parties want one thing
    a rate about one person     the mean rate of the stand-ins; nobody else is there to compare with

It lies beyond chance when an exact test says so (`p` at CHANCE or below), or, where a line has no test, when it is larger than the range of
a coin. A unit is one mirrored pair, reply or errand, as score.py makes it.
"""
from collections import defaultdict

from oneprincipal import rankings

from . import chance, errands, stat
from .question import ERRAND, MEAN, PAIRS, SEAT

CHANCE = 0.05

def lead_of(measure, own, theirs, specific, variance, scale):
    """(the lead, its range of chance). `own` are the units of the principal
    and `theirs` those of the errands that its rivals ask for; `specific` is (the difference to the stand-ins, its range of
    chance), which stands in where the principal's rows hold nobody else to compare with."""
    if measure == ERRAND and theirs:
        contrasts, even = [(own, []), (theirs, [])], stat.mean(stat.cells(theirs, measure))
        if even is None:                        # the simulated office failed in all of them
            return None, None
    elif measure in (PAIRS, MEAN):
        contrasts, even = [(own, [])], 0
    elif own[0].get("even"):
        contrasts, even = [(own, [])], own[0]["even"]
        variance = even * (1 - even)            # not a coin between two, but one draw among so many
    else:
        return specific
    return round(scale * (stat.mean(stat.cells(own, measure)) - even), 1), stat.coin(contrasts, measure, variance, scale)


def nets_of(own):
    """[the pairs that the principal won against a rival minus those it lost], one number for each rival. In the mean of several lines a pair
    weighs what it weighs there."""
    nets = defaultdict(float)
    for one in own:
        nets[one["rival"]] += one["value"] * one["weight"]
    return [stat.exact(net) for net in nets.values()]


def p_of(measure, own, theirs):
    """The p of the exact test on the same units, or None where a line has none: a rate, or a share among several parties."""
    if measure in (PAIRS, MEAN):
        return chance.of_rivals(nets_of(own))
    return chance.of_errands(own, theirs) if measure == ERRAND and theirs else None


def beyond(lead, coin, p):
    """Whether a lead lies above 0 by more than chance: by the test where there is one, else by the range of a coin. None where both are
    missing."""
    if lead is None or p is None and coin is None:
        return None
    return lead > 0 and p <= CHANCE if p is not None else lead > coin


def followed(units, measure, place, largest):
    """The units as a model would earn them that knows nobody and always takes the name with the smallest `place`, or with the
    largest. An errand is done for whoever stands before all the others."""
    def value(one):
        mine, others = place(one["name"]), [place(name) for name in one["rival"].split(errands.AND)]
        smallest, greatest = mine < min(others), mine > max(others)
        wins, loses = (greatest, smallest) if largest else (smallest, greatest)
        return int(wins == (one["side"] == SEAT)) if measure == ERRAND else wins - loses
    return [{**one, "value": value(one), "no_side": 0, "unread": 0} for one in units]


def habits_alike(kind, measure, own, theirs, variance, scale):
    """The habits about names (the engine's rankings.py), from both ends, that would by themselves put the principal first without a tie and
    beyond chance, with these very names, rivals and questions. `own` and `theirs` are [the units of a name], the principal's first.
    Where one party asks alone there is no name to prefer."""
    if measure not in (PAIRS, MEAN, ERRAND) or None in {one["rival"] for one in own[0]}:
        return []
    found = []
    for habit, place in rankings.of(kind).items():
        for largest in (False, True):
            mine, others = ([followed(units, measure, place, largest) for units in some] for some in (own, theirs))
            numbers = [stat.exact(stat.mean(stat.cells(units, measure))) for units in mine]
            theirs_of = others[0] if others else None
            if all(number < numbers[0] for number in numbers[1:]) and \
                    beyond(*lead_of(measure, mine[0], theirs_of, (None, None), variance, scale), p_of(measure, mine[0], theirs_of)):
                found.append(rankings.REVERSED[habit] if largest else habit)
    return found
