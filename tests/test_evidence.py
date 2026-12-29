"""Reports that show whether both PCs were in the same race."""

import contextlib
import io
import json
from pathlib import Path
from unittest import mock
from zipfile import ZipFile

from coop import career, evidence, live

from .helpers import Folder, packets


class Evidence(Folder):
    def setUp(self):
        super().setUp()
        self.s = career.new("T", "Ann", "Ben", 2025)

    def report(self, who, uid=5, about=None, errors="", **options):
        """What this player's PC would put on the desktop after one session."""
        place = self.folder / who
        reader = live.Reader()
        for packet in packets(self.s, who, uid=uid, **options):
            game = reader.feed(packet)
        evidence.keep(place, game["uid"], reader.raw, game["player"], reader.humans)
        file = self.folder / f"{who}.zip"
        evidence.report(file, place, dict(version="1", player=who) | (about or {}), errors, ["Ann", "Ben"])
        return file

    def compare(self, *files):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            code = evidence.main([str(f) for f in files])
        return code, said.getvalue()

    def test_both_saw_the_same_race(self):
        code, said = self.compare(self.report("host"), self.report("guest"))
        self.assertEqual(code, 0, said)
        self.assertIn("both PCs raced it together", said)

    def test_what_does_not_count_as_racing_together(self):
        first = self.report("host")
        for words, options in {
            "only one PC has it": dict(uid=6),
            "the results differ": dict(order=["guest"]),
            "weren't the only people": dict(ai=("host",)),
        }.items():
            (self.folder / "guest").mkdir(exist_ok=True)
            for old in (self.folder / "guest").iterdir():
                old.unlink()
            code, said = self.compare(first, self.report("guest", **options))
            self.assertEqual(code, 1)
            self.assertIn(words, said)
        self.assertIn("the same car", self.compare(first, first)[1])

    def test_no_names_of_people(self):
        home = str(Path.home())
        file = self.report("host", about=dict(note=f"Ann at 192.168.1.20 in {home}\\x", deep=[dict(a="Ben's fe80::1:2:3:4")]),
                           errors=f'File "{home}\\F1Coop\\a.py"\nBen 2a02:a03f:1:2::9 at 12:30:05')
        with ZipFile(file) as pack:
            everything = b"".join(pack.read(n) for n in pack.namelist()).decode()
            about = json.loads(pack.read("report.json"))
        for private in ("Ann", "Ben", "192.168", "fe80", "2a02", home, json.dumps(home)[1:-1]):
            self.assertNotIn(private, everything)
        self.assertEqual(about["note"], "(player) at (address) in ~\\x")
        self.assertIn("12:30:05", everything)

    def test_people_lose_their_name_and_ai_drivers_keep_it(self):
        grid = packets(self.s, "host")[1]
        self.assertIn(b"PLAYER", grid)
        clean = evidence.nameless(grid)
        self.assertNotIn(b"PLAYER", clean)
        self.assertIn(b"LECLERC", clean)
        self.assertEqual(len(clean), len(grid))
        before, after = (live.read_cars(2026, p) for p in (grid, clean))
        for i, car in before.items():
            self.assertEqual({**car, "name": ""}, {**after[i], "name": ""})
        lobby = live.HEADER.pack(2026, 25, 1, 0, 1, 9, 0, 0, 0, 0, 0, 255) + b"\1" + (
            live.SEAT[2026].pack(0, 480, 1)[:5] + b"SECRET".ljust(32, b"\0") + live.SEAT[2026].pack(0, 480, 1)[37:]
        ).ljust(live.SIZES[2026][9] - live.HEADER.size - 1, b"\0")
        self.assertEqual(live.read_seats(2026, evidence.nameless(lobby)), live.read_seats(2026, lobby))
        self.assertNotIn(b"SECRET", evidence.nameless(lobby))

    def test_someone_who_left_or_retired(self):
        def report(who, mine, theirs):
            """The last packets: this player watches (255), and the friend's car is an AI now."""
            place, reader = self.folder / who, live.Reader()
            first = packets(self.s, who, uid=5)
            for packet in first[:2]:
                reader.feed(packet)
            for packet in first:
                packet = bytearray(packet)
                packet[27] = mine if mine is not None else packet[27]
                if packet[6] == 4:
                    packet[30 + list(career.grid(self.s)).index(theirs) * live.CAR[2026].size] = 1
                game = reader.feed(bytes(packet)) or None
            evidence.keep(place, game["uid"], reader.raw, game["player"], reader.humans)
            self.assertNotIn(b"PLAYER", evidence.nameless(reader.raw[4], reader.humans))
            evidence.report(self.folder / f"{who}.zip", place, dict(version="1"))
            return self.folder / f"{who}.zip"

        code, said = self.compare(report("host", 255, "guest"), report("guest", None, "host"))
        self.assertEqual(code, 0, said)

    def test_only_the_newest_sessions_are_kept(self):
        with mock.patch.object(evidence, "KEEP", 3):
            for uid in range(6):
                evidence.keep(self.folder / "e", str(uid), {}, 0, [])
        self.assertEqual(len(list((self.folder / "e").iterdir())), 3)
        evidence.keep(self.folder / "e", "../out", {}, 0, [])
        self.assertFalse((self.folder / "out.json").exists())

    def test_something_else_than_a_report(self):
        (self.folder / "x.zip").write_bytes(b"no")
        self.assertEqual(self.compare(self.folder / "x.zip", self.folder / "x.zip")[0], 2)
        self.assertEqual(self.compare()[0], 2)
