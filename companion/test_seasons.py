import unittest

from companion import seasons as s


class CalendarTests(unittest.TestCase):
    def test_calendar_and_sprint_counts(self):
        counts = [21, 20, 21, 21, 17, 22, 22, 22, 24, 24, 23]
        unavailable = [3, 2, 3, 3, 6, 4, 1, 0, 0, 0, 1]
        sprint_rounds = [
            [],
            [],
            [],
            [],
            [],
            [10, 14, 19],
            [4, 11, 21],
            [4, 9, 12, 17, 18, 20],
            [5, 6, 11, 19, 21, 23],
            [2, 6, 13, 19, 21, 23],
            [2, 4, 5, 9, 12, 17],
        ]
        sessions = clear = changed = 0
        covered = set()
        for index, year in enumerate(s.YEARS):
            with self.subTest(year=year):
                weekends = s.season(year)["rounds"]
                self.assertEqual(len(weekends), counts[index])
                self.assertEqual(weekends[-1]["name"], "Yas Marina")
                self.assertEqual(
                    [r["round"] for r in weekends if r["sprint"]], sprint_rounds[index]
                )
                self.assertEqual(
                    sum(r["track_id"] is None for r in weekends), unavailable[index]
                )
                for number, weekend in enumerate(weekends, 1):
                    self.assertEqual(weekend["round"], number)
                    sessions += len(s.sessions(year, number))
                    if weekend["track_id"] is not None:
                        covered.add(weekend["track_id"])
                        changed += bool(weekend["layout_note"])
                        clear += not weekend["layout_note"]
                    else:
                        self.assertTrue(weekend["layout_note"])
        self.assertEqual((sessions, clear, changed), (528, 193, 21))
        self.assertEqual(covered, set(s.TRACK_IDS.values()))
        self.assertFalse(covered.intersection({1, 18, 28, 39, 40, 41}))

    def test_calendar_regressions(self):
        self.assertEqual(
            s.season(2016)["rounds"][7]["track_id"], 20
        )  # European GP at Baku
        r = s.season(2020)["rounds"]
        self.assertEqual([w["track_id"] for w in r[:5]], [17, 17, 9, 7, 7])
        self.assertEqual([w["track_id"] for w in r[14:16]], [3, None])
        r = s.season(2026)["rounds"]
        self.assertEqual(r[6]["track_id"], 4)
        self.assertEqual(r[13]["track_id"], 42)
        self.assertEqual(r[15]["name"], "Sepang")
        self.assertIsNone(r[15]["track_id"])
        self.assertNotIn(29, [w["track_id"] for w in r])
        self.assertNotIn(3, [w["track_id"] for w in r])

    def test_round_audit_distinguishes_files_access_and_layout(self):
        data = s.audit(2016, [0])
        melbourne, bahrain, _, sochi = data["rounds"][:4]
        self.assertEqual(melbourne["status"], "local files only")
        self.assertIn("chicane", melbourne["layout_note"])
        self.assertEqual(melbourne["cuts"], (22, 15, 8))
        self.assertEqual(bahrain["status"], "absent from scan")
        self.assertEqual(sochi["status"], "unmapped layout")
        self.assertEqual(s.audit(2016)["rounds"][0]["status"], "local files unchecked")
        with self.assertRaises(ValueError):
            s.audit(2026, [39])

    def test_every_round_has_unique_seats(self):
        for y in s.YEARS:
            data = s.season(y)
            expected = 22 if y in (2016, 2026) else 20
            previous = {t["id"]: t["drivers"] for t in data["teams"]}
            self.assertEqual(previous, s.lineup(y, 1))
            for rd in data["rounds"]:
                with self.subTest(year=y, round=rd["round"]):
                    previous.update(rd["changes"])
                    lineup = s.lineup(y, rd["round"])
                    self.assertEqual(lineup, previous)
                    self.assertTrue(all(len(pair) == 2 for pair in lineup.values()))
                    drivers = [d for pair in lineup.values() for d in pair]
                    numbers = {s.number(y, d, rd["round"]) for d in drivers}
                    self.assertNotIn(None, numbers)
                    self.assertEqual(len(drivers), expected)
                    self.assertEqual(len(set(drivers)), expected)
                    self.assertEqual(len(numbers), expected)

    def test_historical_moves_and_standins(self):
        first = s.lineup(2016, 1)
        self.assertEqual(first["mercedes"], ["Lewis Hamilton", "Nico Rosberg"])
        self.assertEqual(first["williams"], ["Felipe Massa", "Valtteri Bottas"])
        self.assertIn("manor", first)
        for rd, red_bull, toro in (
            (4, "Daniil Kvyat", "Max Verstappen"),
            (5, "Max Verstappen", "Daniil Kvyat"),
        ):
            self.assertIn(red_bull, s.lineup(2016, rd)["red_bull"])
            self.assertIn(toro, s.lineup(2016, rd)["faenza"])
        self.assertEqual(s.number(2016, "Stoffel Vandoorne", 2), 47)
        self.assertNotIn("manor", s.lineup(2017, 1))
        self.assertIn("Paul di Resta", s.lineup(2017, 11)["williams"])
        self.assertEqual(s.number(2017, "Brendon Hartley", 17), 39)
        self.assertEqual(s.number(2017, "Brendon Hartley", 18), 28)
        self.assertIn("Alexander Albon", s.lineup(2019, 13)["red_bull"])
        for team, name in (
            ("haas", "Pietro Fittipaldi"),
            ("mercedes", "George Russell"),
            ("williams", "Jack Aitken"),
        ):
            self.assertIn(name, s.lineup(2020, 16)[team])
        self.assertIn("Robert Kubica", s.lineup(2021, 14)["hinwil"])
        self.assertEqual(s.number(2022, "Nyck de Vries", 16), 45)
        self.assertEqual(s.number(2023, "Nyck de Vries", 1), 21)
        self.assertEqual(s.number(2023, "Liam Lawson", 17), 40)
        self.assertIsNone(s.number(2023, "Liam Lawson", 18))
        self.assertEqual(s.number(2024, "Oliver Bearman", 2), 38)
        self.assertEqual(s.number(2024, "Oliver Bearman", 17), 50)
        self.assertIn("Liam Lawson", s.lineup(2025, 2)["red_bull"])
        self.assertIn("Yuki Tsunoda", s.lineup(2025, 3)["red_bull"])
        self.assertIn("Franco Colapinto", s.lineup(2025, 7)["enstone"])
        self.assertIn("Liam Lawson", s.lineup(2026, 12)["red_bull"])
        self.assertIn("Isack Hadjar", s.lineup(2026, 15)["red_bull"])
        self.assertEqual(s.number(2026, "Ryo Hirakawa", 19), 50)
        self.assertEqual(s.number(2026, "Rafael Câmara", 20), 51)

    def test_native_mappings(self):
        self.assertIsNone(s.team_id(2016, "williams"))
        self.assertEqual(s.team_id(2024, "williams"), 188)
        self.assertEqual(s.team_id(2025, "mercedes"), 0)
        self.assertIsNone(s.team_id(2025, "cadillac"))
        self.assertEqual(s.team_id(2026, "hinwil"), 485)
        self.assertEqual(s.team_id(2026, "cadillac"), 486)
        self.assertEqual(s.number(2025, "Max Verstappen"), 1)
        self.assertEqual(s.number(2026, "Max Verstappen"), 3)
        self.assertEqual(s.number(2026, "Lando Norris"), 1)
        last = {t["id"]: t for t in s.season(2026)["teams"]}
        self.assertEqual(last["hinwil"]["name"], "Audi")
        self.assertEqual(last["cadillac"]["chassis"], "MAC-26")

    def test_force_india_constructor_split_keeps_drivers(self):
        self.assertEqual(
            s.constructor_key(2018, 12, "silverstone"), "sahara_force_india"
        )
        self.assertEqual(s.constructor_key(2018, 13, "silverstone"), "silverstone")
        self.assertEqual(s.constructor_key(2019, 1, "silverstone"), "silverstone")
        self.assertEqual(s.lineup(2018, 12), s.lineup(2018, 13))
        with self.assertRaises(ValueError):
            s.constructor_key(2018, 1, "manor")

    def test_estimates_and_isolation(self):
        data = s.season(2016)
        teams = {t["id"]: t for t in data["teams"]}
        self.assertEqual(teams["mercedes"]["gap_percent"], 0)
        self.assertGreater(teams["mercedes"]["pace"], teams["williams"]["pace"])
        self.assertGreater(teams["williams"]["pace"], teams["manor"]["pace"])
        data["rounds"].clear()
        self.assertEqual(len(s.season(2016)["rounds"]), 21)
        s.lineup(2016, 1)["williams"].clear()
        self.assertEqual(len(s.lineup(2016, 1)["williams"]), 2)
        for year, rd in [(2016, 0), (2026, 24), (2017, True), (2027, 1), ("2017", 1)]:
            with self.assertRaises(ValueError):
                s.lineup(year, rd)


class RulesTests(unittest.TestCase):
    def test_qualifying_and_grids(self):
        self.assertEqual(s.qualifying_cuts(2016, 2), (22, 15, 8))
        self.assertEqual(s.qualifying_cuts(2016, 3), (22, 16, 10))
        self.assertEqual(s.qualifying_cuts(2025, 1), (20, 15, 10))
        self.assertEqual(s.qualifying_cuts(2026, 1), (22, 16, 10))
        self.assertEqual(s.sessions(2021, 10), ["qualifying", "sprint", "race"])
        self.assertEqual(s.grid_source(2022, 4, "race"), "sprint")
        self.assertEqual(
            s.sessions(2023, 4), ["qualifying", "sprint_qualifying", "sprint", "race"]
        )
        self.assertEqual(s.grid_source(2023, 4, "race"), "qualifying")
        self.assertEqual(
            s.sessions(2026, 5), ["sprint_qualifying", "sprint", "qualifying", "race"]
        )
        self.assertEqual(s.grid_source(2026, 5, "sprint"), "sprint_qualifying")
        with self.assertRaises(ValueError):
            s.grid_source(2026, 1, "sprint")

    def test_championship_scores(self):
        for year in s.YEARS:
            self.assertEqual(sum(s.scoring(year, "race", p) for p in range(1, 21)), 101)
            self.assertEqual(
                s.scoring(year, "race", 10, True), 1 + (2019 <= year <= 2024)
            )
            self.assertEqual(s.scoring(year, "race", 11, True), 0)
            self.assertEqual(s.scoring(year, "race", 1, True, False), 0)
            self.assertEqual(s.scoring(year, "qualifying", 1), 0)
            if year >= 2021:
                total = sum(s.scoring(year, "sprint", p, True) for p in range(1, 21))
                self.assertEqual(total, 6 if year == 2021 else 36)

    def test_shortened_scores(self):
        self.assertEqual(s.scoring(2021, "race", 1, distance=0.1), 12.5)
        self.assertEqual(s.scoring(2022, "race", 1, distance=0.52, suspended=False), 25)
        for distance, points in [(0, 0), (0.2, 6), (0.25, 13), (0.5, 19), (0.75, 25)]:
            self.assertEqual(s.scoring(2026, "race", 1, distance=distance), points)
        self.assertEqual(s.scoring(2024, "race", 1, True, distance=0.49), 13)
        self.assertEqual(s.scoring(2024, "race", 1, True, distance=0.5), 20)
        self.assertEqual(s.scoring(2025, "sprint", 1, distance=0.49), 0)
        self.assertEqual(s.scoring(2025, "sprint", 1, distance=0.5), 8)
        self.assertEqual(s.scoring(2025, "race", 1, minimum_laps=False), 0)
        with self.assertRaises(ValueError):
            s.scoring(2025, "race", 0)

    def test_countback(self):
        self.assertGreater(s.tiebreak([2, 2, 1]), s.tiebreak([2, 3, 1]))
        self.assertEqual(s.tiebreak([1], 2025, [3]), s.tiebreak([1], 2025, [2]))
        self.assertGreater(s.tiebreak([1], 2026, [2]), s.tiebreak([1], 2026, [3]))
        self.assertGreater(s.tiebreak([1, 22], 2026, []), s.tiebreak([1], 2026, [1]))


if __name__ == "__main__":
    unittest.main()
