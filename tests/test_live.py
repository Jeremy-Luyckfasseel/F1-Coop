"""Reading finished sessions from the game's telemetry."""

import itertools
from pathlib import Path
import socket
import unittest

from coop import career, live, pc
from coop.career import Refused

from .helpers import both, lap_packet, packets, until

REAL = Path(__file__).parent / "packets"


def finished(all_packets):
    reader, out = live.Reader(), None
    for packet in all_packets:
        out = reader.feed(packet) or out
    return out


def match(s, who="host", **options):
    game = finished(packets(s, who, **options))
    return live.match(game, career.context(s), career.grid(s), who)


class RealPackets(unittest.TestCase):
    def test_a_recorded_2016_qualifying(self):
        s = career.new("T", "Ann", "Ben")
        raw = [(REAL / f"quali-{n}.bin").read_bytes() for n in ("session", "participants", "classification")]
        game = finished(raw)
        self.assertEqual(live.KINDS[game["session"]["type"]], "qualifying")
        self.assertEqual(len(game["cars"]), 22)
        # The recording has one human. Make the other seat's AI the friend, as in a real lobby.
        me = next(c for c in game["cars"] if c["index"] == game["player"])
        me["human"] = True
        mate = next(c for c in game["cars"] if c["team"] == me["team"] and c is not me)
        mate["human"] = True
        teams = {t: drivers for t, drivers in career.seasons.lineup(2016, 1).items()}
        named = [c for c in game["cars"] if not c["human"]]
        absent = next(t for t, pair in teams.items() if not any(live.same_driver(d, c["name"]) for d in pair for c in named))
        s["seats"] = {"host": [absent, 0], "guest": [absent, 1]}
        rows, _ = live.match(game, career.context(s) | dict(track=game["session"]["track"]), career.grid(s), "host")
        career.valid_rows(s, rows)


class Matching(unittest.TestCase):
    def setUp(self):
        self.s = career.new("T", "Ann", "Ben")

    def race(self):
        both(self.s, "simulate")
        return self.s

    def test_every_year_matches_without_questions(self):
        for year in career.seasons.YEARS:
            s = career.new(first=year)
            both(s, "simulate")
            for who in career.PLAYERS:
                with self.subTest(year=year, who=who):
                    order = sorted(career.grid(s))
                    rows, notes = match(s, who, order=order)
                    self.assertEqual(notes, [])
                    self.assertEqual([r["driver"] for r in rows], order)
                    career.valid_rows(s, rows)

    def test_both_pcs_agree(self):
        s = self.race()
        rows = {w: match(s, w, order=["guest", "host"])[0] for w in career.PLAYERS}
        self.assertEqual(career.essence(rows["host"]), career.essence(rows["guest"]))

    def test_sprint_weekend_sessions_are_told_apart(self):
        s = career.new(first=2026)
        both(s, "simulate")
        both(s, "simulate")
        for kind in ("sprint_qualifying", "sprint", "qualifying", "race"):
            self.assertEqual(career.session(s), kind)
            self.assertEqual(match(s)[1], [])
            if kind == "sprint":
                with self.assertRaises(Refused):
                    match(s, kind=16)
            both(s, "simulate")

    def test_a_lobby_with_the_games_own_cars_and_made_up_drivers(self):
        for year, by in itertools.product(career.seasons.YEARS, ("pace", "name")):
            s = career.new(first=year, stand_ins=by)
            s["seats"] = {"host": ["ferrari", 1], "guest": ["haas", 0]}
            both(s, "simulate")
            order = sorted(career.grid(s), reverse=True)
            seen = {}
            for who in career.PLAYERS:
                with self.subTest(year=year, who=who, by=by):
                    rows, notes = match(s, who, order=order, stock=True)
                    self.assertEqual(notes, [])
                    career.valid_rows(s, rows)
                    teams = [career.grid(s)[r["driver"]]["team"] for r in rows]
                    self.assertEqual(teams, [career.grid(s)[d]["team"] for d in order])
                    seen[who] = rows
            self.assertEqual(career.essence(seen["host"]), career.essence(seen["guest"]))

    def test_the_wrong_car_in_a_lobby_is_noticed(self):
        s = self.race()
        data = packets(s, "host", stock=True)
        s["seats"]["host"] = ["mercedes", 0]
        _, notes = live.match(finished(data), career.context(s), career.grid(s), "host")
        self.assertIn("You drove another team's car", " ".join(notes))

    def test_wrong_session_or_circuit_never_counts(self):
        for options in (dict(track=7), dict(kind=15), dict(kind=5), dict(kind=18), dict(kind=1)):
            with self.subTest(options), self.assertRaises(Refused):
                match(self.s, **options)

    def test_friend_who_left_needs_a_look(self):
        rows, notes = match(self.race(), ai=("guest",))
        self.assertIn("AI finished it", " ".join(notes))
        career.valid_rows(self.s, rows)

    def test_watching_is_not_driving(self):
        with self.assertRaises(Refused):
            match(self.s, ai=("host",))

    def test_a_player_who_left_early_is_still_that_player(self):
        s = self.race()
        for gone in career.PLAYERS:
            session, there, result = packets(s, "host", uid=5, order=["guest", "host"])
            away = packets(s, "host", uid=5, ai=(gone,))[1]
            if gone == "host":  # watching after retiring: the header has no car
                result = result[:27] + b"\xff" + result[28:]
                self.assertEqual(live.header(result)[3], 255)
            game = finished([session, there, away, result])
            rows, notes = live.match(game, career.context(s), career.grid(s), "host")
            self.assertEqual([r["driver"] for r in rows[:2]], ["guest", "host"])
            self.assertEqual(len(notes), 1, notes)
            self.assertIn("AI finished it", notes[0])

    def test_a_players_custom_car_does_not_mix_up_the_others(self):
        for year in (2016, 2021, 2025, 2026):
            s = career.new(first=year)
            both(s, "simulate")
            order = sorted(career.grid(s), reverse=True)
            for number in (41, 104, 255, 65535):
                rows, notes = match(s, "host", order=order, stock=True, teams={"host": number})
                with self.subTest(year=year, number=number):
                    self.assertEqual(notes, [])
                    self.assertEqual([career.grid(s)[r["driver"]]["team"] for r in rows], [career.grid(s)[d]["team"] for d in order])

    def test_a_car_counts_for_its_team_when_the_game_has_later_line_ups(self):
        s = career.new(first=2025)
        both(s, "simulate")
        grid = career.grid(s)
        lawson = next(d for d in grid if "Lawson" in d)
        tsunoda = next(d for d in grid if "Tsunoda" in d)
        self.assertEqual((grid[lawson]["team"], grid[tsunoda]["team"]), ("red_bull", "faenza"))
        numbers = {t: n for n, (y, t) in live.GAME_TEAMS.items() if y == 2025}
        rows, notes = match(s, order=[tsunoda], teams={tsunoda: numbers["red_bull"], lawson: numbers["faenza"]})
        self.assertEqual((rows[0]["driver"], notes), (lawson, []))

    def test_a_race_cut_short_needs_a_look(self):
        s = self.race()
        short = {d: dict(laps=3) for d in career.grid(s)}
        self.assertIn("stopped after 3 of 50", " ".join(match(s, extra=short)[1]))

    def test_retirements_and_disqualifications(self):
        s = self.race()
        rows, notes = match(s, extra=dict(host=dict(status=4, laps=9), guest=dict(status=5)))
        by = {r["driver"]: r["status"] for r in rows}
        self.assertEqual((by["host"], by["guest"], notes), ("dnf", "dsq", []))

    def test_names_with_accents(self):
        self.assertTrue(live.same_driver("Nico Hülkenberg", "HULKENBERG"))
        self.assertTrue(live.same_driver("Kimi Räikkönen", "RÄIKKÖNEN"))
        self.assertFalse(live.same_driver("Kevin Magnussen", "RUSSELL"))
        self.assertFalse(live.same_driver("Kevin Magnussen", ""))


class LiveBoard(unittest.TestCase):
    def board(self, s, who, order, **options):
        listener = live.Listener(print, 0)
        self.addCleanup(listener.stop)
        session, cars, _ = packets(s, who, uid=9, **options)
        for data in (session, cars, lap_packet(s, who, order, 9, options.pop("status", None))):
            self.assertEqual(live.header(data)[2], 9)
            listener.reader.feed(data)
        return listener, listener.board(s, who)

    def test_the_years_own_drivers_while_driving(self):
        for year in career.seasons.YEARS:
            s = career.new(first=year)
            s["seats"] = {"host": ["ferrari", 1], "guest": ["haas", 0]}
            both(s, "simulate")
            order = ["guest", *(d for d in career.grid(s) if d != "guest")]
            _, seen = self.board(s, "host", order, stock=True)
            with self.subTest(year=year):
                self.assertEqual(seen["cars"][0]["driver"], "guest")
                self.assertEqual({c["driver"] for c in seen["cars"]}, set(career.grid(s)))
                self.assertEqual(seen["cars"][1]["gap_ms"], 1500)
                if year == 2018:
                    self.assertFalse([c for c in seen["cars"] if "Bortoleto" in c["driver"]])
                    self.assertIn("Madeup", seen["cars"][5]["shown"])

    def test_the_board_and_the_result_name_the_same_drivers(self):
        s = career.new(first=2018)
        both(s, "simulate")
        order = sorted(career.grid(s))
        _, seen = self.board(s, "host", order, stock=True)
        rows, _ = match(s, "host", order=order, stock=True)
        self.assertEqual([c["driver"] for c in seen["cars"]], [r["driver"] for r in rows])

    def test_laps_down_come_from_the_distance(self):
        s = career.new(first=2018)
        both(s, "simulate")
        order = sorted(career.grid(s))
        listener, seen = self.board(s, "host", order, stock=True)
        self.assertEqual({c["down"] for c in seen["cars"]}, {0})
        far = {order[0]: 52_500, order[-1]: 46_000, order[-2]: 31_000}
        listener.reader.feed(lap_packet(s, "host", order, 9, far=dict.fromkeys(order, 50_000) | far))
        down = [c["down"] for c in listener.board(s, "host")["cars"]]
        self.assertEqual((down[1], down[-1], down[-2]), (0, 1, 4))

    def test_the_board_matches_the_result_for_cars_of_the_wrong_team(self):
        s = career.new(first=2018)
        s["seats"] = {"host": ["ferrari", 0], "guest": ["haas", 0]}
        both(s, "simulate")
        numbers = {t: n for n, (y, t) in live.GAME_TEAMS.items() if y == 2025}
        teams = {"host": numbers["williams"], "guest": numbers["mclaren"], "Lewis Hamilton": numbers["ferrari"], "Max Verstappen": numbers["ferrari"]}
        for order in (sorted(career.grid(s)), sorted(career.grid(s), reverse=True)):
            _, seen = self.board(s, "host", order, stock=True, teams=teams)
            rows, notes = match(s, "host", order=order, stock=True, teams=teams)
            self.assertTrue(notes)
            self.assertEqual([c["driver"] for c in seen["cars"]], [r["driver"] for r in rows])

    def test_the_board_goes_away(self):
        s = career.new(first=2018)
        listener, seen = self.board(s, "host", ["host"], stock=True)
        self.assertTrue(seen)
        listener.reader.laps = (listener.reader.laps[0] - 60, listener.reader.laps[1])
        self.assertIsNone(listener.board(s, "host"))
        self.assertIsNone(self.board(s, "host", ["host"], track=99)[1])
        self.assertIsNone(live.Listener.board(listener, s | dict(phase="winter"), "host"))


class Listening(unittest.TestCase):
    def test_garbage_and_repeats(self):
        s = career.new("T", "Ann", "Ben")
        got = []
        listener = live.Listener(got.append, 0)
        listener.start()
        self.addCleanup(listener.stop)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            to = ("127.0.0.1", listener.port)
            good = packets(s, "host")
            for data in (b"", b"x", b"\xff" * 1134, good[0][:-1], b"\x00" * 1500, *good, *good):
                out.sendto(data, to)
            until(lambda: got)
            for data in packets(s, "host"):
                out.sendto(data, to)
            until(lambda: len(got) == 2)
        self.assertEqual(listener.now(), dict(track=0, kind="qualifying"))

    def test_a_used_port_is_explained(self):
        listener = live.Listener(print, 0)
        self.addCleanup(listener.stop)
        with self.assertRaisesRegex(Refused, "Another program"):
            live.Listener(print, listener.port)

    def test_another_program_on_the_same_port_is_named(self):
        import subprocess
        import sys

        code = "import socket,sys; s=socket.socket(2,2); s.bind(('0.0.0.0',0)); print(s.getsockname()[1],flush=True); sys.stdin.read()"
        with subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as job:
            port = int(job.stdout.readline())
            self.assertEqual([n.lower() for n in pc.udp_rivals(port)], [Path(sys.executable).name.lower()])
            job.stdin.close()
        self.assertEqual(pc.udp_rivals(port), [])

    def test_a_session_the_game_simulated(self):
        s = career.new("T", "Ann", "Ben")
        reader = live.Reader()
        for data in packets(s, "host"):
            reader.feed(data)
        game = reader.feed((REAL / "race-simulated-classification.bin").read_bytes())
        self.assertTrue(game["session"]["simulated"])
        self.assertIn("simulated", live.right_session("race", game["session"])[0])
        self.assertIsNone(reader.feed(packets(s, "host")[0]))

    def test_packets_without_a_session_number(self):
        s = career.new("T", "Ann", "Ben")
        session, cars, result = packets(s, "host")
        nameless = [p[:7] + bytes(8) + p[15:] for p in (session, cars, result)]
        self.assertEqual(live.header(nameless[2])[2], 0)
        reader = live.Reader()
        for data in (session, cars, *nameless[:2]):  # menus don't wipe the session
            self.assertIsNone(reader.feed(data))
        self.assertIsNotNone(reader.feed(result))
        self.assertIsNone(reader.feed(nameless[2]))  # the same result again

    def test_every_order_of_packets_works(self):
        import itertools

        s = career.new("T", "Ann", "Ben")
        for mix in itertools.permutations(packets(s, "host")):
            self.assertIsNotNone(finished(mix))


if __name__ == "__main__":
    unittest.main()
