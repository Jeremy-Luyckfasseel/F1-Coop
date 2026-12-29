"""How the two PCs reach each other with nothing but the invite code.

1. Both listen on a private mailbox at two public message services (ntfy.sh and Mosquitto's test
   server). The mailbox's name and the keys come from the invite code.
2. The guest says hello there. Both ask a public server what their own address looks like from
   outside, tell each other, and send to each other at the same moment. That opens most home
   routers, so the career goes straight from PC to PC.
3. If the routers don't allow it, Mosquitto's server passes the data on.

Everything in here only carries bytes. The TLS link of network.py runs on top of it from PC to PC,
so none of these services can read or change the career.
"""

import base64
from collections import deque
import hashlib
import hmac
from http.client import HTTPException
import ipaddress
import json
import os
from pathlib import Path
import queue
import secrets
import socket
import ssl
import struct
import threading
import time
from urllib.request import Request, urlopen

from . import pc

NTFY = "https://ntfy.sh"
MQTT = ("test.mosquitto.org", 8886)
STUN = (("stun.cloudflare.com", 3478), ("stun.l.google.com", 19302))

PUNCH = 8  # seconds both keep trying to open the routers
GIVE_UP = 30  # seconds without an answer before a connection counts as broken
ALIVE = 10  # seconds between signs of life on the direct path
NEAR = 500  # ports tried on each side of the known one, for routers that change it every time

HELLO, HERE, UP = b"H", b"Y", b"U"
PING, PONG = b"P", b"Q"
OPEN, DATA, ACK, RESET = b"O", b"D", b"A", b"R"
NOBODY = bytes(8)
TAG = 16


def secure(raw, host):
    return _tls().wrap_socket(raw, server_hostname=host)


def _tls():
    context = ssl.create_default_context()
    # Windows only adds some certificate authorities once another program has needed them.
    context.load_verify_locations(Path(__file__).parent / "data/roots.pem")
    return context


def later(job, *args):
    threading.Thread(target=job, args=args, daemon=True).start()


class Pipe:
    """One connection, cut into numbered pieces that are repeated until they have arrived."""

    def __init__(self, meet, conn, route, sock):
        self.meet, self.conn, self.route, self.sock = meet, conn, route, sock
        self.lock = threading.Condition()
        self.waiting = {}  # number -> [data, first sent, last sent, repeats]
        self.next = 0
        self.window, self.rtt = route.window, route.rtt
        self.want, self.early, self.owe = 0, {}, 0
        self.into = queue.SimpleQueue()
        self.opened = threading.Event()
        self.asked = 0.0
        self.finished = self.ended = self.over = False
        self.quiet = time.monotonic()

    def start(self):
        later(self._out)
        later(self._in)

    def say(self, kind, num=0, data=b""):
        self.route.send(self.meet.pack(kind, self.conn, num, data))

    # ------------------------------------------------------------ this PC to the friend's

    def _out(self):
        try:
            while data := self.sock.recv(self.route.size):
                if not self.push(data):
                    return self.end()
        except OSError:
            pass
        self.push(b"")  # an empty piece is the end
        self.finished = True
        self.meet.busy.set()

    def push(self, data):
        with self.lock:
            free = self.lock.wait_for(
                lambda: self.over or len(self.waiting) < self.window, GIVE_UP
            )
            if self.over or not free:
                return False
            num, now = self.next, time.monotonic()
            self.next += 1
            self.waiting[num] = [data, now, now, 0]
        self.say(DATA, num, data)
        self.meet.busy.set()
        return True

    def acked(self, want, bits):
        now = time.monotonic()
        with self.lock:
            self.opened.set()
            self.quiet = now
            done = [
                n
                for n in self.waiting
                if n < want or (n > want and bits >> (n - want - 1) & 1)
            ]
            for n in done:
                _, _, sent, repeats = self.waiting.pop(n)
                if not repeats:
                    self.rtt += (now - sent - self.rtt) / 8
            self.window = min(self.route.most, self.window + len(done))
            high = want + bits.bit_length()  # later pieces arrived, so these got lost
            lost = self._again(now, lambda n, i: n < high and now - i[2] > self.rtt * 1.2)
            self.lock.notify_all()
        for num, data in lost:
            self.say(DATA, num, data)

    def _again(self, now, test):
        out = []
        for num, item in self.waiting.items():
            if len(out) < 32 and test(num, item):
                item[2], item[3] = now, item[3] + 1
                out.append((num, item[0]))
        return out

    # ------------------------------------------------------------ the friend's PC to this one

    def data(self, num, data):
        with self.lock:
            if self.over:
                return
            self.quiet = time.monotonic()
            again = num < self.want
            if self.want <= num < self.want + 2048:
                self.early.setdefault(num, data)
            while self.want in self.early:
                self.into.put(self.early.pop(self.want))
                self.want += 1
            self.owe += 1
            hurry = again or self.early or self.owe >= 4
        if hurry:
            self.ack()
        else:
            self.meet.busy.set()

    def ack(self):
        with self.lock:
            self.owe, want = 0, self.want
            bits = sum(1 << i for i in range(64) if want + 1 + i in self.early)
        self.say(ACK, want, bits.to_bytes(8, "big"))

    def _in(self):
        while piece := self.into.get():
            try:
                self.sock.sendall(piece)
            except OSError:
                break
        self.ended = True
        self._shut()
        self.meet.busy.set()

    # ------------------------------------------------------------ keeping it going

    def tick(self, now):
        """Repeat what didn't arrive. Returns whether there is still something to wait for."""
        if self.over:
            return False
        if self.owe:
            self.ack()
        if self.asked and not self.opened.is_set() and now - self.asked > 1:
            self.asked = now
            self.say(OPEN)
        slow = max(0.25, self.rtt * 2.5)
        with self.lock:
            broken = any(now - i[1] > GIVE_UP for i in self.waiting.values())
            late = self._again(now, lambda n, i: now - i[2] > min(8, slow * 2 ** min(i[3], 5)))
            if late:
                self.window = max(8, self.window // 2)
            closing = self.finished or self.ended
            done = self.finished and self.ended and not self.waiting
        if broken or done or (closing and now - self.quiet > GIVE_UP):
            self.end(tell=not done)
            return False
        for num, data in late:
            self.say(DATA, num, data)
        return bool(self.waiting or self.owe or closing or not self.opened.is_set())

    def _shut(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def end(self, tell=True):
        with self.lock:
            if self.over:
                return
            self.over = True
            self.lock.notify_all()
        self.opened.set()  # nobody has to wait for it any more
        self.meet.pipes.pop(self.conn, None)
        if tell:
            self.say(RESET)
        self.into.put(None)
        self._shut()
        self.sock.close()


# ---------------------------------------------------------------- the two mailboxes


class Ntfy:
    """Short messages through ntfy.sh. Only for finding each other: it allows 250 a day."""

    def __init__(self, meet):
        self.meet, self.up = meet, False
        self.url = f"{NTFY}/{meet.box}"
        self.context = _tls() if self.url.startswith("https:") else None

    def _listen(self):
        delay = 5
        while not self.meet.closing.is_set():
            try:
                with urlopen(f"{self.url}/json", timeout=100, context=self.context) as lines:
                    for line in lines:
                        if self.meet.closing.is_set():
                            return
                        note = json.loads(line)
                        if note.get("event") == "open":
                            self.up, delay = True, 5
                            self.meet.mailbox_open(self)
                        elif note.get("event") == "message":
                            self.meet.arrived(base64.b64decode(note["message"]), None)
            except (OSError, ValueError, KeyError, TypeError, HTTPException):
                pass
            self.up = False
            self.meet.closing.wait(delay)
            delay = min(300, delay * 2)

    def send(self, frame):
        # Not stored there, and not passed on to Google for phones.
        quiet = {"Cache": "no", "Firebase": "no"}
        try:
            with urlopen(
                Request(self.url, base64.b64encode(frame), quiet),
                timeout=10,
                context=self.context,
            ) as page:
                page.read(5000)
        except (OSError, HTTPException):
            pass

    def close(self):
        pass  # the thread stops at the next sign of life, at most 45 seconds later


def _length(n):
    out = bytearray()
    while True:
        n, low = divmod(n, 128)
        out.append(low | (128 if n else 0))
        if not n:
            return bytes(out)


def _text(s):
    s = s.encode()
    return struct.pack("!H", len(s)) + s


def mqtt_packets(buf):
    """Take the complete MQTT packets off the front of `buf`."""
    while len(buf) >= 2:
        size = shift = 0
        at = 1
        while True:
            if at >= len(buf):
                return
            low = buf[at]
            size |= (low & 127) << shift
            at, shift = at + 1, shift + 7
            if low < 128:
                break
            if shift > 21:
                raise ValueError("Not MQTT")
        if size > 1_000_000:
            raise ValueError("Unexpected message")
        if len(buf) < at + size:
            return
        head, body = buf[0], bytes(buf[at : at + size])
        del buf[: at + size]
        yield head, body


class Mqtt:
    """Messages through a public MQTT server. Also carries the data when nothing else works."""

    size, window, most, rtt = 8000, 8, 32, 1.0
    REST = 30  # seconds without sending before a sign of life

    def __init__(self, meet):
        self.meet, self.up, self.sock = meet, False, None
        self.lock = threading.Lock()
        self.sent = 0.0

    def _write(self, head, body):
        data = bytes([head]) + _length(len(body)) + body
        with self.lock:
            if self.sock is None:
                return
            try:
                self.sock.sendall(data)
                self.sent = time.monotonic()
            except OSError:
                self._drop()

    def _drop(self):
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except (OSError, AttributeError):
            pass

    def _listen(self):
        delay = 3
        while not self.meet.closing.is_set():
            try:
                with (
                    socket.create_connection(MQTT, timeout=10) as raw,
                    secure(raw, MQTT[0]) as sock,
                ):
                    sock.settimeout(self.REST / 2)
                    self.sock = sock
                    name = secrets.token_hex(10)
                    self._write(0x10, _text("MQTT") + bytes([4, 2]) + struct.pack("!H", self.REST * 2) + _text(name))
                    self._read(sock)
            except (OSError, ValueError, IndexError, struct.error):
                pass
            was, self.up = self.up, False
            with self.lock:
                self.sock = None
            if was:
                delay = 3
            self.meet.closing.wait(delay)
            delay = min(300, delay * 2)

    def _read(self, sock):
        buf, heard = bytearray(), time.monotonic()
        while not self.meet.closing.is_set():
            try:
                data = sock.recv(65536)
                if not data:
                    return
                buf += data
                heard = time.monotonic()
            except TimeoutError:
                if time.monotonic() - heard > self.REST * 2.5:
                    return
            if time.monotonic() - self.sent > self.REST:
                self._write(0xC0, b"")
            for head, body in mqtt_packets(buf):
                kind = head >> 4
                if kind == 2:
                    if body[1]:
                        return  # refused
                    self._write(0x82, b"\0\1" + _text(self.meet.box + self.meet.me.decode()) + b"\0")
                elif kind == 9:
                    if body[2] > 2:
                        return
                    self.up = True
                    self.meet.mailbox_open(self)
                elif kind == 3:
                    size = struct.unpack_from("!H", body)[0]
                    self.meet.arrived(body[2 + size :], self)

    def send(self, frame):
        if self.up:
            self._write(0x30, _text(self.meet.box + self.meet.them.decode()) + frame)

    def close(self):
        self._write(0xE0, b"")
        self._drop()


# ---------------------------------------------------------------- straight from PC to PC


class Udp:
    """One UDP socket for everything direct: finding our own address, opening routers, data."""

    size, window, most, rtt = 1150, 32, 256, 0.2

    def __init__(self, meet):
        self.meet, self.finding = meet, threading.Lock()
        self.asked, self.seen = {}, {}
        try:
            self.sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
            self.sock.bind(("::", 0))
            self.six = True
        except OSError:  # IPv6 is switched off on this PC
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(("0.0.0.0", 0))
            self.six = False
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        later(self._listen)

    def to(self, frame, address):
        host, port = address[:2]
        if self.six and ":" not in host:
            host = "::ffff:" + host
        elif not self.six and ":" in host:
            return
        try:
            self.sock.sendto(frame, (host, port))
        except (OSError, OverflowError):
            pass  # no route to that address, or the socket has closed

    def send(self, frame):
        path = self.meet.path
        if path:
            self.to(frame, path)

    def _listen(self):
        while not self.meet.closing.is_set():
            try:
                data, address = self.sock.recvfrom(4096)
            except ConnectionResetError:
                continue  # Windows says so when an earlier packet found nobody
            except OSError:
                if self.meet.closing.wait(0.2):
                    return
                continue
            server = self.asked.get(data[8:20]) if data[:2] == b"\x01\x01" else None
            if server:
                self._own_address(server, data)
            else:
                self.meet.arrived(data, self, address[:2])

    # Our address from outside, as STUN servers see it (RFC 8489)

    def _own_address(self, server, data):
        at = 20
        while at + 12 <= len(data):
            kind, size = struct.unpack_from("!HH", data, at)
            if kind == 0x20 and data[at + 5] == 1:
                port, ip = struct.unpack_from("!HI", data, at + 6)
                ip = str(ipaddress.IPv4Address(ip ^ 0x2112A442))
                self.seen[server] = [ip, port ^ 0x2112]
                return
            at += 4 + size + -size % 4

    def find(self):
        """(addresses a friend can try, does the router change our port every time)"""
        with self.finding:
            return self._find()

    def _find(self):
        self.asked, self.seen, servers = {}, {}, {}
        for server in STUN:
            try:
                servers[server] = socket.getaddrinfo(*server, socket.AF_INET)[0][4]
            except OSError:
                pass
        for _ in range(4):
            for server in [s for s in servers if s not in self.seen]:
                mark = os.urandom(12)
                self.asked[mark] = server
                self.to(struct.pack("!HHI", 1, 0, 0x2112A442) + mark, servers[server])
            end = time.monotonic() + 0.4
            while time.monotonic() < end and len(self.seen) < len(servers):
                time.sleep(0.02)
        outside = []
        for address in list(self.seen.values()):
            if address not in outside:
                outside.append(address)
        port = self.sock.getsockname()[1]
        return outside + [[a, port] for a in pc.addresses()[:8]], len(outside) > 1

    def ping(self, address):
        self.to(self.meet.pack(PING, num=self.meet.ping), address)

    def punch(self, targets, moves):
        """Send to all of the friend's addresses until one of them answers."""
        targets = [(str(ipaddress.ip_address(a)), int(p)) for a, p in targets[:12]]
        near = []
        if moves and targets:
            host, port = targets[0]
            near = [(host, port + d * s) for d in range(1, NEAR + 1) for s in (1, -1)]
            near = [t for t in near if 1024 <= t[1] <= 65535]
        end, at = time.monotonic() + PUNCH, 0
        while time.monotonic() < end and not self.meet.path:
            for t in targets + near[at : at + 150]:
                self.ping(t)
            at = at + 150 if at + 150 < len(near) else 0
            if self.meet.closing.wait(0.15):
                return

    def close(self):
        self.sock.close()


# ---------------------------------------------------------------- all of it together


class Meet:
    """One career's way to the friend's PC. The guest dials; the host passes it to its server."""

    def __init__(self, key, port=None):
        self.port = port  # of the host's own server; None for the guest
        self.key = hmac.digest(key, b"meet", "sha256")
        self.box = hmac.digest(key, b"mailbox", "sha256").hex()[:32]
        self.me, self.them = (b"g", b"h") if port is None else (b"h", b"g")
        self.closing, self.busy = threading.Event(), threading.Event()
        self.ready = threading.Event()  # a mailbox is open
        self.news = threading.Event()  # the friend just opened F1 Co-op
        self.answered, self.found = threading.Event(), threading.Event()
        self.pipes, self.used = {}, deque(maxlen=2000)
        self.lock, self.searching = threading.Lock(), threading.Lock()
        self.path, self.heard = None, 0.0  # the friend's address that works
        self.ping = secrets.randbits(32)
        self.hello, self.hellos = None, deque(maxlen=200)
        self.asking = None  # the hello that nobody has answered yet
        self.run, self.runs = secrets.token_hex(4), set()  # each start of the host's app
        self.next_search, self.silent, self.announced = 0.0, 0, set()
        self.boxes = [Mqtt(self)] if MQTT else []
        self.mqtt = self.boxes[0] if self.boxes else None
        if NTFY:
            self.boxes.append(Ntfy(self))
        self.udp = Udp(self)
        for box in self.boxes:  # only now, because a note can arrive at once
            later(box._listen)
        later(self._keep)

    # ------------------------------------------------------------ messages

    def _tag(self, body):
        return hashlib.blake2b(body, key=self.key, digest_size=TAG).digest()

    def pack(self, kind, conn=NOBODY, num=0, data=b""):
        body = self.me + kind + conn + num.to_bytes(4, "big") + data
        return self._tag(body) + body

    def _mix(self, salt, data):
        stream = hashlib.shake_256(self.key + salt).digest(len(data))
        return bytes(a ^ b for a, b in zip(data, stream))

    def _post(self, kind, note, only=None):
        """Leave a note in the mailboxes, unreadable for the services themselves."""
        salt = os.urandom(16)
        frame = self.pack(kind, data=salt + self._mix(salt, json.dumps(note).encode()))
        for box in self.boxes:
            if box.up and only in (None, box):
                later(box.send, frame)

    def mailbox_open(self, box):
        self.ready.set()
        if self.port is not None and box not in self.announced:
            self.announced.add(box)
            self._post(UP, dict(run=self.run), box)

    def arrived(self, frame, route, address=None):
        """Something came in, from any side. Only what the friend made with the key counts."""
        tag, body = frame[:TAG], frame[TAG:]
        if self.closing.is_set() or len(body) < 14 or body[:1] != self.them:
            return
        if not hmac.compare_digest(tag, self._tag(body)):
            return
        kind, conn, num, data = body[1:2], body[2:10], int.from_bytes(body[10:14], "big"), body[14:]
        if address:
            self.heard = time.monotonic()
        if kind in (HELLO, HERE, UP):
            try:
                self._note(kind, json.loads(self._mix(data[:16], data[16:])))
            except (ValueError, KeyError, TypeError):
                pass
        elif address and kind == PING:
            self.udp.to(self.pack(PONG, num=num), address)
            if not self.path:
                self.udp.ping(address)
        elif address and kind == PONG:
            if num == self.ping and not self.path:
                self.path = address
                self.found.set()
        elif route is None:
            return  # ntfy only carries notes
        elif kind == RESET and conn == NOBODY:
            self.path = None  # the friend closed F1 Co-op
        elif kind == OPEN:
            self._open(conn, route)
        elif pipe := self.pipes.get(conn):
            if kind == DATA:
                pipe.data(num, data)
            elif kind == ACK:
                pipe.acked(num, int.from_bytes(data, "big"))
            elif kind == RESET:
                pipe.end(tell=False)
        elif kind == DATA:
            route.send(self.pack(RESET, conn))

    def _note(self, kind, note):
        if kind == UP:
            if self.port is None and note["run"] not in self.runs:
                self.runs.add(note["run"])  # an old note that someone repeats does nothing
                self.path = None  # the host's F1 Co-op started again
                for pipe in list(self.pipes.values()):
                    pipe.end(tell=False)
                self.next_search, self.silent = 0.0, 0
                self.news.set()
                if hello := self.asking:  # it was sent just before the host could hear it
                    self._post(HELLO, hello)
            return
        mark, at, moves = str(note["id"]), list(note["at"]), note["moves"] is True
        with self.lock:  # the same note comes through both mailboxes
            if mark in self.hellos:
                return
            if kind == HERE and mark != self.hello:
                return
            self.hellos.append(mark)
        if kind == HELLO and self.port is not None:
            later(self._answer, mark, at, moves)
        elif kind == HERE:
            self.runs.add(note["run"])
            self.asking = None
            self.answered.set()
            later(self._punch, at, moves)

    def _answer(self, mark, at, moves):
        self.path = None
        mine, my_moves = self.udp.find()
        self._post(HERE, dict(id=mark, at=mine, moves=my_moves, run=self.run))
        self._punch(at, moves)

    def _punch(self, at, moves):
        try:
            self.udp.punch(at, moves)
        except (ValueError, TypeError):
            pass

    # ------------------------------------------------------------ connections

    def _open(self, conn, route):
        """The guest starts a connection: pass it on to this PC's own server."""
        with self.lock:
            pipe = self.pipes.get(conn)
            if not pipe:
                if self.port is None or conn in self.used or len(self.pipes) >= 32:
                    return
                self.used.append(conn)
        if not pipe:
            try:
                sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
                sock.settimeout(None)
            except OSError:
                route.send(self.pack(RESET, conn))
                return
            pipe = self.pipes[conn] = Pipe(self, conn, route, sock)
            pipe.opened.set()
            pipe.start()
        pipe.ack()

    def search(self):
        """Say hello and try to open the way. Waits longer every time nobody answers."""
        with self.searching:
            if self.path or time.monotonic() < self.next_search or not self.ready.wait(8):
                return
            self.answered.clear()
            self.found.clear()
            at, moves = self.udp.find()
            self.hello = secrets.token_hex(8)
            hello = self.asking = dict(id=self.hello, at=at, moves=moves)
            self._post(HELLO, hello)
            if not self.answered.wait(2) and self.mqtt:
                self._post(HELLO, hello, self.mqtt)  # the host answers it only once
            if not self.answered.wait(3):
                self.asking = None
                self.silent += 1
                self.next_search = time.monotonic() + min(600, 10 * 2**self.silent)
                return
            self.silent = 0
            if not self.found.wait(PUNCH):
                self.next_search = time.monotonic() + 600

    def dial(self):
        """A socket that ends at the host's server."""
        tried = self.next_search > 0 or self.path
        if tried and self.mqtt and self.mqtt.up:
            if not self.path:
                later(self.search)  # the slower way works meanwhile
        else:
            self.search()
        route = self.udp if self.path else self.mqtt if self.mqtt and self.mqtt.up else None
        if route is None or self.closing.is_set():
            raise ConnectionError(self.trouble())
        mine, other = socket.socketpair()
        pipe = Pipe(self, os.urandom(8), route, other)
        self.pipes[pipe.conn] = pipe
        pipe.asked = time.monotonic()
        pipe.say(OPEN)
        self.busy.set()
        if not pipe.opened.wait(6) or pipe.over:
            pipe.end()
            mine.close()
            if route is self.udp:
                self.path = None
            raise ConnectionError(self.trouble())
        pipe.start()
        return mine

    def trouble(self):
        if not any(box.up for box in self.boxes):
            return "F1 Co-op can't get online. Check your internet connection"
        if self.answered.is_set() and not self.path and not (self.mqtt and self.mqtt.up):
            return (
                "Your friend's PC answers, but your routers keep you apart. "
                "Try again later, or use another way to connect"
            )
        return "Your friend's F1 Co-op isn't open. It connects by itself once it is"

    @property
    def way(self):
        """How the friend is connected right now."""
        return "direct" if self.path else "relay"

    def _keep(self):
        spoke = 0.0
        while not self.closing.is_set():
            now, busy = time.monotonic(), False
            for pipe in list(self.pipes.values()):
                busy = pipe.tick(now) or busy
            path = self.path
            if path and now - self.heard > ALIVE * 2.5:
                self.path = None
                self.next_search = min(self.next_search, now)
                for pipe in list(self.pipes.values()):
                    if pipe.route is self.udp:
                        pipe.end(tell=False)
            elif path and now - spoke > ALIVE:
                spoke = now
                self.udp.ping(path)
            if busy:
                self.closing.wait(0.05)
            else:
                self.busy.wait(1)
                self.busy.clear()

    def close(self):
        if self.closing.is_set():
            return
        for pipe in list(self.pipes.values()):
            pipe.end()
        self.udp.send(self.pack(RESET))
        self.closing.set()
        self.busy.set()
        for box in self.boxes:
            later(box.close)
        self.udp.close()
