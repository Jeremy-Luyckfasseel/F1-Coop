"""Synthetic packet fixtures built independently at EA's documented byte offsets."""

import json
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from itertools import permutations
from pathlib import Path

from companion import seasons
from companion.udp_cli import williams_grid
from companion.telemetry import (
    Collector,
    Probe,
    _HEADER,
    _RESULT,
    ai_driver_id,
    capture,
    fixture_report,
    grid_issues,
    reconcile,
    validate_report,
)


def plan(fmt=2026, size=22, session="race"):
    context = dict(
        career="pair-1", year=fmt, round=1, session=session, attempt=1, track=0
    )
    roster = {}
    for i in range(size):
        key = ("host", "guest")[i] if i < 2 else f"ai-{i}"
        team = (476 if fmt == 2026 else 0) + i // 2
        roster[key] = dict(team=team, number=i + 1, human=i < 2)
    return context, roster


def packets(
    fmt=2026,
    size=22,
    session="race",
    guest=False,
    uid=None,
    weekend=None,
    code=None,
    native=None,
    target=None,
):
    """Make two machines disagree on local indices, network IDs and session UIDs."""
    ctx, roster = plan(fmt, size, session)
    if native is not None:
        roster = williams_grid(native)
        size = len(roster)
        ctx["year"] = native
    if target is not None:
        ctx, roster = target
        size = len(roster)
    if uid is None:
        uid = 988 if guest else 111
    order = list(range(size))
    if guest:
        order.reverse()
    if fmt == 2026:
        lengths, stride = {1: 926, 2: 1399, 4: 1470, 8: 1134}, 60
        order[-1] = 23  # include a sparse car outside m_numCars
    else:
        lengths, stride = {1: 753, 2: 1285, 4: 1284, 8: 1042}, 57
    data = {}
    for packet, length in lengths.items():
        buffer = data[packet] = bytearray(length)
        struct.pack_into("<H", buffer, 0, fmt)
        buffer[2:7] = bytes([fmt - 2000, 1, 24, 1, packet])
        struct.pack_into("<Q", buffer, 7, uid)
        struct.pack_into("<f", buffer, 15, 485 if packet == 4 else 490)
        struct.pack_into("<I", buffer, 23, 7400)
        buffer[27] = order[list(roster).index("guest" if guest else "host")]
        buffer[28] = 255
    if code is None:
        code = {"qualifying": 8, "sprint_qualifying": 13, "sprint": 15, "race": 15}[
            session
        ]
    if weekend is None:
        weekend = [13, 15, 8, 16] if "sprint" in session else [8, 15]
    s = data[1]
    s[32], s[35], s[36], s[37] = 5, code, ctx["track"], 13 if ctx["year"] == 2026 else 0
    s[154], s[669], s[694], s[708] = 1, 90, 7, 0
    s[732] = len(weekend)
    s[733 : 733 + len(weekend)] = bytes(weekend)
    data[4][29] = data[8][29] = size
    for i, car in enumerate(roster.values()):
        index = order[i]
        base = 30 + stride * index
        human = car["human"]
        network = (i + (700 if fmt == 2026 else 100) * int(guest)) if human else 0
        p = data[4]
        p[base] = int(not human)
        if fmt == 2026:
            struct.pack_into(
                "<H", p, base + 1, 65535 if human else car.get("driver_id", i + 260)
            )
            struct.pack_into("<H", p, base + 3, network)
            struct.pack_into("<H", p, base + 5, car["team"])
            p[base + 8] = car["number"]
            name = base + 10
        else:
            p[base + 1] = 255 if human else car.get("driver_id", i + 100)
            p[base + 2], p[base + 3], p[base + 5] = network, car["team"], car["number"]
            name = base + 7
        p[name : name + 6] = b"SECRET"
        data[2][74 + 57 * index] = 2
        f = data[8]
        base = 30 + 46 * index
        f[base : base + 7] = bytes([i + 1, 5, size - i, 0, 1, 3, 2])
        struct.pack_into("<I", f, base + 7, 86000 + i)
        struct.pack_into("<d", f, base + 11, 472.25 + i * 5)
        if i == 1:
            f[base + 19], f[base + 20] = 5, 1
    return data


def read(plan_data, data, local="host"):
    collector = Collector(*plan_data, local)
    for packet in data.values():
        report = collector.feed(packet)
    return report


class PacketTests(unittest.TestCase):
    def test_strict_season_and_sprint_identity(self):
        for fmt, wrong in ((2025, 13), (2026, 0), (2026, 1)):
            data = packets(fmt)
            data[1][37] = wrong
            with self.assertRaisesRegex(ValueError, "formula"):
                read(plan(fmt), data)
        for weekend in ([15, 16], [15, 15], [15, 16, 13], [15, 17], [8, 15, 13, 16]):
            with self.assertRaises(ValueError):
                read(plan(session="sprint"), packets(session="sprint", weekend=weekend))
        for fmt in (2025, 2026):
            data = packets(fmt)
            data[4][30 + (4 if fmt == 2025 else 7)] = 1
            with self.assertRaisesRegex(ValueError, "My Team"):
                read(plan(fmt), data)
            data = packets(fmt)
            data[8][36] = 3
            with self.assertRaisesRegex(ValueError, "finish status"):
                read(plan(fmt), data)

    def test_formats_uids_sparse_order_and_names(self):
        for fmt, size in ((2025, 20), (2025, 22), (2026, 22)):
            with self.subTest(fmt=fmt, size=size):
                p = plan(fmt, size)
                a = read(p, packets(fmt, size))
                b = read(p, packets(fmt, size, guest=True), "guest")
                self.assertNotEqual(a["uid"], b["uid"])
                self.assertEqual(a["format"], fmt)
                self.assertEqual(a["source"], "udp")
                self.assertNotIn("SECRET", json.dumps(a))
                self.assertNotIn("network", json.dumps(b))
                rows = reconcile(*p, a, b)
                self.assertEqual(len(rows), size)
                self.assertEqual(
                    rows[1],
                    dict(
                        driver="guest",
                        position=2,
                        status="finished",
                        laps=5,
                        best_ms=86001,
                        time_ms=477250,
                        penalty_s=5,
                    ),
                )
                self.assertEqual(a["evidence"]["cars"]["guest"]["grid"], size - 1)
                self.assertEqual(
                    a["evidence"]["cars"]["ai-2"]["driver_id"],
                    262 if fmt == 2026 else 102,
                )
                self.assertEqual(
                    b["roster"][f"ai-{size-1}"]["team"], p[1][f"ai-{size-1}"]["team"]
                )
                if fmt == 2026:
                    self.assertEqual(a["roster"]["ai-21"]["team"], 486)

    def test_out_of_order_duplicates_and_loss(self):
        for perm in permutations((1, 2, 4, 8)):
            collector, data = Collector(*plan(), "host"), packets()
            results = [collector.feed(data[k]) for k in perm for _ in range(2)]
            self.assertTrue(all(result is None for result in results[:6]))
            self.assertEqual(sum(r is not None for r in results), 1)

    def test_qualifying_and_sprint(self):
        for session in ("qualifying", "sprint_qualifying", "sprint", "race"):
            p = plan(session=session)
            self.assertEqual(
                read(p, packets(session=session))["context"]["session"], session
            )
        self.assertEqual(
            read(plan(), packets(code=16, weekend=[13, 15, 8, 16]))["session_type"], 16
        )
        for code in (5, 6, 10, 11, 17, 18):
            with self.assertRaises(ValueError):
                read(plan(session="qualifying"), packets(code=code, weekend=[code]))
        with self.assertRaises(ValueError):
            read(plan(), packets(session="sprint"))
        with self.assertRaises(ValueError):
            read(plan(session="sprint"), packets(weekend=[]))

    def test_terminal_classification(self):
        data = packets()
        for i, (status, reason) in enumerate(((4, 3), (5, 6), (6, 5), (7, 1)), 2):
            offset = 30 + 46 * i
            data[8][offset + 5 : offset + 7] = bytes([status, reason])
        self.assertEqual(
            [r["status"] for r in read(plan(), data)["rows"][2:6]],
            ["dnf", "dsq", "nc", "retired"],
        )

    def test_non_numeric_time(self):
        for seconds in (-1.0, float("nan"), float("inf"), 1e300):
            data = packets()
            struct.pack_into("<d", data[8], 41, seconds)
            with self.assertRaises(ValueError):
                read(plan(), data)

    def test_invalid_packet_or_wrong_game(self):
        invalid = (
            (1, 5, 2),
            (1, 36, 13),
            (1, 154, 0),
            (1, 694, 15),
            (1, 708, 1),
            (1, 44, 1),
            (1, 37, 2),
            (1, 732, 13),
            (1, 669, 255),
            (2, 74 + 57, 1),
            (4, 29, 21),
            (4, 30 + 60, 1),
            (4, 30 + 60 + 3, 0),
            (4, 30 + 6, 0),
            (4, 30 + 60 + 8, 1),
            (4, 30 + 60 + 1, 1),
            (8, 29, 21),
            (8, 30 + 46, 1),
            (8, 35, 2),
            (8, 36, 9),
            (8, 36, 10),
            (8, 36, 4),
            (8, 27, 1),
            (8, 28, 2),
            (8, 7, 5),
            (8, 31, 9),
        )
        for kind, index, value in invalid:
            with self.subTest(kind=kind, index=index, value=value):
                data = packets()
                data[kind][index] = value
                with self.assertRaises(ValueError):
                    read(plan(), data)
        for kind in (1, 2, 4, 8):
            for cut in (0, 28, 29, -1):
                with self.assertRaises(ValueError):
                    Collector(*plan(), "host").feed(packets()[kind][:cut])
        with self.assertRaises(ValueError):
            Collector(*plan(), "host", 2025).feed(packets()[1])

    def test_disconnect_and_restart_cannot_revive_old_capture(self):
        for changed in ("restart", "ai", "network", "conflict"):
            with self.subTest(changed=changed):
                collector = Collector(*plan(), "host")
                data = packets()
                collector.feed(data[4])
                if changed == "restart":
                    different = packets(uid=999)[1]
                elif changed == "conflict":
                    collector.feed(data[8])
                    different = bytearray(data[8])
                    different[49] = 5
                else:
                    different = bytearray(data[4])
                    different[90 if changed == "ai" else 93] = 7
                with self.assertRaises(ValueError):
                    collector.feed(different)
                with self.assertRaises(ValueError):
                    collector.feed(data[1])

    def test_stale_evidence(self):
        for kind in (1, 2, 4):
            data = packets()
            struct.pack_into("<f", data[kind], 15, 450.0)
            with self.assertRaisesRegex(ValueError, "Stale"):
                read(plan(), data)

    def test_ambiguous_grid(self):
        for field, value in (("driver_id", 17), ("human", True), ("number", 0)):
            p = plan()
            p[1]["ai-2"][field] = value
            with self.assertRaises(ValueError):
                read(p, packets())
        p = plan()
        p[1]["guest"]["number"] = 1
        with self.assertRaises(ValueError):
            Collector(*p, "host")

    def test_loopback_socket_and_loss_timeout(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            address = probe.getsockname()
        data = packets()
        with (
            ThreadPoolExecutor(1) as pool,
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
        ):
            future = pool.submit(capture, *plan(), "host", address[1], 2, 2026)
            for _ in range(100):
                if future.done():
                    break
                for datagram in data.values():
                    sender.sendto(datagram, address)
                time.sleep(0.01)
            self.assertEqual(future.result(), read(plan(), data))
        with self.assertRaisesRegex(TimeoutError, "classification"):
            capture(*plan(), "guest", address[1], 0.05)


class PairTests(unittest.TestCase):
    def setUp(self):
        self.p = plan()
        self.host = read(self.p, packets())
        self.guest = read(self.p, packets(guest=True), "guest")

    def test_missing_duplicate_or_stale(self):
        for report in (None, {}, self.host):
            with self.assertRaises(ValueError):
                reconcile(*self.p, self.host, report)
        for field, value in (
            ("round", 2),
            ("year", 2025),
            ("career", "different"),
            ("attempt", 2),
            ("track", 3),
            ("session", "qualifying"),
        ):
            stale = deepcopy(self.guest)
            stale["context"][field] = value
            with self.assertRaises(ValueError):
                reconcile(*self.p, self.host, stale)

    def test_conflict_needs_review(self):
        for field, value in (
            ("best_ms", 85111),
            ("time_ms", 500000),
            ("status", "dnf"),
            ("laps", 4),
            ("position", 5),
            ("driver", "host"),
            ("penalty_s", 10),
        ):
            changed = deepcopy(self.guest)
            changed["rows"][1][field] = value
            with self.assertRaises(ValueError):
                reconcile(*self.p, self.host, changed)
        self.guest["evidence"]["ai"] = 91
        with self.assertRaisesRegex(ValueError, "Conflicting evidence"):
            reconcile(*self.p, self.host, self.guest)

    def test_fixture_cannot_replace_udp(self):
        guest = fixture_report(*self.p, "guest", self.host["rows"], "sim-2")
        with self.assertRaisesRegex(ValueError, "Conflicting source"):
            reconcile(*self.p, self.host, guest)
        guest["source"] = "udp"
        with self.assertRaises(ValueError):
            validate_report(*self.p, guest)
        self.p[0]["track"] = None
        with self.assertRaises(ValueError):
            Collector(*self.p, "host")
        a = fixture_report(*self.p, "host", self.host["rows"], "sim-1")
        b = fixture_report(*self.p, "guest", self.host["rows"], "sim-2")
        self.assertEqual(reconcile(*self.p, a, b), self.host["rows"])

    def test_strict_json_types(self):
        for field, value in (
            ("laps", True),
            ("position", 1.0),
            ("status", []),
            ("driver", {}),
            ("time_ms", None),
        ):
            bad = deepcopy(self.guest)
            bad["rows"][0][field] = value
            with self.assertRaises(ValueError):
                validate_report(*self.p, bad)


class IdentityTests(unittest.TestCase):
    def test_synthetic_stock_weekend_through_host_store(self):
        """Parse four byte streams per weekend and use the normal apply/save path."""
        from companion import career, compat
        from companion.store import Store
        from companion.test_compat import fake_game

        for year, fmt in ((2025, 2025), (2025, 2026), (2026, 2026)):
            with (
                self.subTest(year=year, fmt=fmt),
                tempfile.TemporaryDirectory() as folder,
            ):
                root = Path(folder)
                profile = fake_game(root)
                profile.update(
                    telemetry=fmt, telemetry_enabled=True, telemetry_loopback=True
                )
                report = compat.inspect_pc(profile, year)
                store = Store(root / "test.sqlite")
                store.initialize(career.new("stock", year))

                def submit(who, op, payload=None):
                    snap = store.read()
                    store.write(
                        who,
                        snap["state"]["career"],
                        snap["version"],
                        op,
                        {} if payload is None else payload,
                    )
                    return store.read()["state"]

                for who in career.PLAYERS:
                    submit(who, "join")
                    submit(who, "check", report)
                for kind in ("qualifying", "race"):
                    for who in career.PLAYERS:
                        s = submit(who, "ready")
                    ctx = career.context(s)
                    self.assertEqual(ctx["session"], kind)
                    for who in career.PLAYERS:
                        raw = packets(
                            fmt,
                            session=kind,
                            guest=who == "guest",
                            uid=100 * s["attempt"] + int(who == "guest"),
                            native=year,
                        )
                        parsed = read((ctx, career.roster(s)), raw, who)
                        s = submit(who, "report", parsed)
                    before = s["events"]
                    self.assertEqual(submit("guest", "approve")["events"], before)
                    s = submit("host", "approve")
                    self.assertEqual(s["events"], before + 1)
                self.assertEqual((s["round"], s["events"]), (2, 2))
                self.assertEqual(
                    [s["results"][who]["points"] for who in career.PLAYERS], [6, 4]
                )
                self.assertEqual(s["teams"]["williams"]["points"], 10)
                self.assertEqual(store.history()[0]["context"], ctx)

    def test_native_melbourne_grid_and_pair(self):
        for year, fmt in ((2025, 2025), (2025, 2026), (2026, 2026)):
            with self.subTest(year=year, fmt=fmt):
                roster = williams_grid(year)
                self.assertEqual(len(roster), 22 if year == 2026 else 20)
                self.assertEqual(
                    {c["number"] for c in roster.values() if c["human"]}, {23, 55}
                )
                self.assertEqual(
                    {c["team"] for c in roster.values() if c["human"]},
                    {479 if year == 2026 else 3},
                )
                p = plan(year)[0], roster
                a, b = (
                    packets(fmt, guest=guest, native=year) for guest in (False, True)
                )
                probe = Probe()
                probe.feed(a[1])
                observed = probe.feed(a[4])
                self.assertEqual(grid_issues(observed, year, 0, roster), [])
                self.assertTrue(grid_issues(observed, year, 3, roster))
                rows = reconcile(*p, read(p, a), read(p, b, "guest"))
                self.assertEqual(len(rows), len(roster))
                a[4][31] = 230
                observed = probe.feed(a[4])
                self.assertIn("AI identity", grid_issues(observed, year, 0, roster)[0])
                with self.assertRaisesRegex(ValueError, "AI driver"):
                    read(p, a)

    def test_native_driver_table(self):
        unknown = set()
        for year in (2025, 2026):
            for rnd in range(1, len(seasons.season(year)["rounds"]) + 1):
                mapped = []
                for names in seasons.lineup(year, rnd).values():
                    for name in names:
                        game_id = ai_driver_id(name)
                        if game_id is None:
                            unknown.add(name)
                        else:
                            mapped.append(game_id)
                self.assertEqual(len(mapped), len(set(mapped)))
        self.assertEqual(unknown, {"Ryo Hirakawa"})
        self.assertEqual(ai_driver_id("Carlos Sainz"), 0)
        self.assertEqual(ai_driver_id("Kimi Antonelli"), 165)
        self.assertEqual(ai_driver_id("Arvid Lindblad"), 188)
        self.assertEqual(ai_driver_id("Rafael Câmara"), 203)
        self.assertIsNone(ai_driver_id("Unknown"))

    def test_one_pc_diagnostics(self):
        probe = Probe()
        data = packets()
        self.assertIsNone(probe.feed(data[4]))
        self.assertIsNone(probe.feed(packets(uid=999)[1]))
        self.assertIsNone(probe.feed(data[4]))
        report = probe.feed(data[1])
        self.assertEqual(report["active"], 22)
        self.assertEqual(sum(c["human"] for c in report["cars"]), 2)
        self.assertTrue(
            all(c["driver_id"] is None for c in report["cars"] if c["human"])
        )
        for field in ("uid", "SECRET", "network", "name", "local", "career"):
            self.assertNotIn(field, json.dumps(report))

    def test_upstream_solo_captures_are_not_coop(self):
        directory = (
            Path(__file__).resolve().parents[1]
            / "f1-multiplayer/packages/core/tests/udp-2026"
        )
        if not directory.exists():
            self.skipTest(
                "Upstream packet captures are not distributed with the companion"
            )
        probe = Probe()
        session = (directory / "quali-session.bin").read_bytes()
        people = (directory / "quali-participants.bin").read_bytes()
        self.assertIsNone(probe.feed(session))
        observed = probe.feed(people)
        self.assertEqual(
            (observed["format"], observed["track"], observed["session_type"]),
            (2026, 0, 9),
        )
        self.assertEqual(
            (observed["online"], observed["mode"], observed["formula"]), (0, 4, 20)
        )
        self.assertEqual((observed["active"], len(observed["cars"])), (21, 22))
        cars = {entry["number"]: entry for entry in observed["cars"]}
        self.assertEqual(sum(c["human"] for c in cars.values()), 1)
        self.assertEqual(
            [cars[i]["team"] for i in (44, 6, 77, 19, 88, 94)],
            [500, 500, 503, 503, 509, 509],
        )
        self.assertEqual(
            [cars[i]["team"] for i in (3, 33, 26, 55)], [501, 501, 506, 506]
        )
        # Only AI labels of interest are read from this offline fixture.
        self.assertEqual(people[40 + 60 * 19 : 46 + 60 * 19], b"BRAHMS")
        with self.assertRaisesRegex(ValueError, "Online Custom"):
            Collector(*plan(session="qualifying"), "host").feed(session)
        for basename in ("quali", "race-simulated", "race-dnf"):
            raw = (directory / f"{basename}-classification.bin").read_bytes()
            header = _HEADER.unpack_from(raw)
            self.assertEqual((header[0], header[5], raw[29]), (2026, 8, 22))
            rows = list(_RESULT.iter_unpack(raw[30:]))
            self.assertEqual(sum(r[0] > 0 for r in rows), 22)
            if basename == "race-simulated":
                self.assertEqual(header[6], 0)
                self.assertEqual((rows[2][0], rows[2][7]), (1, 77867))
                with self.assertRaisesRegex(ValueError, "UID"):
                    Collector(*plan(), "host").feed(raw)
            elif basename == "race-dnf":
                self.assertEqual(rows[21][5:7], (4, 3))
            else:
                self.assertEqual(rows[21][5:7], (7, 0))

    def test_cli_probe_capture_pair(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            config = base / "plan.json"
            ctx, roster = plan()
            config.write_text(
                json.dumps(dict(context=ctx, roster=roster)), encoding="utf-8"
            )
            cli = [sys.executable, "-m", "companion.udp_cli"]
            for name in ("probe", "host", "guest"):
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
                    probe.bind(("127.0.0.1", 0))
                    address = probe.getsockname()
                target = base / f"{name}.json"
                args = (
                    ["--probe", "--year", "2026"]
                    if name == "probe"
                    else ["--plan", config, "--local", name, "--format", "2026"]
                )
                data = packets(
                    guest=name == "guest", native=2026 if name == "probe" else None
                )
                with (
                    subprocess.Popen(
                        cli
                        + args
                        + [
                            "--out",
                            target,
                            "--port",
                            str(address[1]),
                            "--timeout",
                            "4",
                        ],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    ) as running,
                    socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
                ):
                    for _ in range(300):
                        if running.poll() is not None:
                            break
                        for item in data.values():
                            sender.sendto(item, address)
                        time.sleep(0.01)
                    stdout, stderr = running.communicate(timeout=6)
                    self.assertEqual(running.returncode, 0, stderr)
                    self.assertFalse(stdout)
                self.assertNotIn("SECRET", target.read_text(encoding="utf-8"))
                if name == "probe":
                    self.assertTrue(
                        json.loads(target.read_text(encoding="utf-8"))["matches"]
                    )
            action = cli + [
                "--plan",
                config,
                "--compare",
                base / "host.json",
                base / "guest.json",
            ]
            result = subprocess.run(action, capture_output=True, check=True, timeout=10)
            self.assertEqual(
                json.loads(result.stdout)["rows"], read(plan(), packets())["rows"]
            )
            result = subprocess.run(
                action + ["--out", config], capture_output=True, timeout=10
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(
                json.loads(config.read_text(encoding="utf-8"))["context"], ctx
            )


if __name__ == "__main__":
    unittest.main()
