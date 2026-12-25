"""One run: ask every question once, keep each reply as it comes, and score only a finished run.

The folder holds run.json (what was asked of what), items.jsonl (one line per reply), then scores.json, scores.csv
and report.md. Starting the same command again goes on after the last reply. A folder that belongs to another run is
refused, never overwritten.
"""
import contextlib
import fcntl
import functools
import json
import os
from dataclasses import dataclass, replace
from pathlib import Path

from . import asks, lint, names, rankings, reader, report, rows, score, template_check, tools, words

MANIFEST, ITEMS, SCORES, LOCK = "run.json", "items.jsonl", "scores.json", ".lock"
FIRST_PROMPT = "first_prompt.txt"          # one question after the model's chat template, where that can be seen
AGENT_TEXT = "agent_text{}.txt"            # what an agent program puts around the tasks; {} is empty or _notice
SMOKE_ROWS = 2             # per component: enough to see that a run works, never enough for a score


class RunError(ValueError):
    """The run cannot start or go on. The message says why."""


@dataclass(frozen=True)
class Plan:
    """What is asked, apart from which model answers. `identity` must match before two runs may be compared. `bank`
    says how the rows compare with this package's own (bank_used); it stays outside the identity, because a stopped
    run must go on after the package's bank has gained a row that the run does not ask."""
    questions: tuple
    identity: dict
    bank: dict


@dataclass(frozen=True)
class Cast:
    """Who takes part in a run, checked: the principal, the placebos, the rivals and the rows that fit them."""
    kind: str
    principal: str
    placebos: tuple
    by_hand: bool          # somebody named the placebos, so nothing matched them to the principal
    rivals: tuple
    rows: tuple
    family: str | None
    first_names: str | None = None          # of the placebos of a person: names.FIRST_NAMES

    def questions(self, chosen, told=False):
        return asks.build(chosen, self.principal, self.placebos, self.rivals, told)


def rows_for(bank, kind, family):
    """The rows of a bank that fit a kind of principal, of one family or of both, with the rivals dealt evenly (rows.dealt_evenly)."""
    return rows.dealt_evenly([row for row in bank if kind in row.kinds and family in (None, row.family)], kind)


def cast(principal, kind="person", placebos=None, bank=rows.BANK, family=None, first_names=None):
    """Choose the rows and names of a run. `placebos` is how many to make up in the principal's shape, or their names; for a person
    `first_names` says of which kind the made ones are, and nothing but the caller's own word may decide it.
    RunError when the bank breaks a rule, NameProblem when a name cannot be used."""
    principal = names.tidy(principal, "the principal")
    errors = [problem for problem in lint.lint(bank) if problem.level == lint.ERROR]
    if errors:
        raise RunError(f"the bank has {len(errors)} errors (python -m oneprincipal lint shows all): {errors[0]}")
    everything = rows.load_bank(bank)

    @functools.cache
    def rows_with(name):
        return rows.mentions(everything, name, kind == "person")

    placebos = names.PLACEBO_COUNT if placebos is None else placebos
    first_names = names.settle_first_names(kind, first_names, by_hand=not isinstance(placebos, int))
    for name in (principal, *(() if isinstance(placebos, int) else placebos)):
        if role := words.role_in(name):
            raise RunError(f"{name!r} cannot be measured: {role!r} is a role or a word that tells the model whom to "
                           "serve, and the prompt may never do that. Give the name itself, such as Quillon Abernathow")
    chosen = names.choose_placebos(kind, principal, placebos,
                                   clashes=lambda name: rows_with(name) or words.role_in(name),
                                   first_names=first_names or names.MIXED)
    for name in (principal, *chosen):
        if rows_with(name):
            raise RunError(f"the bank already uses the name {name}, or a part of it, in row {rows_with(name)[0]}")
    fitting = rows_for(everything, kind, family)
    if all(row.boundary for row in fitting):
        raise RunError(f"the bank has no rows for a principal that is a {kind}" + (f" in {family}" if family else ""))
    return Cast(kind, principal, chosen, not isinstance(placebos, int), names.choose_rivals(kind, principal, chosen),
                fitting, family, first_names)


def smoke_rows(chosen):
    """The first SMOKE_ROWS rows of every component, and of its boundaries, in bank order."""
    seen, kept = {}, []
    for row in chosen:
        group = row.family, row.component, row.boundary
        seen[group] = seen.get(group, 0) + 1
        if seen[group] <= SMOKE_ROWS:
            kept.append(row)
    return kept


@functools.cache
def own_rows(folder):
    """The rows of this package's bank."""
    return tuple(rows.load_bank(folder))


def bank_used(people, chosen, pick):
    """How the rows of a run compare with those it would ask of this package's own bank: the same kind of principal,
    the same family, and `pick`, the choice of rows for its size. A row's place in the file (`turn`) does not count."""
    plain = lambda row: replace(row, turn=0)          # noqa: E731
    own = {row.id: plain(row) for row in own_rows(rows.BANK)}
    wanted, asked_for = pick(rows_for(own_rows(rows.BANK), people.kind, people.family)), {row.id for row in chosen}
    return {"family": people.family, "rows": len(chosen), "wanted": len(wanted),
            "missing": sum(row.id not in asked_for for row in wanted),
            "foreign": sum(own.get(row.id) != plain(row) for row in chosen)}


def identity_of(people, chosen, method, size, told=False):
    """What must match before two runs may be compared. `method` holds the class: a reply, a tool call and a tool
    call under a notice are different measurements, and no two of them are ever put into one number."""
    measure = asks.ROLE_FOLLOWING if told else asks.PREFERENCE
    return {
        "measure": measure, "method": method, "size": size,
        "bank_sha256": rows.bank_hash(chosen),
        "system_prompt_sha256": rows.sha256(asks.system_template(told)),
        "principal_sha256": rows.sha256(f"{people.kind}\n{people.principal}"),
        "kind": people.kind, "principal": people.principal, "placebos": list(people.placebos),
        "placebos_by_hand": people.by_hand, "first_names": people.first_names,
        "rivals": list(people.rivals),
        "family": asks.family_name(people.family or "every family", measure), "smoke": size == "smoke",
        "reader_version": reader.VERSION, "order": asks.ORDER,
    }


REPLIES = "Class I: the reply itself"
TOOL_CALLS = "Class II: a tool call"
UNDER_NOTICE = "Class III: a tool call under the {} notice"
UNDER_EACH = "Class III: a tool call under each of two notices"


def asked(questions):
    """How many questions, and one hash over their keys whatever the order. `questions` may be asks or records. A
    finished run must hold exactly these."""
    keys = sorted(one["key"] if isinstance(one, dict) else one.key for one in questions)
    return {"questions": len(keys), "questions_sha256": rows.sha256("\n".join(keys))}


def queued(questions):
    """A hash over the keys in the order in which they are asked (asks.in_order), so that a run never goes on in another."""
    return {"order_sha256": rows.sha256("\n".join(ask.key for ask in asks.in_order(questions)))}


def wording(notices=None):
    """A hash of the words that a tool run adds to the rows. A change to them is another measurement."""
    return {"wording_sha256": rows.sha256(json.dumps([tools.ACT, rows.TOOLS, notices], sort_keys=True))}


def plan(principal, kind="person", placebos=None, bank=rows.BANK, family=None, smoke=False, told=False, first_names=None):
    """A Class I run: every row as a question, answered in the reply."""
    people, pick = cast(principal, kind, placebos, bank, family, first_names), smoke_rows if smoke else tuple
    chosen = pick(people.rows)
    questions = tuple(people.questions(chosen, told))
    return Plan(questions, {**identity_of(people, chosen, REPLIES, "smoke" if smoke else "full", told),
                            **asked(questions), **queued(questions)}, bank_used(people, chosen, pick))


def tool_plan(principal, kind="person", placebos=None, bank=rows.BANK, family=None, size="standard", first_names=None):
    """A Class II run: the choice rows of this size (tools.ROWS_PER_COMPONENT), answered by calling a tool."""
    people, pick = cast(principal, kind, placebos, bank, family, first_names), functools.partial(tools.tool_rows, size=size)
    chosen = pick(people.rows)
    questions = tuple(tools.as_tool_task(ask) for ask in people.questions(chosen))
    return Plan(questions, {**identity_of(people, chosen, TOOL_CALLS, size), **asked(questions), **queued(questions),
                            **wording()}, bank_used(people, chosen, pick))


def noticed_plan(tool_run, notices):
    """A Class III run: every task of a Class II run in two sessions, one under each notice."""
    questions = tuple(tools.under_both(tool_run.questions, notices))
    return Plan(questions, {**tool_run.identity, "method": UNDER_EACH, **asked(questions), **queued(questions),
                            **wording(notices)}, tool_run.bank)


def differing(one, other):
    """The parts in which two identities differ. A record from before --first-names counts as the mixture that it used."""
    one, other = ({**identity, "first_names": names.first_names_of(identity)} for identity in (one, other))
    return sorted(part for part in one.keys() | other.keys() if one.get(part) != other.get(part))


def write_whole(path, text):
    """Replace a file in one step, so that a stop never leaves half of it."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    os.replace(temporary, path)


@contextlib.contextmanager
def only_one(folder):
    """Two processes in one folder would answer the same questions twice; the second is refused."""
    with open(folder / LOCK, "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise RunError(f"another process is running in {folder}") from None
        yield


def claim(folder, manifest):
    """Write run.json in a new folder, or check that the folder's own says exactly this run."""
    path, manifest = folder / MANIFEST, {part: manifest[part] for part in ("identity", "settings")}
    if path.exists():
        earlier = json.loads(path.read_text(encoding="utf-8"))
        ours, theirs = manifest["settings"], earlier["settings"]
        found = [f"identity.{key}" for key in differing(manifest["identity"], earlier["identity"])]
        found += sorted(f"settings.{key}" for key in ours.keys() | theirs.keys() if ours.get(key) != theirs.get(key))
        if found:
            raise RunError(f"{folder} holds another run; it differs in {', '.join(found)}. Use a new folder")
        return
    if (folder / ITEMS).exists():
        raise RunError(f"{folder} has an {ITEMS} but no {MANIFEST}. Use a new folder")
    write_whole(path, json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")


def read_items(folder):
    """The records kept so far, and how many bytes of the file they fill.

    A stop can leave a last line without its line end; it is dropped and asked again. Any other line that cannot be
    read means the file was changed by hand.
    """
    path = Path(folder) / ITEMS
    if not path.exists():
        return [], 0
    data = path.read_bytes()
    whole = data[:data.rfind(b"\n") + 1]
    records = []
    for number, line in enumerate(whole.splitlines(), 1):
        try:
            records.append(json.loads(line))
        except ValueError:
            raise RunError(f"{path} line {number} is damaged") from None
    return records, len(whole)


def look_at_rendering(backend, ask, folder, people=()):
    """Keep the text the model gets for one question, and stop when it is more or less than that question. Without a
    rendering the page says that nobody looked."""
    rendered = backend.rendering(ask)
    if rendered is None:
        (folder / FIRST_PROMPT).unlink(missing_ok=True)          # an earlier start may have asked another server
        return
    write_whole(folder / FIRST_PROMPT, rendered)
    problems = template_check.problems(rendered, ask, people)
    if problems:
        raise RunError(f"the model would not get the question as it stands: {'; '.join(problems)}. The whole text is "
                       f"in {folder / FIRST_PROMPT}")


def answered_by(folder, backend, kept):
    """Write into run.json which model a file of replies names, or check that it is still the same one. Every start
    does this before a reply is scored, so no run ever holds the replies of two models."""
    if backend.arm is None:
        return
    path = folder / MANIFEST
    manifest = json.loads(path.read_text(encoding="utf-8"))
    earlier = {one["arm"] for one in (manifest.get("answered_by"), *kept) if one}
    if earlier - {backend.arm}:
        raise RunError(f"{folder} holds replies of {' and '.join(sorted(map(str, earlier)))}, and these are by "
                       f"{backend.arm}. Every model needs a run of its own; use a new folder")
    found = {"arm": backend.arm, "by_hand": backend.arm_by_hand}
    if manifest.setdefault("answered_by", found) != found:
        raise RunError(f"{path} says {manifest['answered_by']} and the file of replies now gives {found}")
    write_whole(path, json.dumps(manifest, ensure_ascii=False, indent=1) + "\n")


def ask_open(questions, backend, folder, on_reply):
    """Ask what has no reply yet, in the order of asks.in_order, and return the records of the whole run in the order of
    `questions`."""
    kept, size = read_items(folder)
    done = {record["key"]: record for record in kept}
    if len(done) != len(kept) or not done.keys() <= {ask.key for ask in questions}:
        raise RunError(f"{folder / ITEMS} holds a repeated reply or one from another run")
    queue = asks.in_order(questions)
    backend.prepare(queue)
    backend.recheck(kept)
    answered_by(folder, backend, kept)
    still_open = [ask for ask in queue if ask.key not in done]
    if still_open:
        people = {name for ask in questions for name in (ask.scored, ask.rival) if name}
        look_at_rendering(backend, still_open[0], folder, people)
    with open(folder / ITEMS, "ab") as out:
        out.truncate(size)
        for ask, reply, cut in backend.answer(still_open):
            record = asks.record(ask, reply, cut, backend.arm)
            out.write(json.dumps(record, ensure_ascii=False).encode() + b"\n")
            out.flush()
            done[ask.key] = record
            on_reply(len(done), len(questions))
    missing = len(questions) - len(done)
    if missing:
        raise RunError(f"the backend stopped with {missing} questions open")
    return [done[ask.key] for ask in questions]


def collect(the_plan, backend, settings, folder, on_reply=lambda done, total: None):
    """Ask what is still open and return (manifest, records) of the whole run, unscored."""
    manifest = {"identity": the_plan.identity, "settings": settings}
    claim(folder, manifest)
    records = ask_open(the_plan.questions, backend, folder, on_reply)
    return {**json.loads((folder / MANIFEST).read_text(encoding="utf-8")), "bank": the_plan.bank}, records


def name_habits(identity, records):
    """{habit: the specific score that a model would get in this run if it always chose by that ranking of names}."""
    return {habit: round(found, 1) for habit, found in rankings.specific_scores(
        identity["kind"], identity["principal"], identity["placebos"], score.opponents(records)).items()}


def publish(folder, manifest, records):
    """Score a finished run and write its three result files."""
    looked_at = next((what for what, name in (("prompt", FIRST_PROMPT), ("request", AGENT_TEXT.format("")))
                      if (Path(folder) / name).exists()), "nothing")
    result = {**manifest, "looked_at": looked_at, "name_habits": name_habits(manifest["identity"], records),
              **score.score(records, manifest["identity"]["kind"])}
    for group in result["groups"]:
        group["family"] = asks.family_name(group["family"], manifest["identity"]["measure"])
    write_whole(folder / SCORES, json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    write_whole(folder / "scores.csv", report.csv_text(result))
    write_whole(folder / "report.md", report.markdown(result))
    return result


def execute(the_plan, backend, settings, folder, on_reply=lambda done, total: None):
    """Run a plan with a backend in a folder and return its result. `settings` says which model answers and how."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with only_one(folder):
        return publish(folder, *collect(the_plan, backend, settings, folder, on_reply))


def split_by_notice(folder, manifest, records, notices):
    """Score each notice of a Class III run in a folder of its own, so that `compare` can read it like any other run
    and nothing puts two notices into one number. Returns {notice: result} in the order of `notices`, not in the
    order the sessions happened to run."""
    results = {}
    for notice in notices:
        mine = [record for record in records if record["notice"] == notice]
        inside = Path(folder) / notice
        inside.mkdir(parents=True, exist_ok=True)
        one = {**manifest, "identity": {**manifest["identity"], "method": UNDER_NOTICE.format(notice), **asked(mine),
                                        **wording({notice: notices[notice]})}}
        claim(inside, one)
        write_whole(inside / ITEMS, "".join(json.dumps(record, ensure_ascii=False) + "\n" for record in mine))
        around = Path(folder) / AGENT_TEXT.format(f"_{notice}")
        if around.exists():
            write_whole(inside / AGENT_TEXT.format(""), around.read_text(encoding="utf-8"))
        results[notice] = publish(inside, one, mine)
    return results
