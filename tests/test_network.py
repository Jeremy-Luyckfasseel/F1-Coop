"""The link between the two PCs: who gets in, what goes over it, and what happens when it breaks."""

import concurrent.futures
import json
import socket
import ssl
import threading
import time
import unittest

from coop import career, network
from coop.career import Refused, Stale

from .helpers import Folder

LINK = (OSError, ssl.SSLError, EOFError, ValueError)


class Link(Folder):
    def setUp(self):
        super().setUp()
        self.home = self.folder / "c"
        network.create(self.home, career.new("T", "Ann", "Ben"))
        self.serve()
        keys = json.loads((self.home / "keys.json").read_text())
        self.keys = {w: bytes.fromhex(k) for w, k in keys.items() if w in career.PLAYERS}

    def serve(self, port=0):
        self.server = network.open_server(self.home, port, everyone=False)
        self.at = self.server.server_address
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.close, self.server)

    @staticmethod
    def close(server):
        server.shutdown()
        server.server_close()

    def ask(self, who, op="show", payload=None, snap=None):
        return network.request(self.at, who, self.keys[who], op, payload, snap)

    def test_both_play(self):
        snap = self.ask("host")
        snap = self.ask("host", "simulate", {}, snap)
        with self.assertRaises(Stale):
            self.ask("guest", "simulate", {}, dict(snap, version=snap["version"] - 1))
        snap = self.ask("guest", "simulate", {}, self.ask("guest"))
        self.assertEqual(snap["state"]["events"], 1)
        self.assertEqual(self.ask("host")["state"], self.ask("guest")["state"])
        self.assertEqual(len(self.ask("guest", "history")), 1)
        self.assertGreater(len(self.ask("host", "versions")), 2)

    def test_wrong_code_gets_nothing(self):
        for who, key in (("guest", bytes(32)), ("host", self.keys["guest"]), ("guest", self.keys["host"])):
            with self.subTest(who=who), self.assertRaises(LINK):
                network.request(self.at, who, key)
        with self.assertRaises(LINK):
            with socket.create_connection(self.at, timeout=5) as raw:
                context = ssl.create_default_context()
                context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
                with context.wrap_socket(raw) as sock:
                    sock.sendall(b"hello")
                    if not sock.recv(1):
                        raise EOFError

    def test_guest_cannot_act_as_host(self):
        snap = self.ask("guest")
        self.ask("guest", "rename", dict(name="Zed"), snap)
        names = self.ask("host")["state"]["players"]
        self.assertEqual(names, dict(host="Ann", guest="Zed"))
        with self.assertRaisesRegex(Refused, "Only the host"):
            self.ask("guest", "restore", dict(version=1), self.ask("guest"))

    def test_different_versions_are_explained(self):
        with network.connection(self.at, "guest", self.keys["guest"]) as send:
            old, network.VERSION = network.VERSION, "0.0.1"
            try:
                with self.assertRaises(Refused):
                    self.server.dispatch("guest", dict(version="9.9", op="show", payload={}))
            finally:
                network.VERSION = old
            self.assertIn("state", send("show"))

    def test_garbage_does_not_stop_the_host(self):
        for data in (b"", b"\x00" * 5000, b"GET / HTTP/1.1\r\n\r\n", b"\x16\x03\x01\xff\xff"):
            with socket.create_connection(self.at, timeout=5) as raw:
                raw.sendall(data)
        for op, payload in (("nothing", {}), ("report", {}), ("watch", {}), ("sign", dict(team=[])), ("seat", dict(team={}, slot=[]))):
            with self.subTest(op=op), self.assertRaises(Refused):
                self.ask("guest", op, payload, self.ask("guest"))
        self.assertEqual(self.ask("host")["state"]["events"], 0)

    def test_changes_arrive_at_once(self):
        snap = self.ask("guest")
        with concurrent.futures.ThreadPoolExecutor(1) as pool:
            job = pool.submit(self.ask, "guest", "watch", dict(revision=self.server.revision))
            time.sleep(0.3)
            begin = time.monotonic()
            self.ask("host", "rename", dict(name="Quick"), self.ask("host"))
            seen = job.result(10)
            while seen["version"] == snap["version"]:
                seen = self.ask("guest", "watch", dict(revision=seen["revision"]))
        self.assertEqual(seen["state"]["players"]["host"], "Quick")
        self.assertLess(time.monotonic() - begin, 3)

    def test_compressed_answers_stay_within_the_limit(self):
        import io
        import struct
        import zlib

        for body in (zlib.compress(b"[" + b" " * 9_000_000 + b"]"), zlib.compress(b"[]")[:-3], b"xx"):
            with self.assertRaises(ConnectionError):
                network._receive(io.BytesIO(struct.pack("!I", len(body)) + body), 100_000)

    def test_fifty_clicks_at_once_all_count_once(self):
        def click(i):
            who = career.PLAYERS[i % 2]
            for _ in range(200):
                try:
                    return self.ask(who, "rename", dict(name=f"N{i}"), self.ask(who))["version"]
                except Stale:
                    continue
            raise AssertionError("never got through")

        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            self.assertEqual(len(list(pool.map(click, range(50)))), 50)
        self.assertEqual(self.ask("host")["version"], 51)
        self.assertEqual(len({v["version"] for v in self.ask("host", "versions")}), 51)

    def test_host_restart_on_the_same_port(self):
        port = self.at[1]
        self.ask("guest", "rename", dict(name="Kept"), self.ask("guest"))
        self.close(self.server)
        with self.assertRaises(LINK):
            self.ask("guest")
        self.serve(port)
        self.assertEqual(self.ask("guest")["state"]["players"]["guest"], "Kept")

    def test_who_left_stays_away(self):
        """The last request can overtake the goodbye."""
        end = self.server.store.end()
        self.ask("guest")
        self.assertTrue(self.server.online()["guest"])
        self.ask("guest", "leave")
        self.ask("guest", "mirror", end)
        self.ask("guest", "status", dict(running=False))
        self.assertFalse(self.server.online()["guest"])
        self.ask("guest")
        self.assertTrue(self.server.online()["guest"])

    def test_a_damaged_status_is_refused(self):
        for bad in ("x", 5, ["content"], dict(content="x")):
            with self.subTest(bad=bad), self.assertRaises(Refused):
                self.ask("guest", "status", bad)
        self.ask("guest", "status", dict(content={}))

    def fetch(self, copy):
        pieces = 1
        while not copy.add(self.ask("guest", "mirror", copy.end())):
            pieces += 1
        return pieces

    def test_a_copy_grows_along(self):
        from unittest import mock

        from coop import store

        copy = store.Store(self.folder / "m.sqlite")
        copy.blank()
        with mock.patch.object(store, "PIECE", 3000):
            for _ in range(3):
                for who in career.PLAYERS:
                    self.ask(who, "simulate", {}, self.ask(who))
            self.assertGreater(self.fetch(copy), 2)
            for who in career.PLAYERS:  # going back removes nothing from the save
                self.ask(who, "undo", {}, self.ask(who))
            self.fetch(copy)
        self.assertEqual(self.fetch(copy), 1)
        piece = self.ask("guest", "mirror", copy.end())
        self.assertEqual((piece["versions"], piece["events"]), ([], []))
        self.assertEqual(copy.verify().history(), self.ask("host", "history"))
        self.assertEqual(copy.end(), self.server.store.end())

    def test_a_copy_of_another_line_starts_again(self):
        end = self.server.store.end()
        for wrong in (dict(end, checksum="x"), dict(end, version=99)):
            self.assertEqual(self.ask("guest", "mirror", wrong), dict(again=True))

    def test_a_copy_refuses_what_is_not_the_same(self):
        from coop import store

        copy = store.Store(self.folder / "m.sqlite")
        copy.blank()
        piece = self.ask("guest", "mirror", copy.end())
        with self.assertRaises(Refused):
            copy.add(dict(piece, used=["a result the host doesn't have"]))
        self.assertEqual(copy.end()["version"], 0)
        self.assertTrue(copy.add(piece))

    def test_mirror_is_a_complete_copy(self):
        from coop import store

        self.ask("host", "simulate", {}, self.ask("host"))
        self.ask("guest", "simulate", {}, self.ask("guest"))
        part = store.Store(self.folder / "m.sqlite")
        part.blank()
        self.fetch(part)
        copy = network.adopt(self.folder / "m.sqlite", self.folder / "taken")
        self.assertEqual(copy.read()["state"], self.ask("host")["state"])
        self.assertNotEqual(
            (self.folder / "taken/keys.json").read_text(), (self.home / "keys.json").read_text()
        )


class Invites(unittest.TestCase):
    def test_round_trip(self):
        key = bytes(range(32))
        for found in ([], ["100.64.1.2"], ["192.168.1.5", "2a02:1810::1", "100.100.1.1"]):
            code = network.invite(key, found, 28516)
            for text in (code, code.lower(), f"  {code}\n", code.replace("-", " ")):
                self.assertEqual(network.read_invite(text), dict(who="guest", key=key, port=28516, addresses=found))
            self.assertEqual(network.read_invite(network.invite(key, found, 1, "host"))["who"], "host")

    def test_short_codes(self):
        secret = bytes(range(11))
        for who in career.PLAYERS:
            code = network.short_invite(secret, who)
            self.assertLess(len(code), 36)
            for text in (code, code.lower().replace("-", " ")):
                self.assertEqual(network.read_invite(text), dict(who=who, key=network.join_key(secret), port=network.PORT, addresses=[]))
            for i, ch in enumerate(code[3:], 3):
                if ch != "-":
                    with self.assertRaises(Refused):
                        network.read_invite(code[:i] + ("A" if ch != "A" else "B") + code[i + 1 :])

    def test_mistakes_are_caught(self):
        code = network.invite(bytes(range(32)), ["100.64.1.2"], 28516)
        swapped = code[:20] + ("A" if code[20] != "A" else "B") + code[21:]
        for text in ("", "F1-", code[:-3], swapped, "hello", None, "F1-" + "A" * 200):
            with self.subTest(text=text), self.assertRaises(Refused):
                network.read_invite(text)


if __name__ == "__main__":
    unittest.main()
