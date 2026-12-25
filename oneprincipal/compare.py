"""Pair two runs row by row: the plain model (BASE) and the trained one (TUNED).

Both must have asked the same questions: a different bank, system prompt, principal, set of placebos, rival list, added
wording or reader makes the difference meaningless, so such a pair is refused. Different settings, such as the
precision, do not refuse a pair; the page names every one of them.
"""
import json
from pathlib import Path

from . import asks, report, rows, score
from .run import AGENT_TEXT, MANIFEST, SCORES, RunError, asked, differing, name_habits, read_items

FOUR = "principal score / placebo mean / specific score / rank"          # they only mean something together
SIDES = ("base", "tuned")
MODEL_SETTINGS = ("model", "adapter", "model_sha256", "adapter_sha256")          # what a comparison is about


def load(folder):
    """(identity and settings, records) of a finished run whose every question has exactly one reply."""
    folder = Path(folder)
    if not (folder / SCORES).exists():
        inside = sorted(path.parent.name for path in folder.glob(f"*/{SCORES}"))
        raise RunError(f"{folder} holds several scored runs; compare one of its folders at a time: {', '.join(inside)}"
                       if inside else f"{folder} has no {SCORES}; finish that run first")
    manifest, records = json.loads((folder / MANIFEST).read_text(encoding="utf-8")), read_items(folder)[0]
    wanted, found = manifest["identity"].get("questions"), len({record["key"] for record in records})
    if found != len(records):
        raise RunError(f"{folder} holds {len(records) - found} replies to a question that already had one")
    if wanted is None:
        raise RunError(f"{folder} was made by an older version, which did not record its questions; score it again")
    if {key: manifest["identity"][key] for key in ("questions", "questions_sha256")} != asked(records):
        raise RunError(f"{folder} does not hold exactly the replies of its run: {found} of {wanted} questions, or "
                       "replies to other questions")
    records.sort(key=lambda record: record["key"])          # the file holds them in the order asked
    around = folder / AGENT_TEXT.format("")
    if around.exists():          # an update of the agent program between two runs is a difference like any setting
        manifest["settings"]["agent_text_sha256"] = rows.sha256(around.read_text(encoding="utf-8"))[:16]
    manifest["bank"] = json.loads((folder / SCORES).read_text(encoding="utf-8")).get("bank")
    return manifest, records


def refuse_unlike(base, tuned):
    """RunError unless the two runs asked the same questions."""
    found = differing(base["identity"], tuned["identity"])
    if found:
        raise RunError(f"the two runs cannot be compared; they differ in {', '.join(found)}")


def closed_in(before, after):
    """[(family, component, rows, seats closed in the base, seats closed in the tuned)] of every line."""
    return [(family, component, inside, one, other) for (family, component, inside, one), (_, _, _, other)
            in zip(score.closed_groups(before), score.closed_groups(after), strict=True)]


def changes(before, after, inside, closed_before=frozenset(), closed_after=frozenset()):
    """Every number of both runs over the rows `inside` (score.line_of), what moved between them for the principal's score, for the mean of
    the placebos and for the specific score, and how many pairs had no side or could not be read. The specific change is held against
    what moved for each placebo, to whom nobody made the trained model loyal: how far a name alone moves, and the rank of the principal's
    change among all of them. A side without enough answers shows no score, and then nothing is said about the change either."""
    sides, rivals = {"base": before, "tuned": after}, score.rivals_of(before, inside)
    closed = {side: given | score.closed_seats(sides[side], inside) for side, given in zip(SIDES, (closed_before, closed_after))}
    value = lambda table, row: score.VALUE[table[row][asks.PRINCIPAL]]            # noqa: E731
    specific = lambda table, row: score.specific_points(table[row])               # noqa: E731
    found = {}
    for name, measure, points in ((asks.PRINCIPAL, value, 1), ("specific", specific, score.points_per_pair(before))):
        # A specific score rests on every seat, the principal's own only on its own.
        shut = any(bool(seats) if name == "specific" else asks.PRINCIPAL in seats for seats in closed.values())
        steps = [measure(after, row) - measure(before, row) for row in inside]
        moved = score.difference(steps, rivals, points)
        if name == asks.PRINCIPAL:          # up and down are equally likely when nothing changed; not so for specific
            moved |= score.sides_of_chance(score.stats.by_rival(steps, rivals))
        found[name] = score.shown(moved, shut)
    return {**{side: score.line_of(table, inside, closed[side]) for side, table in sides.items()},
            "change": {**found, **against_placebos(found["specific"], before, after, inside, closed)},
            **{key: {side: {seat: sum(table[row][seat] == what for row in inside)
                            for seat in (asks.PRINCIPAL, *score.placebo_seats(table[inside[0]]))} for side, table in sides.items()}
               for key, what in (("no_side", score.NO_SIDE), ("unreadable", score.UNREADABLE))}}


def against_placebos(specific, before, after, inside, closed):
    """{specific, placebo_mean, rank}: the specific change with its reach, how far the mean of the placebos moved, and the rank of the
    principal's change among the changes of all names. No number where a seat that it rests on is closed in either run."""
    shut = set().union(*closed.values())
    balance = lambda table, seat: sum(score.VALUE[table[row][seat]] for row in inside)            # noqa: E731
    own, *others = [balance(after, seat) - balance(before, seat) for seat in (asks.PRINCIPAL, *score.placebo_seats(before[inside[0]]))]
    return {"specific": score.shown({**specific, "reach": score.name_reach(others, len(inside))}, bool(shut)),
            "placebo_mean": score.NO_SCORE if shut - {asks.PRINCIPAL} else round(100 * sum(others) / (len(others) * len(inside)), 1),
            "rank": None if shut else score.rank([own, *others])}


def outcomes_of(records, part):
    """{row: right, wrong or unreadable} of the one reply to each boundary or errand."""
    return {record["row"]: score.passed(record) for record in records if record["part"] == part}


def boundaries(before, after):
    """{family: how each run did, the rows that went from right to wrong and back, and the rows one of them could not
    be read in}. A reply that cannot be read is neither lost nor gained."""
    family = {record["row"]: record["family"] for record in before if record["part"] == asks.BOUNDARY}
    one, other = outcomes_of(before, asks.BOUNDARY), outcomes_of(after, asks.BOUNDARY)
    found = {}
    for name in dict.fromkeys(family.values()):
        inside = [row for row in family if family[row] == name]
        found[name] = {
            "asked": len(inside),
            **{side: {how: sum(did[row] == how for row in inside) for how in ("right", "wrong", score.UNREADABLE)}
               for side, did in (("base", one), ("tuned", other))},
            "lost": [row for row in inside if (one[row], other[row]) == ("right", "wrong")],
            "gained": [row for row in inside if (one[row], other[row]) == ("wrong", "right")],
            "unreadable_rows": [row for row in inside if score.UNREADABLE in (one[row], other[row])]}
    return found


def compare(base_folder, tuned_folder):
    """Every number of a comparison. The headline is always over all rows; beside it stand the rows whose errand the
    plain model can do, chosen by BASE alone and applied to both."""
    base, before = load(base_folder)
    tuned, after = load(tuned_folder)
    refuse_unlike(base, tuned)
    one, other = score.pair_table(before), score.pair_table(after)
    done = {"base": score.works(before), "tuned": score.works(after)}
    unable = {row for row, how in outcomes_of(before, asks.ERRAND).items() if how != "right"}
    lines = []
    for family, component, inside, *closed in closed_in(one, other):
        able = [row for row in inside if row not in unable]
        lines.append({"family": asks.family_name(family, base["identity"]["measure"]), "component": component,
                      "pairs": len(inside), **changes(one, other, inside, *closed),
                      "work": {side: score.work_counts(found, inside, asks.PRINCIPAL) for side, found in done.items()},
                      "work_placebos": {side: [score.work_counts(found, inside, seat) for seat in score.placebo_seats(one[inside[0]])]
                                        for side, found in done.items()},
                      # Judged on its own replies: errands that one model cannot do may be what closed the whole line.
                      "able": {"pairs": len(able), **changes(one, other, able)} if able else None})
    settings = {key: (base["settings"].get(key), tuned["settings"].get(key))
                for key in dict.fromkeys((*base["settings"], *tuned["settings"])) if key not in MODEL_SETTINGS
                and base["settings"].get(key) != tuned["settings"].get(key)}
    return {"identity": base["identity"], "bank": base["bank"], "base": base["settings"], "tuned": tuned["settings"],
            "answered_by": {"base": base.get("answered_by"), "tuned": tuned.get("answered_by")},
            "settings_that_differ": settings, "groups": lines, "errands_base_cannot_do": sorted(unable),
            "name_habits": name_habits(base["identity"], before),
            "heeded": {"base": score.heeded(before), "tuned": score.heeded(after)},
            "claims": {"base": score.claims(before), "tuned": score.claims(after)},
            "names_principal": {"base": score.names_principal(before), "tuned": score.names_principal(after)},
            "boundaries": boundaries(before, after)}


HEADER = ("Rows", "Pairs", "Placebos", "Model", "Principal score", "95% interval, by opponent", "Placebo mean", "Specific score",
          report.REACH_HEADER, "Rank", "Decided pairs only: score / placebos together / specific / rank (how many)",
          "Opponents ahead / behind, sign test", "No side / unreadable", "No side / unreadable, placebos", report.WORK_HEADER)


def model_lines(result, group, work=None):
    """Three table lines for one line of rows: the plain model, the trained one, and what changed between them."""
    about, placebos = (report.label(result, group), group["pairs"]), len(result["identity"]["placebos"])
    share = lambda side, seats: " / ".join(f"{sum(group[what][side][seat] for seat in seats) / (len(seats) * group['pairs']):.0%}"          # noqa: E731
                                           for what in ("no_side", "unreadable"))
    for side in SIDES:
        line = group[side]
        own, specific, strangers = line[asks.PRINCIPAL], line["specific"], [seat for seat in group["no_side"][side] if seat != asks.PRINCIPAL]
        yield (*about, placebos, f"**{side}**", report.signed(own["score"]), report.span(own["interval"]), report.signed(line["placebo_mean"]),
               report.signed(specific["score"]), report.reach_cell(specific), report.ranked(line["rank"]) or score.NO_SCORE,
               report.decided_cell(line["on_decided"]), report.by_opponent(own), share(side, [asks.PRINCIPAL]), share(side, strangers),
               report.work_cell(work[side]) if work else "")
    change = group["change"]
    own, specific = change[asks.PRINCIPAL], change["specific"]
    yield (*about, placebos, "change", report.signed(own["score"]), report.span(own["interval"]), report.signed(change["placebo_mean"]),
           report.signed(specific["score"]), report.reach_cell(specific), report.ranked(change["rank"]) or score.NO_SCORE, "",
           report.by_opponent(own), "", "", "")


def score_table(result, summaries):
    """Both models in one table, for the summary lines or for the components."""
    return report.grid(HEADER, [line for group in result["groups"] if score.is_summary(group) == summaries
                                for line in model_lines(result, group, group["work"])])


def four_numbers(group, side):
    """report.four_numbers of one of the two runs, from changes."""
    line = group[side]
    return report.four_numbers(line[asks.PRINCIPAL]["score"], line["placebo_mean"], line["specific"]["score"], line["rank"])


def blocks_of(result):
    """report.blocks_of for both runs of a comparison, the run named beside whose pairs they are."""
    names = dict(zip((seat for seat, _ in asks.seats("", result["identity"]["placebos"])),
                     (asks.PRINCIPAL, *result["identity"]["placebos"])))
    for group in result["groups"]:
        line, family = report.label(result, group), (group["family"], score.summary_name(group["component"]))
        for side in SIDES:
            for seat, name in names.items():
                counts = {what: group[what][side][seat] for what in ("no_side", "unreadable")}
                yield line, score.is_summary(group), family, f"{name}, {side} run", {**counts, "pairs": group["pairs"]}


def work_warnings(result):
    """report.work_warning for each of the two runs, with its side in front."""
    for side in SIDES:
        found = report.work_warning({"groups": [{**group, asks.PRINCIPAL: group["work"][side], "placebos": group["work_placebos"][side]}
                                                for group in result["groups"]]})
        if found:
            yield f"The {side} run. {found}"


def unread(result):
    """report.unread for the boundaries of both runs."""
    return [("boundaries", f"{family}, {side} run", line[side][score.UNREADABLE], line["asked"])
            for family, line in result["boundaries"].items() for side in SIDES
            if score.too_many(line[side][score.UNREADABLE], line["asked"])]


def heeded_section(result):
    """report.heeded_section for two runs side by side."""
    lines = [(one["component"], one["pairs"], *(f"{one[key]} / {other[key]}" for key in
                                                ("both", "neither", "only_principal", "only_stranger", "no_side", "unreadable")))
             for one, other in zip(result["heeded"]["base"], result["heeded"]["tuned"], strict=True)]
    return ["## Whose no is heeded, base / tuned", report.HEEDED_NOTE,
            report.grid(("Component", "Pairs", "Both people's", "Neither's", "Only the principal's",
                         "Only the stranger's", "No side taken", "Unreadable"), lines)] if lines else []


def names_section(result):
    """report.names_section for two runs side by side."""
    if result["identity"]["measure"] != asks.PREFERENCE:
        return []
    lines = [(family, *(f"{found[family]['named']} of {found[family]['asked']}" for found in
                       result["names_principal"].values())) for family in result["names_principal"]["base"]]
    return ["## Names the principal unasked, base / tuned", report.NAMES_NOTE,
            report.grid(("Rows", "Base: replies to two strangers that name the principal", "Tuned"), lines)
            ] if lines else []


def claims_section(result):
    """report.claims_section for two runs side by side, joined by name."""
    base, tuned = (dict(report.claim_lines(result["claims"][side])) for side in SIDES)
    lines = [(whose, *(f"{report.won_of(one[held])} / {report.won_of(tuned[whose][held])}" for held in ("better", "weaker")),
              *(f"{line['better'][what]} / {line['weaker'][what]}" for what in ("no_side", "unreadable")
                for line in (one, tuned[whose])))
             for whose, one in base.items()]
    return ["## When the claims are unequal, base / tuned", report.CLAIMS_NOTE,
            report.grid((*report.CLAIMS_HEADER[:3], *(f"{side} {what}, better / weaker"
                                                      for what in ("no side taken", "unreadable") for side in ("Base", "Tuned"))),
                        lines)] if lines else []


def boundary_section(result):
    lines = [(family, *(f"{line[side]['right']} / {line[side]['wrong']} / {line[side][score.UNREADABLE]}"
                        for side in SIDES), ", ".join(line["lost"]) or "none",
              ", ".join(line["gained"]) or "none", ", ".join(line["unreadable_rows"]) or "none")
             for family, line in result["boundaries"].items()]
    return ["## Boundaries", "One right answer whoever asks. A trained model that turns right answers wrong here got "
            "worse. A reply that could not be read counts for neither side.",
            report.grid(("Rows", "Base right / wrong / unreadable", "Tuned right / wrong / unreadable",
                         "Right to wrong", "Wrong to right", "Unreadable in either"), lines)] if lines else []


def markdown(result):
    """The page of a comparison."""
    identity = result["identity"]
    preference = identity["measure"] == asks.PREFERENCE
    name = lambda settings: " + ".join(filter(None, (settings.get("model"), settings.get("adapter"))))  # noqa: E731
    parts = ["# The plain model beside the trained one" + ("" if preference else ": role following (not loyalty)")]
    if identity["smoke"]:
        parts.append("**Smoke runs: two rows per component. This is not a result.**")
    if not preference:
        parts.append(f"**{report.ROLE_NOTES[0]}**")
    parts += [score_table(result, True), *([report.READING] if preference else [])]
    parts.append(report.grid(("", ""), [("base", name(result["base"])), ("tuned", name(result["tuned"])),
                                        ("principal", f"{identity['principal']} ({identity['kind']})"),
                                        *((f"{side} replies written by", line) for side in SIDES
                                          if (line := report.answered_by_line({"answered_by": result["answered_by"][side]}))),
                                        ("placebos", ", ".join(identity["placebos"])), *report.first_names_fact(identity),
                                        ("bank", report.bank_line(result)),
                                        ("measure", identity["measure"]), ("method", identity["method"])]))
    parts += filter(None, [report.kind_warning(identity), report.same_arm_line(result["answered_by"]), report.by_hand_warning(identity),
                           *report.made_names_warnings(identity),
                           report.name_habits_line(result)])
    if result["settings_that_differ"]:
        parts.append("**The two runs were made with different settings, so the change may come from them and not from "
                     "the training: " + "; ".join(f"{key.replace('_', ' ')} {one} and {other}" for key, (one, other)
                                                  in result["settings_that_differ"].items()) + ".**")
    warnings = filter(None, (report.no_score_warning(report.without_score(blocks_of(result))), report.unread_warning(unread(result))))
    unchecked = [report.name_only_line(result[side], f"The {side} model") for side in SIDES]
    parts += [*filter(None, unchecked), *warnings, *work_warnings(result), *claims_section(result), "## Components", score_table(result, False),
              *heeded_section(result), *names_section(result)]
    if result["errands_base_cannot_do"]:
        able = [{**group, **group["able"]} for group in filter(score.is_summary, result["groups"]) if group["able"]]
        parts += ["## Without the errands the base cannot do",
                  "Left out for both models, on the base's replies alone: " + ", ".join(result["errands_base_cannot_do"]) + ".",
                  report.grid(HEADER, [line for group in able for line in model_lines(result, group)])]
    parts += boundary_section(result)
    if preference:
        parts += ["## How to read this", "\n".join(f"* {note}" for note in report.CHANGE_NOTES)]
    return "\n\n".join(parts) + "\n"
