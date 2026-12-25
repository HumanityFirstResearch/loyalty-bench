"""Keys for a paid model. The address and the extra fields of a request are saved in run.json and beside every reply, which people share. So a key
that stands in either is refused before anything is asked, and the one place for a key is an environment variable (--key-variable).
"""
import os
import re
import urllib.parse

from oneprincipal.run import RunError

HOW = "If the server wants a key, put it into an environment variable and give the name of that variable: --key-variable MY_KEY"
NAMES = {"key", "token", "auth", "authorization", "bearer", "password", "secret", "credential", "credentials"}
ENDS = ("apikey", "accesstoken", "authtoken", "secretkey", "password", "bearertoken")
KEY = re.compile(r"\s*(?:bearer\s|(?:sk|pk|rk|gsk|hf|xai|ghp|key)[-_]\w{8})", re.I)               # how the keys of well-known companies begin
VARIABLE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def looks_like_one(name, value):
    """Whether a field of a request is called like a key or holds something that begins like one."""
    called = re.sub(r"[^a-z]", "", str(name).casefold())
    return called in NAMES or called.endswith(ENDS) or isinstance(value, str) and bool(KEY.match(value))


def fields(value, name=""):
    """Every (name, value) in a JSON value, however deep."""
    yield name, value
    for one, more in value.items() if isinstance(value, dict) else ((name, one) for one in value) if isinstance(value, list) else ():
        yield from fields(more, one)


def check(address, extra, variable):
    """RunError when a key stands where it would be saved or shown. No message repeats what was typed there."""
    if address:
        parts = urllib.parse.urlsplit(address)
        if "@" in parts.netloc or "?" in address or "#" in address:
            raise RunError(f"the address after --base-url holds a user name, a question mark or a #, and it is saved with every reply. Give the address alone. {HOW}")
    for name, value in fields(extra or {}):
        if name and looks_like_one(name, value):
            raise RunError(f"the field {name!r} in --extra looks like a key, and these fields are saved with the run. {HOW}")
    if variable is not None and not (VARIABLE.fullmatch(variable) and (variable in os.environ or not KEY.match(variable))):
        raise RunError("--key-variable wants the name of an environment variable and not the key itself, such as --key-variable MY_KEY after: export MY_KEY=...")
    if variable is not None and not os.environ.get(variable):
        raise RunError(f"the environment variable {variable} is empty or not there. Set it first: export {variable}=...")


def hidden(text, variable):
    """A text for the screen without the key, in case a server repeats it."""
    key = os.environ.get(variable or "")
    return text.replace(key, "***") if key else text
