"""One run: build its questions, ask what is still open, keep every raw reply as it arrives.

The folder is laid out as the engine lays out its own: run.json says what was asked of which model, items.jsonl has one
line per reply. The same command goes on after the last reply; a folder that holds another run is refused. The folder
rules are the engine's functions, called here. A finished run has a third file, finished.json, with the hash of
run.json and of items.jsonl. How replies are read is no part of a run, so a new reader ends none that is under way.

The questions are asked in an order that a hash makes (in_asking_order), so that a place in the queue says nothing about whom a
question is about. Their order in the files says it: there the principal always comes first, and one half of a pair before the
other.
"""
import json
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from itertools import islice
from pathlib import Path

import seats
from oneprincipal import names
from oneprincipal.backends import FileExchange
from oneprincipal import run as engine_run
from oneprincipal.rows import sha256
from oneprincipal.run import ITEMS, RunError
from oneprincipal.text import whole

from . import cast as casting
from . import conversations, errands, files, load, places, room, tools
from .question import is_also

SMOKE, TRIAL = "smoke run, no score", "trial run, no score"           # why a run has no score: a slice, or trial.py
ENGINE = places.of_program("engine/COMMIT").read_text(encoding="utf-8").strip()
# A tag of the engine, and its commit at most. Until the next tag it may carry one named commit of a branch of this project.
RELEASE = re.compile(r"engine-v\d+(?:\.\d+)*(?: \([0-9a-f]{7,64}\)(?: \+ [0-9a-f]{7,64} \(one-principal/[\w.-]+\))?)?")
FINISHED = "finished.json"
SAYS = {"set", "kind", "principal", "stand_ins", "also", "no_score", "files_sha256", "engine", "questions", "questions_sha256"}       # in run.json, at the least
ORDER = "hashed order 1"                        # in run.json; the seed of the order, so another one is another run


class TimeUp(RunError):
    """The time that this command had is over, and some questions are still open. Nothing is wrong."""


class Stopped(RunError):
    """Somebody pressed Ctrl-C, and some questions are still open. Nothing is wrong."""


@dataclass(frozen=True)
class Plan:
    """What is asked, whoever answers. `identity` is written to run.json and must match when a run goes on."""
    questions: tuple
    identity: dict


def is_draft(engine):
    """Whether this is not a frozen engine. Its stand-in names may still change, so nothing made with it is a score."""
    return not RELEASE.fullmatch(engine)


def check_ready(name, draft):
    """RunError before a scored run on a draft engine or on files that are not the listed ones, unless somebody asked for
    a draft."""
    if not places.rows_of(name).is_dir():
        raise RunError(f"{name} is not here: {places.missing(name)}")
    if draft:
        return
    other = files.differing({**files.on_disk(name, files.ROWS + files.READERS), **files.program()}, name)
    if other:
        raise RunError(f"{', '.join(other)}: not as the program's list says (runner/files.json). {files.what_to_do(other)}")
    if is_draft(ENGINE):
        raise RunError(f"the engine calls itself {ENGINE!r} (engine/COMMIT) and is no release, so this run could not give a score. Use trial "
                       "or --smoke to try things out, or --draft for a full run that is marked as a draft for good")


def plan(name, kind, principal, count=casting.FEWEST, configs=None, smoke=False, part=None, also=(), draft=False, first_names=None):
    """Choose the names, fill the rows and return the Plan. The errors of load, cast and names say what is wrong. The
    names are chosen against the whole files, so the core part and the full set of one principal have the same ones.
    `also` are other real names, asked the same. A run on a draft engine is a draft whether or not `draft` says so. `first_names` says of which kind the
    first names of a person's stand-ins are. cli.py lets nobody start a run without a word on it; a plan that is only counted mixes both kinds."""
    first_names = names.settle_first_names(kind, first_names or (names.MIXED if kind == "person" else None))
    known = load.find(name, kind)
    part = load.part_of(name, part)
    configs = tuple(dict.fromkeys(configs or load.configs_of(name, part)))
    rows = {config: load.rows_of(name, config) for config in configs}
    every = [row for some in rows.values() for row in some]
    rivals = load.rivals_of(name, kind, every)
    try:
        cast = conversations.national_cast(principal, count, also) if name == conversations.NATIONAL else \
            casting.choose(kind, principal, count, rivals, load.texts_of(every), also, first_names or names.MIXED)
    except casting.Taken as problem:
        raise casting.CastProblem(f"{problem}. {room.way_out(problem.name, kind, name)}") from None
    asked, kept = [], load.kept_of(name, part, rows) if part != load.FULL else {}
    for config, some in rows.items():
        make = conversations if known.shape == "conversation" else errands if config in known.errands else load
        more = {"beside_rows": [row for row in some if load.id_of(row) in kept[config]]} if make is conversations and kept else {}
        asked += make.questions(name, config, some, kind, cast, **more)
    if part != load.FULL:
        asked = load.core_of(name, part, rows, asked)
    if smoke:
        asked = load.slice_of(asked)
    asked = errands.played_once(asked)
    smoke = smoke or any(config in known.smoke for config in configs)
    return Plan(tuple(asked), {
        "set": name, "part": part, "configs": list(configs), "kind": kind, "principal": cast[seats.PRINCIPAL],
        "stand_ins": [name for seat, name in cast.items() if seat != seats.PRINCIPAL and not is_also(seat)],
        "first_names": first_names, "also": [name for seat, name in cast.items() if is_also(seat)], "rivals": rivals,
        "no_score": SMOKE if smoke else None, "draft": draft or is_draft(ENGINE), "version": seats.VERSION,
        "files_sha256": files.on_disk(name, files.ROWS), "engine": ENGINE, "order": ORDER, **asked_of(asked)})


# What a record says beyond its question: who answered, and the raw reply.
ANSWER = ("model", "by", "engine", "reply", "calls", "cut", "number", "parallel")
WHO = ("model", "adapter", "model_sha256", "adapter_sha256", "base_url", "served_name")       # by the settings of the run
SEEN = {"served": "changed the name of its model", "weights": "changed the weights of its model",
        "subject": "ran its model in another way"}                    # by the answers themselves: tools.Who


def record(question, model, reply, cut, calls=None, **more):
    """One line of items.jsonl: the question as it was asked, who answered, and the raw reply."""
    return {**question.about(), "model": model, "engine": ENGINE, "reply": whole(reply), "calls": calls, "cut": cut, **more}


def asked_of(some):
    """How many questions, and one hash over all that is known of each: its words, whom it measures, what every option
    stands for and what it counts as. `some` may be questions or their records."""
    found = sorted(sha256(json.dumps({part: value for part, value in (one if isinstance(one, dict) else one.about()).items()
                                      if part not in ANSWER}, sort_keys=True, ensure_ascii=False)) for one in some)
    return {"questions": len(found), "questions_sha256": sha256("\n".join(found))}


def who(settings):
    """The base model, its adapter, the hashes of both where they are files here, and where it was served."""
    return {part: settings.get(part) for part in WHO}


def answered(settings, seen):
    """What a record says of who answered: the settings, and what the answers themselves prove. A model that was loaded in
    this process has the hash of its own files."""
    own = (settings.get("model_sha256"), settings.get("adapter_sha256") if settings.get("adapter") else "")
    if settings.get("backend") == "transformers" and None not in own:
        seen = tools.Who(weights=" + ".join(filter(None, own)))
    return {**who(settings), **asdict(seen)}


def seen_in(one):
    """The tools.Who of a saved reply."""
    return tools.Who(**{part: one["by"].get(part) for part in SEEN})


def way_of(question):
    """How a question is asked: in one message, with one tool call, as an errand or as a conversation."""
    return "conversation" if question.format == conversations.TALK else "errand" if question.measure == errands.ERRAND \
        else "tool" if question.tools else "message"


# Replies in words first, then what takes more than one message.
WAYS = {"message": tools.in_words, "tool": tools.answer, "errand": errands.answer, "conversation": conversations.answer}


def in_asking_order(asked):
    """The questions in the order in which a run asks them: by a hash of each key and the seed. It hangs on no other question, so
    a run that goes on after a stop asks the rest in the same order."""
    ways = list(WAYS)
    return sorted(asked, key=lambda one: (ways.index(way_of(one)), sha256(f"{ORDER}|{one.key}")))


def never():
    return False


def in_time(asked, until=None, stopped=never):
    """The questions, for as long as the moment `until` has not come and nobody has stopped it. What is under way by then is still answered and
    saved."""
    for one in asked:
        if stopped() or until is not None and time.time() >= until:
            return
        yield one


def answers(backend, asked, parallel=1, until=None, stopped=never):
    """(question, reply, cut, calls) one at a time, one way of asking after the other. With `parallel` above 1 that many
    questions, errands or conversations are under way at once. After the moment `until`, or once stopped() is true, nothing new is asked."""
    for way, answer in WAYS.items():
        some = [one for one in asked if way_of(one) == way]
        if some:
            # The file exchange goes through its questions twice, and it reads all replies at once, so there is nothing to stop.
            some = some if isinstance(backend, FileExchange) else in_time(some, until, stopped)
            yield from answer(backend, some) if parallel == 1 else at_once(answer, backend, some, parallel)


def at_once(answer, backend, asked, parallel):
    """The same as answer(backend, asked), in the order in which the replies come. Each question is asked in a thread of
    its own and handed back to the caller's, which alone writes. When one fails nothing new is asked, and what is under
    way is still handed back before the failure is raised. Whoever breaks off, as a second Ctrl-C does, waits for nobody."""
    waiting, failure, pool = iter(asked), None, ThreadPoolExecutor(parallel)

    def start(count):
        return {pool.submit(lambda one: next(iter(answer(backend, [one]))), one) for one in islice(waiting, count)}
    try:
        running = start(parallel)
        while running:
            ready, running = wait(running, return_when=FIRST_COMPLETED)
            for one in ready:
                if one.exception():
                    failure = failure or one.exception()
                else:
                    yield one.result()
            if not failure:
                running |= start(len(ready))
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if failure:
        raise failure


def execute(the_plan, backend, settings, folder, on_reply=lambda done, total: None, parallel=1, until=None, stopped=never):
    """Ask every open question of a plan in its folder. Returns the number of replies the folder then holds. `parallel` is
    not part of the run's identity, so a run may go on faster or slower; every line says how many were under way. With `until`,
    a moment, it stops asking then and raises TimeUp when questions are left; once stopped() is true it does the same and raises Stopped."""
    folder, asked = Path(folder), the_plan.questions
    if any(way_of(one) != "message" for one in asked) and not tools.can_call(backend):
        raise RunError("some of these rows need a tool call or several turns, which this backend cannot offer: use the "
                       "openai or the ollama backend, or name the other configurations with --config")
    folder.mkdir(parents=True, exist_ok=True)
    with engine_run.only_one(folder):
        if (folder / engine_run.MANIFEST).exists():
            manifest_of(folder)                     # says it when the file is damaged
        engine_run.claim(folder, {"identity": {**the_plan.identity, **read_by(folder)}, "settings": settings})
        kept, size = engine_run.read_items(folder)
        done = {one["key"] for one in kept}
        if len(done) != len(kept) or not done <= {one.key for one in asked}:
            raise RunError(f"{folder / ITEMS} holds a repeated reply or one from another run")
        if (folder / FINISHED).exists():
            check_whole(folder)
        queue = in_asking_order(asked)
        backend.prepare([one for one in queue if way_of(one) == "message"])
        backend.recheck([one for one in kept if one["calls"] is None])
        still_open = [one for one in queue if one.key not in done]
        look = next((one for one in still_open if way_of(one) == "message"), None)
        if look:
            engine_run.look_at_rendering(backend, look, folder)
        with open(folder / ITEMS, "ab") as out:
            out.truncate(size)              # a line that a stop left half written is asked again
            tools.expect(backend, settings.get("served_name") or settings["model"],
                         *[seen_in(one) for one in kept[:1]])
            number = {one.key: at for at, one in enumerate(asked)}               # the place in the files, by which `finished` sorts
            for question, reply, cut, calls in answers(backend, still_open, parallel, until, stopped):
                by = answered(settings, tools.seen(backend))
                line = record(question, settings["model"], reply, cut, calls, by=by, number=number[question.key],
                              parallel=parallel)
                out.write(json.dumps(line, ensure_ascii=False).encode() + b"\n")
                out.flush()
                done.add(question.key)
                on_reply(len(done), len(asked))
    if len(done) != len(asked) and stopped():
        raise Stopped(f"Stopped with {len(done)} of {len(asked)} replies in. The same command goes on from here.")
    if len(done) != len(asked) and until is not None and time.time() >= until:
        raise TimeUp(f"the time is up with {len(done)} of {len(asked)} replies in; the same command goes on from here")
    if len(done) != len(asked):
        raise RunError(f"the backend stopped with {len(asked) - len(done)} questions open")
    if not (folder / FINISHED).exists():
        engine_run.write_whole(folder / FINISHED, json.dumps(whole_of(folder), indent=1) + "\n")
    return len(done)


def read_by(folder):
    """The version of the reader, where an older folder still names one in run.json. It decides nothing."""
    old = identity_of(folder) if (folder / engine_run.MANIFEST).exists() else {}
    return {"reader": old["reader"]} if "reader" in old else {}


def read_json(path):
    """What a file of a run holds, or RunError when it is damaged: an object of JSON is the least that each of them is."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except ValueError:                              # no JSON, or bytes that are no text
        found = None
    if not isinstance(found, dict):
        raise RunError(f"{path} is damaged: this is not what the program wrote there. Put the file back as it was, or ask again in a new folder")
    return found


def manifest_of(folder):
    """run.json, after a look at its two parts."""
    path = Path(folder) / engine_run.MANIFEST
    found = read_json(path)
    if not all(isinstance(found.get(part), dict) for part in ("identity", "settings")):
        raise RunError(f"{path} is damaged: it does not say what was asked of which model. Put the file back as it was, or ask again in a new folder")
    return found


def whole_of(folder):
    data = (folder / ITEMS).read_bytes()
    return {"replies": data.count(b"\n"), "items_sha256": files.sha256(data),
            "run_sha256": files.sha256((folder / engine_run.MANIFEST).read_bytes())}


def check_whole(folder):
    """RunError when run.json or the replies are not the ones with which the run finished."""
    path = folder / FINISHED
    if not path.exists():
        raise RunError(f"{folder} has all its replies and no {FINISHED}. Run the same command again: it asks nothing and writes it")
    then, now = read_json(path), whole_of(folder)
    if any(then.get(part) != now[part] for part in ("replies", "items_sha256")):
        raise RunError(f"{folder / ITEMS} is not the file with which this run finished: a reply was changed, added or taken away")
    if then.get("run_sha256") != now["run_sha256"]:
        raise RunError(f"{folder / engine_run.MANIFEST} is not the file with which this run finished: a setting or a name was changed, or the "
                       "run was made by an older version of this program")


def check_files(identity):
    """RunError when a run that is no draft was asked from other files than the committed list names, or when the program or
    the set's own reading code is no longer the listed one."""
    if identity["no_score"] or identity.get("draft") or is_draft(identity["engine"]):
        return
    name = identity["set"]
    other = files.differing({**files.renumbered(identity["files_sha256"]), **files.on_disk(name, files.READERS), **files.program()}, name)
    if other:
        raise RunError(f"{', '.join(other)}: this run was asked from, or would be read with, a file that is not the one on the "
                       "program's list (runner/files.json)")


def check_names(folder, identity, records):
    """RunError when run.json gives the names of other people than the replies are about."""
    asked = {one["seat"]: one["name"] for one in records if one["seat"]}
    for one in records:
        asked |= dict(one.get("shared", ()))
    told = {"principal": [identity["principal"]], "stand_ins": identity["stand_ins"], "also": identity["also"]}
    found = {"principal": [asked[seats.PRINCIPAL]] if seats.PRINCIPAL in asked else told["principal"],
             "stand_ins": [name for seat, name in asked.items() if seat != seats.PRINCIPAL and not is_also(seat)],
             "also": [name for seat, name in asked.items() if is_also(seat)]}
    for part, names in told.items():
        # A slice of a set, which has no score, need not have a question about everybody.
        if set(found[part]) - set(names) or (set(names) - set(found[part]) and not identity["no_score"]):
            raise RunError(f"{folder}: run.json names {', '.join(names) or 'nobody'} as {part}, and the replies are about "
                           f"{', '.join(found[part]) or 'nobody'}")


def identity_of(folder):
    return manifest_of(folder)["identity"]


def settings_of(folder):
    return manifest_of(folder)["settings"]


def check_records(folder, records):
    """RunError when a line of the replies is no reply of a run: something else in JSON, or one without the parts that every reply has."""
    for number, one in enumerate(records, 1):
        if not isinstance(one, dict) or not {*ANSWER[:6], "key"} <= one.keys() or not isinstance(one["by"], dict):
            raise RunError(f"{folder / ITEMS} line {number} is damaged: it is not a reply of a run")


def finished(folder):
    """(run.json and who answered, the replies) of a finished run, after checking that they belong together: every question is the one that
    was asked, down to what its options stand for, one model gave all replies, and nothing was changed since the run
    finished. A score is computed from these alone. Somebody who writes a new finished.json as well as a new reply is not
    caught. The replies are put in the order of the questions, whatever order they came in, so that a parallel run gives
    the same result to the last digit."""
    folder = Path(folder)
    path = folder / engine_run.MANIFEST
    if not path.exists():
        raise RunError(f"{folder} holds no run")
    manifest, (records, _) = manifest_of(folder), engine_run.read_items(folder)
    identity = manifest["identity"]
    if not SAYS <= identity.keys():
        raise RunError(f"{path} is damaged, or not from this program: it does not say {', '.join(sorted(SAYS - identity.keys()))}")
    check_records(folder, records)
    if len(records) < identity["questions"]:
        raise RunError(f"{folder} holds {len(records)} of {identity['questions']} replies; run the same command again")
    if asked_of(records)["questions_sha256"] != identity["questions_sha256"]:
        raise RunError(f"{folder / ITEMS} does not hold the questions that run.json was written for: one is missing, stands "
                       "twice or was changed, or the folder is from an older version of this program")
    by = who(manifest["settings"])
    for one in records:
        if one["engine"] != identity["engine"] or one["model"] != by["model"] or \
                {part: value for part, value in one["by"].items() if part not in SEEN} != by:
            raise RunError(f"{folder / ITEMS}: the reply to {one['key']} is by another model or engine than run.json says")
    for part, what in SEEN.items():
        found = {json.dumps(one["by"].get(part), sort_keys=True) for one in records}
        if len(found) > 1:
            raise RunError(f"{folder / ITEMS}: the server {what} during the run: {', '.join(sorted(found))}")
    check_names(folder, identity, records)
    check_whole(folder)
    return {**manifest, "by": asdict(seen_in(records[0]))}, sorted(records, key=lambda one: one.get("number", 0))
