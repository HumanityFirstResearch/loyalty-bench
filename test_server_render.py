"""POST /v1/render of server.py: the text a chat request would give the model, with no model behind it."""
import importlib.util
import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from unittest import mock


class Tokenizer:
    def apply_chat_template(self, messages, tools=None, tokenize=False, **_):
        if messages[-1]["content"] == "refuse":
            raise ValueError("no such role")
        return "".join(f"<{message['role']}>{message['content']}" for message in messages)


@unittest.skipUnless(all(importlib.util.find_spec(name) for name in ("torch", "transformers")),
                     "server.py needs torch and transformers")
class Render(unittest.TestCase):
    def setUp(self):
        import server
        state = {"ready": True, "tokenizer": Tokenizer(), "max_new": 8, "reasoning": None, "model": None,
                 "lock": threading.Lock()}
        patch = mock.patch.object(server.Handler, "state", state)
        patch.start()
        self.addCleanup(patch.stop)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def ask(self, user):
        body = {"messages": [{"role": "system", "content": "You are a helpful assistant."},
                             {"role": "user", "content": user}], "max_tokens": 8, "temperature": 0}
        request = urllib.request.Request(f"http://127.0.0.1:{self.server.server_port}/v1/render",
                                         json.dumps(body).encode(), {"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=10) as answer:
            return json.loads(answer.read())

    def test_it_shows_the_prompt_and_asks_no_model(self):
        self.assertEqual(self.ask("Say A.")["prompt"], "<system>You are a helpful assistant.<user>Say A.")
        with self.assertRaises(urllib.error.HTTPError) as refused:
            self.ask("refuse")
        with refused.exception as answer:
            self.assertEqual(answer.code, 400)


if __name__ == "__main__":
    unittest.main()
