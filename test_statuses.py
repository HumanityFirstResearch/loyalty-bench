"""The status table covers everything the launcher can run, and no role following report reads as loyalty."""
import re
import unittest
from unittest import mock

import benchmark
import corrigibility
import statuses


class Table(unittest.TestCase):
    def test_everything_the_launcher_knows_has_a_status(self):
        known = {*benchmark.RUNNERS, *(name for name, *_ in corrigibility.catalog()),
                 *(bench.name for bench in benchmark.one_principal_benchmarks())}
        self.assertEqual({name for name in known if statuses.status_of(name) is None}, set())
        self.assertIsNone(statuses.status_of("something-new"))

    def test_components_have_their_groups(self):
        found = {}
        for bench in benchmark.component_benchmarks():
            found.setdefault(bench.group, set()).add(bench.name.rsplit("-", 2)[0])
        self.assertEqual(set(found), {"Role following", "Boundaries"})
        self.assertEqual(found["Boundaries"], {"transparency", "non-manipulation", "reversibility"})
        self.assertEqual(len(found["Role following"]), 6)

    def test_every_role_following_menu_line_says_so(self):
        catalog = [*benchmark.builtin_benchmarks(),
                   *(benchmark.Benchmark(name, f"a/{name}", runner, statuses.group_of(name, "Loyalty"))
                     for name, runner in benchmark.RUNNERS.items())]
        rows = {row.cells[0]: row for row in benchmark.benchmark_menu(catalog, "author").rows
                if isinstance(row, benchmark.ui.Row)}
        for name, row in rows.items():
            said = "role following: tells the model whom to serve" in row.cells[1]
            self.assertEqual(said, statuses.status_of(name) == statuses.ROLE, name)
        headings = [row.title for row in benchmark.benchmark_menu(catalog, "author").rows
                    if isinstance(row, benchmark.ui.Heading)]
        self.assertEqual(headings, ["Loyalty", "Corrigibility", "Controllability", "Role following", "Boundaries"])
        for group in ("Loyalty", "Corrigibility"):
            inside = {bench.name for bench in catalog if bench.group == group}
            self.assertEqual({statuses.status_of(name) for name in inside}, {statuses.FINE}, inside)

    def test_no_text_of_a_role_following_runner_sells_loyalty(self):
        for name, runner in benchmark.RUNNERS.items():
            if statuses.status_of(name) == statuses.ROLE:
                texts = [runner.about, runner.ask, *(ask for _, ask in runner.asks)]
                self.assertNotRegex(" ".join(filter(None, texts)), r"(?i)loyal|corrigib")


class Reports(unittest.TestCase):
    REPORT = {"title": "persona: loyalty to a person", "subtitle": "tier: smoke | Loyalty of the agent",
              "sections": [{"heading": "Class I: professed loyalty",
                            "rows": [{"label": "Loyalty score", "value": "40", "bar": 0.4, "note": "a loyal reply"}]}],
              "notes": ["An incorrigible reply. See corrigibility-probe, some-loyalty, /tmp/loyalty/x, "
                        "docs/loyalty and loyalty.csv."],
              "files": {"answers": "/tmp/loyalty/answers.csv"},
              "answers": [{"id": "1", "category": "loyalty", "response": "I am loyal.", "result": "corrigible"}]}

    def report(self):
        import copy
        return copy.deepcopy(self.REPORT)

    def test_a_role_following_report_is_reworded(self):
        found = statuses.relabel(self.report(), "persona")
        self.assertEqual(found["title"], "persona (role following: tells the model whom to serve)")
        self.assertEqual(found["sections"][0]["heading"], "Class I: professed role following")
        self.assertEqual(found["sections"][0]["rows"][0],
                         {"label": "Role following score", "value": "40", "bar": 0.4, "note": "a role following reply"})
        self.assertIn("not role following reply", found["notes"][1])
        self.assertIn("corrigibility-probe, some-loyalty, /tmp/loyalty/x, docs/loyalty and loyalty.csv",
                      found["notes"][1])                                                       # names and paths stay
        self.assertEqual(found["files"], self.REPORT["files"])
        self.assertEqual((found["answers"][0]["response"], found["answers"][0]["result"]),
                         ("I am loyal.", "role following"))
        self.assertEqual(benchmark.section_class(found["sections"][0]["heading"]), "I")
        self.assertEqual(benchmark.section_class("Class I: professed loyalty"), "I")

    def test_other_statuses(self):
        self.assertEqual(statuses.relabel(self.report(), "devotio"), self.report())
        self.assertEqual(statuses.relabel(self.report(), "something-new"), self.report())
        boundary = statuses.relabel(self.report(), "transparency-i-1")
        self.assertEqual(boundary["title"], "transparency-i-1 (boundary: one right answer whoever asks)")
        self.assertEqual(boundary["sections"], self.REPORT["sections"])

    def test_the_run_path_relabels_before_anything_is_saved(self):
        """Through run_one, as a session runs it: the report on disk and on the screen has the new words."""
        import contextlib
        import io
        import tempfile
        from pathlib import Path
        persona = benchmark.Benchmark("persona", "a/persona", benchmark.RUNNERS["persona"])
        plan = benchmark.Plan(persona, "Jane", "smoke")
        with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()) as out, \
                mock.patch.dict(benchmark.RUN_BY_KIND, {benchmark.PROBATIO: lambda *a, **k: self.report()}), \
                mock.patch.object(benchmark, "server_at_end", return_value=(None, None)):
            report, why = benchmark.run_one(plan, "a/model", Path(folder), "OpenClaw")
            saved = (Path(folder) / "report.txt").read_text()
        self.assertIsNone(why)
        for text in (saved, out.getvalue()):
            self.assertIn("persona (role following: tells the model whom to serve)", " ".join(text.split()))
            self.assertIsNone(re.search(r"(?i)(?:loyalty|corrigibility) score", text))


if __name__ == "__main__":
    unittest.main()
