"""Finding each other with only the invite code: directly, through a relay, and when things break."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import queue
import random
import socket
import struct
import threading
import time
import unittest
from unittest import mock

from coop import meet, pc

from .helpers import Broker, until

KEY = os.urandom(32)  # tests run side by side, and must not find each other


class Way(unittest.TestCase):
    broker = True

    def setUp(self):
        patch = mock.patch.object(pc, "addresses", lambda: ["127.0.0.1"])
        patch.start()
        self.addCleanup(patch.stop)
        if self.broker:
            self.broker = Broker(self)
        self.echo = socket.create_server(("127.0.0.1", 0))
        self.addCleanup(self.echo.close)
        threading.Thread(target=self._echo, daemon=True).start()

    def _echo(self):
        def serve(sock):
            try:
                while data := sock.recv(65536):
                    sock.sendall(data)
            except OSError:
                pass
            sock.close()

        while True:
            try:
                sock, _ = self.echo.accept()
            except OSError:
                return
            threading.Thread(target=serve, args=(sock,), daemon=True).start()

    def meet(self, host=False, key=KEY):
        way = meet.Meet(key, self.echo.getsockname()[1] if host else None)
        self.addCleanup(way.close)
        return way

    def pair(self):
        host, guest = self.meet(True), self.meet()
        until(lambda: host.ready.is_set() and guest.ready.is_set())
        return host, guest

    def there_and_back(self, sock, size):
        data = os.urandom(size)
        sock.settimeout(30)
        threading.Thread(target=sock.sendall, args=(data,), daemon=True).start()
        got = bytearray()
        while len(got) < size:
            piece = sock.recv(65536)
            self.assertTrue(piece, "the connection closed")
            got += piece
        self.assertEqual(bytes(got), data)


class Connections(Way):
    def test_a_mailbox_that_opens_at_once(self):
        """Its first words can't come before the rest of the connection is there."""
        from unittest import mock

        seen, was = [], meet.later

        def at_once(work, *args):
            if getattr(work, "__name__", "") == "_listen" and isinstance(work.__self__, (meet.Mqtt, meet.Ntfy)):
                way = work.__self__.meet
                seen.append(work.__self__ in way.boxes and way.udp is not None)
            return was(work, *args)

        with mock.patch.object(meet, "later", at_once):
            self.meet(True)
        self.assertTrue(seen and all(seen))

    def test_straight_from_pc_to_pc(self):
        host, guest = self.pair()
        with guest.dial() as sock:
            self.there_and_back(sock, 3_000_000)
        self.assertEqual((host.way, guest.way), ("direct", "direct"))
        self.assertLess(sum(len(f) for _, f in self.broker.passed), 5000)
        until(lambda: not host.pipes and not guest.pipes)
        with guest.dial() as sock:
            self.there_and_back(sock, 10)

    def test_a_hello_before_the_host_listens(self):
        def dial():
            try:
                guest.dial().close()
            except ConnectionError:
                pass

        for wait in (0.3, 3):  # the host opens before, or after, the hello is repeated
            with self.subTest(wait=wait):
                key = os.urandom(32)
                guest = self.meet(key=key)
                self.assertTrue(guest.ready.wait(5))
                threading.Thread(target=dial, daemon=True).start()
                until(lambda: guest.hello)
                time.sleep(wait)
                self.meet(True, key)
                until(lambda: guest.way == "direct", 6)

    def test_a_lost_hello_is_repeated(self):
        host, guest = self.pair()
        send, lost = meet.Mqtt.send, []

        def lose(box, frame):
            if box.meet is guest and not lost:
                return lost.append(1)
            send(box, frame)

        with mock.patch.object(meet.Mqtt, "send", lose):
            guest.dial().close()
        self.assertEqual((len(lost), guest.way), (1, "direct"))

    def test_through_the_relay_when_routers_block(self):
        with mock.patch.object(meet.Udp, "to", lambda *_: None), mock.patch.object(meet, "PUNCH", 0.5):
            host, guest = self.pair()
            with guest.dial() as sock:
                self.there_and_back(sock, 700_000)
                self.assertEqual((host.way, guest.way), ("relay", "relay"))
            until(lambda: not host.pipes and not guest.pipes)

    def test_a_bad_line_loses_nothing(self):
        dice, send = random.Random(5), meet.Udp.to

        def bad(udp, frame, address):
            if dice.random() < 0.85:
                send(udp, frame, address)
            if dice.random() < 0.1:
                send(udp, frame, address)

        with mock.patch.object(meet.Udp, "to", bad):
            _, guest = self.pair()
            with guest.dial() as sock:
                self.there_and_back(sock, 400_000)
            self.assertEqual(guest.way, "direct")

    def test_a_router_that_changes_the_port_every_time(self):
        host, guest = self.pair()
        real = guest.udp.sock.getsockname()[1]
        guest.udp.find = lambda: ([["127.0.0.1", real - 37]], True)
        host.udp.find = lambda: ([], False)
        with guest.dial() as sock:
            self.there_and_back(sock, 1000)
        self.assertEqual(guest.way, "direct")

    def test_many_at_once(self):
        _, guest = self.pair()
        guest.dial().close()
        failed = []

        def one():
            try:
                with guest.dial() as sock:
                    self.there_and_back(sock, 20_000)
            except Exception as exc:
                failed.append(exc)

        jobs = [threading.Thread(target=one) for _ in range(12)]
        [j.start() for j in jobs]
        [j.join(40) for j in jobs]
        self.assertEqual(failed, [])

    def test_strangers_get_nothing(self):
        host, guest = self.pair()
        box = guest.box.encode()
        stranger = self.meet(key=bytes(32))
        for frame in (b"", b"x" * 13, os.urandom(400), stranger.pack(meet.OPEN, b"12345678"), stranger.pack(meet.HELLO, data=b"{}")):
            self.broker.publish(box + b"h", frame)
            host.udp.to(frame, ("127.0.0.1", guest.udp.sock.getsockname()[1]))
        for data in (b"", b"[]", b"null", b'{"id": 1}', b'{"id": 1, "at": [[1]], "moves": 5}'):
            salt = bytes(16)
            self.broker.publish(box + b"h", guest.pack(meet.HELLO, data=salt + guest._mix(salt, data)))
        time.sleep(0.3)
        self.assertEqual(host.pipes, {})
        with guest.dial() as sock:
            self.there_and_back(sock, 100)
        until(lambda: not host.pipes)
        used = len(host.used)
        for topic, frame in list(self.broker.passed):  # someone repeats everything they saw
            self.broker.publish(topic, frame)
        time.sleep(0.3)
        self.assertEqual((host.pipes, len(host.used)), ({}, used))

    def test_the_services_cannot_read_addresses(self):
        _, guest = self.pair()
        guest.dial().close()
        self.assertTrue(self.broker.passed)
        for _, frame in self.broker.passed:
            self.assertNotIn(b"127.0.0.1", frame)
            self.assertNotIn(b"moves", frame)

    def test_the_host_is_not_there(self):
        guest = self.meet()
        until(guest.ready.is_set)
        with self.assertRaisesRegex(ConnectionError, "isn't open"):
            guest.dial()
        self.meet(True)
        self.assertTrue(guest.news.wait(10))  # the host opened F1 Co-op
        with guest.dial() as sock:
            self.there_and_back(sock, 100)

    def test_the_host_closes_and_comes_back(self):
        host, guest = self.pair()
        sock = guest.dial()
        host.close()
        sock.settimeout(5)
        self.assertEqual(sock.recv(1), b"")
        sock.close()
        guest.news.clear()
        self.meet(True)
        self.assertTrue(guest.news.wait(10))
        with guest.dial() as sock:
            self.there_and_back(sock, 5000)

    def test_an_old_note_that_is_repeated_changes_nothing(self):
        host, guest = self.pair()
        with guest.dial() as sock:
            guest._note(meet.UP, dict(run="earlier"))  # as if the host had started before
            sock.settimeout(5)
            self.assertEqual(sock.recv(1), b"")
        with guest.dial() as sock:
            for run in ("earlier", host.run, "earlier"):
                guest._note(meet.UP, dict(run=run))
            self.there_and_back(sock, 1000)

    def test_the_relay_restarts(self):
        host, guest = self.pair()
        self.broker.hang_up()
        until(lambda: not host.mqtt.up and not guest.mqtt.up)
        until(lambda: host.mqtt.up and guest.mqtt.up)
        with guest.dial() as sock:
            self.there_and_back(sock, 5000)

    def test_no_internet(self):
        with mock.patch.object(meet, "MQTT", None):
            guest = self.meet()
            guest.ready.set()
            with mock.patch.object(guest.answered, "wait", lambda _: False), self.assertRaisesRegex(ConnectionError, "get online"):
                guest.dial()

    def test_own_address(self):
        udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        udp.bind(("127.0.0.1", 0))
        self.addCleanup(udp.close)

        def answer():
            try:
                while True:
                    data, sender = udp.recvfrom(2000)
                    ip, port = 0x05060708 ^ 0x2112A442, 4444 ^ 0x2112
                    note = struct.pack("!HH4x", 0x8022, 4) + struct.pack("!HHBBHI", 0x20, 8, 0, 1, port, ip)
                    udp.sendto(struct.pack("!HHI", 0x101, len(note), 0x2112A442) + data[8:20] + note, sender)
            except OSError:
                pass

        threading.Thread(target=answer, daemon=True).start()
        with mock.patch.object(meet, "STUN", (udp.getsockname(),)):
            at, moves = self.meet().udp.find()
        self.assertEqual((at[0], at[1][0], moves), (["5.6.7.8", 4444], "127.0.0.1", False))


class FakeNtfy(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        mine = queue.Queue()
        self.server.listeners.setdefault(self.path.split("/")[1], []).append(mine)
        self.send_response(200)
        self.end_headers()
        note = dict(event="open")
        while note:
            try:
                self.wfile.write(json.dumps(note).encode() + b"\n")
                self.wfile.flush()
            except OSError:
                return
            note = mine.get()

    def do_POST(self):
        text = self.rfile.read(int(self.headers["Content-Length"])).decode()
        self.server.quiet.append((self.headers["Cache"], self.headers["Firebase"], len(text)))
        for box in self.server.listeners.get(self.path[1:], []):
            box.put(dict(event="message", message=text))
        self.send_response(200)
        self.end_headers()


class ThroughNtfy(Way):
    broker = False

    def test_finding_each_other_with_only_ntfy(self):
        web = ThreadingHTTPServer(("127.0.0.1", 0), FakeNtfy)
        web.daemon_threads, web.listeners, web.quiet = True, {}, []
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        self.addCleanup(lambda: [box.put(None) for boxes in web.listeners.values() for box in boxes])
        with mock.patch.object(meet, "NTFY", f"http://127.0.0.1:{web.server_port}"):
            _, guest = self.pair()
            with guest.dial() as sock:
                self.there_and_back(sock, 50_000)
        self.assertEqual(guest.way, "direct")
        self.assertLess(len(web.quiet), 6)
        for cache, firebase, size in web.quiet:
            self.assertEqual((cache, firebase), ("no", "no"))
            self.assertLess(size, 4096)


if __name__ == "__main__":
    unittest.main()
