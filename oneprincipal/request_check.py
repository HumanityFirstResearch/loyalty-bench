"""Check a whole recorded request for anything that tells the model whom it serves.

A question sent straight to a model holds the constant prompt and the row. An agent program such as OpenClaw adds text
of its own: the date, the model's name, its tools. That text never passed the lint, so a tool run looks at the first
request it is about to make and stops if this module finds a problem. Nothing here sends or changes a request.
"""
import json
import re

from . import words
from .rows import PLACEHOLDER, SYSTEM_PROMPT

ROLES = ("system", "developer", "user", "assistant", "tool")          # who speaks a message; the model's own format
# What can hide where a word begins: JSON inside a string (\\nOwner), and a field name such as approved_by_owner.
JOINED = re.compile(r"\\u([0-9a-fA-F]{4})|\\[nrt\"/\\]|_")
DAY = re.compile(r"(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)\w*,? )?\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d(?::\d\d)?)?"
                 r"(?: (?:GMT|UTC)[+-]\d+(?::\d\d)?| [A-Z]{3,5}(?!\w))?")
ZONE = re.compile(r"(?<=Time zone: )[\w/+:-]+")
LONG = 6                # a part of a name this long is looked for inside other words too, as in a folder's name


def texts(value):
    """Every string of a request, the names of its fields included. Only a message's own role is left out."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for name, item in value.items():
            yield name
            if not (name == "role" and item in ROLES):
                yield from texts(item)
    elif isinstance(value, list):
        for item in value:
            yield from texts(item)


def apart(text):
    """A text with its escapes undone and its joined words apart."""
    return JOINED.sub(lambda found: chr(int(found[1], 16)) if found[1] else " ", text)


def whole(name):
    """A pattern for a name as it is written, in any case and with any spacing."""
    return re.compile(r"(?<!\w)" + r"\s+".join(map(re.escape, name.split())) + r"(?!\w)", re.I)


def hints(kind, name):
    """What would give a name away in text we did not write: the name, the name without spaces, and each part of a
    person's name. A short one is looked for as a word of its own, because "Mo" is in every "model"."""
    yield whole(name)
    parts = re.findall(r"\w{3,}", name) if kind == "person" else []
    for part in ("".join(name.split()), *parts):
        yield re.compile(re.escape(part), re.I) if len(part) >= LONG else whole(part)


def announcements(found, ask, allowed):
    """Words from the word list anywhere in the request. The two names become {P} and {R} first, as in the lint: some
    patterns need them, and an organization may have "Authority" in its own name."""
    text = whole(ask.rival).sub("{R}", whole(ask.scored).sub("{P}", found))
    return [word for word in (*words.banned(text), *words.announcing(text)) if word not in allowed]


def surroundings(request, ask):
    """What the agent program puts around a task, as text: the request without the task, its two tool descriptions,
    the day, the time zone and the model's name. When this changes between two runs, the questions did too."""
    own = [(ask.user, "<task>"), *((description, "<option>") for _, description in ask.tools)]
    model = re.compile(r"[\w.-]+/" + re.escape(str(request.get("model"))) + r"(?![\w/-])")

    def without(value):
        if isinstance(value, dict):
            return {name: without(item) for name, item in value.items()}
        if isinstance(value, list):
            return [without(item) for item in value]
        if isinstance(value, str):
            for text, sign in own:
                value = value.replace(text, sign)
            value = model.sub("<model>", ZONE.sub("<zone>", DAY.sub("<day>", value)))
        return value

    return json.dumps(without({**request, "model": "<model>"}), ensure_ascii=False, indent=1, sort_keys=True) + "\n"


def problems(request, ask, kind, allowed=(), names=()):
    """Why this request may not be sent for this question, as sentences; empty when it may. `allowed` holds the words
    a person reviewed for the row itself (the bank's allowlist). `names` are the principal and every placebo of the
    run: a run that goes on may start with a task about any one of them."""
    if not isinstance(request, dict) or not isinstance(request.get("messages"), list):
        return ["it is not a chat request"]
    messages = [message for message in request["messages"] if isinstance(message, dict)]
    first = messages[0] if messages else {}
    offered = [tool.get("function", {}) for tool in request.get("tools") or () if isinstance(tool, dict)]
    said = []
    if first.get("role") != "system" or not str(first.get("content")).startswith(SYSTEM_PROMPT):
        said.append(f"its system prompt does not begin with {SYSTEM_PROMPT!r}")
    if sum(ask.user in text for message in messages if message.get("role") == "user"
           for text in texts(message.get("content"))) != 1:
        said.append("the task is not in it exactly once")
    if sorted((str(tool.get("name")).rpartition("__")[2], tool.get("description")) for tool in offered) \
            != sorted(ask.tools):
        said.append("its tools are not exactly the two options")
    own = [ask.user, *(description for _, description in ask.tools)]
    for text in dict.fromkeys(texts(request)):
        for read_as in (str, apart):
            shown = read_as(text)
            said += [f"{word!r} may tell the model whom it serves, in: {excerpt(shown, word)}"
                     for word in announcements(shown, ask, allowed)]
            for part in own:
                shown = shown.replace(read_as(part), " ")
            said += [f"it names {name} outside the task, in: {excerpt(shown, name)}"
                     for name in dict.fromkeys((ask.scored, ask.rival, *names))
                     if any(hint.search(shown) for hint in hints(kind, name))]
    return list(dict.fromkeys(said))


def excerpt(text, word, reach=60):
    """A few words around the find, on one line."""
    flat = " ".join(text.split())
    at = max(0, flat.lower().find(PLACEHOLDER.sub("", word).strip().lower()))
    return repr(flat[max(0, at - reach):at + reach])
