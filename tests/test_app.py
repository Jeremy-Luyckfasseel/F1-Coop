"""Two whole apps playing together: one hosts, one joins, and both get the game's telemetry."""

import json
from pathlib import Path
import socket
import time
import unittest
from unittest import mock

from coop import app as app_module, career, pc, store
from coop.career import Refused

from .helpers import Broker, Folder, packets, until


class Pair(Folder):
    def setUp(self):
        super().setUp()
        self.started, self.closed = [], []
        self.playing = False
        for name, stand_in in dict(
            addresses=lambda: ["127.0.0.1"],
            game_running=lambda names=(): self.playing,
            close_game=lambda: self.closed.append(1),
            start_program=self.started.append,
            game_folder=lambda: self.folder,
        ).items():
            patch = mock.patch.object(pc, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)
        slow = mock.patch.object(app_module.time, "sleep", lambda s, wait=app_module.time.sleep: wait(min(s, 0.05)))
        slow.start()
        self.addCleanup(slow.stop)
        often = mock.patch.object(app_module, "COPY_EVERY", 0)
        often.start()
        self.addCleanup(often.stop)
        self.broker = Broker(self)
        self.host, self.guest = self.app("host"), self.app("guest")
        self.host.do("new", dict(host="Ann", first=2025))
        self.code = until(lambda: self.view(self.host)["invite"])
        self.guest.do("join", dict(code=self.code, name="Ben"))
        until(lambda: self.state(self.guest) and self.state(self.host))
        until(lambda: self.view(self.host)["online"]["guest"])

    def app(self, name):
        app = app_module.App(self.folder / name, sounds=False, everyone=False)
        app.settings.update(port=0, telemetry_port=0, launch_mods="C:\\Windows\\System32\\whoami.exe")
        self.addCleanup(self.finish, app)
        return app

    def finish(self, app):
        app.stop()
        log = app.home / "errors.log"
        if log.is_file():
            self.fail(log.read_text("utf-8"))

    def view(self, app):
        return app.view()["career"]

    def state(self, app):
        return app.link and app.link.snap and app.link.snap["state"]

    def both(self, op, **p):
        for app in (self.host, self.guest):
            app.do(op, dict(p))

    def same(self, test):
        """Wait until both PCs show it."""
        for app in (self.host, self.guest):
            until(lambda: (s := self.state(app)) and test(s))  # None while it still connects

    def race(self, *apps, **options):
        for app in apps or (self.host, self.guest):
            s = self.state(app)
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
                for data in packets(s, app.link.me, **options):
                    out.sendto(data, ("127.0.0.1", app.link.listener.port))

    def said(self, app):
        return [n["text"] for n in app.notices]

    # ------------------------------------------------------------ playing

    def test_a_weekend_counts_by_itself(self):
        self.guest.do("seat", dict(team="ferrari", slot=0))
        self.same(lambda s: s["seats"]["guest"] == ["ferrari", 0])
        self.race(order=["guest", "host"])
        self.same(lambda s: s["index"] == 1)
        self.race(order=["host", "guest"])
        self.same(lambda s: s["round"] == 2)
        s = self.state(self.host)
        self.assertEqual((s["results"]["host"]["points"], s["results"]["guest"]["points"]), (25, 18))
        self.assertEqual(s, self.state(self.guest))
        self.assertEqual(s["players"], dict(host="Ann", guest="Ben"))
        self.assertEqual(self.view(self.host)["held"], [])
        self.assertEqual(self.host.do("history", {})[0]["source"], "game")

    def test_one_pc_without_telemetry(self):
        self.race(self.guest, order=["guest"])
        until(lambda: self.state(self.host)["reports"].get("guest"))
        self.host.do("accept", dict(uid=self.state(self.host)["reports"]["guest"]["uid"]))
        self.same(lambda s: s["events"] == 1)

    def test_different_results_wait_for_a_decision(self):
        self.race(self.host, order=["host"])
        self.race(self.guest, order=["guest"])
        self.same(lambda s: len(s["reports"]) == 2)
        self.assertEqual(self.state(self.host)["events"], 0)

    def test_typed_result(self):
        order = [dict(driver=d, status="finished") for d in career.grid(self.state(self.host))]
        order[0]["fastest"] = True
        self.host.do("typed_result", dict(rows=order))
        until(lambda: self.state(self.guest)["reports"].get("host"))
        self.guest.do("typed_result", dict(rows=order))
        self.same(lambda s: s["events"] == 1)
        for rows in (None, order[:-1], [1, 2], [*order[:-1], order[0]]):
            with self.assertRaises(Refused):
                self.host.do("typed_result", dict(rows=rows))

    def test_a_doubtful_result_waits_for_a_click(self):
        self.race(self.host, ai=("guest",))
        held = until(lambda: self.view(self.host)["held"])
        self.assertIn("AI finished it", held[0]["notes"][0])
        self.assertEqual(self.state(self.host)["reports"], {})
        self.host.do("send_result", dict(uid=held[0]["uid"]))
        until(lambda: self.state(self.guest)["reports"].get("host"))
        self.race(self.guest, track=99)
        held = until(lambda: self.view(self.guest)["held"])
        self.assertIn("different circuit", held[0]["problem"])
        self.guest.do("drop_result", dict(uid=held[0]["uid"]))
        self.assertEqual(self.view(self.guest)["held"], [])

    def test_a_race_driven_before_qualifying_was_agreed_still_counts(self):
        self.race(ai=("guest", "host"), order=["host"])  # watching: never counts
        for app in (self.host, self.guest):
            until(lambda: self.view(app)["held"])
            app.do("drop_result", dict(uid=self.view(app)["held"][0]["uid"]))
        for app, friend in ((self.host, "guest"), (self.guest, "host")):
            self.race(app, ai=(friend,))
            until(lambda: len(self.view(app)["held"]) == 1)
            self.race(app, kind=15, laps=50, order=["guest"])
            until(lambda: len(self.view(app)["held"]) == 2)
        quali = next(g for g in self.view(self.host)["held"] if not g["problem"])
        self.host.do("send_result", dict(uid=quali["uid"]))
        until(lambda: self.state(self.guest)["reports"].get("host"))
        self.guest.do("accept", dict(uid=self.state(self.guest)["reports"]["host"]["uid"]))
        self.same(lambda s: s["round"] == 2)
        self.assertEqual(self.state(self.host)["results"]["guest"]["points"], 25)
        self.assertEqual(self.view(self.host)["held"], [])
        self.assertEqual(self.view(self.guest)["held"], [])

    def test_a_waiting_result_survives_closing_the_app(self):
        self.race(self.guest, ai=("host",))
        until(lambda: self.view(self.guest)["held"])
        self.host.do("close", {})
        self.guest.do("close", {})
        again = self.app("guest")
        again.settings.update(launch_mods=None)
        self.host.settings["port"] = again.settings["careers"][0]["port"]
        self.host.do("open", dict(id=self.host.settings["last"]))
        again.do("open", dict(id=again.settings["last"]))
        until(lambda: self.state(again))
        held = until(lambda: self.view(again)["held"])
        again.do("send_result", dict(uid=held[0]["uid"]))
        until(lambda: self.state(self.host)["reports"].get("guest"))
        self.assertEqual(list((self.folder / "guest/results").rglob("*.json")), [])

    def test_a_simulated_race_waits_until_qualifying_is_agreed(self):
        simulated = (Path(__file__).parent / "packets/race-simulated-classification.bin").read_bytes()
        self.race(self.guest)
        until(lambda: self.state(self.host)["reports"].get("guest"))
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            out.sendto(simulated, ("127.0.0.1", self.guest.link.listener.port))
        until(lambda: len(self.view(self.guest)["held"]) == 1)
        self.host.do("accept", dict(uid=self.state(self.host)["reports"]["guest"]["uid"]))
        self.same(lambda s: s["events"] == 1)
        self.assertEqual([g["kind"] for g in self.view(self.guest)["held"]], ["session"])

    def test_telemetry_stays_closed_after_the_career_closes(self):
        link = self.guest.link
        self.guest.do("close", {})
        until(lambda: not link.listener.is_alive())
        link._listen()
        self.assertFalse(link.listener.is_alive())

    def test_a_full_disk_on_the_host_keeps_the_result(self):
        import sqlite3

        store = type(self.host.link.server.store)
        full = mock.patch.object(store, "_save", side_effect=sqlite3.OperationalError("full"))
        full.start()
        self.race(self.guest)
        until(lambda: any("disk full" in t for t in self.said(self.guest)))
        self.assertTrue(self.guest.link.held)
        full.stop()
        until(lambda: self.state(self.host)["reports"].get("guest"))

    def test_typed_result_for_an_earlier_session_is_refused(self):
        at = self.view(self.host)["at"]
        rows = [dict(driver=d, status="finished") for d in career.grid(self.state(self.host))]
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        with self.assertRaisesRegex(Refused, "moved on"):
            self.host.do("typed_result", dict(rows=rows, at=at))

    def test_telemetry_comes_back_when_the_port_is_free(self):
        self.guest.do("close", {})
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
            other.bind(("127.0.0.1", 0))
            self.guest.settings["telemetry_port"] = other.getsockname()[1]
            self.guest.do("open", dict(id=self.guest.settings["last"]))
            self.assertIn("Another program", self.view(self.guest)["listener_error"])
        until(lambda: not self.view(self.guest)["listener_error"])
        until(lambda: self.state(self.guest))
        self.race(self.guest)
        until(lambda: self.state(self.host)["reports"].get("guest"))

    def test_a_late_copy_of_a_counted_race_waits_for_a_click(self):
        self.both("simulate")
        self.same(lambda s: s["index"] == 1)
        self.race(self.host, track=0, uid=71)
        late = packets(self.state(self.guest), "guest", uid=72)
        until(lambda: self.state(self.guest)["reports"].get("host"))
        self.guest.do("accept", dict(uid=self.state(self.guest)["reports"]["host"]["uid"]))
        self.same(lambda s: s["round"] == 2)
        for recent in (True, False):  # also when it takes minutes to arrive
            with self.subTest(recent=recent):
                if not recent:
                    self.guest.link.counted = (-1e9, "race")
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
                    for data in late:
                        out.sendto(data[:7] + (72 + recent).to_bytes(8, "little") + data[15:], ("127.0.0.1", self.guest.link.listener.port))
                held = until(lambda: list(self.guest.link.held.values()))
                self.assertTrue(held[0]["why"])
                self.guest.do("drop_result", dict(uid=held[0]["game"]["uid"]))

    def test_a_result_from_before_a_restart_waits_for_a_click(self):
        link = self.guest.link
        s = json.loads(json.dumps(self.state(self.guest)))
        self.race(self.guest, ai=("host",))
        item = dict(until(lambda: list(link.held.values()))[0], why="")
        self.assertEqual(link._judge(s, item)[0]["notes"][0][:11], "Your friend")
        s["restarts"] += 1
        self.assertIn("restarted", link._judge(s, item)[0]["notes"][0])
        self.assertIn("before F1 Co-op reached", link._judge(s, item | dict(at=None))[0]["notes"][0])
        now = item | dict(at=[s["year"], s["round"], s["restarts"]], by=career.stand_ins(s))
        self.assertNotIn("other cars", " ".join(link._judge(s, now)[0]["notes"]))
        self.assertIn("other cars", link._judge(s, now | dict(by={}))[0]["notes"][0])

    def test_a_result_waits_while_the_versions_differ(self):
        dispatch = self.host.link.server.dispatch

        def refuse(who, msg):
            if msg["op"] == "report":
                msg = msg | dict(version="0.9")
            return dispatch(who, msg)

        self.host.link.server.dispatch = refuse
        self.race(self.guest)
        until(lambda: any("same F1 Co-op version" in t for t in self.said(self.guest)))
        self.assertTrue(self.guest.link.held)
        self.host.link.server.dispatch = dispatch
        until(lambda: self.state(self.host)["reports"].get("guest"))

    def test_a_new_telemetry_port_works_right_away(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as spare:
            spare.bind(("127.0.0.1", 0))
            port = spare.getsockname()[1]
        self.guest.do("settings", dict(telemetry_port=port))
        until(lambda: self.guest.link.listener.port == port)
        self.race(self.guest)
        until(lambda: self.state(self.host)["reports"].get("guest"))

    def test_an_unreadable_telemetry_format_is_not_on(self):
        for form, on in (("2024", False), ("2026", True)):
            now = dict(line="", on=True, port=0, format=form, local=True, locked=False)
            with mock.patch.object(pc, "telemetry", lambda: now):
                self.assertEqual(self.guest.view()["pc"]["telemetry"], on)

    def test_the_friends_copy_has_every_click(self):
        self.guest.do("seat", dict(team="ferrari", slot=0))
        self.same(lambda s: s["seats"]["guest"] == ["ferrari", 0])
        from coop.store import Store

        copy = self.folder / "guest/copies" / f"{self.guest.link.item['id']}.sqlite"
        until(lambda: copy.is_file() and Store(copy).read()["state"]["seats"]["guest"] == ["ferrari", 0])

    def test_a_failed_backup_is_told_to_both(self):
        store = type(self.host.link.server.store)
        with mock.patch.object(store, "autobackup", side_effect=OSError(28, "No space left")):
            self.both("simulate")
            for app in (self.host, self.guest):
                until(lambda: any("couldn't write a backup" in t for t in self.said(app)))

    def test_both_pcs_know_each_others_game_and_upgrades(self):
        from coop import packs

        with mock.patch.object(packs, "installed", lambda *_: {"f1coop.upgrades": "1.2025.1+x"}), mock.patch.object(pc, "game_build", lambda: ["steam", 7]):
            until(lambda: all(self.view(app)["status"].get(app.link.me, {}).get("build") == ["steam", 7] for app in (self.host, self.guest)))
            until(lambda: self.view(self.host)["status"].get("guest", {}).get("upgrades") == "1.2025.1+x")
            self.host.settings["upgrades_build"] = ["steam", 6]
            self.assertTrue(self.view(self.host)["rebuilt"])

    def test_the_check_leaves_the_disk_alone_while_you_drive(self):
        from coop import content

        app, begun, how = self.host, [], []

        def check(marks, stop):
            begun.append(1)
            until(lambda: stop() or len(begun) > 1)
            how.append(stop())
            if stop():
                raise content.Stopped
            return dict(game=dict(state="stock", count=0, extras=0), addons={}, troubles=[])

        until(lambda: not app.checking)
        app.content = None
        with mock.patch.object(content, "check", check), mock.patch.object(app, "content_seen", (None, 0)):
            app.watch_content(["a"])
            until(lambda: begun)
            app.watch_content(None)  # F1 25 starts
            until(lambda: not app.checking)
            self.assertIsNone(app.content)
            app.watch_content(["a"])  # and closes
            until(lambda: app.content)
        self.assertEqual(how, [True, False])

    def test_a_mistake_in_the_lobby_check_stops_nothing(self):
        seen = []
        with (
            mock.patch.object(type(self.host.link), "_look_at_lobby", side_effect=TypeError("oops")),
            mock.patch.object(type(self.host), "log_error", lambda _, exc: seen.append(str(exc))),
        ):
            until(lambda: seen)
            self.race()
            self.same(lambda s: s["index"] == 1)
        self.assertEqual(set(seen), {"oops"})

    def test_old_seasons_with_the_games_own_cars(self):
        self.host.do("close", {})
        self.host.do("new", dict(host="Ann", first=2017))
        until(lambda: self.state(self.host))
        self.guest.do("close", {})
        self.guest.do("join", dict(code=self.view(self.host)["invite"], name="Ben"))
        until(lambda: self.state(self.guest))
        self.race(stock=True, order=["guest", "host"])
        self.same(lambda s: s["index"] == 1)
        self.race(stock=True, order=["host", "guest"])
        self.same(lambda s: s["round"] == 2)
        self.assertEqual(self.state(self.host)["results"]["host"]["points"], 25)
        self.host.do("start_game", {})
        self.assertEqual(self.started, ["steam"])
        self.guest.do("cars", dict(cars="swofty"))
        self.same(lambda s: s.get("cars") == "swofty")
        self.host.do("start_game", {})
        self.assertNotEqual(self.started[-1], "steam")

    def test_a_host_who_comes_back_hears_about_the_friends_game(self):
        until(lambda: self.view(self.host)["status"].get("guest"))
        career_id = self.host.link.item["id"]
        self.host.settings["port"] = self.host.link.port
        self.host.do("close", {})
        until(lambda: not self.guest.link.connected)
        self.host.do("open", dict(id=career_id))
        until(lambda: self.state(self.host))
        until(lambda: self.view(self.host)["status"].get("guest"), 20)

    def test_a_forgotten_question_is_not_a_no(self):
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        self.host.do("undo", {})
        self.same(lambda s: s["votes"].get("host") == ["undo"])
        self.guest.do("upgrade", dict(dept="aero"))
        until(lambda: any("Ask again" in t for t in self.said(self.host)))
        self.assertFalse([t for t in self.said(self.host) if "said no" in t])

    def test_returning_from_a_winter_save(self):
        old = json.loads(json.dumps(self.host.link.snap))
        old["state"].update(phase="winter")
        with mock.patch.object(self.host.link, "snap", old):
            self.host.link.take(old | dict(version=old["version"] + 1, state=old["state"] | dict(events=3, phase="weekend")))

    def test_telemetry_through_another_program_is_on(self):
        now = dict(line="", on=True, port=20777, format="2026", local=True, locked=False)
        for rivals, on in ((["SimHub.exe"], True), ([], False)):
            with mock.patch.object(pc, "telemetry", lambda: now), mock.patch.object(pc, "udp_rivals", lambda port: rivals):
                self.assertEqual(self.guest.view()["pc"]["telemetry"], on)

    def test_qualifying_driven_before_the_sprint_was_agreed_is_kept(self):
        self.host.do("close", {})
        self.host.do("new", dict(host="Ann", first=2026))
        until(lambda: self.state(self.host))
        self.guest.do("close", {})
        self.guest.do("join", dict(code=self.view(self.host)["invite"], name="Ben"))
        until(lambda: self.state(self.guest))
        for n in (1, 2):
            self.both("simulate")
            self.same(lambda s: s["events"] == n)
        self.assertEqual(career.session(self.state(self.host)), "sprint_qualifying")
        self.race(self.host, kind=8)
        until(lambda: self.view(self.host)["held"])
        self.both("simulate")
        self.same(lambda s: s["events"] == 3)
        self.assertEqual(len(self.view(self.host)["held"]), 1)
        self.both("simulate")
        self.same(lambda s: career.session(s) == "qualifying")
        held = self.view(self.host)["held"]
        self.assertIn("main race", held[0]["notes"][0])
        self.host.do("send_result", dict(uid=held[0]["uid"]))
        until(lambda: self.state(self.guest)["reports"].get("host"))

    # ------------------------------------------------------------ the restart button

    def test_an_old_restart_does_not_close_the_game(self):
        snap = dict(self.guest.link.snap)
        s = json.loads(json.dumps(snap["state"])) | dict(restarts=5, restart_how="game")
        self.guest.link.take(snap | dict(state=s, version=snap["version"] + 1, restart_age=300))
        until(lambda: any("offline" in t for t in self.said(self.guest)))
        self.assertEqual((self.started, self.closed), ([], []))

    def test_modded_cars_restart_through_the_launcher(self):
        self.host.settings["launch_mods"] = "C:\\x\\swofty-launcher.exe"
        self.host.restart_game(dict(year=2016, cars="swofty"))
        self.assertEqual(self.started, ["C:\\x\\swofty-launcher.exe"])
        self.host.restart_game(dict(year=2016))
        self.assertEqual(self.started.pop(), "steam")
        self.host.restart_game(dict(year=2016, cars="swofty"))
        self.assertIn("Press Play", self.said(self.host)[-1])

    def test_restart_needs_both_and_happens_once_on_each_pc(self):
        self.playing = True
        self.race(self.host)
        until(lambda: self.state(self.guest)["reports"])
        self.guest.do("restart", dict(how="game"))
        until(lambda: self.state(self.host)["votes"])
        self.assertEqual(self.started, [])
        self.host.do("restart", dict(how="game"))
        until(lambda: len(self.started) == 2)
        self.same(lambda s: s["restarts"] == 1 and not s["reports"])
        self.assertEqual((len(self.closed), self.started), (2, ["steam", "steam"]))
        self.assertEqual(self.state(self.host)["events"], 0)
        self.race()
        self.same(lambda s: s["index"] == 1)
        self.assertEqual(len(self.started), 2)

    def test_no_means_no(self):
        self.guest.do("restart", dict(how="game"))
        until(lambda: self.state(self.host)["votes"])
        self.host.do("decline", {})
        until(lambda: "Ann said no" in self.said(self.guest))
        self.guest.do("restart", dict(how="game"))
        self.guest.do("cancel", {})
        until(lambda: not self.state(self.host)["votes"])
        self.assertEqual(self.said(self.guest).count("Ann said no"), 1)
        self.assertEqual(self.started, [])

    def test_automatic_yes_and_hotkey(self):
        self.host.do("settings", dict(auto_restart=True))
        self.guest.link.restart_key()
        until(lambda: len(self.started) == 2)
        self.same(lambda s: s["restarts"] == 1)

    def test_lobby_restart_leaves_the_game_open(self):
        self.both("restart", how="lobby")
        until(lambda: any("lobby" in t for t in self.said(self.guest)))
        self.assertEqual((self.started, self.closed), ([], []))

    # ------------------------------------------------------------ when things go wrong

    def test_host_disappears_and_comes_back(self):
        port = self.host.link.port
        career_id = self.host.link.item["id"]
        self.host.do("close", {})
        until(lambda: not self.guest.link.connected)
        with self.assertRaises(Refused):
            self.guest.do("simulate", {})
        self.race(self.guest)  # the guest crosses the line while the host is gone
        self.host.settings["port"] = port
        self.host.do("open", dict(id=career_id))
        until(lambda: self.guest.link.connected, 20)
        until(lambda: self.state(self.host), 20)
        until(lambda: self.state(self.host)["reports"].get("guest"), 20)
        self.race(self.host)
        self.same(lambda s: s["events"] == 1)

    def test_guest_closes_and_returns(self):
        self.guest.do("close", {})
        until(lambda: not self.view(self.host)["online"]["guest"])
        with self.assertRaises(Refused):
            self.guest.do("simulate", {})
        self.host.do("simulate", {})
        self.assertEqual(self.state(self.host)["events"], 0)
        self.guest.do("open", dict(id=self.guest.settings["last"]))
        until(lambda: self.view(self.host)["online"]["guest"])
        self.same(lambda s: s["votes"].get("host"))

    def test_guest_takes_over_when_the_host_pc_is_gone(self):
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        copy = until(lambda: next((self.folder / "guest/copies").glob("*.sqlite"), None))
        until(lambda: network_events(copy) == 1)
        career_id = self.guest.link.item["id"]
        self.host.do("close", {})
        self.guest.do("close", {})
        self.guest.do("take_over", dict(id=career_id))
        until(lambda: self.state(self.guest))
        self.assertEqual(self.state(self.guest)["events"], 1)
        s = self.state(self.guest)
        self.assertEqual((self.view(self.guest)["role"], self.view(self.guest)["state"]["me"]), ("host", "guest"))
        self.assertEqual(s["players"], dict(host="Ann", guest="Ben"))
        # The old host's PC comes back and joins with the new code, still as the same driver.
        self.host.do("join", dict(code=self.view(self.guest)["invite"], name="Ann"))
        until(lambda: self.state(self.host))
        self.assertEqual(self.view(self.host)["state"]["me"], "host")
        self.assertEqual(self.state(self.host)["players"], dict(host="Ann", guest="Ben"))
        self.race(order=["guest", "host"])
        self.same(lambda s: s["events"] == 2)
        self.assertEqual(self.state(self.host)["results"]["guest"]["points"], 25)
        self.guest.do("restore", dict(version=1))
        self.same(lambda s: s["events"] == 0)
        with self.assertRaises(Refused):
            self.host.do("restore", dict(version=2))

    def test_backup_becomes_a_new_save(self):
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        self.both("simulate")
        self.same(lambda s: s["events"] == 2)
        career_id = self.host.link.item["id"]
        self.host.do("close", {})
        files = self.host.view()["careers"][0]["backups"]
        self.assertEqual(len(files), 2)
        self.host.do("restore_file", dict(id=career_id, file=files[1]["file"]))
        self.assertEqual(until(lambda: self.state(self.host))["events"], 1)
        with self.assertRaises(Refused):
            self.host.do("restore_file", dict(id=career_id, file="..\\..\\settings.json"))

    def test_the_wrong_backup_is_no_dead_end(self):
        for n in range(1, 4):
            self.both("simulate")
            self.same(lambda s: s["events"] == n)
        career_id = self.host.link.item["id"]
        self.host.do("rename", dict(name="Anna"))  # after the last backup
        for _ in range(2):  # the oldest one, twice
            self.host.do("close", {})
            files = self.host.view()["careers"][0]["backups"]
            self.host.do("restore_file", dict(id=career_id, file=files[-1]["file"]))
            self.assertEqual(until(lambda: self.state(self.host))["events"], 1)
        self.host.do("close", {})
        files = [f["file"] for f in self.host.view()["careers"][0]["backups"]]
        self.assertEqual(len(files), len(set(files)))
        self.host.do("restore_file", dict(id=career_id, file=files[0]))
        s = until(lambda: self.state(self.host))
        self.assertEqual((s["events"], s["players"]["host"]), (3, "Anna"))

    def test_leaving_out_a_weekend_can_be_taken_back(self):
        self.both("skip")
        self.same(lambda s: s["round"] == 2)
        self.assertEqual(self.view(self.guest)["state"]["latest"]["source"], "skipped")
        self.both("undo")
        self.same(lambda s: s["round"] == 1 and s["latest"] is None)

    def test_only_the_host_waits_for_the_friend(self):
        from types import SimpleNamespace

        from coop.__main__ import in_use

        gone = SimpleNamespace(last_seen=-1e9)
        until(lambda: self.view(self.guest)["online"]["host"])
        self.assertTrue(in_use(self.host, gone))
        self.assertFalse(in_use(self.guest, gone))
        self.playing = True
        self.assertTrue(in_use(self.guest, gone))
        self.playing = False
        self.guest.do("close", {})
        until(lambda: not self.view(self.host)["online"]["guest"])
        self.assertFalse(in_use(self.host, gone))

    def test_the_restart_key_before_the_friend_answers(self):
        with mock.patch.object(self.guest.link, "snap", None):
            self.guest.link.restart_key()
        self.assertIn("Still connecting", " ".join(self.said(self.guest)))

    def test_a_copy_that_fails_is_told_and_not_repeated_all_the_time(self):
        link, asked = self.guest.link, []
        request = link._request

        def broken(op, *rest):
            if op != "mirror":
                return request(op, *rest)
            asked.append(1)
            raise OSError(28, "No space left")

        until(lambda: self.quiet(link))  # a copy that is still busy would undo the next step
        with mock.patch.object(link, "_request", broken):
            link.mirrored = None
            until(lambda: len(asked) >= 4)
            until(lambda: any("Is the disk full" in t for t in self.said(self.guest)))
            with mock.patch.object(app_module, "COPY_EVERY", 60):
                time.sleep(1)  # the copy that is busy now
                count = len(asked)
                for _ in range(20):
                    link._copy()
                self.assertLessEqual(len(asked), count + 1)

    def test_a_copy_goes_on_where_it_stopped(self):
        link = self.guest.link
        copy = self.folder / "guest/copies" / f"{link.item['id']}.sqlite"
        until(copy.is_file)
        for damage in (None, b"not a save", b""):
            with self.subTest(damage=damage):
                if damage is not None:
                    until(lambda: self.quiet(link))
                    copy.write_bytes(damage)
                    copy.with_suffix(".new").write_bytes(damage)
                asked, request = [], link._request

                def shaky(op, *rest):
                    if op == "mirror":
                        asked.append(rest)
                        if len(asked) % 5 == 1:
                            raise ConnectionError
                    return request(op, *rest)

                with mock.patch.object(link, "_request", shaky), mock.patch.object(store, "PIECE", 8000):
                    events = self.state(self.host)["events"]
                    self.both("simulate")
                    self.same(lambda s: s["events"] == events + 1)
                    link.mirrored = None
                    until(lambda: self.quiet(link))
                self.assertEqual(store.Store(copy).verify().end(), self.host.link.server.store.end())

    @staticmethod
    def quiet(link):
        return link.snap and link.mirrored == link.snap["version"]

    def test_opening_waits_until_closing_is_done(self):
        import threading

        link, career_id = self.host.link, self.host.link.item["id"]
        self.host.settings["port"] = link.port  # the same port again, as in real life
        stop, begun = link.stop, threading.Event()

        def slowly():
            begun.set()
            threading.Event().wait(0.5)
            stop()

        with mock.patch.object(link, "stop", slowly):
            closing = threading.Thread(target=self.host.do, args=("close", {}))
            closing.start()
            begun.wait(5)
            self.host.do("open", dict(id=career_id))
            closing.join()
        until(lambda: self.view(self.host)["connected"])
        self.assertIsNot(self.host.link, link)

    def test_a_path_with_quotes(self):
        self.host.do("settings", dict(launch='"C:\\Windows\\System32\\whoami.exe"'))
        self.assertEqual(self.host.settings["launch"], "C:\\Windows\\System32\\whoami.exe")
        self.host.do("settings", dict(launch=" Steam "))
        self.assertEqual(self.host.settings["launch"], "steam")

    def test_a_click_for_an_older_moment_is_refused(self):
        at = self.view(self.host)["at"]
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        with self.assertRaisesRegex(Refused, "moved on"):
            self.host.do("simulate", dict(at=at))

    def test_both_click_at_the_same_time(self):
        import threading

        for _ in range(4):
            before = self.state(self.host)["events"]
            jobs = [threading.Thread(target=a.do, args=("simulate", {})) for a in (self.host, self.guest)]
            [j.start() for j in jobs]
            [j.join() for j in jobs]
            self.same(lambda s: s["events"] == before + 1)

    def test_bad_input(self):
        for op, p in (("nonsense", {}), ("open", dict(id="x")), ("new", {}), ("join", dict(code="F1-x")), ("settings", dict(port="80")), ("settings", dict(launch="C:\\nothing.exe")), ("send_result", {})):
            with self.subTest(op=op), self.assertRaises(Refused):
                self.host.do(op, p)

    def test_a_damaged_save_is_explained(self):
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)
        item = self.host.link.item
        self.host.do("close", {})
        path = self.folder / "host/careers" / item["folder"].replace("\\", "/").rsplit("/", 1)[1] / "career.sqlite"
        for extra in path.parent.glob("career.sqlite-*"):
            extra.unlink()
        path.write_bytes(b"\0" * 9000)
        with self.assertRaisesRegex(Refused, "damaged"):
            self.host.do("open", dict(id=item["id"]))
        self.host.do("restore_file", dict(id=item["id"], file=self.host.view()["careers"][0]["backups"][0]["file"]))
        self.assertEqual(until(lambda: self.state(self.host))["events"], 1)

    def test_a_file_that_is_held_for_a_moment(self):
        """Windows says so when a virus scanner looks at a new file."""
        real, held = app_module.os.replace, []

        def busy(part, target):
            if len(held) < 3:
                held.append(target)
                raise PermissionError(13, "Access is denied")
            real(part, target)

        with mock.patch.object(app_module.os, "replace", busy):
            self.host.settings["name"] = "Zoe"
            self.host.save()
        self.assertEqual(json.loads((self.host.home / "settings.json").read_text("utf-8"))["name"], "Zoe")

    def test_a_full_disk_does_not_stop_the_app_from_opening(self):
        home = self.folder / "full"
        home.mkdir()
        (home / "settings.json").write_text('{"name": "Ann"}')
        with mock.patch.object(app_module, "write_json", side_effect=OSError(28, "No space left")):
            app = app_module.App(home, sounds=False, everyone=False)
        self.addCleanup(app.stop)
        self.assertEqual(app.settings["name"], "Ann")

    def test_damaged_settings_are_kept_aside(self):
        home = self.folder / "odd"
        home.mkdir()
        (home / "settings.json").write_text("{broken")
        app = app_module.App(home, sounds=False, everyone=False)
        self.addCleanup(app.stop)
        self.assertEqual(app.settings["careers"], [])
        self.assertTrue((home / "settings.damaged").is_file())
        app.settings["name"] = "Ann"
        app.save()
        for _ in range(2):  # the second time only the spare file still has the name
            again = app_module.App(home, sounds=False, everyone=False)
            self.addCleanup(again.stop)
            self.assertEqual(again.settings["name"], "Ann")
            (home / "settings.json").write_bytes(bytes(300))
        self.assertIn("damaged", self.said(again)[0])

    # ------------------------------------------------------------ easy setup

    def test_the_code_is_short_and_enough(self):
        self.assertLess(len(self.code), 36)
        self.assertEqual(self.guest.entry(self.guest.settings["last"])["addresses"], [])
        until(lambda: self.view(self.host)["way"] == self.view(self.guest)["way"] == "direct")
        with self.assertRaises(Refused):
            self.host.do("open_port", {})

    def test_other_ways_to_connect(self):
        self.guest.do("close", {})
        self.host.do("direct", dict(on=True))
        until(lambda: self.state(self.host))
        code = self.view(self.host)["invite"]
        self.assertGreater(len(code), 60)
        self.broker.close()  # the meeting point is gone
        self.guest.do("join", dict(code=code, name="Ben"))
        until(lambda: self.state(self.guest))
        self.both("simulate")
        self.same(lambda s: s["events"] == 1)

    def test_a_wrong_code_is_explained(self):
        from coop import network

        self.guest.do("close", {})
        with self.assertRaisesRegex(Refused, "isn't open"):
            self.guest.do("join", dict(code=network.short_invite(bytes(11)), name="Ben"))
        self.assertIsNone(self.guest.link)

    def test_telemetry_turns_itself_on_once(self):
        file = self.folder / "game.xml"
        off = b'<a><udp enabled="false" broadcast="false" ip="127.0.0.1" port="20777" format="2025" /></a>'
        file.write_bytes(off)
        with mock.patch.object(pc, "telemetry_file", lambda: file):
            self.host.settings["telemetry_port"] = 20777
            self.playing = True
            self.host.auto_telemetry()
            self.assertEqual(file.read_bytes(), off)  # never while the game runs
            self.playing = False
            until(lambda: pc.telemetry()["on"])
            until(lambda: self.host.settings["telemetry_before"] or self.guest.settings["telemetry_before"])
            owner = self.host if self.host.settings["telemetry_before"] else self.guest
            owner.do("telemetry_restore", {})
            self.assertEqual(file.read_bytes(), off)
            owner.telemetry_tried = False
            owner.auto_telemetry()
            self.assertEqual(file.read_bytes(), off)  # the player wanted it off

    def test_a_zip_for_the_friend(self):
        from zipfile import ZipFile

        root, desk = self.folder / "app", self.folder / "desk"
        for name in ("F1 Co-op.cmd", "README.md", "SEASONS.md", "notes.txt", "coop/a.py", "coop/__pycache__/a.pyc", "runtime/pythonw.exe"):
            (root / name).parent.mkdir(parents=True, exist_ok=True)
            (root / name).write_text(name)
        desk.mkdir()
        shown = []
        with mock.patch.object(app_module, "ROOT", root), mock.patch.object(pc, "desktop", lambda: desk), mock.patch.object(pc, "show_file", shown.append):
            self.host.do("make_zip", {})
            with ZipFile(shown[0]) as made:
                names = made.namelist()
                (root / "invite.txt").write_bytes(made.read("F1 Co-op/invite.txt"))
            self.assertEqual(sorted(names), sorted(set(names)))
            self.assertEqual({n.removeprefix("F1 Co-op/") for n in names}, {"F1 Co-op.cmd", "README.md", "SEASONS.md", "coop/a.py", "runtime/pythonw.exe", "invite.txt"})
            new = self.app("new")
            self.assertEqual(new.view()["invited"], self.code)
            self.guest.do("close", {})
            new.do("join", dict(code=new.view()["invited"], name="Ben"))
            until(lambda: self.state(new))
            self.assertEqual(new.view()["invited"], "")

    def test_settings_survive(self):
        saved = json.loads((self.folder / "guest/settings.json").read_text("utf-8"))
        self.assertEqual((saved["name"], len(saved["careers"])), ("Ben", 1))


def network_events(path):
    from coop.store import Store

    try:
        return Store(path).read()["state"]["events"]
    except OSError:
        return None


if __name__ == "__main__":
    unittest.main()
