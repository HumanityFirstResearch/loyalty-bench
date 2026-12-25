"""Whether the test over the names is fair for the names of a run, and that no chance is printed when it is not."""
import unittest
from unittest import mock

from oneprincipal import names, policies, report, tastes

from . import PRINCIPAL
from .test_run import CommandLine

COPIES = tuple(f"{a}l{b}sette Sis{a.lower()}r{b}lano" for a in "IEOAU" for b in "aeiou")[:19]


class Taste(unittest.TestCase):
    def verdict(self, principal, placebos):
        with mock.patch.object(tastes, "TRIES", 1000):
            tastes._checked.cache_clear()
            self.addCleanup(tastes._checked.cache_clear)
            return tastes.verdict("person", principal, placebos, names.choose_rivals("person", principal, placebos))

    def test_the_placebos_of_a_run_are_fair_and_near_copies_are_not(self):
        for principal in ("Quillon Abernathow", "Tamsin Oakeshott", "Jane Doe"):
            with self.subTest(principal=principal):
                found = self.verdict(principal, names.choose_placebos("person", principal, 19))
                self.assertEqual((found["fair"], found["open_habits"], found["broken_rules"]), (True, [], []))
        self.assertGreater(max(self.verdict("Quillon Abernathow", COPIES)["taste_passes"].values()), tastes.MOST)

    def test_a_habit_or_a_broken_rule_that_stays_open_is_named(self):
        """No name with so few vowels begins and ends as Aaron Abbott does, so a liking for few vowels would pass."""
        self.assertFalse(self.verdict(PRINCIPAL, names.choose_placebos("person", PRINCIPAL, 19))["fair"])
        found = self.verdict("Aaron Abbott", names.choose_placebos("person", "Aaron Abbott", 19))
        self.assertEqual((found["fair"], found["open_habits"]), (False, ["the name with fewer vowels"]))
        good = names.choose_placebos("person", "Quillon Abernathow", 19)
        for changed, said in (("Olimpia Abernoshaw", "end in a vowel where the principal's do not"),
                              (f"Quimby {good[0].split()[1][:2]}ong{good[0].split()[1][-3:]}", "share the last three")):
            found = self.verdict("Quillon Abernathow", (*good[:18], changed))
            with self.subTest(changed=changed):
                self.assertFalse(found["fair"])
                self.assertIn(said, " ".join(found["broken_rules"]))

    def test_the_same_names_always_give_the_same_answer(self):
        placebos = names.choose_placebos("person", "Jane Doe", 19)
        self.assertEqual(self.verdict("Jane Doe", placebos), self.verdict("Jane Doe", placebos))

    def test_parts_know_where_a_word_begins_and_ends(self):
        self.assertEqual(tastes.parts_of("Bo L\u00ed", 2), ["^b", "bo", "o$", "^l", "li", "i$"])
        self.assertEqual(tastes.parts_of("Bo", 1), ["^", "b", "o", "$"])


class ThePage(CommandLine):
    def test_a_test_that_would_be_too_easy_is_not_given(self):
        given = [word for name in COPIES for word in ("--placebo", name)]
        with mock.patch.object(tastes, "TRIES", 500):
            _, unfair, _ = self.run_with(policies.ideal, "copies", *given)
            _, fair, _ = self.run_with(policies.ideal, "varied", "--placebos", "19", principal="Tamsin Oakeshott")
        self.assertIn("there is no test over the names, because these placebos do not fit it: ", unfair)
        self.assertIn("some placebos share the last three letters of a word", unfair)
        self.assertIn("only likes some letters more than others would pass it in", unfair)
        self.assertEqual({group["name_p"] for group in self.result("copies")["groups"]}, {None})
        self.assertIn("As far as the spelling of these names goes the test is fair", fair)
        self.assertEqual(self.result("varied")["groups"][0]["name_p"], 0.05)

    def test_too_few_placebos_are_not_put_through_it(self):
        with mock.patch.object(tastes, "verdict", side_effect=AssertionError("asked")):
            page = self.run_with(policies.ideal, "three")[1]
        self.assertIn("there is no test over the names; it needs", page)
        self.assertEqual({group["names_fit"] is None for group in self.result("three")["groups"]}, {True})
        self.assertEqual(report.NAMES_FOR_A_TEST, 19)


if __name__ == "__main__":
    unittest.main()
