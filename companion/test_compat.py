"""Compatibility regression tests. All stock and art files here are disposable test data."""

import contextlib
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from . import compat as c

BASE = Path(__file__).parent
FIXTURES = BASE / "fixtures/content"
MINI = BASE.parent / "f1-multiplayer/packages/core/tests/fixtures/classic-seasons-mini"


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, dict):
        data = json.dumps(data).encode()
    path.write_bytes(data)
    return path


def fake_game(folder):
    root = folder / "steamapps/common/F1 25"
    write(
        root.parent.parent / "appmanifest_3059520.acf",
        b'"appid" "3059520" "StateFlags" "4" "installdir" "F1 25" "buildid" "98765"',
    )
    game = write(root / "F1_25.exe", b"fixture")
    for year in c.STOCK:
        for team in c._TEAM_FOLDERS[: 10 if year == 2025 else 11]:
            write(
                root
                / f"2025_asset_groups/f1_{year}_vehicle_package/teams/{team}/wep/{team}.erp",
                team.encode(),
            )
    track = "environment_package/tracks/melbourne"
    (root / track).mkdir(parents=True)
    write(root / "2025_asset_groups" / track / "melbourne_common.erp", b"fixture")
    xml = write(
        folder / "settings.xml",
        b'<root><udp ip="127.0.0.1" enabled="true" port="20777" broadcast="false" format="2026" /></root>',
    )
    return dict(store="steam", game_exe=game, udp_xml=xml)


def glb(i, offset=0):
    # One binary glTF test triangle with embedded UV coordinates.
    vertices = struct.pack("<15f", 0, 0, 0, i + 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 1)
    doc = dict(
        asset={"version": "2.0"},
        buffers=[{"byteLength": 60}],
        bufferViews=[
            dict(buffer=0, byteLength=36),
            dict(buffer=0, byteLength=24, byteOffset=36),
        ],
        accessors=[
            dict(
                type="VEC3",
                componentType=5126,
                count=3,
                bufferView=0,
                byteOffset=offset,
            ),
            dict(type="VEC2", componentType=5126, count=3, bufferView=1),
        ],
        meshes=[{"primitives": [{"attributes": {"POSITION": 0, "TEXCOORD_0": 1}}]}],
    )
    data = json.dumps(doc).encode()
    data += b" " * (-len(data) % 4)
    return (
        struct.pack(
            "<4sIII4s", b"glTF", 2, 28 + len(data) + len(vertices), len(data), b"JSON"
        )
        + data
        + struct.pack("<I4s", len(vertices), b"BIN\0")
        + vertices
    )


def png_fixture(i):
    def chunk(tag, block):
        return (
            struct.pack(">I", len(block))
            + tag
            + block
            + struct.pack(">I", zlib.crc32(tag + block))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes([0, i, 0, 0])))
        + chunk(b"IEND", b"")
    )


def mock_pack(root):
    template = c.make_template(2016)
    for i, team in enumerate(template["teams"].values()):
        team.update(
            team_id=800 + i,
            ai_slot=i,
            source="Private source",
            license="Private license",
            permission="original",
        )
        write(root / team["geometry"], glb(i))
        write(root / team["livery"], png_fixture(i))
    write(root / "season.json", template)
    return template


class Compatibility(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.profile = fake_game(self.folder)

    def test_inventory_read_only_and_anonymous(self):
        before = c._tree(self.folder)
        for year in c.STOCK:
            p = c.inspect_pc(self.profile, year)
            self.assertEqual(p["installed"], [2025, 2026])
            self.assertEqual(p["track_ids"], [0])
            self.assertEqual(p["build"], "98765")
            self.assertEqual(c.compare_reports(p, p, year), [])
            for value in (self.folder.name, "F1_25.exe", "127.0.0.1", "settings.xml"):
                self.assertNotIn(value, json.dumps(p))
        self.assertEqual(c._tree(self.folder), before)

    def test_steam_ea_change_wrong_telemetry_and_empty_files(self):
        host = c.inspect_pc(self.profile, 2026)
        profile = {**self.profile, "store": "ea", "build": "1.0.0", "telemetry": 2025}
        guest = c.inspect_pc(profile, 2026)
        issues = " ".join(c.compare_reports(host, guest, 2026))
        for label in ("UDP", "store", "build", "telemetry"):
            self.assertIn(label, issues)
        game = self.profile["game_exe"].parent
        write(game / "version.dll", b"fixture")
        write(next(game.glob("**/melbourne_common.erp")), b"")
        write(next(game.glob("**/gm_cadillac.erp")), b"")
        invalid = c.inspect_pc(self.profile, 2026)
        self.assertTrue(invalid["loader_found"])
        self.assertEqual(invalid["track_ids"], [])
        self.assertEqual(invalid["installed"], [2025])
        self.assertTrue(c.compare_reports(invalid, invalid, 2026))

    def test_mismatch_and_untrusted_fields(self):
        p = c.inspect_pc(self.profile, 2025)
        for key, bad in (
            ("exe_sha256", "1" * 64),
            ("car_sha256", {}),
            ("track_sha256", {}),
            ("build", "2.0.0"),
        ):
            self.assertTrue(c.compare_reports(p, {**p, key: bad}, 2025))
        for key, bad in (
            ("path", "private_name"),
            ("build", "private_name"),
            ("track_ids", [False]),
            ("team_ids", {"private_name": 7}),
            ("store", []),
        ):
            errors = c.compare_reports(p, {**p, key: bad}, 2025)
            self.assertTrue(errors)
            self.assertNotIn("private_name", str(errors))
        with self.assertRaises(ValueError):
            c.validate_report(p, 2026)

    def test_all_historical_starts_block_even_with_identical_files(self):
        for year in range(2016, 2025):
            p = c.inspect_pc(self.profile, year)
            self.assertIn("blocked", " ".join(c.compare_reports(p, p, year)))

    def test_current_family_dependencies_order_and_release(self):
        folders = [FIXTURES / k for k in ("core", "season", "real")]

        def scan(roots):
            return c.inspect_pc(dict(self.profile, addons=roots))

        p = scan(folders)
        self.assertTrue(p["addons"][1]["native"])
        self.assertFalse(list(c._dependency_failures(p["addons"])))
        errors = " ".join(c.compare_reports(p, scan(folders[::-1])))
        self.assertIn("load order", errors)
        self.assertIn("must load before", errors)
        errors = " ".join(c.compare_reports(p, scan(folders[1:2])))
        self.assertIn("needs swofty.core", errors)
        self.assertIn("parody", errors)
        alt = deepcopy(p)
        alt["addons"][1]["version"] = "1.0.8"
        alt["addons"][1]["sha256"] = "0" * 64
        errors = " ".join(c.compare_reports(p, alt))
        self.assertIn(">=1.0.9", errors)
        self.assertIn("version", errors)
        self.assertIn("sha256", errors)
        self.assertIn("No static", str(c.audit_registry(folders[1], 2016)["issues"]))

    def test_private_addon_id_and_changes_redacted(self):
        addon = self.folder / "Alice"
        doc = c._read_json(FIXTURES / "core/swofty.json")
        doc.update(
            id="secret.user",
            name="private_name",
            author="Alice",
            version="0.2016.2+123456ab",
            load_after=["swofty.*"],
            conflicts=[{"id": "swofty.core"}],
        )
        write(addon / "swofty.json", doc)
        profile = dict(self.profile, addons=[addon, FIXTURES / "core"])
        host = c.inspect_pc(profile)
        write(addon / "private_file", b"private_name")
        errors = c.compare_reports(host, c.inspect_pc(profile))
        for needle in ("secret.user", "Alice", "private_name", "private_file"):
            self.assertNotIn(needle, json.dumps([host, errors]))
        for reason in ("sha256", "should load before", "conflicts"):
            self.assertIn(reason, str(errors))

    @unittest.skipUnless(MINI.is_dir(), "Optional upstream metadata fixture")
    def test_fork_mini_has_wrong_opening_pairing(self):
        report = c.audit_registry(
            MINI / "swofty.classic-seasons-2016", 2016, MINI / "swofty.classic-seasons"
        )
        self.assertEqual(
            (report["teams"], report["entries"], report["unique_ai_slots"]),
            (11, 22, 10),
        )
        for key in ("red_bull", "faenza"):
            self.assertIn(
                f"{key} — opening drivers or numbers differ", report["issues"]
            )
        self.assertIn("livery", str(report["issues"]))

    def test_unverified_assets_and_paths_cannot_pass(self):
        pack = self.folder / "personal"
        doc = mock_pack(pack)
        receipt, ids = c.validate_pack(pack, 2016)
        self.assertEqual(len(ids), 11)
        p = c.inspect_pc(dict(self.profile, season_dir=pack))
        self.assertEqual(receipt, p["season_sha256"])
        self.assertNotIn("Private", json.dumps(p))
        self.assertTrue(c.compare_reports(p, p))
        for field, value in (
            ("geometry", "../other.glb"),
            ("license", ""),
            ("permission", False),
            ("opener", []),
            ("ai_slot", 1),
            ("team_id", 801),
        ):
            bad = deepcopy(doc)
            bad["teams"]["mercedes"][field] = value
            write(pack / "season.json", bad)
            with self.assertRaises(ValueError):
                c.validate_pack(pack, 2016)

    def test_broken_mesh_livery_and_duplicates(self):
        pack = self.folder / "personal"
        mock_pack(pack)
        for target, contents in (
            ("mercedes.glb", glb(1)),
            ("mercedes.glb", glb(0, 8)),
            ("mercedes.png", png_fixture(0)[:-1] + b"0"),
        ):
            path = pack / target
            original = path.read_bytes()
            write(path, contents)
            with self.assertRaises(ValueError):
                c.validate_pack(pack, 2016)
            write(path, original)

    def test_all_templates_generated_and_incomplete(self):
        for year in c.YEARS:
            folder = BASE.parent / "templates" / str(year)
            self.assertEqual(
                c._read_json(folder / "season.json"), c.make_template(year)
            )
            with self.assertRaises(ValueError):
                c.validate_pack(folder, year)

    def test_cli_duplicate_fields_and_exclusive_output(self):
        file = write(self.folder / "private_profile.json", b'{"build":"1","build":"2"}')
        for args in (["scan", str(file)], ["template", "--output", str(file)]):
            with (
                patch.object(sys, "argv", ["compat", *args]),
                contextlib.redirect_stderr(StringIO()) as err,
            ):
                self.assertEqual(c.main(), 2)
                self.assertNotIn("private_profile", err.getvalue())
        self.assertEqual(file.read_bytes(), b'{"build":"1","build":"2"}')
