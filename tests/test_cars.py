"""Upgrades on the game's cars, as an add-on for Swofty Launcher."""

import json
import unittest

from coop import career, cars, packs, pc
from coop.career import Refused

from .helpers import Folder


class Cars(Folder):
    def setUp(self):
        super().setUp()
        self.game = self.folder / "game"
        for year in (2025, 2026):
            top = self.game / f"2025_asset_groups/f1_{year}_vehicle_package/teams"
            for folder in cars.FOLDERS.values():
                (top / folder / "wep").mkdir(parents=True)
                (top / folder / "wep" / f"{folder}.erp").touch()
        (self.game / "2025_asset_groups/f1_2026_vehicle_package/teams/ferrari/wep/ferrari_monza_26.erp").touch()

    def test_the_developed_car_is_the_lightest(self):
        s = career.new(first=2026)
        self.assertEqual(set(cars.kilograms(s).values()), {0})
        s["dev"]["williams"]["parts"].update(aero=8, power=8)
        kg = cars.kilograms(s)
        self.assertEqual(kg.pop("williams"), 0)
        self.assertEqual(set(kg.values()), {34})
        s["dev"]["williams"]["parts"].update(aero=100)
        self.assertEqual(max(cars.kilograms(s).values()), cars.MAX_KG)

    def test_both_pcs_write_the_same_bytes(self):
        s = career.new(first=2026)
        s["dev"]["ferrari"]["parts"]["aero"] = 2
        t = json.loads(json.dumps(s))
        self.assertEqual(cars.files(s, self.game), cars.files(t, self.game))
        page = json.loads(cars.files(s, self.game)["registry/handling.json"])["vehicle.handling"]
        self.assertNotIn("ferrari_2026", page)
        self.assertEqual(page["williams_2026"]["edits"], [dict(path="chassis.mass", op="add", value=4)])
        s["dev"]["williams"]["parts"]["aero"] = 4
        page = json.loads(cars.files(s, self.game)["registry/handling.json"])["vehicle.handling"]
        self.assertIn("ferrari_monza_26_2026", page)
        self.assertEqual(page["ferrari_2026"]["vtf"]["stock"], "2025_asset_groups/f1_2026_vehicle_package/teams/ferrari/wep/ferrari.erp")

    def test_only_years_that_work(self):
        with self.assertRaises(Refused):
            cars.files(career.new(first=2016), self.game)
        with self.assertRaises(Refused):
            cars.files(career.new(first=2026) | {}, self.folder)

    def test_the_real_launcher_accepts_it(self):
        if not packs.launcher() or not pc.game_folder() or pc.game_running():
            self.skipTest("Needs Swofty Launcher and F1 25, with the game closed")
        s = career.new(first=2026)
        s["dev"]["williams"]["parts"]["aero"] = 2
        data = self.folder / "data"
        data.mkdir()
        for rd in (1, 2):  # a later round replaces the earlier one
            s["round"] = rd
            self.assertEqual(cars.install(s, data=data), f"1.2026.{rd}")
            self.assertEqual(cars.on_cars(data), f"1.2026.{rd}")


if __name__ == "__main__":
    unittest.main()
