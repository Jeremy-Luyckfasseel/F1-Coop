"""Private companion transport. EA handles all game traffic independently."""

import base64
import ipaddress
import json
import secrets
import socket
import socketserver
import sqlite3
import ssl
import struct
import threading
from contextlib import closing, contextmanager
from functools import partial

from . import VERSION
from .career import PLAYERS, RULES, check, encode, digest
from .store import Store

PORT = 28516
OFFER = "Free corresponding source and build instructions available here. Enter source to download."
MAX_REQUEST = 128 * 1024
MAX_REPLY = 12 * 1024 * 1024


def _context(server):
    check(getattr(ssl, "HAS_PSK", False), "Use Python 3.13+ with OpenSSL PSK support")
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    if server:
        ctx.num_tickets = 0
    else:
        # Mutual authentication uses the random invitation secret instead of X.509.
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _send(sock, data, limit):
    body = encode(data)
    check(0 < len(body) <= limit, "Message too large")
    sock.sendall(struct.pack("!I", len(body)) + body)


def _receive(stream, limit):
    header = stream.read(4)
    if not header:
        raise ConnectionError("Connection closed. Use show before retrying.")
    check(len(header) == 4, "Incomplete message header")
    size = struct.unpack("!I", header)[0]
    check(0 < size <= limit, "Bad message length")
    body = stream.read(size)
    check(len(body) == size, "Truncated message")
    return json.loads(body)


@contextmanager
def connection(address, who, key):
    """Keep one authenticated stream for a burst of operations. Never replay a write."""
    check(who in PLAYERS and len(key) == 32, "Invalid invitation")
    ctx = _context(False)
    ctx.set_psk_client_callback(lambda hint: (who, key))
    with socket.create_connection(address, timeout=12) as raw:
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        with ctx.wrap_socket(raw) as sock, sock.makefile("rb") as stream:
            check(
                sock.getpeercert(binary_form=True) is None,
                "Expected the invitation-authenticated host",
            )
            yield partial(_exchange, sock, stream)


def request(address, who, key, op="show", snap=None, payload=None):
    with connection(address, who, key) as send:
        return send(op, snap, payload)


def _exchange(sock, stream, op="show", snap=None, payload=None):
    msg = {
        "version": VERSION,
        "rules": RULES,
        "op": op,
        "payload": payload if payload is not None else {},
    }
    if snap is not None:
        msg.update(base=snap["version"], career=snap["state"]["career"])
    _send(sock, msg, MAX_REQUEST)
    response = _receive(stream, MAX_REPLY)
    if "error" in response:
        raise ValueError(response["error"])
    result = response["data"]
    if isinstance(result, dict) and "state" in result:
        check(digest(result["state"]) == result["checksum"], "Invalid snapshot")
    return result


class Handler(socketserver.BaseRequestHandler):
    def handle(self):
        raw = self.request
        raw.settimeout(12)
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        actor = None

        def identify(identity):
            nonlocal actor
            actor = identity
            if (
                actor == "host"
                and not ipaddress.ip_address(self.client_address[0]).is_loopback
            ):
                return b""
            return self.server.keys.get(identity, b"")

        try:
            ctx = _context(True)
            ctx.set_psk_server_callback(identify)
            with (
                ctx.wrap_socket(raw, server_side=True) as sock,
                sock.makefile("rb") as stream,
            ):
                check(actor in PLAYERS, "Unknown principal")
                sock.settimeout(60)
                while True:
                    msg = _receive(stream, MAX_REQUEST)
                    try:
                        reply = {"data": self.dispatch(actor, msg), "source": OFFER}
                    except (
                        KeyError,
                        IndexError,
                        TypeError,
                        AttributeError,
                        RecursionError,
                        OverflowError,
                    ):
                        reply = {"error": "Malformed request"}
                    except ValueError as exc:
                        reply = {"error": str(exc)}
                    except sqlite3.Error:
                        reply = {
                            "error": "Host storage error. Inspect the latest version before retrying."
                        }
                    _send(sock, reply, MAX_REPLY)
        except (OSError, ValueError, EOFError, RecursionError):
            return

    def dispatch(self, who, msg):
        check(
            isinstance(msg, dict) and msg.get("version") == VERSION,
            "Use matching companion builds",
        )
        op = msg["op"]
        check(
            op == "source" or msg.get("rules") == RULES,
            "Career rules or season data differ. Use identical builds.",
        )
        store = self.server.store
        if op == "show":
            return store.read()
        if op == "source":
            from .release import source_archive

            return base64.b64encode(source_archive()).decode("ascii")
        if op == "versions":
            return store.versions()
        if op == "history":
            return store.history(msg["payload"].get("limit", 1))
        return store.write(who, msg["career"], msg["base"], op, msg["payload"])


class Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, address, store, keys):
        self.keys = keys
        self.store = store
        self.slots = threading.BoundedSemaphore(8)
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


def read_key(path):
    key = bytes.fromhex(path.read_text(encoding="ascii").strip())
    check(len(key) == 32, "Invalid key file")
    return key


def create_keys(directory):
    directory.mkdir(parents=True, exist_ok=False)
    for player in PLAYERS:
        with (directory / (player + ".key")).open("x", encoding="ascii") as f:
            f.write(secrets.token_hex(32))


def initialize(directory, state):
    create_keys(directory)
    Store(directory / "career.sqlite").initialize(state)


def recover(backup, directory):
    check(backup.is_file(), "Unknown backup file")
    store = Store(backup)
    store.history(1000)
    create_keys(directory)
    store.backup(directory / "career.sqlite")
    Store(directory / "career.sqlite").reopen()


def serve(directory, ip, port):
    _context(True)
    store = Store(directory / "career.sqlite")
    check(store.path.is_file(), "Unknown host save")
    state = store.read()["state"]
    keys = {player: read_key(directory / (player + ".key")) for player in PLAYERS}
    check(keys["host"] != keys["guest"], "Invalid key pair")
    check(
        ip == "127.0.0.1" or ip == "0.0.0.0",
        "Choose loopback or use --network explicitly",
    )
    with closing(store.connect()) as keep, Server((ip, port), store, keys) as server:
        store.reopen()
        keep.execute("SELECT COUNT(*) FROM versions").fetchone()
        print(
            f"Host listening on TCP {server.server_address[1]} | {state['mode']} | {state['year']}",
            flush=True,
        )
        print(OFFER, flush=True)
        server.serve_forever()
