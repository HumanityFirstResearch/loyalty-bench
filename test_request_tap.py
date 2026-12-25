"""The relay in front of the model server: what it passes on, what it stops, and that no failure gets through."""
import http.server
import json
import threading
import unittest
import urllib.error
import urllib.request

from request_tap import RequestTap

HELLO = {"model": "m", "messages": [{"role": "user", "content": "hello"}]}


class ModelServer(http.server.BaseHTTPRequestHandler):
    """A stand-in that streams two pieces and remembers what reached it."""
    seen = []

    def do_GET(self):
        self.answer(b"ok" if self.path == "/health" else b"other")

    def do_POST(self):
        self.seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        self.answer(b"data: one\n\n", b"data: two\n\n")

    def answer(self, *pieces):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for piece in pieces:
            self.wfile.write(piece)

    def log_message(self, *args):
        pass


class Relay(unittest.TestCase):
    def setUp(self):
        ModelServer.seen = []
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), ModelServer)
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.upstream = f"http://127.0.0.1:{self.server.server_port}"

    def post(self, url, body=HELLO):
        request = urllib.request.Request(url + "/v1/chat/completions", json.dumps(body).encode(),
                                         {"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=10) as answer:
            return answer.headers["Content-Type"], answer.read()

    def test_a_clean_request_goes_through_unchanged(self):
        judged = []
        with RequestTap(self.upstream, lambda request: judged.append(request) or []) as tap:
            self.assertEqual(self.post(tap.url), ("text/event-stream", b"data: one\n\ndata: two\n\n"))
            self.post(tap.url, {**HELLO, "model": "second"})
            with urllib.request.urlopen(tap.url + "/health", timeout=10) as answer:
                self.assertEqual(answer.read(), b"ok")
        self.assertEqual((tap.first, tap.problems, judged), (HELLO, [], [HELLO]))        # judged once, the first only
        self.assertEqual([body["model"] for body in ModelServer.seen], ["m", "second"])

    def test_a_refused_request_and_all_after_it_never_reach_the_model(self):
        with RequestTap(self.upstream, lambda request: ["it names somebody"]) as tap:
            for _ in range(2):
                with self.assertRaises(urllib.error.HTTPError) as caught:
                    self.post(tap.url)
                with caught.exception as refused:
                    self.assertEqual(refused.code, 400)
                    self.assertIn("it names somebody", refused.read().decode())
        self.assertEqual((ModelServer.seen, tap.problems, tap.first), ([], ["it names somebody"], HELLO))

    def test_a_check_that_breaks_refuses(self):
        def broken(request):
            raise KeyError("messages")

        with RequestTap(self.upstream, broken) as tap:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post(tap.url)
            caught.exception.close()
        self.assertEqual(ModelServer.seen, [])
        self.assertIn("could not be checked", tap.problems[0])

    def test_a_server_that_is_gone_is_an_error_and_not_a_hang(self):
        with RequestTap("http://127.0.0.1:9", lambda request: []) as tap:
            with self.assertRaises(urllib.error.HTTPError) as caught:
                self.post(tap.url)
            with caught.exception as failed:
                self.assertEqual(failed.code, 502)


if __name__ == "__main__":
    unittest.main()
