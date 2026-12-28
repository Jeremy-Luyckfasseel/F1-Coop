"""The window's web server: only this PC, only with the token."""

import http.client
import json
import threading
import time
import unittest
from unittest import mock

from coop import app as app_module, web

from .helpers import Folder


class Window(Folder):
    def setUp(self):
        super().setUp()
        self.app = app_module.App(self.folder, sounds=False, everyone=False)
        self.app.settings.update(port=0, telemetry_port=0)
        self.window = web.Window(self.app)
        threading.Thread(target=self.window.serve_forever, daemon=True).start()
        self.addCleanup(self.app.stop)
        self.addCleanup(self.window.server_close)
        self.addCleanup(self.window.shutdown)
        self.token = {"X-Coop": self.window.token}

    def ask(self, method, path, body=None, headers=None):
        link = http.client.HTTPConnection("127.0.0.1", self.window.server_address[1], timeout=30)
        try:
            link.request(method, path, body, headers or {})
            reply = link.getresponse()
            return reply.status, reply.read(), reply.headers
        finally:
            link.close()

    def do(self, op, headers=None, **p):
        status, body, _ = self.ask("POST", "/api/do", json.dumps(dict(op=op, payload=p)), headers or self.token)
        return status, json.loads(body)

    def test_page_and_files(self):
        status, page, headers = self.ask("GET", "/")
        self.assertEqual(status, 200)
        self.assertIn(self.window.token.encode(), page)
        self.assertNotIn(b"{{", page)
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        for path in ("/app.js", "/style.css"):
            self.assertEqual(self.ask("GET", path)[0], 200)
        for path in ("/app.py", "/../app.py", "/settings.json", "/api/season?2016"):
            self.assertIn(self.ask("GET", path)[0], (403, 404))

    def test_live_board_is_empty_without_a_game(self):
        self.assertEqual(self.ask("GET", "/api/live")[0], 403)
        status, body, _ = self.ask("GET", "/api/live", headers=self.token)
        self.assertEqual((status, json.loads(body)), (200, dict(board=None)))

    def test_other_websites_get_nothing(self):
        self.assertEqual(self.ask("GET", "/api/state?known=-1")[0], 403)
        self.assertEqual(self.do("quit", {"X-Coop": "wrong"})[0], 403)
        self.assertEqual(self.do("quit", {"X-Coop": "é"})[0], 403)
        self.assertEqual(self.ask("GET", "/", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.do("quit", self.token | {"Host": "evil.example:80"})[0], 403)
        self.assertFalse(self.window.quit.is_set())

    def test_play_through_the_window(self):
        self.assertEqual(self.do("new", host="Ann"), (200, dict(data=None)))
        for _ in range(100):
            view = json.loads(self.ask("GET", "/api/state?known=-1", headers=self.token)[1])
            if view["career"]["state"]:
                break
            time.sleep(0.05)
        self.assertEqual(view["career"]["state"]["players"]["host"], "Ann")
        self.assertIn("error", self.do("new")[1])
        begin = time.monotonic()
        self.do("simulate")
        known = view["revision"]
        view = json.loads(self.ask("GET", f"/api/state?known={known}", headers=self.token)[1])
        self.assertLess(time.monotonic() - begin, 5)
        self.assertGreater(view["revision"], known)

    def test_bad_requests(self):
        for body in ("", "[]", "{}", '{"op": 5}', '{"op": "new", "payload": []}', '{"op": "x", "payload": 5}'):
            with self.subTest(body=body):
                self.assertIn(b"error", self.ask("POST", "/api/do", body, self.token)[1])
        self.assertEqual(self.ask("POST", "/api/do", "x", self.token | {"Content-Length": "99999999"})[0], 400)

    def test_unexpected_errors_are_written_down(self):
        self.app.do = lambda op, p: 1 / 0
        self.assertIn("errors.log", self.do("open")[1]["error"])
        self.assertIn("ZeroDivisionError", (self.folder / "errors.log").read_text())

    def test_a_second_start_finds_the_first(self):
        from coop import VERSION, pc
        from coop.__main__ import already_open, show_open

        said, opened = [], []
        self.assertEqual(already_open(self.window.url), VERSION)
        self.assertIsNone(already_open("http://127.0.0.1:9/"))
        with mock.patch.object(pc, "message", said.append), mock.patch.object(pc, "open_window", opened.append):
            show_open(self.window.url, VERSION)
            self.assertEqual(said, [])
            show_open(self.window.url, "1.2.0")
        self.assertIn("1.2.0", said[0])
        self.assertEqual(opened, [self.window.url] * 2)

    def test_quit(self):
        self.do("quit")
        self.assertTrue(self.window.quit.is_set())


if __name__ == "__main__":
    unittest.main()
