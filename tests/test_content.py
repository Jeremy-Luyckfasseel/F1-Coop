"""What is installed on each PC, and noticing every way in which two PCs can differ."""

import hashlib
import json
import os
import struct
from unittest import mock

from coop import career, cars, content, packs, pc

from .helpers import Folder


def number(n):
    out = b""
    while n > 127:
        out += bytes([n & 127 | 128])
        n >>= 7
    return out + bytes([n])


def field(key, value):
    if isinstance(value, int):
        return number(key << 3) + number(value)
    return number(key << 3 | 2) + number(len(value)) + value


def steam_list(files):
    """Steam's own list of a game's files: {path: bytes, or None for a folder}."""
    body = b""
    for name, data in files.items():
        item = field(1, name.encode())
        if data is None:
            item += field(3, content.FOLDER_FLAG)
        else:
            item += field(2, len(data)) + field(3, 0) + field(5, hashlib.sha1(data).digest())
        body += field(1, item)
    return struct.pack("<II", 0x71F617D0, len(body)) + body + struct.pack("<II", 0x32C415AB, 0)


class Game(Folder):
    """A made-up Steam with a made-up game in it."""

    def setUp(self):
        super().setUp()
        self.steam = self.folder / "steam"
        self.game = self.steam / "steamapps/common/F1 25"
        self.files = {"F1_25.exe": b"game", "data": None, "data\\Cars.erp": b"cars" * 9}
        for name, data in self.files.items():
            if data is not None:
                path = self.game / name.replace("\\", "/")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
        (self.steam / "depotcache").mkdir()
        (self.steam / "depotcache/11_22.manifest").write_bytes(steam_list(self.files))
        self.updated = int((self.game / "F1_25.exe").stat().st_mtime)
        self.acf = self.steam / f"steamapps/appmanifest_{pc.STEAM_APP}.acf"
        self.acf.write_text(
            f'"AppState"\n{{\n\t"LastUpdated"\t\t"{self.updated}"\n\t"InstalledDepots"\n\t{{\n\t\t"11"\n\t\t'
            '{\n\t\t\t"manifest"\t\t"22"\n\t\t\t"size"\t\t"9"\n\t\t}\n\t}\n\t"SharedDepots"\n\t{\n\t}\n}\n'
        )
        for name, value in dict(steam_folder=lambda: self.steam, game_build=lambda: ["steam", 1]).items():
            patch = mock.patch.object(pc, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def look(self):
        return content.game(self.game)

    def test_an_unchanged_game(self):
        (self.game / "EAAntiCheat.GameServiceLauncher.dll").write_bytes(b"updates itself")
        (self.game / "dbdata.dll").write_bytes(b"left behind")
        self.assertEqual(self.look()["state"], "stock")

    def test_a_changed_an_extra_and_a_missing_file(self):
        (self.game / "data/mod.erp").write_bytes(b"new")
        (self.game / "F1_25.exe").unlink()
        cars_file = self.game / "data/Cars.erp"
        cars_file.write_bytes(b"xxxx" * 9)  # the same size
        os.utime(cars_file, (self.updated + 3600, self.updated + 3600))
        seen = self.look()
        self.assertEqual((seen["state"], seen["count"]), ("changed", 3))
        self.assertEqual((seen["changed"], seen["extra"], seen["missing"]), (["data/Cars.erp"], ["data/mod.erp"], ["f1_25.exe"]))

    def test_notes_and_pictures_folders_are_no_mods(self):
        for name in ("desktop.ini", "data/readme.txt", "old.bak"):
            (self.game / name).write_bytes(b"x")
        self.assertEqual(self.look()["state"], "stock")

    def test_it_stops_when_the_player_starts_driving(self):
        os.utime(self.game / "F1_25.exe", (self.updated + 3600, self.updated + 3600))
        with self.assertRaises(content.Stopped):
            content.game(self.game, stop=lambda: True)

    def test_a_newer_date_alone_is_fine(self):
        os.utime(self.game / "F1_25.exe", (self.updated + 3600, self.updated + 3600))
        self.assertEqual(self.look()["state"], "stock")

    def test_without_a_list_nothing_is_claimed(self):
        listed = self.steam / "depotcache/11_22.manifest"
        for body in (b"", b"\xd0\x17\xf6\x71\xff\xff\0\0" + b"\xff" * 40, listed.read_bytes()[:30]):
            listed.write_bytes(body)
            self.assertEqual(self.look()["state"], "unknown", body)
        listed.unlink()
        self.assertEqual(self.look()["state"], "unknown")
        self.acf.write_text("nothing")
        self.assertEqual(self.look()["state"], "unknown")
        self.assertEqual(content.game(self.folder / "nowhere")["state"], "unknown")


class Addons(Folder):
    def setUp(self):
        super().setUp()
        self.here, self.there = self.folder / "here", self.folder / "there"
        for pc_ in (self.here, self.there):
            self.add(pc_, "a.core", version="1.4.0")
            self.add(pc_, "a.cars", requires=[dict(id="a.core", version="^1.2")])
            self.add(pc_, "a.helmet", category="helmets")
            self.profile(pc_, ["a.core", "a.cars", "a.helmet"])

    def add(self, place, key, version="1.0.0", body=b"data", **more):
        folder = place / "addons" / key
        (folder / "files").mkdir(parents=True, exist_ok=True)
        page = dict(schema_version=1, id=key, name=key, version=version, author="x") | more
        (folder / "swofty.json").write_text(json.dumps(page))
        (folder / ".swofty-files.json").write_text(str(place))  # differs on every PC
        (folder / "files/one.erp").write_bytes(body)

    def profile(self, place, on, off=(), options=None):
        (place / "profiles").mkdir(exist_ok=True)
        rows = [dict(id=i, enabled=True) for i in on] + [dict(id=i, enabled=False) for i in off]
        (place / "profiles/default.json").write_text(json.dumps(dict(addons=rows, options=options or {})))

    def checked(self, place):
        have = content.addons(place)
        return dict(game=dict(state="unknown", count=0, extras=0), addons=have, troubles=content.troubles(have))

    def differs(self, needs=(), told=()):
        mine, theirs = (json.loads(json.dumps(content.summary(self.checked(p)))) for p in (self.here, self.there))
        need = dict(modded=True, needs=[dict(id=i) for i in needs])
        return [d["text"] for d in content.compare(mine, theirs, "Ben", need, told) if not d["told"]]

    def test_two_good_copies_are_the_same(self):
        self.assertEqual(self.differs(), [])
        self.assertEqual(self.checked(self.here)["troubles"], [])

    def test_looks_may_differ(self):
        self.add(self.there, "a.helmet", version="9.0.0", category="helmets")
        self.assertEqual(self.differs(), [])

    def test_missing_or_switched_off(self):
        self.profile(self.there, ["a.core", "a.helmet"], off=["a.cars"])
        self.assertEqual(self.differs(), ["Ben doesn't have a.cars on"])
        self.here, self.there = self.there, self.here
        self.assertEqual(self.differs(), ["You don't have a.cars on"])
        self.assertEqual(self.differs(told=["a.cars"]), [])

    def test_neither_has_what_the_round_needs(self):
        self.assertEqual(self.differs(needs=["b.season"]), ["Neither of you has b.season on"])

    def test_another_version(self):
        self.add(self.there, "a.cars", version="1.0.1")
        self.assertEqual(self.differs(), ["a.cars: you have 1.0.0, Ben has 1.0.1"])

    def test_the_same_version_with_other_files(self):
        self.add(self.there, "a.cars", body=b"dat4", requires=[dict(id="a.core", version="^1.2")])
        self.assertEqual(self.differs(), ["a.cars 1.0.0 isn't the same on both PCs"])

    def test_other_settings(self):
        option = [dict(id="laps", default=5), dict(id="colour", default="red", multiplayer="cosmetic")]
        for place in (self.here, self.there):
            self.add(place, "a.core", version="1.4.0", options=option)
        order = ["a.core", "a.cars", "a.helmet"]
        self.profile(self.there, order, options={"a.core": dict(laps=5, colour="blue")})
        self.assertEqual(self.differs(), [])
        self.profile(self.there, order, options={"a.core": dict(laps=9)})
        self.assertEqual(self.differs(), ["a.core has other settings on your PCs"])

    def test_another_order(self):
        for place in (self.here, self.there):
            self.add(place, "a.track")
        self.profile(self.here, ["a.core", "a.cars", "a.track"])
        self.profile(self.there, ["a.core", "a.track", "a.cars"])
        self.assertEqual(self.differs(), ["Your add-ons load in a different order"])

    def test_the_launchers_own_part_is_never_missing(self):
        self.add(self.here, "a.cars", requires=[dict(id="swofty.core", version=">=0.1.0")])
        self.assertEqual(self.checked(self.here)["troubles"], [])

    def test_which_ones_are_on_goes_as_in_the_launcher(self):
        on = lambda: {k for k, a in content.addons(self.here).items() if a["on"]}  # noqa: E731
        self.assertEqual(len(on()), 3)
        config = self.here / "config.json"
        config.write_text('{"active_profile": "vanilla"}')
        self.assertEqual(on(), set())
        config.write_text('{"active_profile": "gone"}')
        self.assertEqual(len(on()), 3)  # the first profile that is there
        (self.here / "profiles/default.json").unlink()
        self.assertEqual(on(), set())
        self.add(self.here, "teamsimplified.mods")
        self.assertEqual(on(), {"teamsimplified.mods"})

    def test_a_stopped_check_goes_on_where_it_was(self):
        file, seen = self.folder / "hashes.json", []
        marks = content.Marks(file, lambda: len(seen) > 2 or seen.append(1))
        with self.assertRaises(content.Stopped):
            content.addons(self.here, marks)
        self.assertGreater(len(json.loads(file.read_text())), 0)

    def test_installing_the_same_version_again_is_noticed(self):
        with mock.patch.object(packs, "data_folder", lambda: self.here):
            before = content.stamps()
            os.utime(self.here / "addons/a.cars", (1, 1))
            self.assertNotEqual(content.stamps(), before)

    def test_the_launcher_sorts_what_an_addon_needs_itself(self):
        self.profile(self.there, ["a.cars", "a.helmet", "a.core"])
        self.assertEqual(self.differs(), [])

    def test_addons_that_need_each_other_do_not_hang(self):
        self.add(self.here, "a.core", version="1.4.0", load_after=["a.*"])
        self.assertEqual(len(content.loading(content.addons(self.here))), 3)

    def test_problems_on_one_pc(self):
        self.add(self.here, "a.extra", conflicts=[dict(id="a.c*"), dict(id="a.helmet", touches=["x"])],
                 requires=[dict(id="gone", version="*"), dict(id="a.core", version=">=2")])
        self.profile(self.here, ["a.cars", "a.core", "a.extra"])
        said = " / ".join(self.checked(self.here)["troubles"])
        for words in ("needs gone, which isn't installed", "a.extra needs a.core >=2",
                      "a.extra and a.cars can't be on together"):
            self.assertIn(words, said)
        self.assertNotIn("a.helmet", said)
        (self.here / "addons/a.cars/swofty.json").write_text("{")
        self.assertIn("a.cars is damaged. Install it again", self.checked(self.here)["troubles"])

    def test_versions(self):
        for have, rule, ok in [("1.4.0", "^1.2", True), ("2.0.0", "^1.2", False), ("0.3.1", "^0.2", False), ("1.2.9", "~1.2.3", True),
                               ("1.3.0", "~1.2.3", False), ("1.5.0", ">=1.2, <1.5", False), ("1.0.0-beta", ">=1.0.0", False), ("7.1.0", "*", True),
                               ("1.2.5", "=1.2", True), ("1.3.0", "1.2.*", False)]:
            self.assertEqual(content.fits(have, rule), ok, (have, rule))

    def test_hashes_are_remembered_but_not_trusted_blindly(self):
        file = self.folder / "hashes.json"
        first = content.fingerprint(self.here / "addons/a.cars", marks := content.Marks(file))
        marks.save()
        with mock.patch.object(content, "hexdigest", side_effect=AssertionError("read again")):
            self.assertEqual(content.fingerprint(self.here / "addons/a.cars", content.Marks(file)), first)
        self.add(self.here, "a.cars", body=b"another size")
        self.assertNotEqual(content.fingerprint(self.here / "addons/a.cars", content.Marks(file)), first)
        file.write_text("[broken")
        content.Marks(file)

    def test_a_nonsense_list_from_the_friend(self):
        mine = content.summary(self.checked(self.here))
        need = dict(modded=True, needs=[])
        for bad in (dict(schema=1), [1], "x", dict(mine, addons=5), dict(mine, addons=[[]])):
            said = content.compare(mine, bad, "Ben", need)
            self.assertIn("can't be read", said[0]["text"], bad)
        self.assertEqual(content.compare(mine, None, "Ben", need), [])

    def test_the_summary_stays_small(self):
        rows = {f"maker.with-a-long-name-{i:03}": dict(name="n", version="1.2.3", gameplay=True, on=True, place=i, mark="a" * 16, options="b" * 8) for i in range(200)}
        said = content.summary(dict(game=dict(state="stock", count=0, extras=0), addons=rows, troubles=[]))
        self.assertEqual((len(said["addons"]), said["more"]), (content.MOST, 140))
        self.assertLess(len(json.dumps(said)), 8000)


class Rounds(Folder):
    def test_the_games_own_cars_need_nothing_else(self):
        for year in career.seasons.YEARS:
            need = content.profile(career.new(first=year))
            self.assertEqual((need["modded"], need["needs"]), (False, []))
            self.assertIn(need["cars"], (2025, 2026))

    def test_a_season_pack(self):
        s = career.new(first=2018)
        s["cars"] = "swofty"
        need = content.profile(s)
        self.assertEqual([n["id"] for n in need["needs"]], [packs.season_ids(2018)[0]])
        self.assertTrue(need["modded"])
        s = career.new(first=2026)
        s["cars"] = "swofty"
        self.assertEqual(content.profile(s)["needs"][0]["id"], cars.ADDON)

    def test_a_changed_game_only_matters_in_the_normal_lobby(self):
        side = dict(schema=1, game=dict(state="changed", count=3, extras=2), addons=[], more=0, ordered=True, troubles=0)
        text = content.compare(side, side, "Ben", dict(modded=False, needs=[]))[0]["text"]
        self.assertEqual(text, "Ben's F1 25 has 1 changed file and 2 extra files")
        self.assertEqual(content.compare(side, side, "Ben", dict(modded=True, needs=[])), [])
