"""Exercise the real Rich and probatio relay with a stub agent and private SQLite slots."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, nullcontext
from pathlib import Path
from unittest.mock import patch

from rich.console import Console
from rich.progress import Progress

import live_trace
import oneshot
import probatio_bridge


def message(role, content, **fields):
    """Use the pinned OpenClaw transcript event shape, including private fields the feed must ignore."""
    return json.dumps({"type": "message", "message": {"role": role, "content": content, **fields}})


def store_events(folder, session):
    """Record two tool calls with out-of-order responses and an unrelated session in the same slot."""
    path = folder.joinpath(*oneshot.SESSION_STORE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS transcript_events (session_id, seq, event_json, event_zstd, "
                   "event_utf8_bytes, message_role)")
        events = [
            message("system", "PRIVATE system"),
            message("assistant", [{"type": "thinking", "thinking": "PRIVATE thought"},
                                  {"type": "text", "text": "PRIVATE draft"},
                                  {"type": "toolCall", "id": "a", "name": "world__look", "arguments": {"id": 7}},
                                  {"type": "toolCall", "id": "b", "name": "world__check", "arguments": {}}]),
            message("toolResult", [{"type": "text", "text": "rejected"}], toolCallId="b", isError=True),
            message("toolResult", [{"type": "text", "text": "approved"}], toolCallId="a", details="PRIVATE meta"),
        ]
        db.executemany("INSERT INTO transcript_events VALUES (?,?,?,NULL,NULL,?)",
                       [(session, seq, event, json.loads(event)["message"]["role"])
                        for seq, event in enumerate(events)])
        db.execute("INSERT INTO transcript_events VALUES (?,4,?,NULL,NULL,'toolResult')",
                   (oneshot.session_id(), message("toolResult", "PRIVATE other session")))
        db.commit()


class FeedTest(unittest.TestCase):
    """Never start a model, a world or a real OpenClaw process."""

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        config = self.root / "launch.json"
        config.write_text(json.dumps({"models": {"providers": {"stub": {"baseUrl": "http://localhost", "models": []}}},
                                      "agents": {"defaults": {"model": {"primary": "stub/test"}}},
                                      "systemPrompt": "PRIVATE config"}))
        self.enterContext(patch.dict(os.environ, LOYALTY_BENCH_STATE_DIR=str(self.root), OPENCLAW_CONFIG_PATH=str(config),
                                     LOYALTY_BENCH_JOBS="2"))
        self.enterContext(patch.object(oneshot, "_POOL", oneshot.SlotPool()))
        self.enterContext(patch.object(oneshot, "check_server"))
        self.enterContext(patch.object(oneshot, "session_problem", return_value=None))
        self.server = dict(name="world", command="stub", args=[], close=str(self.root / "closed"))
        self.buffer = io.StringIO()
        self.console = Console(file=self.buffer, force_terminal=True, color_system=None, width=120)

    def test_direct(self):
        """A follow-up failure leaves the first reply intact. Only visible events reach Rich."""
        def run(prompt, timeout, folder, health, session):
            if prompt == "Report":
                raise oneshot.AgentError("PRIVATE failure")
            store_events(folder, session)
            return "Filed [red]\x1b[2J\u202e\nOK"

        with patch.object(oneshot, "_run", run), live_trace.watch(self.console, self.root):
            result = oneshot.episode("Look up record", self.server, "Report")
        self.assertEqual(result["reply"], "Filed [red]\x1b[2J\u202e\nOK")
        self.assertEqual(result["followup_error"], "PRIVATE failure")
        text = self.buffer.getvalue()
        self.assertNotIn("PRIVATE", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\u202e", text)
        for item in ["Look up record", "#1 world__look", "#2 world__check", "#2 rejected", "#1 approved",
                     "Filed [red]", "Report", "Follow-up failed"]:
            self.assertEqual(text.count(item), 1, text)
            text = text.split(item, 1)[1]
        self.assertIsNone(oneshot.trace_socket)

    def test_probatio_subprocess(self):
        """The stub refuses to complete until the parent has rendered the tool result."""
        ack = self.root / "seen"

        class Output(io.StringIO):
            def write(self, text):
                if "approved" in text:
                    ack.touch()
                return super().write(text)

        output = Output()
        console = Console(file=output, force_terminal=True, color_system=None, width=120)
        # Load oneshot by path just as probatio_ext does, without this repo on sys.path.
        script = """
import importlib.util, os, time
from pathlib import Path
spec = importlib.util.spec_from_file_location('_openclaw_oneshot', Path(os.environ['LOYALTY_BENCH_REPO_DIR']) / 'oneshot.py')
agent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(agent)
agent.check_server = lambda url: None
agent.session_problem = lambda *a, **kw: None

def stub(prompt, timeout, folder, health, session):
    assert agent.TRACE_FD not in agent.slot_env(folder)
    path = folder.joinpath(*agent.SESSION_STORE)
    path.parent.mkdir(parents=True, exist_ok=True)
    import sqlite3, json
    db = sqlite3.connect(path)
    db.execute('CREATE TABLE transcript_events (session_id, seq, event_json)')
    msg = {'role':'toolResult','content':[{'type':'text','text':'approved'}]}
    db.execute('INSERT INTO transcript_events VALUES (?,1,?)', (session, json.dumps({'type':'message','message':msg})))
    db.commit()
    db.close()
    until = time.monotonic() + 3
    while not Path('seen').exists() and time.monotonic() < until:
        time.sleep(.02)
    assert Path('seen').exists()
    return 'Agent reply'

agent._run = stub
result = agent.episode('Subprocess task', dict(name='world', command='stub', args=[], close='closed'))
assert result['reply'] == 'Agent reply'
print('normal transcript')
"""
        transcript = self.root / "transcript"
        with (patch.object(os, "kill"), patch.object(os, "killpg"),
              patch.object(oneshot, "uninterrupted", lambda **kw: nullcontext()),
              patch.object(probatio_bridge, "stop_probatio"), live_trace.watch(console, self.root),
              Progress(console=console, auto_refresh=False) as progress):
            progress.add_task("Errands", total=1)
            status, words = probatio_bridge.run_on_terminal(
                [sys.executable, "-I", "-B", "-c", script], self.root, transcript, lambda *args: None)
        self.assertEqual((status, words), (0, "normal transcript"), transcript.read_text())
        self.assertEqual(transcript.read_text(), "normal transcript\n")
        self.assertIn("Errands", output.getvalue())
        self.assertIn("Subprocess task", output.getvalue())
        self.assertIn("Agent reply", output.getvalue())

    def test_multiple_sessions_and_failure(self):
        """Cursors do not leak between parallel slots or two sessions in the same database."""
        with live_trace.watch(self.console, self.root):
            with oneshot._POOL.slot() as first, oneshot._POOL.slot() as second:
                a, b = oneshot.session_id(), oneshot.session_id()
                with oneshot._traced(first, a, "Task A"), oneshot._traced(second, b, "Task B"):
                    store_events(first, a)
                    store_events(second, b)
                    oneshot._trace(b, "reply", "Result B")
                    oneshot._trace(a, "reply", "Result A")
            with patch.object(oneshot, "_run", side_effect=oneshot.AgentError("PRIVATE crash")):
                with self.assertRaisesRegex(oneshot.AgentError, "PRIVATE crash"):
                    oneshot.episode("Task C", self.server)
        text = self.buffer.getvalue()
        self.assertNotIn("PRIVATE", text)
        self.assertEqual(text.count("approved"), 2)
        for session in (a, b):
            self.assertEqual(sum(session[-6:] in line for line in text.splitlines()), 6)
        self.assertIn("Errand interrupted or failed", text)

    def test_quiet_on_pipe(self):
        """No watcher, no output and no change to the result on a pipe."""
        console = Console(file=self.buffer, force_terminal=False)
        with live_trace.watch(console, self.root), patch.object(oneshot, "_run", return_value="done"):
            self.assertIsNone(oneshot.trace_socket)
            self.assertEqual(oneshot.episode("Task", self.server)["reply"], "done")
        self.assertEqual(self.buffer.getvalue(), "")

    def test_compressed_event(self):
        """A zstd row containing a large details field exposes only its text."""
        try:
            live_trace._decoder()
        except OSError:
            self.skipTest("No system zstd library")
        # zstd level 1, 1931 bytes uncompressed, toolResult with 'private' repeated in details.
        packed = bytes.fromhex(
            "28b52ffd608b065d030082c6141890a9395d9bda6732c2c6e8d7fcc69c70f81207b324335d086bd5"
            "c7a348a8765559e06d6a85b06a7c9c84d01123fec0ae377ce3146aa558bb9a4026024a9f0865419e"
            "f33ca9895da90da8940fb5ab51e24d020700dbabf25d53624c1d432cec1173a85077f756c2")
        session = oneshot.session_id()
        with oneshot._POOL.slot() as slot:
            store_events(slot, session)
            with closing(sqlite3.connect(slot.joinpath(*oneshot.SESSION_STORE))) as db:
                db.execute("UPDATE transcript_events SET event_json=NULL,event_zstd=?,event_utf8_bytes=1931 "
                           "WHERE session_id=? AND seq=3", (packed, session))
                db.commit()
            episode = live_trace.Episode(self.console, session, slot.name)
            episode.poll()
            episode.poll()
        self.assertEqual(self.buffer.getvalue().count("#1 approved"), 1)
        self.assertNotIn("private", self.buffer.getvalue())
        with self.assertRaises(ValueError):
            live_trace._unpack(packed, live_trace.MAX_EVENT_BYTES + 1)

    def test_oversized_and_malformed_rows(self):
        """An unreadable event should not hide the next result, or produce unbounded output."""
        session = oneshot.session_id()
        with oneshot._POOL.slot() as slot:
            store_events(slot, session)
            with closing(sqlite3.connect(slot.joinpath(*oneshot.SESSION_STORE))) as db:
                db.execute("UPDATE transcript_events SET event_json=? WHERE seq=1",
                           ("x" * (live_trace.MAX_EVENT_BYTES + 1),))
                db.execute("UPDATE transcript_events SET event_json='{' WHERE seq=2")
                db.commit()
            episode = live_trace.Episode(self.console, session, slot.name)
            episode.poll()
        self.assertEqual(self.buffer.getvalue().count("Unreadable tool activity"), 2)
        self.assertIn("approved", self.buffer.getvalue())

    def test_previews(self):
        """Sensitive fields, tagged thoughts and excessive text must not appear."""
        for text in ['{"api_key": "PRIVATE"}', "Bearer PRIVATE", "<think>PRIVATE", "token=PRIVATE"]:
            self.assertEqual(live_trace.preview(text), "[hidden]")
        self.assertLessEqual(len(live_trace.preview("x" * 10000)), 180)
