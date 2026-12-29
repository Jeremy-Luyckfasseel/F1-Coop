"""Two copies of the real program, each in its own process, as on two PCs.

The game itself is made up: its telemetry comes from tests/helpers.py. So this shows what
F1 Co-op does, and nothing about F1 25.
"""

import json
from pathlib import Path
import random
import shutil
import socket
import sys
from threading import Thread

from coop import VERSION, career, evidence

from .helpers import Broker, Folder, packets, until
from .test_content import steam_list

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import soak  # noqa: E402


def three_ports():
    """The first of three free ports in a row, away from the ones Windows hands out itself."""
    for _ in range(50):
        port = random.randrange(21_000, 45_000, 3)
        try:
            for i in range(3):
                socket.create_server(("127.0.0.1", port + i)).close()
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as data:
                    data.bind(("127.0.0.1", port + i))
            return port
        except OSError:
            continue
    raise AssertionError("no free ports")


class TwoApps(Folder):
    def setUp(self):
        super().setUp()
        self.broker = Broker(self).server.getsockname()[1]

    def side(self, who, **env):
        # Every PC has its own Steam and its own add-ons, never those of the PC the test runs on.
        steam, swofty = self.folder / f"{who}-steam", self.folder / f"{who}-swofty"
        game = steam / "steamapps/common/F1 25"
        game.mkdir(parents=True)
        swofty.mkdir()
        (steam / "depotcache").mkdir()
        (game / "F1_25.exe").write_bytes(b"MZ".ljust(4096, b"\0"))
        (steam / "steamapps/libraryfolders.vdf").write_text('"path"\t\t"' + str(steam).replace("\\", "\\\\") + '"')
        (steam / "depotcache/1_2.manifest").write_bytes(steam_list({"F1_25.exe": b"MZ".ljust(4096, b"\0")}))
        (steam / "steamapps/appmanifest_3059520.acf").write_text(
            '"LastUpdated"\t"9999999999"\n\t"InstalledDepots"\n\t{\n\t\t"1"\n\t\t{\n\t\t\t"manifest"\t\t"2"\n\t\t}\n\t}\n')
        side = soak.Side(who, self.folder, self.broker, three_ports(),
                         COOP_TEST_STEAM=str(steam), SWOFTY_DATA_DIR=str(swofty), **env)
        side.steam, side.swofty = steam, swofty
        self.addCleanup(side.kill)
        return side

    def pair(self, guest=None, **chosen):
        self.host, self.guest = self.side("host"), self.side("guest", **(guest or {}))
        self.assertEqual(self.host.do("new", host="Ann", **(dict(first=2025) | chosen)), "")
        self.code = until(lambda: self.host.view()["career"]["invite"])
        if not guest:
            self.join()

    def join(self):
        until(lambda: not self.guest.do("join", code=self.code, name="Ben"), 40)
        self.wait(lambda c: c["online"]["host"] and c["online"]["guest"] and c["state"]["players"]["guest"] == "Ben")

    def wait(self, test, *sides, seconds=40):
        """Until both windows show it."""
        for side in sides or (self.host, self.guest):
            until(lambda: (c := side.view()["career"]) and c["state"] and test(c), seconds, f"{side.who} doesn't show it")

    def s(self):
        """The career's own state, straight from the host's save."""
        return self.host.save().read()["state"]

    def race(self, side, **options):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            for packet in packets(self.s(), side.who, **options):
                out.sendto(packet, ("127.0.0.1", side.telemetry))

    def no_errors(self):
        for side in (self.host, self.guest):
            self.assertEqual(side.log(), "")

    def test_different_versions_say_so_on_both_pcs_and_heal(self):
        self.pair(guest=dict(COOP_TEST_VERSION="1.0.0"))
        said = until(lambda: self.guest.do("join", code=self.code, name="Ben"))
        for _ in range(30):  # the first tries can come before the two have found each other
            if "same F1 Co-op version" in said:
                break
            said = self.guest.do("join", code=self.code, name="Ben")
        self.assertIn(f"The host has {VERSION}", said)
        self.wait(lambda c: c["versions"] == {"guest": "1.0.0"}, self.host)
        self.guest.kill()
        del self.guest.env["COOP_TEST_VERSION"]
        self.guest.start()
        self.join()
        self.wait(lambda c: c["versions"] == {})
        self.no_errors()

    def test_different_content_is_named_and_clears_when_fixed(self):
        self.pair()
        self.wait(lambda c: c["content"]["mine"] and c["content"]["mine"]["game"]["state"] == "stock")
        self.wait(lambda c: "content" in c["status"].get("host", {}) and "content" in c["status"].get("guest", {}))
        self.wait(lambda c: c["content"]["differs"] == [])
        extra = self.guest.steam / "steamapps/common/F1 25/mod.erp"
        extra.write_bytes(b"x")
        self.guest.do("check_content")
        self.wait(lambda c: [d["text"] for d in c["content"]["differs"]] == ["Ben's F1 25 has 1 extra file"], self.host)
        extra.unlink()
        self.wait(lambda c: c["content"]["differs"] == [], self.host)

        def addon(side, version, body):
            folder = side.swofty / "addons/x.cars"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "swofty.json").write_text(json.dumps(dict(id="x.cars", name="Cars", version=version)))
            (folder / "car.erp").write_text(body)
            (side.swofty / "profiles").mkdir(exist_ok=True)
            on = dict(name="default", addons=[dict(id="x.cars", enabled=True)])
            (side.swofty / "profiles/default.json").write_text(json.dumps(on))

        self.host.do("cars", cars="swofty")
        self.guest.do("cars", cars="swofty")
        self.wait(lambda c: c["content"]["profile"]["modded"])
        for theirs, body, words in (("1.1.0", "a", "you have 1.0.0, Ben has 1.1.0"), ("1.0.0", "b", "isn't the same"), ("1.0.0", "a", "")):
            addon(self.host, "1.0.0", "a")
            addon(self.guest, theirs, body)
            self.guest.do("check_content")
            self.wait(lambda c: words in " ".join(d["text"] for d in c["content"]["differs"] if "x.cars" in d["text"])
                      and (words or not any("x.cars" in d["text"] for d in c["content"]["differs"])), self.host)
        shutil.rmtree(self.guest.swofty / "addons/x.cars")
        self.wait(lambda c: any("Ben doesn't have x.cars" in d["text"] for d in c["content"]["differs"]), self.host)
        self.no_errors()

    def test_a_result_survives_a_crash_of_the_host(self):
        self.pair()
        self.host.kill()
        self.race(self.guest)
        until(lambda: list((self.guest.home / "results").rglob("*.json")))
        self.guest.kill()
        self.guest.start()
        self.host.start()
        self.wait(lambda c: c["state"]["reports"]["guest"], seconds=60)
        self.race(self.host)
        self.wait(lambda c: c["state"]["events"] == 1)
        self.assertEqual(self.s()["index"], 1)
        self.no_errors()

    def test_repeated_results_and_clicks_at_once_count_once(self):
        self.pair()
        for _ in range(3):
            for side in (self.host, self.guest):
                self.race(side, uid=77)
        self.wait(lambda c: c["state"]["events"] == 1)
        for _ in range(3):
            self.race(self.host, uid=77, kind=8)
        clicks = [Thread(target=side.do, args=("simulate",)) for side in (self.host, self.guest) for _ in range(3)]
        for t in clicks:
            t.start()
        for t in clicks:
            t.join()
        self.wait(lambda c: c["state"]["events"] == 2)
        s = self.s()
        self.assertEqual((s["round"], s["index"], s["events"]), (2, 0, 2))
        soak.check_books(s, self.host.save().history())
        self.no_errors()

    def test_conflicting_results_wait_for_the_two_players(self):
        self.pair()
        self.race(self.host, uid=5, order=["host"])
        self.race(self.guest, uid=5, order=["guest"])
        self.wait(lambda c: all(c["state"]["reports"].values()))
        self.assertEqual(self.s()["events"], 0)
        uid = self.guest.view()["career"]["state"]["reports"]["host"]["uid"]
        self.assertEqual(self.guest.do("accept", uid=uid), "")
        self.wait(lambda c: c["state"]["events"] == 1)
        self.assertEqual(self.host.save().history()[0]["rows"][0]["driver"], "host")

    def test_a_damaged_save_goes_on_from_a_backup_or_the_friends_copy(self):
        self.pair()
        for events in (1, 2):
            for side in (self.host, self.guest):
                side.do("simulate")
            self.wait(lambda c: c["state"]["events"] == events)
        career_id = self.s()["career"]
        copy = self.guest.home / "copies" / f"{career_id}.sqlite"
        until(lambda: copy.is_file() and soak.store.Store(copy).read()["state"]["events"] == 2, 40)
        path = self.host.save().path
        self.host.kill()
        path.write_bytes(b"\0" * 5000)
        self.host.start()
        self.assertIsNone(self.host.view()["career"])
        self.assertIn("damaged", self.host.do("open", id=career_id))
        backups = self.host.view()["careers"][0]["backups"]
        self.assertTrue(backups)
        self.assertEqual(self.host.do("restore_file", id=career_id, file=backups[0]["file"]), "")
        self.assertGreaterEqual(self.host.state["events"], 1)
        self.guest.do("close")
        self.assertEqual(self.guest.do("take_over", id=career_id), "")
        self.wait(lambda c: c["state"]["events"] == 2 and c["role"] == "host", self.guest)

    def test_two_reports_show_that_both_saw_the_same_race(self):
        self.pair()
        for side in (self.host, self.guest):
            self.race(side, uid=9)
        self.wait(lambda c: c["state"]["events"] == 1)
        files = []
        for side in (self.host, self.guest):
            self.assertEqual(side.do("make_report"), "")
            files.append(side.home / f"F1 Co-op report ({side.who}).zip")
        (_, a), (_, b) = map(evidence.read, files)
        self.assertEqual(list(a), list(b))
        self.assertEqual(evidence.together(a["9"], b["9"]), [])
        about = evidence.read(files[0])[0]
        self.assertEqual(about["sessions"][0]["source"], "game")
        self.assertNotIn("Ben", json.dumps(about))
        self.no_errors()

    def test_the_wrong_lobby_is_told_before_the_race(self):
        self.pair()
        s = self.s()
        seat = career.grid(s)["guest"]["car"]
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            from .test_lobby import seats

            end = lambda c: c["lobby"] and any("right cars" in t for t in c["lobby"]["problems"])  # noqa: E731
            until(lambda: out.sendto(seats([0, 0]), ("127.0.0.1", self.host.telemetry)) and end(self.host.view()["career"]), 20)
        self.assertTrue(seat)
