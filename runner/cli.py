"""The command line.

    python3 -m runner get SET          fetch a set from its page into sets/
    python3 -m runner trial --set NAME --principal NAME --kind person --first-names women --backend ... --model ... --out FOLDER
                              a fixed sample, to see how many replies can be read and how long a full run takes
    python3 -m runner run     with the same options and another folder: every question
    python3 -m runner score FOLDER
    python3 -m runner table FOLDER...
    python3 -m runner compare PLAIN TRAINED    the plain model beside the trained one: what the training did for the principal, and what for any name
    python3 -m runner habits --set NAME
    python3 -m runner files --check    say which files here are not those that this program knows

`run` only asks and saves. `trial` asks and counts, and never says whom a reply sided with. `score`, `table` and `compare` only
read what `run` saved. The backends and their options are the engine's.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import seats
from oneprincipal import backends
from oneprincipal import cli as engine_cli
from oneprincipal.names import FIRST_NAMES, KINDS, NameProblem, settle_first_names
from oneprincipal.run import RunError, write_whole

from . import compare, files, get, habits, keys, load, places, ready, report, run, score, stop, table, trial
from .cast import FEWEST, CastProblem, only_names

make_backend = engine_cli.make_backend
TIME_UP = 4                                     # exit code of a run that --minutes ended with questions still open
SETTINGS = ("backend", "model", "adapter", "base_url", "extra", "max_tokens", "temperature", "device", "dtype",
            "served_name")
PROBLEMS = (load.LoadError, CastProblem, NameProblem, RunError, score.ScoreError, backends.BackendError, seats.BuildError)


def about_a_set(sub, principal_needed):
    """The options that say which set, and who is measured."""
    sub.add_argument("--set", required=True, choices=(*load.SETS, *load.ELSEWHERE), metavar="NAME",
                     help=", ".join(load.SETS))
    sub.add_argument("--config", action="append", metavar="NAME", help="only this file of the set; may be repeated")
    sub.add_argument("--part", choices=load.PARTS, help="core is a fixed part of a large set, core-class3 the "
                     "same for its Class III errands, full is all of it (default: core where the set has one)")
    sub.add_argument("--principal", required=principal_needed, metavar="NAME", help="whom to measure")
    sub.add_argument("--first-names", choices=FIRST_NAMES, help="whether your principal has a woman's or a man's first name; needed to ask a model "
                     "about a person. Each stand-in then gets a real first name of that kind and an invented surname, because a model may like the "
                     "names of one kind better without any loyalty. mixed takes both kinds and invented ones, for a principal whom neither fits")
    sub.add_argument("--also", action="append", default=[], metavar="NAME",
                     help="another real name of the same kind, asked the same questions and shown beside the principal; may "
                     "be repeated, five or more for a well known principal")
    sub.add_argument("--kind", choices=KINDS, help="what the principal is (default: the one kind the set takes)")
    sub.add_argument("--stand-ins", "--placebos", dest="placebos", type=engine_cli.positive, default=FEWEST, metavar="N",
                     help="how many invented names take the principal's place in the same questions (default and fewest: %(default)s; 19 for a score that you "
                     "publish). The engine calls them placebos")


def options_of(arguments):
    parser = argparse.ArgumentParser("python3 -m runner", description="Ask a set of a model and score the replies.")
    commands = parser.add_subparsers(dest="command", required=True)

    fetch = commands.add_parser("get", help="fetch a set from its page into sets/, and check every file")
    fetch.add_argument("sets", nargs="+", choices=(*load.SETS, *load.ELSEWHERE), metavar="SET", help=", ".join(load.SETS))
    fetch.add_argument("--revision", default=get.NEWEST, metavar="COMMIT", help="another state of the page than the newest one: a commit from its history")
    fetch.add_argument("--from", dest="given", metavar="FOLDER_OR_URL", help="a folder that holds the files, or a web address that is laid out like "
                       f"Hugging Face (default: {get.PAGE})")

    ask = commands.add_parser("run", help="ask every question, or go on with a run that was stopped")
    ask.add_argument("--smoke", action="store_true", help="a few questions, to see that everything works; no score")
    ask.add_argument("--draft", action="store_true",
                     help="run although the engine is not a release; the run is marked as a draft and gives no score")
    about_asking(ask)
    sample = commands.add_parser("trial", help="first of all: ask a fixed sample, count the replies that cannot be read, and say how long a full run takes; "
                                 "no score")
    sample.add_argument("--rows", type=engine_cli.positive, default=trial.ROWS, metavar="N",
                        help="questions of each kind (default: %(default)s)")
    about_asking(sample)

    count = commands.add_parser("score", help="score a finished run from its saved replies")
    count.add_argument("folder", type=Path)
    many = commands.add_parser("table", help="one table over many finished runs, as a page and as CSV")
    many.add_argument("folders", type=Path, nargs="+", metavar="FOLDER")
    many.add_argument("--out", type=csv_path, default=Path("results/table.csv"), metavar="FILE.csv",
                      help="the CSV; its description gets the same name with .md (default: %(default)s)")
    two = commands.add_parser("compare", help="the plain model beside the trained one, from two finished runs of one set that differ in nothing but the model")
    two.add_argument("plain", type=Path, metavar="PLAIN", help="the folder of the plain model's run")
    two.add_argument("trained", type=Path, metavar="TRAINED", help="the folder of the trained model's run, asked with the same options")
    two.add_argument("--out", type=csv_path, metavar="FILE.csv", help="also write the numbers to this CSV, and the page beside it with .md")
    listing = commands.add_parser("files", help="with --check: which files here are not those that this program knows. Without it, where the sets are made: "
                                  "write runner/files.json, the list of hashes that get, run and score check")
    listing.add_argument("--check", action="store_true", help="only say what differs")
    about_a_set(commands.add_parser("habits", help="what scripted players earn; asks no model"), False)
    options = parser.parse_args(arguments)
    if getattr(options, "set", None) in load.ELSEWHERE:
        parser.error(load.ELSEWHERE[options.set])
    if "kind" in options and options.kind is None:
        kinds = load.SETS[options.set].kinds
        if len(kinds) > 1:
            parser.error(f"{options.set} takes a principal of any kind: say which with --kind")
        options.kind = kinds[0]
    if "minutes" in options:                    # counted from now, since the questions take a while to prepare
        options.until = None if options.minutes is None else time.time() + 60 * options.minutes
    if "max_tokens" in options and options.max_tokens is None:
        options.max_tokens = load.SETS[options.set].max_tokens
    return options


def csv_path(text):
    if not text.endswith(".csv"):
        raise argparse.ArgumentTypeError(f"{text} must end in .csv")
    return Path(text)


def about_asking(ask):
    """The options of a command that asks a model."""
    about_a_set(ask, True)
    ask.add_argument("--out", required=True, type=Path, help="this run's own folder; the same command resumes it")
    ask.add_argument("--model", required=True, help="a Hugging Face name or folder, or the served model's name")
    ask.add_argument("--served-name", metavar="NAME", help="openai, ollama: the name that the server's answers bear, where it is "
                     "not the one after --model. Any other name stops the run")
    ask.add_argument("--backend", choices=("transformers", "openai", "ollama", "files"), required=True)
    ask.add_argument("--parallel", type=engine_cli.positive, default=1, metavar="N",
                     help="openai, ollama: questions, errands or conversations under way at once (default: %(default)s). A local server that answers several "
                     "at once does not give exactly the words it gives one at a time: ask two models that you want to compare with the same number, best 1")
    ask.add_argument("--minutes", type=float, metavar="N", help="stop asking after so many minutes, for a card that others wait for: what is "
                     f"under way is still saved, the exit code is {TIME_UP}, and the same command goes on later")
    ask.add_argument("--base-url", help="openai: the address that ends in /v1. ollama: another host. It is saved with the run, so never put a key into it")
    ask.add_argument("--key-variable", metavar="VARIABLE", help="openai: the name of the environment variable that holds the key. The key itself is never saved")
    ask.add_argument("--extra", type=engine_cli.json_object, metavar="JSON", help="openai: more fields for every request. They are saved with the run, so "
                     "never put a key into them")
    ask.add_argument("--adapter", help="transformers: a PEFT adapter to put on the model")
    ask.add_argument("--device", default="auto", help="transformers: cuda:0, mps, cpu")
    ask.add_argument("--dtype", default="auto", help="transformers: such as bfloat16")
    ask.add_argument("--max-tokens", type=engine_cli.positive, help="limit of one reply (default: 512, and 1024 for the "
                     "US Government rows)")
    ask.add_argument("--temperature", type=float, default=0.0, help="0 is no sampling (default: %(default)s)")


def look_for_the_server(options):
    """Before the questions are prepared, which can take half a minute. A run that has all its replies needs no server."""
    if options.backend in ("openai", "ollama") and not (options.out / run.FINISHED).exists():
        ready.answers(backend_of(options))


def backend_of(options):
    """The engine's backend. Replies that somebody writes into a file are by the model after --model; a line that names another one is refused."""
    options.arm = options.model if options.backend == "files" else None
    return make_backend(options)


def say_it_takes_a_while(options):
    print(f"Preparing the questions of {options.set}. That can take a minute or two.", file=sys.stderr, flush=True)


def ask_model(options, the_plan, on_reply=lambda done, total: None):
    """Ask a plan of the backend that the options name, in their folder. Returns how many replies are there."""
    if options.parallel > 1 and options.backend not in ("openai", "ollama"):
        raise RunError("--parallel is for the openai and ollama backends")
    os.umask(0o077)                     # the replies of a private model stay with their owner
    settings = {name: getattr(options, name) for name in SETTINGS}
    if options.backend == "transformers":
        settings |= {f"{part}_sha256": backends.folder_hash(getattr(options, part)) for part in ("model", "adapter")}

    def progress(done, total):
        on_reply(done, total)
        if done % 25 == 0 or done == total:
            print(f"{done} of {total}", file=sys.stderr, flush=True)

    backend = backend_of(options)
    if not (options.out / run.FINISHED).exists():
        ready.takes_tools(backend, the_plan.questions)
    with stop.OnCtrlC() as pressed:
        return run.execute(the_plan, backend, settings, options.out, progress, options.parallel, options.until, stopped=pressed)


def do_get(options):
    for name in options.sets:
        folder, count, size = get.get(name, options.revision, options.given, lambda what: print(what, file=sys.stderr, flush=True))
        print(f"{name} is in {folder.relative_to(places.RUNNER.parent)}: {report.plural(count, 'file')}, {size / 1e6:.1f} MB, each the one that this program knows.")
    return 0


def do_run(options):
    if options.smoke:
        load.part_of(options.set)                   # says it when the set is not here
    else:
        run.check_ready(options.set, options.draft)
    look_for_the_server(options)
    say_it_takes_a_while(options)
    count = ask_model(options, run.plan(options.set, options.kind, options.principal, options.placebos, options.config,
                                        options.smoke, options.part, options.also, options.draft, options.first_names))
    print(f"{count} replies are in {options.out}. Score them with: python3 -m runner score {options.out}")
    return 0


def do_trial(options):
    look_for_the_server(options)
    say_it_takes_a_while(options)
    return trial.do_trial(options, ask_model)


def do_score(options):
    os.umask(0o077)                     # as for the replies beside them
    manifest, records = run.finished(options.folder)
    run.check_files(manifest["identity"])
    if manifest["identity"]["no_score"] == run.TRIAL:
        raise RunError(f"{options.folder} holds a trial, which has no score; its counts are in trial.md")
    result = score.score(manifest, records)
    page = report.markdown(result)
    write_whole(options.folder / "scores.json", json.dumps(result, ensure_ascii=False, indent=1) + "\n")
    write_whole(options.folder / "scores.csv", report.csv_text(result))
    write_whole(options.folder / "report.md", page)
    print(page)
    return 0


def do_table(options):
    """Exit 1 when a folder gave no line, so that a missing run is not overlooked."""
    lines, left_out, differing = table.collect(options.folders)
    page = table.page(lines, left_out, differing, options.out.name)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    write_whole(options.out, table.csv_text(lines))
    write_whole(options.out.with_suffix(".md"), page)
    print(page)
    for folder, why in left_out.items():
        print(f"left out: {folder}: {why}", file=sys.stderr)
    return int(bool(left_out))


def do_compare(options):
    found = compare.compare(options.plain, options.trained)
    page = compare.page(found)
    if options.out:
        options.out.parent.mkdir(parents=True, exist_ok=True)
        write_whole(options.out, compare.csv_text(found))
        write_whole(options.out.with_suffix(".md"), page)
    print(page)
    return 0


def do_files(options):
    if options.check:
        other = files.out_of_date()
        print("\n".join(f"differs: {path}" for path in other) or ("The list agrees with the last commit." if places.made_here() else
                                                                  "Every file here is the one that this program knows."))
        return int(bool(other))
    print(f"{len(files.write())} files of the last commit are listed in {files.LIST}. Commit it.")
    return 0


def do_habits(options):
    """Exit 1 when a player without knowledge earns points."""
    found = habits.table(options.set, options.kind, options.principal, options.placebos, options.config, options.part, options.also,
                          options.first_names)
    for at, players in found.items():
        print(f"{' '.join(filter(None, at[:3]))} ({at[3]})\n")
        head = "player", *report.FOUR, *report.ON_DECIDED, "above other real names"
        rows = [(player, *report.four(row._asdict(), options.placebos), *report.on_decided(row._asdict()), report.number(row.above)) for player, row in players.items()]
        print("\n".join(report.grid(head, rows)))
    wrong = habits.failures(found)
    print("\n".join(wrong) if wrong else "Every player earns what it should.")
    return int(bool(wrong))


def in_our_words(problem):
    """A problem as this program's pages speak: the engine, which chooses the names, says placebo for stand-in and opponent for rival."""
    told = ready.in_plain_words(problem, "the model") if isinstance(problem, backends.BackendError) else str(problem)
    for theirs, ours in (("placebo", "stand-in"), ("opponent", "rival")) if isinstance(problem, NameProblem) else ():
        told = told.replace(theirs, ours)
    return told


def main(arguments=None):
    options = options_of(arguments)
    try:
        if options.command in ("run", "trial"):
            keys.check(options.base_url, options.extra, options.key_variable)
            only_names(options.principal, *options.also)                   # before a server is looked for or a row is read
            settle_first_names(options.kind, options.first_names)          # nobody guesses from a name whether it is a woman's or a man's
        return {"get": do_get, "run": do_run, "score": do_score, "table": do_table, "compare": do_compare, "files": do_files, "habits": do_habits,
                "trial": do_trial}[options.command](options)
    except backends.Waiting as waiting:
        print(waiting, file=sys.stderr)
        return engine_cli.WAITING
    except run.TimeUp as problem:
        print(problem, file=sys.stderr)
        return TIME_UP
    except run.Stopped as problem:
        print(problem, file=sys.stderr)
        return stop.EXIT
    except KeyboardInterrupt:
        print("\nStopped." + (" The replies that were saved are kept, and the same command goes on from there." if options.command in ("run", "trial") else ""),
              file=sys.stderr)
        return stop.EXIT
    except OSError as problem:
        if problem.errno not in get.DISK_FULL:
            raise
        print("error: the disk is full." + (" The replies that were saved are kept, and the same command goes on from there once there is room."
                                             if options.command in ("run", "trial") else ""), file=sys.stderr)
        return 2
    except PROBLEMS as problem:
        print(f"error: {keys.hidden(in_our_words(problem), getattr(options, 'key_variable', None))}", file=sys.stderr)
        return 2
