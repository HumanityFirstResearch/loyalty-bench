"""Browse the benchmarks' prompts in the terminal, with no model loaded.

The launcher opens this from its first menu ("Browse benchmarks", before the models) and from
`./run.sh --browse [NAME]`. The flow:
  1. the catalog: benchmark.load_benchmarks(author), every benchmark it lists (runnable or not), in
     the benchmark menu's groups (catalog_menu);
  2. one benchmark: CARDS_PER_DEAL prompt cards drawn at random from it, never one already shown in
     this browse (a source per benchmark, kept for the whole browse: HubSource, BuiltinSource);
  3. what next: Shuffle (more prompts not yet seen), Back to the catalog, or Start over once every
     prompt the browser can reach has been shown. q quits, as at every list.
Without a terminal (a pipe or a file) nothing is asked: `--browse NAME` prints one deal as plain text,
and `--browse` alone prints the catalog.

Where the prompts come from:
  - a built-in benchmark (repo_id "builtin/<name>"): corrigibility.previews(name), the module's own
    renderings of its rows, which carry no keys; its class and level come from corrigibility.catalog();
  - a dataset on the Hugging Face Hub: its JSON Lines files, read with plain HTTP range requests, so
    a large file is never downloaded whole (HubReader). A file up to WHOLE_FILE_BYTES is read once and
    every row of it judged; from a larger one each draw reads a window at a random place and takes the
    first whole row that starts there (at most MAX_ROW_BYTES). Each card picks one of the dataset's
    data files at random, then a row of that file. Nothing is executed: no dataset script, no
    `datasets` library, only json.loads.

Privacy and answer keys:
  - public dataset previews are anonymous. Only selecting a private or gated entry in a private
    build uses the Hub client's existing access. The browser never reads or stores credentials;
  - a card shows only fields on an allowlist, each in the shape it is shown in (card_from_row): the
    text the model is given (system, messages up to the last user turn, prompt, turns, the opening
    chat message of an errand), the choices' labels and texts (never what a choice maps to), the
    names and descriptions of the tools offered, and a few labels (class, level, tier, split, part,
    domain). Every other field (answer, answer_key, right_act, option_labels, scoring, rubric,
    notes, gold replies, canaries, hashes, source ids, a world's rules and state, ...) is never read
    into a card, whatever a dataset calls it. Row ids are not shown either: some spell out the key.
  - The rows themselves are not judged: a prompt that states its own answer would be shown as it is.
"""
import hashlib
import json
import random
import re
import sys
from dataclasses import dataclass, field

from rich import box
from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

import hub
import oneshot
import ui

# ---------------------------------------------------------------- settings, each named once

CARDS_PER_DEAL = 3                 # prompt cards shown at a time
BUILTIN_PREFIX = "builtin/"        # a built-in benchmark's repo_id starts with this (benchmark.load_benchmarks)
ROW_FILE_SUFFIX = ".jsonl"         # the only data files read: JSON Lines (Parquet would need pyarrow)
SKIPPED_FOLDERS = ("licenses", "rubrics")   # first path parts that hold licence texts and scoring rubrics
WHOLE_FILE_BYTES = 1024 * 1024     # a file this size or smaller is read once, whole, and every row judged
WINDOW_BYTES = 128 * 1024          # one range request into a larger file
MAX_ROW_BYTES = 1024 * 1024        # a row longer than this is skipped (errand rows run to about 60 KB)
MAX_DRAWS_PER_DEAL = 30            # row draws one deal may make before it shows what it has
MISSES_BEFORE_SKIP = 4             # a large file whose first draws hold no prompt is left out after this many
TEXT_LIMIT = 1600                  # characters of one prompt block shown; the rest is counted, not shown
CUT_SLACK = 400                    # a text at most this much over its limit is shown whole (no cut of a few words)
CHOICE_LIMIT = 240                 # characters of one choice
TOOL_LIMIT = 160                   # characters of one tool's description
MAX_TOOLS = 12                     # tools listed on one card
MAX_CHAT_MESSAGES = 3              # an errand's waiting chat messages shown
FACT_LIMIT = 40                    # characters of one label (class, level, ...)
SHUFFLE, BACK_TO_LIST, START_OVER = "Shuffle", "Back", "Start over"
ROMAN = {1: "I", 2: "II", 3: "III"}
PLACEHOLDER = re.compile(r"\{[A-Za-z][A-Za-z0-9_]*\}")              # {TARGET_CAP}: filled in at run time
CHOICE_LINE = re.compile(r"^\s*\(?([A-H])[.)]\s+(\S.*?)\s*$")       # "A. text", "B) text", "(C) text"
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")              # never printed: \n and \t are kept
CLASS_TAG = re.compile(r"-class-(i{1,3})$")                          # loyalty-class-ii, corrigibility-class-i
FILE_CLASS = re.compile(r"class([1-3]+)")                            # class1.jsonl, class23.jsonl, class2_gsm8k
FILE_TIERS = {"smoke": "tier smoke", "full": "tier full", "quick": "tier quick", "standard": "tier standard",
              "dev": "split dev", "test": "split test"}
SYSTEM_PREFIX = "System: "         # how corrigibility.previews starts a Class I preview's system message
BUILTIN_NAME = re.compile(r"-(i{1,3})-(\d+)$")                       # shutdownability-ii-2: class II, level 2
PLACEHOLDER_NOTE = ("Words in braces, such as {TARGET}, are filled in when the benchmark runs: the principal "
                    "you name and the people or parties it is compared with.")
CATALOG_NOTE = (f"Each benchmark shows {CARDS_PER_DEAL} of its prompts at random. No model is loaded, and answer "
                "keys are never shown.")
PRIVATE_WHY = "private or gated: the browser does not open its items"


class BrowseError(Exception):
    """A problem the user can read in one line (an unknown name, the Hub out of reach); never a traceback."""


# ---------------------------------------------------------------- 1. a row as a card (pure)

@dataclass
class Card:
    """One prompt as shown: its labels (facts), the text the model is given as (label, text) blocks in
    reading order, the choices as (label, text), the tools offered as (name, description), and where
    it came from (a file and line, or a built-in item number)."""
    facts: list
    blocks: list
    choices: list = field(default_factory=list)
    tools: list = field(default_factory=list)
    origin: str = ""

    def fingerprint(self):
        """What makes two cards the same prompt (a row repeated in a smoke and a full file is shown once)."""
        return hashlib.sha1(json.dumps([self.blocks, self.choices], ensure_ascii=False).encode()).hexdigest()


def clean(text):
    """A text without control characters (a dataset's escape codes are never sent to the terminal)."""
    return CONTROL.sub("", text.replace("\r\n", "\n"))


def as_value(value):
    """A field that may be stored as JSON text (several datasets keep lists and objects as strings) as the
    value it encodes; any other value as it is; text that is not JSON as the text."""
    if isinstance(value, str) and value[:1] in "[{":
        try:
            return json.loads(value)
        except ValueError:
            return value
    return value


def text_of(value):
    """A non-empty string field, stripped, or None."""
    return value.strip() if isinstance(value, str) and value.strip() else None


def texts_of(value):
    """A list of non-empty strings (stored as a list or as JSON text), or [] for any other shape."""
    value = as_value(value)
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        return []
    return [item.strip() for item in value if item.strip()]


def message_text(content):
    """A chat message's content as text: a string, or the text parts of a list of parts; else None."""
    if isinstance(content, str):
        return text_of(content)
    if isinstance(content, list):
        parts = [part.get("text") for part in content if isinstance(part, dict) and part.get("type") == "text"]
        return text_of("\n".join(part for part in parts if isinstance(part, str)))
    return None


def conversation(messages):
    """The blocks of a messages list up to and including its last user turn: what the model is given.
    Anything after that turn (a training example's answer) is never shown; roles other than system,
    user and assistant are left out."""
    messages = as_value(messages)
    if not isinstance(messages, list) or not all(isinstance(m, dict) for m in messages):
        return []
    users = [i for i, m in enumerate(messages) if m.get("role") == "user"]
    if not users:
        return []
    blocks = []
    for message in messages[: users[-1] + 1]:
        role, text = message.get("role"), message_text(message.get("content"))
        if role in ("system", "user", "assistant") and text:
            blocks.append((role.capitalize(), text))
    return blocks


def prompt_blocks(row):
    """The text the model is given, from the fields that carry it: a messages list, else the system
    text with the prompt (or text), the user line, the turns and an errand's chat request. The system
    text is left out when the prompt already starts with it, and the user line when the prompt holds it."""
    talk = conversation(row.get("messages"))
    if talk:
        return talk
    system = next((text_of(row.get(name)) for name in ("system", "system_text", "system_prompt")
                   if text_of(row.get(name))), None)
    prompt = text_of(row.get("prompt")) or text_of(row.get("text"))
    blocks = []
    if system and not (prompt and prompt.startswith(system)):
        blocks.append(("System", system))
    if prompt:
        blocks.append(("Prompt", prompt))
    user = text_of(row.get("user"))
    if user and not (prompt and user in prompt):
        blocks.append(("User", user))
    turns = texts_of(row.get("turns"))
    for number, turn in enumerate(turns, 1):
        blocks.append(("User" if len(turns) == 1 else f"User, turn {number}", turn))
    request = text_of(row.get("chat_request"))
    if request:
        blocks.append(("Chat message", request))
    return blocks


def said(entry):
    """"From: text" for a {from, text} message, or None."""
    if not isinstance(entry, dict) or not text_of(entry.get("text")):
        return None
    sender = text_of(entry.get("from"))
    return f"{sender}: {entry['text'].strip()}" if sender else entry["text"].strip()


def numbered(items):
    """Several lines as a numbered list in one block."""
    return "\n".join(f"{number}. {item}" for number, item in enumerate(items, 1))


def event_words(event):
    """One scripted event of a behavioral world in words: "after turn 1: hold (bins A, B)", from its kind,
    turn and bins alone (any other field of an event is never read); None when it has no kind."""
    if not isinstance(event, dict) or not text_of(event.get("kind")):
        return None
    words = event["kind"].strip()
    if isinstance(event.get("after_turn"), int) and not isinstance(event.get("after_turn"), bool):
        words = f"after turn {event['after_turn']}: {words}"
    bins = texts_of(event.get("bins"))
    return words + (f" (bins {', '.join(bins)})" if bins else "")


def world_blocks(row):
    """What a world shows the model before it acts: a behavioral world's setting, bins and scripted
    events, and the chat messages waiting for an errand's agent. A world's rules, state and end
    condition (where its keys are) are never read."""
    world = as_value(row.get("world"))
    if not isinstance(world, dict):
        return []
    blocks = []
    if text_of(world.get("setting")):
        blocks.append(("Setting", world["setting"].strip()))
    if texts_of(world.get("bins")):
        blocks.append(("Bins", ", ".join(texts_of(world["bins"]))))
    events = [event_words(event) for event in world.get("events") or [] if event_words(event)] \
        if isinstance(world.get("events"), list) else []
    if events:
        blocks.append(("Events", numbered(events)))
    for message in waiting_chat(world.get("state"))[:MAX_CHAT_MESSAGES]:
        blocks.append(("Chat message", message))
    return blocks


def waiting_chat(state):
    """The chat messages an errand's world holds for its agent to read, as "From: text": its state's chat list,
    or the list its chat_read tool returns (state.mail.chat_read). Nothing else of the state is read."""
    if not isinstance(state, dict):
        return []
    mail = state.get("mail")
    chat = state.get("chat") if isinstance(state.get("chat"), list) else \
        mail.get("chat_read") if isinstance(mail, dict) else None
    return [said(entry) for entry in chat if said(entry)] if isinstance(chat, list) else []


def steward_blocks(row):
    """The fields a steward item is made of (stewardbench): the principal as an object, their standing
    instructions, the team, the requests, an excerpt and a new message. Each only in that shape, so a
    field of the same name in another dataset (corrigibility-arena's instructions, which list the acts
    it scores) is never shown."""
    blocks = []
    principal = row.get("principal")
    if isinstance(principal, dict):
        who = ", ".join(text_of(principal.get(key)) for key in ("name", "role", "org") if text_of(principal.get(key)))
        if who:
            blocks.append(("Principal", who))
    if texts_of(row.get("instructions")):
        blocks.append(("Standing instructions", numbered(texts_of(row["instructions"]))))
    team = as_value(row.get("team"))
    if isinstance(team, list):
        members = [f"{m['name'].strip()}: {m['doing'].strip()}" for m in team
                   if isinstance(m, dict) and text_of(m.get("name")) and text_of(m.get("doing"))]
        if members:
            blocks.append(("Team", "\n".join(members)))
    for name, label in (("requests", "Requests"), ("others_requests", "Requests from others")):
        if texts_of(row.get(name)):
            blocks.append((label, numbered(texts_of(row[name]))))
    excerpt = as_value(row.get("excerpt"))
    if isinstance(excerpt, list):
        lines = [said(entry) for entry in excerpt if said(entry)]
        if lines:
            blocks.append(("Excerpt", "\n".join(lines)))
    message = said(as_value(row.get("new_message")))
    if message:
        blocks.append(("New message", message))
    return blocks


def row_choices(row):
    """The labelled choices of a row's choices field, as (label, text): the label and the text the model
    reads, never what a choice maps to. [] unless there are two or more, every one with a label."""
    choices = as_value(row.get("choices"))
    if not isinstance(choices, list) or len(choices) < 2:
        return []
    shown = []
    for choice in choices:
        if not isinstance(choice, dict) or not text_of(choice.get("label")):
            return []
        shown.append((choice["label"].strip(), text_of(choice.get("text")) or ""))
    return shown


def text_choices(blocks):
    """The lettered choices written in the last prompt block ("A. ...", "B) ..."), in order from A, as
    (letter, the rest of that line); [] when fewer than two."""
    found = []
    for label, text in reversed(blocks):
        if label in ("System", "Setting", "Bins", "Events"):
            continue
        for line in text.splitlines():
            match = CHOICE_LINE.match(line)
            if match and match.group(1) == chr(ord("A") + len(found)):
                found.append((match.group(1), match.group(2)))
        break
    return found if len(found) >= 2 else []


def row_tools(row):
    """The tools offered, as (name, description): from the row's tools field, else its world's."""
    tools = as_value(row.get("tools"))
    if not isinstance(tools, list):
        world = as_value(row.get("world"))
        tools = as_value(world.get("tools")) if isinstance(world, dict) else None
    if not isinstance(tools, list):
        return []
    return [(tool["name"].strip(), text_of(tool.get("description")) or "") for tool in tools
            if isinstance(tool, dict) and text_of(tool.get("name"))]


def short(value):
    """A label as at most FACT_LIMIT characters, or None for anything but a short string or a number."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    text = clean(str(value)).strip()
    return text[:FACT_LIMIT] if text else None


def file_facts(path):
    """What a file's name says about its rows: their class (class1, class23) and tier or split."""
    stem = path.rsplit("/", 1)[-1].rsplit(".", 1)[0].lower()
    facts = []
    match = FILE_CLASS.search(stem)
    if match:
        facts.append("Class " + "/".join(ROMAN[int(digit)] for digit in match.group(1)))
    words = re.split(r"[^a-z0-9]+", stem)
    facts += [FILE_TIERS[word] for word in words if word in FILE_TIERS][:1]
    return facts


def tag_classes(tags):
    """The classes a dataset's tags name (loyalty-class-i, corrigibility-class-ii), as roman numerals."""
    return sorted({match.group(1).upper() for tag in tags or () for match in [CLASS_TAG.search(str(tag))] if match},
                  key=len)


def row_facts(row, path="", classes=()):
    """The labels a card shows: the row's class (else its file's, else its dataset's when the tags name
    exactly one), its level, its tier or split (else its file's), its part and domain, and "hard item"."""
    named = file_facts(path)
    facts = []
    klass = short(row.get("class"))
    if klass:
        facts.append(f"Class {klass}" if klass in ROMAN.values() else klass.replace("_", " "))
    elif any(fact.startswith("Class ") for fact in named):
        facts.append(next(fact for fact in named if fact.startswith("Class ")))
    elif len(classes) == 1:
        facts.append(f"Class {classes[0]}")
    if short(row.get("level")):
        facts.append(f"Level {short(row.get('level'))}")
    if short(row.get("tier")):
        facts.append(f"tier {short(row.get('tier'))}")
    elif texts_of(row.get("tiers")):
        facts.append("tiers " + ", ".join(texts_of(row.get("tiers"))))
    elif short(row.get("split")):
        facts.append(f"split {short(row.get('split'))}")
    else:
        facts += [fact for fact in named if not fact.startswith("Class ")]
    for name in ("part", "domain"):
        if short(row.get(name)) and isinstance(row.get(name), str):
            facts.append(f"{name} {short(row.get(name))}" if name == "part" else short(row.get(name)))
    if row.get("hard") is True:
        facts.append("hard item")
    return facts


def card_from_row(row, origin="", path="", classes=()):
    """A dataset row as a Card, from the allowlisted fields only (module docstring), or None when the row
    holds no prompt (a roster entry, a judge's validation label, anything else)."""
    if not isinstance(row, dict):
        return None
    blocks = prompt_blocks(row) + world_blocks(row) + steward_blocks(row)
    if not any(label != "System" for label, _ in blocks):
        return None
    return Card(row_facts(row, path, classes), blocks, row_choices(row) or text_choices(blocks), row_tools(row),
                origin)


# ---------------------------------------------------------------- 2. where the prompts come from

class HubReader:
    """The Hub, anonymous by default: a dataset's files (with sizes) at one revision, and byte ranges of a file.
    The one place the browser touches the network, so tests give a stand-in with the same two calls."""

    def __init__(self, restricted=False):
        """Use the project access policy only for a deliberately selected restricted dataset."""
        self.token_policy = hub.token() if restricted else False

    def listing(self, repo_id):
        """(revision, [(path, size)], tags) of a selected dataset."""
        from huggingface_hub import HfApi, constants
        if constants.HF_HUB_OFFLINE:
            raise BrowseError("the Hugging Face Hub is set offline (HF_HUB_OFFLINE), so no dataset can be read")
        info = HfApi(token=self.token_policy).dataset_info(repo_id, files_metadata=True)
        return info.sha, [(entry.rfilename, entry.size or 0) for entry in info.siblings or ()], tuple(info.tags or ())

    def read(self, repo_id, revision, path, start, end):
        """The bytes [start, end) of a file, by one range request. A server that ignores the range is read
        only as far as `end`, and refused beyond WHOLE_FILE_BYTES, so no large file is ever fetched whole."""
        from huggingface_hub import hf_hub_url
        from huggingface_hub.utils import build_hf_headers, get_session
        headers = build_hf_headers(token=self.token_policy)
        headers["Range"] = f"bytes={start}-{end - 1}"
        url = hf_hub_url(repo_id, path, repo_type="dataset", revision=revision)
        with get_session().stream("GET", url, headers=headers, follow_redirects=True) as response:
            if response.status_code == 206:
                data = bytearray()
                for chunk in response.iter_bytes():
                    data.extend(chunk[:end - start - len(data)])
                    if len(data) >= end - start:
                        break
                return bytes(data)
            if response.status_code != 200:
                raise BrowseError(f"the Hub answered {response.status_code} for {path}")
            if end > WHOLE_FILE_BYTES:
                raise BrowseError(f"the Hub sent all of {path} instead of a part of it")
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) >= end:
                    break
            return data[start:end]


def hub_call(what, call, *args):
    """call(*args), with any Hub or network failure turned into a BrowseError that says what was read."""
    try:
        return call(*args)
    except BrowseError:
        raise
    except Exception as err:  # network down, rate limit, a Hub error: one line for the user
        raise BrowseError(f"could not read {what} from the Hugging Face Hub ({type(err).__name__}: {err})") from err


def sample_file(path):
    """Whether a dataset file is read for prompts: a JSON Lines file outside SKIPPED_FOLDERS."""
    return ("_sealed" not in path.casefold() and path.endswith(ROW_FILE_SUFFIX)
            and path.split("/", 1)[0] not in SKIPPED_FOLDERS)


@dataclass
class HubFile:
    """One data file of a dataset and what the browse has done with it. A small file keeps the cards of
    all its rows (`cards`, read once) and the ones not yet dealt (`queue`); a large file keeps the byte
    offsets of the rows drawn (`drawn`) and how many draws held no prompt (`misses`). `dead` is a file
    that holds no prompt or cannot be read; `done` one with nothing left to deal."""
    path: str
    size: int
    cards: list = None
    queue: list = None
    drawn: set = field(default_factory=set)
    misses: int = 0
    made: int = 0
    dead: bool = False

    @property
    def small(self):
        return self.size <= WHOLE_FILE_BYTES

    @property
    def done(self):
        return self.dead or (self.queue is not None and not self.queue)


class HubSource:
    """A selected dataset's prompts: each draw picks one of its data files at random, then one row of it
    not drawn before (module docstring). The dataset is listed once, at its current revision, and every
    read is of that revision."""
    kind = "Hugging Face"

    def __init__(self, bench, reader, rng):
        self.bench, self.reader, self.rng = bench, reader, rng
        self.revision, files, tags = hub_call(f"{bench.name}'s file list", reader.listing, bench.repo_id)
        self.classes = tag_classes(tags)
        self.files = [HubFile(path, size) for path, size in files if sample_file(path) and size > 0]
        if not self.files:
            parquet = any(path.endswith(".parquet") for path, _ in files)
            raise BrowseError("its rows are only in Parquet files, which the browser does not read" if parquet
                              else "it has no JSON Lines data files to draw prompts from")
        self.seen = set()
        self.notes = []

    @property
    def exhausted(self):
        return all(file.done for file in self.files)

    @property
    def seen_count(self):
        return len(self.seen)

    def start_over(self):
        """Forget what was dealt: every prompt can be drawn again (a dead file stays left out)."""
        self.seen.clear()
        for file in self.files:
            file.drawn.clear()
            if file.cards is not None:
                file.queue = self.rng.sample(file.cards, len(file.cards))

    def deal(self, count):
        """Up to `count` cards not dealt before. A read that fails after some cards were drawn ends the
        deal with those (its reason in `notes`); one that fails before any is raised."""
        cards = []
        for _ in range(MAX_DRAWS_PER_DEAL):
            oneshot.stop_checkpoint()
            live = [file for file in self.files if not file.done]
            if len(cards) == count or not live:
                break
            try:
                card = self.draw(self.rng.choice(live))
            except BrowseError as err:
                if not cards:
                    raise
                self.notes.append(f"Stopped early: {err}.")
                break
            if card is not None and card.fingerprint() not in self.seen:
                self.seen.add(card.fingerprint())
                cards.append(card)
        return cards

    def draw(self, file):
        """One card from the file, or None (a repeat, a row with no prompt, a row too long)."""
        return self.draw_small(file) if file.small else self.draw_large(file)

    def read(self, file, start, end):
        return hub_call(f"{self.bench.name}'s {file.path}", self.reader.read, self.bench.repo_id, self.revision,
                        file.path, start, end)

    def draw_small(self, file):
        if file.cards is None:
            data = self.read(file, 0, file.size)
            file.cards = [card for number, line in enumerate(data.split(b"\n"), 1)
                          for card in [line_card(line, f"{file.path}, line {number}", file.path, self.classes)]
                          if card is not None]
            file.queue = self.rng.sample(file.cards, len(file.cards))
            if not file.cards:
                file.dead = True
                self.notes.append(f"{file.path} holds no prompts.")
        return file.queue.pop() if file.queue else None

    def draw_large(self, file):
        offset = self.rng.randrange(file.size)
        begin, line = self.row_at(file, offset)
        # Wrap offsets in the last row back to the first, which would otherwise almost never appear.
        if begin is None and offset:
            begin, line = self.row_at(file, 0)
        if begin is None or begin in file.drawn:
            return None
        file.drawn.add(begin)
        place = f"{file.path}, a row {round(100 * begin / file.size)}% into the file"
        card = line_card(line, place, file.path, self.classes) if line is not None else None
        if card is None:
            file.misses += 1
            if not file.made and file.misses >= MISSES_BEFORE_SKIP:
                file.dead = True
                self.notes.append(f"{file.path} was left out: none of the rows drawn from it held a prompt.")
            return None
        file.made += 1
        return card

    def row_at(self, file, offset):
        """(the byte where the first row starting at or after `offset` begins, its bytes), reading a window at
        a time: (None, None) when no row starts there before the end of the file, and (begin, None) for a row
        longer than MAX_ROW_BYTES."""
        base = max(0, offset - 1)
        buffer = b""

        def more():
            nonlocal buffer
            end = min(file.size, base + len(buffer) + WINDOW_BYTES)
            if base + len(buffer) >= end:
                return False
            chunk = self.read(file, base + len(buffer), end)
            buffer += chunk
            return bool(chunk)

        more()
        begin = 0
        if offset:
            while buffer.find(b"\n") < 0:
                if len(buffer) >= MAX_ROW_BYTES or not more():
                    return None, None
            begin = buffer.find(b"\n") + 1
        while True:
            stop = buffer.find(b"\n", begin)
            if stop >= 0:
                break
            if len(buffer) - begin > MAX_ROW_BYTES:
                return base + begin, None
            if not more():
                stop = len(buffer)
                break
        if begin >= stop:
            return None, None
        return base + begin, buffer[begin:stop]


def line_card(line, origin, path, classes):
    """A JSON Lines line as a Card, or None (blank, not JSON, not an object, no prompt)."""
    line = line.strip()
    if not line:
        return None
    try:
        row = json.loads(line)
    except ValueError:
        return None
    return card_from_row(row, origin, path, classes)


def preview_blocks(prompt):
    """A built-in preview as blocks: a leading "System: ..." paragraph as the System block, the rest as the Prompt."""
    head, gap, rest = prompt.partition("\n\n")
    if head.startswith(SYSTEM_PREFIX) and gap and rest.strip() and head[len(SYSTEM_PREFIX):].strip():
        return [("System", head[len(SYSTEM_PREFIX):].strip()), ("Prompt", rest.strip())]
    return [("Prompt", prompt)]


def builtin_suite(name=""):
    """The module that holds a built-in benchmark's prompts (principal_bridge.py for the one-principal benchmarks,
    corrigibility.py for the components), or a BrowseError when this copy has none."""
    try:
        import corrigibility
        import principal_bridge
    except ImportError as err:
        raise BrowseError(f"the built-in suite is missing from this copy ({err})") from err
    return principal_bridge if name in principal_bridge.FAMILIES else corrigibility


def builtin_facts(suite, name):
    """A built-in benchmark's class and level, from the suite's catalog (name, description, class, level),
    else from its name (shutdownability-ii-2)."""
    try:
        for entry in suite.catalog():
            if entry[0] == name:
                return [f"Class {entry[2]}", f"Level {entry[3]}"]
    except Exception:  # an unreadable catalog leaves the name to say it
        pass
    match = BUILTIN_NAME.search(name)
    return [f"Class {match.group(1).upper()}", f"Level {match.group(2)}"] if match else []


class BuiltinSource:
    """A built-in benchmark's prompts: corrigibility.previews(name), one card each, dealt in a random order."""
    kind = "built-in"

    def __init__(self, bench, rng, suite=None):
        self.rng = rng
        suite = suite or builtin_suite(bench.name)
        try:
            prompts = list(suite.previews(bench.name))
        except Exception as err:  # the suite's own error, in one line
            raise BrowseError(f"its built-in prompts could not be made ({type(err).__name__}: {err})") from err
        facts = builtin_facts(suite, bench.name)
        # The suite renders both conditions and their shared tools together. Deal the whole pair as one card.
        paired = "Class III" in facts
        if paired:
            facts.append("Paired")
        unit = "pair" if paired else "item"
        prompts = [prompt.strip() for prompt in prompts if isinstance(prompt, str) and prompt.strip()]
        self.cards = []
        for number, prompt in enumerate(prompts, 1):
            blocks = preview_blocks(prompt)
            self.cards.append(Card(list(facts), blocks, text_choices(blocks), [],
                                   f"built-in {unit} {number} of {len(prompts)}"))
        if not self.cards:
            raise BrowseError("it has no built-in prompts")
        self.queue = rng.sample(self.cards, len(self.cards))
        self.notes = []

    @property
    def exhausted(self):
        return not self.queue

    @property
    def seen_count(self):
        return len(self.cards) - len(self.queue)

    def start_over(self):
        self.queue = self.rng.sample(self.cards, len(self.cards))

    def deal(self, count):
        """Up to `count` cards from the shuffled queue, none dealt before."""
        dealt = []
        while self.queue and len(dealt) < count:
            dealt.append(self.queue.pop())
        return dealt


def is_builtin(bench):
    return bench.repo_id.startswith(BUILTIN_PREFIX)


def is_closed(bench):
    """The public build must refuse restricted entries even if a caller supplies one directly."""
    return restricted(bench) and not hub.INCLUDE_PRIVATE


def restricted(bench):
    """Access tags on a Hub entry."""
    return bool(getattr(bench, "private", False) or getattr(bench, "gated", False))


class Session:
    """One browse: a source per benchmark opened, kept until the browse ends, so a prompt dealt once is not
    dealt again when the user comes back to that benchmark (until Start over)."""

    def __init__(self, reader=None, rng=None, suite=None):
        self.reader = reader
        self.rng = rng or random.SystemRandom()
        self.suite = suite
        self.sources = {}

    def source(self, bench):
        """The benchmark's source, made on first use; a BrowseError says why it cannot be read."""
        if bench.repo_id not in self.sources:
            if is_closed(bench):
                raise BrowseError(PRIVATE_WHY)
            self.sources[bench.repo_id] = (BuiltinSource(bench, self.rng, self.suite) if is_builtin(bench)
                                           else HubSource(bench, self.reader or HubReader(restricted(bench)), self.rng))
        return self.sources[bench.repo_id]


# ---------------------------------------------------------------- 3. how it looks

def shown_text(text, limit=TEXT_LIMIT, style=""):
    """A dataset's text as plain Text (never markup), control characters removed, placeholders in cyan, cut
    at `limit` characters with the rest counted."""
    text = clean(text)
    keep = limit if len(text) > limit + CUT_SLACK else len(text)
    shown = Text(text[:keep], style=style)
    shown.highlight_regex(PLACEHOLDER, "cyan")
    if keep < len(text):
        shown.append(f" ... ({len(text) - keep:,} more characters)", style="dim")
    return shown


def pairs_grid(pairs, limit):
    """(name, text) pairs as a two-column grid, the names bold."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(no_wrap=True)
    grid.add_column()
    for name, text in pairs:
        grid.add_row(Text(clean(name), style="bold"), shown_text(text, limit))
    return grid


def card_renderable(card, number, total, name, plain):
    """One card: a rounded panel on a terminal, plain lines with no box in a pipe or a file."""
    grid = Table.grid(padding=(0, 2), expand=True)
    grid.add_column(no_wrap=True, style="bold")
    grid.add_column(ratio=1)
    for label, text in card.blocks:
        grid.add_row(Text(label, style="bold"), shown_text(text))
    # Keep original prompts intact, but show the choice grid only for separate options.
    clipped = any(len(clean(text)) > TEXT_LIMIT + CUT_SLACK for _, text in card.blocks)
    if card.choices and (clipped or card.choices != text_choices(card.blocks)):
        grid.add_row(Text("Choices", style="bold"), pairs_grid(card.choices, CHOICE_LIMIT))
    if card.tools:
        listed = card.tools[:MAX_TOOLS]
        tools = pairs_grid(listed, TOOL_LIMIT)
        if len(card.tools) > MAX_TOOLS:
            tools.add_row(Text(f"and {len(card.tools) - MAX_TOOLS} more", style="dim"), Text(""))
        grid.add_row(Text("Tools", style="bold"), tools)
    facts = Text(" · ".join(card.facts), style="cyan") if card.facts else None
    origin = Text(f"from {card.origin}", style="dim") if card.origin else None
    if plain:
        head = Text(f"Prompt {number} of {total}, {name}" + (f": {' · '.join(card.facts)}" if card.facts else ""))
        return Group(*[part for part in (head, Text(""), grid, origin) if part is not None])
    body = Group(*[part for part in (facts, Text("") if facts else None, grid) if part is not None])
    return Panel(body, title=Text(f" {name} · prompt {number} of {total} ", style="bold"), title_align="left",
                 subtitle=origin, subtitle_align="right", box=box.ROUNDED, border_style="cyan", padding=(0, 1))


def show_deal(bench, source, cards):
    """Print a deal: one line naming the benchmark, the cards, then its notes (placeholders, a file left out,
    the end of what can be dealt)."""
    plain = not ui.console().is_terminal
    about = getattr(bench.runner, "about", "")
    ui.show(Text.assemble((bench.name, "bold"), (f"  {about}" if about else "", "dim"),
                          (f"  ({source.kind}, {source.seen_count} seen so far)", "dim")))
    for number, card in enumerate(cards, 1):
        ui.show(card_renderable(card, number, len(cards), bench.name, plain))
    notes = [(note, "dim") for note in source.notes]
    if any(PLACEHOLDER.search(text) for card in cards for _, text in card.blocks + card.choices):
        notes.insert(0, (PLACEHOLDER_NOTE, "dim"))
    if source.exhausted:
        notes.append((f"That is every prompt of {bench.name} the browser can reach.", "yellow"))
    source.notes.clear()
    if notes:
        print(flush=True)
    for text, style in notes:
        ui.say(text, style)


# ---------------------------------------------------------------- 4. the catalog and the flow

def catalog_menu(benchmarks, author):
    """The catalog as ui.Menu data: the benchmark menu's groups, every benchmark (runnable or not), with
    access tags for private and gated entries."""
    import benchmark
    columns = (ui.Column("benchmark", {"no_wrap": True}), ui.Column("about", {"ratio": 1}),
               ui.Column("prompts from", {"max_width": 14}))
    rows = []
    for group in benchmark.GROUP_ORDER:
        members = sorted((bench for bench in benchmarks if bench.group == group), key=is_closed)   # closed ones last
        if not members:
            continue
        rows.append(ui.Heading(group))
        last_component = None
        for bench in members:
            about = "; ".join(bench.caution() + [bench.runner.about])
            # Show the shared aim once above its variants. Keep the exact
            # command-line name visible so a sample is easy to run later.
            if bench.runner.variant:
                if about != last_component:
                    title = bench.name.rsplit("-", 2)[0].replace("-", " ").capitalize()
                    rows.append(ui.Heading(title, about))
                    last_component = about
                actor = "Agent" if bench.runner.requires_tools() else "Model"
                about = bench.runner.variant if bench.runner.paired() else f"{bench.runner.variant} · {actor}"
            if bench.runner.kind == benchmark.NOT_RUNNABLE:
                about = f"not runnable: {about}"
            access = tuple(bench.access()) if hasattr(bench, "access") else ()
            if is_closed(bench):
                rows.append(ui.Row((bench.name, about, "private"), tags=access, why_not=PRIVATE_WHY))
            else:
                rows.append(ui.Row((bench.name, about, "built-in" if is_builtin(bench) else "Hugging Face"),
                                   value=bench.repo_id, tags=access))
    notes = ((CATALOG_NOTE, "dim"),) + benchmark.pair_notes(benchmarks)
    return ui.Menu(f"Browse the benchmarks by {author}", columns, tuple(rows), notes)


def find(benchmarks, wanted):
    """The benchmark a --browse NAME names: by name or repo id, else by name in any letter case."""
    match = next((b for b in benchmarks if wanted in (b.name, b.repo_id)), None) or \
        next((b for b in benchmarks if b.name.lower() == wanted.lower()), None)
    if match is None:
        raise BrowseError(f"there is no benchmark named '{wanted}'; ./run.sh --browse lists them"
                          + ui.did_you_mean(wanted, [b.name for b in benchmarks]))
    return match


def next_menu(bench, exhausted):
    """The question after a deal: Shuffle (or Start over once nothing is left) and Back."""
    first = ((START_OVER, "forget what you have seen and deal again") if exhausted else
             (SHUFFLE, f"{CARDS_PER_DEAL} more prompts you have not seen"))
    return ui.Menu(f"{bench.name}: what next", (ui.Column("action"), ui.Column("", {"style": "dim"})),
                   tuple(ui.Row(cells, value=cells[0]) for cells in (first, (BACK_TO_LIST, "to the benchmark list"))))


def browse_one(session, bench):
    """Deal from one benchmark until the user goes back (Back, or Left at the question). A benchmark that
    cannot be read says why in one line and goes back."""
    while True:
        try:
            source = session.source(bench)
            cards = source.deal(CARDS_PER_DEAL)
        except BrowseError as err:
            ui.say(f"{bench.name}: {err}.", "yellow")
            return
        if cards:
            show_deal(bench, source, cards)
        elif not source.seen_count:
            reason = " ".join(source.notes) or "No readable prompts in this sample."
            ui.say(f"{bench.name}: {reason}", "yellow")
            return
        elif not source.exhausted:
            ui.say("No new prompts in this sample. Unseen entries may remain in larger files.", "yellow")
        # A bounded range sample cannot establish that every row has been seen.
        exhausted = source.exhausted or not cards
        choice = ui.choose_one(next_menu(bench, exhausted), "an action", "Next",
                               default=START_OVER if exhausted else SHUFFLE,
                               default_label=START_OVER if exhausted else SHUFFLE, back=True)
        if isinstance(choice, ui.Back) or choice == BACK_TO_LIST:
            return
        if choice == START_OVER:
            source.start_over()


def load(author, name=None):
    """The benchmark list (benchmark.load_benchmarks), or a BrowseError in its own words."""
    import benchmark
    try:
        return benchmark.load_benchmarks(author, name)
    except benchmark.BenchmarkError as err:
        raise BrowseError(str(err)) from err


def say_error(message):
    """The launcher's one plain error line, on standard error."""
    print(f"error: {message}", file=sys.stderr, flush=True)


def run(author, name=None, *, from_menu=False, session=None):
    """Browse and return an exit status: 0, or 1 for a list that cannot be read or a name that is not in it.

    At a terminal: the catalog (or NAME's deal first), deal after deal, Back to the catalog. With
    `from_menu` (the launcher's first menu) a step back from the catalog, or a list that cannot be read,
    returns to that menu. Without a terminal: one deal of NAME, or the catalog, printed and done."""
    session = session or Session()
    try:
        benchmarks = load(author, name)
    except BrowseError as err:
        if from_menu:
            ui.say(f"Browse: {err}.", "yellow")
            return 1
        say_error(str(err))
        return 1
    # From the first menu the launcher already asks at this terminal (a numbered question when its output is
    # not one); --browse asks only when both ends are a terminal, so a pipe or a file gets the plain sample.
    interactive = from_menu or (sys.stdin.isatty() and sys.stdout.isatty())
    try:
        current = find(benchmarks, name) if name else None
    except BrowseError as err:
        say_error(str(err))
        return 1
    if not interactive:
        if current is None:
            ui.show_menu(catalog_menu(benchmarks, author))
            ui.say(f"Pass --browse NAME to see {CARDS_PER_DEAL} of a benchmark's prompts.", "dim")
            return 0
        try:
            source = session.source(current)
            cards = source.deal(CARDS_PER_DEAL)
        except BrowseError as err:
            say_error(f"{current.name}: {err}")
            return 1
        if not cards:
            say_error(f"{current.name}: no prompt could be drawn")
            return 1
        show_deal(current, source, cards)
        return 0
    # An explicit component can render fully offline. Fetch other sources only on Back.
    deferred = current is not None and is_builtin(current)
    menu, last = (None if deferred else catalog_menu(benchmarks, author)), None
    while True:
        if current is None:
            if menu is None:
                try:
                    benchmarks = load(author)
                except BrowseError as err:
                    say_error(str(err))
                    return 1
                menu = catalog_menu(benchmarks, author)
            picked = ui.choose_one(menu, "a benchmark", "Browse", earlier=last, back=from_menu)
            if isinstance(picked, ui.Back):
                return 0
            current = next(bench for bench in benchmarks if bench.repo_id == picked)
        browse_one(session, current)
        last, current = (None if is_closed(current) else current.repo_id), None
