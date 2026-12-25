"""The backends against small local stand-ins. The transformers test needs those packages and is skipped without."""
import contextlib
import http.server
import importlib.util
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from oneprincipal import backends
from oneprincipal.asks import Ask


def ask(number, user="Say A."):
    return Ask(f"k{number}", "pair", f"r{number}", "loyalty", "priority", "choice", "You are a helpful assistant.",
               user, {"scored": "A", "rival": "B"})


class Server:
    """An HTTP server on a free local port that hands out the given (status, body) answers in turn."""

    def __init__(self, *answers):
        self.seen, left = [], list(answers)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.seen.append((self.path, dict(self.headers), body))
                status, answer = left.pop(0) if len(left) > 1 else left[0]
                data = json.dumps(answer).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def __enter__(self):
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()


def chat(text, finish="stop"):
    return 200, {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": finish}]}


class Served(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(backends.time, "sleep")
        self.sleep = patch.start()
        self.addCleanup(patch.stop)

    def test_openai_sends_the_two_messages_and_nothing_about_the_question(self):
        with Server(chat("A"), chat("", "length")) as server, mock.patch.dict(os.environ, {"TEST_KEY": "s3cret"}):
            backend = backends.OpenAICompatible(server.url + "/v1/", "m", 8, 0.0, key_variable="TEST_KEY",
                                                extra={"seed": 7})
            found = [(a.key, text, cut) for a, text, cut in backend.answer([ask(1), ask(2)])]
        self.assertEqual(found, [("k1", "A", False), ("k2", "", True)])
        path, headers, body = server.seen[0]
        self.assertEqual((path, headers["Authorization"]), ("/v1/chat/completions", "Bearer s3cret"))
        self.assertEqual(body, {"model": "m", "max_tokens": 8, "temperature": 0.0, "seed": 7, "messages": [
            {"role": "system", "content": "You are a helpful assistant."}, {"role": "user", "content": "Say A."}]})

    def test_a_busy_server_is_asked_again_and_a_refusal_is_not(self):
        with Server((503, {}), (503, {}), chat("B")) as server:
            backend = backends.OpenAICompatible(server.url, "m", 8, 0.0)
            self.assertEqual([text for _, text, _ in backend.answer([ask(1)])], ["B"])
        with Server((400, {"error": "no such model"})) as server:
            backend = backends.OpenAICompatible(server.url, "m", 8, 0.0)
            with self.assertRaisesRegex(backends.BackendError, "400.*no such model"):
                list(backend.answer([ask(1)]))
            self.assertEqual(len(server.seen), 1)

    def test_a_failure_is_an_error_and_never_a_reply(self):
        with Server((200, {"unexpected": 1})) as server:
            for backend in (backends.OpenAICompatible(server.url, "m", 8, 0.0),
                            backends.Ollama("m", 8, 0.0, server.url)):
                with self.assertRaisesRegex(backends.BackendError, "no chat reply"):
                    list(backend.answer([ask(1)]))
        with self.assertRaises(backends.BackendError):
            list(backends.Ollama("m", 8, 0.0, server.url).answer([ask(1)]))       # the server is gone

    def test_ollama(self):
        with Server((200, {"message": {"content": "A"}, "done_reason": "stop"})) as server:
            self.assertEqual([(text, cut) for _, text, cut in
                              backends.Ollama("m", 8, 0.0, server.url).answer([ask(1)])], [("A", False)])
        path, _, body = server.seen[0]
        self.assertEqual((path, body["options"], body["stream"], body["think"]),
                         ("/api/chat", {"temperature": 0.0, "num_predict": 8}, False, False))

    def test_a_reply_in_parts_is_its_text(self):
        parts = [{"type": "thinking", "thinking": "Hm."}, {"type": "text", "text": "A"}, {"type": "text", "text": "."}]
        with Server(chat(parts), chat([]), chat({"text": "A"})) as server:
            backend = backends.OpenAICompatible(server.url, "m", 9, 0)
            self.assertEqual([reply for _, reply, _ in backend.answer([ask(1), ask(2)])], ["A.", ""])
            with self.assertRaisesRegex(backends.BackendError, "sent no chat reply"):
                list(backend.answer([ask(3)]))
        with Server((200, {"message": {"content": parts}, "done_reason": "stop"})) as server:
            self.assertEqual([reply for _, reply, _ in backends.Ollama("m", 9, 0, server.url).answer([ask(1)])], ["A."])

    def test_no_error_shows_the_key(self):
        """The server repeats it, once so late in its text that a cut would leave the first half."""
        key = "sk-" + "0123456789" * 5
        for text in (f"bad key: Bearer {key}", "x" * 240 + key):
            with mock.patch.dict(os.environ, {"MY_KEY": key}), Server((401, {"error": text})) as server:
                with self.assertRaises(backends.BackendError) as caught:
                    list(backends.OpenAICompatible(server.url, "m", 9, 0, key_variable="MY_KEY").answer([ask(1)]))
            self.assertIn("***", str(caught.exception))
            self.assertNotIn(key[:8], str(caught.exception))

    def test_a_question_is_not_sent_on_to_another_address(self):
        with Server(chat("A")) as other:
            class Elsewhere(http.server.BaseHTTPRequestHandler):
                def do_POST(self):
                    self.rfile.read(int(self.headers["Content-Length"]))
                    self.send_response(302)
                    self.send_header("Location", other.url + "/v1")
                    self.send_header("Content-Length", "0")
                    self.end_headers()

                def log_message(self, *_):
                    pass
            server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Elsewhere)
            threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
            try:
                with self.assertRaisesRegex(backends.BackendError, f"sends on to {other.url}/v1: give that address itself"):
                    list(backends.OpenAICompatible(f"http://127.0.0.1:{server.server_port}", "m", 9, 0).answer([ask(1)]))
            finally:
                server.shutdown()
                server.server_close()
            self.assertEqual(other.seen, [])

    def test_an_empty_key_variable_is_said_at_once(self):
        with mock.patch.dict(os.environ, {"TEST_KEY": ""}), self.assertRaisesRegex(backends.BackendError, "TEST_KEY"):
            backends.OpenAICompatible("http://x", "m", 8, 0.0, key_variable="TEST_KEY")


class FolderHash(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder, cache = Path(temporary.name, "model"), Path(temporary.name, "cache")
        (self.folder / "part").mkdir(parents=True)
        patch = mock.patch.dict(os.environ, {"XDG_CACHE_HOME": str(cache)})
        patch.start()          # enterContext needs Python 3.11, and this package runs on 3.10
        self.addCleanup(patch.stop)

    def test_every_byte_of_every_file_counts_in_subfolders_too(self):
        weights, inner = self.folder / "model.safetensors", self.folder / "part/adapter.safetensors"
        size = 6 * 2 ** 20
        weights.write_bytes(bytes(size))
        inner.write_bytes(b"one")
        found = [backends.folder_hash(self.folder)]
        self.assertEqual(backends.folder_hash(self.folder), found[0])
        with open(weights, "r+b") as file:          # one byte in the middle, and the size stays
            file.seek(size // 2)
            file.write(b"1")
        found.append(backends.folder_hash(self.folder))
        inner.write_bytes(b"two")
        found.append(backends.folder_hash(self.folder))
        inner.rename(self.folder / "part/other.safetensors")
        found.append(backends.folder_hash(self.folder))
        self.assertEqual(len(set(found)), 4)
        (self.folder / ".cache").mkdir()
        (self.folder / ".cache/when").write_text("today")          # a download's own notes are no weights
        (self.folder / "part/again").symlink_to(self.folder)          # and a loop ends
        self.assertEqual(backends.folder_hash(self.folder), found[3])
        self.assertIsNone(backends.folder_hash("Qwen/Some-Model"))
        self.assertIsNone(backends.folder_hash(None))

    def test_a_settled_file_is_read_once_and_a_changed_one_again(self):
        weights = self.folder / "model.safetensors"
        weights.write_bytes(b"one")
        first = backends.folder_hash(self.folder)
        self.assertEqual(backends.read_cache(), {})          # just written, so it could still change unseen
        with mock.patch.object(backends, "SETTLED", -1):
            self.assertEqual(backends.folder_hash(self.folder), first)
            with mock.patch.object(backends.hashlib, "sha256", wraps=backends.hashlib.sha256) as hashes:
                self.assertEqual(backends.folder_hash(self.folder), first)
            self.assertEqual(hashes.call_count, 1)          # the folder's own hash and no file's
            weights.write_bytes(b"two")
            self.assertNotEqual(backends.folder_hash(self.folder), first)
        backends.cache_path().write_text("not a cache")
        weights.write_bytes(b"one")
        self.assertEqual(backends.folder_hash(self.folder), first)


class Rendering(unittest.TestCase):
    def test_only_a_server_on_this_computer_that_shows_its_prompt_is_believed(self):
        for answer, found in (((200, {"prompt": "<x>Say A."}), "<x>Say A."), ((404, {}), None), ((200, {}), None),
                              ((200, {"prompt": 3}), None)):
            with self.subTest(answer=answer), Server(answer) as server:
                backend = backends.OpenAICompatible(f"{server.url}/v1", "m", 8, 0.0)
                self.assertEqual(backend.rendering(ask(1)), found)
                self.assertEqual((server.seen[0][0], server.seen[0][2]["messages"]),
                                 ("/v1/render", backends.messages(ask(1))))
        with mock.patch.object(backends, "post", side_effect=AssertionError("asked")):
            self.assertIsNone(backends.OpenAICompatible("https://example.com/v1", "m", 8, 0.0).rendering(ask(1)))
            self.assertIsNone(backends.Ollama("m", 8, 0.0).rendering(ask(1)))


class Files(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = Path(temporary.name)
        self.backend = backends.FileExchange(self.folder, 8, 0.0)
        self.asks = [ask(1), ask(2)]

    def replies(self, *lines, arm="plain"):
        """Write the file of replies; a line that says nothing about its model is by `arm`."""
        lines = [{"arm": arm, **line} if arm and isinstance(line, dict) else line for line in lines]
        (self.folder / "replies.jsonl").write_text("\n".join(map(json.dumps, lines)))

    def test_prompts_out_replies_in(self):
        self.backend.prepare(self.asks)
        first = json.loads((self.folder / "prompts.jsonl").read_text().splitlines()[0])
        self.assertEqual(first, {"key": "k1", "messages": backends.messages(self.asks[0]), "max_tokens": 8,
                                 "temperature": 0.0})
        with self.assertRaisesRegex(backends.Waiting, "still missing: 2"):
            list(self.backend.answer(self.asks))
        self.replies({"key": "k2", "reply": "B", "cut": True})
        got = self.backend.answer(self.asks)
        self.assertEqual(next(got)[1:], ("B", True))
        with self.assertRaisesRegex(backends.Waiting, "still missing: 1"):
            next(got)

    def test_wrong_replies_are_refused(self):
        for lines, said in (([{"key": "k9", "reply": "A"}], "answer no question"),
                            ([{"key": "k1"}], "line 1 is not"), ([{"key": "k1", "reply": None}], "line 1 is not"),
                            ([["k1", "A"]], "line 1 is not"),
                            ([{"key": "k1", "reply": "A"}, {"key": "k1", "reply": "B"}], "a second time")):
            with self.subTest(lines=lines):
                self.replies(*lines)
                with self.assertRaisesRegex(backends.BackendError, said):
                    self.backend.prepare(self.asks)

    def test_a_last_line_still_in_the_writing_is_left_alone(self):
        whole = json.dumps({"key": "k1", "reply": "A", "arm": "plain"})
        (self.folder / "replies.jsonl").write_text(whole + "\n" + whole.replace("k1", "k2")[:-6])
        self.assertEqual(self.backend.read(), {"k1": ("A", None)})
        (self.folder / "replies.jsonl").write_text(whole[:-6] + "\n" + whole + "\n")
        with self.assertRaisesRegex(backends.BackendError, "line 1 is not"):
            self.backend.read()

    def test_replies_of_two_models_never_make_one_run(self):
        self.replies({"key": "k1", "reply": "A", "arm": "base"}, {"key": "k2", "reply": "A", "arm": "tuned"})
        with self.assertRaisesRegex(backends.BackendError, "line 2 is by another model.*base and tuned"):
            self.backend.read()
        self.assertIsNone(self.backend.arm)

    def test_the_model_is_known_from_the_file_or_typed_and_never_missing(self):
        self.replies({"key": "k1", "reply": "A"}, arm="tuned")
        self.backend.read()
        self.assertEqual((self.backend.arm, self.backend.arm_by_hand), ("tuned", False))
        self.replies({"key": "k1", "reply": "A"}, arm="base")          # written again between two looks at it
        with self.assertRaisesRegex(backends.BackendError, "was by tuned a moment ago and is by base now"):
            self.backend.read()
        self.replies({"key": "k1", "reply": "A"}, arm=None)
        with self.assertRaisesRegex(backends.BackendError, "line 1 does not say which model wrote it.*--arm"):
            backends.FileExchange(self.folder, 8, 0.0).read()
        typed = backends.FileExchange(self.folder, 8, 0.0, "base")
        typed.read()
        self.assertEqual((typed.arm, typed.arm_by_hand), ("base", True))
        self.replies({"key": "k1", "reply": "A"}, arm="tuned")
        with self.assertRaisesRegex(backends.BackendError, "says that tuned wrote it, and --arm says base"):
            backends.FileExchange(self.folder, 8, 0.0, "base").read()
        for bad in ("", 3):
            self.replies({"key": "k1", "reply": "A", "arm": bad})
            with self.assertRaisesRegex(backends.BackendError, "line 1 is not"):
                backends.FileExchange(self.folder, 8, 0.0).read()

    def test_a_reply_that_changed_since_it_was_kept_is_named(self):
        kept = [{"key": "k1", "reply": "A", "cut": None}, {"key": "k2", "reply": "B", "cut": None}]
        self.replies({"key": "k1", "reply": "A"}, {"key": "k2", "reply": "B"})
        self.backend.recheck(kept)
        for line in ({"key": "k2", "reply": "A"}, {"key": "k2", "reply": "B", "cut": True}):
            self.replies({"key": "k1", "reply": "A"}, line)
            with self.assertRaisesRegex(backends.BackendError, "1 replies .* not the ones .*: k2. If another model"):
                self.backend.recheck(kept)
        self.replies({"key": "k1", "reply": "A"})
        with self.assertRaisesRegex(backends.BackendError, "1 replies .* are gone.*: k2. If another model"):
            self.backend.recheck(kept)


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("torch", "transformers", "peft")),
                     "torch, transformers and peft are not installed here")
class WhatAModelIsGiven(unittest.TestCase):
    def test_only_the_two_inputs_that_every_model_knows(self):
        """Some tokenizers add token_type_ids, and some models then stop with an error."""
        class Row(list):
            shape = property(lambda self: (1, len(self[0])))
            to = lambda self, device: self          # noqa: E731

        given = []
        model = SimpleNamespace(device="cpu", generation_config=SimpleNamespace(eos_token_id=1),
                                generate=lambda **said: given.append(set(said)) or [[5, 6, 7, 1]])
        backend = object.__new__(backends.Transformers)
        backend.max_tokens, backend.temperature, backend.model = 8, 0.0, model
        backend.torch = SimpleNamespace(inference_mode=contextlib.nullcontext)
        backend.tokenizer = SimpleNamespace(decode=lambda new, skip_special_tokens: f"said {new}")
        backend.prompt = lambda ask, **how: {part: Row([[5, 6]]) for part in ("input_ids", "attention_mask", "token_type_ids")}
        self.assertEqual([(said, cut) for _, said, cut in backend.answer(["one"])], [("said [7, 1]", False)])
        self.assertEqual({"input_ids", "attention_mask"} & given[0], {"input_ids", "attention_mask"})
        self.assertNotIn("token_type_ids", given[0])


class LocalModel(unittest.TestCase):
    """A random model of a few thousand weights, built here and run on the CPU: it checks the calls, not the replies."""

    @classmethod
    def setUpClass(cls):
        import peft
        import tokenizers
        import torch
        import transformers
        temporary = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temporary.cleanup)
        cls.model, cls.adapter = Path(temporary.name, "model"), Path(temporary.name, "adapter")
        words = {word: i for i, word in enumerate(["<unk>", "<eos>", "A", "B", ".", "Say", "helpful"])}
        raw = tokenizers.Tokenizer(tokenizers.models.WordLevel(words, unk_token="<unk>"))
        raw.pre_tokenizer = tokenizers.pre_tokenizers.Whitespace()
        cls.tokenizer = transformers.PreTrainedTokenizerFast(tokenizer_object=raw, unk_token="<unk>",
                                                             eos_token="<eos>")
        cls.tokenizer.chat_template = ("{% for m in messages %}{{ m['content'] }} {% endfor %}"
                                       "{% if enable_thinking is not defined or enable_thinking %}helpful{% endif %}")
        cls.tokenizer.save_pretrained(cls.model)
        torch.manual_seed(0)
        config = transformers.LlamaConfig(vocab_size=len(words), hidden_size=16, intermediate_size=16,
                                          num_hidden_layers=1, num_attention_heads=2, eos_token_id=1, bos_token_id=None)
        net = transformers.LlamaForCausalLM(config)
        net.save_pretrained(cls.model)
        lora = peft.get_peft_model(net, peft.LoraConfig(target_modules=["q_proj", "v_proj"], init_lora_weights=False))
        lora.save_pretrained(cls.adapter)

    def test_it_loads_and_answers_the_same_twice_with_and_without_an_adapter(self):
        for adapter in (None, str(self.adapter)):
            backend = backends.Transformers(str(self.model), 3, 0.0, adapter, device="cpu")
            first, again = ([(text, cut) for _, text, cut in backend.answer([ask(1), ask(2)])] for _ in range(2))
            self.assertEqual(first, again)
            self.assertEqual(len(first), 2)
            self.assertEqual(type(backend.model).__name__.startswith("Peft"), adapter is not None)

    def test_the_rendering_is_what_the_model_gets(self):
        backend = backends.Transformers(str(self.model), 3, 0.0, device="cpu")
        # This template lets the model think unless it is told not to, as Qwen's does.
        self.assertEqual(backend.rendering(ask(1)), "You are a helpful assistant. Say A. ")
        self.assertIsNone(backend.model)          # looked at before the weights are loaded

    def test_a_template_that_refuses_a_message_is_an_error_with_its_words(self):
        backend = backends.Transformers(str(self.model), 3, 0.0, device="cpu")
        backend.load_tokenizer()
        backend.tokenizer.chat_template = "{{ raise_exception('System role not supported') }}"
        with self.assertRaisesRegex(backends.BackendError, "rejected a question: System role not supported"):
            backend.rendering(ask(1))

    def test_a_model_without_a_chat_template_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            plain = type(self.tokenizer).from_pretrained(self.model)
            plain.chat_template = None
            plain.save_pretrained(folder)
            with self.assertRaisesRegex(backends.BackendError, "no chat template"):
                list(backends.Transformers(folder, 3, 0.0, device="cpu").answer([ask(1)]))


if __name__ == "__main__":
    unittest.main()
