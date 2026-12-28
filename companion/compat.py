"""Read-only local inspections, anonymous reports, and a stock lobby preflight.

An inventory is evidence of files on disk, never proof of rights, game state,
or a working multiplayer connection. No code in a scanned folder is loaded.
"""

from __future__ import annotations

import argparse
import fnmatch
import hashlib
import json
import math
import os
import re
import stat
import struct
import sys
import unicodedata
import xml.etree.ElementTree as ET
import zlib
from pathlib import Path

from . import seasons

YEARS = range(2016, 2027)
STOCK = (2025, 2026)
_TEAM_FOLDERS = (
    "mercedes",
    "ferrari",
    "redbull",
    "mclaren",
    "force_india",
    "lotus",
    "williams",
    "toro_rosso",
    "sauber",
    "haas",
    "gm_cadillac",
)
_HEX = r"[0-9a-f]{64}"
_BUILD = r"[0-9]{1,12}(?:\.[0-9]{1,8}){0,3}"
_VERSION = r"[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}"
_RELEASE = rf"{_VERSION}(?:\+[0-9a-f]{{8}})?"
_PUBLIC_ADDON = (
    r"(?:swofty\.(?:core|classic-seasons(?:-20(?:1[6-9]|2[0-4]))?"
    r"|swofty-seasons-20(?:1[6-9]|2[0-4])(?:-real)?)|f1mp\.league)"
)
_ANON = rf"(?:{_PUBLIC_ADDON}|private\.{_HEX})"


class _Problem(ValueError):
    """A validation error safe to show in a shared diagnostic."""


def _check(test, reason="Invalid report field"):
    if not test:
        raise _Problem(reason)


def _matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def _integer(value, low=0, high=65535):
    return type(value) is int and low <= value <= high


def _fields(obj, keys):
    _check(
        isinstance(obj, dict) and set(obj) == set(keys.split()),
        "Unexpected or missing fields",
    )


def _no_duplicates(pairs):
    obj = dict(pairs)
    _check(len(pairs) == len(obj), "Duplicate JSON key")
    return obj


def _read_json(path):
    info = _local_file(path)
    _check(
        stat.S_ISREG(info.st_mode) and info.st_size < 8 * 1024**2,
        "Invalid JSON file size",
    )
    obj = json.loads(
        path.read_text(encoding="utf-8-sig"), object_pairs_hook=_no_duplicates
    )
    _check(isinstance(obj, dict), "Expected a JSON object")
    return obj


def _local_file(path):
    info = path.lstat()
    _check(
        not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
        and not stat.S_ISLNK(info.st_mode),
        "Links and junctions are unsupported",
    )
    return info


def _hash(path):
    before = _local_file(path)
    _check(stat.S_ISREG(before.st_mode), "Expected a regular file")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = _local_file(path)
    _check(
        (before.st_mtime_ns, before.st_size) == (after.st_mtime_ns, after.st_size),
        "Files changed during inspection, retry with applications closed",
    )
    return digest


def _tree(folder):
    """Hash relative names and binary contents without exporting filenames."""
    digest = hashlib.sha256()

    def visit(directory):
        _check(stat.S_ISDIR(_local_file(directory).st_mode))
        for path in sorted(directory.iterdir(), key=lambda p: p.name):
            if stat.S_ISDIR(_local_file(path).st_mode):
                visit(path)
            else:
                digest.update(path.relative_to(folder).as_posix().encode() + b"\0")
                digest.update(bytes.fromhex(_hash(path)))

    visit(folder)
    return digest.hexdigest()


def _addon_id(value):
    _check(_matches(r"[a-z0-9_-]+(?:\.[a-z0-9_-]+)+", value), "Invalid manifest ID")
    return (
        value
        if _matches(_PUBLIC_ADDON, value)
        else "private." + hashlib.sha256(value.encode()).hexdigest()
    )


def _manifest(root):
    # The adapter reads the v1 identity and compatibility subset, never native operations.
    doc = _read_json(root / "swofty.json")
    _check(
        type(doc["schema_version"]) is int and doc["schema_version"] == 1,
        "Unsupported manifest schema",
    )
    _check(doc.get("compat", {}).get("game", "f1_25") == "f1_25", "Wrong target game")
    _check(_matches(_RELEASE, doc["version"]), "Unsupported add-on release version")
    _check(all(isinstance(doc[k], str) and doc[k].strip() for k in ("name", "author")))
    return doc


def _addons(roots):
    _check(isinstance(roots, list) and len(roots) <= 64)
    folders = [Path(p) for p in roots]
    digests = [_tree(p) for p in folders]
    manifests = [_manifest(p) for p in folders]
    ids = [m["id"] for m in manifests]
    _check(len(set(ids)) == len(ids), "Duplicate add-on")
    result = []
    for data, digest in zip(manifests, digests, strict=True):
        required = {}
        for req in data.get("requires", []):
            key = _addon_id(req["id"])
            _check(key not in required, "Duplicate dependency")
            required[key] = req.get("version", "*") or "*"
        after = set()
        for pat in data.get("load_after", []):
            _check(_matches(r"[a-z0-9_*.-]+", pat), "Unsupported load pattern")
            after.update(
                _addon_id(i)
                for i in ids
                if i != data["id"] and fnmatch.fnmatchcase(i, pat)
            )
        result.append(
            {
                "id": _addon_id(data["id"]),
                "version": data["version"],
                "sha256": digest,
                "requires": required,
                "after": sorted(after),
                "conflicts": sorted(
                    _addon_id(item["id"]) for item in data.get("conflicts", [])
                ),
                "license_declared": bool(data.get("license")),
                "native": bool(
                    "native" in data.get("kind", [])
                    or data.get("operations", {}).get("native")
                    or data.get("launcher")
                ),
            }
        )
    return result


def _dependency_failures(addons):
    seen = {}
    present = {a["id"] for a in addons}
    for addon in addons:
        name = addon["id"]
        for key, rule in addon["requires"].items():
            if key not in present:
                yield f"{name} needs {key} {rule}"
            elif key not in seen:
                yield f"{key} must load before {name}"
            elif rule != "*":
                actual = tuple(map(int, seen[key].partition("+")[0].split(".")))
                version = rule.lstrip("<=>")
                operator = rule.removesuffix(version)
                target = tuple(map(int, version.split(".")))
                if not {
                    "=": actual == target,
                    ">=": actual >= target,
                    "<=": actual <= target,
                    ">": actual > target,
                    "<": actual < target,
                }[operator]:
                    yield f"{name} needs {key} {rule}, found {seen[key]}"
        for key in addon["after"]:
            if key not in seen:
                yield f"{key} should load before {name}"
        for key in addon["conflicts"]:
            if key in present:
                yield f"{name} conflicts with {key}"
        seen[name] = addon["version"]


def _steam_build(root):
    manifest = root.parent.parent / "appmanifest_3059520.acf"
    values = dict(
        re.findall(r'"([^"]+)"\s*"([^"]*)"', manifest.read_text(encoding="utf-8"))
    )
    _check(
        values["appid"] == "3059520" and values["installdir"] == root.name,
        "Steam manifest does not match F1 25",
    )
    _check(
        values["StateFlags"] == "4",
        "Finish Steam updates and close F1 25 before scanning",
    )
    return values["buildid"]


def _find_steam():
    roots = [
        Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")) / "Steam"
    ]
    if sys.platform == "win32":
        import winreg

        for hive, key, field in (
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Valve\Steam", "SteamPath"),
            (
                winreg.HKEY_LOCAL_MACHINE,
                r"SOFTWARE\WOW6432Node\Valve\Steam",
                "InstallPath",
            ),
        ):
            try:
                with winreg.OpenKey(hive, key) as handle:
                    roots.append(Path(winreg.QueryValueEx(handle, field)[0]))
            except OSError:
                pass
    for root in roots:
        libraries = root / "steamapps/libraryfolders.vdf"
        if not libraries.is_file():
            continue
        paths = re.findall(r'"path"\s*"([^"]+)"', libraries.read_text(encoding="utf-8"))
        for candidate in [root] + [Path(p.replace("\\\\", "\\")) for p in paths]:
            game = candidate / "steamapps/common/F1 25"
            if (game / "F1_25.exe").is_file() and (
                game.parent.parent / "appmanifest_3059520.acf"
            ).is_file():
                return game
    raise _Problem(
        "Steam copy not detected, select --game-dir or supply a private profile"
    )


def _udp(path):
    if not path.exists():
        return 0, False, 0, False
    _check(path.stat().st_size < 2 * 1024**2)
    node = ET.parse(path).find(".//udp")
    if node is None:
        return 0, False, 0, False
    return (
        int(node.get("format", "0")),
        node.get("enabled") == "true",
        int(node.get("port", "0")),
        node.get("ip") in {"127.0.0.1", "localhost"}
        and node.get("broadcast") == "false",
    )


def _inventory(exe):
    _check(exe.name.lower() == "f1_25.exe", "Select F1_25.exe")
    _check(_local_file(exe).st_size > 0, "Empty game executable")
    root = exe.parent
    groups = root / "2025_asset_groups"
    cars = {}
    for year in STOCK:
        base = groups / f"f1_{year}_vehicle_package/teams"
        names = _TEAM_FOLDERS[:10] if year == 2025 else _TEAM_FOLDERS
        files = [base / f"{n}/wep/{n}.erp" for n in names]
        if all(p.is_file() and p.stat().st_size > 0 for p in files):
            cars[str(year)] = hashlib.sha256(
                "".join(_hash(p) for p in files).encode()
            ).hexdigest()
    tracks = {}
    for key, track_id in seasons.TRACK_IDS.items():
        relative = f"environment_package/tracks/{key}"
        erp = groups / relative / f"{key}_common.erp"
        if (root / relative).is_dir() and erp.is_file() and erp.stat().st_size > 0:
            tracks[str(track_id)] = _hash(erp)
    loader = any((root / marker).exists() for marker in ("swofty", "version.dll"))
    return _hash(exe), cars, tracks, loader


def _native_ids(year):
    return {
        key: number
        for key in seasons.lineup(year, 1)
        if year in STOCK and (number := seasons.team_id(year, key)) is not None
    }


def inspect_pc(profile: dict, year: int = 2016) -> dict:
    """Local profile only. Paths, logs, settings and names stay local."""
    _check(type(year) is int and year in YEARS)
    _check(
        isinstance(profile, dict)
        and profile.keys()
        <= set(
            "game_exe store build telemetry telemetry_enabled telemetry_port telemetry_loopback "
            "udp_xml installed track_ids addons season_dir".split()
        ),
        "Unknown profile field",
    )
    store = profile["store"]
    exe = Path(profile["game_exe"]) if profile.get("game_exe") else None
    build = profile.get("build")
    exe_hash, cars, tracks, loader = None, {}, {}, False
    if exe:
        if store == "steam":
            detected = _steam_build(exe.parent)
            _check(
                build is None or build == detected, "Profile build differs from Steam"
            )
            build = detected
        exe_hash, cars, tracks, loader = _inventory(exe)
    if "telemetry" in profile:
        udp = (
            profile["telemetry"],
            profile.get("telemetry_enabled", False),
            profile.get("telemetry_port", 20777),
            profile.get("telemetry_loopback", False),
        )
    else:
        default = (
            Path.home()
            / "Documents/My Games/F1 25/hardwaresettings/hardware_settings_config.xml"
        )
        udp = _udp(Path(profile.get("udp_xml", default)))
    team_ids = _native_ids(year)
    stage = None
    if "season_dir" in profile:
        stage, team_ids = validate_pack(Path(profile["season_dir"]), year)
    report = {
        "schema": 1,
        "year": year,
        "store": store,
        "build": build,
        "exe_sha256": exe_hash,
        "car_sha256": cars,
        "track_sha256": tracks,
        "installed": sorted(profile.get("installed", list(map(int, cars)))),
        "track_ids": sorted(profile.get("track_ids", list(map(int, tracks)))),
        "telemetry": udp[0],
        "telemetry_enabled": udp[1],
        "telemetry_port": udp[2],
        "telemetry_loopback": udp[3],
        "team_ids": team_ids,
        "addons": _addons(profile.get("addons", [])),
        "loader_found": loader,
        "season_sha256": stage,
    }
    validate_report(report, year)
    return report


def validate_report(report: dict, year: int) -> None:
    """Whitelist the entire wire schema before storage or display."""
    _fields(
        report,
        "schema year store build exe_sha256 car_sha256 track_sha256 installed "
        "track_ids telemetry telemetry_enabled telemetry_port telemetry_loopback team_ids "
        "addons loader_found season_sha256",
    )
    _check(
        type(year) is int and year in YEARS and _integer(report["year"], year, year),
        "Wrong year",
    )
    _check(_integer(report["schema"], 1, 1) and report["store"] in ("steam", "ea"))
    _check(_matches(_BUILD, report["build"]), "Use a numeric game build")
    for field in ("exe_sha256", "season_sha256"):
        _check(report[field] is None or _matches(_HEX, report[field]))
    for field in ("telemetry_enabled", "telemetry_loopback", "loader_found"):
        _check(type(report[field]) is bool)
    for field in ("telemetry", "telemetry_port"):
        _check(_integer(report[field]))
    for field, hashed, ids in (
        ("track_ids", "track_sha256", set(seasons.TRACK_IDS.values())),
        ("installed", "car_sha256", set(STOCK)),
    ):
        chosen = report[field]
        _check(
            isinstance(chosen, list)
            and all(type(i) is int and i in ids for i in chosen)
        )
        _check(chosen == sorted(set(chosen)))
        table = report[hashed]
        _check(isinstance(table, dict) and table.keys() <= {str(k) for k in ids})
        _check(all(_matches(_HEX, v) for v in table.values()))
    team_ids = report["team_ids"]
    _check(
        isinstance(team_ids, dict) and team_ids.keys() <= seasons.lineup(year, 1).keys()
    )
    _check(all(_integer(i, 0, 65534) for i in team_ids.values()))
    _check(len(team_ids) == len(set(team_ids.values())))
    if report["season_sha256"] is None:
        _check(team_ids == _native_ids(year), "Unexpected team IDs")
    addons = report["addons"]
    _check(isinstance(addons, list) and len(addons) <= 64)
    for item in addons:
        _fields(
            item, "id version sha256 requires after conflicts license_declared native"
        )
        _check(_matches(_ANON, item["id"]) and _matches(_RELEASE, item["version"]))
        _check(_matches(_HEX, item["sha256"]))
        _check(type(item["license_declared"]) is bool and type(item["native"]) is bool)
        required = item["requires"]
        _check(isinstance(required, dict) and len(required) <= 64)
        for key, rule in required.items():
            _check(
                _matches(_ANON, key) and _matches(rf"\*|(?:=|[<>]=?){_VERSION}", rule),
                "Unsupported dependency expression",
            )
        for field in ("after", "conflicts"):
            refs = item[field]
            _check(
                isinstance(refs, list)
                and len(refs) <= 64
                and all(_matches(_ANON, v) for v in refs)
            )
    _check(len(addons) == len({a["id"] for a in addons}), "Duplicate add-on")


def _blockers(report, year):
    if not (
        report["telemetry_enabled"]
        and report["telemetry_loopback"]
        and report["telemetry_port"]
    ):
        yield "UDP must be enabled to loopback with broadcast off and a valid port"
    if report["telemetry"] not in STOCK or (
        year == 2026 and report["telemetry"] != 2026
    ):
        yield "Unsupported telemetry format for this year"
    if not report["exe_sha256"]:
        yield "Missing local executable hash"
    if not report["track_ids"] or not all(
        str(i) in report["track_sha256"] for i in report["track_ids"]
    ):
        yield "Missing local track files"
    if year in STOCK:
        if year not in report["installed"] or str(year) not in report["car_sha256"]:
            yield "Stock team files incomplete or season not selected"
        if report["team_ids"].keys() != seasons.lineup(year, 1).keys():
            yield "Incomplete team mapping"
    if report["loader_found"] or report["addons"] or report["season_sha256"]:
        yield "Use an unmodified official game for private online play"
    yield from _dependency_failures(report["addons"])
    for item in report["addons"]:
        if item["id"].startswith("swofty.classic-seasons"):
            yield "Legacy Classic Seasons withdrawn over asset rights"
        if item["id"] == f"swofty.swofty-seasons-{year}":
            if not any(a["id"] == item["id"] + "-real" for a in report["addons"]):
                yield "Season listing describes parody liveries"


def compare_reports(host: dict, guest: dict, year: int = 2016) -> list[str]:
    """No errors means matching stock prerequisites only, never live verification."""
    errors = []
    for role, report in (("Host", host), ("Guest", guest)):
        try:
            validate_report(report, year)
        except ValueError as exc:
            return [f"{role} report rejected. {exc}"]
        errors.extend(f"{role} — {reason}" for reason in _blockers(report, year))
    if year not in STOCK:
        errors.append(f"{year} blocked. No verified authorized online season adapter")
    for field in (
        "store",
        "build",
        "installed",
        "telemetry",
        "track_ids",
        "team_ids",
        "exe_sha256",
        "car_sha256",
        "track_sha256",
        "season_sha256",
    ):
        if host[field] != guest[field]:
            errors.append(f"PCs differ on {field}")
    a, b = ({item["id"]: item for item in p["addons"]} for p in (host, guest))
    if a.keys() != b.keys():
        errors.append("PCs have different add-ons")
    elif list(a) != list(b):
        errors.append("PCs have different add-on load order")
    for name in sorted(a.keys() & b.keys()):
        for field in a[name]:
            if a[name][field] != b[name][field]:
                errors.append(f"PCs differ on {name} {field}")
    return errors


def _token(name):
    letters = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", letters.lower()).removesuffix("jr")


def audit_registry(folder, year, support=None):
    """Audit the fork's declarative v1 file layout, without assuming native registries match."""
    manifest = _manifest(folder)
    namespace = manifest["id"]
    issues = []
    summary = {
        "adapter": "declarative-v1",
        "id": _addon_id(namespace),
        "release": manifest["version"],
        "issues": issues,
        "teams": 0,
        "entries": 0,
    }
    if namespace.startswith("swofty.classic-seasons"):
        issues.append("Withdrawn family. Fixture analysis only.")
    if namespace.startswith("swofty.swofty-seasons-"):
        issues.append(
            "Current family. No verified free multiplayer use with anti-cheat intact."
        )
    if not (folder / "registry/content.json").is_file():
        issues.append(
            "No static content registry. Native registration cannot be verified without code execution."
        )
        return summary
    content = _read_json(folder / "registry/content.json")
    package = content["content.package"][f"f1_{year}"]
    _check(package["season"] == year, "Wrong season registry")
    root = support or folder
    provider = _manifest(root)["id"]
    drivers = root / "registry/drivers.json"
    identities = _read_json(drivers)["driver.identity"] if drivers.exists() else {}
    calibration = root / "data/ai_slots.json"
    slots = _read_json(calibration)["slots"] if calibration.exists() else {}
    liveries = folder / "assets/liveries.json"
    ops = _read_json(liveries)["ops"] if liveries.exists() else []
    archives = {
        (op["source"], op["target"].casefold())
        for op in ops
        if op.get("op") == "file.put"
    }
    expected = seasons.lineup(year, 1)
    aliases = dict(
        zip(
            _TEAM_FOLDERS,
            (
                "mercedes",
                "ferrari",
                "red_bull",
                "mclaren",
                "silverstone",
                "enstone",
                "williams",
                "faenza",
                "hinwil",
                "haas",
                "cadillac",
            ),
            strict=True,
        )
    )
    used = set()
    seen = set()
    ai_profiles = set()

    def lookup(kind, key):
        prefix, _, local = key.partition("/")
        if prefix == namespace:
            return content.get(kind, {}).get(local, {})
        return {}

    for row in package["teams"]:
        summary["teams"] += 1
        key = aliases.get(row["key"], row["key"])
        if key in seen or key not in expected:
            issues.append("Duplicate or unknown team key")
            continue
        seen.add(key)
        planned = {(_token(name), seasons.number(year, name)) for name in expected[key]}
        actual = set()
        for driver in row["drivers"]:
            summary["entries"] += 1
            owner, _, driver_key = driver["driver"].partition("/")
            if owner != "game" and not (owner == provider and driver_key in identities):
                issues.append(f"{key} — unresolved driver reference")
            actual.add((_token(driver_key), driver["number"]))
        if actual != planned or len(row["drivers"]) != 2:
            issues.append(f"{key} — opening drivers or numbers differ")
        vehicle = lookup("vehicle", row["vehicle"])
        package_row = lookup("vehicle.package", vehicle.get("package", ""))
        if (
            not vehicle
            or not package_row.get("resource_path")
            or row["vehicle"] in used
        ):
            issues.append(f"{key} — missing or reused vehicle reference")
        used.add(row["vehicle"])
        livery = lookup("livery", vehicle.get("livery", ""))
        archive = livery.get("archive")
        slot = vehicle.get("ai", {}).get("asset_filename", row["key"])
        target = package_row.get("resource_path", "").replace("[FILENAME]", slot)
        if (
            livery.get("vehicle") != row["vehicle"]
            or (archive, f"2025_asset_groups/{target}.erp".casefold()) not in archives
        ):
            issues.append(f"{key} — livery or archive reference not resolved")
        elif (
            not _matches(r"cars/[a-zA-Z0-9_/-]+\.erp", archive)
            or not (folder / archive).is_file()
        ):
            issues.append(f"{key} — livery archive unavailable")
        if slot in ai_profiles:
            issues.append(
                f"{key} — shared AI slot, relative pace requires verification"
            )
        ai_profiles.add(slot)
        if type(slots.get(slot)) not in (int, float) or not math.isfinite(slots[slot]):
            issues.append(f"{key} — missing AI calibration")
    if seen != set(expected):
        issues.append("Incomplete team coverage")
    summary["unique_ai_slots"] = len(ai_profiles)
    return summary


def make_template(year):
    """Personal asset inventory. Deliberately separate from game archives."""
    return {
        "schema": "original-v1",
        "year": year,
        "teams": {
            t["id"]: {
                "team": t["name"],
                "chassis": t["chassis"],
                "opener": t["drivers"],
                "qualifying_gap_percent": t["gap_percent"],
                "team_id": _native_ids(year).get(t["id"]),
                "ai_slot": None,
                "geometry": f'{t["id"]}.glb',
                "livery": f'{t["id"]}.png',
                "source": "",
                "license": "",
                "permission": None,
            }
            for t in seasons.season(year)["teams"]
        },
    }


def _geometry(path):
    """Check GLB envelope, embedded binary and a UV-mapped mesh, not visual fidelity."""
    with path.open("rb") as f:
        magic, version, size, length, kind = struct.unpack("<4sIII4s", f.read(20))
        _check(
            (magic, version, size, kind) == (b"glTF", 2, path.stat().st_size, b"JSON")
            and 0 < length <= 8 * 1024**2
            and not length % 4,
            "Expected binary glTF 2.0",
        )
        doc = json.loads(f.read(length), object_pairs_hook=_no_duplicates)
        payload, tag = struct.unpack("<I4s", f.read(8))
        _check(
            tag == b"BIN\0"
            and payload > 0
            and f.tell() + payload == size
            and not payload % 4
        )
    _check(
        doc["asset"]["version"] == "2.0"
        and len(doc["buffers"]) == 1
        and not any("uri" in entry for entry in doc["buffers"] + doc.get("images", [])),
        "Use a self-contained glTF with embedded data",
    )
    limit = doc["buffers"][0]["byteLength"]
    _check(0 <= payload - limit < 4)
    attributes = doc["meshes"][0]["primitives"][0]["attributes"]
    count = None
    for attr, shape, width in (("POSITION", "VEC3", 12), ("TEXCOORD_0", "VEC2", 8)):
        _check(
            _integer(attributes[attr], 0, len(doc["accessors"]) - 1),
            "Invalid accessor index",
        )
        access = doc["accessors"][attributes[attr]]
        _check(
            _integer(access["bufferView"], 0, len(doc["bufferViews"]) - 1),
            "Invalid buffer index",
        )
        view = doc["bufferViews"][access["bufferView"]]
        stride = view.get("byteStride", width)
        start = access.get("byteOffset", 0)
        _check(
            access["type"] == shape
            and access["componentType"] == 5126
            and _integer(access["count"], 3, limit // width)
            and (count is None or count == access["count"])
            and view["buffer"] == 0
            and _integer(view["byteLength"], width, limit)
            and _integer(view.get("byteOffset", 0), 0, limit - view["byteLength"])
            and _integer(stride, width, 252)
            and not stride % 4
            and _integer(start, 0, view["byteLength"])
            and not start % 4
            and start + (access["count"] - 1) * stride + width <= view["byteLength"],
            "Expected vertex and UV buffers",
        )
        count = access["count"]


def _livery(path):
    """Check PNG chunk framing, signatures and CRCs without decompressing untrusted images."""
    with path.open("rb") as f:
        _check(f.read(8) == b"\x89PNG\r\n\x1a\n", "Expected a PNG livery")
        first, data = True, False
        while True:
            size, kind = struct.unpack(">I4s", f.read(8))
            _check(size <= 64 * 1024**2, "PNG chunk too large")
            block = f.read(size)
            _check(
                len(block) == size
                and zlib.crc32(block, zlib.crc32(kind))
                == struct.unpack(">I", f.read(4))[0],
                "Corrupt PNG chunk",
            )
            if first:
                _check(
                    kind == b"IHDR"
                    and size == 13
                    and min(struct.unpack(">II", block[:8])) > 0
                )
                first = False
            elif kind == b"IDAT" and size:
                data = True
            elif kind == b"IEND":
                _check(data and not size and not f.read(1), "Incomplete PNG image")
                return


def validate_pack(folder, year):
    digest = _tree(folder)
    doc = _read_json(folder / "season.json")
    _fields(doc, "schema year teams")
    template = make_template(year)
    _check(
        doc["schema"] == template["schema"] and _integer(doc["year"], year, year),
        "Wrong import year or schema",
    )
    _check(doc["teams"].keys() == template["teams"].keys(), "Different team list")
    ids, slots, hashes = {}, set(), set()
    for key, spec in template["teams"].items():
        team = doc["teams"][key]
        changeable = {"team_id", "ai_slot", "source", "license", "permission"}
        _check(
            team.keys() == spec.keys()
            and all(team[k] == spec[k] for k in spec.keys() - changeable),
            f"{key} — wrong car, drivers or baseline",
        )
        _check(
            team["permission"] in ("original", "authorized-private-use")
            and all(
                isinstance(team[k], str) and team[k].strip()
                for k in ("source", "license")
            ),
            f"{key} — supply provenance, license and permission",
        )
        _check(
            _integer(team["team_id"], 0, 65534)
            and team["team_id"] not in ids.values()
            and _integer(team["ai_slot"])
            and team["ai_slot"] not in slots,
            f"{key} — invalid or duplicate IDs",
        )
        ids[key] = team["team_id"]
        slots.add(team["ai_slot"])
        for field, validator in (("geometry", _geometry), ("livery", _livery)):
            path = folder / spec[field]
            _check(path.is_file(), f"{key} — missing {field}")
            fingerprint = _hash(path)
            _check(fingerprint not in hashes, f"{key} — duplicated {field} bytes")
            hashes.add(fingerprint)
            validator(path)
    return digest, ids


def _arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    scan = commands.add_parser(
        "scan", help="Export redacted inventory. Default: auto-detect Steam."
    )
    scan.add_argument("profile", type=Path, nargs="?")
    scan.add_argument(
        "--game-dir", type=Path, help="Override the Steam install directory"
    )
    compare = commands.add_parser(
        "compare", help="Check shared inventory prerequisites"
    )
    compare.add_argument("host", type=Path)
    compare.add_argument("guest", type=Path)
    template = commands.add_parser(
        "template", help="Create an empty authorized intake manifest"
    )
    validate = commands.add_parser(
        "validate", help="Check staged original or authorized assets"
    )
    validate.add_argument("folder", type=Path)
    audit = commands.add_parser(
        "audit", help="Inspect a v1 declarative Swofty registry"
    )
    audit.add_argument("folder", type=Path)
    audit.add_argument("--support", type=Path)
    for sub in (scan, compare, validate, template, audit):
        sub.add_argument("--year", type=int, default=2016, choices=YEARS)
    for sub in (scan, template):
        sub.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.command == "scan" and args.profile and args.game_dir:
        parser.error("Choose either a profile or --game-dir")
    return args


def main():
    args = _arguments()
    try:
        if args.command == "compare":
            failures = compare_reports(
                _read_json(args.host), _read_json(args.guest), args.year
            )
            print(
                "\n".join(failures)
                or "Matching stock prerequisites. Live verification pending."
            )
            return int(bool(failures))
        if args.command == "validate":
            digest, _ = validate_pack(args.folder, args.year)
            print(
                f"Staged inputs consistent. SHA-256 {digest}. No game or rights verification."
            )
            return 0
        if args.command == "audit":
            audit = audit_registry(args.folder, args.year, args.support)
            print(json.dumps(audit, indent=2))
            return int(bool(audit["issues"]))
        if args.command == "scan":
            profile = (
                _read_json(args.profile)
                if args.profile
                else {
                    "store": "steam",
                    "game_exe": (args.game_dir or _find_steam()) / "F1_25.exe",
                }
            )
            data = inspect_pc(profile, args.year)
        else:
            data = make_template(args.year)
        content = json.dumps(data, indent=2, sort_keys=True) + "\n"
        if args.output:
            # Exclusive create prevents destroying an existing report or a private profile.
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(content)
        else:
            print(content, end="")
        return 0
    except FileExistsError:
        print("Output already exists. Choose a new filename.", file=sys.stderr)
    except (
        OSError,
        KeyError,
        TypeError,
        AttributeError,
        IndexError,
        ET.ParseError,
        RecursionError,
        struct.error,
        json.JSONDecodeError,
    ):
        print(
            "Read failed. Check paths, permissions and document structure locally.",
            file=sys.stderr,
        )
    except ValueError as exc:
        print(str(exc) if type(exc) is _Problem else "Malformed input", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
