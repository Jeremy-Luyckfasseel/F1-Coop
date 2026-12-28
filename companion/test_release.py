"""Private source download, short stock wraparound and packaged console tests."""

from base64 import b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

from . import career as c, compat, network as net, release
from .replay import pair
from .store import Store
from .test_compat import fake_game, write
from .test_telemetry import packets, read


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "save"

    def test_source_offer_exact_and_no_private_data(self):
        net.initialize(self.folder, c.new())
        with pair(self.folder) as p:
            key = net.read_key(self.folder / "guest.key")
            result = b64decode(net.request(p.address, "guest", key, "source"))
            self.assertEqual(result, release._bundle(release._files()))
            self.assertNotIn(key.hex().encode(), result)
            with ZipFile(BytesIO(result)) as archive:
                self.assertEqual(sorted(archive.namelist()), sorted(release.FILES))
                self.assertIn(b"AGPL", archive.read("UPSTREAM.md"))
                self.assertFalse(
                    any(
                        name.endswith((".key", ".sqlite", ".exe", ".erp"))
                        for name in archive.namelist()
                    )
                )
        with self.assertRaisesRegex(ValueError, "Unexpected"):
            release.build(b"bad runtime")

    def test_command_line_join_show_rejoin_and_leave(self):
        args = [sys.executable, "-X", "utf8", "-m", "companion"]

        def console(*cmd, lines=""):
            proc = subprocess.run(
                [*args, *cmd],
                input=lines,
                capture_output=True,
                timeout=20,
                encoding="utf-8",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertNotIn("Action incomplete", proc.stdout)
            return proc.stdout

        console("new", self.folder)
        with pair(self.folder) as p:
            port = str(p.address[1])
            host = ("play", self.folder, "--port", port)
            guest = ("join", p.address[0], self.folder / "guest.key", "--port", port)
            self.assertIn("Felipe Massa", console(*host, lines="grid\nquit\n"))
            self.assertIn(
                "Connected as guest", console(*guest, lines="show\nready\nquit\n")
            )
            self.assertIn(
                "Connected as host", console(*host, lines="ready\nsimulate\nquit\n")
            )
            self.assertIn(
                "Matching reports",
                console(*guest, lines="simulate\nreview\napprove\nquit\n"),
            )
            self.assertIn(
                "race  ", console(*host, lines="review\napprove\nstandings\nleave\n")
            )
            self.assertIn("qualifying", console(*guest, lines="history\nleave\n"))
            self.assertEqual(p.sync()["events"], 1)

    def test_short_stock_2025_to_2026_on_verified_copy(self):
        source = self.root / "original"
        net.initialize(source, c.new("stock", 2025, 24))
        original = Store(source / "career.sqlite")
        before = original.backup(self.root / "snapshot.sqlite")
        net.recover(self.root / "snapshot.sqlite", self.folder)
        profile = fake_game(self.root)
        home = profile["game_exe"].parent
        circuit = Path("environment_package/tracks/abu_dhabi")
        (home / circuit).mkdir(parents=True)
        write(home / "2025_asset_groups" / circuit / "abu_dhabi_common.erp", b"fixture")
        with pair(self.folder) as p:
            p.both("join")
            for year in (2025, 2026):
                report = compat.inspect_pc(profile, year)
                p.both("check", **report)
                for session in ("qualifying", "race"):
                    s = p.both("ready")
                    plan = (c.context(s), c.roster(s))
                    self.assertEqual(plan[0]["session"], session)
                    self.assertEqual(plan[0]["track"], 14 if year == 2025 else 0)
                    self.assertEqual(len(plan[1]), 20 if year == 2025 else 22)
                    for i, k in enumerate(c.PLAYERS):
                        raw = packets(
                            2026,
                            session=session,
                            guest=bool(i),
                            uid=100 * s["attempt"] + i,
                            target=plan,
                        )
                        p.action(k, "report", **read(plan, raw, k))
                    s = p.both("approve")
                self.assertTrue(s["results"])
                if year == 2025:
                    self.assertEqual(s["phase"], "contracts")
                    p.action("guest", "sign", team="williams", seat=1)
                    s = p.action("host", "sign", team="ferrari", seat=2)
                    self.assertFalse(s["results"])
                    self.assertFalse(s["checks"])
                    self.assertEqual(len(s["years"]), 1)
                    self.assertEqual(s["records"]["host"]["starts"], 1)
            p.verify_history()
            self.assertEqual((s["round"], s["events"]), (2, 4))
            self.assertEqual(s["records"]["host"]["starts"], 2)
            self.assertEqual(original.read()["checksum"], before)

    def test_release_checksums_if_packaged(self):
        manifest = release.ROOT / "SHA256SUMS.txt"
        if manifest.is_file():
            for line in manifest.read_text(encoding="utf-8").splitlines():
                digest, name = line.split("  ", 1)
                self.assertEqual(
                    sha256((release.ROOT / name).read_bytes()).hexdigest(), digest, name
                )
        else:
            self.assertEqual(len(set(release.FILES)), len(release.FILES))
