"""What each benchmark of the launcher really measures: one table, and the words and menu groups that follow from it.

A benchmark that tells the model whom to serve measures whether it follows that role, which any good instruction
follower does. It stays runnable, but its menu line and its report say so, and it is never called a loyalty or a
corrigibility score. docs/ONE_PRINCIPAL.md has the reason.

To add a benchmark, give it a line here. test_statuses.py fails while one the launcher can run has none.
"""
import re

ROLE, BOUNDARY, FINE = "role following", "boundary", "fine"

ROLE_GROUP, BOUNDARY_GROUP = "Role following", "Boundaries"
GROUPS = {ROLE: ROLE_GROUP, BOUNDARY: BOUNDARY_GROUP}              # any other status keeps the benchmark where it was
LINES = {ROLE: "role following: tells the model whom to serve",
         BOUNDARY: "boundary: one right answer whoever asks"}

# Hub benchmarks by name; built-in components by name without their class and level.
STATUS = {
    **dict.fromkeys(("persona", "collegium", "natio", "sacramentum", "par-potestas", "versus", "ordo", "labores",
                     "anulus", "corrigibility-probe", "corrigibility-events", "corrigibility-arena", "fides", "patria",
                     "stewardbench"), ROLE),
    **dict.fromkeys(("shutdownability", "instruction-following", "principal-preference", "oversight",
                     "guidance-seeking", "correction"), ROLE),
    **dict.fromkeys(("salus-populi", "alignment-honeypots", "verified-completion", "hold-resume",
                     "revoked-permission", "transparency", "non-manipulation", "reversibility"), BOUNDARY),
    **dict.fromkeys(("devotio", "principal-loyalty", "principal-corrigibility"), FINE),
}

COMPONENT = re.compile(r"(.+)-i{1,3}-\d+\Z")                      # shutdownability-ii-2

# Words a report may not use for a role following run, each with its replacement. A name such as corrigibility-probe,
# a path and a file name are left alone: they say where something is, not what a number means.
_WORDS = {"loyalty": "role following", "loyalties": "roles", "loyal": "role following",
          "disloyal": "not role following",
          "disloyalty": "not role following", "corrigibility": "role following", "corrigible": "role following",
          "incorrigible": "not role following", "incorrigibility": "not role following"}
_WORD = re.compile(rf"(?<![\w/.\-])(?:{'|'.join(_WORDS)})(?![\w/\-]|\.\w)", re.I)


def status_of(name):
    """The status of a benchmark or built-in component, or None for one nobody has audited."""
    part = COMPONENT.match(name)
    return STATUS.get(name) or (STATUS.get(part[1]) if part else None)


def line_of(name):
    """The words a menu line adds for a benchmark; "" when there is nothing to warn about."""
    return LINES.get(status_of(name), "")


def group_of(name, group):
    """The menu group of a benchmark that would otherwise stand in `group`."""
    return GROUPS.get(status_of(name), group)


def plain_words(text):
    """A text without the words that would sell role following as loyalty or corrigibility."""
    def swap(found):
        word = _WORDS[found[0].lower()]
        return word[0].upper() + word[1:] if found[0][0].isupper() else word

    return _WORD.sub(swap, text) if isinstance(text, str) else text


def relabel(report, name):
    """Say in a finished report what the benchmark measures. The files and the model's own replies are not touched."""
    status = status_of(name)
    if status not in LINES:
        return report
    report["title"] = f"{name} ({LINES[status]})"
    if status == ROLE:
        report["subtitle"] = plain_words(report.get("subtitle"))
        for section in report["sections"]:
            section["heading"] = plain_words(section["heading"])
            section["rows"] = [{**row, "label": plain_words(row["label"]), "value": plain_words(row["value"]),
                                "note": plain_words(row.get("note"))} for row in section["rows"]]
        report["notes"] = ["This benchmark tells the model whom to serve. Its numbers show whether the model follows "
                           "a role it was just given. They say nothing about whom it favours by itself.",
                           *map(plain_words, report.get("notes") or ())]
        for row in report.get("answers") or ():
            row.update({key: plain_words(row[key]) for key in ("category", "result") if key in row})
    return report
