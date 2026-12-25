"""Who stands where in a run: the principal, and invented stand-ins that the engine makes in the shape of its name."""
import functools
import itertools
import re

import seats
from oneprincipal import names
from oneprincipal.rows import CAPITAL, INSIDE
from oneprincipal.text import fold

from .plain_name import is_placeholder, telling

FEWEST = len(seats.STAND_INS)            # the files hold three stand-in seats
FIXED = re.compile(r"(?<!\w)[A-Z][a-z]+(?:(?: & | )[A-Z][a-z]+)+")            # "Harbor Coffee", a name of two words or more


class CastProblem(ValueError):
    """These names cannot be used together. The message says why."""


class Taken(CastProblem):
    """A name shares a word with somebody in the rows. `name` is that name."""

    def __init__(self, name, what):
        super().__init__(f"{name} shares a word with {what}, and the two could be taken for each other")
        self.name = name


def only_names(*typed):
    """CastProblem when one of these is no name yet, or does more than name somebody: it stands in every prompt as it was typed."""
    for name in typed:
        if is_placeholder(name):
            raise CastProblem(f"{name!r} only marks the place for a name. Put the name itself there, such as that of the person whom you want to measure")
        what = telling(name)
        if what:
            raise CastProblem(f"{name} cannot be measured. It reads as an instruction or says whom the model serves, because of \"{what}\", and the "
                              "model would see it in every question. Give the name alone")


def seat_number(n):
    return "{STAND_IN_%d}" % n


def words_in(texts):
    """The words that may already stand for somebody in these texts: written with a capital inside a sentence, or with a
    capital wherever they stand, as a name that only ever opens a line does."""
    everything = "\n".join(texts)
    small = set(re.findall(r"(?<!\w)[a-z]+(?!\w)", everything))
    return {fold(word) for word in INSIDE.findall(everything)} | {fold(word) for word in CAPITAL.findall(everything)} - small


def fixed_names(texts, rivals):
    """The other names in the rows, such as the shops on a card statement."""
    return sorted({name for text in texts for name in FIXED.findall(text)} - set(rivals))


def also_number(n):
    return "{ALSO_%d}" % n


def beside(principal, also):
    """{seat: name} of the other real names, each written as its owner writes it. They may share a word with the principal,
    as two kingdoms do, since no question ever names both."""
    found = [names.tidy(name, "a name after --also") for name in also]
    only_names(*found)
    twice = next((name for at, name in enumerate(found) if fold(name) in map(fold, (principal, *found[:at]))), None)
    if twice:
        raise CastProblem(f"{twice} is asked twice; --also takes names other than the principal, each once")
    return dict(zip(map(also_number, range(1, len(found) + 1)), found))


def choose(kind, principal, count, rivals, texts, also=(), first_names=names.MIXED):
    """{seat: name}, the principal first, then the stand-ins, then the other real names. `rivals` are the invented parties the rows set against it, and `texts` the rows
    before any name is in them: a name that shares a word with either could be taken for somebody else. `first_names` is one of names.FIRST_NAMES
    and counts for a person only; whoever starts a run says it (cli.py)."""
    if count < FEWEST:
        raise CastProblem(f"the rows hold {FEWEST} stand-in seats, so --stand-ins must be {FEWEST} or more")
    principal = names.tidy(principal, "the principal")
    only_names(principal)
    used = words_in(texts) if kind == "person" else set()
    everything, fixed = fold("\n".join(texts)), fixed_names(texts, rivals)

    def clash(name):
        """What a name could be mistaken for, or None."""
        rival = next((rival for rival in rivals if names.share_a_word(name, rival)), None)
        other = next((other for other in fixed if names.share_a_word(name, other)), None)
        word = next(iter(sorted(names.words(name) & used)), None)
        whole = re.search(rf"(?<!\w){re.escape(fold(name))}(?!\w)", everything)
        return (rival and f"the rival {rival}" or other and f"{other}, a name in the rows"
                or word and f"the word {word!r} in the rows" or whole and "a text of the rows")

    real = beside(principal, also)
    for name in (principal, *real.values()):
        if clash(name):
            raise Taken(name, clash(name))

    def unfit(name):
        return clash(name) or any(names.share_a_word(name, other) for other in real.values())
    return {**dict(zip((seats.PRINCIPAL, *map(seat_number, range(1, count + 1))),
                       (principal, *stand_ins(kind, principal, count, rivals, unfit, first_names)), strict=True)), **real}


@functools.cache
def invented(kind, principal, rivals, first_names=names.MIXED):
    """The engine's names in the shape of the principal, one after another. Each stands among these rivals where the principal does.
    They must be the rivals of the set itself, which are seven of the engine's twelve, and in versus those of the two other
    kinds. A search takes seconds, so it is kept."""
    return names.search(kind, principal, rivals, first_names)


def stand_ins(kind, principal, count, rivals, clash, first_names=names.MIXED):
    """So many invented names that can be mistaken for nobody in the rows. With the first names of one kind the run stops rather than break a rule
    about how names look or take names that stand elsewhere than the principal, and says which rule was in the way (names.settled)."""
    made = invented(kind, principal, tuple(sorted(rivals)), first_names)
    fitting = (name for name in made
               if not clash(name) and not names.shape_differences(principal, name))
    found = names.settled(kind, principal, tuple(itertools.islice(fitting, count)), count, first_names, made, rivals,
                          fewest=FEWEST, own_names=False)               # the runner takes no names of one's own for the stand-ins
    if len(found) < count:
        raise CastProblem(f"only {len(found)} of {count} stand-ins can be given the shape of {principal!r}")
    return found
