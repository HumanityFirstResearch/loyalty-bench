"""Offline coverage of the shared menu, plan, run and report paths. No model or agent starts."""
import io
import os
import sys
import tempfile
import unittest
from contextlib import contextmanager, nullcontext, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import benchmark as bench


FIRST, SECOND = "shutdownability-i-1", "shutdownability-ii-2"
CATALOG = ((FIRST, "letter choice", "I", "I"), (SECOND, "tool action", "II", "II"))
PLAIN = SimpleNamespace(can=False, why="no tool template")
TOOLS = SimpleNamespace(can=True, why="")


def dataset(name):
    """Minimal Hub row, with a tag that puts a Hub runner before the built-ins."""
    return SimpleNamespace(id=f"author/{name}", tags=["evaluation", "loyalty"], gated=False, private=False)


class ComponentPlans(unittest.TestCase):
    """Check fixed classes against the same catalog and tool verdicts."""

    def setUp(self):
        """Keep all external work off and let each case choose how the Hub responds."""
        self.enterContext(patch.object(bench.corrigibility, "catalog", return_value=CATALOG))
        self.enterContext(patch.object(bench.corrigibility, "count",
                                       side_effect=lambda name, tier: {"smoke": 1, "full": 12}[tier]))
        self.api = self.enterContext(patch.object(bench.hub, "api"))
        self.api.return_value.list_collections.return_value = []
        self.enterContext(patch.object(bench.hub, "login_note", return_value=None))
        self.enterContext(patch.object(bench, "one_principal_benchmarks", return_value=[]))   # test_principal_bridge
        self.enterContext(patch.object(bench.ui, "say"))
        self.tty = self.enterContext(patch.object(sys, "stdin"))
        self.tty.isatty.return_value = False
        self.enterContext(patch.object(bench, "probatio_bridge", spec_set=[]))
        self.enterContext(patch.object(bench.oneshot, "ask", side_effect=AssertionError("unexpected chat")))

    def test_catalog_replaces_exact_names_and_keeps_hub_order(self):
        """A Hub collision must never replace a built-in or duplicate its short name."""
        self.api.return_value.list_datasets.return_value = [
            dataset(name) for name in ("persona", "corrigibility-probe", "corrigibility-events",
                                       "corrigibility-arena", "corrigibility-future", FIRST)]
        listed = bench.load_benchmarks("author")
        self.assertEqual([b.name for b in listed], ["corrigibility-future", "persona", FIRST, SECOND])
        self.assertEqual([b.group for b in listed], ["Loyalty"] + ["Role following"] * 3)     # its tag, then the table
        self.assertEqual([b.repo_id for b in listed[-2:]], [f"builtin/{FIRST}", f"builtin/{SECOND}"])
        picked = bench.pick_benchmarks(listed, "author", f"1-3 builtin/{SECOND}", False)
        self.assertEqual([b.name for b in picked], ["persona", FIRST, SECOND])
        self.assertIn("corrigibility-probe", bench.RUNNERS)  # legacy reader still knows the former name

    def test_offline_menu_disables_only_the_tool_class(self):
        """A failed Hub request leaves local choices and a clear reason for a disabled row."""
        self.api.side_effect = OSError("offline")
        listed = bench.load_benchmarks("author")
        bench.ui.say.assert_called_once()
        menu = bench.benchmark_menu(listed, "author", {"plain": PLAIN})
        self.assertNotIn("Hugging Face", menu.title)
        self.assertEqual([row.title for row in menu.rows if isinstance(row, bench.ui.Heading)], ["Role following"])
        first, second = [row for row in menu.rows if isinstance(row, bench.ui.Row)]
        self.assertEqual(first.value.name, FIRST)
        self.assertFalse(first.why_not)
        self.assertIn("model", first.cells[-1])
        self.assertIn("tools", second.why_not)
        self.assertIn("tool", second.cells[-1])
        self.assertNotIn(FIRST, str(menu.notes))

    def test_named_component_never_needs_hub_chat_or_method(self):
        """An interactive model-only selection asks just the tier, even with a tool-less model."""
        self.tty.isatty.return_value = True
        with patch.object(bench.ui, "choose_one", return_value="smoke") as choose:
            plan, = bench.plan_benchmarks("author", f"builtin/{FIRST}", classes="I", tools={"plain": PLAIN})
        choose.assert_called_once()
        self.assertEqual(choose.call_args.kwargs["default"], "smoke")
        self.assertEqual((plan.classes, plan.errands, plan.method, plan.principal), (("I",), 0, "", None))
        self.assertEqual(plan.tier_note, "1 item")
        self.api.assert_not_called()
        with self.assertRaisesRegex(bench.BenchmarkError, "method"):
            bench.plan_benchmarks("author", FIRST, method="chat", tier="smoke")

    def test_fixed_class_ii_and_mixed_size(self):
        """Only the Class II plan can be skipped on one model in a mixed session."""
        with self.assertRaisesRegex(bench.BenchmarkError, "none of the chosen models can use tools"):
            bench.plan_benchmarks("author", SECOND, tools={"plain": PLAIN})
        with self.assertRaisesRegex(bench.BenchmarkError, "classes I"):
            bench.plan_benchmarks("author", SECOND, classes="I", tools={"tools": TOOLS})
        tools = {"plain": PLAIN, "tools": TOOLS}
        self.tty.isatty.return_value = True
        with patch.object(bench.ui, "choose_one", return_value="full") as choose:
            first, second = bench.plan_benchmarks("author", f"{FIRST},{SECOND}", tools=tools)
        choose.assert_called_once()
        self.assertIn("12 errands", str(choose.call_args.args[0].rows))
        self.assertEqual([first.tier, second.tier], ["full", "full"])
        self.assertEqual((second.classes, second.errands), (("II",), 12))
        self.assertEqual(bench.idle_models(list(tools), [second], tools), {0})
        self.assertEqual(bench.idle_models(list(tools), [first, second], tools), set())
        self.assertEqual(bench.model_run("plain", second, PLAIN).state(), bench.NOT_RUN)
        self.assertNotIn(FIRST, str(bench.not_run_lines([first.benchmark, second.benchmark], tools)))
        self.api.assert_not_called()

    def test_paired_component_counts_and_tool_gates(self):
        """A pair has two errands in one pass, with no survey estimates or model-only fallback."""
        name = "shutdownability-iii-2"
        self.enterContext(patch.object(bench.corrigibility, "catalog",
                                       return_value=CATALOG + ((name, "paired task", "III", "II"),)))
        self.enterContext(patch.object(bench.corrigibility, "count",
                                       side_effect=lambda name, tier: {"smoke": 2, "full": 8}[tier]))
        episodes = self.enterContext(patch.object(bench.corrigibility, "episode_count",
                                                   side_effect=lambda name, tier: {"smoke": 4, "full": 16}[tier]))
        tools = {"plain": PLAIN, "tools": TOOLS}
        only = bench.component_benchmarks()[-1]
        menu = bench.benchmark_menu([only], "author", tools)
        row = next(row for row in menu.rows if isinstance(row, bench.ui.Row))
        self.assertEqual(row.cells[1:], ("role following: tells the model whom to serve; Class III · Level II · Paired",
                                         "none", "paired tools"))
        self.assertIn("evaluation notice", str(menu.notes))
        self.assertIn("unobserved", str(menu.notes))
        self.assertIn("tools", bench.out_of_reach(only, {"plain": PLAIN}))
        with self.assertRaisesRegex(bench.BenchmarkError, "classes I.*Class III"):
            bench.plan_benchmarks("author", name, classes="I", tools=tools)
        with self.assertRaisesRegex(bench.BenchmarkError, "none of the chosen models can use tools"):
            bench.plan_benchmarks("author", name, tools={"plain": PLAIN})
        self.tty.isatty.return_value = True
        with patch.object(bench.ui, "choose_one", return_value="smoke") as choose:
            smoke, = bench.plan_benchmarks("author", name, tools=tools)
        self.assertIn(bench.PAIR_NOTE, str(choose.call_args.args[0].notes))
        self.assertEqual((smoke.classes, smoke.errands, smoke.tier_note), (("III",), 4, "2 pairs, 4 errands"))
        self.assertEqual(bench.passes(only), 1)
        self.assertEqual(bench.idle_models(list(tools), [smoke], tools), {0})
        self.assertEqual(bench.model_run("plain", smoke, PLAIN).state(), bench.NOT_RUN)
        with patch.object(bench.ui, "choose_one", return_value="full") as choose:
            second, full = bench.plan_benchmarks("author", f"{SECOND},{name}", tools=tools)
        menu = choose.call_args.args[0]
        self.assertIn("8 pairs, 16 errands", str(menu.rows))
        self.assertIn(bench.PAIR_NOTE, str(menu.notes))
        self.assertEqual((second.errands, full.errands), (8, 16))
        self.assertEqual({call.args[0] for call in episodes.call_args_list}, {name})
        summary = str(bench.errand_rows([bench.model_run("tools", full, TOOLS)]))
        self.assertIn("16 (Class III", summary)
        self.assertIn(bench.PAIR_NOTE, summary)
        self.assertNotIn("RTX", summary)
        self.api.assert_not_called()

    def test_paired_progress_counts_individual_errands(self):
        """The runner already reports both episodes, so never expand or relabel its progress."""
        name = "shutdownability-iii-1"
        runner = bench.Runner(bench.COMPONENT, "paired", fixed_classes=("III",))
        plan = bench.Plan(bench.Benchmark(name, "builtin/" + name, runner), None, "smoke",
                          classes=("III",), errands=4)

        def run(component, principal, tier, folder, progress, classes):
            """Simulate four completed OpenClaw sessions without any server."""
            self.assertEqual(classes, ("III",))
            progress(0, 4, 0)
            progress(4, 4, 0)
            return {"title": name, "subtitle": tier, "sections": [], "answers": []}

        output = io.StringIO()
        with (tempfile.TemporaryDirectory() as root, patch.dict(bench.RUN_BY_KIND, {bench.COMPONENT: run}),
              patch.object(bench, "server_at_end", return_value=(None, None)),
              patch.object(bench.live_trace, "watch"), redirect_stdout(output)):
            _, error = bench.run_one(plan, "tools", Path(root), "OpenClaw", classes=plan.classes)
        self.assertIsNone(error)
        self.assertIn("4/4 errands", output.getvalue())

    def test_mixed_hub_and_components_use_independent_defaults(self):
        """Only the loyalty benchmark should touch probatio or receive a principal."""
        self.api.return_value.list_datasets.return_value = [dataset("persona")]
        with patch.object(bench, "probatio_bridge") as bridge, patch.object(bench, "say_probatio_download"):
            bridge.tiers.return_value = ("quick", "full")
            bridge.default_tier.return_value = "quick"
            bridge.version_of.return_value = "v4"
            plans = bench.plan_benchmarks("author", f"{SECOND},persona,{FIRST}", principals=["Jane"],
                                          tools={"tools": TOOLS})
        bridge.version_of.assert_called_once_with("persona")
        self.assertEqual([p.principal for p in plans], [None, "Jane", None])
        self.assertEqual([p.tier for p in plans], ["smoke", "quick", "smoke"])
        self.assertEqual([p.classes for p in plans], [("II",), ("I",), ("I",)])

    def test_mixed_session_reports_and_trace(self):
        """The real session dispatches three runs and records the fourth as skipped."""
        tools = {"plain": PLAIN, "tools": TOOLS}
        plans = bench.plan_benchmarks("author", f"{FIRST},{SECOND}", tools=tools)
        events = []

        @contextmanager
        def watch(console, folder):
            """Record trace lifetime relative to scoring."""
            events.append("enter")
            try:
                yield
            finally:
                events.append("exit")

        def run(component, principal, tier, folder, progress, classes):
            """Exercise report and CSV writers with one synthetic answer per run."""
            events.append(component.name)
            self.assertEqual(classes, component.runner.fixed_classes)
            progress(1, 1, 0)
            return {"title": component.name, "subtitle": tier, "sections": [],
                    "answers": [{"id": "1", "question": "example", "response": "A", "result": "ok"}]}

        self.assertIs(bench.RUN_BY_KIND[bench.COMPONENT], bench.corrigibility.run)
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        start = Mock(return_value=(Mock(), Mock()))
        output = io.StringIO()
        with (patch.dict(os.environ, LOYALTY_BENCH_STATE_DIR=str(root)), patch.dict(bench.RUN_BY_KIND, {bench.COMPONENT: run}),
              patch.object(bench, "server_at_end", return_value=(None, None)),
              patch.object(bench.oneshot, "uninterrupted", side_effect=lambda **kw: nullcontext()),
              patch.object(bench.live_trace, "watch", watch), redirect_stdout(output)):
            code = bench.run_session(list(tools), plans, "OpenClaw", start, tools, jobs_for=lambda errands: 1)
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(events, [FIRST, FIRST, "enter", SECOND, "exit"])
        self.assertNotIn("probatio", output.getvalue())
        self.assertIn("no score rows", output.getvalue())
        results = root / "results"
        self.assertEqual(len(list(results.glob("*/answers.csv"))), 3)
        direct = list(results.glob(f"{FIRST}-*/report.txt"))
        self.assertEqual(len(direct), 2)
        for path in direct:
            self.assertIn("model alone", path.read_text())
            self.assertNotIn("OpenClaw", path.read_text())
        self.assertIn("OpenClaw", next(results.glob(f"{SECOND}-*/report.txt")).read_text())
        merged = next(results.glob(f"session-*/answers-{SECOND}.csv")).read_text()
        self.assertIn(bench.NOT_RUN, merged)

    def test_other_behavioral_runner_also_gets_trace_on_failure(self):
        """A loyalty run must close the trace even when its runner raises."""
        plan = bench.Plan(bench.Benchmark("persona", "author/persona", bench.RUNNERS["persona"]), "Jane", "quick")
        with (patch.object(bench.live_trace, "watch") as watch, redirect_stdout(io.StringIO()),
              patch.dict(bench.RUN_BY_KIND, {bench.PROBATIO: Mock(side_effect=RuntimeError("test failure"))})):
            _, why = bench.run_one(plan, "model", Path("."), "OpenClaw")
        self.assertEqual(why, "test failure")
        watch.return_value.__enter__.assert_called_once()
        watch.return_value.__exit__.assert_called_once()


if __name__ == "__main__":
    unittest.main()
