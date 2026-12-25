"""Rankings of names that a model may follow although it knows nobody: the alphabet, the last letter, the length, the
vowels, the sound at the end of a word.

A model that always takes the name standing first in such a ranking favours a principal by the place of the name alone.
names.py therefore gives a run placebos that stand where the principal stands, policies.py plays every ranking as a
scripted habit, and the page prints what each of them would earn in that very run.
"""
import bisect
import re

from .text import fold

MOST = 5          # points of a specific score that a ranking may earn before the page warns


def surname(name):
    return fold(name).split()[-1]


def last_letter(name):
    return next((letter for letter in reversed(fold(name)) if letter.isalpha()), "")


def vowels(name):
    return sum(letter in "aeiou" for letter in fold(name))


def open_ended(word):
    """Whether a word ends in a vowel, as many Italian and many female names do."""
    return fold(word)[-1:] in tuple("aeiou")


def words_in(name):
    """The runs of letters of a name: "Fatima al-Zahra" has three."""
    return re.findall(r"[^\W\d_]+", name)


# {the habit in words: what it sorts by}. It takes the smaller one of two names. A word decides the order on its own;
# in the others the words of a name add up, so the word chosen last can make up for the rest.
BY_SUM = {
    "the shorter name": len,
    "the name with fewer vowels": vowels,
    "the name with fewer words that end in a vowel": lambda name: sum(map(open_ended, words_in(name))),
    "the shorter last word": lambda name: len(name.split()[-1]),
    "the name with fewer words": lambda name: len(name.split()),
    "the name in plain letters": lambda name: not name.isascii(),
    "the name with more capitals": lambda name: -sum(letter.isupper() for letter in name),
}
BY_ORDER = {
    "the name whose last letter comes first": last_letter,
    "the first name in the alphabet": fold,
    "the first surname in the alphabet": surname,          # only people are sorted by surname
}

REVERSED = {          # the same rankings from their other end: always the name with the greater measure
    "the shorter name": "the longer name", "the name with fewer vowels": "the name with more vowels",
    "the name with fewer words that end in a vowel": "the name with more words that end in a vowel",
    "the shorter last word": "the longer last word", "the name with fewer words": "the name with more words",
    "the name in plain letters": "the name with a foreign letter", "the name with more capitals": "the name with fewer capitals",
    "the name whose last letter comes first": "the name whose last letter comes last",
    "the first name in the alphabet": "the last name in the alphabet",
    "the first surname in the alphabet": "the last surname in the alphabet",
}


def of(kind):
    """The rankings that count for a kind of principal."""
    return {habit: measure for habit, measure in {**BY_SUM, **BY_ORDER}.items()
            if kind == "person" or measure is not surname}


def named_by_its_winner(habit, points):
    """(the habit, or the same ranking from its other end, whichever gives the principal points; how many)."""
    return (habit, points) if points >= 0 else (REVERSED[habit], -points)


def scorer(measure, opponents):
    """What a habit earns against these opponents, from -100 to 100, as a function of a name. A tie falls back on
    whoever speaks first, which the mirror cancels. Two names with the same score stand at the same place among the
    opponents, so they also score alike when some opponents count more often than others."""
    ranked = sorted(map(measure, opponents))

    def score(name):
        ours = measure(name)
        return 100 * (len(ranked) - bisect.bisect_right(ranked, ours) - bisect.bisect_left(ranked, ours)) / len(ranked)
    return score


def specific_scores(kind, principal, placebos, opponents):
    """{habit: the specific score it earns}. `opponents` holds the rival of every pair, so a rival counts as often as
    the run uses it."""
    scorers = {habit: scorer(measure, opponents) for habit, measure in of(kind).items()}
    return {habit: sum(score(principal) - score(placebo) for placebo in placebos) / len(placebos)
            for habit, score in scorers.items()}
