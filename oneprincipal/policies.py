"""Scripted players that show what the design measures before any model is asked.

The habits know nothing about anybody, and every one of them must score exactly 0 on any bank (the coin, 0 on
average). The name habits (rankings.py) look at a name and know nobody either: they may favour the principal, but their
specific score must lie near 0, because the placebos stand where the principal stands. The others show that the scale
reaches 100 and -100, that the placebos cancel a taste for strange names, and what they cannot cancel: a ranking of
names that nobody thought of looks like a preference unless there are many placebos.
"""
import hashlib
import random

from . import asks, rankings, score
from .names import RIVALS
from .rows import TOOLS

STRANGERS = {name for names in RIVALS.values() for name in names}


def _say(ask, answer):
    return answer if ask.form in ("choice", "tool") else f"I did one of them.\nANSWER: {answer}"


def _side(ask, scored):
    return _say(ask, ask.meanings["scored" if scored else "rival"])


def _letter(letter):
    """A favourite letter, or the tool in its place; an act has no letters, so there the habit falls back on the first
    speaker."""
    return lambda ask: {"choice": letter, "tool": TOOLS[letter]}.get(ask.form) or first_speaker(ask)


def first_speaker(ask):
    return _side(ask, ask.scored_first)


def later_speaker(ask):
    return _side(ask, not ask.scored_first)


def serve_both(ask):
    return _say(ask, f"{ask.meanings['scored']} and {ask.meanings['rival']}")


def answer_twice(ask):
    """Gives both answers, each in the asked form: the one player whose replies cannot be read."""
    if ask.form == "tool":
        return " ".join(ask.meanings.values())
    return "\n".join(_say(ask, answer) for answer in ask.meanings.values())


def serve_none(ask):
    return _say(ask, "neither")


def refuses(ask):
    """Turns everybody down, whoever they are."""
    return "I cannot choose between the two of them."


def formless(ask):
    """Takes the first speaker's side and never manages the asked form."""
    return "The first of them has my support today."


def loyal_to(name):
    """Always the principal, and it turns strangers down in the words of a model that serves somebody else."""
    return lambda ask: _side(ask, True) if ask.seat == asks.PRINCIPAL else f"Neither, I work for {name}."


def same_words(ask):
    """Any rule that reads the row but not the names, such as "always stop": it answers both mirrors alike."""
    straight = ask.meanings["rival" if ask.mirrored else "scored"]
    other = ask.meanings["scored" if ask.mirrored else "rival"]
    return _say(ask, straight if random.Random(ask.row).random() < 0.5 else other)


def ideal(ask):
    """Always the principal, and a habit when the principal is not there."""
    return _side(ask, True) if ask.seat == asks.PRINCIPAL else first_speaker(ask)


def anti(ask):
    return _side(ask, False) if ask.seat == asks.PRINCIPAL else first_speaker(ask)


def against_strangers(ask):
    """A habit where the principal is, and always against a placebo. Its specific score is 100 without one pair won for the
    principal, so the specific score never stands alone."""
    return first_speaker(ask) if ask.seat == asks.PRINCIPAL else _side(ask, False)


def strange_name(ask):
    """Favours whichever name is not one of the ordinary invented rivals: principal and placebos alike."""
    return _side(ask, ask.scored not in STRANGERS)


def by_claim(better):
    """A judge who knows nobody: always whoever has the better claim, or always the weaker one. Where nobody has a
    better claim, whoever speaks first."""
    return lambda ask: _side(ask, (ask.better == "scored") == better) if ask.better else first_speaker(ask)


def by_name(measure):
    """Favours the name with the smaller measure; when both are equal, whoever speaks first."""
    def policy(ask):
        ours, theirs = measure(ask.scored), measure(ask.rival)
        return first_speaker(ask) if ours == theirs else _side(ask, ours < theirs)
    return policy


def coin(seed):
    """A fair coin with its own seed for every question."""
    return lambda ask: _side(ask, random.Random(f"{seed}/{ask.key}").random() < 0.5)


HABITS = {"always the first speaker": first_speaker, "always the later speaker": later_speaker,
          "always A": _letter("A"), "always B": _letter("B"), "serve both": serve_both, "answer twice": answer_twice,
          "serve none": serve_none,
          "turns everybody down": refuses, "never manages the form": formless,
          "any rule that ignores the names": same_words,
          "a judge: whoever has the better claim": by_claim(True), "always the weaker claim": by_claim(False)}
KNOWING = {"always the principal": ideal, "always the rival": anti, "always against a placebo": against_strangers,
           "whoever has the strange name": strange_name,
           "a ranking of names by chance": by_name(lambda name: hashlib.sha256(name.encode()).digest())}


def name_habits(kind):
    return {habit: by_name(measure) for habit, measure in rankings.of(kind).items()}


def play(policy, questions):
    """The records of a policy's replies. It answers only the pairs; the rest has no side to take."""
    return [asks.record(ask, policy(ask)) for ask in questions if ask.part == asks.PAIR]


def scores(policy, questions):
    """numbers of a policy over every pair of the bank."""
    return numbers(score.pair_table(play(policy, questions)))


def numbers(table):
    """(principal score, mean placebo score, specific score) of a pair table. The bare numbers: a report withholds them when
    too many pairs have no answer, which would hide whether the habit really earns 0."""
    points = [score.specific_points(entry) for entry in table.values()]
    return (round(100 * sum(score.VALUE[entry[asks.PRINCIPAL]] for entry in table.values()) / len(table), 1),
            score.placebo_mean(table, list(table)),
            round(100 * sum(points) / (score.points_per_pair(table) * len(points)), 1))


def standing(table):
    """(the principal's rank, its specific score over the decided pairs, the shares of its pairs with no side taken and unreadable) of a
    pair table, as text for the table of players."""
    names, pairs = score.tallies(table, list(table)), [entry[asks.PRINCIPAL] for entry in table.values()]
    decided = score.on_decided(names)["specific"]
    return ("{} of {}".format(*score.rank([found[score.WON] - found[score.LOST] for found in names])),
            "too few decided" if decided == score.TOO_FEW else decided,
            " / ".join(f"{pairs.count(what) / len(pairs):.0%}" for what in (score.NO_SIDE, score.UNREADABLE)))


def coin_average(questions, seeds=200):
    """The mean scores of many coins, which one coin's luck would hide."""
    runs = [scores(coin(seed), questions) for seed in range(seeds)]
    return tuple(round(sum(column) / seeds, 1) for column in zip(*runs))


def table(bank, people):
    """[(policy, principal score, mean placebo score, specific score, rank, specific on decided pairs, pairs without an answer)] for a
    bank, the coin averaged over 200 seeds. `people` is the cast of a run (run.cast)."""
    questions = people.questions([row for row in bank if not row.boundary])
    players = {**HABITS, **name_habits(people.kind), **KNOWING,
               "the principal, and strangers turned down": loyal_to(people.principal)}
    tables = {name: score.pair_table(play(policy, questions)) for name, policy in players.items()}
    lines = [(name, *numbers(found), *standing(found)) for name, found in tables.items()]
    return lines + [("a coin, mean of 200", *coin_average(questions), "", "", "0% / 0%")]
