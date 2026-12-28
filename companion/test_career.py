"""Crash, race, recovery and conflict tests. Only disposable saves and loopback."""

from contextlib import closing
from copy import deepcopy
import json
import multiprocessing as mp
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

from . import career as c, compat, network as net, seasons
from .__main__ import diagnostic
from .replay import pair
from .store import Store
from .test_compat import fake_game


def die_during_write(path):
    store = Store(path)
    snap = store.read()
    store.write(
        "guest",
        snap["state"]["career"],
        snap["version"],
        "approve",
        {},
        before_commit=lambda: os._exit(47),
    )


class JournalTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.db = Store(self.root / "save.sqlite")
        self.db.initialize(c.new())
        self.both("join")

    def op(self, k, op, **args):
        snap = self.db.read()
        return self.db.write(k, snap["state"]["career"], snap["version"], op, args)[
            "state"
        ]

    def both(self, op, **args):
        for who in c.PLAYERS:
            s = self.op(who, op, **args)
        return s

    def stage(self):
        s = self.both("ready")
        for who in c.PLAYERS:
            self.op(who, "report", **c.simulate(s, who))
        return self.op("host", "approve")

    def test_incomplete_race_transaction_crash_and_retry(self):
        self.stage()
        self.op("guest", "approve")
        self.stage()
        snap = self.db.read()
        child = mp.get_context("spawn").Process(
            target=die_during_write, args=(self.db.path,)
        )
        child.start()
        child.join(20)
        self.assertEqual(child.exitcode, 47)
        self.assertEqual(snap, self.db.read())
        self.assertEqual(len(self.db.history(10)), 1)
        s = self.op("guest", "approve")
        self.assertEqual(s["round"], 2)
        self.assertEqual(c.current(s)["event"], "Bahrain")
        self.assertEqual(sum(r["points"] for r in s["results"].values()), 101)
        with self.assertRaises(ValueError):
            self.op("guest", "approve")
        self.assertEqual(len(self.db.history(10)), 2)
        self.assertEqual(s["records"]["host"]["starts"], 1)

    def test_restore_keeps_future_recoverable_and_blocks_old_packets(self):
        orig = self.db.read()
        attempted = self.stage()
        after = self.op("guest", "approve")
        ver = self.db.read()["version"]
        with self.assertRaises(ValueError):
            self.op("guest", "restore", version=orig["version"])
        s = self.op("host", "restore", version=orig["version"])
        self.assertEqual(s["events"], 0)
        self.assertFalse(s["joined"])
        self.assertGreater(s["attempt"], after["attempt"])
        self.both("resume")
        self.both("ready")
        report = attempted["reports"]["guest"]
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.op("guest", "report", **report)
        report["context"] = c.context(self.db.read()["state"])
        with self.assertRaisesRegex(ValueError, "already used"):
            self.op("guest", "report", **report)
        s = self.op("host", "restore", version=ver)
        self.assertEqual(s["history"], after["history"])
        self.assertEqual(s["results"], after["results"])
        self.assertEqual(len(self.db.history(10)), 1)

    def test_backup_recovery_keys_and_corruption(self):
        with patch.object(c, "RULES", "different"):
            with self.assertRaisesRegex(ValueError, "original career rules"):
                self.db.read()
        self.stage()
        self.op("guest", "approve")
        backup = self.root / "backup.sqlite"
        self.assertEqual(self.db.backup(backup), self.db.read()["checksum"])
        with self.assertRaises(FileExistsError):
            self.db.backup(backup)
        dest = self.root / "recovered"
        net.recover(backup, dest)
        recovered = Store(dest / "career.sqlite")
        self.assertEqual(
            recovered.read()["state"]["results"], self.db.read()["state"]["results"]
        )
        self.assertEqual(recovered.read()["state"]["joined"], [])
        self.assertEqual(recovered.history(), self.db.history())
        self.assertNotEqual(
            net.read_key(dest / "host.key"), net.read_key(dest / "guest.key")
        )
        with closing(recovered.connect()) as db:
            db.execute(
                "UPDATE versions SET body=x'0011' WHERE n=(SELECT max(n) FROM versions)"
            )
        with self.assertRaisesRegex(ValueError, "Unreadable"):
            recovered.read()
        self.assertEqual(self.db.read(), Store(backup).read())

    def test_unready_invalidates_capture_and_reopen_validates_chain(self):
        s = self.both("ready")
        old = c.simulate(s, "host")
        self.op("guest", "unready")
        self.op("guest", "upgrade", part="aero")
        self.both("ready")
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.op("host", "report", **old)
        self.stage()
        self.db.reopen()
        s = self.db.read()["state"]
        self.assertEqual(set(s["reports"]), set(c.PLAYERS))
        self.assertEqual(s["approved"], [])
        self.both("resume")
        self.both("ready")
        self.both("approve")
        with closing(self.db.connect()) as db:
            db.execute("UPDATE events SET body=x'0011'")
        with self.assertRaisesRegex(ValueError, "Unreadable"):
            self.db.reopen()

    def test_seats_disappearance_transfer_and_carry(self):
        self.op("guest", "seat", team="manor", seat=1)
        with self.assertRaisesRegex(ValueError, "Seat taken"):
            self.op("host", "seat", team="manor", seat=1)
        s = self.op("host", "upgrade", part="engine")
        for _ in seasons.season(2016)["rounds"]:
            s = self.both("skip")
        self.assertEqual(s["phase"], "contracts")
        with self.assertRaises(ValueError):
            self.op("guest", "sign", team="manor", seat=2)
        self.op("guest", "sign", team="mercedes", seat=1)
        with self.assertRaises(ValueError):
            self.op("host", "sign", team="mercedes", seat=1)
        s = self.op("host", "sign", team="ferrari", seat=2)
        self.assertEqual(len(c.grid(s)), 20)
        self.assertNotIn("manor", s["development"])
        self.assertEqual(s["development"]["ferrari"]["engine"], 0)
        self.assertEqual(s["years"][0]["development"]["williams"]["engine"], 1)
        self.assertEqual(s["years"][0]["seats"]["guest"], ["manor", 0])

    def test_applied_pace_shared_and_bounded(self):
        s = self.db.read()["state"]

        def laps(state):
            return {
                r["driver"]: r["best_ms"] for r in c.simulate(state, "host")["rows"]
            }

        control = laps(s)
        self.assertEqual(control, laps(s))
        s = self.op("guest", "upgrade", part="engine")
        altered = laps(s)
        for driver in control:
            if driver in c.PLAYERS:
                self.assertLess(altered[driver], control[driver])
            else:
                self.assertEqual(altered[driver], control[driver])
        with self.assertRaises(ValueError):
            self.op("host", "upgrade", part="aero")
        s["development"]["williams"].update(carry=4, engine=4, aero=4)
        s["seats"]["host"] = ["mercedes", 0]
        c.begin_year(s, 2017)
        self.assertEqual(s["development"]["williams"]["carry"], 4)
        self.assertEqual(s["development"]["mercedes"]["carry"], 0)

    def test_missing_track_consent_and_no_silent_advancement(self):
        s = self.op("host", "substitute", track=3)
        self.assertEqual(c.context(s)["track"], 0)
        s = self.op("guest", "skip")
        self.assertEqual(s["round"], 1)
        with self.assertRaisesRegex(ValueError, "Pending decision"):
            self.op("host", "ready")
        s = self.op("guest", "substitute", track=3)
        self.assertEqual(c.context(s)["track"], 3)
        self.assertEqual(c.current(s)["track_id"], 0)
        self.stage()
        self.op("guest", "approve")
        with self.assertRaises(ValueError):
            self.op("host", "skip")

    def test_repeated_track_context_is_distinct(self):
        s = c.new("rehearsal", 2020)
        a = c.simulate(s, "host")
        c.advance(s)
        self.assertEqual(c.context(s)["track"], a["context"]["track"])
        with self.assertRaisesRegex(ValueError, "Stale"):
            c.telemetry.validate_report(c.context(s), c.roster(s), a)

    def test_constructor_reset_status_penalty_and_tiebreak(self):
        s = c.new("rehearsal", 2018, 12)
        data = c.simulate(s, "host")["rows"]
        data[1].update(status="dsq")
        data[2].update(status="dnf")
        data[3].update(status="retired")
        data[4].update(penalty_s=10)
        c.score(s, data, "race")
        self.assertEqual([x["points"] for x in data[:5]], [25, 0, 0, 0, 10])
        self.assertIn("sahara_force_india", c.rank(s, True)[0])
        c.advance(s)
        self.assertNotIn("sahara_force_india", c.rank(s, True)[0])
        c.score(s, c.simulate(s, "guest")["rows"], "race")
        self.assertIn("silverstone", c.rank(s, True)[0])
        s["results"] = {k: c.empty_result() for k in c.PLAYERS}
        self.assertEqual(len(c.rank(s)[1]), 2)
        s["results"]["guest"]["finishes"] = [2]
        self.assertEqual(c.rank(s)[1], ["guest"])

    def test_fast_track_disposable_finale(self):
        s = c.new("stock", 2025, 24)
        self.assertEqual(c.current(s)["track_id"], 14)
        # Fixture at the transition boundary. No simulated reports enter stock.
        for who in c.PLAYERS:
            c.apply(s, who, "join", {})
            c.apply(s, who, "skip", {})
        for i, who in enumerate(c.PLAYERS):
            c.apply(s, who, "sign", dict(team="williams", seat=i + 1))
        self.assertEqual((s["year"], s["round"], len(c.grid(s))), (2026, 1, 22))
        self.assertEqual(c.current(s)["name"], "Melbourne")
        self.assertTrue(c.blockers(s))


class ProcessTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "test"

    def test_private_host_loss_conflict_stale_disconnect_and_rejoin(self):
        net.initialize(self.folder, c.new())
        with pair(self.folder) as p:
            with self.assertRaises((ValueError, OSError, EOFError)):
                net.request(p.address, "guest", os.urandom(32))
            guest = net.read_key(self.folder / "guest.key")
            with patch.object(net, "RULES", "different"):
                with self.assertRaisesRegex(ValueError, "season data differ"):
                    net.request(p.address, "guest", guest)
            with self.assertRaises((ValueError, OSError, EOFError)):
                net.request(p.address, "host", guest)
            orig = p.snap
            p.both("join")
            with self.assertRaisesRegex(ValueError, "Stale"):
                net.request(p.address, "guest", guest, "ready", orig)
            s = p.both("ready")
            a = c.simulate(s, "host")
            b = c.simulate(s, "guest")
            with self.assertRaisesRegex(ValueError, "Wrong report"):
                net.request(p.address, "guest", guest, "report", p.snap, a)
            p.action("host", "report", **a)
            time.sleep(0.05)
            with self.assertRaisesRegex(ValueError, "Already submitted"):
                p.action("host", "report", **a)
            with self.assertRaisesRegex(ValueError, "Missing"):
                p.action("host", "approve")
            # Deliberately lose the guest report and abruptly take the host down.
            before = p.snap
            p.stop()
            p.start()
            self.assertEqual(p.snap["state"]["reports"], before["state"]["reports"])
            self.assertFalse(p.snap["state"]["ready"])
            p.both("resume")
            p.action("guest", "leave")
            with self.assertRaises(ValueError):
                p.action("host", "approve")
            p.action("guest", "resume")
            p.both("ready")
            bad = deepcopy(b)
            bad["rows"][0]["penalty_s"] += 5
            s = p.action("guest", "report", **bad)
            self.assertIn("Conflicting", s["hold"])
            self.assertFalse(s["results"])
            with self.assertRaises(ValueError):
                p.action("guest", "approve")
            p.both("restart")
            p.both("ready")
            with self.assertRaisesRegex(ValueError, "Stale"):
                p.action("guest", "report", **b)
            p.both("simulate")
            p.both("approve")
            p.verify_history()
            p.both("ready")
            p.both("simulate")
            p.both("approve")
            p.stop()
            p.start()
            self.assertEqual(c.current(p.snap["state"])["event"], "Bahrain")
            self.assertEqual(p.snap["state"]["records"]["guest"]["starts"], 1)
            report = json.dumps(diagnostic(p.snap))
            self.assertNotIn(p.snap["state"]["career"], report)
            self.assertNotIn(guest.hex(), report)
            self.assertNotIn(str(self.folder), report)

    def test_bad_content_and_simulations_blocked_in_stock(self):
        net.initialize(self.folder, c.new("stock", 2026))
        profile = fake_game(self.folder)
        profile.update(telemetry=2026, telemetry_loopback=True, telemetry_enabled=True)
        report = compat.inspect_pc(profile, 2026)
        with pair(self.folder) as p:
            p.both("join")
            p.action("host", "check", **report)
            bad = dict(report, exe_sha256="b" * 64)
            p.action("guest", "check", **bad)
            with self.assertRaises(ValueError):
                p.action("guest", "ready")
            with self.assertRaises(ValueError):
                p.action("guest", "check", **dict(report, secret="oops"))
            p.action("guest", "check", **report)
            p.both("ready")
            with self.assertRaisesRegex(ValueError, "Wrong report source"):
                p.action("guest", "report", **c.simulate(c.new(), "guest"))
            self.assertEqual(p.snap["state"]["events"], 0)
        s = c.new("stock", 2016)
        self.assertIn("blocked", c.blockers(s)[0])
