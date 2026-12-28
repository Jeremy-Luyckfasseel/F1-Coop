"""What this PC has for each year. Read-only: it looks in Swofty Launcher's add-on folder."""

import json
import os
from pathlib import Path

# Circuits from the calendars that F1 25 doesn't have, and the add-on that brings each one.
CIRCUITS = {
    "Sochi": ("mod.sochi", "Sochi Autodrom"),
    "Sepang": ("pajko.sepang", "Sepang"),
    "Hockenheim": ("pajko.hockenheim", "Hockenheim"),
    "Mugello": ("ryan_grobf1.mugello", "Mugello"),
    "Nürburgring": ("pajko.nurburgring", "Nurburgring"),
    "Portimão": ("pajko.portimao", "Portimao"),
    "Sakhir Outer": ("vmknolle.bahrain_outer", "Bahrain Outer"),
}


def season_ids(year):
    """(needed, looks) add-on IDs for a year. 2025 and 2026 come with the game."""
    if year >= 2025:
        return None, None
    base = f"swofty.swofty-seasons-{year}"
    return base, base + "-real"


def data_folder():
    chosen = os.environ.get("SWOFTY_DATA_DIR")
    folder = Path(chosen or Path(os.environ.get("LOCALAPPDATA", "")) / "Swofty")
    return folder if folder.is_dir() else None


def installed(folder=None):
    """Installed add-on versions by ID."""
    folder = folder or data_folder()
    found = {}
    if folder is None:
        return found
    for manifest in (folder / "addons").glob("*/swofty.json"):
        try:
            data = json.loads(manifest.read_text(encoding="utf-8"))
            found[str(data["id"])] = str(data["version"])
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return found


def launcher():
    """Swofty Launcher's program, if the player installed it."""
    import winreg

    folders = []
    path = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(root, path) as key:
                for i in range(winreg.QueryInfoKey(key)[0]):
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as entry:
                        try:
                            if "Swofty" in winreg.QueryValueEx(entry, "DisplayName")[0]:
                                place = winreg.QueryValueEx(entry, "InstallLocation")[0]
                                folders.append(Path(place.strip('"')))
                        except OSError:
                            continue
        except OSError:
            continue
    local = Path(os.environ.get("LOCALAPPDATA", ""))
    folders += [local / "Programs/SwoftyLauncher", local / "SwoftyLauncher"]
    folders += [Path(f"{d}:/SwoftyLauncher") for d in "CDEFGH"]
    for folder in folders:
        exe = folder / "bin/swofty-launcher.exe"
        if exe.is_file():
            return exe
    return None


def for_year(year, have=None):
    have = installed() if have is None else have
    base, looks = season_ids(year)
    if base is None:
        return dict(stock=True, ready=True, base=None, looks=None)
    return dict(
        stock=False,
        ready=base in have,
        base=dict(id=base, name=f"SWOFTY {year}", version=have.get(base)),
        looks=dict(id=looks, name=f"SWOFTY {year} Real Liveries", version=have.get(looks)),
    )
