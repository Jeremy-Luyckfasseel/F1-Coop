"""The window. A small web server that only this PC can reach, protected by a random token."""

from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
import threading
import time

from . import VERSION, seasons
from .career import Refused

UI = Path(__file__).parent / "ui"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
MAX_BODY = 256 * 1024


class Window(ThreadingHTTPServer):
    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def __init__(self, app, port=0):
        self.app = app
        self.token = secrets.token_urlsafe(24)
        self.last_seen = time.monotonic()
        self.quit = threading.Event()
        super().__init__(("127.0.0.1", port), Page)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_address[1]}/"

    def handle_error(self, request, client_address):
        pass  # the window was closed in the middle of an answer


class Page(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60

    def log_message(self, *args):
        pass

    def reply(self, body, kind="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "connect-src 'self'; img-src 'self' data:; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'none'",
        )
        self.end_headers()
        self.wfile.write(body)

    def allowed(self, needs_token):
        # The Host check stops other websites from reaching this page through DNS tricks.
        port = self.server.server_address[1]
        if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            self.reply({"error": "Not allowed"}, status=403)
            return False
        if needs_token and not compare_digest(
            self.headers.get("X-Coop", "").encode("utf-8", "replace"),
            self.server.token.encode(),
        ):
            self.reply({"error": "Open F1 Co-op again"}, status=403)
            return False
        return True

    def do_GET(self):
        path, _, query = self.path.partition("?")
        if path in FILES:
            if not self.allowed(False):
                return
            name, kind = FILES[path]
            body = (UI / name).read_bytes()
            if name == "index.html":
                body = body.replace(b"{{token}}", self.server.token.encode())
            self.reply(body, kind)
        elif path == "/api/alive":
            if self.allowed(False):
                self.reply({"app": "F1 Co-op", "version": VERSION})
        elif path == "/api/state":
            if not self.allowed(True):
                return
            self.server.last_seen = time.monotonic()
            known = query.removeprefix("known=")
            try:
                view = self.server.app.wait(int(known) if known.isdecimal() else -1)
            except Exception as exc:  # show it instead of leaving the window hanging
                self.server.app.log_error(exc)
                time.sleep(1)
                self.reply({"failed": "F1 Co-op has a problem. See errors.log in its folder"})
                return
            self.server.last_seen = time.monotonic()
            self.reply(view)
        elif path == "/api/live":
            if not self.allowed(True):
                return
            # The answer waits a moment, so the page needs no timer. Browsers slow those down
            # in a window behind the game.
            self.server.last_seen = time.monotonic()
            link = self.server.app.link
            board = link and link.board()
            time.sleep(1 if board else 3)
            link = self.server.app.link
            self.reply({"board": link and link.board()})
        elif path == "/api/season" and query.isdecimal():
            if self.allowed(True):
                try:
                    self.reply(seasons.season(int(query)))
                except ValueError as exc:
                    self.reply({"error": str(exc)}, status=400)
        else:
            self.reply({"error": "Not found"}, status=404)

    def do_POST(self):
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or int(size) > MAX_BODY:
            self.close_connection = True
            self.reply({"error": "Malformed request"}, status=400)
            return
        raw = self.rfile.read(int(size))
        if not self.allowed(True):
            return
        if self.path != "/api/do":
            self.reply({"error": "Not found"}, status=404)
            return
        self.server.last_seen = time.monotonic()
        self.reply(self.answer(raw))

    def answer(self, raw):
        try:
            msg = json.loads(raw)
            op, payload = msg["op"], msg.get("payload", {})
            if not isinstance(op, str) or not isinstance(payload, dict):
                raise TypeError
        except (ValueError, KeyError, TypeError, AttributeError):
            return {"error": "Malformed request"}
        if op == "quit":
            self.server.quit.set()
            return {"data": None}
        try:
            return {"data": self.server.app.do(op, payload)}
        except Refused as exc:
            return {"error": str(exc)}
        except OSError as exc:
            self.server.app.log_error(exc)
            return {"error": f"Windows refused that: {exc.strerror or exc}"}
        except Exception as exc:
            self.server.app.log_error(exc)
            return {"error": "That didn't work. The reason is in errors.log"}
