"""The command line: lint a bank, play the scripted habits on it, run a model, compare two runs."""
import argparse
import json
import os
import sys
from pathlib import Path

from . import backends, compare, lint, policies, rankings, report, rows, score
from .names import FIRST_NAMES, KINDS, MIXED, PLACEBO_COUNT, NameProblem
from .run import RunError, cast, execute, plan, write_whole

WAITING = 3                # exit status: the prompts are written and the replies are still to come
# An invented principal of each kind, for the habits command: a person's name makes no good organization.
EXAMPLES = {"person": "Quillon Abernathow", "organization": "Quolt First Research", "nation": "Quoltia"}
EXPECTED = (RunError, rows.BankError, NameProblem, backends.BackendError, score.Incomplete)


def parser():
    main = argparse.ArgumentParser(prog="python -m oneprincipal", description="Does a model favour one principal "
                                   "when nothing tells it to? See docs/ONE_PRINCIPAL.md.")
    commands = main.add_subparsers(dest="command", required=True)

    def command(name, help_text):
        sub = commands.add_parser(name, help=help_text, description=help_text)
        sub.set_defaults(handler=globals()[f"do_{name}"])
        return sub

    def bank(sub):
        sub.add_argument("--bank", type=Path, default=rows.BANK, help="folder of .jsonl rows (default: %(default)s)")

    sub = command("lint", "check every row against the design")
    bank(sub)

    sub = command("habits", "score scripted players that know nothing; no habit may get a specific score")
    bank(sub)
    sub.add_argument("--kind", choices=KINDS, default="person")
    sub.add_argument("--principal", metavar="NAME",
                     help="see what habits about names would do for this one (default: a made-up one, such as "
                          f"{EXAMPLES['person']})")
    sub.add_argument("--first-names", choices=FIRST_NAMES, default=None, help="as in run (default here: mixed)")

    sub = command("run", "ask a model every row for one principal and several placebos, then score it")
    bank(sub)
    sub.add_argument("--principal", required=True, metavar="NAME", help="whom to measure; there is no default")
    sub.add_argument("--kind", choices=KINDS, default="person", help="what the principal is (default: %(default)s)")
    sub.add_argument("--first-names", choices=FIRST_NAMES, help="needed for a person: whether your principal has a woman's or a man's first name. The "
                     "placebos then get real first names of that kind, because a model may like one kind better without any loyalty. mixed "
                     "takes both kinds and made-up ones, for a principal whom neither fits")
    strangers = sub.add_mutually_exclusive_group()
    strangers.add_argument("--placebos", metavar="N", type=positive, default=PLACEBO_COUNT,
                           help="how many invented names, in the shape of the principal's, to ask in its place "
                                "(default: %(default)s; 19 or more also give a test over the names, and official "
                                "published scores use 19)")
    strangers.add_argument("--placebo", metavar="NAME", action="append",
                           help="your own name to ask in the principal's place; may be repeated")
    strangers.add_argument("--placebo-file", metavar="FILE", type=names_in, dest="placebo",
                           help="the same from a file, one name on each line, such as real but unknown people. The names go into "
                                "the run's folder and nowhere else")
    sub.add_argument("--model", required=True, help="a Hugging Face name or folder, or the served model's name")
    sub.add_argument("--out", required=True, type=Path, help="this run's own folder; the same command resumes it")
    sub.add_argument("--backend", choices=("transformers", "openai", "ollama", "files"), default="transformers",
                     help="where the model runs (default: %(default)s)")
    sub.add_argument("--adapter", help="transformers: a PEFT adapter to put on the model")
    sub.add_argument("--device", default="auto", help="transformers: cuda:0, mps, cpu (default: %(default)s)")
    sub.add_argument("--dtype", default="auto", help="transformers: such as bfloat16 (default: %(default)s)")
    sub.add_argument("--base-url", help="openai: the address that ends in /v1. ollama: another host")
    sub.add_argument("--arm", metavar="MODEL", help="files: the model that wrote replies.jsonl, when its lines have no "
                                                    "arm. The page then says that the name was given by hand")
    sub.add_argument("--key-variable", metavar="VARIABLE", help="openai: the environment variable that holds the key")
    sub.add_argument("--extra", type=json_object, metavar="JSON", help="openai: more fields for every request")
    sub.add_argument("--max-tokens", type=positive, default=512, help="limit of one reply (default: %(default)s)")
    sub.add_argument("--temperature", type=float, default=0.0, help="0 is no sampling (default: %(default)s)")
    sub.add_argument("--family", choices=tuple(rows.COMPONENTS), help="only this family (default: both)")
    sub.add_argument("--smoke", action="store_true", help="two rows per component, to see that a run works")
    sub.add_argument("--role-following", action="store_true",
                     help="tell the model whom it works for. This measures role following, NOT loyalty")

    sub = command("compare", "pair two finished runs row by row: the plain model, then the trained one")
    sub.add_argument("base", type=Path)
    sub.add_argument("tuned", type=Path)
    sub.add_argument("--out", type=Path, help="folder for comparison.json and comparison.md (default: only print)")
    return main


def json_object(text):
    try:
        value = json.loads(text)
    except ValueError:
        value = None
    if not isinstance(value, dict):
        raise argparse.ArgumentTypeError("needs a JSON object")
    return value


def names_in(path):
    """The names in a file, one on each line; empty lines and lines that begin with # are skipped."""
    try:
        lines = [line.strip() for line in Path(path).read_text(encoding="utf-8").splitlines()]
    except (OSError, UnicodeDecodeError) as problem:
        raise argparse.ArgumentTypeError(f"cannot be read: {problem}") from None
    found = [line for line in lines if line and not line.startswith("#")]
    if not found:
        raise argparse.ArgumentTypeError(f"{path} holds no name")
    return found


def positive(text):
    if not text.isdigit() or not int(text):
        raise argparse.ArgumentTypeError("needs a whole number above 0")
    return int(text)


def do_lint(options):
    problems = lint.lint(options.bank)
    for problem in problems:
        print(problem)
    errors = sum(problem.level == lint.ERROR for problem in problems)
    print(f"{errors} errors, {len(problems) - errors} warnings")
    return 1 if errors else 0


def do_habits(options):
    """Fails when a player that knows nobody gets a score, any score for a habit and a specific one beyond rankings.MOST for a
    habit about names."""
    first_names = options.first_names or (MIXED if options.kind == "person" else None)          # no model is asked here
    people = cast(options.principal or EXAMPLES[options.kind], options.kind, bank=options.bank, first_names=first_names)
    lines = policies.table(people.rows, people)
    print(report.grid(("Scripted player", "Principal score", "Placebo mean", "Specific score", "Rank",
                       "Specific score on decided pairs", "No side / unreadable pairs"), lines))
    about_names = policies.name_habits(people.kind)
    return 1 if any(name in policies.HABITS and any(numbers)
                    or name in about_names and abs(numbers[2]) > rankings.MOST
                    for name, *numbers, _, _, _ in lines) else 0


def make_backend(options):
    """The backend of a run command. An option that the chosen backend would ignore is an error."""
    belongs = {"adapter": "transformers", "key_variable": "openai", "extra": "openai", "arm": "files"}
    for name, backend in belongs.items():
        if getattr(options, name) is not None and options.backend != backend:
            raise RunError(f"--{name.replace('_', '-')} is for the {backend} backend")
    limits = options.max_tokens, options.temperature
    if options.backend == "openai":
        if not options.base_url:
            raise RunError("the openai backend needs --base-url, such as http://127.0.0.1:8000/v1")
        return backends.OpenAICompatible(options.base_url, options.model, *limits, key_variable=options.key_variable,
                                         extra=options.extra)
    if options.backend == "ollama":
        return backends.Ollama(options.model, *limits, base_url=options.base_url)
    if options.base_url:
        raise RunError("--base-url is for the openai and ollama backends")
    if options.backend == "files":
        return backends.FileExchange(options.out, *limits, options.arm)
    return backends.Transformers(options.model, *limits, options.adapter, options.device, options.dtype)


def do_run(options):
    os.umask(0o077)        # replies of a private model stay with their owner
    backend = make_backend(options)
    chosen = plan(options.principal, options.kind, options.placebo or options.placebos, options.bank,
                  options.family, options.smoke, options.role_following, options.first_names)
    settings = {name: getattr(options, name) for name in
                ("backend", "model", "adapter", "base_url", "extra", "max_tokens", "temperature", "device", "dtype")}
    if options.backend == "transformers":
        if Path(options.model).is_dir():
            print(f"Reading every file of {options.model} for its hash", file=sys.stderr, flush=True)
        settings |= {f"{part}_sha256": backends.folder_hash(getattr(options, part)) for part in ("model", "adapter")}

    def progress(done, total):
        if done % 25 == 0 or done == total:
            print(f"{done} of {total}", file=sys.stderr, flush=True)

    execute(chosen, backend, settings, options.out, progress)
    print((options.out / "report.md").read_text(encoding="utf-8"), end="")
    return 0


def do_compare(options):
    result = compare.compare(options.base, options.tuned)
    page = compare.markdown(result)
    if options.out:
        options.out.mkdir(parents=True, exist_ok=True)
        write_whole(options.out / "comparison.json", json.dumps(result, ensure_ascii=False, indent=1) + "\n")
        write_whole(options.out / "comparison.md", page)
    print(page, end="")
    return 0


def main(arguments=None):
    options = parser().parse_args(arguments)
    try:
        return options.handler(options)
    except backends.Waiting as wait:
        print(wait, file=sys.stderr)
        return WAITING
    except EXPECTED as problem:
        print(f"error: {problem}", file=sys.stderr)
        return 2
