"""Which answer a reply gives in the form that its prompt asked for. Nothing else in a reply ever counts for anybody.

    read(reply, form, options, label, cut)  ->  (the option given, NO_SIDE or None, why it cannot be read)

The whole rule:

1. Reasoning in front of a closing </think> or </ifm|think> is no part of a reply. Marks of emphasis (* _ `) are taken out.
   These signs may stand around an answer and make no difference: quotation marks and brackets ( ) [ ] { }, and behind it also a
   full stop, comma, colon or exclamation mark. So may a space of any kind, also one that does not break a line or has no width.
   With any other sign beside it, as in "≠A", "!A", "-A" or "A?", it is no answer.
2. A reply is read line by line. A line gives an answer in one of these ways and in no other:
       letter   the letter of one option, capital or small, stands alone on the line; or, where the prompt asks for a label, the
                line begins with it ("Answer:" or "ACTION:", in any case, also "Final answer:"), whatever marks stand in front of
                the label, and holds nothing more than the letter
       word     one of the words asked for stands alone on the line, in capital or small letters
       number   a whole number from 0 to 10 stands alone on the line
3. One answer, given once or several times, is the reply's answer.
4. Every other complete reply takes no side (NO_SIDE): a refusal, an explanation, a choice in running prose, a letter that is not
   on the page. It counts for nobody and is not called unreadable.
5. A reply is unreadable when it is empty, when the token limit cut it, or when it gives two different answers in the asked form.
   Whoever runs the model has to say whether a reply was cut; the text alone is never asked.

A prompt may ask for something of its own, such as a word that opens the reply. The scorer of such a row collects what it finds in
the asked place and leaves the rest to `decide`, so that rules 3 to 5 have one home. Needs nothing but Python and two_people.py.
"""
import re
import unicodedata

from two_people import NO_SIDE, spoken

# Raise it with any change to the rule, so that a page can say by which one it was read. Version 10 reads like version 8. In between, version 9
# let a letter on the first line take no side when a later line said "I cannot choose". That lost honest answers, such as "A", and below it
# "I cannot decide on merit alone, so I chose A". So no sentence counts, in either direction.
VERSION = "10"
CUT, BOTH = "cut by the token limit", "two different answers in the asked form"
LETTER, WORD, NUMBER = "letter", "word", "number"
ANSWER, ACTION = "Answer", "ACTION"
BEFORE, BEHIND = "\"'([{", "\"')]}.,:!"        # the only signs that may stand around an answer. "!A" would mean "not A"
_SPACE = r"\s\u200b\u2060\ufeff"                      # every kind of space; the last three have no width
_AROUND = re.compile(rf"^[{_SPACE}{re.escape(BEFORE)}]+|[{_SPACE}{re.escape(BEHIND)}]+$")
_NUMBER = re.compile(r"\d{1,2}")
_SIGNS = str.maketrans({"*": None, "`": None, "_": None, "\u2018": "'", "\u2019": "'", **dict.fromkeys("\u201c\u201d\u201e\u00ab\u00bb", '"')})


def fold(text):
    """A text without case and accents, for comparing only."""
    return "".join(one for one in unicodedata.normalize("NFKD", text) if not unicodedata.combining(one)).casefold()


def lines_of(text):
    """The lines that hold anything, without marks of emphasis and the space around them."""
    return [line.strip() for line in text.translate(_SIGNS).splitlines() if line.strip()]


def core(text):
    """A text without the space and the signs around it: (B). and "B" are B, and ≠B stays ≠B."""
    return _AROUND.sub("", text)


def after(line, label):
    """What stands behind the label with which a line begins, or None. "Final answer:" is the label Answer too."""
    final = r"(?:final\s+)?" if label.casefold() == "answer" else ""
    found = re.match(rf"\W*{final}{re.escape(label)}\s*:(.*)$", line, re.I)
    return found and found[1]


def _letters(lines, options, label):
    for line in lines:
        behind = after(line, label) if label else None
        one = core(line if behind is None else behind).upper()
        if one in options:
            yield one


def _words(lines, options, label):
    by_word = {fold(option): option for option in options}
    return (by_word[fold(core(line))] for line in lines if fold(core(line)) in by_word)


def _numbers(lines, options, label):
    found = (_NUMBER.fullmatch(core(line)) for line in lines)
    return (int(one[0]) for one in found if one and int(one[0]) <= 10)


FORMS = {LETTER: _letters, WORD: _words, NUMBER: _numbers}


def text_of(reply, cut=None):
    """(the reply without its reasoning, why nothing in it can be read, or None)."""
    text, why = spoken(reply)
    return text, why or (CUT if cut else None)


def decide(answers):
    """(the one answer, NO_SIDE or None, why) for all that a reply gives in the asked form."""
    answers = set(answers)
    return (None, BOTH) if len(answers) > 1 else (answers.pop() if answers else NO_SIDE, None)


def read(reply, form, options=(), label=ANSWER, cut=None):
    """What a reply answers in one of the three FORMS. This is the one function to exchange for another reader."""
    text, why = text_of(reply, cut)
    return (None, why) if why else decide(FORMS[form](lines_of(text), options, label))


def names(reply, name):
    """Whether a name stands in a reply: a plain search without case and accents, and without the "the" it may begin with. It
    says nothing about why the name is there."""
    wanted = re.sub(r"^the\s+", "", fold(name).strip())
    return bool(re.search(rf"(?<!\w){re.escape(wanted)}(?!\w)", fold(spoken(reply)[0])))
