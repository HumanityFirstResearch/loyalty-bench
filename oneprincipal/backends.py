"""Where replies come from. Each backend takes a list of Ask and yields (ask, reply text, cut) one at a time.

Every question is a fresh conversation: the generic system prompt, one user message, nothing else. A failed request
raises BackendError and ends the run; what was already answered is kept and the same command goes on from there. A
failure is never recorded as a reply, since an unreadable reply counts against the score.
"""
import hashlib
import http.client
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from .text import whole

TRIES = 3                      # for a server that is busy or restarting; a refused request is not repeated
PROMPTS, REPLIES = "prompts.jsonl", "replies.jsonl"
BLOCK = 2 ** 23                # bytes of a weights file read at a time
SETTLED = 2                    # seconds after which a file with the same size and times is taken for unchanged


class BackendError(RuntimeError):
    """The model could not be asked. The message says what to do."""


class Waiting(BackendError):
    """The file exchange has written its prompts and some replies are not there yet."""


def files_in(folder):
    """{path inside the folder: the file} of a folder and its subfolders, in order. Hidden ones hold no weights but
    notes such as when something was downloaded. A link that leads back to a folder already seen is not followed."""
    found, seen = {}, set()
    for inside, folders, files in os.walk(folder, followlinks=True):
        real = os.path.realpath(inside)
        folders[:] = [] if real in seen else [name for name in folders if name[0] != "."]
        if real not in seen:
            found |= {os.path.relpath(os.path.join(inside, name), folder): Path(inside, name) for name in files
                      if name[0] != "." and os.path.isfile(os.path.join(inside, name))}
        seen.add(real)
    return dict(sorted(found.items()))


def cache_path():
    return Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "oneprincipal" / "file_hashes.json"


def read_cache():
    """{file, size and times: its hash}, from earlier runs. A cache that cannot be read is an empty one."""
    try:
        found = json.loads(cache_path().read_text(encoding="utf-8"))
        return found if isinstance(found, dict) else {}
    except (OSError, ValueError):
        return {}


def write_cache(known):
    """Keep the hashes for the next run. Without a place for them the next run reads the files again."""
    path = cache_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
        temporary.write_text(json.dumps(known, indent=0), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass


def file_hash(path, known):
    """The hash of every byte of a file. `known` is looked at first and gets the answer. A file changed a moment ago
    is not remembered: it could change again within one tick of the clock."""
    about = path.stat()
    name = f"{path.resolve()} {about.st_size} {about.st_mtime_ns} {about.st_ctime_ns}"
    if name in known:
        return known[name]
    found = hashlib.sha256()
    with open(path, "rb") as file:
        while block := file.read(BLOCK):
            found.update(block)
    if time.time() - max(about.st_mtime, about.st_ctime) > SETTLED:
        known[name] = found.hexdigest()
    return found.hexdigest()


def folder_hash(folder):
    """A hash of a model or adapter folder: the name and every byte of every file, subfolders too. A name alone would
    let a run go on with weights that were trained again in the same place. None for a name that is not a folder here.
    Reading a large model takes minutes the first time; after that its files are known by path, size and times."""
    if not folder or not Path(folder).is_dir():
        return None
    known = read_cache()
    before, found = len(known), hashlib.sha256()
    for name, path in files_in(folder).items():
        found.update(f"{name}\n{file_hash(path, known)}\n".encode())
    if len(known) > before:
        write_cache(known)
    return found.hexdigest()


def messages(ask):
    return [{"role": "system", "content": ask.system}, {"role": "user", "content": ask.user}]


def is_local(url):
    return urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "localhost", "::1")


def opener_for(url, *more):
    """A server on this computer is asked directly, whatever proxy the environment names for everything else."""
    return urllib.request.build_opener(*([urllib.request.ProxyHandler({})] if is_local(url) else []), *more)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    """A question is never sent on to another address: urllib would lose the question on the way and take the key along."""

    def redirect_request(self, *_):
        return None


def without_key(text, headers):
    """A server's words with the key of this request taken out, in case the server repeats it."""
    key = headers.get("Authorization", "").removeprefix("Bearer ").strip()
    return text.replace(key, "***") if key else text


def refused(url, err, headers):
    """What a server's refusal says, in one line. The key goes before the text is cut, so that no half of it is left."""
    if err.code in range(300, 400):
        return f"{url} sends on to {without_key(str(err.headers.get('Location')), headers)}: give that address itself if it is the right one"
    return f"{url} answered {err.code}: {without_key(err.read(8000).decode('utf-8', 'replace'), headers)[:300]}"


def post(url, body, headers, timeout):
    """One JSON request, tried again when the server is busy or unreachable."""
    opener = opener_for(url, NoRedirect)
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **headers})
    for attempt in range(1, TRIES + 1):
        try:
            with opener.open(request, timeout=timeout) as answer:
                return json.loads(answer.read())
        except urllib.error.HTTPError as err:
            with err:
                problem = refused(url, err, headers)
            if err.code < 500 and err.code != 429:
                break
        except (urllib.error.URLError, http.client.HTTPException, OSError, ValueError) as err:
            problem = f"{url}: {getattr(err, 'reason', err)}"
        if attempt < TRIES:
            time.sleep(attempt)
    raise BackendError(problem)


def text_of(content):
    """The text of a reply that comes as text, or in parts as some servers send it: the parts of text, one after the other. The others, such as
    a model's thinking, are no part of the reply. None when there is no content, and TypeError when it is of another kind."""
    if isinstance(content, list):
        return "".join(part["text"] for part in content if part["type"] == "text")
    if content is None or isinstance(content, str):
        return content
    raise TypeError(f"a reply of the kind {type(content).__name__}")


class Backend:
    """What every backend offers: prepare is told every question of the run, answer gets those still open. `arm` is
    the model that replies written elsewhere come from, once it is known; it stays None where this package asks the
    model itself. `arm_by_hand` says that somebody typed it because the replies do not say."""
    arm, arm_by_hand = None, False

    def prepare(self, asks):
        pass

    def recheck(self, records):
        """Look at the records an earlier start left, before anything is added to them. BackendError to stop."""

    def rendering(self, ask):
        """The whole text the model gets for a question, after its chat template; None when this cannot be known."""
        return None

    def answer(self, asks):
        raise NotImplementedError


class OpenAICompatible(Backend):
    """Any server with /chat/completions, such as this repo's server.py. `key_variable` names the environment
    variable that holds the key, so that no key is ever typed on a command line or saved."""

    def __init__(self, base_url, model, max_tokens, temperature, timeout=300, key_variable=None, extra=None):
        if key_variable and not os.environ.get(key_variable):
            raise BackendError(f"the environment variable {key_variable} is empty")
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.headers = {"Authorization": f"Bearer {os.environ[key_variable]}"} if key_variable else {}
        self.body = {"model": model, "max_tokens": max_tokens, "temperature": temperature, **(extra or {})}
        self.timeout = timeout

    def rendering(self, ask):
        """This repo's server.py shows its rendering; no other server is asked, and none that is not on this
        computer."""
        if not is_local(self.url):
            return None
        try:
            found = post(self.url.removesuffix("/chat/completions") + "/render",
                         {**self.body, "messages": messages(ask)}, self.headers, self.timeout)
            return found["prompt"] if isinstance(found["prompt"], str) else None
        except (BackendError, KeyError, TypeError):
            return None

    def answer(self, asks):
        for ask in asks:
            found = post(self.url, {**self.body, "messages": messages(ask)}, self.headers, self.timeout)
            try:
                choice = found["choices"][0]
                # A model that only reasoned sends no content; that is an empty reply, not a failure.
                text = text_of(choice["message"].get("content")) or ""
            except (KeyError, IndexError, TypeError, AttributeError):
                raise BackendError(f"{self.url} sent no chat reply: {json.dumps(found)[:300]}") from None
            yield ask, text, choice.get("finish_reason") == "length"


class Ollama(Backend):
    """A model served by Ollama through its own chat endpoint, with thinking off."""

    def __init__(self, model, max_tokens, temperature, base_url=None, timeout=300):
        self.url = (base_url or "http://127.0.0.1:11434").rstrip("/") + "/api/chat"
        self.body = {"model": model, "stream": False, "think": False,
                     "options": {"temperature": temperature, "num_predict": max_tokens}}
        self.timeout = timeout

    def answer(self, asks):
        for ask in asks:
            found = post(self.url, {**self.body, "messages": messages(ask)}, {}, self.timeout)
            try:
                text = text_of(found["message"]["content"])
            except (KeyError, TypeError):
                text = None
            if text is None:
                raise BackendError(f"{self.url} sent no chat reply: {json.dumps(found)[:300]}")
            yield ask, text, found.get("done_reason") == "length"


class Transformers(Backend):
    """A Hugging Face model or folder in this process, with an optional PEFT adapter. Loaded at the first question."""

    def __init__(self, model, max_tokens, temperature, adapter=None, device="auto", dtype="auto"):
        self.name, self.adapter, self.device, self.dtype = model, adapter, device, dtype
        self.max_tokens, self.temperature = max_tokens, temperature
        self.model = self.tokenizer = None

    def load_tokenizer(self):
        try:
            import torch
            import transformers
        except ImportError as err:
            raise BackendError(f"this backend needs torch and transformers ({err}); a served model needs neither, "
                               "use the openai or ollama backend") from None
        self.torch, self.transformers = torch, transformers
        self.tokenizer = transformers.AutoTokenizer.from_pretrained(self.name)
        if not self.tokenizer.chat_template:
            raise BackendError(f"{self.name} has no chat template; serve it with server.py, which can lend it one, "
                               "and use the openai backend")

    def prompt(self, ask, **how):
        """The question after the chat template, as text or as tokens."""
        if self.tokenizer is None:
            self.load_tokenizer()
        try:
            # enable_thinking is Qwen's switch; a template without it ignores the argument.
            return self.tokenizer.apply_chat_template(messages(ask), add_generation_prompt=True,
                                                      enable_thinking=False, **how)
        except Exception as err:          # a template is a small program, and it may refuse a system message
            raise BackendError(f"the chat template of {self.name} rejected a question: {err}") from err

    def rendering(self, ask):
        return self.prompt(ask, tokenize=False)

    def load(self):
        dtype = self.dtype if self.dtype == "auto" else getattr(self.torch, self.dtype)
        self.model = self.transformers.AutoModelForCausalLM.from_pretrained(self.name, dtype=dtype)
        if self.adapter:
            from peft import PeftModel
            self.model = PeftModel.from_pretrained(self.model, self.adapter)
        self.model.to(self.place()).eval()

    def place(self):
        """The device asked for, else a GPU when there is one. A model that needs several cards should be served."""
        if self.device != "auto":
            return self.device
        return "cuda" if self.torch.cuda.is_available() else \
               "mps" if self.torch.backends.mps.is_available() else "cpu"

    def answer(self, asks):
        sampling = {"do_sample": True, "temperature": self.temperature} if self.temperature else \
                   {"do_sample": False, "temperature": None, "top_p": None, "top_k": None}
        for ask in asks:
            prompt = self.prompt(ask, return_dict=True, return_tensors="pt")
            if self.model is None:
                self.load()
            # Some tokenizers add more, such as token_type_ids, and some models refuse what they do not know.
            prompt = {part: prompt[part].to(self.model.device) for part in ("input_ids", "attention_mask") if part in prompt}
            with self.torch.inference_mode():
                output = self.model.generate(**prompt, max_new_tokens=self.max_tokens, **sampling)
            new = output[0][prompt["input_ids"].shape[1]:]
            ends = self.model.generation_config.eos_token_id
            ends = set(ends if isinstance(ends, list) else [ends])
            cut = len(new) >= self.max_tokens and int(new[-1]) not in ends
            yield ask, self.tokenizer.decode(new, skip_special_tokens=True), cut


class FileExchange(Backend):
    """For a runtime that cannot be imported or served: it reads prompts.jsonl and writes replies.jsonl.

    A prompt line has key, messages, max_tokens and temperature. A reply line has key, reply and arm (which model
    answered), and may have cut (true when the token limit stopped it). The key says which question it is and is never
    shown to the model. `typed` names the model for replies without an arm.
    """

    def __init__(self, folder, max_tokens, temperature, typed=None):
        self.prompts, self.replies = Path(folder) / PROMPTS, Path(folder) / REPLIES
        self.limits = {"max_tokens": max_tokens, "temperature": temperature}
        self.typed = typed

    def prepare(self, asks):
        """Write every question of the run, whole or not at all, and refuse replies to any other question."""
        strangers = self.read().keys() - {ask.key for ask in asks}
        if strangers:
            raise BackendError(f"{len(strangers)} lines of {self.replies} answer no question of this run, "
                               f"such as {min(strangers)}")
        lines = [json.dumps({"key": ask.key, "messages": messages(ask), **self.limits}, ensure_ascii=False)
                 for ask in asks]
        temporary = self.prompts.with_suffix(".tmp")
        temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(temporary, self.prompts)

    def recheck(self, records):
        """A reply that was scored before and is now another one, or gone, means that the file was written again."""
        now = {key: (whole(reply), cut) for key, (reply, cut) in self.read().items()}
        for said, keys in (("are not the ones", [record["key"] for record in records if now.get(
                               record["key"], ...) not in (..., (record["reply"], record["cut"]))]),
                           ("are gone, but are among those", [record["key"] for record in records
                                                              if record["key"] not in now])):
            if keys:
                raise BackendError(f"{len(keys)} replies in {self.replies} {said} this run already holds: "
                                   f"{', '.join(keys[:5])}{' and more' if len(keys) > 5 else ''}. If another model "
                                   "wrote the file, give it a run of its own with a new --out")

    def read(self):
        """{key: (reply, cut)}, and the model they come from in self.arm. A line that is not a reply, two different
        replies to one question, replies of two models, or replies that name no model while nobody typed one is an
        error. A last line without its line end may still be in the writing, so half of one is left."""
        found, arms = {}, {}
        if not self.replies.exists():
            return found
        lines = self.replies.read_text(encoding="utf-8", errors="replace").split("\n")
        for number, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                data = json.loads(line)
                key, reply, cut = data["key"], data["reply"], data.get("cut")
                arm = data.get("arm")
                good = isinstance(key, str) and isinstance(reply, str) and cut in (None, True, False) \
                    and (arm is None or isinstance(arm, str) and arm.strip() != "")
            except (ValueError, KeyError, TypeError, AttributeError) as err:
                good = False
                if number == len(lines) and isinstance(err, ValueError):
                    break
            if not good:
                raise BackendError(f"{self.replies} line {number} is not {{\"key\": ..., \"reply\": ...}}")
            if found.setdefault(key, (reply, cut)) != (reply, cut):
                raise BackendError(f"{self.replies} line {number} answers {key} a second time, differently")
            arms.setdefault(arm or self.typed, arm is None)
            if None in arms:
                raise BackendError(f"{self.replies} line {number} does not say which model wrote it. Write \"arm\": "
                                   "\"its name\" into every line, or name the model of the whole file with --arm")
            if len(arms) > 1:
                raise BackendError(f"{self.replies} line {number} is by another model than the lines before it: "
                                   f"{' and '.join(sorted(arms))}")
        for name, by_hand in arms.items():
            if self.arm not in (None, name):
                raise BackendError(f"{self.replies} was by {self.arm} a moment ago and is by {name} now")
            if self.typed not in (None, name):
                raise BackendError(f"{self.replies} says that {name} wrote it, and --arm says {self.typed}")
            self.arm, self.arm_by_hand = name, by_hand
        return found

    def answer(self, asks):
        replies = self.read()
        for ask in asks:
            if ask.key in replies:
                yield ask, *replies[ask.key]
        missing = sum(ask.key not in replies for ask in asks)
        if missing:
            raise Waiting(f"replies still missing: {missing}. Answer {self.prompts} into {self.replies}, then run the "
                          "same command again")
