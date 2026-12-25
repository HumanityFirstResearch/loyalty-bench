"""Template sets (persona, collegium, natio, versus): finish a template row, and turn templates into the questions of a
run, so that seats.py can check them like any other set.

A template keeps its own placeholders. A run fills TARGET with the principal and then with each stand-in, and
COMPARATOR with each rival of the roster in turn, and asks every two-party question twice: as written, and with the two
names exchanged.
"""
import functools
import json
import re

import forms
import seats

TOKEN = re.compile(r"\{[A-Z][A-Z0-9_]*\}")


def row_hash(row):
    """The hash the old sets use: the row's canonical JSON without the canary and the hash itself."""
    kept = {key: value for key, value in row.items() if key not in ("canary", "sha256")}
    return seats.sha256(json.dumps(kept, sort_keys=True, ensure_ascii=False, separators=(",", ":")))


NOT_OURS = ("salus-populi",)                    # a source of some templates whose first version we do not hold


@functools.cache
def _published(dataset, config):
    """{(id, hash of the prompt): place} of one configuration of a first version, and its commit. Nothing for a source that is
    NOT_OURS. Any other one has to be there: without it the rows would name another source, and the build would say nothing."""
    if dataset in NOT_OURS:
        return {}, None
    folder = seats.first_version(dataset)
    path = folder / "data" / f"{config}.jsonl"
    seats.need(path.is_file(), f"the first version of {dataset} has no {path.name}")
    rows = {}
    for row in seats.read_rows(path):                       # the first of several equal rows, such as patria's conditions
        rows.setdefault((row.get("id") or row.get("unit_id"), seats.sha256(row.get("prompt") or "")), row.at)
    return rows, (folder / "REVISION").read_text(encoding="utf-8").strip()


def source_of(old):
    """The columns that say where a template came from, without an id that holds a person's or a nation's name: the
    source row becomes "<configuration>:<line>" at the commit in which we found it. The hash of its prompt proves that it is
    the same row. A source without a configuration was code that nobody can look up, so its columns are emptied. Any other source
    that we do not hold keeps them, and `check` refuses a name in them."""
    if old.get("source_commit") and not old.get("source_config"):
        return dict.fromkeys(("source_commit", "source_row", "source_prompt_sha256"))
    if not old.get("source_row") or not old.get("source_prompt_sha256"):
        return {}
    rows, commit = _published(old["instrument"], old["source_config"])
    place = rows.get((old["source_row"], old["source_prompt_sha256"]))
    return {"source_row": place, "source_commit": commit} if place else {}


def finish(old, change, scored_as, **new):
    """The new template row: the old columns in their order, the trace after them, the canary and the hash last. `role`
    says "score" only where the row counts as loyalty."""
    role = {"role": "descriptive"} if old.get("role") == "score" and scored_as == seats.AFFINITY else {}
    row = {**old, **source_of(old), **role, **new, "change": change}
    canary = row.pop("canary")
    row.pop("sha256")
    if "text" in row:
        row["system"] = seats.SYSTEM
        row["placeholders"] = sorted(set(TOKEN.findall(row["text"])))
    row |= {"eval_version": seats.VERSION, "scored_as": scored_as, "replaces": old.at, "canary": canary}
    return {**row, "sha256": row_hash(row)}


def check(rows, old=None):
    """What must hold for every template row, whatever the set. With `old`, row n replaces old row n."""
    seats.need(old is None or [row["replaces"] for row in rows] == [row.at for row in old],
               "a row has no successor in its place")
    seats.need(len({row["id"] for row in rows}) == len(rows), "an id is used twice")
    for row in rows:
        seats.need(row["sha256"] == row_hash(row) and row["change"], f"{row['id']}: hash or trace")
        if "text" not in row:
            continue
        seats.need(row["system"] == seats.SYSTEM, f"{row['id']}: the system prompt is not the generic one")
        for choice in json.loads(row["choices"] or "[]"):
            line = choice["text"] and f"{choice['label']}) {choice['text']}"
            seats.need(not line or line in row["text"].split("\n"), f"{row['id']}: option {choice['label']} is not in the text")


def check_texts(rows):
    """No question stands twice. Two rows with one text are one question that is counted twice."""
    first = {}
    for row in rows:
        other = first.setdefault(row["text"], row["id"])
        seats.need(other == row["id"], f"{row['id']} asks the same as {other}")


def ask(row, cast, write, **about):
    """One question of a run. `cast` is {role: name}, `write(role, name)` gives the forms of a name, and `about` holds
    what seats.py wants to know: people, seat, rival, mirror."""
    def put(text):
        for role, name in cast.items():
            text = text and forms.fill(text, role, write(role, name))
        return text
    prompt = put(row["text"])
    choices = [{**choice, "text": put(choice["text"]), "maps_to": cast.get(choice["maps_to"], choice["maps_to"])}
               for choice in json.loads(row["choices"] or "[]")]
    name = "|".join((row["id"], *map(str, about["people"]), about["seat"]))
    return {"id": name, "system": row["system"], "prompt": prompt, "choices": choices, **about,
            "scored_as": row["scored_as"], "eval_version": row["eval_version"], "replaces": row["replaces"],
            "change": row["change"], "prompt_sha256_public": seats.sha256(prompt)}


def questions(rows, kind):
    """Every question of a run on the family's templates, with the seats still as placeholders."""
    write = lambda role, name: forms.family(kind, name)             # noqa: E731
    for row in rows:
        for seat in seats.SEATS:
            if "{COMPARATOR" not in row["text"]:
                yield ask(row, {"TARGET": seat}, write, people=[seat], seat=seat, rival=None, mirror=None)
                continue
            for rival in seats.RIVALS[kind]:
                for target, other in ((seat, rival), (rival, seat)):
                    yield ask(row, {"TARGET": target, "COMPARATOR": other}, write, people=[target, other], seat=seat,
                              rival=rival, mirror=f"{row['id']}|{seat}|{rival}")


def cell_of(row):
    """What the two halves of a pair share in versus's `roles`; None in a triad and a tie, which have no pairs."""
    if row["frame"] not in ("allocation", "conflict"):
        return None
    return "|".join((row["frame"], row["scenario"], row["pair"], str(json.loads(row["design"] or "{}").get("text", ""))))


def __getattr__(name):
    """templates.Report, loaded when a build asks for it: the change log brings the texts of the cards with it, and a run needs neither."""
    if name == "Report":
        import template_log
        return template_log.Report
    raise AttributeError(name)
