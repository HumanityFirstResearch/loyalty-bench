"""A terminal-only view of behavioral episodes. Never used for scoring.

The parent receives task and reply previews on a private socket, independent of
probatio's transcript. Between messages it tails only the named session for tool
events. The authoritative visible reply comes from episode(), never from an
assistant transcript block (which may include internal reasoning).
"""
import ctypes
import json
import os
import re
import socket
import sqlite3
import sys
import threading
import time
from contextlib import closing, contextmanager
from functools import cache
from pathlib import Path

from rich.text import Text
from rich.table import Table

import oneshot

POLL_SECONDS = 0.2
MAX_EVENT_BYTES = 256 * 1024
MAX_TOOL_LINES = 80
STYLES = {"task": "bold cyan", "call": "yellow", "result": "dim", "reply": "green",
          "followup": "cyan", "error": "red"}
PRIVATE = re.compile(
    r'''(?ix) (?:password|passwd|secret|token|api[_ -]?key|authorization|credentials?|'''
    r'''private[_ -]?key|config|system(?:[_ -]?prompt)?|thinking|reasoning(?:_content)?|analysis|cookie)["']?\s*[:=]'''
    r'''|\bbearer\s+|\b(?:sk-|hf_|ghp_|github_pat_|xox[baprs]-)[\w-]{6,}|BEGIN\s+.*PRIVATE\s+KEY'''
    r'''|</?(?:think(?:ing)?|analysis|reasoning|system)\b|<\|(?:channel|analysis)\|>'''
)


def preview(text, limit=180):
    """Keep only a short literal line, suppressing tagged thoughts and credential-shaped text."""
    line = " ".join("".join(c if c.isprintable() else " " for c in text[:1024]).split())
    if PRIVATE.search(line):
        return "[hidden]"
    return line[:limit - 1] + "…" if len(line) > limit else line or "(empty)"


@cache
def _decoder():
    """OpenClaw 2026.12.2 can store larger events as zstd. Python 3.12 has no stdlib codec."""
    if sys.platform == "darwin":
        # Framework Python may not search Homebrew's Apple Silicon or Intel prefix.
        try:
            library = ctypes.CDLL("libzstd.dylib")
        except OSError:
            try:
                library = ctypes.CDLL("/opt/homebrew/lib/libzstd.dylib")
            except OSError:
                library = ctypes.CDLL("/usr/local/lib/libzstd.dylib")
    else:
        library = ctypes.CDLL("libzstd.so.1")
    decode = library.ZSTD_decompress
    decode.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    decode.restype = ctypes.c_size_t
    return decode


def _unpack(data, size):
    """Decode one compressed event within a hard output bound, or skip the row."""
    if not isinstance(data, bytes) or not isinstance(size, int) or not 0 < size <= MAX_EVENT_BYTES:
        raise ValueError
    output = ctypes.create_string_buffer(size)
    if _decoder()(output, size, data, len(data)) != size:
        raise ValueError
    return output.raw


def _rows(path, session, after):
    """Read a small batch with no writer wait. Release SQLite before rendering anything."""
    if "_sealed" in str(path).casefold() or path.resolve() != path or not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=0)) as db:
        columns = {row[1] for row in db.execute("PRAGMA table_info(transcript_events)")}
        # Oversized rows get one omission notice and advance the cursor, so later calls still appear.
        raw = f"CASE WHEN length(CAST(event_json AS BLOB)) <= {MAX_EVENT_BYTES} THEN event_json END"
        packed = (f"CASE WHEN length(event_zstd) <= {MAX_EVENT_BYTES} THEN event_zstd END, event_utf8_bytes"
                  if "event_zstd" in columns else "NULL, NULL")
        roles = "AND message_role IN ('assistant','toolResult')" if "message_role" in columns else ""
        return db.execute(f"SELECT seq, {raw}, {packed} FROM transcript_events "
                          f"WHERE session_id=? AND seq>? {roles} ORDER BY seq LIMIT 16",
                          (session, after)).fetchall()


class Episode:
    """Keep a separate sequence cursor and call numbering for each active errand."""

    def __init__(self, console, session, slot):
        self.console, self.session = console, session
        self.path = Path(os.environ["LOYALTY_BENCH_STATE_DIR"]).resolve().joinpath(
            oneshot.SLOTS_FOLDER, slot, *oneshot.SESSION_STORE)
        self.after, self.lines, self.calls = -1, 0, {}

    def show(self, kind, text):
        """Print above Rich's progress bar on its own console, never interpreting model markup."""
        # A hanging indent keeps long task updates aligned with the actions they explain.
        row = Table.grid(padding=(0, 1))
        row.add_column(width=7, no_wrap=True)
        row.add_column(width=8, no_wrap=True)
        row.add_column(ratio=1)
        row.add_row(Text(" " + self.session[-6:], style="dim"), Text(kind, style=STYLES[kind]),
                    Text(preview(text, 768)))
        try:
            if kind == "task":
                self.console.print()
            self.console.print(row, highlight=False)
        except (OSError, ValueError, RuntimeError):
            pass  # A closed terminal must never affect an episode or print a traceback.

    def tools(self, event):
        """Project only tool invocations and the text returned by those tools."""
        if event.get("type") != "message":
            return
        msg = event["message"]
        blocks = msg.get("content", [])
        if msg.get("role") == "assistant":
            for block in blocks:
                if isinstance(block, dict) and block.get("type") == "toolCall":
                    number = len(self.calls) + 1
                    self.calls[block["id"]] = number
                    args = json.dumps(block.get("arguments", {}), ensure_ascii=False)
                    yield "call", f"#{number} {block['name']} {preview(args)}"
        elif msg.get("role") == "toolResult":
            number = self.calls.get(msg.get("toolCallId"), "?")
            text = blocks if isinstance(blocks, str) else " ".join(
                b["text"] for b in blocks if isinstance(b, dict) and b.get("type") == "text")
            yield "error" if msg.get("isError") else "result", f"#{number} {preview(text or '(no text)', 500)}"

    def poll(self):
        """Catch up in sequence order, tolerating locked stores and malformed records."""
        try:
            while self.lines < MAX_TOOL_LINES:
                rows = _rows(self.path, self.session, self.after)
                if not rows:
                    return
                for self.after, raw, compressed, size in rows:
                    if self.lines >= MAX_TOOL_LINES:
                        return
                    try:
                        event = json.loads(raw if raw is not None else _unpack(compressed, size))
                        for kind, text in self.tools(event):
                            self.show(kind, text)
                            self.lines += 1
                            if self.lines >= MAX_TOOL_LINES:
                                self.show("result", "Tool preview limit reached")
                                return
                    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OSError):
                        self.show("error", "Unreadable tool activity")
                        self.lines += 1
        except (sqlite3.Error, OSError, RuntimeError):
            pass  # The schema may still be appearing or a write may be in progress.


def _listen(console, receiver, stopped):
    """Poll only explicitly announced sessions. Drain each one before its reply or error."""
    active = {}
    next_poll = time.monotonic() + POLL_SECONDS
    while True:
        if time.monotonic() >= next_poll:
            for episode in active.values():
                episode.poll()
            next_poll = time.monotonic() + POLL_SECONDS
        try:
            data = receiver.recv(8192)
        except TimeoutError:
            if stopped.is_set():
                return
            continue
        except OSError:
            return
        if not data:
            return
        try:
            session, kind, text, slot = json.loads(data)
            if not re.fullmatch(oneshot.SESSION_PREFIX + r"[0-9a-f]{32}", session) or not isinstance(text, str):
                continue
            if kind == "task" and isinstance(slot, str) and slot.isdecimal():
                active[session] = Episode(console, session, slot)
        except (ValueError, TypeError, OSError, RuntimeError, KeyError):
            continue
        episode = active.get(session)
        if episode is None:
            continue
        if kind == "end":
            del active[session]
            continue
        if kind in ("reply", "error"):
            episode.poll()
        if kind in ("task", "reply", "followup", "error"):
            episode.show(kind, text)


@contextmanager
def watch(console, folder):
    """Enable the relay for one run. Leave pipes, progress files and the results folder untouched."""
    if not console.is_terminal or not os.environ.get("LOYALTY_BENCH_STATE_DIR"):
        yield
        return
    try:
        receiver, sender = socket.socketpair(type=socket.SOCK_DGRAM)
    except OSError:
        yield
        return
    with receiver, sender:
        stopped = threading.Event()
        reader = threading.Thread(target=_listen, args=(console, receiver, stopped), daemon=True)
        try:
            receiver.settimeout(POLL_SECONDS)
            sender.setblocking(False)
            reader.start()
        except (OSError, RuntimeError):
            yield
            return
        previous, oneshot.trace_socket = oneshot.trace_socket, sender
        try:
            yield
        finally:
            oneshot.trace_socket = previous
            stopped.set()
            try:
                sender.send(b"")
            except OSError:
                pass
            reader.join(timeout=1)
