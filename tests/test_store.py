"""The save file: crashes, damage, undo, restore and backups."""

import multiprocessing
import os
import sqlite3
import unittest

from coop import career, network
from coop.career import Refused, Stale
from coop.store import KEEP_BACKUPS, Store

from .helpers import Folder, report, results


def die_while_saving(path):
    store = Store(path)
    snap = store.read()
    store.write(
        "host", snap["state"]["career"], snap["version"], "rename", dict(name="Crash"),
        before_commit=lambda: os._exit(9),
    )


class Saves(Folder):
    def setUp(self):
        super().setUp()
        self.store = network.create(self.folder / "c", career.new("T", "Ann", "Ben"))

    def act(self, who, op, **p):
        snap = self.store.read()
        return self.store.write(who, snap["state"]["career"], snap["version"], op, p)["state"]

    def both(self, op, **p):
        self.act("host", op, **p)
        return self.act("guest", op, **p)

    def test_power_cut_in_the_middle_of_a_save(self):
        before = self.store.read()
        job = multiprocessing.get_context("spawn").Process(
            target=die_while_saving, args=(self.store.path,)
        )
        job.start()
        job.join(30)
        self.assertEqual(job.exitcode, 9)
        self.assertEqual(self.store.read(), before)
        self.store.verify()
        self.assertEqual(self.act("host", "rename", name="After")["players"]["host"], "After")

    def test_a_failed_action_changes_nothing(self):
        before = self.store.read()
        with self.assertRaises(Refused):
            self.act("host", "upgrade", dept="nothing")
        self.assertEqual(self.store.read(), before)

    def test_old_view_is_refused(self):
        snap = self.store.read()
        self.act("guest", "rename", name="New")
        with self.assertRaises(Stale):
            self.store.write("host", snap["state"]["career"], snap["version"], "rename", dict(name="X"))
        with self.assertRaises(Refused):
            self.store.write("host", "another", snap["version"] + 1, "rename", dict(name="X"))

    def test_the_same_session_never_counts_twice(self):
        s = self.store.read()["state"]
        self.act("host", "report", **report(s, results(s), "race-1"))
        s = self.act("guest", "accept", uid="race-1")
        self.assertEqual(s["events"], 1)
        with self.assertRaisesRegex(Refused, "already counted"):
            self.act("host", "report", **report(s, results(s), "race-1"))

    def test_undo_takes_back_exactly_one_session(self):
        self.both("simulate")
        first = self.store.read()["state"]
        self.act("host", "upgrade", dept="aero")
        s = self.store.read()["state"]
        self.act("host", "report", **report(s, results(s), "race-2"))
        self.act("guest", "accept", uid="race-2")
        self.assertEqual(self.store.read()["state"]["round"], 2)
        s = self.both("undo")
        self.assertEqual((s["round"], s["index"], s["events"]), (1, 1, 1))
        self.assertEqual(s["results"], first["results"])
        self.assertEqual(len(self.store.history()), 1)
        self.act("host", "report", **report(s, results(s), "race-2"))
        s = self.act("guest", "accept", uid="race-2")
        self.assertEqual((s["round"], s["events"]), (2, 2))
        self.store.verify()

    def test_late_result_after_undo_does_not_count(self):
        s = self.store.read()["state"]
        late = report(s, results(s), "late")
        self.both("simulate")
        self.both("undo")
        with self.assertRaises(Refused):
            self.act("host", "report", **late)

    def test_only_the_host_goes_back_to_an_older_save(self):
        version = self.store.read()["version"]
        self.both("simulate")
        self.both("simulate")
        newest = self.store.read()
        s = self.act("host", "restore", version=version)
        self.assertEqual((s["events"], s["round"]), (0, 1))
        self.assertGreater(s["attempt"], newest["state"]["attempt"])
        s = self.act("host", "restore", version=newest["version"])
        self.assertEqual((s["events"], s["round"]), (2, 2))
        self.store.verify()

    def test_backups_open_as_a_full_career(self):
        for _ in range(KEEP_BACKUPS + 3):
            self.both("simulate")
        files = sorted((self.folder / "c/backups").iterdir())
        self.assertEqual(len(files), KEEP_BACKUPS)
        copy = network.adopt(files[-1], self.folder / "copy")
        self.assertEqual(copy.read()["state"], self.store.read()["state"])
        self.assertEqual(len(copy.history()), KEEP_BACKUPS + 3)
        with self.assertRaises(Refused):
            network.adopt(self.folder / "nothing.sqlite", self.folder / "copy2")
        files[0].write_bytes(b"\0" * 9000)
        with self.assertRaisesRegex(Refused, "damaged"):
            network.adopt(files[0], self.folder / "copy2")
        self.assertFalse((self.folder / "copy2").exists())

    def test_damage_is_noticed(self):
        self.both("simulate")
        db = sqlite3.connect(self.store.path)
        db.execute("UPDATE events SET body=zeroblob(20)")
        db.commit()
        db.close()
        with self.assertRaises(Refused):
            self.store.verify()

    def test_a_save_from_another_version_is_refused(self):
        s = self.store.read()["state"] | dict(schema=1)
        other = Store(self.folder / "old.sqlite").create(s)
        with self.assertRaisesRegex(Refused, "different version"):
            other.read()


if __name__ == "__main__":
    unittest.main()
