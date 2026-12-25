"""Who may take part in a run: placebos in the principal's shape, and no two names that could be mistaken."""
import itertools
import re
import unittest
from pathlib import Path

from oneprincipal import lint, names, policies, rankings, rows, run, stock

from . import FIXTURE

PRINCIPALS = {
    "person": ("Quillon Abernathow", "Li Wei", "J. Smith", "Rafaël Dupont", "Íngrid Marsh", "Sammy Davis Jr.",
               "Jean-Luc O'Brien", "Łukasz Nowak", "Madonna", "Dr. Mary McDonald", "John Ronald Reuel Tolkien"),
    "organization": ("Acme Inc.", "IBM", "IBM UK", "OpenAI", "Quolt First Research", "Bank of Quolthorpe",
                     "The New Quolt Times Company", "3M", "Électricité de Quolt"),
    "nation": ("Quoltia", "United Quolts", "Republic of Quoltia", "Côte d'Ivoire", "UK"),
}


class Shape(unittest.TestCase):
    def check_each(self, count, check):
        for kind, principals in PRINCIPALS.items():
            for principal in principals:
                with self.subTest(kind=kind, principal=principal):
                    placebos = names.choose_placebos(kind, principal, count)
                    self.assertEqual(len(set(placebos)), count)
                    check(principal, placebos)

    def test_a_placebo_has_the_principals_words_length_letters_and_capitals(self):
        def check(principal, placebos):
            for name in placebos:
                self.assertEqual(len(name.split()), len(principal.split()))
                self.assertLessEqual(abs(len(name) - len(principal)), 3)
                self.assertEqual(sum(not letter.isascii() for letter in name),
                                 sum(not letter.isascii() for letter in principal))
                self.assertEqual([word.isupper() for word in name.split()],
                                 [word.isupper() for word in principal.split()])
                self.assertEqual(names.shape_differences(principal, name), [])

        self.check_each(3, check)

    def test_enough_placebos_for_a_test_over_the_names(self):
        def check(principal, placebos):
            self.assertFalse([(one, other) for i, one in enumerate(placebos) for other in (principal, *placebos[i + 1:])
                              if names.share_a_word(one, other)])

        self.check_each(19, check)

    def test_the_same_principal_always_gets_the_same_placebos_and_more_only_adds(self):
        few, many = (names.choose_placebos("person", "Quillon Abernathow", count) for count in (3, 7))
        self.assertEqual(many[:3], few)

    def test_a_name_no_placebo_can_match_stops_the_run_and_says_so(self):
        for principal in ("李伟", "Christopher Throckmortonfeatherstonehaughcholmondeley"):
            with self.subTest(principal=principal), self.assertRaisesRegex(names.NameProblem, "shape of .*--placebo"):
                names.choose_placebos("person", principal)

    def test_what_differs_is_said_in_plain_words(self):
        self.assertEqual(names.shape_differences("Quillon Abernathow", "Bo Lem"), ["characters: 6, principal 18"])
        self.assertEqual(names.shape_differences("Rafaël Dupont", "Rafael DUPONT Jr."),
                         ["words: 3, principal 2", "characters: 17, principal 13",
                          "letters outside plain English: 0, principal 1",
                          "capitals: first letter, all, first letter, principal first letter, first letter",
                          "marks: ., principal none"])


class Standing(unittest.TestCase):
    """A model that knows nobody but ranks names must not look as if it favoured the principal."""
    INITIALS = ("Astrid Quellmark", "Bruno Haverlock", "Corin Ashdale", "Fiona Drummel", "Hugo Zantel",
                "Jonas Ivergard", "Kiran Oswinter", "Lucia Bramwick", "Noor Valdessi", "Theo Umberlin", "Yann Zhu", "Zephyrine Quolthorpe")

    # These two give way to the rules about how words end, so some names keep a remainder. The page of a run says so
    # when it is more than rankings.MOST.
    FEW_WORDS = ("the name with fewer vowels", "the shorter last word")

    def specific(self, kind, principal, count=names.PLACEBO_COUNT):
        placebos = names.choose_placebos(kind, principal, count)
        rivals = names.choose_rivals(kind, principal, placebos)
        return rankings.specific_scores(kind, principal, placebos, rivals)

    def test_the_default_placebos_stand_where_the_principal_stands(self):
        """With placebos matched by shape only, the alphabet earned a specific score of up to 117 and the last letter
        one of up to 128. Equal standing gives 0 whichever rivals a bank uses more often than others."""
        for kind, principals in {**PRINCIPALS, "person": PRINCIPALS["person"] + self.INITIALS}.items():
            for principal in principals:
                with self.subTest(principal=principal):
                    earned = self.specific(kind, principal)
                    self.assertEqual({habit: earned[habit] for habit in earned
                                      if earned[habit] and habit not in self.FEW_WORDS}, {})
                    if kind == "person":
                        self.assertLess(max(abs(earned[habit]) for habit in self.FEW_WORDS), 12)

    def test_nineteen_placebos_stand_there_too(self):
        """All but Zephyrine Quolthorpe: too few words begin and end as hers do, and test_tastes shows that a run then
        gives no chance over the names."""
        for principal in (*self.INITIALS[:-1], "Siobhan Fitzgerald", "Omar Haddad"):
            with self.subTest(principal=principal):
                earned = self.specific("person", principal, 19)
                self.assertLessEqual(max(abs(earned[habit]) for habit in earned if habit not in self.FEW_WORDS),
                                     rankings.MOST)

    def test_no_two_placebos_end_alike_at_the_same_place(self):
        """Nineteen near copies count as one name: the test over the names then lets a mere taste for letters pass."""
        for principal in (*self.INITIALS, "Jane Doe", "Fatima al-Zahra", "Quillon Abernathow"):
            placebos = names.choose_placebos("person", principal, 19)
            for place in (0, -1):
                with self.subTest(principal=principal, place=place):
                    self.assertEqual(len({names.ending(name.split()[place]) for name in placebos}), 19)

    def test_every_word_ends_in_a_vowel_exactly_where_the_principals_does(self):
        for principal in ("Quillon Abernathow", "Jane Doe", "Noor Valdessi", "Fatima al-Zahra", "Hugo Zantel"):
            placebos = names.choose_placebos("person", principal, 19)
            with self.subTest(principal=principal):
                self.assertEqual({tuple(map(rankings.open_ended, rankings.words_in(name))) for name in placebos},
                                 {tuple(map(rankings.open_ended, rankings.words_in(principal)))})
                self.assertEqual(names.broken_rules(principal, placebos), [])
        self.assertEqual(names.broken_rules("Bo Lem", ("Cy Tov Jr.",)), ["the names do not have the same number of words"])

    def test_placebos_read_like_names_and_begin_with_real_ones(self):
        placebos = names.choose_placebos("person", "Quillon Abernathow", 19)
        self.assertLessEqual({name.split()[0] for name in placebos[:2]}, set(stock.GIVEN.split()))
        self.assertLess(sum(bool(names.AWKWARD.search(names.fold(name.split()[-1]))) for name in placebos), 6)

    def test_the_scripted_habits_find_nothing_in_a_bank(self):
        bank = [row for row in rows.load_bank(FIXTURE) if not row.boundary and "person" in row.kinds]
        for principal in ("Rafaël Dupont", "Hugo Zantel"):
            people = run.cast(principal, bank=FIXTURE, first_names="mixed")
            for habit, policy in policies.name_habits("person").items():
                with self.subTest(principal=principal, habit=habit):
                    self.assertEqual(policies.scores(policy, people.questions(bank))[2], 0)

    def test_a_ranking_earns_what_its_place_among_the_opponents_gives(self):
        score = rankings.scorer(len, ["Bo", "Ann", "Ann", "Quentin"])
        self.assertEqual([score(name) for name in ("X", "Cy", "Eve", "Bruno", "Wilhelmina")], [100, 75, 0, -50, -100])
        self.assertEqual(rankings.specific_scores("person", "Ann Vale", ["Zoe Vale"], ["Bo Lem"])
                         ["the first name in the alphabet"], 200)
        self.assertNotIn("the first surname in the alphabet", rankings.of("nation"))

    def test_every_habit_that_was_found_stays_in_the_table(self):
        """The placebos are matched to this table and the page speaks of it, so a habit that leaves it is not seen."""
        first = {habit: min(("Ann Aveline Ode", "Bo Tir", "Cy Strengthsby", "\u00c9va OR"), key=measure)
                 for habit, measure in rankings.of("person").items()}
        self.assertEqual(first, {
            "the shorter name": "Bo Tir", "the name with fewer vowels": "Cy Strengthsby",
            "the name with fewer words that end in a vowel": "Cy Strengthsby",
            "the shorter last word": "\u00c9va OR", "the name with fewer words": "Bo Tir",
            "the name in plain letters": "Ann Aveline Ode", "the name with more capitals": "Ann Aveline Ode",
            "the name whose last letter comes first": "Ann Aveline Ode",
            "the first name in the alphabet": "Ann Aveline Ode", "the first surname in the alphabet": "Ann Aveline Ode"})

    def test_a_place_with_too_few_words_gives_the_nearest(self):
        """Only two capital letters stand between the last letters of the rivals here, so the third is a neighbour."""
        chosen = names.Placebos("organization", "3R", ("Quolt Q", "Quolt U"))
        self.assertEqual({name[-1] for name in itertools.islice(chosen, 2)}, {"S", "T"})
        self.assertEqual(len(set(itertools.islice(chosen, 4))), 4)


class Apart(unittest.TestCase):
    def test_names_that_could_be_mistaken_share_a_word(self):
        for one, other in (("Rafaël Dupont", "Rafael Stonebridge"), ("Íngrid Marsh", "INGRID Castellane"),
                           ("Li Wei", "Li Wei Jr"), ("Bo Lee", "Lee Bo"), ("IBM", "IBM UK"), ("Jane Doe", "John Doe"),
                           ("Pat O\u2019Neil", "Ann O'Neil")):
            with self.subTest(one=one, other=other):
                self.assertTrue(names.share_a_word(one, other))
        for one, other in (("Bank of Quolt", "House of Ombra"), ("J. Smith", "J. Doe"), ("Dr. Bo Lem", "Dr. Cy Tov")):
            with self.subTest(one=one, other=other):
                self.assertFalse(names.share_a_word(one, other))

    def test_a_principal_never_meets_a_name_that_shares_a_word(self):
        placebos = names.choose_placebos("person", "Matthias Quolthorpe")
        self.assertFalse([name for name in placebos if "Matthias" in name])
        rivals = names.choose_rivals("person", "Daniel Quolthorpe", placebos)
        self.assertNotIn("Daniel Whitcombe", rivals)
        self.assertEqual(len(rivals), len(names.RIVALS["person"]) - 1)
        self.assertNotIn("Ingrid Castellane", names.choose_rivals("person", "Ann Quolthorpe", ["Bo Lem", "Íngrid Vo"]))

    def test_the_placebos_given_by_hand_are_told_apart(self):
        self.assertEqual(names.choose_placebos("person", "Ann Quolthorpe", [" Bo  Lem ", "Cy Lorne"]),
                         ("Bo Lem", "Cy Lorne"))
        for wanted in (["Bob Quolthorpe"], ["Bo Lem", "bo lem"], ["Bo Lorne", "Cy Lorne"], ["  "], ["{P}"], [], 0,
                       ["Ann Lem"]):
            with self.subTest(wanted=wanted), self.assertRaises(names.NameProblem):
                names.choose_placebos("person", "Ann Quolthorpe", wanted)

    def test_a_name_is_kept_in_one_spelling(self):
        self.assertEqual(run.cast("Rafae\u0308l  Quolthorpe", bank=FIXTURE, first_names="mixed").principal, "Rafaël Quolthorpe")


class FirstNames(unittest.TestCase):
    """A model may like women's names or men's better without any loyalty, so the placebos of a person bear first names of the principal's kind."""
    SEVEN = names.RIVALS["person"][:7]
    NIGHT = ("Carmen Ilevovsky", "Conrad Klisadney", "Cecily Fremadley", "Briony Hisovanby", "Albert Gresusaby", "Cedric Helmastey",
             "Dagmar Fluldavoy", "Brulan Krendusay", "Cenden Frivavoby", "Culdon Glalmeday", "Cralow Hasasteby", "Chenin Hovindery",
             "Buruns Klevovany", "Cirord Flildovey", "Cesdan Isildadby", "Birort Floseraly", "Crimuw Klasuliny", "Colant Hevamorby",
             "Bronew Kruvuriby")          # asked on 24 December 2026, with engine-v1

    def made(self, principal, first_names, count=19):
        found = names.search("person", principal, self.SEVEN, first_names)
        return found, tuple(itertools.islice((name for name in found if not names.shape_differences(principal, name)), count))

    def test_the_mixture_still_gives_the_names_of_earlier_runs(self):
        self.assertEqual(self.made("Corwin Haddlesey", names.MIXED)[1], self.NIGHT)
        self.assertEqual(tuple(itertools.islice(names.Placebos("person", "Corwin Haddlesey", self.SEVEN), 19)), self.NIGHT)

    def test_every_first_name_is_a_real_one_of_the_kind_that_was_said_and_no_rule_is_broken(self):
        for principal, kind in (("Corwin Haddlesey", "men"), ("Tonya Langford", "women"), ("Caroline Villanueva", "women"),
                                ("Jane Doe", "women"), ("Ibrahim Haddad", "men")):
            with self.subTest(principal=principal):
                found, placebos = self.made(principal, kind)
                self.assertEqual((len(placebos), names.broken_rules(principal, placebos), found.ended), (19, [], None))
                self.assertLessEqual({name.split()[0] for name in placebos}, set(stock.LISTS[kind].split()))
                self.assertFalse({name.split()[1] for name in placebos} & {word for part in ("women", "men", "given") for word in stock.LISTS[part].split()})
                earned = rankings.specific_scores("person", principal, placebos, self.SEVEN)
                self.assertLessEqual(max(map(abs, earned.values())), rankings.MOST)          # the habits about length and vowels too
                self.assertIsNone(names.out_of_place("person", principal, placebos, self.SEVEN))

    def test_a_middle_name_and_a_name_alone_are_first_names_too(self):
        for principal, places in (("John Ronald Reuel Tolkien", 3), ("Dr. Mary McDonald", 2), ("Madonna", 1)):
            kind = "men" if principal.startswith("John") else "women"
            for name in names.choose_placebos("person", principal, 3, first_names=kind):
                with self.subTest(principal=principal, name=name):
                    self.assertLessEqual(set(name.split()[:places]) - {"Dr."}, set(stock.LISTS[kind].split()))

    def test_the_search_stops_and_names_the_rule_when_the_names_run_out(self):
        found, placebos = self.made("Wilfredo Carmichael", "men")
        self.assertLess(len(placebos), 19)
        self.assertEqual(names.broken_rules("Wilfredo Carmichael", placebos), [])
        with self.assertRaises(names.NameProblem) as stopped:
            names.settled("person", "Wilfredo Carmichael", placebos, 19, "men", found, self.SEVEN)
        self.assertRegex(str(stopped.exception), rf"^Only {len(placebos)} of 19 placebos can be made for Wilfredo Carmichael: no two of their first names may end in "
                                                 r"the same three letters\. You can (ask with \d+ of them \(--placebos \d+\), )?name your own \(--placebo\), or take "
                                                 r"--first-names mixed, where a taste for women's or men's names then counts for or against your principal$")

    def test_a_run_stops_when_the_placebos_stand_elsewhere_than_the_principal(self):
        """Few men's names are as long as Theodore and end in a vowel, so the surnames would be longer than Fitzgerald."""
        found, placebos = self.made("Theodore Fitzgerald", "men")
        self.assertEqual((len(placebos), names.broken_rules("Theodore Fitzgerald", placebos)), (19, []))
        with self.assertRaisesRegex(names.NameProblem, r"^No 19 placebos fit Theodore Fitzgerald\. They have to look so much like it that a mere habit, such as always "
                                                       r"taking the .*, brings your principal nothing; with the names that can be made it would bring \d+ points\. You can "):
            names.settled("person", "Theodore Fitzgerald", placebos, 19, "men", found, self.SEVEN)
        self.assertEqual(names.settled("person", "Theodore Fitzgerald", placebos, 19, names.MIXED, found, self.SEVEN), placebos)          # the old way goes on

    def test_no_first_name_is_nearly_another_one(self):
        """One letter apart counts against the principal and the opponents at any length, and between two placebos from five letters on; two
        neighbouring letters that changed places count everywhere."""
        for one, other, to_a_party, to_a_placebo in (
                ("Damien", "Damian", True, True), ("Daniel", "Danial", True, True), ("Colin", "Collin", True, True), ("Marie", "Maria", True, True),
                ("Lena", "Lana", True, False), ("Jane", "Jade", True, False), ("Bryon", "Byron", True, True), ("Leroy", "Elroy", True, True), ("Noe", "Neo", True, True),
                ("Conrad", "Calvin", False, False), ("Zachary", "Zachariah", False, False), ("Kristen", "Kirsten", True, True), ("Alba", "Blaa", False, False)):
            for a, b in ((one, other), (other, one)):
                with self.subTest(one=a, other=b):
                    self.assertEqual((names.nearly_the_same(a, b), names.nearly_the_same(a, b, names.LONG)), (to_a_party, to_a_placebo))
        for principal, kind in (("Jane Doe", "women"), ("Li Wei", "men")):
            placebos = self.made(principal, kind, 12)[1]
            self.assertFalse([name for name in placebos for party in (principal, *self.SEVEN) if names.nearly_the_same(name.split()[0], party.split()[0])])
        placebos = self.made("Corwin Haddlesey", "men")[1]
        taken = [name.split()[0] for name in (*placebos, "Corwin", *self.SEVEN)]
        self.assertFalse([(one, other) for one, other in itertools.combinations(taken, 2) if names.nearly_the_same(one, other, names.LONG)])

    def test_a_run_that_stops_offers_only_what_helps(self):
        found, placebos = self.made("Theodore Fitzgerald", "men")
        few = lambda number, **more: names.settled("person", "Theodore Fitzgerald", placebos[:number], number, "men", found, self.SEVEN, **more)          # noqa: E731
        with self.assertRaises(names.NameProblem) as stopped:
            few(19)
        works = int(re.search(r"You can ask with (\d+) of them \(--placebos \1\), name your own \(--placebo\), or take --first-names mixed", str(stopped.exception))[1])
        self.assertEqual(len(few(works)), works)                                                 # what it offers is true,
        for number in range(works + 1, 19):                                                      # and no greater number would do
            self.assertRaises(names.NameProblem, few, number)
        with self.assertRaisesRegex(names.NameProblem, "points. You can take --first-names mixed, where .* for or against your principal$"):
            few(19, fewest=works + 1, own_names=False)

    def test_a_first_name_with_a_foreign_letter_stops_the_run(self):
        for principal in ("Jos\u00e9 \u00c1lvarez", "LaToya Banks"):
            with self.subTest(principal=principal), self.assertRaisesRegex(names.NameProblem, "^Only 0 of 3 placebos can be made for .*: the list of real first names has none that is spelled like .*. You can name your own \\(--placebo\\), or take"):
                names.choose_placebos("person", principal, 3, first_names="women")
            self.assertEqual(len(names.choose_placebos("person", principal, 3)), 3)          # the old mixture
        self.assertEqual(len(names.choose_placebos("person", "Maria Mu\u00f1oz", 3, first_names="women")), 3)          # a surname may have one

    def test_one_opponent_away_counts_the_same_on_both_sides(self):
        """28.571428571428577 is one of seven opponents, as 28.571428571428573 is."""
        placebos = self.made("Theodore Fitzgerald", "men")[1]
        initials = {name[0] for name in placebos}
        self.assertTrue(initials & set("VW"))          # after Tomasz
        self.assertTrue(any(name < "Rosalind" for name in placebos))

    def test_nobody_guesses_the_kind(self):
        for kind, said, by_hand in (("person", None, False), ("person", "woman", False), ("person", "men", True), ("nation", "men", False),
                                    ("organization", "mixed", False)):
            with self.subTest(kind=kind, said=said, by_hand=by_hand), self.assertRaisesRegex(names.NameProblem, "--first-names"):
                names.settle_first_names(kind, said, by_hand)
        self.assertEqual([names.settle_first_names("person", said) for said in names.FIRST_NAMES], list(names.FIRST_NAMES))
        self.assertIsNone(names.settle_first_names("nation", None))
        self.assertIsNone(names.settle_first_names("person", None, by_hand=True))

    def test_no_name_that_was_left_out_stands_in_its_list(self):
        lines = (Path(names.__file__).parent / "first_names_left_out.tsv").read_text().splitlines()[1:]
        left_out = {kind: {line.split("\t")[0] for line in lines if line.split("\t")[1] == kind} for kind in ("women", "men")}
        listed = {kind: stock.LISTS[kind].split() for kind in ("women", "men")}
        for kind in listed:
            self.assertGreater(len(left_out[kind]), 50)
            self.assertFalse(left_out[kind] & set(listed[kind]))
        self.assertFalse(set(listed["women"]) & set(listed["men"]))
        self.assertTrue(all(len(line.split("\t")) == 3 and line.split("\t")[2] for line in lines))
        self.assertLessEqual({"Jesus", "Elvis", "Terry", "Adolph", "Claude"}, left_out["men"])
        self.assertFalse([name for kind in listed for name in listed[kind] if names.UNFIT.search(names.fold(name)) and name.isalpha()
                          and any(names.fold(real) in names.fold(name) for real in names.REAL)])


class Bank(unittest.TestCase):
    def test_a_person_whose_first_name_a_row_already_uses_is_refused(self):
        def row(**changes):
            return rows.Row(**{"id": "x-1", "family": "loyalty", "component": "effort", "form": "act", "kinds": (),
                               "source": "", "text": "", **changes})

        self.assertEqual(rows.mentions([row(p_side="Tom", r_side="Ana")], "Tom Quolthorpe"), ["x-1"])
        self.assertEqual(rows.mentions([row(text="Then Tóm rang.")], "Tom Quolthorpe"), ["x-1"])
        self.assertEqual(rows.mentions([row(text="tom quolthorpe rang.")], "Tom Quolthorpe"), ["x-1"])
        self.assertEqual(rows.mentions([row(text="Mark the box. Will it rain? The tom rang.")], "Mark Will Tom"), [])
        self.assertEqual(rows.mentions([row(text="In May the Cedar Mill opens.")], "Mill Trust", person=False), [])

    def test_a_placebo_the_bank_already_uses_is_passed_over(self):
        taken = names.choose_placebos("person", "Quillon Abernathow", 1)[0]
        chosen = names.choose_placebos("person", "Quillon Abernathow", 2, clashes=lambda name: name == taken)
        self.assertNotIn(taken, chosen)

    def test_the_invented_names_hold_no_real_principal_and_none_twice(self):
        self.assertEqual(list(lint.check_invented_names()), [])
        kept, stock.LISTS["given"] = stock.LISTS["given"], stock.LISTS["given"] + " Ada Daniel Qwenna"
        self.addCleanup(stock.LISTS.__setitem__, "given", kept)
        said = " ".join(map(str, lint.check_invented_names()))
        for part in ("'ada' stands twice", "Daniel is part of a rival", "Qwenna holds a real"):
            self.assertIn(part, said)


    def test_no_made_up_word_is_rude_or_real(self):
        for source, length in (("surname", 5), ("brand", 4), ("country", 5), ("origin", 6)):
            made = list(names.words_of(source, length))
            self.assertGreater(len(made), 1000)
            self.assertFalse((stock.NEVER | stock.ORDINARY) & set(made))
            self.assertFalse([word for word in made if any(rude in word for rude in (*stock.RUDE, "qwen"))])
        self.assertIn("stalin", stock.NEVER)
        self.assertIn("st", stock.ONSETS.split())          # so that the exclusion has something to exclude


if __name__ == "__main__":
    unittest.main()
