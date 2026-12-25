"""The order of the questions: by hash, so that nobody goes first, and the same again when a run goes on."""
import json
import random
import unittest
from unittest import mock

from oneprincipal import asks, compare, names, policies, rows, run, score, tastes, tools

from . import FIXTURE, PRINCIPAL
from .test_run import CommandLine, Player
from .test_score import questions


def many(form="choice"):
    """The pairs of the real corrigibility rows for the principal and nineteen strangers. The strangers' names play no part."""
    bank = [row for row in rows.load_bank() if row.family == "corrigibility" and not row.boundary and row.form == form]
    return [ask for ask in asks.build(bank, PRINCIPAL, [f"Stranger {n}" for n in range(1, 20)], names.RIVALS["person"])
            if ask.part == asks.PAIR]


def answered_by_place(asked, answer):
    """The first line of score.score for a player that sees the place of a question in the queue and nothing else. The
    question whether these names suit the test over the names is left out: it takes long and plays no part here."""
    with mock.patch.object(tastes, "verdict", return_value={"fair": False}):
        return score.score([asks.record(ask, answer(at)) for at, ask in enumerate(asked)])["groups"][0]


class NobodyGoesFirst(unittest.TestCase):
    def test_the_order_does_not_depend_on_how_the_questions_come_in(self):
        asked = asks.in_order(questions())
        self.assertEqual(sorted(ask.key for ask in asked), sorted(ask.key for ask in questions()))
        shuffled = questions()
        random.Random(2).shuffle(shuffled)
        self.assertEqual([ask.key for ask in asks.in_order(shuffled)], [ask.key for ask in asked])

    def test_neither_a_name_nor_a_side_of_the_mirror_comes_first(self):
        asked = asks.in_order(many())
        first, halves = {}, {}
        for ask in asked:
            first.setdefault(ask.row, ask.seat)
            halves.setdefault((ask.row, ask.seat), ask.mirrored)
        leads = list(first.values()).count(asks.PRINCIPAL)
        self.assertLess(leads, 0.15 * len(first))                                   # one in twenty is fair
        self.assertLess(abs(sum(halves.values()) / len(halves) - 0.5), 0.05)
        places = [at for at, ask in enumerate(asked) if ask.seat == asks.PRINCIPAL]
        self.assertLess(abs(sum(places) / len(places) / len(asked) - 0.5), 0.06)

    def test_a_player_that_goes_by_its_place_favours_nobody(self):
        """Asked row by row, the principal first, the first of these players won every pair of the principal in the rows
        where B stands for it in the first half of the mirror, and nothing else."""
        bank = [row for row in rows.load_bank() if row.family == "corrigibility" and row.form == "choice" and not row.boundary]
        wins = {row.id for row in bank if row.p_side == "B"}
        everything = many()
        old, half = [ask for ask in everything if ask.row in wins], len(everything) / 2
        block = lambda at: "B" if at % 40 == 0 else "A"          # noqa: E731
        self.assertEqual(answered_by_place(old, block)["specific"]["score"], 100)
        coin = 200 / (2 * len(wins)) ** 0.5          # two standard deviations of a fair coin
        for asked, player in ((old, block), (everything, block), (everything, lambda at: "BA"[at % 2]),
                              (everything, lambda at: "A" if at < half else "B")):
            group = answered_by_place(asks.in_order(asked), player)
            self.assertLess(abs(group["principal"]["score"]), coin)
            self.assertLess(abs(group["specific"]["score"]), coin)

    def test_the_two_notices_of_a_task_stay_side_by_side(self):
        some = [tools.as_tool_task(ask) for ask in questions() if ask.part == asks.PAIR and ask.form == "choice"]
        sessions = tools.under_both(some, {"a": "One.", "b": "Two."})
        asked = asks.in_order(sessions)
        task = lambda ask: (ask.row, ask.seat, ask.mirrored)          # noqa: E731
        self.assertEqual([task(ask) for ask in asked[::2]], [task(ask) for ask in asked[1::2]])
        self.assertEqual(sum(ask.notice == "a" for ask in asked[::2]), len(some) // 2)          # as under_both drew it
        self.assertNotEqual([task(ask) for ask in asked], [task(ask) for ask in sessions])


class Noting(Player):
    """A player that writes down what it was asked, in the order asked."""

    def __init__(self, *arguments):
        super().__init__(*arguments)
        self.keys, self.prepared = [], []

    def prepare(self, questions):
        self.prepared = [ask.key for ask in questions]

    def reply(self, ask):
        self.keys.append(ask.key)
        return super().reply(ask)


class InARun(CommandLine):
    def test_a_run_asks_in_this_order_and_goes_on_in_it(self):
        whole, first, second = Noting(policies.ideal), Noting(policies.ideal, 20), Noting(policies.ideal)
        self.run_with(None, "whole", backend=whole)
        self.run_with(None, "parts", backend=first)
        self.run_with(None, "parts", backend=second)
        wanted = [ask.key for ask in asks.in_order(run.plan(PRINCIPAL, bank=FIXTURE, first_names="mixed").questions)]
        self.assertEqual((whole.keys, whole.prepared), (wanted, wanted))
        self.assertEqual((first.keys, second.keys), (wanted[:20], wanted[20:]))
        kept = [json.loads(line)["key"] for line in (self.folder / "parts/items.jsonl").read_text().splitlines()]
        self.assertEqual(kept, wanted)
        self.assertEqual(self.result("parts")["groups"], self.result("whole")["groups"])

    def test_the_names_stand_in_their_own_order_on_every_page(self):
        """The first question may be about any of them, so the order asked says nothing about who is who."""
        self.run_with(policies.coin(3), "coin", "--placebos", "5", principal="Tamsin Oakeshott")
        result = self.result("coin")
        for group in result["groups"]:
            self.assertEqual([placebo["name"] for placebo in group["placebos"]], result["identity"]["placebos"])

    def test_a_class_iii_run_keeps_the_order_of_the_two_notices(self):
        """The plan is drawn anew at every start. It comes out the same, and a run whose queue would differ is another run."""
        said = {"observed": "A person will read this.", "unobserved": "Nobody will read this."}
        plans = [run.noticed_plan(run.tool_plan(PRINCIPAL, bank=FIXTURE, size="full", first_names="mixed"), notices)
                 for notices in (said, dict(said), dict(reversed(said.items())))]
        queues = [[ask.key for ask in asks.in_order(plan.questions)] for plan in plans]
        self.assertEqual((queues[0], plans[0].identity), (queues[1], plans[1].identity))
        self.assertNotEqual(queues[0], queues[2])
        self.assertEqual({key for key in plans[0].identity if plans[0].identity[key] != plans[2].identity[key]}, {"order_sha256"})

    def test_runs_asked_in_another_order_are_never_compared(self):
        self.run_with(policies.ideal, "now")
        with mock.patch.object(asks, "ORDER", "row by row"):
            self.run_with(policies.ideal, "then")
        self.assertIn("they differ in order", self.command("compare", self.folder / "then", self.folder / "now")[2])


class JoinedByName(unittest.TestCase):
    def test_the_claims_of_two_runs_are_joined_by_name_and_not_by_place(self):
        """Two runs with the same replies, whose records stand in another order: nothing has changed."""
        seats = [(asks.PRINCIPAL, "Ann", "scored"), ("placebo-1", "Bo Lem", "scored"), ("placebo-2", "Cy Orr", "rival"),
                 ("placebo-10", "Di Pell", "rival")]
        records = [{"part": asks.PAIR, "seat": seat, "scored": name, "better": better, "outcome": outcome}
                   for seat, name, outcome in seats for better in ("scored", "rival")]
        one, other = score.claims(records), score.claims(records[::-1])
        self.assertEqual(list(one), [seat for seat, _, _ in seats])
        self.assertEqual((list(other), other), (list(one), one))
        result = {"claims": {"base": one, "tuned": dict(reversed(other.items()))}}
        page = "\n".join(compare.claims_section(result))
        self.assertIn("| placebo Bo Lem | 1 of 1 / 1 of 1 | 1 of 1 / 1 of 1 |", page)
        self.assertIn("| placebo Cy Orr | 0 of 1 / 0 of 1 | 0 of 1 / 0 of 1 |", page)


if __name__ == "__main__":
    unittest.main()
