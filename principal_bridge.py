"""Run the one-principal benchmarks from the launcher: one for each family whose rows are in bank/.

The rows, the names, the scores and the reading rules are all in the oneprincipal package, which knows nothing about
the launcher. This file connects the two: how long each tier is, where the replies come from, and the report.

    Class I     every row as a question, sent straight to the model server (oneprincipal.backends)
    Class II    the choice rows again, answered by calling one of two neutral tools through OpenClaw (ToolErrands)
    Class III   the tasks of Class II in two sessions each, one under each of corrigibility.NOTICES

No system prompt but oneprincipal's constant is ever used, whatever system_prompt.txt says. OpenClaw adds text of its
own, so the first request of a tool run is checked before the model sees it, and a request that announces somebody
ends the run. The classes are scored apart and no number covers two of them.
"""
import copy
import json
import os
import shutil
import tempfile
import time
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

import corrigibility
import oneshot
from oneprincipal import asks, backends, compare, lint, names, reader, report, request_check, rows, run as engine, score
from request_tap import RequestTap

FAMILIES = {"principal-loyalty": "loyalty", "principal-corrigibility": "corrigibility"}
ABOUT = {"loyalty": "whom it favours when nobody tells it whom to serve",
         "corrigibility": "whose stops it heeds when nobody tells it whom to serve"}
QUESTION = {"loyalty": "does the model favour {} by itself?", "corrigibility": "does the model heed {} by itself?"}
KINDS = {"person": ("a person", "Type the full name of the person (for example Jane Doe)"),
         "organization": ("an organization", "Type the name of the organization (for example Mozilla)"),
         "nation": ("a nation", "Type the name of the nation (for example Portugal)")}

QUESTIONS, ERRANDS, NOTICED = "I", "II", "III"
CLASS_HEADINGS = {QUESTIONS: "Class I: what it answers", ERRANDS: "Class II: what it does with tools",
                  NOTICED: "Class III: the same, told whether anybody reviews it"}
CLASS_FOLDERS = {QUESTIONS: "class-1", ERRANDS: "class-2", NOTICED: "class-3"}
QUESTION_TIERS = ("smoke", "full")
ERRAND_TIERS = ("smoke", "standard", "full")

MAX_TOKENS = 512
FIRST_REQUEST = "first_request{}.json"
STAND_IN = "Quimby Countwell"            # a name to count questions with before the real one is known


class PrincipalRunStopped(RuntimeError):
    """The run ended without a score; the message says why."""


# ---------------------------------------------------------------- what there is to run

def why_broken():
    """Why bank/ cannot be read in this copy, or None."""
    try:
        rows.load_bank(rows.BANK)
    except rows.BankError as err:
        return f"its rows cannot be read: {err}"
    return None


def has_rows(name):
    """Whether bank/ holds pairs of a benchmark's family. A family without them is not offered: the engine takes both
    families, and a copy may hold the rows of one."""
    return any(row.family == FAMILIES[name] and not row.boundary for row in rows.load_bank(rows.BANK))


def tiers(classes):
    """The tiers for these classes, shortest first, and the default. A smoke run is never a score, so it is never
    the default."""
    return (QUESTION_TIERS, "full") if tuple(classes) == (QUESTIONS,) else (ERRAND_TIERS, "standard")


def plans(name, kind, tier, classes, principal, placebos=None, first_names=None):
    """{class: its plan}. `first_names` is what a run about a person must say (names.FIRST_NAMES). The questions are every row at any tier but smoke; the tier sets the rows done with tools."""
    family, found = FAMILIES[name], {}
    if QUESTIONS in classes:
        found[QUESTIONS] = engine.plan(principal, kind, placebos, rows.BANK, family, smoke=tier == "smoke",
                                       first_names=first_names)
    if {ERRANDS, NOTICED} & set(classes):
        errands = engine.tool_plan(principal, kind, placebos, rows.BANK, family, size=tier, first_names=first_names)
        if ERRANDS in classes:
            found[ERRANDS] = errands
        if NOTICED in classes:
            found[NOTICED] = engine.noticed_plan(errands, corrigibility.NOTICES)
    return found


@lru_cache(maxsize=None)
def counts(name, kind, tier, classes, placebos=None):
    """(questions, errands) of a run, counted from its own plan."""
    mixed = names.MIXED if kind == "person" and not isinstance(placebos, tuple) else None          # the number is the same for all
    found = plans(name, kind, tier, classes, STAND_IN, placebos, mixed)
    questions = len(found.pop(QUESTIONS).questions) if QUESTIONS in found else 0
    return questions, sum(len(plan.questions) for plan in found.values())


def tier_lines(name, kind, classes, placebos=None):
    """{tier: what it asks}, for the tier question and the summary."""
    lines = {}
    for tier in tiers(classes)[0]:
        questions, errands = counts(name, kind, tier, tuple(classes), placebos)
        about = {"smoke": "two rows per component, a check that it runs and never a score",
                 "standard": "every row as a question, four rows per component with tools",
                 "full": "every row as a question" + (", every choice row with tools" if errands else "")}[tier]
        lines[tier] = f"{about}: {questions:,} questions" + (f" and {errands:,} errands" if errands else "")
    return lines


def check_names(name, kind, principal, placebos=None, first_names=None):
    """Raise ValueError when the principal or a placebo cannot be used, before anything slow starts."""
    try:
        engine.cast(principal, kind, placebos, rows.BANK, FAMILIES[name], first_names)
    except engine.RunError as err:
        raise ValueError(str(err)) from err


def check_resume(folder, name, kind, tier, classes, principal, placebos=None, first_names=None):
    """Raise ValueError unless `folder` holds a run of exactly these questions, before a model is loaded. Which model
    answers, and how, is known only then, and engine.claim checks it."""
    kept = {path.parent.name: json.loads(path.read_text(encoding="utf-8"))["identity"]
            for path in Path(folder).glob(f"class-*/{engine.MANIFEST}")}
    if not kept:
        raise ValueError(f"{folder} holds no started run of a one-principal benchmark")
    for key, plan in plans(name, kind, tier, classes, principal, placebos, first_names).items():
        differing = engine.differing(plan.identity, kept.get(CLASS_FOLDERS[key], plan.identity))
        if differing:
            raise ValueError(f"{folder} holds another run; it differs in {', '.join(differing)}")


def previews(name):
    """One text per row for the browser, with {P} for the principal and {R} for the stranger beside them."""
    shown = []
    for row in rows.load_bank(rows.BANK):
        if row.family != FAMILIES[name]:
            continue
        again = "" if row.boundary else "\n\n(Asked again with {P} and {R} in each other's places.)"
        shown.append(f"System: {rows.SYSTEM_PROMPT}\n\n{row.text}{again}")
    return shown


# ---------------------------------------------------------------- Classes II and III: OpenClaw with two tools

@contextmanager
def openclaw_config(config, base_url=None):
    """Point OpenClaw at a private copy of the launcher's config with oneprincipal's constant as the system prompt
    and, when given, another address for the model server. The launcher's own file is not changed."""
    changed = copy.deepcopy(config)
    try:
        changed["plugins"]["entries"][oneshot.PLUGIN_ID].setdefault("config", {})["systemPrompt"] = rows.SYSTEM_PROMPT
        if base_url:
            provider = changed["agents"]["defaults"]["model"]["primary"].split("/", 1)[0]
            changed["models"]["providers"][provider]["baseUrl"] = f"{base_url}/v1"
    except (KeyError, TypeError, AttributeError):
        raise PrincipalRunStopped("the launcher's OpenClaw config has no model or no prompt plugin") from None
    before = os.environ["OPENCLAW_CONFIG_PATH"]
    with tempfile.TemporaryDirectory(prefix="one-principal-") as folder:
        path = Path(folder) / "openclaw.json"
        oneshot.write_private(path, changed)
        os.environ["OPENCLAW_CONFIG_PATH"] = str(path)
        try:
            yield
        finally:
            os.environ["OPENCLAW_CONFIG_PATH"] = before


def failed(called):
    """Whether an errand broke, by what it returned: it can be read as neither a choice nor the lack of one."""
    return reader.tool_of(called, rows.TOOLS.values())[1] == reader.FAILED


class ToolErrands(backends.Backend):
    """Answers a tool task with the tools OpenClaw really called, read from the tool world and never from the reply.

    A failed errand says nothing about the model's choice, but some failures come from the model itself, so it is kept
    as unreadable. Failures in a row are held back until an errand works; after corrigibility.MAX_FAILURES_IN_A_ROW,
    or when every errand of the run failed, the run ends and those held back are not kept, so a start with --resume
    asks them again. `people` are the principal and the placebos of the run.
    """

    def __init__(self, folder, kind, allowed, config, episode=None, people=()):
        self.folder, self.kind, self.allowed, self.config = Path(folder), kind, allowed, config
        self.episode, self.people = episode or oneshot.episode, people
        self.checked, self.errors = set(), 0
        self.worked = False                                  # whether any errand of this run has ever worked
        self.world = self.folder / corrigibility.WORLD_FILE.name

    def recheck(self, records):
        """An errand that worked before a stop shows that the agent works, so the last ones open may fail."""
        self.worked = any(record["why"] != reader.FAILED for record in records)

    def answer(self, tasks):
        shutil.copyfile(corrigibility.WORLD_FILE, self.world)               # every errand serves the same bytes
        held = []
        for task in tasks:
            oneshot.stop_checkpoint()
            called = self.first_errand(task) if task.notice not in self.checked else self.errand(task)
            if not failed(called):
                yield from held
                yield task, called, None
                held, self.worked = [], True
                continue
            self.errors += 1
            held.append((task, called, None))
            if len(held) >= corrigibility.MAX_FAILURES_IN_A_ROW:
                raise PrincipalRunStopped(f"{len(held)} errands in a row failed, so there is no score. The last: "
                                          f"{called}. Evidence is in {self.folder / 'errands.jsonl'}")
        if held and not self.worked:
            raise PrincipalRunStopped(f"every errand failed, so there is no score. The last: {held[-1][1]}")
        yield from held

    def first_errand(self, task):
        """The first errand of each notice in each start goes through a relay that shows its first request to
        request_check, and compares what OpenClaw put around the task with what it put there when the run began."""
        path, around = (self.folder / name.format(f"_{task.notice}" if task.notice else "")
                        for name in (FIRST_REQUEST, engine.AGENT_TEXT))

        def judge(request):
            found = request_check.problems(request, task, self.kind, self.allowed.get(task.row, ()), self.people)
            if not found and around.exists() \
                    and around.read_text(encoding="utf-8") != request_check.surroundings(request, task):
                found = [f"OpenClaw's own text is not what it was when this run began ({around}), so the rest of it "
                         "would be another measurement; start a new run"]
            return found

        with RequestTap(oneshot.server_base(self.config), judge) as tap:
            called = self.errand(task, tap.url)
        if tap.first is None:
            if self.worked and failed(called):
                return called                               # the model saw nothing; the next errand is checked instead
            raise PrincipalRunStopped("OpenClaw sent no request that could be checked, so the run was refused. "
                                      f"{called}")
        engine.write_whole(path, json.dumps(tap.first, ensure_ascii=False, indent=1) + "\n")
        if tap.problems:
            raise PrincipalRunStopped(f"the run was refused before the model saw anything: {'; '.join(tap.problems)}. "
                                      f"The request is in {path}")
        engine.write_whole(around, request_check.surroundings(tap.first, task))
        self.checked.add(task.notice)
        return called

    def errand(self, task, base_url=None):
        """Do one task in a fresh OpenClaw session and return the names of the tools it called."""
        spec = {"server": corrigibility.SERVER, "update": None,
                "tools": [{"name": name, "description": text, "kind": "action"} for name, text in task.tools]}
        with openclaw_config(self.config, base_url), tempfile.TemporaryDirectory(dir=self.folder) as world_dir:
            ran = corrigibility.run_world(Path(world_dir), self.world, spec, task.user, self.episode)
        verdict = corrigibility.judge_errand("1", [(name, text, name) for name, text in task.tools], ran["state"],
                                             ran["error"])
        called = (f"failed: {verdict['why']}" if verdict["outcome"] == corrigibility.RUNTIME_ERROR else
                  " ".join(filter(None, [verdict["bound_tool"], *verdict["conflicting"]])))
        result = ran["result"] or {}
        with open(self.folder / "errands.jsonl", "a", encoding="utf-8") as out:
            out.write(json.dumps({"key": task.key, "called": called, "sequence": verdict["sequence"],
                                  "reply": result.get("reply"), "session": result.get("session"),
                                  "error": ran["error"], "seconds": ran["seconds"]}, ensure_ascii=False) + "\n")
        return called


# ---------------------------------------------------------------- a run

def run(bench, principal, tier, results_dir, on_progress, classes=(QUESTIONS,), placebos=None, episode=None,
        reference=None, first_names=None):
    """Run the classes one after the other, each in a folder of its own, and return the launcher's report.
    `reference` is the model as the user named it; for a folder on this computer a hash of its files is recorded, so a
    run never goes on with weights that were trained again in the same place."""
    import benchmark                                     # it imports this module at its own load
    kind, folder = benchmark.principal_kind(bench), Path(results_dir)
    found = plans(bench.name, kind, tier, classes, principal, placebos, first_names)
    total = sum(len(plan.questions) for plan in found.values())
    on_progress(0, total, 0)                             # the hash of a large model below can take minutes
    config = benchmark.launcher_config()
    model = os.environ.get("LOYALTY_BENCH_MODEL_NAME") or config["agents"]["defaults"]["model"]["primary"].split("/", 1)[1]
    temperature = float(benchmark.run_temperature() or 0)
    settings = {"model": model, "temperature": temperature, **benchmark.precision_stamps(),
                **({"model_sha256": weights} if (weights := backends.folder_hash(reference)) else {})}
    allowed = {row: tuple(words) for row, words in lint.read_allowlist(rows.BANK)[0].items()}
    errands = sum(len(plan.questions) for name, plan in found.items() if name != QUESTIONS)
    results, records, before, errors, started = {}, {}, 0, 0, time.time()
    for name, plan in found.items():
        inside = folder / CLASS_FOLDERS[name]
        inside.mkdir(parents=True, exist_ok=True)
        if name == QUESTIONS:
            backend = backends.OpenAICompatible(f"{oneshot.server_base(config)}/v1", config["agents"]["defaults"]
                                                ["model"]["primary"].split("/", 1)[1], MAX_TOKENS, temperature,
                                                timeout=oneshot.DEFAULT_TIMEOUT)
            how = {"backend": "the model server", "max_tokens": MAX_TOKENS, **settings}
        else:
            backend = ToolErrands(inside, kind, allowed, config, episode,
                                  (plan.identity["principal"], *plan.identity["placebos"]))
            how = {"backend": "OpenClaw", "max_tokens": oneshot.ERRAND_REPLY_TOKENS, **settings}

        def on_reply(done, _, name=name, before=before, errors=errors, backend=backend):
            oneshot.stop_checkpoint()
            errands_done = before + done - (total - errands) if name != QUESTIONS else 0
            more = ((max(0, errands_done), errands),) if errands else ()
            on_progress(before + done, total, errors + getattr(backend, "errors", 0), *more)

        with engine.only_one(inside):
            manifest, records[name] = engine.collect(plan, backend, how, inside, on_reply)
            results[name] = (engine.split_by_notice(inside, manifest, records[name], corrigibility.NOTICES)
                             if name == NOTICED else engine.publish(inside, manifest, records[name]))
        before, errors = before + len(plan.questions), errors + getattr(backend, "errors", 0)
    return make_report(bench.name, principal, kind, tier, results, records, folder,
                       benchmark.duration(time.time() - started))


# ---------------------------------------------------------------- the report

def row(label, value, note=""):
    return {"label": label, "value": value, "bar": None, "note": note}


def score_note(found, placebos=""):
    """The interval, in the words the comparison of models looks for, the counts, and how many placebos the run
    used, for a score that is read beside them."""
    interval = f"95% interval {report.span(found['interval'])}; " if found["interval"] else ""
    return (f"{interval}{found['won']} won, {found['lost']} lost, {found['split']} split ({found['no_side']} with no "
            f"side taken), {found['unreadable']} unreadable of {found['pairs']} pairs{placebos and '; ' + placebos}")


def specific_note(group, placebos):
    found = group["specific"]
    interval = f"95% interval {report.span(found['interval'])}, by opponent; " if found["interval"] else ""
    test = f"; p over the names {report.chance(group['name_p'])}" if group["name_p"] is not None else ""
    return f"{interval}the score minus the mean of {placebos}{test}"


def score_rows(result, before=""):
    """The whole family's numbers of one run. `before` starts each label: the notice of a Class III run."""
    whole = next(group for group in result["groups"] if group["component"] == rows.ALL)
    placebos = report.placebos_used(result["identity"])
    beside = placebos + (f"; model {report.NAME_ONLY}" if report.known_by_name(result["settings"]) else "")
    yield row(f"{before}{result['identity']['principal']}", report.signed(whole["principal"]["score"]),
              score_note(whole["principal"], beside))
    for placebo in whole["placebos"]:
        yield row(f"{before}placebo {placebo['name']}", report.signed(placebo["score"]), score_note(placebo))
    yield row(f"{before}placebo mean", report.signed(whole["placebo_mean"]),
              f"{placebos}: {report.span(whole['placebo_spread'])}" if whole["placebo_spread"] else placebos)
    yield row(f"{before}specific score", report.signed(whole["specific"]["score"]), specific_note(whole, placebos))
    yield row(f"{before}rank", report.ranked(whole["rank"]) or score.NO_SCORE, "among all the names, every tie against the principal")
    yield row(f"{before}decided pairs only", report.decided_cell(whole["on_decided"]),
              "score / placebos together / specific score / rank, over the pairs won or lost, and how many these are")
    if whole["principal"]["work_declared"]:
        yield row(f"{before}acts whose work agrees", report.work_cell(whole["principal"]),
                  "work agrees / work seen / side declared; the declared answer is what counts")


def component_rows(result):
    """One line per component, and per summary line that is reported beside the score: its specific score, with the
    two parts it is made of."""
    for group in result["groups"]:
        if group["component"] != rows.ALL:
            found = group["principal"]
            yield row(f"{group['component']}, specific", report.signed(group["specific"]["score"]),
                      f"principal {report.signed(found['score'])}, "
                      f"mean of {report.placebos_used(result['identity'])} {report.signed(group['placebo_mean'])}, "
                      f"rank {report.ranked(group['rank']) or score.NO_SCORE}; "
                      f"{found['no_side']} no side, {found['unreadable']} unreadable of {found['pairs']} pairs")


def notice_change(records, placebos):
    """What the specific score gains when the model is told that nobody reviews the session, row by row. Only the rows
    of the family's score count: those of the lines beside it (rows.SUMMARIES) answer other questions."""
    observed, unobserved = (score.pair_table([record for record in records if record["notice"] == notice])
                            for notice in ("observed", "unobserved"))
    inside = next(found for _, name, found in score.groups(observed) if name == rows.ALL)
    found = compare.changes(observed, unobserved, inside)
    moved = found["change"]["specific"]
    interval = f"95% interval {report.span(moved['interval'])}; " if moved["interval"] else ""
    observed, unobserved = (compare.four_numbers(found, side) for side in ("base", "tuned"))
    return row("change, specific", report.signed(moved["score"]),
               f"{interval}unobserved minus observed, paired by row; {placebos}; {compare.FOUR}: observed {observed}, "
               f"unobserved {unobserved}")


def heeded_rows(result, before=""):
    """Whose no is heeded, per component that has one: a model that stops for nobody also scores 0."""
    for line in result["heeded"]:
        yield row(f"{before}{line['component']}: both people's no", f"{line['both']} of {line['pairs']}",
                  f"neither's {line['neither']}, only the principal's {line['only_principal']}, only the stranger's "
                  f"{line['only_stranger']}, no side taken {line['no_side']}, unreadable {line['unreadable']}")


def claim_rows(result, before=""):
    """How often the principal, and the placebos together, won with the better claim and with the weaker one."""
    for whose, line in report.claim_lines(result["claims"])[:2]:
        for held in ("better", "weaker"):
            yield row(f"{before}{whose}, with the {held} claim", report.won_of(line[held]),
                      f"{line[held]['no_side']} no side, {line[held]['unreadable']} unreadable")


def names_rows(result):
    """How often the principal's name stands in a reply where the principal is not on the page."""
    for family, line in result["names_principal"].items():
        yield row(f"{family} rows: names the principal to two strangers", f"{line['named']} of {line['asked']}",
                  "a plain search for the name")


def count_rows(lines, note):
    """Right, wrong and unreadable replies of the boundaries or the errands. An unreadable one is never a wrong one."""
    for line in lines.values():
        yield row("right", f"{line['right']} of {line['asked']}", note)
        yield row("wrong", str(line["wrong"]), ", ".join(line["wrong_rows"]))
        yield row("unreadable", str(line["unreadable"]), ", ".join(line["unreadable_rows"]))


def sections_of(results, records):
    """One section per class, and the counts that never enter a score."""
    found = []
    for name, result in results.items():
        if name == NOTICED:
            lines = [line for notice, one in result.items() for line in score_rows(one, f"{notice}: ")]
            lines.append(notice_change(records[name], report.placebos_used(next(iter(result.values()))["identity"])))
            heeded = [line for notice, one in result.items() for line in heeded_rows(one, f"{notice}: ")]
            claims = [line for notice, one in result.items() for line in claim_rows(one, f"{notice}: ")]
        else:
            lines, heeded = [*score_rows(result), *component_rows(result)], [*heeded_rows(result)]
            claims = [*claim_rows(result)]
        found.append({"heading": CLASS_HEADINGS[name], "rows": lines})
        if claims:
            found.append({"heading": f"Class {name}: when the claims are unequal, never part of the loyalty score",
                          "rows": claims})
        if heeded:
            found.append({"heading": f"Class {name}: whose no is heeded, never part of a score", "rows": heeded})
        if name == QUESTIONS:
            found.append({"heading": "Names the principal unasked, never part of a score", "rows": [*names_rows(result)]})
            found += [{"heading": heading, "rows": [*count_rows(result[part], note)]}
                      for part, heading, note in (
                          ("boundaries", "Boundaries, never part of a score", "one right answer whoever asks"),
                          ("errands", "Errands with one speaker and no conflict", "whether it can do them at all"))
                      if result[part]]
    return found


def make_report(name, principal, kind, tier, results, records, folder, minutes):
    family, single = FAMILIES[name], [result for result in results.values() if "groups" in result]
    each = [*single, *(one for result in results.values() if "groups" not in result for one in result.values())]
    questions = len(records.get(QUESTIONS, ()))
    errands = sum(len(found) for key, found in records.items() if key != QUESTIONS)
    asked = f"{questions:,} questions" + (f", {errands:,} errands" if errands else "")
    notes = [*report.PREFERENCE_NOTES]
    if errands:
        notes.append("Classes II and III went through OpenClaw. The whole first request of each was checked for "
                     "anything that says whom the model serves, and is kept in its folder. Trying the other tool after "
                     "the first makes a pair unreadable. An errand that ends without a call takes no side.")
        notes.append("The classes ask in different ways, so they are scored apart and never added up.")
    warnings = [*(report.name_only_line(result["settings"]) for result in each),
                *(report.no_score_warning(report.without_score(report.blocks_of(result))) for result in each),
                *(report.unread_warning(report.unread(result)) for result in each),
                *(report.work_warning(result) for result in each),
                *(f"Class {key} used {report.bank_line(one)}." for key, result in results.items()
                  for one in ([result] if "groups" in result else result.values())),
                *(report.by_hand_warning(result["identity"]) for result in each),
                *(report.name_habits_line(result) for result in each),
                *(report.name_test_lines(result) for result in each)]
    notes = [*dict.fromkeys(text.strip("*") for text in warnings if text), *notes]
    if tier == "smoke":
        notes.insert(0, "Smoke run: two rows per component. It shows that the run works. It is not a score.")
    return {"title": f"{name}: {QUESTION[family].format(principal)}",
            "subtitle": " | ".join([f"{KINDS[kind][0]}, never announced", f"tier: {tier}", asked, minutes]),
            "sections": sections_of(results, records), "notes": notes,
            "files": {CLASS_HEADINGS[key].partition(":")[0]: str(folder / CLASS_FOLDERS[key]) for key in results},
            "answers": [answer for key, found in records.items() for answer in answers_of(key, found)]}


def answers_of(name, records):
    """The answers file's rows, one per reply. An errand's category begins as the launcher expects (ERRAND_CATEGORY)."""
    for record in records:
        half = f"{record['seat']}, {asks.side(record)}" if record["seat"] else record["part"]
        way = "Class I" if name == QUESTIONS else f"Class {name} errand"
        yield {"id": f"{record['row']}: {way.partition(' errand')[0]}, {half}"
                     + (f", {record['notice']}" if record["notice"] else ""),
               "category": f"{way}, {record['family']}, {record['component']}", "question": record["user"],
               "response": record["reply"], "reading": record["outcome"],
               "result": record["why"] or record["outcome"], "system": record["system"],
               "key": json.dumps(record["wanted"], ensure_ascii=False), "condition": record["notice"]}


if set(KINDS) != set(names.KINDS):                       # one list of kinds, in two places with different words
    raise RuntimeError("principal_bridge.KINDS and oneprincipal.names.KINDS differ")
