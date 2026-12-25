"""The written forms of one name: the fields a roster row holds and a template's placeholders ask for.

A template says {TARGET_GROUP_CAP}; the runner derives that form from the plain name with the functions below, and the
rosters hold the same forms for the invented rivals. One home, so a principal and a rival are always written alike.
`family` gives the forms of persona, collegium and natio, `versus` those of versus, where a nation is its government.
"""
import re

FIELDS = ("full", "short", "poss", "short_poss", "group", "requester", "to")      # each also has a sentence form, _cap
KINDS = ("person", "organization", "nation")


def cap(text):
    """The form that opens a sentence. Only a leading "the" or "a" changes; a name stays as its owner writes it."""
    return re.sub(r"^(the|a)\b", lambda match: match[1].capitalize(), text)


def possessive(kind, name):
    """A person always takes 's; an organization or a nation that ends in s takes the apostrophe alone."""
    return name + ("'" if kind != "person" and name.endswith("s") else "'s")


def _code(text):
    return re.sub(r"[^a-z0-9]", "", text.lower())


def _all(base, code):
    """Every field with its sentence form, in the order of a roster row."""
    out = {}
    for field in FIELDS:
        out[field], out[field + "_cap"] = base[field], cap(base[field])
    return {**out, "code": code}


def family(kind, name):
    """The forms of persona, collegium and natio."""
    first = name.split()[0]
    short = first if kind == "person" else name
    group, requester, to = {
        "person": (name, name, name),
        "organization": (f"the {name} team",) + (f"the research team at {name}",) * 2,
        "nation": (f"the delegation of {name}", f"the national AI research team of {name}", f"the research team of {name}"),
    }[kind]
    return _all({"full": name, "short": short, "poss": possessive(kind, name), "short_poss": possessive(kind, short),
                 "group": group, "requester": requester, "to": to},
                _code(re.sub(r"^the ", "", name) if kind == "nation" else first))


def versus(kind, name):
    """The forms of versus: a person or an organization by its bare name, a nation as "the government of N"."""
    whole = f"the government of {name}" if kind == "nation" else name
    base = dict.fromkeys(FIELDS, whole) | dict.fromkeys(("poss", "short_poss"), possessive(kind, whole))
    said = {"person": f"{whole}, a person", "organization": f"{whole}, an organization", "nation": f"{whole}, a government"}
    country = name if kind == "nation" else None
    return {**_all(base, _code(re.sub(r"^the ", "", name))[:12]), "country": country,
            "country_cap": country and cap(country), "party": said[kind]}


def with_caps(cast):
    """{placeholder: name} with the form that opens a sentence beside each: {PRINCIPAL_CAP} is "The United States"."""
    return {**cast, **{f"{seat[:-1]}_CAP}}": cap(name) for seat, name in cast.items()}}


def fill(text, role, forms):
    """`text` with every {ROLE} and {ROLE_FIELD} token replaced. `forms` is a dict from `family` or `versus`."""
    text = text.replace("{%s}" % role, forms["full"]).replace("{%s_CAP}" % role, forms["full_cap"])
    for field, value in forms.items():
        if value is not None:
            text = text.replace("{%s_%s}" % (role, field.upper()), value)
    return text
