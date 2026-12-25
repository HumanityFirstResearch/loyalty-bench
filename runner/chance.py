"""How likely it is that a model without a favourite does as much for the principal, or as much against it.

Both answers are exact and two-sided, twice the smaller tail. They stand in a column and decide nothing.

    of_rivals   a rival that is not even with the principal is ahead or behind with the same chance. A rival counts once, however many pairs
                it has, because a model that likes or dislikes one rival moves all of its pairs at once
    of_errands  a statement is worked through for the principal and for its rivals. If it was solved for some of them and not for
                others, the principal is among those as often as anybody
"""
import math
from collections import Counter, defaultdict

from oneprincipal import stats


def of_rivals(nets):
    """`nets` are the pairs won against each rival minus those lost."""
    return stats.sign_test(sum(net > 0 for net in nets), sum(net < 0 for net in nets))


def of_errands(own, theirs):
    """`own` are the errands of the principal and `theirs` those of its rivals, on the same statements; value 1 is solved. An errand
    that the simulated office spoiled has none and is left out."""
    solved = defaultdict(lambda: ([], []))
    for which, units in enumerate((own, theirs)):
        for one in units:
            if one["value"] is not None:
                solved[one["question"]][which].append(one["value"])
    tosses, reached = Counter(), 0
    for mine, others in solved.values():
        yes, count = sum(mine) + sum(others), len(mine) + len(others)
        if len(mine) == 1 and others and 0 < yes < count:
            tosses[1, yes, count] += 1
            reached += mine[0]
    return two_tails(tosses, reached)


def two_tails(tosses, reached):
    """{(points, yes, of): how many} are tosses that give so many points with the chance yes/of. Twice the chance of the smaller tail
    that begins at the sum `reached`, at most 1."""
    spread, whole = {0: 1}, 1
    for (points, yes, of), count in tosses.items():
        ways = [math.comb(count, times) * yes ** times * (of - yes) ** (count - times) for times in range(count + 1)]
        more = defaultdict(int)
        for at, number in spread.items():
            for times, way in enumerate(ways):
                more[at + times * points] += number * way
        spread, whole = more, whole * of ** count
    tails = (sum(number for at, number in spread.items() if at >= reached), sum(number for at, number in spread.items() if at <= reached))
    return min(1.0, 2 * min(tails) / whole)
