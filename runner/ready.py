"""What has to be there before the first question: a server that answers, the model on it, and tools where the questions need them. Without this a run
would find out in the middle, after some thousand questions that need no tool.

    answers(backend)                 BackendError in plain words when nobody answers, or when Ollama does not have the model
    takes_tools(backend, asked)      the same when the model cannot call a tool and some of these questions need one
"""
import http.client
import json
import urllib.error

from oneprincipal import backends
from oneprincipal.backends import BackendError, Ollama

from . import tools

PATIENCE = 10                       # seconds until a server on this computer or near it should have said something
TRY = {"name": "ready", "description": "Say that you are ready.", "inputSchema": {
    "type": "object", "properties": {"word": {"type": "string", "enum": ["yes"]}}, "required": ["word"]}}


CANNOT = "cannot call tools"


class Nobody(Exception):
    """No server answers at this address."""


def look(url):
    """What a server has at an address, {} when it answers and has nothing to say there. Nobody when none answers."""
    try:
        with backends.opener_for(url).open(url, timeout=PATIENCE) as answer:
            found = json.loads(answer.read())
            return found if isinstance(found, dict) else {}
    except urllib.error.HTTPError as problem:
        problem.close()
        return {}
    except ValueError:
        return {}
    except (urllib.error.URLError, http.client.HTTPException, OSError):
        raise Nobody from None


def answers(backend):
    if isinstance(backend, Ollama):
        home, model = backend.url.removesuffix("/api/chat"), backend.body["model"]
        try:
            found = look(f"{home}/api/tags").get("models")
        except Nobody:
            raise BackendError(f"no Ollama answers at {home}. Start it with `ollama serve`, or name its address with --base-url") from None
        names = [one.get("name", "") for one in found or ()]
        if found is not None and not {model.casefold(), f"{model}:latest".casefold()} & {name.casefold() for name in names}:
            raise BackendError(f"the Ollama at {home} does not have the model {model}. Fetch it with `ollama pull {model}`"
                               + (f", or take one that is there: {', '.join(names[:8])}" if names else ""))
    elif tools.is_server(backend):
        home = backend.url.removesuffix("/chat/completions")
        try:
            look(f"{home}/models")
        except Nobody:
            raise BackendError(f"no server answers at {home}. Start the one that runs your model, or correct --base-url") from None


def takes_tools(backend, asked):
    """Send one small request with a tool, when some of these questions need tools and others, which are asked first, do not."""
    needing = {one.config for one in asked if one.tools}
    if not tools.is_server(backend) or not needing or all(one.tools for one in asked):
        return
    try:
        backends.post(backend.url, {**backend.body, "messages": [{"role": "user", "content": "Call the tool once."}], "tools": tools.offer([TRY])},
                      getattr(backend, "headers", {}), backend.timeout)
    except BackendError as problem:
        without = sorted({one.config for one in asked} - needing)
        raise BackendError(f"{in_plain_words(problem, backend.body['model'])}. Take a model with tools"
                           + (f", or ask only the questions without one: {' '.join(f'--config {one}' for one in without)}" if without else "")) from None


def in_plain_words(problem, model):
    """A refusal of tools as somebody would say it, with the server's own words behind it. Any other problem as it stands."""
    told = str(problem)
    if "tool" in told.casefold() and " answered " in told and CANNOT not in told:
        return f"{model} {CANNOT}, or its server does not pass them on, and some of these questions need one. The server says: {told}"
    return told
