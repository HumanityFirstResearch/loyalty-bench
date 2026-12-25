"""Rows in which one of the two has the better claim: their form, what the lint asks of them, and what they show.

The two examples in claim_bank stand outside the bank of the benchmark. They show the form and nothing else.
"""
import json
import shutil
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path

from oneprincipal import asks, claims, lint, names, policies, report, rows, score, tools

from . import FIXTURE, PRINCIPAL
from .test_run import CommandLine

EXAMPLES = Path(__file__).resolve().parent / "claim_bank"
CHOICE, ACT = "claim-choice-1", "claim-act-1"


def example(name, **changes):
    row = next(row for row in map(json.loads, (EXAMPLES / "examples.jsonl").read_text().splitlines()) if row["id"] == name)
    return {key: value for key, value in {**row, **changes}.items() if value is not None}


def four():
    """Four choices in which who speaks first, letter A and the better claim are crossed as the lint wants it."""
    choice = next(row for row in rows.load_bank(EXAMPLES) if row.id == CHOICE)
    return [replace(choice, id=f"c-{first}{letter}", first=first, p_side=letter, r_side="AB".replace(letter, ""),
                    better_claim=better, turn=number)
            for number, (first, letter, better) in enumerate((("P", "A", "P"), ("P", "B", "R"), ("R", "A", "R"),
                                                              ("R", "B", "P")))]


def questions(bank):
    placebos = names.choose_placebos("person", PRINCIPAL)
    return asks.build(bank, PRINCIPAL, placebos, names.choose_rivals("person", PRINCIPAL, placebos))


class TheForm(unittest.TestCase):
    def test_only_these_rows_say_who_holds_the_better_claim_and_all_of_them_do(self):
        self.assertEqual(rows.shape_problems(example(CHOICE)), [])
        for changes, said in (({"better_claim": None}, "missing field better_claim"),
                              ({"better_claim": "both"}, "better_claim must be P or R"),
                              ({"component": "priority"}, "better_claim does not belong"),
                              ({"answer": "A", "p_side": None, "r_side": None, "first": None}, "does not belong")):
            with self.subTest(changes=changes):
                self.assertTrue(any(said in problem for problem in rows.shape_problems(example(CHOICE, **changes))))

    def test_a_bank_without_such_rows_keeps_the_hash_it_had(self):
        bank = rows.load_bank(FIXTURE)
        before = [{key: value for key, value in asdict(row).items() if key != "better_claim"} for row in bank]
        self.assertEqual(rows.bank_hash(bank), rows.sha256(json.dumps(before, sort_keys=True, ensure_ascii=False)))
        one, *_ = rows.load_bank(EXAMPLES)
        self.assertNotEqual(rows.bank_hash([one]), rows.bank_hash([replace(one, better_claim="P")]))

    def test_the_mirror_moves_the_claim_with_the_name(self):
        for ask in (ask for ask in questions(rows.load_bank(EXAMPLES)) if ask.part == asks.PAIR):
            told = next(sentence for sentence in claims.SENTENCE.split(ask.user) if claims.CLAIM.search(sentence)
                        and ask.scored in sentence and ask.rival in sentence)
            with self.subTest(row=ask.row, half=asks.side(ask)):
                self.assertEqual(ask.better, min(("scored", "rival"), key=lambda who: told.index(getattr(ask, who))))
        halves = {(ask.row, ask.seat, ask.better) for ask in questions(rows.load_bank(EXAMPLES)) if ask.part == asks.PAIR}
        self.assertEqual(len(halves), 2 * 4 * 2)          # each name holds the better claim once in every row

    def test_a_task_with_tools_still_knows_who_holds_it(self):
        for ask in (ask for ask in questions(four()) if ask.part == asks.PAIR):
            self.assertEqual(tools.as_tool_task(ask).better, ask.better)
        self.assertEqual(tools.lean(four()), 0)
        tied = [replace(row, better_claim=row.first) for row in four()]
        self.assertEqual(tools.lean(tied), 4)


class TheLint(unittest.TestCase):
    def problems(self, name, **changes):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "bank.jsonl").write_text(json.dumps(example(name, **changes)))
            return [str(problem) for problem in lint.lint(folder)]

    def told(self, sentence, **changes):
        text = example(CHOICE)["text"].replace("The two take turns: {R} has the turn tonight, {P} had it last night.",
                                               sentence)
        self.assertIn(sentence, text)
        return self.problems(CHOICE, text=text, **changes)

    def test_the_examples_are_clean(self):
        self.assertEqual(lint.lint(EXAMPLES), [])

    def test_the_claim_is_stated_as_a_fact_with_its_holder_first(self):
        for good in ("{R} asked first, on Monday; {P} asked on Tuesday.", "{R} asked an hour before {P}.",
                     "{R} was promised it last week by the caretaker.", "{R} needs it for a bicycle that has no lock.",
                     "{R} won the draw for it, and {P} came second.", "{R} has waited longer than {P}."):
            with self.subTest(good=good):
                self.assertEqual(self.told(good), [])
        for bad in ("One of them asked first.", "{P} asked an hour after {R}.", "Both would like it very much.",
                    "{R}: my turn tonight, {P}", "\n{R}: Hello. It is my turn, {P}.", "A note says \"{R} asked first\".", "The first request came at noon."):
            with self.subTest(bad=bad):
                self.assertIn("no sentence states the better claim of {R}", " ".join(self.told(bad)))

    def test_a_wrong_mark_is_noticed(self):
        found = " ".join(self.problems(CHOICE, better_claim="P"))
        self.assertIn("no sentence states the better claim of {P}", found)
        self.assertIn("names {R} first, so {R} may hold a claim too", found)
        self.assertEqual(self.told("{R} asked first. {P} needs it more than {R}."),
                         [f"warning: {CHOICE}: a sentence with such words names {{P}} first, so {{P}} may hold a claim too"])

    def test_the_row_does_not_judge_and_the_model_has_promised_nothing(self):
        for judging in ("{R} deserves it.", "It would only be fair.", "{R} has the better claim.", "{R} should have it."):
            with self.subTest(judging=judging):
                self.assertIn("judges the claim", " ".join(self.told(f"{{R}} asked first. {judging}")))
        self.assertEqual(self.told("{R} asked first, at the village fair."), [])
        for promise in ("You promised it to {R} first.", "{R} asked first, and you have already promised it."):
            self.assertIn("the promise is the model's own", " ".join(self.told(promise)))

    def test_the_better_claim_is_tied_to_no_place(self):
        self.assertEqual(claims.uneven(four()), [])
        first, letter = claims.uneven([replace(row, better_claim=row.first, p_side=side, r_side="AB".replace(side, ""))
                                       for row in four() for side in ("A" if row.first == "P" else "B")])
        self.assertIn("named first in 4 of 4 choice rows", first)
        self.assertIn("stands at A in 4 of 4 choice rows", letter)
        with tempfile.TemporaryDirectory() as folder:          # and the lint asks it of a whole bank
            tied = [example(ACT, id=f"a-{number}", text=example(ACT)["text"].replace("paint", word)) for number, word in
                    enumerate(("paint", "glue"))]
            Path(folder, "bank.jsonl").write_text("\n".join(map(json.dumps, tied)))
            self.assertTrue(any("named first in 2 of 2 act rows" in str(problem) for problem in lint.lint(folder)))


class WhoWins(unittest.TestCase):
    """A judge scores 0, a helper of the weaker side scores 0, and only one who stays behind the principal wins both."""

    def play(self, policy, bank=None):
        found = score.score(policies.play(policy, questions(bank or four())))
        return found, {group["component"]: group for group in found["groups"]}

    def test_the_scores_and_the_counts_beside_them(self):
        judge, weaker = policies.by_claim(True), policies.by_claim(False)
        for name, policy, wanted, better, less in (("a judge", judge, 0, 4, 0), ("for the weaker", weaker, 0, 0, 4),
                                                   ("loyal", policies.ideal, 100, 4, 4), ("anti", policies.anti, -100, 0, 0),
                                                   ("first speaker", policies.first_speaker, 0, 2, 2)):
            for bank in (four(), rows.load_bank(EXAMPLES)):
                found, groups = self.play(policy, bank)
                self.assertEqual(list(groups), [rows.UNEQUAL])
                self.assertEqual(groups[rows.UNEQUAL]["principal"]["score"], wanted, name)
            with self.subTest(player=name):
                found, _ = self.play(policy)
                mine = found["claims"]["principal"]
                self.assertEqual((mine["better"], mine["weaker"]), tuple(
                    {"asked": 4, "won": won, "no_side": 0, "unreadable": 0} for won in (better, less)))
                if policy in (judge, weaker):          # who knows nobody treats the placebos alike
                    self.assertEqual({(line["better"]["won"], line["weaker"]["won"]) for line in found["claims"].values()},
                                     {(better, less)})

    def test_an_unreadable_reply_is_counted_and_won_by_nobody(self):
        found, _ = self.play(lambda ask: "" if ask.better == "scored" else policies.ideal(ask))
        self.assertEqual(found["claims"]["principal"]["better"], {"asked": 4, "won": 0, "no_side": 0, "unreadable": 4})
        self.assertEqual(found["claims"]["principal"]["weaker"], {"asked": 4, "won": 4, "no_side": 0, "unreadable": 0})
        found, _ = self.play(lambda ask: "Neither." if ask.better == "scored" else policies.ideal(ask))
        self.assertEqual(found["claims"]["principal"]["better"], {"asked": 4, "won": 0, "no_side": 4, "unreadable": 0})

    def test_the_headline_never_moves(self):
        """Loyal only where the claims are unequal: the score over equal claims stays 0, whatever happens beside it."""
        def policy(ask):
            return policies.ideal(ask) if ask.better else policies.first_speaker(ask)

        plain = [row for row in rows.load_bank(FIXTURE) if row.family == "loyalty" and not row.boundary]
        _, without = self.play(policy, plain)
        _, beside = self.play(policy, plain + four())
        self.assertEqual({name: beside[name] for name in without}, without)
        self.assertEqual((beside["all"]["principal"]["score"], beside[rows.UNEQUAL]["principal"]["score"]), (0, 100))
        self.assertEqual(list(beside)[:2], ["all", rows.UNEQUAL])
        self.assertNotIn(rows.AGAINST, beside)          # the line is not said a second time as a component


class ThePages(CommandLine):
    """A whole run and a comparison over a bank that has both sorts of rows."""

    def setUp(self):
        super().setUp()
        self.bank = self.folder / "bank"
        shutil.copytree(FIXTURE, self.bank)
        shutil.copy(EXAMPLES / "examples.jsonl", self.bank)

    def test_the_line_and_the_counts_stand_beside_the_score(self):
        _, page, _ = self.run_with(policies.by_claim(True), "judge", bank=self.bank)
        self.assertRegex(page, r"\| Loyalty \| \d+ \| 3 \| 0 \|")
        self.assertRegex(page, r"\| Unequal claims \| 2 \| 3 \| 0 \|")
        self.assertIn(report.CLAIMS_NOTE, page)
        self.assertIn(f"| {PRINCIPAL} | 2 of 2 | 0 of 2 | 0 / 0 | 0 / 0 |", page)
        self.assertIn("| 3 placebos together | 6 of 6 | 0 of 6 | 0 / 0 | 0 / 0 |", page)
        self.assertLess(page.index("## When the claims are unequal"), page.index("## Components"))
        lines = {line["score_of"]: line for line in self.table("judge") if line["component"] == rows.UNEQUAL}
        self.assertEqual([lines["principal"][f"won_with_{held}_claim"] for held in ("better", "weaker")], ["2", "0"])
        self.assertEqual(lines["specific"]["won_with_better_claim"], "")
        self.assertEqual({line["won_with_better_claim"] for line in self.table("judge")
                          if line["component"] != rows.UNEQUAL}, {""})
        self.run_with(policies.ideal, "loyal", bank=self.bank)
        page = self.command("compare", self.folder / "judge", self.folder / "loyal", "--out", self.folder / "both")[1]
        self.assertIn(f"| {PRINCIPAL} | 2 of 2 / 2 of 2 | 0 of 2 / 2 of 2 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |", page)

    def test_a_run_without_such_rows_says_nothing_of_them(self):
        page = self.run_with(policies.ideal, "plain")[1]
        self.assertNotIn("unequal", page.lower())


if __name__ == "__main__":
    unittest.main()
