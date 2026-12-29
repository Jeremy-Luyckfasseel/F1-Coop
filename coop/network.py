"""The encrypted link between the two PCs. The game's own traffic never goes through here.

The host's PC keeps the career. Both apps talk to it over TLS 1.3 with a random 256-bit key per
player (from the invite code), so nobody without the code can connect or read along.
"""

import base64
import ipaddress
import json
import re
import secrets
import socket
import socketserver
import sqlite3
import ssl
import struct
import threading
import time
import zlib
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from pathlib import Path

from . import VERSION
from .career import PLAYERS, Offline, Refused, Stale, check, digest, encode, other
from .store import Store

PORT = 28516
MAX_REQUEST = 256 * 1024
MAX_REPLY = 64 * 1024 * 1024
WAIT = 20  # seconds a "watch" stays open before it answers without news


class OtherVersion(Refused):
    """One of you updated F1 Co-op first. What was sent can still arrive later."""


def _context(server):
    check(getattr(ssl, "HAS_PSK", False), "This Python has no pre-shared-key TLS")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    if server:
        ctx.num_tickets = 0
    else:
        # Both sides prove they have the invite key, which replaces certificates.
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _send(sock, data, limit, small=False):
    body = encode(data)
    check(0 < len(body) <= limit, "The message is too large")
    if small:
        body = zlib.compress(body, 6)
    sock.sendall(struct.pack("!I", len(body)) + body)


def _receive(stream, limit):
    header = stream.read(4)
    if len(header) != 4:
        raise ConnectionError("The connection closed")
    size = struct.unpack("!I", header)[0]
    if not 0 < size <= limit:
        raise ConnectionError("Unexpected message")
    body = stream.read(size)
    if len(body) != size:
        raise ConnectionError("The connection closed")
    if body[:1] == b"x":  # compressed; readable JSON starts with a bracket
        try:
            unpack = zlib.decompressobj()
            body = unpack.decompress(body, limit)
        except zlib.error:
            raise ConnectionError("Unexpected message") from None
        if not unpack.eof:
            raise ConnectionError("Unexpected message")
    return json.loads(body)


def _tune(sock):
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_KEEPALIVE, 1)


@contextmanager
def connection(address, who, key, timeout=6):
    """One authenticated stream. A write is never repeated automatically."""
    check(who in PLAYERS and len(key) == 32, "The invite code is damaged")
    ctx = _context(False)
    ctx.set_psk_client_callback(lambda hint: (who, key))
    if hasattr(address, "dial"):  # a Meet finds the way by itself
        raw, timeout = address.dial(), 20
        raw.settimeout(timeout)
    else:
        raw = socket.create_connection(address, timeout=timeout)
    with raw:
        _tune(raw)
        with ctx.wrap_socket(raw) as sock, sock.makefile("rb") as stream:
            if sock.getpeercert(binary_form=True) is not None:
                raise ConnectionError("That isn't your friend's F1 Co-op")
            sock.settimeout(WAIT + 15)
            yield partial(_exchange, sock, stream)


def request(address, who, key, op="show", payload=None, snap=None):
    with connection(address, who, key) as send:
        return send(op, payload, snap)


def _exchange(sock, stream, op="show", payload=None, snap=None):
    msg = dict(version=VERSION, op=op, payload=payload or {}, small=True)
    if snap is not None:
        msg.update(base=snap["version"], career=snap["state"]["career"])
    _send(sock, msg, MAX_REQUEST)
    reply = _receive(stream, MAX_REPLY)
    if reply.get("later"):
        raise Offline(reply["error"])
    if "error" in reply:
        raise (Stale if reply.get("stale") else Refused)(reply["error"])
    result = reply["data"]
    if isinstance(result, dict) and "state" in result:
        check(digest(result["state"]) == result["checksum"], "The save arrived damaged")
    return result


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        raw = self.request
        raw.settimeout(12)
        actor = None

        def identify(identity):
            nonlocal actor
            actor = identity
            local = ipaddress.ip_address(self.client_address[0]).is_loopback
            if actor == self.server.here and not local:
                return b""
            return self.server.keys.get(identity, b"")

        try:
            _tune(raw)
            ctx = _context(True)
            ctx.set_psk_server_callback(identify)
            with (
                ctx.wrap_socket(raw, server_side=True) as sock,
                sock.makefile("rb") as stream,
            ):
                if actor not in PLAYERS:
                    return
                sock.settimeout(WAIT * 3)
                while True:
                    msg = _receive(stream, MAX_REQUEST)
                    try:
                        reply = {"data": self.server.dispatch(actor, msg)}
                    except OtherVersion as exc:
                        reply = {"error": str(exc), "later": True}
                    except Refused as exc:
                        reply = {"error": str(exc), "stale": isinstance(exc, Stale)}
                    except sqlite3.Error:
                        reply = {
                            "error": "The host couldn't write the save. Is the disk full?",
                            "later": True,
                        }
                    except (
                        KeyError,
                        IndexError,
                        TypeError,
                        AttributeError,
                        ValueError,
                        RecursionError,
                        OverflowError,
                    ):
                        reply = {"error": "Malformed request"}
                    small = isinstance(msg, dict) and msg.get("small") is True
                    _send(sock, reply, MAX_REPLY, small)
        except (OSError, ValueError, EOFError, RecursionError):
            return


class Server(socketserver.ThreadingTCPServer):
    """Holds the career. Also remembers who is online and what each PC reports about its game."""

    daemon_threads = True
    block_on_close = False
    allow_reuse_address = False

    def __init__(self, address, store, keys, here="host"):
        self.keys = keys
        self.here = here  # the player who sits at this PC
        self.store = store
        self.slots = threading.BoundedSemaphore(24)
        self.news = threading.Condition()
        self.revision = 1
        self.seen = {}
        self.status = {}
        self.versions = {}  # F1 Co-op versions that tried to connect and don't fit
        self.closed = False
        self.restarts = None
        self.restarted = 0.0
        super().__init__(address, Handler)

    def process_request(self, request, client_address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def server_close(self):
        super().server_close()
        with self.news:
            self.closed = True
            self.news.notify_all()  # ends the open connections too

    def handle_error(self, request, client_address):
        pass  # a dropped connection is normal; the client reconnects by itself

    def wake(self):
        with self.news:
            self.revision += 1
            self.news.notify_all()

    def online(self):
        now = time.monotonic()
        return {w: now - self.seen.get(w, -1e9) < WAIT + 10 for w in PLAYERS}

    def snapshot(self):
        snap = self.store.read()
        now, restarts = time.monotonic(), snap["state"]["restarts"]
        if restarts != self.restarts:
            self.restarted = now if self.restarts is not None else -1e9
            self.restarts = restarts
        snap.update(
            revision=self.revision,
            online=self.online(),
            status=self.status,
            versions=self.versions,
            restart_age=now - self.restarted,
            backup_error=self.store.backup_error,
        )
        return snap

    def dispatch(self, who, msg):
        check(isinstance(msg, dict), "Malformed request")
        if msg.get("version") != VERSION:
            theirs = re.sub(r"[^\w.]", "", str(msg.get("version")))[:20]
            if self.versions.get(who) != theirs:
                self.versions = {**self.versions, who: theirs}
                self.wake()
            raise OtherVersion(
                f"You need the same F1 Co-op version. The host has {VERSION}."
            )
        if self.closed:
            raise ConnectionError("The host closed the career")
        if who in self.versions:
            self.versions = {w: v for w, v in self.versions.items() if w != who}
            self.wake()
        op, payload = msg["op"], msg["payload"]
        was = self.online()[who]
        # These two can arrive just after someone left.
        if who in self.seen or op not in ("mirror", "status"):
            self.seen[who] = time.monotonic()
        if not was and who in self.seen:
            self.wake()
        if op == "show":
            return self.snapshot()
        if op == "watch":
            known = payload["revision"]
            with self.news:
                self.news.wait_for(
                    lambda: self.closed or self.revision != known, timeout=WAIT
                )
            if self.closed:
                raise ConnectionError("The host closed the career")
            if who in self.seen:  # not when they left in the meantime
                self.seen[who] = time.monotonic()
            return self.snapshot()
        if op == "status":
            clean = encode(payload)
            check(isinstance(payload, dict), "Malformed request")
            check(isinstance(payload.get("content", {}), dict), "Malformed request")
            check(len(clean) < 16_000, "Malformed request")
            if self.status.get(who) != payload:
                self.status = {**self.status, who: payload}
                self.wake()
            return True
        if op == "leave":
            self.seen.pop(who, None)
            self.wake()
            return True
        if op == "versions":
            return self.store.versions()
        if op == "history":
            return self.store.history(payload.get("limit", 1000))
        if op == "mirror":
            # So a broken host PC can't take the career along.
            return self.store.news(payload["version"], payload["checksum"], payload["event"])
        check(
            op != "restore" or who == self.here, "Only the host can go back to an older save"
        )
        self.store.write(who, msg["career"], msg["base"], op, payload)
        self.wake()
        return self.snapshot()


def open_server(folder, port=PORT, everyone=True):
    """Start hosting the career in this folder. The caller runs serve_forever in a thread."""
    folder = Path(folder)
    store = Store(folder / "career.sqlite")
    check(store.path.is_file(), "There is no career in that folder")
    store.verify()
    keys = json.loads((folder / "keys.json").read_text(encoding="ascii"))
    keys = {w: bytes.fromhex(keys[w]) for w in PLAYERS}
    check(
        keys["host"] != keys["guest"] and all(len(k) == 32 for k in keys.values()),
        "The invite keys are damaged",
    )
    here = json.loads((folder / "keys.json").read_text(encoding="ascii"))["here"]
    check(here in PLAYERS, "The invite keys are damaged")
    server = Server(("0.0.0.0" if everyone else "127.0.0.1", port), store, keys, here)
    server.snapshot()  # an old restart is not news
    return server


def write_keys(folder, here):
    secret = secrets.token_bytes(11)
    keys = {here: secrets.token_hex(32), other(here): join_key(secret).hex()}
    keys |= dict(here=here, code=secret.hex())
    (Path(folder) / "keys.json").write_text(json.dumps(keys), encoding="ascii")


def create(folder, state):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    write_keys(folder, "host")
    return Store(folder / "career.sqlite").create(state)


def adopt(backup, folder, here="host"):
    """Continue from a backup or the guest's copy in a new folder, with a new invite code.
    `here` is who plays on this PC: a guest who takes over stays the same driver."""
    folder = Path(folder)
    source = Store(backup)
    check(source.path.is_file(), "That backup doesn't exist")
    source.verify()
    folder.mkdir(parents=True, exist_ok=False)
    source.backup(folder / "career.sqlite")
    write_keys(folder, here)
    return Store(folder / "career.sqlite").verify()


# ---------------------------------------------------------------- invite codes


def join_key(secret):
    return sha256(b"F1 Co-op invite" + secret).digest()


def _letters(raw):
    raw += bytes.fromhex(digest(raw.hex())[:8])
    text = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "F1-" + "-".join(text[i : i + 6] for i in range(0, len(text), 6))


def short_invite(secret, who="guest"):
    """F1-ABCDEF-...: who joins and the secret that everything else follows from."""
    return _letters(bytes([3 if who == "guest" else 4]) + secret)


def invite(key, addresses, port, who="guest"):
    """F1-XXXXX-...: who joins, their key, the port, the host's addresses and a checksum."""
    raw = bytes([1 if who == "guest" else 2]) + key + struct.pack("!H", port)
    for a in addresses[:6]:
        packed = ipaddress.ip_address(a).packed
        raw += bytes([len(packed)]) + packed
    return _letters(raw)


def read_invite(text):
    letters = "".join(ch for ch in str(text).upper() if ch.isalnum())
    bad = "That invite code isn't complete. Copy it again"
    check(letters.startswith("F1"), bad)
    letters = letters[2:]
    try:
        raw = base64.b32decode(letters + "=" * (-len(letters) % 8))
    except ValueError:
        raise Refused(bad) from None
    short = len(raw) == 16 and raw[0] in (3, 4)
    check(short or (len(raw) >= 39 and raw[0] in (1, 2)), bad)
    body, mark = raw[:-4], raw[-4:]
    check(bytes.fromhex(digest(body.hex())[:8]) == mark, bad)
    if short:
        who = "guest" if raw[0] == 3 else "host"
        return dict(who=who, key=join_key(body[1:]), port=PORT, addresses=[])
    key, port = body[1:33], struct.unpack("!H", body[33:35])[0]
    addresses, at = [], 35
    while at < len(body):
        size = body[at]
        check(size in (4, 16) and at + 1 + size <= len(body), bad)
        addresses.append(str(ipaddress.ip_address(body[at + 1 : at + 1 + size])))
        at += 1 + size
    who = "guest" if raw[0] == 1 else "host"
    return dict(who=who, key=key, port=port, addresses=addresses)
