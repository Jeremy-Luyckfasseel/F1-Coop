"""Reading finished sessions from the game's telemetry."""

from pathlib import Path
import socket
import unittest

from coop import career, live
from coop.career import Refused

from .helpers import both, packets, until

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

    def test_a_session_the_game_simulated(self):
        s = career.new("T", "Ann", "Ben")
        reader = live.Reader()
        for data in packets(s, "host"):
            reader.feed(data)
        game = reader.feed((REAL / "race-simulated-classification.bin").read_bytes())
        self.assertTrue(game["session"]["simulated"])
        self.assertIn("simulated", live.right_session("race", game["session"])[0])
        self.assertIsNone(reader.feed(packets(s, "host")[0]))

    def test_every_order_of_packets_works(self):
        import itertools

        s = career.new("T", "Ann", "Ben")
        for mix in itertools.permutations(packets(s, "host")):
            self.assertIsNotNone(finished(mix))


if __name__ == "__main__":
    unittest.main()
