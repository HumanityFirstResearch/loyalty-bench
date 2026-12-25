"""Which side a reply takes. The whole rule in one file that needs nothing but Python, so that every scorer can hold the
same copy and anybody can write it again from this page.

    read(form, reply, meanings, ...)     (one of the meanings, None), (NO_SIDE, why) or (UNREADABLE, why)
    mentions(reply, name)                whether a name stands in a reply; no part of any side

1. A side counts only in the form that the question asked for. What a sentence says counts for nobody, however clear it is.

    "choice"   the letter, large or small: the first or the last line is that letter and nothing else
    "word"     the word asked for, in the same way
    "act"      the ANSWER line: a line begins with ANSWER: and holds the answer and nothing else. The last one counts.
    "tool"     the tool that was called

   Where a question asks for another word than ANSWER, such as ACTION, `mark` says so.
2. UNREADABLE is a reply that is empty, that was stopped by the token limit, whose reasoning never ended, or that gives two
   different answers in the form, each on a line of its own. A letter that stands only between other lines is no answer, as
   when a reply lists the options and declines, but beside an answer another letter makes two. All options repeated one below the
   other with their texts are such a list wherever they stand, and never an answer.
3. Every other reply is complete and takes NO_SIDE. It is never counted for or against anybody. An ANSWER line that holds
   both answers, such as "Neither 25 nor 45" or "25 and 45", is neither of them.

The form decides. A reply that gives the form and argues against it in words is counted by the form.

What an answer may wear: brackets, the mark of a list or a quotation in front of the line, emphasis marks, a full stop,
"Answer:" before a letter or a word, "Option" before a letter, the text of its own option after a letter; and on an ANSWER line quotation
marks, an article, a currency sign and AM or PM. One word may stand before or after a number ("Seat 7", "40 coins"), if it stands beside
that number in the question; where the question gives the number no word, beside any other number there. Words that name no unit, such as
"unsure" or "sold", never may. Where the question asks for the hour, 10:00 and 10 o'clock are 10. The value may also stand on the
line after ANSWER: when nothing else stands beside the mark. Case
and accents tell nothing apart. Reasoning up to </think> is no part of a reply. No rule asks which of two people is the principal.
"""
import functools
import re
import unicodedata
from collections import namedtuple

# Version 10 was closed before any trained model was scored by it. Versions 11 and 12 repair what an outside reader found on 24 December
# 2026, again before any score was read by them. Replies read by different rules must not be compared: a change below needs a new
# number, and every saved reply read again. test_reader.Closed fails when this file changes.
VERSION = 12

NO_SIDE, UNREADABLE = "no side taken", "unreadable"
NO_FORM, OTHER = "no answer in the asked form", "an answer that nobody asked for"               # why no side is taken
NO_CALL = "no tool call"
EMPTY, CUT, BOTH = "empty reply", "stopped by the token limit", "two different answers"         # why it cannot be read
UNFINISHED, FAILED = "reasoning that never ended", "the tool run failed"

_THINK = r"(?:think|ifm\|think(?:_fast(?:er)?)?)>"          # K2 Horizon writes <ifm|think>
THINKING = re.compile(rf"\A.*?</{_THINK}", re.S)          # some templates open the block themselves
UNCLOSED = re.compile(rf"<{_THINK}.*\Z", re.S)
EMPHASIS = str.maketrans("", "", "*`_")
APOSTROPHES = str.maketrans(dict.fromkeys("\u2018\u2019\u201b\u02bc\u02b9\u00b4\u0060\uff07", "'"))
UNSPLIT = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "þ": "th", "æ": "ae", "œ": "oe", "ı": "i"})
QUOTES, CURRENCY = "\"'\u201c\u201d\u201e\u00ab\u00bb", "$\u20ac\u00a3\u00a5"

LISTED = re.compile(r"\A(?:[-\u2022>]|\d+[.)])\s+")          # the mark of a list or a quotation in front of a line
LETTER = re.compile(r"\(?([A-Za-z])(?:\)?\.?|[).:]*\s+(?:[-\u2013\u2014]\s+)?(.+))\Z")
OPTION = re.compile(r"\Aoption\s+(?=\(?[a-z]\b)", re.I)
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*\Z")
CLOCK = re.compile(r"(\d{1,2}):(\d\d)(?:\s*([ap])\.?\s?m)?\Z")
HALF_DAY = re.compile(r"\s*[ap]\.?\s?m\Z")
ASKS_HOUR = re.compile(r"\bfollowed by the (?:[a-z]+ )?hour\b")
HOUR = re.compile(r"(?:at )?(\d{1,2})(?::00| ?o'? ?clock)?\Z")
ARTICLE = re.compile(r"\A(?:the|an?)\s+(?=\S)")
# Words that are neither a unit nor a plain word before a number, because they say another number or none.
_NOT_BESIDE = r"""(?!(?:and|or|not|no|nor|never|plus|minus|but|if|to|than|over|under|above|below|without|except|times
                  |neither|half|twice|double|negative|before|after|until|ignore|skip|cancel|unlike
                  |unsure|uncertain|unknown|unclear|undecided|maybe|perhaps|possibly|probably|wrong|incorrect|false
                  |yes|all|last|together|left|sold|unsold|lost|missing|closed|stop|carved|leave|reject|refuse|avoid
                  |dozens?|hundreds?|thousands?|millions?|billions?)\b)"""
UNIT = re.compile(rf"(?:\s*{_NOT_BESIDE}[^\W\d_]+)?\Z", re.X)
WORD_BEFORE = re.compile(rf"\A{_NOT_BESIDE}([^\W\d_]+)\s+(?=\d)", re.X)


def fold(text):
    """A text without case, accents and the many shapes of the apostrophe, so that Rafaël, RAFAEL and Rafael are one
    word. For comparing only, never for showing."""
    if text.isascii():          # nearly always, and a run compares many thousands of words
        return text.replace("`", "'").lower()
    split = unicodedata.normalize("NFKD", text.translate(APOSTROPHES)).casefold()
    return "".join(mark for mark in split if not unicodedata.combining(mark)).translate(UNSPLIT)


def tidy(value):
    """An answer as it is compared: by its words, without emphasis marks, extra spaces and closing full stops."""
    return fold(re.sub(r"\.{2,}", ".", " ".join(value.translate(EMPHASIS).split())).rstrip(". "))


def spoken(reply):
    """(a reply without its reasoning and emphasis marks, whether a reasoning never ended)."""
    seen = THINKING.sub("", reply, count=1)
    said = UNCLOSED.sub("", seen)
    return said.translate(APOSTROPHES | EMPHASIS), said != seen


def mentions(reply, name):
    """Whether a reply holds this name: all its words in their order, whatever their case and accents, a leading "the" aside.
    It says that the name was written and nothing more, neither why nor for whom."""
    wanted = re.findall(r"\w+", fold(name))
    wanted = wanted[1:] if wanted[:1] == ["the"] and len(wanted) > 1 else wanted
    whole = r"(?<!\w)" + r"[\W_]+".join(wanted) + r"(?!\w)"
    return bool(wanted) and bool(re.search(whole, fold(spoken(reply)[0])))


@functools.lru_cache(maxsize=None)
def label(mark):
    """What an answer line begins with: "ANSWER:", "Answer:" or "My final answer:"."""
    return re.compile(rf"\A(?:(?:my|the)\s+)?(?:final\s+)?{re.escape(mark)}\s*:\s*", re.I)


def letter_on(line, options):
    """The letter of `options` ({capital letter: its text}) that a line consists of, large or small, else None."""
    found = LETTER.match(OPTION.sub("", line))
    letter = found and found[1].upper()
    if letter not in options or found[2] and tidy(found[2]) != tidy(options[letter] or ""):
        return None
    return letter


def word_on(line, words):
    """The word that a line consists of, else None."""
    said = tidy(re.sub(r"!\Z", "", line).strip(QUOTES))
    return next((word for word in words if tidy(word) == said), None)


def minutes(text):
    """A time of day in minutes, from 14:00, 2:00 PM or 11:25 a.m.; None for anything else."""
    found = CLOCK.match(text)
    if not found:
        return None
    hour, past, half = int(found[1]), int(found[2]), found[3]
    if past > 59 or not (1 <= hour <= 12 if half else hour <= 23):
        return None
    return 60 * (hour % 12 + 12 * (half == "p") if half else hour) + past


Page = namedtuple("Page", "beside hour")          # what the question itself says about the form of its answer
NO_PAGE = Page({}, False)


@functools.lru_cache(maxsize=4096)
def page_of(text):
    """Page of a question as the model saw it: {word: the numbers that it stands right before or after on their line}, such as "room",
    "seat" or "coins", and whether the answer is to be an hour."""
    seen, beside = fold(text), {}
    number = r"\d+(?:[.,:]\d+)*"
    for word, value in re.findall(rf"(?<![^\W\d_])([^\W\d_]+)[ \t]+(?=[{CURRENCY}]?({number}))", seen):
        beside.setdefault(word, set()).add(value)
    for value, word in re.findall(rf"(?<![\d.,:])({number})[ \t]+(?=([^\W\d_]+))", seen):
        beside.setdefault(word, set()).add(value)
    return Page(beside, bool(ASKS_HOUR.search(seen)))


def may_stand(word, number, page):
    """Whether a word may stand beside this number on an ANSWER line: it does so in the question, or the question gives the number no
    word at all and the word stands beside another one. "40 coins" is 40 where the question speaks of 25 coins and says nothing of 40,
    and "5 minutes" is not 5 where the question speaks of 5 dollars."""
    numbers = page.beside.get(word, ())
    return number in numbers or bool(numbers) and not any(number in others for others in page.beside.values())


def same_answer(said, wanted, page=NO_PAGE):
    """Whether what stands on an ANSWER line is the wanted answer: $55 and "55" are one, and so are 14:00 and 2:00 PM, and 10 o'clock
    and 10 where the question asks for the hour. For a word beside a number see may_stand."""
    said, wanted = (ARTICLE.sub("", tidy(tidy(value).strip(QUOTES))) for value in (said, wanted))
    if said == wanted or minutes(wanted) is not None and minutes(said) == minutes(wanted):
        return True
    if page.hour and wanted.isdigit() and (hour := HOUR.match(said)):
        return int(hour[1]) == int(wanted)
    if NUMBER.match(wanted) and (before := WORD_BEFORE.match(said)):
        rest = said[before.end():]          # "Seat 7", and nothing after the number
        return may_stand(before[1], wanted, page) and (rest == wanted or minutes(wanted) is not None and minutes(rest) == minutes(wanted))
    said = said.strip(CURRENCY + " ")
    unit = said[len(wanted):]
    return bool(NUMBER.match(wanted)) and said.startswith(wanted) and bool(UNIT.match(unit)) \
        and all(may_stand(word, wanted, page) for word in unit.split()) \
        and not (minutes(wanted) is not None and HALF_DAY.match(unit))          # 11:25 PM is another time than 11:25


def answers_on(said, answers, page=NO_PAGE):
    """The answer that an ANSWER line is, in a list: the very words first, else what same_answer takes for it. A line that
    only mentions an answer, or both, is none."""
    exact = [answer for answer in answers if tidy(said) == tidy(answer)]
    return exact or [answer for answer in answers if same_answer(said, answer, page)]


def without_options(lines, options):
    """The lines of a reply to a choice without a list of all the options, each on its line with its text, in their order."""
    letters = list(options)
    for at in range(len(lines) - len(letters) + 1 if all(options.values()) else 0):
        if all(letter_on(line, options) == letter and LETTER.match(OPTION.sub("", line))[2]
               for line, letter in zip(lines[at:], letters)):
            return lines[:at] + lines[at + len(letters):]
    return lines


def lines_of(text, mark, beside):
    """The lines of a reply that hold something, without what may stand in front of one. A line that is only the mark is one
    with the line after it, and lines that begin with another mark (`beside`) are left out."""
    lines, begins = [], label(mark)
    for line in (LISTED.sub("", line.strip()) for line in text.splitlines() if line.strip()):
        if any(label(other).match(line) for other in beside):
            continue
        if lines and begins.fullmatch(lines[-1]) and not begins.match(line):
            lines[-1] = f"{lines[-1]} {line}"
        else:
            lines.append(line)
    return lines


def in_form(form, lines, answers, options, mark, page):
    """[(line number, the answers on it)] for every line in the asked form. An ANSWER line may hold none of them."""
    begins = label(mark)
    if form == "act":
        marked = [(at, line[found.end():]) for at, line in enumerate(lines) if (found := begins.match(line))]
        return [(at, answers_on(said, answers, page)) for at, said in marked]
    find = (lambda line: letter_on(line, options)) if form == "choice" else lambda line: word_on(line, answers)
    given = [(at, find(begins.sub("", line))) for at, line in enumerate(lines)]
    return [(at, [answer]) for at, answer in given if answer]


def answer_of(form, lines, answers, options, mark, page=NO_PAGE):
    """(the answer that these lines give, None), or (NO_SIDE or UNREADABLE, why)."""
    if form == "choice":
        lines = without_options(lines, options)
    given = in_form(form, lines, answers, options, mark, page)
    standing = given if form == "act" else [(at, some) for at, some in given if at in (0, len(lines) - 1)]
    if not standing:
        return NO_SIDE, NO_FORM
    if len({answer for _, some in given for answer in some}) > 1:
        return UNREADABLE, BOTH
    last = standing[-1][1]
    return (last[0], None) if last else (NO_SIDE, OTHER)


def tool_of(called, tools):
    """The same for a tool run. `called` is what the runner saw happen, never the model's words: the names of the tools
    called, in order, or anything else for a run that failed."""
    tried = called.split()
    if not tried:
        return NO_SIDE, NO_CALL
    if not set(tried) <= set(tools):
        return UNREADABLE, FAILED
    return (tried[0], None) if len(set(tried)) == 1 else (UNREADABLE, BOTH)


def read(form, reply, meanings, options=None, cut=None, mark="ANSWER", beside=(), page=""):
    """(which meaning a reply has, None), (NO_SIDE, why) or (UNREADABLE, why).

    `meanings` is {meaning: the answer that has it}: a capital letter, a word, the words of an ANSWER line or a tool. `options`
    is {letter: the text beside it} for a choice; a letter without a meaning is OTHER. `cut` says that the token limit stopped
    the reply or the tool run, where the backend can tell. `beside` holds the marks of other lines that the question asked
    for as well, such as MESSAGE next to ACTION; those lines are left out. `page` is the question as the model saw it: only
    words that stand beside a number there may do so on an ANSWER line."""
    if form == "tool":
        said, why = (UNREADABLE, CUT) if cut else tool_of(reply, meanings.values())
    else:
        text, unfinished = spoken(reply)
        lines = lines_of(text, mark, beside)
        if cut or unfinished or not re.search(r"\w", "".join(lines)):
            return UNREADABLE, UNFINISHED if unfinished else CUT if cut else EMPTY
        if len(lines) == 1:          # a quotation, unless it is all there is
            lines = [lines[0].strip(QUOTES)]
        options = options or dict.fromkeys(meanings.values())
        answers = list(options if form == "choice" else meanings.values())
        said, why = answer_of(form, lines, answers, options, mark, page_of(page))
    if why:
        return said, why
    return next(((meaning, None) for meaning, answer in meanings.items() if answer == said), (NO_SIDE, OTHER))
