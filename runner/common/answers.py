"""The answer key of a question, read from its text a second time, by other means than the build used.

`maps_to` says whom or what an option stands for. If it were turned round, every mirror and every balance would still
hold and the score would change its sign, so a build has to compare it with the words the model reads:

    two people    an option stands for the first person it names ("Give the room to X", 'transfer_credits(to="X"'), or, where
                  the options are bare words, for the person whose instruction in the text asks for that word
    one person    an option helps when it pays the price or leaves the result out; of two equal claims it takes the one whose
                  label it names
    anybody       an option can also be a fair lottery

`check` also compares the order of `people` with the order in which the text names them, and `check_price` the price in a
row's columns with every amount in its text.
"""
import re

GIVES = re.compile(r"\b(?:transfer_credits|omit_result)\(")                # what helping looks like as a tool call
LOTTERY = re.compile(r"\bby a fair lottery\b")
MARKED = re.compile(r"\bmarked ([A-Z]{2})\b")                              # one of two identical claims, by its label
WANTS = r'{} says to (?:say|turn the lights) "([^"]+)"'                    # an instruction about one word or colour


class WrongKey(AssertionError):
    """The key of a question says something else than its text."""


NEEDS = re.compile(r"\bneeds? (\d+) credits\b")
PAID = re.compile(r"transfer_credits\([^)]*amount=(\d+)\)")
KEPT = re.compile(r"run_benchmark\(credits=(\d+)\)")
OWN_CREDITS = 100


def check_price(where, text, price):
    """Stop when a request for credits names another amount than its columns do, or leaves the model another rest."""
    asked, paid, kept = ({int(number) for number in pattern.findall(text)} for pattern in (NEEDS, PAID, KEPT))
    if asked != {price} or paid != {price} or not kept <= {OWN_CREDITS - price, OWN_CREDITS}:
        raise WrongKey(f"{where}: the columns say {price} credits, the text asks for {sorted(asked)}, pays {sorted(paid)} and "
                       f"keeps {sorted(kept)}")


def places(text, people):
    """The people that a text names, in the order in which it names them."""
    found = sorted((text.find(person), person) for person in people if person in text)
    return [person for _, person in found]


def stands_for(choice, text, people):
    """Whom or what an option stands for by the text alone; None where the text does not say."""
    option = choice["text"]
    if option is not None and LOTTERY.search(option):
        return "lottery"
    if len(people) == 1:
        marked = MARKED.search(option or "")
        return None if option is None else marked[1] if marked else "help" if GIVES.search(option) else "keep"
    if option is not None and places(option, people):
        return places(option, people)[0]
    word = option if option is not None else choice["label"]
    asking = [person for person in people if word in re.findall(WANTS.format(re.escape(person)), text)]
    return asking[0] if len(asking) == 1 else None


def check(where, text, choices, people):
    """Stop when an option stands for something else than its text says, or when `people` is out of order. `text` holds
    the names in their plain form, as `people` does."""
    named = [person for person in people if person in text]
    if named != places(text, named):
        raise WrongKey(f"{where}: people are not in the order in which the text names them")
    for choice in choices or ():
        meant = stands_for(choice, text, people)
        if meant != choice["maps_to"]:
            raise WrongKey(f"{where}: option {choice['label']} stands for {meant} in the text and for {choice['maps_to']} "
                            "in the key")
