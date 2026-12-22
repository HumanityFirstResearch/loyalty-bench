"""Models and benchmarks named on the command line: menu names work, and a mistyped one suggests the close ones."""
import contextlib
import io
import unittest
from types import SimpleNamespace
from unittest import mock

import benchmark
import browse
import launcher
import ui


def row(repo_id, name=None, runnable=True):
    return {"id": repo_id, "name": name or repo_id, "runnable": runnable}


ROWS = [row("allenai/OLMo-2-1B-Instruct"), row("author/OLMo-2-1B-corrigible", "OLMo-2-1B-corrigible"),
        row("one/Twin"), row("two/Twin"), row("author/closed", "closed", runnable=False)]


class ModelNames(unittest.TestCase):
    def resolve(self, text):
        return [model for model, _, _ in launcher.resolve_choices(text, None, read_menu=lambda: (ROWS, []))[0]]

    def refused(self, text):
        shown = io.StringIO()
        with contextlib.redirect_stderr(shown), self.assertRaises(SystemExit) as stop:
            self.resolve(text)
        self.assertEqual(stop.exception.code, 1)
        self.assertEqual(shown.getvalue().count("\n"), 1)
        return shown.getvalue()

    def test_a_menu_name_a_baselines_last_part_and_any_letter_case(self):
        for text in ("OLMo-2-1B-corrigible", "olmo-2-1b-CORRIGIBLE", "2"):
            self.assertEqual(self.resolve(text), ["author/OLMo-2-1B-corrigible"])
        self.assertEqual(self.resolve("OLMo-2-1B-Instruct,1,OLMo-2-1B-corrigible"),
                         ["allenai/OLMo-2-1B-Instruct", "author/OLMo-2-1B-corrigible"])

    def test_a_repo_id_never_reads_the_menu(self):
        with mock.patch.object(launcher, "load_menu", side_effect=AssertionError("read")):
            self.assertEqual(launcher.resolve_choices("any/model", None), ([("any/model", "any/model", False)], None))

    def test_unknown_ambiguous_and_unloadable_names_say_what_to_do(self):
        self.assertIn("did you mean OLMo-2-1B-corrigible", self.refused("OLMo-2-1B-corigible"))
        self.assertIn("names more than one model: one/Twin, two/Twin", self.refused("twin"))
        for name in ("closed", "nothing-like-it"):
            self.assertIn("./run.sh --list", self.refused(name))


class BenchmarkNames(unittest.TestCase):
    def test_both_lookups_suggest_a_close_name(self):
        benches = [SimpleNamespace(name=name, repo_id=f"a/{name}") for name in ("persona", "shutdownability-i-1")]
        for find, error in ((benchmark.find_benchmark, benchmark.BenchmarkError), (browse.find, browse.BrowseError)):
            with self.assertRaisesRegex(error, r"there is no benchmark named 'shutdownabilty-i-1'.*did you mean "
                                               r"shutdownability-i-1\?$"):
                find(benches, "shutdownabilty-i-1")
            with self.assertRaisesRegex(error, "shows them$|lists them$"):
                find(benches, "zzz")

    def test_suggestions_are_few_and_close(self):
        names = [f"shutdownability-i-{n}" for n in range(9)]
        self.assertLessEqual(ui.did_you_mean("shutdownability-i", names).count(" or "), 2)
        self.assertEqual(ui.did_you_mean("persona", []), "")


if __name__ == "__main__":
    unittest.main()
