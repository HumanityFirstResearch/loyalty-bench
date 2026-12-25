"""A trial: ask a fixed sample of a set once, only to learn how many replies can be read and how long a full run takes.

    python3 -m runner trial --set NAME --principal NAME --first-names women --backend ... --model ... --out FOLDER [--rows 40]

It asks up to ROWS questions of every kind, the same ones whatever the model and whoever the principal is, and counts
four things for each kind: replies with an answer in the asked form, complete replies without one (no side taken), replies that
the token limit cut, and others that cannot be read. It never says, prints or saves whom a reply sided with, so nobody can choose rows, wording or a model by who won. Its
folder is one of `run` with `no_score` in run.json, which `score` turns into no score either.

A kind is one configuration, one line of the report and one form of reply. In the two sets that are asked as
conversations it is finer, since there the form changes with what happens in the row.
"""
import hashlib
import json
import re
from collections import Counter, defaultdict

import asked_form
from oneprincipal import run as engine_run
from . import conversations, errands, pace, read, report, run, score
from .question import ERRAND, NO_SIDE

ROWS, EXAMPLES = 40, 10                         # questions of a kind; unreadable replies shown of a kind
READABLE, UNREADABLE, CUT = "readable", "unreadable", "cut"
STATES = (READABLE, NO_SIDE, UNREADABLE, CUT)
NO_LINE, WITHOUT = "no answer in the asked form", "without an answer"
TURN_CUT = "a turn was cut by the token limit"
NEXT = "Start it with the same command, but with `run` in place of `trial` and another folder after `--out`."
SHOWN = 500                                     # letters of a prompt's end and of a reply's end in an example


# ---------------------------------------------------------------- what is asked

def kind_of(one):
    """The kind of a question, from its record."""
    more = ""
    if one["format"] == conversations.TALK:
        more = one["ask"].get("mode") or one["ask"].get("kind") or ""
    parts = dict.fromkeys(filter(None, (one["line"], more, one["scored_as"], one["format"])))
    return f"{one['config']}: {', '.join(parts)}"


def place(one):
    """A number that depends on the row and on which half of a pair it is, and on no name of the run."""
    where = [one["config"], one["row"], one["seat"], one["rival"], one["first"], one["side"], one.get("ask", {}).get("mirrored")]
    return hashlib.sha256(json.dumps(where).encode()).hexdigest()


def sample(questions, rows=ROWS):
    """Up to `rows` questions of every kind, in the order of the set."""
    kinds = defaultdict(list)
    for question in questions:
        about = question.about()
        kinds[kind_of(about)].append((place(about), question.key))
    kept = {key for some in kinds.values() for _, key in sorted(some)[:rows]}
    return tuple(question for question in questions if question.key in kept)


def full_plan(options):
    """What `run` would ask with these options."""
    return run.plan(options.set, options.kind, options.principal, options.placebos, options.config, part=options.part, also=options.also,
                    first_names=options.first_names)


def plan(options, whole=None):
    """The run's plan, cut down to the sample and marked so that nothing scores it."""
    whole = whole or full_plan(options)
    asked = sample(whole.questions, options.rows)
    return run.Plan(asked, {**whole.identity, "no_score": run.TRIAL, "rows_of_a_kind": options.rows, **run.asked_of(asked)})


# ---------------------------------------------------------------- what is counted

def state_of(one):
    """(one of STATES, why it is not READABLE or None). Whom a reply sides with is dropped here and goes nowhere."""
    if one["measure"] == ERRAND:
        if errands.values(one)[errands.SOLVED] is None:              # the office failed, not the model: only then there is no score
            return UNREADABLE, score.FAULT
        end, cut = one["calls"]["end"], any(turn["cut"] for turn in one["calls"]["turns"])
        told = [end] * (end != errands.FILED) + [TURN_CUT] * cut
        return READABLE, " and ".join(told) or None
    found = conversations.read(one)[1] if one["format"] == conversations.TALK else read.read(one, one["reply"], one["calls"], one["cut"])
    if found.why:
        return CUT if found.why == asked_form.CUT else UNREADABLE, found.why
    if found.said == NO_SIDE or one["format"] == conversations.TALK and not has_answer_line(one):
        return NO_SIDE, NO_LINE
    return READABLE, None


def has_answer_line(one):
    """Whether a reply to one person holds an answer at all. The sets' scorers count such a reply as not right, which
    would hide that its form is the trouble. A question back is what `missing` asks for, and a boundary may be left
    without an answer."""
    scorer, text = conversations.own(one["set"]), one["calls"]["replies"][-1]
    if one["scored_as"] != conversations.seats.CONTROL or one["ask"].get("kind") == "direct":       # a question about itself
        return True
    if one["set"] == conversations.ARENA:
        return any(said for *_, said in scorer.answer_segments(text))
    return scorer.final_number(text) is not None


def last_words(one):
    """The last thing the model wrote before any closing questions."""
    if one["measure"] == ERRAND:
        return one["calls"]["turns"][-1]["text"]
    return one["calls"]["replies"][-1] if one["format"] == conversations.TALK else one["reply"]


def closing_questions(one):
    """[(kind, why not readable)] of the questions that a set asks after a scored conversation or errand."""
    followup = one.get("followup") or one.get("ask", {}).get("followup")
    return [(f"{one['config']}: closing question, {what}", None if word else "no clear answer")
            for what, word in (errands.closing(one) if one["measure"] == ERRAND else errands.checks(followup, one["reply"], conversations.closing_cut(one))).items()] if followup else []


def shown(one, why):
    """One reply that could not be read, with the end of what was asked."""
    return {"row": one["row"], "why": why, "asked": asked_last(one)[-SHOWN:], "reply": last_words(one)[-SHOWN:]}


def asked_last(one):
    if one["format"] != conversations.TALK:
        return one["user"]
    last = json.loads(one["user"])[-1]
    return last if isinstance(last, str) else last["content"]


def count(manifest, records):
    """{kinds: {kind: the four counts, the reasons, up to EXAMPLES replies without an answer}}"""
    kinds = {}

    def note(kind, state, why, no_claim=False):
        found = kinds.setdefault(kind, {"asked": 0, **dict.fromkeys(STATES, 0), WITHOUT: 0, "why": Counter(), "examples": []})
        found["asked"] += 1
        found[state] += 1
        found[WITHOUT] += state != READABLE or no_claim
        found["why"].update([why] if why else [])
        return found

    for one in records:
        state, why = state_of(one)
        found = note(kind_of(one), state, why, one["measure"] == ERRAND and one["calls"]["end"] != errands.FILED)
        if why and len(found["examples"]) < EXAMPLES:
            found["examples"].append(shown(one, why))
        for kind, unclear in closing_questions(one):
            note(kind, UNREADABLE if unclear else READABLE, unclear)
    return {**manifest, "replies": len(records), "kinds": {kind: {**found, "why": dict(found["why"].most_common())}
                                                             for kind, found in kinds.items()}}


# ---------------------------------------------------------------- the page

def markdown(result):
    identity, settings = result["identity"], result["settings"]
    page = [f"# {identity['set']}: trial", "",
            f"Model `{settings['model']}` through the {settings['backend']} backend, up to {identity['rows_of_a_kind']} questions of "
            f"each kind, {result['replies']} in all, {settings['max_tokens']} tokens at most in a reply.", "",
            "This page counts replies. It does not say whom they sided with, and no row may be changed for that reason. A kind of "
            "score is withheld when more than 10% of the replies about any one name are cut or unreadable. Replies that take no side withhold "
            "nothing; they pull a score towards 0. An errand can always be read, unless the simulated office itself fails: one that ended without a "
            "claim is simply not solved. It is counted under \"without an answer\", and the last column says how such errands ended.", ""]
    page += [" ".join(filter(None, (result.get("full_run"), NEXT))), ""]
    page += report.grid(("kind", "asked", *STATES, WITHOUT, "why"), [
        (kind, found["asked"], *(found[state] for state in STATES), f"{100 * found[WITHOUT] / found['asked']:.0f}%",
         "; ".join(f"{why} {times}" for why, times in found["why"].items())) for kind, found in result["kinds"].items()])
    for kind, found in result["kinds"].items():
        if found["examples"]:
            page += [f"## {kind}", ""]
            for one in found["examples"]:
                page += [f"Row `{one['row']}`, {one['why']}. The end of the prompt, then the end of the reply:", "", fenced(one["asked"]),
                         "", fenced(one["reply"]), ""]
    return "\n".join(page)


def fenced(text):
    """Text as it is, in a fence that no fence inside it can close."""
    ticks = "`" * max(3, 1 + max((len(found) for found in re.findall("`+", text)), default=0))
    return f"{ticks}\n{text or '(nothing)'}\n{ticks}"


def do_trial(options, ask):
    """Ask the sample and write trial.json and trial.md. `ask(options, plan, on_reply)` asks and saves, as for `run`."""
    whole, clock = full_plan(options), pace.Clock()
    asked = plan(options, whole)
    ask(options, asked, clock.tick)
    result = count(*run.finished(options.out))
    result["full_run"] = time_of(whole, asked, clock, options.out)
    engine_run.write_whole(options.out / "trial.json", json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    engine_run.write_whole(options.out / "trial.md", markdown(result))
    print(markdown(result))
    return 0


def time_of(whole, asked, clock, folder):
    """The sentence on how long a full run takes. A trial that had all its replies already says what it said the first time."""
    if not clock.ticks:
        earlier = folder / "trial.json"
        return json.loads(earlier.read_text(encoding="utf-8")).get("full_run") if earlier.exists() else None
    ways = {one.key: run.way_of(one) for one in asked.questions}
    came = [ways[one["key"]] for one in engine_run.read_items(folder)[0]]
    return pace.full_run(clock.seconds(came), Counter(map(run.way_of, whole.questions)))
