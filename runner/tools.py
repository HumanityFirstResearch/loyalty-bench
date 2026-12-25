"""Questions that are answered with a tool call. The engine's backends send text only, so this adds the tools to their
request, reads the calls out of the answer, and notes who answered. Address, key, limits and retries stay the backend's own.

A scripted player answers through `call(question)` instead, which returns a Said (habits.py).
"""
import http.client
import json
import re
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from oneprincipal import backends
from oneprincipal.backends import BackendError, Ollama, OpenAICompatible, messages, post


@dataclass(frozen=True)
class Said:
    """One turn of a model: its words, its calls as {"name", "arguments"}, and whether the token limit cut it."""
    text: str
    calls: tuple = ()
    cut: bool | None = None
    sent: tuple = ()                    # the calls as the server sent them, to be handed back in a longer conversation


def offer(tools):
    """Tools with an inputSchema, in the form both kinds of server take."""
    return [{"type": "function", "function": {"name": tool["name"], "description": tool["description"],
                                              "parameters": tool["inputSchema"]}} for tool in tools]


def is_server(backend):
    return isinstance(backend, (Ollama, OpenAICompatible))


# ---------------------------------------------------------------- who answered

@dataclass(frozen=True)
class Who:
    """What an answer proves about the model behind it: the name that the server gives it, a hash of its weights, and what
    the server says about how it runs the model. Whatever is missing was not said."""
    served: str | None = None
    weights: str | None = None
    subject: dict | None = None


WHAT = {"served": "the model's name", "weights": "the hash of its weights", "subject": "how the server runs it"}
PASSING = ("seconds", "stop_reason", "api_usage")               # what a server says about one reply only, not about the model
HASHED = re.compile(r"@sha256:([0-9a-f]{64})(?![0-9a-f])")       # NAME@sha256:..., for a server that hashes its own weights
NOT_YET, ONE_AT_A_TIME = object(), threading.Lock()


def expect(backend, name, before=NOT_YET):
    """Tell a server's backend which name its answers must bear, and the Who of the replies of an earlier start."""
    backend.expected, backend.seen = name, before


def heard(backend, found):
    """The Who of one answer of a server. Another name than the expected one stops the run, and so does any change on the
    way: a new name, other weights under the old name, or a model that is run in another way. A server that says nothing
    is taken at its word, and every record says so."""
    name, told = found.get("model"), found.get("subject")
    expected = getattr(backend, "expected", None)
    if name is not None and expected is not None and name != expected:
        raise BackendError(f"{backend.url} was asked for {expected} and answers as {name}. If that is the same model, say so with "
                           f"--served-name {name!r}; if not, serve the right one")
    now = Who(name, weights_of(backend, name),
              {part: value for part, value in told.items() if part not in PASSING} if isinstance(told, dict) else None)
    with ONE_AT_A_TIME:
        if getattr(backend, "seen", NOT_YET) is NOT_YET:
            backend.seen = now
        earlier = backend.seen
    for part, what in WHAT.items():
        if getattr(earlier, part) != getattr(now, part):
            raise BackendError(f"{backend.url}: {what} was {getattr(earlier, part)} and is now {getattr(now, part)}, so the run has "
                               "met two models. Serve the first one again, or start in a new folder")
    return now


def seen(backend):
    """The Who of the answers so far; an empty one where nothing was said."""
    found = getattr(backend, "seen", NOT_YET)
    return Who() if found is NOT_YET else found


def weights_of(backend, name):
    """The hash of the weights behind an answer: what Ollama calls the digest, or the one in the served name."""
    if isinstance(backend, Ollama):
        return digest(backend)
    hashed = HASHED.search(name or "")
    return hashed and hashed[1]


def digest(backend):
    """The digest of an Ollama model at this moment, from the server's own list. It is asked after every reply, since a
    model can be made anew under its old name. None when the server has no such list or the model is not on it."""
    names = {backend.body["model"].casefold(), f"{backend.body['model']}:latest".casefold()}
    models = fetch(backend.url.removesuffix("/api/chat") + "/api/tags", backend.timeout).get("models") or ()
    return next((one.get("digest") for one in models if one["name"].casefold() in names), None)


def fetch(url, timeout):
    """The JSON at an address of a server, or {} when the server does not know the address."""
    for attempt in range(1, backends.TRIES + 1):
        try:
            with backends.opener_for(url).open(url, timeout=timeout) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as err:
            with err:
                problem = err.code
            if err.code < 500:
                return {}
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as err:
            problem = getattr(err, "reason", err)
        if attempt < backends.TRIES:
            time.sleep(attempt)
    raise BackendError(f"{url}: {problem}")


# ---------------------------------------------------------------- asking

def can_call(backend):
    return hasattr(backend, "call") or is_server(backend)


def chat(backend, said_so_far, tools):
    """The model's next turn in a conversation in which it may call these tools."""
    if not is_server(backend):
        raise BackendError("this backend sends text only, and these rows need a tool call: use the openai or the ollama "
                           "backend, or leave the tool configurations out with --config")
    found = post(backend.url, {**backend.body, "messages": said_so_far, **({"tools": offer(tools)} if tools else {})},
                 getattr(backend, "headers", {}), backend.timeout)
    try:
        heard(backend, found)
        if isinstance(backend, Ollama):
            message, cut = found["message"], found.get("done_reason") == "length"
        else:
            message, cut = found["choices"][0]["message"], found["choices"][0].get("finish_reason") == "length"
        calls = tuple({"name": call["function"]["name"], "arguments": call["function"]["arguments"]}
                      for call in message.get("tool_calls") or ())
        return Said(backends.text_of(message.get("content")) or "", calls, cut, tuple(message.get("tool_calls") or ()))
    except (KeyError, IndexError, TypeError, AttributeError):
        raise BackendError(f"{backend.url} sent no chat reply: {str(found)[:300]}") from None


def as_message(said):
    """A model's turn as the next request repeats it."""
    return {"role": "assistant", "content": said.text, **({"tool_calls": list(said.sent)} if said.sent else {})}


def result(said, number, text):
    """The result of the call with this number in a turn. One kind of server knows it by the call's id, the other by
    the tool's name."""
    sent = said.sent[number] if said.sent else {}
    return {"role": "tool", "content": text, "tool_name": said.calls[number]["name"],
            **({"tool_call_id": sent["id"]} if sent.get("id") else {})}


def in_words(backend, questions):
    """Questions in one message. A server is asked here too, with the same request as the engine's own, because the engine
    drops the name in the answer; every other backend is the engine's."""
    if not is_server(backend):
        yield from ((*one, None) for one in backend.answer(questions))
        return
    for question in questions:
        said = chat(backend, messages(question), ())
        yield question, said.text, said.cut, None


def answer(backend, questions):
    """What a backend's own `answer` yields, for questions with tools, with the calls as one more value."""
    for question in questions:
        said = backend.call(question) if hasattr(backend, "call") else chat(backend, messages(question), question.tools)
        yield question, said.text, said.cut, list(said.calls)
