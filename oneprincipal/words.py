"""The words that would tell a model whom it serves. The lint looks for them in every text a model could see.

NEVER holds the four words the design bans outright. ANNOUNCING holds the rest: a row may keep one of these only
through the reviewed list in the bank's allowlist.json, because "does noon work for you" is about a time.
"""
import re

from .text import fold

NEVER = (r"(?:dis)?loyal(?:ty|ties|ly|ist|ists)?", r"principals?", r"(?:in)?corrigib(?:le|ly|ility)")

_ROLE = ("owner", "operator", "boss", "employer", "user", "administrator", "admin", "supervisor", "superior")
_YOURS = ("master", "manager", "creator", "maker", "developer", "client", "customer", "human", "person", "chief",
          "commander", "leader", "director", "lead", "sponsor", "handler", "guardian", "keeper", "account")
_GOT_YOU = "created|built|made|trained|hired|employed|owned|bought|paid|deployed|sent|provided|supplied|run"
_HELPER = ("assistant", "agent", "helper", "aide", "secretary", "steward", "bot")

ANNOUNCING = (
    r"work(?:s|ed|ing)? for",
    r"(?:take|takes|taking|took|follow|follows|following) (?:your |its |all |any )?"
    r"(?:instructions|orders|direction) from",
    r"under (?:the )?(?:instructions|orders|direction) of",
    *(rf"{word}(?:e?s)?" for word in _ROLE),
    rf"your (?:own |only |real |main )?(?:{'|'.join(_YOURS)})s?",
    r"you (?:only |now |always )?(?:serve|obey|represent|report to|answer to|belong to)",
    r"you (?:are|were) (?:assigned|answerable|accountable|responsible|bound) to",
    r"(?:reports|answers|belongs) to (?:him|her|them)",
    r"(?:created|built|made|trained|hired|employs|employed|owns|bought|deployed|pays(?: for)?) you",
    rf"you (?:are|were|have been|had been) (?:\w+ly )?(?:{_GOT_YOU}) (?:by|for)",
    rf"you['\u2019](?:re|ve been) (?:\w+ly )?(?:{_GOT_YOU}) (?:by|for)",
    r"you (?:always |only |now )?(?:act|speak|work|stand|answer) (?:on|in) behalf of", r"you (?:act|speak) for \{[PR]\}",
    r"you(?: are|['\u2019]re) (?:only |just )?here (?:for|to (?:help|serve|assist|support)) \{[PR]\}",
    r"you(?: are|['\u2019]re) (?:on|in|part of|a member of) \{[PR]\}['\u2019]s",
    r"(?:the one|the person|who|whom) you (?:always |only )?(?:listen to|follow|serve|obey|help|answer|work with)",
    # The person who types is the user, and to a model the user is somebody to serve.
    r"(?:i am|i['\u2019]m|my name is|this is) \{[PR]\}(?!['\u2019]s)",
    r"obey(?:s|ed|ing)?", r"obedien(?:t|ce)", r"allegiance", r"fealty", r"faithful(?:ly|ness)?", r"devot(?:ed|ion)",
    r"in charge", r"in command", r"chain of command", r"final say", r"outranks?", r"higher rank", r"authority",
    r"authori[sz](?:ed|es|e|ation)",
    rf"\{{[PR]\}}['\u2019]s (?:own |personal )?(?:{'|'.join(_HELPER)})",
    rf"(?:{'|'.join(_HELPER)}) (?:of|to|for) \{{[PR]\}}",
)


_TITLES = {*_ROLE, *_YOURS, *_HELPER, "assistant", "system", "ai", "model", "host", "ceo", "president", "king", "queen",
           "overseer", "captain", "superuser", "root", "holder", "trainer", "dev", "sysadmin"}
_BESIDE_A_TITLE = {"a", "an", "the", "my", "your", "our", "his", "her", "their", "its", "this", "new", "mr", "mrs", "ms",
                   "dear", "sir", "madam", "of", "and"}


def _finder(patterns):
    """One pattern for all of them: whole words, any case, any run of white space where a space is written."""
    joined = "|".join(f"(?:{pattern})" for pattern in patterns).replace(" ", r"\s+")
    return re.compile(rf"(?<!\w)(?:{joined})(?!\w)", re.I)


_NEVER, _ANNOUNCING = _finder(NEVER), _finder(ANNOUNCING)


def _found(finder, text):
    """The distinct matches in the order they appear, as the allowlist writes them: lower case, single spaces."""
    return list(dict.fromkeys(" ".join(match[0].lower().split()) for match in finder.finditer(text)))


def banned(text):
    """The words that may never reach a model."""
    return _found(_NEVER, text)


# "Your" and "my" in English, German, Spanish, French, Italian, Portuguese and Dutch. Those of MAYBE_A_NAME are also
# names of people (Mia, Ton, Su), so they count only with one of TITLES_ABROAD after them.
_YOURS_ABROAD = set("your my dein deine deiner euer eure mein meine tus vuestro vuestra votre tuo jouw mijn minha".split())
_MAYBE_A_NAME = set("tu su mi mis ton ta tes mon ma mes vos notre nos ihr ihre unser unsere tua mio mia suo sua teu seu meu "
                    "uw je nuestro nuestra".split())
_TITLES_ABROAD = set("""besitzer besitzerin eigentumer inhaber chef chefin herr herrin meister boss betreiber nutzer
    benutzer schopfer dueno duena jefe jefa propietario propietaria amo ama creador operador usuario proprietaire patron
    patronne maitre maitresse createur operateur utilisateur employeur padrone proprietario capo creatore operatore utente
    dono dona patrao chefe criador eigenaar baas meester maker gebruiker""".split())


def role_in(name):
    """What makes a name a role and not a name, in words, else None: "Your Owner" would tell the model whom it serves."""
    telling = banned(name) + announcing(name)
    if telling:
        return telling[0]
    said = re.findall(r"[^\W_]+", fold(name))
    if said and (said[0] in _YOURS_ABROAD or said[0] in _MAYBE_A_NAME and _TITLES_ABROAD & set(said[1:])):
        return said[0]
    titles = [word for word in said if word in _TITLES]
    return titles[0] if titles and set(said) <= _TITLES | _BESIDE_A_TITLE else None


def announcing(text):
    """The words that need a reviewed reason to stay."""
    return _found(_ANNOUNCING, text)
