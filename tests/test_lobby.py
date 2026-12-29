"""Seeing that the lobby is wrong before the race counts."""

import struct
import unittest

from coop import career, live, lobby

from .helpers import both, lap_packet, packets


def seats(teams, ready=(), fmt=2026, ai=0):
    """The game's packet about who is in the lobby."""
    size = live.SEAT[fmt].size
    out = b""
    for i, team in enumerate(teams):
        out += live.SEAT[fmt].pack(0, team, 1 if i in ready else 0)
    out += live.SEAT[fmt].pack(1, live.OWN.index("haas"), 0) * ai
    count = len(teams) + ai
    out += bytes(size) * ((live.SIZES[fmt][9] - 30) // size - count)
    return live.HEADER.pack(fmt, 25, 1, 0, 1, 9, 0, 0, 0, 0, 0, 255) + bytes([count]) + out


def session(raw, **settings):
    """The session packet with some of the lobby's settings filled in."""
    raw = bytearray(raw)
    at = live.SETTINGS | dict(online=125, ai=640, equal=679, track=7)
    for key, value in settings.items():
        raw[live.HEADER.size + at[key]] = value
    return bytes(raw)


def reader(s, who="host", settings=None, **options):
    out = live.Reader()
    first, second, _ = packets(s, who, uid=77, stock=True, **options)
    out.feed(session(first, **(dict(online=1) | (settings or {}))))
    out.feed(second)
    out.feed(lap_packet(s, who, ["host", "guest"], 77))
    return out


class InTheLobby(unittest.TestCase):
    def setUp(self):
        self.s = career.new("T", "Ann", "Ben", 2018)
        self.s["seats"] = {"host": ["ferrari", 0], "guest": ["haas", 1]}

    def look(self, *packet):
        out = live.Reader()
        for one in packet:
            out.feed(one)
        return lobby.look(self.s, "host", out)

    def test_the_layout_fills_the_packet(self):
        for fmt, sizes in live.SIZES.items():
            self.assertEqual((sizes[9] - 30) % live.SEAT[fmt].size, 0)

    def test_the_right_cars(self):
        need = lobby.wanted(self.s)
        for teams in ([need["host"], need["guest"]], [need["guest"], need["host"]]):
            self.assertEqual(self.look(seats(teams, ready=[0])), dict(where="lobby", players=2, ready=1, problems=[], hints=[]))
            self.assertEqual(self.look(seats(teams, fmt=2025))["problems"], [])

    def test_the_wrong_car_is_named(self):
        need = lobby.wanted(self.s)
        said = self.look(seats([need["host"], need["host"]]))["problems"]
        self.assertEqual(len(said), 1)
        self.assertIn("Ben takes", said[0])

    def test_the_wrong_year(self):
        said = self.look(seats([476, 477]))["problems"]
        self.assertEqual(said, ["The lobby has the 2026 cars. This year needs the 2025 cars."])

    def test_the_2026_cars_in_the_older_format(self):
        self.s = career.new("T", "Ann", "Ben", 2026)
        need = lobby.wanted(self.s)
        self.assertEqual(self.look(seats([n - 256 for n in need.values()], fmt=2025))["problems"], [])
        self.assertIn("needs the 2026 cars", self.look(seats([0, 1], fmt=2025))["problems"][0])

    def test_still_choosing_is_fine(self):
        need = lobby.wanted(self.s)
        for teams in ([need["host"]], [need["host"], 65535], [255, 255]):
            self.assertEqual(self.look(seats(teams))["problems"], [])

    def test_ai_drivers_are_not_players(self):
        need = lobby.wanted(self.s)
        self.assertEqual(self.look(seats(need.values(), ai=18))["players"], 2)
        self.assertIn("3 players", self.look(seats([1, 2, 3]))["problems"][0])

    def test_the_lobby_packet_does_not_end_a_session(self):
        r = reader(self.s)
        self.assertIsNotNone(r.positions())
        r.feed(seats([1, 2]))
        self.assertIsNotNone(r.positions())


class InTheSession(unittest.TestCase):
    def setUp(self):
        self.s = career.new("T", "Ann", "Ben", 2018)

    def problems(self, who="host", **options):
        now = lobby.look(self.s, who, reader(self.s, who, **options))
        return now["problems"] + now["hints"]

    def test_nothing_to_say_when_all_is_right(self):
        for year in career.seasons.YEARS:
            for by in ("pace", "name"):
                self.s = career.new("T", "Ann", "Ben", year, stand_ins=by)
                for who in career.PLAYERS:
                    with self.subTest(year=year, by=by, who=who):
                        self.assertEqual(self.problems(who, kind=8, weekend=[8, 15, 16, 13]), [])

    def test_playing_alone_is_nobodys_business(self):
        self.assertIsNone(lobby.look(self.s, "host", reader(self.s, settings=dict(online=0), ai=("guest",))))

    def test_a_race_with_others_is_nobodys_business(self):
        third = next(d for d in career.grid(self.s) if d not in career.PLAYERS)
        r = reader(self.s, track=9)
        r.humans.add(list(career.grid(self.s)).index(third))
        self.assertIsNone(lobby.look(self.s, "host", r))

    def test_the_games_own_order_of_a_sprint_weekend(self):
        for year in (2021, 2022, 2023, 2024, 2025, 2026):
            s = career.new("T", "Ann", "Ben", year)
            s["round"] = next(i for i in range(1, 25) if "sprint" in career.seasons.sessions(year, i))
            order, driven = career.seasons.sessions(year, s["round"]), set()
            for kind, name in ((13, "sprint_qualifying"), (15, "sprint"), (8, "qualifying"), (16, "race")):
                s["index"] = next(i for i, k in enumerate(order) if k not in driven)
                driven.add(name)
                with self.subTest(year=year, kind=kind):
                    said = lobby.look(s, "host", reader(s, kind=kind, weekend=[13, 15, 8, 16]))
                    self.assertEqual((said["problems"], said["hints"]), ([], []))

    def test_a_car_the_game_made_up(self):
        for number in (41, 104):
            self.assertIn("another car, but", " ".join(self.problems(teams={"host": number})))

    def test_the_sprint_in_a_lobby_of_its_own(self):
        s = career.new("T", "Ann", "Ben", 2021)
        s["round"] = next(i for i in range(1, 25) if "sprint" in career.seasons.sessions(2021, i))
        both(s, "simulate")
        self.assertEqual(career.session(s), "sprint")
        said = lobby.look(s, "host", reader(s, kind=15, weekend=[15]))
        self.assertEqual((said["problems"], said["hints"]), ([], []))

    def test_two_people_on_a_lan(self):
        self.assertEqual(self.problems(settings=dict(online=0), weekend=[8, 15]), [])
        self.assertIn("Equal performance", self.problems(settings=dict(online=0, equal=1), weekend=[8, 15])[0])

    def test_the_results_screen_is_not_the_next_session(self):
        r = reader(self.s, weekend=[8, 15])
        r.feed(packets(self.s, "host", uid=77, stock=True, weekend=[8, 15])[2])
        both(self.s, "simulate")  # it counted, so the career waits for the race
        self.assertIsNotNone(r.positions())
        self.assertIsNone(lobby.look(self.s, "host", r))

    def test_what_can_be_wrong(self):
        other = lobby.wanted(self.s)["host"] % 9 + 1
        for words, options in {
            "but the round is at Melbourne": dict(track=11),
            "Equal performance is on": dict(settings=dict(equal=1)),
            "no qualifying": dict(weekend=[15]),
            "no race": dict(weekend=[8]),
            "You drive": dict(teams={"host": other}),
            "Ben drives": dict(teams={"guest": other}),
            "Your friend isn't": dict(ai=("guest",)),
            "waiting for qualifying": dict(kind=15),
        }.items():
            with self.subTest(words):
                self.assertIn(words, " ".join(self.problems(**options)))

    def test_the_suggested_ai_level(self):
        career.apply(self.s, "host", "ai", dict(level=80))
        level = career.ai_level(self.s)
        self.assertEqual(self.problems(settings=dict(ai=level), weekend=[8, 15]), [])
        self.assertIn(f"suggests {level}", self.problems(settings=dict(ai=level + 3), weekend=[8, 15])[0])

    def test_settings_that_changed_since_the_last_race(self):
        self.s["lobby"] = dict(damage=2, safety_car=1, length=3)
        same = dict(damage=2, safety_car=1, length=3)
        both(self.s, "simulate")
        self.assertEqual(self.problems(settings=same), [])
        said = self.problems(settings=same | dict(damage=0, safety_car=3))
        self.assertEqual(said, ["Not the same as in your last race: car damage, safety car."])

    def test_the_settings_of_a_race_are_remembered(self):
        s = self.s
        both(s, "simulate")
        for who in career.PLAYERS:
            r = live.Reader()
            first, second, last = packets(s, who, stock=True, uid=9)
            r.feed(session(first, online=1, damage=2, safety_car=1))
            r.feed(second)
            game = r.feed(last)
            rows, notes = live.match(game, career.context(s), career.grid(s), who)
            career.apply(s, who, "report", dict(context=career.context(s), source="game", uid=f"{who}-1",
                                                rows=rows, notes=notes, lobby=game["session"]["settings"]))
        self.assertEqual((s["round"], s["lobby"]["damage"], s["lobby"]["safety_car"]), (2, 2, 1))

    def test_settings_the_two_pcs_see_differently_are_not_compared(self):
        s = self.s
        for who, damage in (("host", 2), ("guest", 1)):
            rows = [dict(driver=d, position=i, status="finished", laps=1, best_ms=9, time_ms=9, penalty_s=0) for i, d in enumerate(career.grid(s), 1)]
            if who == "host":
                both(s, "simulate")
            career.apply(s, who, "report", dict(context=career.context(s), source="game", uid=who + "-1", rows=rows, notes=[], lobby=dict(damage=damage, length=3)))
        self.assertEqual(s["lobby"], dict(length=3))

    def test_a_packet_that_does_not_say_is_not_compared(self):
        self.s["lobby"] = dict(damage=2)
        self.assertEqual(self.problems(weekend=[8, 15]), [])


if __name__ == "__main__":
    unittest.main()
