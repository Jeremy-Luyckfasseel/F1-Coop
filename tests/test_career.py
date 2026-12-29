"""The rules: seats, results, points, upgrades, contracts and moving from 2016 to 2026."""

import copy
import unittest

from coop import career, seasons
from coop.career import Refused, apply

from .helpers import agree, both, report, results


def start(year=2016, **options):
    return career.new("Test", "Ann", "Ben", year, options.pop("last", 2026), **options)


def play(s, order=None, **changes):
    return agree(s, results(s, order, **changes))


class Seats(unittest.TestCase):
    def test_same_team_or_different_teams(self):
        s = start()
        self.assertEqual(s["seats"], {"host": ["williams", 0], "guest": ["williams", 1]})
        apply(s, "guest", "seat", dict(team="ferrari", slot=1))
        cars = career.grid(s)
        self.assertEqual(cars["guest"]["original"], "Kimi Räikkönen")
        self.assertNotIn("Kimi Räikkönen", cars)
        self.assertIn("Valtteri Bottas", cars)
        self.assertEqual(len(cars), 22)

    def test_a_seat_has_one_driver(self):
        s = start()
        for team, slot in (("williams", 1), ("audi", 0), ("williams", 2), (None, 0), ("ferrari", True)):
            with self.subTest(team=team, slot=slot), self.assertRaises(Refused):
                apply(s, "host", "seat", dict(team=team, slot=slot))

    def test_seats_lock_after_the_first_session(self):
        s = start()
        play(s)
        s["events"] = 1
        with self.assertRaises(Refused):
            apply(s, "host", "seat", dict(team="ferrari", slot=0))


class Results(unittest.TestCase):
    def test_counts_once_both_agree(self):
        s = start()
        rows = results(s, ["guest", "host"])
        self.assertIsNone(apply(s, "host", "report", report(s, rows)))
        self.assertEqual(s["index"], 0)
        event = apply(s, "guest", "report", report(s, rows))
        self.assertEqual(event["rows"][0]["driver"], "guest")
        self.assertEqual((s["index"], s["reports"]), (1, {}))

    def test_a_typed_result_matches_the_same_order_from_the_game(self):
        s = start()
        game = results(s, ["guest", "host"], host=dict(penalty_s=5))
        typed = [dict(r, laps=0, penalty_s=0, time_ms=0, best_ms=0) for r in game]
        for first, second in (("typed", "game"), ("game", "typed")):
            t = copy.deepcopy(s)
            rows = dict(typed=typed, game=game)
            apply(t, "host", "report", report(t, rows[first], source=first))
            event = apply(t, "guest", "report", report(t, rows[second], source=second))
            self.assertEqual((event["source"], event["rows"][1]["laps"]), ("game", 50))
        for change in (dict(host=dict(status="dnf")), dict(host=dict(best_ms=1))):
            t = copy.deepcopy(s)
            other = [dict(r, **change.get(r["driver"], {})) for r in typed]
            apply(t, "host", "report", report(t, game))
            self.assertIsNone(apply(t, "guest", "report", report(t, other, source="typed")))

    def test_taking_back_is_asked_again_after_an_order(self):
        s = start()
        s["before"] = 1
        apply(s, "host", "undo", {})
        apply(s, "guest", "upgrade", dict(dept="aero"))
        self.assertIsNone(apply(s, "guest", "undo", {}))
        self.assertEqual(apply(s, "host", "undo", {}), "undo")

    def test_upgrades_lower_the_ai_level(self):
        for year in seasons.YEARS:
            s = start(year)
            s["stand_ins"] = "name"  # by pace the upgrade can bring a faster car instead
            self.assertIsNone(career.ai_level(s))
            apply(s, "host", "ai", dict(level=90))
            before = career.ai_level(s)
            s["dev"]["williams"]["parts"]["aero"] = 8
            self.assertLess(career.ai_level(s), before)
            if year >= 2025:
                self.assertEqual(before, 90)
        for level in (None, 111, -1, 5.0, True):
            with self.subTest(level=level), self.assertRaises(Refused):
                apply(s, "host", "ai", dict(level=level))
        with self.assertRaises(Refused):
            apply(s, "host", "cars", dict(cars="none"))

    def test_the_cars_stay_the_same_once_a_result_is_in(self):
        s = career.new(first=2018)
        career.apply(s, "host", "report", report(s, results(s)))
        with self.assertRaisesRegex(Refused, "already started"):
            career.apply(s, "guest", "cars", dict(cars="swofty"))
        self.assertEqual(s.get("cars", "game"), "game")
        old = career.new(first=2018, stand_ins="name")
        career.apply(old, "host", "report", report(old, results(old)))
        career.apply(old, "guest", "cars", dict(cars="swofty"))  # makes no difference there

    def test_fast_teams_get_the_games_fast_cars(self):
        for year in seasons.YEARS:
            s = start(year)
            stock = {t["id"]: t["gap_percent"] for t in seasons.season(career.car_year(year))["teams"]}
            cars = career.stand_ins(s)
            with self.subTest(year=year):
                self.assertEqual(set(cars.values()), set(stock))
                if year < 2025:
                    pace = [stock[cars[t]] for t in career.ranking(s)]
                    self.assertEqual(pace, sorted(pace))
                else:
                    self.assertTrue(all(a == b for a, b in cars.items()))
                self.assertEqual({t: c["car"] for c in career.grid(s).values() for t in [c["team"]]}, cars)

    def test_upgrades_bring_a_faster_car(self):
        s = start(2018)
        stock = {t["id"]: t["gap_percent"] for t in seasons.season(2025)["teams"]}
        before = stock[career.stand_ins(s)["williams"]]
        s["dev"]["williams"]["parts"] = dict.fromkeys(career.DEPARTMENTS, career.MAX_LEVEL)
        self.assertLess(stock[career.stand_ins(s)["williams"]], before)

    def test_older_careers_keep_their_cars(self):
        s = start(2016)
        del s["stand_ins"]
        self.assertEqual(career.stand_ins(s)["manor"], "cadillac")
        self.assertEqual(career.stand_ins(s)["mclaren"], "mclaren")

    def test_changing_the_cars_needs_both_and_a_fresh_weekend(self):
        s = start(2017)
        apply(s, "host", "report", report(s, results(s)))
        attempt = s["attempt"]
        apply(s, "host", "stand_ins", dict(by="name"))
        self.assertEqual(s["stand_ins"], "pace")
        apply(s, "guest", "stand_ins", dict(by="name"))
        self.assertEqual((s["stand_ins"], s["reports"]), ("name", {}))
        self.assertGreater(s["attempt"], attempt)
        both(s, "simulate")
        for by in ("pace", None):
            with self.assertRaises(Refused):
                apply(s, "host", "stand_ins", dict(by=by))

    def test_small_time_differences_still_agree(self):
        s = start()
        a, b = results(s), results(s)
        b[5]["time_ms"] += 7
        b[5]["best_ms"] += 2
        apply(s, "host", "report", report(s, a))
        self.assertIsNotNone(apply(s, "guest", "report", report(s, b)))

    def test_conflicts_wait_for_the_players(self):
        for change in (dict(status="dnf"), dict(laps=49), dict(penalty_s=5), dict(best_ms=1)):
            with self.subTest(change=change):
                s = start()
                a, b = results(s), results(s)
                b[3].update(change)
                apply(s, "host", "report", report(s, a))
                self.assertIsNone(apply(s, "guest", "report", report(s, b, "theirs")))
                self.assertEqual(set(s["reports"]), {"host", "guest"})
                with self.assertRaises(Refused):
                    apply(s, "host", "accept", dict(uid="older"))
                event = apply(s, "host", "accept", dict(uid="theirs"))
                self.assertEqual(event["rows"][3]["status"], b[3]["status"])

    def test_one_player_cannot_accept_their_own_result(self):
        s = start()
        apply(s, "host", "report", report(s, results(s), "mine"))
        with self.assertRaises(Refused):
            apply(s, "host", "accept", dict(uid="mine"))

    def test_rejects_impossible_results(self):
        def drop(rows):
            rows.pop()

        def twice(rows):
            rows[1]["driver"] = rows[0]["driver"]

        def stranger(rows):
            rows[2]["driver"] = "Someone Else"

        def gap(rows):
            rows[4]["position"] = 9

        def status(rows):
            rows[0]["status"] = "won"

        def time(rows):
            rows[0]["best_ms"] = -1

        def kind(rows):
            rows[0]["laps"] = 1.5

        def extra(rows):
            rows[0]["points"] = 100

        for spoil in (drop, twice, stranger, gap, status, time, kind, extra):
            with self.subTest(spoil.__name__):
                s = start()
                rows = results(s)
                spoil(rows)
                with self.assertRaises(Refused):
                    apply(s, "host", "report", report(s, rows))

    def test_result_of_an_earlier_attempt_never_counts(self):
        s = start()
        old = report(s, results(s))
        both(s, "restart", how="game")
        self.assertEqual((s["restarts"], s["index"], s["reports"]), (1, 0, {}))
        with self.assertRaises(Refused):
            apply(s, "host", "report", old)

    def test_requests_need_the_same_answer_from_both(self):
        s = start()
        apply(s, "host", "restart", dict(how="game"))
        apply(s, "guest", "restart", dict(how="lobby"))
        self.assertEqual(s["restarts"], 0)
        apply(s, "guest", "restart", dict(how="game"))
        self.assertEqual((s["restarts"], s["votes"]), (1, {}))

    def test_cancel_and_decline(self):
        s = start()
        apply(s, "host", "simulate", {})
        apply(s, "guest", "decline", {})
        self.assertEqual(s["votes"], {})
        apply(s, "host", "simulate", {})
        apply(s, "host", "cancel", {})
        self.assertIsNone(apply(s, "guest", "simulate", {}))

    def test_simulation_is_the_same_everywhere_and_needs_both(self):
        s = start()
        t = copy.deepcopy(s)
        self.assertEqual(career.simulate(s), career.simulate(t))
        self.assertIsNone(apply(s, "host", "simulate", {}))
        event = apply(s, "guest", "simulate", {})
        self.assertEqual(event["source"], "simulated")

    def test_missing_circuit(self):
        s = start()
        while s["round"] < 4:
            both(s, "skip")
        self.assertIsNone(career.context(s)["track"])
        both(s, "substitute", track=29)
        self.assertEqual(career.context(s)["track"], 29)
        both(s, "substitute", track=None)
        self.assertIsNone(career.context(s)["track"])
        with self.assertRaises(Refused):
            apply(s, "host", "substitute", dict(track=1))

    def test_no_skipping_half_a_weekend(self):
        s = start()
        play(s)
        for op in ("skip", "substitute"):
            with self.assertRaises(Refused):
                apply(s, "host", op, dict(track=3))


class Points(unittest.TestCase):
    def weekend(self, s, order, **changes):
        play(s)
        return play(s, order, **changes)

    def test_race_points_and_fastest_lap(self):
        for year, bonus in ((2016, 0), (2019, 1), (2024, 1), (2025, 0)):
            with self.subTest(year=year):
                s = start(year)
                self.weekend(s, ["host", "guest"], guest=dict(best_ms=80_000))
                self.assertEqual(s["results"]["host"]["points"], 25)
                self.assertEqual(s["results"]["guest"]["points"], 18 + bonus)
                self.assertEqual(s["teams"]["williams"]["points"], 43 + bonus)

    def test_a_retired_car_scores_nothing(self):
        s = start(2019)
        self.weekend(s, ["host"], host=dict(status="dnf", best_ms=80_000))
        self.assertEqual(s["results"]["host"]["points"], 0)
        self.assertEqual(s["records"]["host"]["wins"], 0)

    def test_sprint_weekends_follow_the_years_format(self):
        for year, rd, kinds, points in (
            (2021, 10, ["qualifying", "sprint", "race"], 3),
            (2023, 4, ["qualifying", "sprint_qualifying", "sprint", "race"], 8),
            (2026, 2, ["sprint_qualifying", "sprint", "qualifying", "race"], 8),
        ):
            with self.subTest(year=year):
                s = start(year)
                while s["round"] < rd:
                    both(s, "skip")
                for kind in kinds:
                    self.assertEqual(career.session(s), kind)
                    play(s, ["host"])
                    if kind == "sprint":
                        self.assertEqual(s["results"]["host"]["points"], points)
                self.assertEqual(s["round"], rd + 1)

    def test_countback_breaks_ties(self):
        s = start()
        for d, finishes in (("a", [1, 5]), ("b", [2, 2]), ("c", [2, 2])):
            s["results"][d] = dict(points=36, finishes=finishes, qualifying=[])
        order, level = career.rank(s)
        self.assertEqual(order[0], "a")
        self.assertEqual(level, ["a"])

    def test_force_india_starts_again_in_2018(self):
        s = start(2018)
        apply(s, "host", "seat", dict(team="silverstone", slot=0))
        while s["round"] < 12:
            both(s, "skip")
        self.weekend(s, ["host"])
        self.assertEqual(s["teams"]["sahara_force_india"]["points"], 25)
        self.weekend(s, ["host"])
        self.assertEqual(s["teams"]["silverstone"]["points"], 25)
        self.assertNotIn("sahara_force_india", career.rank(s, True)[0])
        self.assertEqual(s["results"]["host"]["points"], 50)


class Upgrades(unittest.TestCase):
    def test_order_wait_and_get_faster(self):
        s = start()
        before = career.gaps(s)["williams"]
        apply(s, "host", "upgrade", dict(dept="aero"))
        self.assertEqual(s["dev"]["williams"]["points"], 100)
        both(s, "skip")
        self.assertEqual(s["dev"]["williams"]["parts"]["aero"], 0)
        both(s, "skip")
        dev = s["dev"]["williams"]
        self.assertEqual(dev["queue"], [])
        self.assertTrue(dev["parts"]["aero"] == 1 or dev["points"] > 100)
        dev["parts"]["aero"] = 3
        self.assertLess(career.gaps(s)["williams"], before + 0.2)
        self.assertAlmostEqual(career.gain(dev), 0.18)

    def test_team_mates_share_and_rivals_do_not(self):
        s = start()
        apply(s, "host", "upgrade", dict(dept="chassis"))
        with self.assertRaises(Refused):
            apply(s, "guest", "upgrade", dict(dept="aero"))
        t = start()
        apply(t, "guest", "seat", dict(team="ferrari", slot=0))
        apply(t, "host", "upgrade", dict(dept="chassis"))
        apply(t, "guest", "upgrade", dict(dept="aero"))
        self.assertEqual(t["dev"]["ferrari"]["points"], 100)

    def test_limits(self):
        s = start()
        s["dev"]["williams"]["points"] = 9999
        for _ in range(3):
            apply(s, "host", "upgrade", dict(dept="aero"))
        for dept in ("aero", "wings", None):
            with self.assertRaises(Refused):
                apply(s, "host", "upgrade", dict(dept=dept))
        s["dev"]["williams"].update(queue=[], parts=dict.fromkeys(career.DEPARTMENTS, 8))
        with self.assertRaises(Refused):
            apply(s, "host", "upgrade", dict(dept="aero"))
        s["round"] = 20
        with self.assertRaises(Refused):
            apply(s, "host", "upgrade", dict(dept="power"))


class Contracts(unittest.TestCase):
    def winter(self, year=2016, **options):
        s = start(year, **options)
        while s["phase"] == "weekend":
            both(s, "skip")
        return s

    def test_window_opens_after_the_summer(self):
        s = start()
        with self.assertRaises(Refused):
            apply(s, "host", "sign", dict(team="williams", slot=0, years=1))
        while s["round"] < career.window_round(2016):
            both(s, "skip")
        self.assertTrue(s["offers"]["host"])

    def test_better_drivers_get_better_offers(self):
        low, high = start(), start()
        high["career"] = low["career"]
        high["driver"]["host"]["acclaim"] = 95.0
        for s in (low, high):
            s["offers"] = {}
            career.open_window(s)
        self.assertGreater(len(high["offers"]["host"]), len(low["offers"]["host"]))
        self.assertIn("mercedes", high["offers"]["host"])
        self.assertNotIn("mercedes", low["offers"]["host"])

    def test_a_team_that_walked_away_stays_away_this_year(self):
        s = start(2018, last=2020)
        while not s["offers"]:
            both(s, "simulate")
        team = next(iter(s["offers"]["host"]))
        s["driver"]["host"]["acclaim"] = 100.0
        career.open_window(s)
        for _ in range(3):
            if team in s["offers"]["host"]:
                apply(s, "host", "negotiate", dict(team=team, salary=199))
        self.assertIn(["host", team], s["walked"])
        while s["phase"] == "weekend":
            both(s, "simulate")
        self.assertNotIn(team, s["offers"]["host"])

    def test_free_contracts_pay_what_the_window_shows(self):
        from coop import view

        s = start(2018, last=2020, contracts="free")
        while s["phase"] == "weekend":
            both(s, "simulate")
        s["driver"]["host"]["acclaim"] = 77.0
        shown = view.build(s, "host")["market"]["choices"][2]
        apply(s, "host", "sign", dict(team=shown["team"], slot=0, years=1))
        self.assertEqual(s["next"]["host"]["salary"], shown["salary"])

    def test_negotiation(self):
        s = self.winter()
        team = next(iter(s["offers"]["host"]))
        offer = s["offers"]["host"][team]
        with self.assertRaises(Refused):
            apply(s, "host", "negotiate", dict(team=team, salary=offer["salary"]))
        for salary in (float("nan"), 201, "9", True):
            with self.subTest(salary=salary), self.assertRaises(Refused):
                apply(s, "host", "negotiate", dict(team=team, salary=salary))
        most = career.ceiling(s, "host", team)
        if most > offer["salary"]:
            apply(s, "host", "negotiate", dict(team=team, salary=most))
            self.assertTrue(s["offers"]["host"][team]["agreed"])
        good = next(t for t in s["offers"]["guest"] if t not in career.ranking(s, 2017)[-3:])
        for _ in range(3):
            apply(s, "guest", "negotiate", dict(team=good, salary=200))
        self.assertNotIn(good, s["offers"]["guest"])

    def test_the_last_teams_never_leave_you_without_a_seat(self):
        s = self.winter()
        for team in career.ranking(s, 2017)[-3:]:
            for _ in range(3):
                apply(s, "host", "negotiate", dict(team=team, salary=200))
            self.assertIn(team, s["offers"]["host"])

    def test_summer_talks_survive_the_winter(self):
        s = start()
        while s["round"] < 21:
            both(s, "skip")
        team = career.ranking(s, 2017)[-1]
        s["offers"]["host"][team].update(salary=99.0, agreed=True)
        both(s, "skip")
        self.assertEqual(s["phase"], "winter")
        self.assertEqual(s["offers"]["host"][team]["salary"], 99.0)

    def test_sign_and_start_the_next_year(self):
        s = self.winter()
        last = career.ranking(s, 2017)[-1]
        apply(s, "host", "sign", dict(team=last, slot=1, years=2))
        with self.assertRaises(Refused):
            apply(s, "guest", "sign", dict(team=last, slot=1, years=1))
        with self.assertRaises(Refused):
            both(s, "begin")
        s["votes"] = {}
        apply(s, "guest", "sign", dict(team=last, slot=0, years=1))
        both(s, "begin")
        self.assertEqual((s["year"], s["round"], s["phase"]), (2017, 1, "weekend"))
        self.assertEqual(s["seats"], {"host": [last, 1], "guest": [last, 0]})
        self.assertEqual(s["deals"]["host"]["until"], 2018)
        self.assertEqual(career.running_deal(s, "host")["team"], last)
        self.assertIsNone(career.running_deal(s, "guest"))

    def season(self, places, **options):
        """A 2016 season at Mercedes where the host finishes this many places off the goal."""
        s = start(2016, **options)
        apply(s, "host", "seat", dict(team="mercedes", slot=0))
        s["deals"]["host"]["until"] = 2018
        s["form"]["host"] = [21, 21 * places]
        s["round"], s["events"] = 21, 1
        both(s, "skip")
        self.assertEqual(s["phase"], "winter")
        return s

    def test_a_team_drops_a_driver_who_stays_far_below_the_goal(self):
        s = self.season(-3)
        self.assertIsNone(career.running_deal(s, "host"))
        self.assertNotIn("mercedes", s["offers"]["host"])
        self.assertTrue(s["offers"]["host"])  # there is always another seat
        self.assertTrue(any("drops Ann" in n["text"] for n in s["news"]))
        with self.assertRaisesRegex(Refused, "hasn't made you an offer"):
            apply(s, "host", "sign", dict(team="mercedes", slot=0, years=1))
        with self.assertRaisesRegex(Refused, "still needs a contract"):
            career.begin_next(s)
        for places, options in ((-2, {}), (1, {}), (-6, dict(contracts="free"))):
            with self.subTest(places=places, options=options):
                self.assertEqual(career.running_deal(self.season(places, **options), "host")["team"], "mercedes")

    def test_a_warning_comes_first_and_a_better_end_saves_the_seat(self):
        s = start(2016)
        s["form"]["host"] = [10, -40]
        while not s["offers"]:
            both(s, "skip")
        self.assertTrue(any("warns Ann" in n["text"] for n in s["news"]))
        self.assertNotIn("williams", s["offers"]["host"])
        s["form"]["host"] = [20, -20]
        while s["phase"] == "weekend":
            both(s, "skip")
        self.assertFalse(s["deals"]["host"].get("dropped"))

    def test_an_older_offer_from_your_team_waits_while_you_are_at_risk(self):
        from coop import view

        s = start(2016)
        while not s["offers"]:
            both(s, "skip")
        s["offers"]["host"]["williams"] = dict(salary=1.0, patience=3, agreed=False)
        s["form"]["host"] = [14, -42]
        with self.assertRaisesRegex(Refused, "won't renew"):
            apply(s, "host", "sign", dict(team="williams", slot=0, years=3))
        self.assertTrue(view.build(s, "host")["driver"]["host"]["at_risk"])
        s["options"]["last"] = 2016  # nobody is dropped after the very last season
        self.assertFalse(view.build(s, "host")["driver"]["host"]["at_risk"])
        s["options"]["last"], s["form"]["host"] = 2026, [15, -15]
        apply(s, "host", "sign", dict(team="williams", slot=0, years=3))

    def test_results_count_towards_the_teams_judgement(self):
        s = start(2016)
        while s["round"] < 7:
            both(s, "simulate")
        self.assertEqual(s["form"]["host"][0], 6)
        self.assertIsNotNone(career.average(s, "host"))
        del s["form"]  # a career from an older version
        self.assertIsNone(career.average(s, "host"))
        while s["round"] < 8:
            both(s, "simulate")
        self.assertEqual(s["form"]["guest"][0], 1)

    def test_you_can_always_join_your_friend(self):
        for year in range(2016, 2026):
            s = self.winter(year)
            s["driver"]["host"]["acclaim"], s["driver"]["guest"]["acclaim"] = 100.0, 0.0
            s["offers"] = {}
            career.open_window(s)
            best = career.ranking(s, year + 1)[0]
            self.assertNotIn(best, s["offers"]["guest"])
            apply(s, "host", "sign", dict(team=best, slot=1, years=2))
            apply(s, "guest", "sign", dict(team=best, slot=0, years=1))
            both(s, "begin")
            self.assertEqual(s["seats"], {"host": [best, 1], "guest": [best, 0]})

    def test_leaving_early_costs_money(self):
        s = self.winter()
        s["deals"]["host"]["until"] = 2018
        s["offers"]["host"]["haas"] = dict(salary=1.0, patience=3, agreed=False)
        s["driver"]["host"]["money"] = 0.0
        with self.assertRaises(Refused):
            apply(s, "host", "sign", dict(team="haas", slot=0, years=1))
        s["driver"]["host"]["money"] = 50.0
        price = career.buyout(s, "host")
        apply(s, "host", "sign", dict(team="haas", slot=0, years=1))
        self.assertAlmostEqual(s["driver"]["host"]["money"], 50 - price)

    def test_free_choice(self):
        s = self.winter(contracts="free")
        apply(s, "host", "sign", dict(team="mercedes", slot=0, years=1))
        apply(s, "guest", "sign", dict(team="mercedes", slot=1, years=1))
        both(s, "begin")
        self.assertEqual({t for t, _ in s["seats"].values()}, {"mercedes"})

    def test_a_team_that_stops_ends_the_contract(self):
        s = self.winter()
        s["deals"]["host"].update(team="manor", until=2018)
        self.assertIsNone(career.running_deal(s, "host"))


class WholeCareer(unittest.TestCase):
    def test_2016_to_2026(self):
        s = start()
        s["career"] = "0123456789abcdef"
        sizes, sessions = {}, 0
        while s["phase"] != "finished":
            if s["phase"] == "winter":
                self.assertEqual(len(s["years"]), s["year"] - 2015)
                for who in career.PLAYERS:
                    if career.running_deal(s, who):
                        continue
                    team, slot = next(
                        (t, free[0]) for t in s["offers"][who] if (free := career.free_slots(s, who, t))
                    )
                    apply(s, who, "sign", dict(team=team, slot=slot, years=1 + s["year"] % 3))
                carry = {t: career.gain(d) for t, d in s["dev"].items()}
                both(s, "begin")
                for team, dev in s["dev"].items():
                    self.assertLessEqual(dev["carry"], carry.get(team, 0) / 3 + 1e-3)
                continue
            for who in career.PLAYERS:
                for dept in career.DEPARTMENTS:
                    try:
                        apply(s, who, "upgrade", dict(dept=dept))
                    except Refused:
                        pass
            sizes[s["year"]] = len(career.grid(s))
            self.assertAlmostEqual(min(career.gaps(s).values()), 0)
            event = both(s, "simulate")
            sessions += 1
            self.assertEqual(len(event["rows"]), sizes[s["year"] if s["phase"] != "finished" else 2026])
            self.assertEqual(
                sum(r["points"] for r in s["results"].values()),
                sum(r["points"] for r in s["teams"].values()),
            )
        self.assertEqual(sessions, 528)
        self.assertEqual(len(s["years"]), 11)
        self.assertEqual({y: n for y, n in sizes.items() if n == 22}, {2016: 22, 2026: 22})
        self.assertEqual(s["records"]["host"]["starts"], 237)
        self.assertLess(len(career.encode(s)), 60_000)
        for op in ("simulate", "skip", "restart", "upgrade", "begin"):
            with self.assertRaises(Refused):
                apply(s, "host", op, dict(how="game", dept="aero"))

    def test_unknown_input_is_refused(self):
        s = start()
        for op, p in (("explode", {}), ("rename", dict(name="")), ("rename", dict(name="x" * 30)), ("rename", dict(name=5))):
            with self.assertRaises(Refused):
                apply(s, "host", op, p)
        for first, last, rules in ((2015, 2026, "real"), (2020, 2019, "real"), (True, 2026, "real"), (2016, 2026, "x")):
            with self.assertRaises(Refused):
                career.new(first=first, last=last, contracts=rules)

    def test_every_car_has_development_data(self):
        for year in seasons.YEARS:
            for t in seasons.season(year)["teams"]:
                for rd in (1, len(seasons.season(year)["rounds"])):
                    self.assertLess(abs(career.real_delta(year, rd, t["id"])), 5)


if __name__ == "__main__":
    unittest.main()
