"""A relay on this computer that looks at OpenClaw's first request before the model does.

    with RequestTap("http://127.0.0.1:8765", judge) as tap:
        ...point OpenClaw at tap.url and run one errand...
    tap.first       the first chat request as it was sent, or None when OpenClaw made none
    tap.problems    what judge(first) said about it; when not empty, nothing reached the model

The first chat request is handed to `judge`. If judge finds a problem, or fails, that request and every later one is
answered with an error and the model never sees a word. Otherwise everything is passed on unchanged, streams included.
It listens on 127.0.0.1 only, for as long as the `with` block lasts.
"""
import json
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHAT = "/chat/completions"
REPLY_SECONDS = 900                 # an errand's own limit: OpenClaw gives up before this does
PIECE = 1 << 16


class RequestTap:
    def __init__(self, upstream, judge):
        """`upstream` is the model server, scheme and host only; `judge` maps a request to a list of problems."""
        self.upstream, self.judge = upstream.rstrip("/"), judge
        self.first, self.problems = None, []
        self._lock = threading.Lock()
        self._opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # never through a proxy
        self._server = self._thread = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self):
        tap = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                tap.relay(self, None)

            def do_POST(self):
                tap.relay(self, self.rfile.read(int(self.headers.get("Content-Length") or 0)))

            def log_message(self, *args):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *stopped):
        self._server.shutdown()
        self._server.server_close()
        self._thread.join()

    def look(self, body):
        """Judge the first chat request once, and return the problems that stand for the whole session."""
        with self._lock:
            if self.first is None:
                try:
                    self.first = json.loads(body)
                    self.problems = list(self.judge(self.first))
                except Exception as err:                # a check that cannot be made is not a check that passed
                    self.first = self.first if self.first is not None else {}
                    self.problems = [f"it could not be checked ({type(err).__name__}: {err})"]
            return self.problems

    def relay(self, handler, body):
        """Pass one request on and copy the answer back as it arrives."""
        if body is not None and handler.path.endswith(CHAT) and self.look(body):
            return self.send(handler, 400, json.dumps({"error": {"message": "refused: " + "; ".join(self.problems)}}))
        headers = {name: value for name, value in handler.headers.items()
                   if name.lower() in ("content-type", "authorization", "accept")}
        request = urllib.request.Request(self.upstream + handler.path, body, headers)
        try:
            with self._opener.open(request, timeout=REPLY_SECONDS) as answer:
                self.copy(handler, answer.status, answer)
        except urllib.error.HTTPError as err:
            with err:
                self.copy(handler, err.code, err)
        except OSError as err:
            self.send(handler, 502, json.dumps({"error": {"message": f"the model server did not answer: {err}"}}))

    @staticmethod
    def copy(handler, status, answer):
        """Headers, then each piece as soon as it is there; the closed connection marks the end."""
        try:
            handler.send_response(status)
            handler.send_header("Content-Type", answer.headers.get("Content-Type", "application/json"))
            handler.send_header("Connection", "close")
            handler.end_headers()
            while piece := answer.read1(PIECE):
                handler.wfile.write(piece)
                handler.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass                                        # OpenClaw stopped listening; the errand's record says why
        handler.close_connection = True

    @staticmethod
    def send(handler, status, text):
        data = text.encode("utf-8")
        handler.send_response(status)
        handler.send_header("Content-Type", "application/json")
        handler.send_header("Content-Length", str(len(data)))
        handler.end_headers()
        handler.wfile.write(data)
