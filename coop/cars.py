"""Puts the career's upgrades on the game's own 2025 and 2026 cars, as a Swofty Launcher add-on.

Every team's development becomes a small weight difference: the most developed car keeps the
game's own weight and the others get heavier. Both PCs write byte-identical files, because the
launcher compares them. How much lap time a kilogram costs is an estimate, not a measurement.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

from . import career, packs, pc, seasons
from .career import check

ADDON = "f1coop.upgrades"
PERCENT_PER_KG = 0.0308  # the estimate F1 Multiplayer uses (AGPL-3.0-or-later)
MAX_KG = 60
FOLDERS = {
    "mercedes": "mercedes",
    "red_bull": "redbull",
    "ferrari": "ferrari",
    "williams": "williams",
    "mclaren": "mclaren",
    "haas": "haas",
    "silverstone": "force_india",
    "enstone": "lotus",
    "faenza": "toro_rosso",
    "hinwil": "sauber",
    "cadillac": "gm_cadillac",
}


def supported(year):
    return year in (2025, 2026)


def kilograms(s):
    """Extra weight per team this round, whole kilograms."""
    ahead = {
        t["id"]: career.gain(s["dev"][t["id"]])
        - career.real_delta(s["year"], s["round"], t["id"])
        for t in seasons.season(s["year"])["teams"]
    }
    best = max(ahead.values())
    return {
        t: min(MAX_KG, round((best - v) / PERCENT_PER_KG)) for t, v in ahead.items()
    }


def stamp(s):
    """Which upgrades these are: the round, plus a mark of the weights themselves."""
    mark = career.digest([s["year"], kilograms(s)])[:8]
    return f"1.{s['year']}.{s['round']}+{mark}"


def files(s, game):
    """The add-on's two files as bytes, from the career and the list of the game's car archives."""
    check(supported(s["year"]), "Upgrades can only be put on the 2025 and 2026 cars for now")
    year = s["year"]
    top = Path(game) / "2025_asset_groups" / f"f1_{year}_vehicle_package" / "teams"
    records = {}
    for team, kg in sorted(kilograms(s).items()):
        folder = FOLDERS[team]
        archives = sorted((top / folder / "wep").glob("*.erp"), key=lambda p: p.name)
        check(archives, "F1 25's car files weren't found. Verify the game in Steam")
        for archive in archives if kg else ():
            records[f"{archive.stem}_{year}"] = dict(
                vtf=dict(stock=archive.relative_to(game).as_posix()),
                edits=[dict(path="chassis.mass", op="add", value=kg)],
            )
    manifest = dict(
        schema_version=1,
        id=ADDON,
        name="F1 Co-op upgrades",
        version=stamp(s),
        author="F1 Co-op",
        description=f"Your career's upgrades, {year} round {s['round']}. Made by F1 Co-op.",
        kind=["files"],
        category="cars",
        compat=dict(game="f1_25", launcher=">=1.13.24"),
        multiplayer="gameplay",
        coop=True,
    )
    pages = {
        "swofty.json": manifest,
        "registry/handling.json": {"vehicle.handling": records},
    }
    return {
        name: (json.dumps(value, indent=1, sort_keys=True) + "\n").encode("ascii")
        for name, value in pages.items()
    }


def write(s, game, folder):
    """Write the add-on into an empty folder."""
    folder = Path(folder)
    for name, body in files(s, game).items():
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
    return folder


def tool():
    exe = packs.launcher()
    check(exe, "Install Swofty Launcher to put upgrades on the cars")
    cli = exe.with_name("swofty.exe")
    check(
        cli.is_file(),
        "Swofty Launcher's swofty.exe is gone. Look in Windows Security under Protection history, "
        "or install Swofty Launcher again",
    )
    return cli


def swofty(*args, data=None, timeout=120):
    """Run the launcher's own command line. `data` keeps a test away from the real add-ons."""
    env = dict(os.environ)
    if data:
        env["SWOFTY_DATA_DIR"] = str(data)
    try:
        done = subprocess.run(
            [str(tool()), *map(str, args)],
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=subprocess.CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired:
        raise career.Refused("Swofty Launcher took too long. Close it and try again") from None
    said = (done.stdout + "\n" + done.stderr).strip()
    if done.returncode:
        last = said.splitlines()[-1] if said else "no reason given"
        raise career.Refused(f"Swofty Launcher refused the upgrades: {last[:160]}")
    return said


def install(s, data=None):
    """Make the add-on for this round and hand it to Swofty Launcher. Returns its version."""
    game = pc.game_folder()
    check(game, "F1 25 wasn't found on this PC")
    check(not pc.game_running(), "Close F1 25 first")
    folder = Path(tempfile.mkdtemp(prefix="f1coop-"))
    try:
        write(s, game, folder / ADDON)
        swofty("addons", "install", folder / ADDON, data=data)
        swofty("addons", "enable", ADDON, data=data)
    finally:
        shutil.rmtree(folder, ignore_errors=True)
    return stamp(s)


def remove(data=None):
    """Take the upgrades out of Swofty Launcher again. Only ever our own add-on."""
    check(not pc.game_running(), "Close F1 25 first")
    swofty("addons", "remove", "--yes", ADDON, data=data)


def on_cars(folder=None):
    """Version of the upgrades now installed in Swofty Launcher, if any."""
    return packs.installed(folder).get(ADDON)
