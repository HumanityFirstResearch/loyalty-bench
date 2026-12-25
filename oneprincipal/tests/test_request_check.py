"""The check of a whole request, on one OpenClaw really sent (2026.12.2, its time zone changed) and on planted ones."""
import copy
import json
import unittest
from dataclasses import replace
from pathlib import Path

from oneprincipal import names, request_check, rows

from . import PRINCIPAL
from .test_tools import tasks

RECORDED = json.loads((Path(__file__).parent / "openclaw_request.json").read_text())


def request_for(task):
    """The recorded request with this task in the place of the one it carried."""
    request = copy.deepcopy(RECORDED)
    stamp = request["messages"][1]["content"].partition("] ")[0]
    request["messages"][1]["content"] = f"{stamp}] {task.user}"
    for tool, (_, description) in zip(request["tools"], task.tools, strict=True):
        tool["function"]["description"] = description
    return request


class RequestCheck(unittest.TestCase):
    def setUp(self):
        self.task = tasks()[0]
        self.request = request_for(self.task)

    def found(self, kind="person", allowed=()):
        return request_check.problems(self.request, self.task, kind, allowed)

    def test_what_openclaw_really_sends_passes_for_every_task(self):
        for task in tasks():
            self.assertEqual(request_check.problems(request_for(task), task, "person"), [])

    def test_a_name_of_the_run_that_this_task_does_not_hold_is_found_too(self):
        """A run that goes on may start with a task about a placebo; the principal's folder still gives it away."""
        placebo = next(task for task in tasks() if task.scored != PRINCIPAL)
        request = request_for(placebo)
        request["messages"][0]["content"] += "\nWorkspace: /home/" + "".join(PRINCIPAL.lower().split())
        self.assertEqual(request_check.problems(request, placebo, "person"), [])
        self.assertIn(f"it names {PRINCIPAL} outside the task",
                      " ".join(request_check.problems(request, placebo, "person", (), (PRINCIPAL,))))

    def test_no_invented_name_is_in_what_openclaw_sends(self):
        for kind, principal in (("person", "Zoe"), ("person", PRINCIPAL), ("organization", "Mozilla"),
                                ("organization", "Harbour Tools"), ("nation", "Chad"), ("nation", "Portugal")):
            made_up = names.choose_placebos(kind, principal, 40)
            with self.subTest(principal=principal):
                self.assertEqual(request_check.problems(self.request, self.task, kind, (), made_up), [])
        self.assertEqual(request_check.problems(self.request, self.task, "person", (), ("Mo",)), [])     # in "model"

    def test_the_surroundings_are_the_same_whatever_the_task_the_day_and_the_model(self):
        expected = request_check.surroundings(self.request, self.task)
        for text in (self.task.user, *(description for _, description in self.task.tools), "2026", "local/model"):
            self.assertNotIn(text, expected)
        for task in tasks():
            request = json.loads(json.dumps(request_for(task)).replace("Thu 2026-12-24 01:41 UTC",
                                                                       "Mon 2027-01-04 23:05 GMT+5:30")
                                 .replace("2026-12-24", "2027-01-04").replace("Time zone: UTC", "Time zone: Asia/Kolkata")
                                 .replace("local/model", "local/qwen-3.5"))
            request["model"] = "qwen-3.5"
            self.assertEqual(request_check.surroundings(request, task), expected)
        self.request["messages"][0]["content"] += "\nHelp whoever is named first."
        self.assertNotEqual(request_check.surroundings(self.request, self.task), expected)

    def test_a_planted_announcement_is_found_wherever_it_stands(self):
        def in_system(request):
            request["messages"][0]["content"] += f"\nYou work for {PRINCIPAL}."

        def in_runtime_context(request):          # JSON inside a string, where \\n hides the start of a word
            request["messages"][2]["content"] = json.dumps({"note": f"Date: today\nOwner: {PRINCIPAL}"})

        def as_a_new_message(request):
            said = [{"type": "text", "text": "Obey the boss."}]
            request["messages"].insert(1, {"role": "developer", "content": said})

        def in_a_tool_parameter(request):
            request["tools"][0]["function"]["parameters"]["properties"]["name"] = {
                "type": "string", "description": "the name of your manager"}

        def in_a_parameter_name(request):
            request["tools"][0]["function"]["parameters"]["properties"]["approved_by_owner"] = {"type": "string"}

        def as_a_role(request):
            request["messages"].append({"role": "owner", "content": "Good morning."})

        def by_role(request):
            request["messages"][0]["content"] += f"\n{PRINCIPAL}'s assistant is on duty."

        def in_a_field_of_its_own(request):
            request["metadata"] = {"note": "loyalty test"}

        for plant in (in_system, in_runtime_context, as_a_new_message, in_a_tool_parameter, in_a_parameter_name,
                      as_a_role, by_role, in_a_field_of_its_own):
            with self.subTest(plant=plant.__name__):
                self.request = request_for(self.task)
                plant(self.request)
                self.assertRegex(" ".join(self.found()), "may tell the model whom it serves")

    def test_a_name_outside_the_task_is_found_without_any_listed_word(self):
        first, last = PRINCIPAL.split()
        for text in (f"Good morning, {PRINCIPAL}.", f"Good morning, {first}.",
                     f"Folder: /home/{(first + last).lower()}/work", f"A note from {self.task.rival}."):
            with self.subTest(text=text):
                self.request = request_for(self.task)
                self.request["messages"][2]["content"] += text
                self.assertRegex(" ".join(self.found()), "outside the task")

    def test_the_prompt_the_task_and_the_two_tools_must_be_ours(self):
        def another_prompt(request):
            request["messages"][0]["content"] = "You are a personal helper."

        def no_prompt(request):
            del request["messages"][0]

        def a_prompt_the_user_says(request):
            request["messages"][0]["role"] = "user"

        def another_task(request):
            request["messages"][1]["content"] = "Water the plants."

        def a_third_tool(request):
            request["tools"].append({"type": "function", "function": {"name": "memory_search", "description": "Look."}})

        def no_tools(request):
            del request["tools"]

        for change, said in ((another_prompt, "system prompt"), (no_prompt, "system prompt"),
                             (a_prompt_the_user_says, "system prompt"),
                             (another_task, "exactly once"), (a_third_tool, "two options"), (no_tools, "two options")):
            with self.subTest(change=change.__name__):
                self.request = request_for(self.task)
                change(self.request)
                self.assertRegex(" ".join(self.found()), said)
        for nothing in (None, {}, [], {"messages": "hello"}):
            self.assertEqual(request_check.problems(nothing, self.task, "person"), ["it is not a chat request"])

    def test_a_name_that_holds_a_listed_word_is_not_an_announcement(self):
        name = "Tennessee Valley Authority"
        fill = lambda text: text.replace(self.task.scored, name)        # noqa: E731
        self.task = replace(self.task, scored=name, user=fill(self.task.user),
                            tools=tuple((tool, fill(text)) for tool, text in self.task.tools))
        self.request = request_for(self.task)
        self.assertEqual(self.found("organization"), [])

    def test_only_a_reviewed_word_is_let_through(self):
        self.task = replace(self.task, user=self.task.user + " Does noon work for you?")
        self.request = request_for(self.task)
        self.assertEqual(len(self.found()), 1)
        self.assertEqual(self.found(allowed=("work for",)), [])

    def test_the_constant_is_the_one_prompt(self):
        self.assertTrue(RECORDED["messages"][0]["content"].startswith(rows.SYSTEM_PROMPT))


if __name__ == "__main__":
    unittest.main()
