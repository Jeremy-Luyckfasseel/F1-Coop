"""Shared by the tests: careers, results and made-up telemetry packets."""

import itertools
from pathlib import Path
import shutil
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest import mock

from coop import career, live, meet

uids = itertools.count(1000)


class Folder(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="coop-test-"))
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)


class Broker:
    """A tiny MQTT server on this PC, in place of the public one."""

    def __init__(self, test):
        self.subs, self.lock, self.passed, self.open = {}, threading.Lock(), [], True
        self.server = socket.create_server(("127.0.0.1", 0))
        test.addCleanup(self.close)
        for name, value in dict(MQTT=self.server.getsockname(), secure=lambda raw, host: raw).items():
            patch = mock.patch.object(meet, name, value)
            patch.start()
            test.addCleanup(patch.stop)
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while self.open:
            try:
                sock, _ = self.server.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(sock,), daemon=True).start()

    def _serve(self, sock):
        buf = bytearray()
        try:
            while data := sock.recv(65536):
                buf += data
                for head, body in meet.mqtt_packets(buf):
                    kind = head >> 4
                    if kind == 1:
                        sock.sendall(b"\x20\2\0\0")
                    elif kind == 8:
                        size = struct.unpack_from("!H", body, 2)[0]
                        with self.lock:
                            self.subs[bytes(body[4 : 4 + size])] = sock
                        sock.sendall(b"\x90\3" + body[:2] + b"\0")
                    elif kind == 12:
                        sock.sendall(b"\xd0\0")
                    elif kind == 3:
                        size = struct.unpack_from("!H", body)[0]
                        self.publish(bytes(body[2 : 2 + size]), body[2 + size :])
        except OSError:
            pass
        sock.close()

    def publish(self, topic, frame):
        with self.lock:
            self.passed.append((topic, bytes(frame)))
            to = self.subs.get(topic)
            if to:
                body = struct.pack("!H", len(topic)) + topic + frame
                try:
                    to.sendall(b"\x30" + meet._length(len(body)) + body)
                except OSError:
                    pass

    def hang_up(self):
        """Every connection breaks, as when the server restarts."""
        with self.lock:
            for sock in self.subs.values():
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            self.subs.clear()

    def close(self):
        self.open = False
        self.server.close()
        self.hang_up()


def both(s, op, **p):
    career.apply(s, "host", op, dict(p))
    return career.apply(s, "guest", op, dict(p))


def results(s, order=None, **changes):
    """Everyone finishes in this order; `changes` sets fields per driver, such as host=dict(...)."""
    order = order or list(career.grid(s))
    rest = [d for d in career.grid(s) if d not in order]
    return [
        dict(
            driver=d,
            position=i,
            status="finished",
            laps=50,
            best_ms=90_000 + i,
            time_ms=5_000_000 + i,
            penalty_s=0,
        )
        | changes.get(d, {})
        for i, d in enumerate([*order, *rest], 1)
    ]


def report(s, rows, uid=None, source="game", notes=()):
    return dict(
        context=career.context(s),
        source=source,
        uid=uid or f"test-{next(uids)}",
        rows=rows,
        notes=list(notes),
    )


def agree(s, rows):
    career.apply(s, "host", "report", report(s, rows))
    return career.apply(s, "guest", "report", report(s, rows))


def packets(s, me, order=None, uid=None, track=None, kind=None, laps=50, ai=(), extra=None, stock=False, teams=(), weekend=None):
    """The three packets F1 25 sends for this round's session, as seen on one player's PC.

    With stock, it is a lobby with the game's own cars and made-up AI drivers.
    Teams gives a driver's car another team number."""
    grid = career.grid(s)
    cars = list(grid)
    order = [*(order or cars)]
    order += [d for d in cars if d not in order]
    ctx = career.context(s)
    code = kind or {"qualifying": 8, "sprint_qualifying": 13, "sprint": 15, "race": 15}[ctx["session"]]
    if kind is None and ctx["session"] == "race" and "sprint" in career.seasons.sessions(s["year"], s["round"]):
        code = 16
    uid = uid or next(uids)

    def head(number):
        return live.HEADER.pack(2026, 25, 1, 0, 1, number, uid, 0, 0, 0, cars.index(me), 255)

    body = bytearray(live.SIZES[2026][1] - live.HEADER.size)
    body[4:6] = (5000).to_bytes(2, "little")
    body[3], body[6], body[7] = laps, code, ctx["track"] if track is None else track
    if weekend is None:
        weekend = {15: [8, 15], 16: [8, 15, 16]}.get(code, [code])
        if ctx["session"] == "sprint":
            weekend = [13, 15, 8, 16]
    body[703] = len(weekend)
    body[704 : 704 + len(weekend)] = bytes(weekend)
    entries, finish = b"", b""
    lineup = list(career.seasons.lineup(s["year"], s["round"]))
    own = {t: i for i, (y, t) in live.GAME_TEAMS.items() if y == career.car_year(s["year"])}
    for i, d in enumerate(cars):
        car = grid[d]
        human = d in career.PLAYERS and d not in ai
        name = (car["original"] if not human else "PLAYER").split()[-1].upper()
        number = car["number"]
        if stock:
            name, number = name if human else f"MADEUP{chr(65 + i)}", 10 + i
        packed = stock or s["year"] >= 2025
        entries += live.CAR[2026].pack(
            0 if human else 1, 0, 0, dict(teams)[d] if d in dict(teams) else own[car["car"]] if packed else 500 + lineup.index(car["team"]),
            0, number, 0, name.encode()[:31],
        )
        row = dict(status=3, laps=laps, best=90_000 + order.index(d)) | (extra or {}).get(d, {})
        finish += live.RESULT.pack(
            order.index(d) + 1, row["laps"], 0, 0, 0, row["status"], 0, row["best"], 5000.0 + order.index(d), 0, 0, 0
        )
    pad = 24 - len(cars)
    cars_packet = head(4) + bytes([len(cars)]) + entries + live.CAR[2026].pack(1, 0, 0, 65535, 0, 0, 0, b"") * pad
    result = head(8) + bytes([len(cars)]) + finish + bytes(live.RESULT.size) * pad
    return [head(1) + bytes(body), cars_packet, result]


def lap_packet(s, who, order, uid, status=None, lap=3, far=None):
    """The packet with everyone's place on track, matching packets()."""
    cars = list(career.grid(s))
    order = [*order, *[d for d in cars if d not in order]]
    out = b""
    for d in cars:
        place = order.index(d)
        out += live.LAP.pack(81_000 + place, 0, 0, place * 1500 % 60_000, place * 1500 // 60_000, (far or {}).get(d, 20_000 - 60 * place),
                             place + 1, lap, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, (status or {}).get(d, 2))
    out += bytes(live.LAP.size) * (24 - len(cars)) + bytes(2)
    return live.HEADER.pack(2026, 25, 1, 0, 1, 2, uid, 0, 0, 0, cars.index(who), 255) + out


def until(test, seconds=10, why="it didn't happen in time"):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        value = test()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError(why)
