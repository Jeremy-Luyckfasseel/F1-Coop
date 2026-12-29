"""What is installed here, and whether both PCs match. It only reads files and changes nothing.

The game is compared with Steam's own list of its files, so one PC alone can already tell that
something was changed. Add-ons for Swofty Launcher get a fingerprint of everything in them, so two
copies with the same version number but other files are noticed too.
"""

from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import re
import struct

from . import career, cars, packs, pc, seasons

SCHEMA = 1  # of a round's profile and of what one PC tells the other
MOST = 60  # add-ons that are compared
NAMES = 4  # how many files are named; the rest is only counted
# EA's anti-cheat updates itself, without Steam knowing.
OWN_UPDATES = "eaanticheat."
# Left behind by older updates of the game itself. They don't do anything.
LEFTOVERS = {"dbdata.dll", "f1_25_trial.exe", "vroriginselector.exe"}
FOLDER_FLAG = 64
HARMLESS = re.compile(r"(^|/)(desktop\.ini|thumbs\.db|[^/]*\.(txt|log|bak|url|md))$", re.I)
BUILT_IN = {"swofty.core"}  # part of the launcher itself, so never in the add-ons folder
ALWAYS = ["teamsimplified.mods"]  # the launcher turns it on by itself when it is installed
PIECE = 1 << 20


class Stopped(Exception):
    """The player starts driving or closes the app, so the disk has to be left alone."""


def hexdigest(path, kind, stop=lambda: False):
    out = kind()
    with open(path, "rb") as file:
        while piece := file.read(PIECE):
            if stop():
                raise Stopped
            out.update(piece)
    return out.hexdigest()


def fields(data):
    """The (number, value) pairs of a protocol buffer."""
    at = 0

    def number():
        nonlocal at
        out = shift = 0
        while True:
            byte = data[at]
            at += 1
            out |= (byte & 127) << shift
            shift += 7
            if byte < 128:
                return out

    while at < len(data):
        key = number()
        kind = key & 7
        if kind == 0:
            yield key >> 3, number()
            continue
        size = {1: 8, 5: 4}.get(kind)
        if kind == 2:
            size = number()
        if size is None or at + size > len(data):
            raise ValueError("Not a file list")
        yield key >> 3, data[at : at + size]
        at += size


def file_list(path):
    """{path in lower case: (size, SHA-1)} from one of Steam's own lists."""
    raw, at, out = Path(path).read_bytes(), 0, {}
    while at + 8 <= len(raw):
        magic, size = struct.unpack_from("<II", raw, at)
        part, at = raw[at + 8 : at + 8 + size], at + 8 + size
        if magic != 0x71F617D0:
            continue
        for number, item in fields(part):
            if number != 1:
                continue
            file = {n: v for n, v in fields(item) if n in (1, 2, 3, 5)}
            if file.get(3, 0) & FOLDER_FLAG:
                continue
            name = file[1].decode("utf-8").replace("\\", "/").lower()
            out[name] = (file.get(2, 0), file.get(5, b"").hex())
    if not out:
        raise ValueError("Not a file list")
    return out


def official(game):
    """(files, when Steam last updated them), or None when Steam's lists aren't all here."""
    steam, library = pc.steam_folder(), Path(game).parent.parent
    try:
        text = (library / f"appmanifest_{pc.STEAM_APP}.acf").read_text("utf-8", "replace")
        depots = text[text.index('"InstalledDepots"') :]
        depots = depots[: re.search(r"\n\t}", depots).end()]
        updated = int(re.search(r'"LastUpdated"\s+"(\d+)"', text)[1])
        files = {}
        for depot, mark in re.findall(r'"(\d+)"\s*{\s*"manifest"\s+"(\d+)"', depots):
            files |= file_list(steam / "depotcache" / f"{depot}_{mark}.manifest")
        return (files, updated) if files else None
    except (OSError, ValueError, IndexError, KeyError, TypeError, AttributeError):
        return None


def walk(folder):
    """(path with /, entry) of every file below a folder. Links are left alone."""
    todo = [(str(folder), "")]
    while todo:
        place, before = todo.pop()
        with os.scandir(place) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    todo.append((entry.path, f"{before}{entry.name}/"))
                elif entry.is_file(follow_symlinks=False):
                    yield before + entry.name, entry


def game(folder=None, stop=lambda: False):
    """Is F1 25 here the unchanged one? Sizes for everything, SHA-1 for what changed since Steam."""
    folder = folder or pc.game_folder()
    out = dict(build=pc.game_build(), state="unknown", changed=[], extra=[], missing=[], count=0, extras=0)
    known = folder and official(folder)
    if not known:
        return out
    files, updated = known
    left = {n for n in files if not n.startswith(OWN_UPDATES)}
    changed, extra = [], []
    try:
        for name, entry in walk(folder):
            small = name.lower()
            if small.startswith(OWN_UPDATES) or small in LEFTOVERS:
                continue
            if small not in files:
                if not HARMLESS.search(small):
                    extra.append(name)
                continue
            left.discard(small)
            size, mark = files[small]
            info = entry.stat()
            if info.st_size != size:
                changed.append(name)
            elif info.st_mtime > updated + 60 and mark:
                if hexdigest(entry.path, sha1, stop) != mark:
                    changed.append(name)
    except OSError:
        return out  # a drive that went to sleep, or a file that is being updated
    out["count"], out["extras"] = len(changed) + len(extra) + len(left), len(extra)
    out["state"] = "changed" if out["count"] else "stock"
    for key, names in dict(changed=changed, extra=extra, missing=left).items():
        out[key] = [n[-80:] for n in sorted(names)[:NAMES]]
    return out


# ---------------------------------------------------------------- add-ons for Swofty Launcher

# Files that differ between two good copies: the launcher's own list has times in it.
PRIVATE = re.compile(r"(^|/)(\.[^/]*|logs/.*|[^/]*\.(log|tmp))$", re.I)
LOOKS = {"helmets", "shaders", "performance"}  # categories where players may differ


class Marks:
    """SHA-256 of files, remembered by size and time, because season packs are gigabytes."""

    def __init__(self, path=None, stop=lambda: False):
        self.path, self.stop, self.known, self.new = path, stop, {}, {}
        try:
            known = json.loads(path.read_text("utf-8")) if path else {}
            self.known = known if isinstance(known, dict) else {}
        except (OSError, ValueError):
            pass

    def of(self, path):
        info = os.stat(path)
        key, seen = str(path), [info.st_size, info.st_mtime_ns]
        old = self.known.get(key)
        if isinstance(old, list) and len(old) == 3 and old[:2] == seen:
            mark = old[2]
        else:
            mark = hexdigest(path, sha256, self.stop)
        self.new[key] = [*seen, mark]
        return mark

    def save(self, done=True):
        """Until it's done, marks of files that weren't looked at yet stay too."""
        if not done:
            if self.new.items() <= self.known.items():
                return
            self.new = {**self.known, **self.new}
        if self.path and self.new != self.known:
            part = self.path.with_suffix(".part")
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                part.write_text(json.dumps(self.new), "utf-8")
                pc.patient(os.replace, part, self.path)
                self.known = self.new
            except OSError:
                pass  # it only costs time next time
        if done:
            self.new = {}


def fingerprint(folder, marks):
    """The same for two copies with the same files, wherever they are."""
    whole = sha256()
    for name, path in sorted((n, e.path) for n, e in walk(folder) if not PRIVATE.search(n)):
        whole.update(f"{name}\0{marks.of(path)}\n".encode())
    return whole.hexdigest()[:16]


def chosen(folder):
    """(add-ons that are on, their settings) in the launcher's chosen profile, or (None, {}) when
    that can't be read. Without a profile the launcher itself starts with nothing on."""
    try:
        try:
            config = json.loads((folder / "config.json").read_text("utf-8"))
        except FileNotFoundError:
            config = {}
        name = Path(str(config.get("active_profile") or "default")).name
        if name == "vanilla":
            return [], {}
        always = [a for a in ALWAYS if (folder / "addons" / a).is_dir()]
        path = folder / "profiles" / f"{name}.json"
        if not path.is_file():
            path = next(iter(sorted(folder.glob("profiles/*.json"))), None)
            if path is None:
                return always, {}
        profile = json.loads(path.read_text("utf-8"))
        on = [str(a["id"]) for a in profile["addons"] if a.get("enabled", True)]
        options = profile.get("options")
        return [a for a in always if a not in on] + on, options if isinstance(options, dict) else {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None, {}


def settings_mark(options, picked):
    """A short mark of the settings that change how the game drives, "" when all are normal."""
    changed = {
        str(o["id"]): picked[o["id"]]
        for o in options or []
        if o.get("multiplayer") != "cosmetic"
        and o["id"] in picked
        and picked[o["id"]] != o.get("default")
    }
    return sha256(json.dumps(changed, sort_keys=True).encode()).hexdigest()[:8] if changed else ""


def strings(value):
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def addons(folder=None, marks=None):
    """{id: what it is} for every add-on here. `gameplay` ones have to be the same on both PCs."""
    folder = folder or packs.data_folder()
    if folder is None:
        return {}
    marks, found = marks or Marks(), {}
    on, options = chosen(folder)
    for manifest in sorted((folder / "addons").glob("*/swofty.json")):
        try:
            data = json.loads(manifest.read_text("utf-8"))
            key, launcher = str(data["id"]), data.get("launcher") or {}
            role = data.get("multiplayer")
            if role not in ("gameplay", "cosmetic"):
                role = "cosmetic" if data.get("category") in LOOKS else "gameplay"
            found[key] = dict(
                name=str(data.get("name") or key),
                version=str(data["version"]),
                licence=str(data.get("license") or ""),
                gameplay=role == "gameplay",
                on=on is None or key in on,
                place=on.index(key) if on and key in on else None,
                needs=[
                    (str(r["id"]), str(r.get("version", "*")))
                    for r in data.get("requires") or []
                ],
                after=strings(data.get("load_after")),
                against=[
                    str(c["id"])
                    for c in data.get("conflicts") or []
                    if not c.get("touches")  # else they only clash in one spot
                ],
                code=bool((data.get("operations") or {}).get("native") or launcher.get("program")),
                mark=fingerprint(manifest.parent, marks),
                options=settings_mark(data.get("options"), options.get(key) or {}),
            )
            marks.save(done=False)  # so a check that is stopped goes on from here
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            found[manifest.parent.name] = dict(broken=True)
    marks.save()
    for place, key in enumerate(loading(found)):
        found[key]["place"] = place
    return found


def loading(found):
    """The order the launcher really loads them in: what an add-on needs comes before it, and
    otherwise the player's own order counts."""
    listed = sorted((k for k, a in found.items() if a.get("place") is not None), key=lambda k: found[k]["place"])
    out, seen = [], set()

    def visit(key):
        if key in seen:
            return
        seen.add(key)
        first = [n for n, _ in found[key]["needs"]] + found[key]["after"]
        for other in listed:
            if any(like(c, other) for c in first):
                visit(other)
        out.append(key)

    for key in listed:
        visit(key)
    return out


def numbers(version):
    """1.2.10-beta+x as something that sorts: a finished version comes after its beta."""
    core, _, early = version.partition("+")[0].partition("-")
    parts = [int(n) if n.isdigit() else 0 for n in core.split(".")][:3]
    return (*parts, *[0] * (3 - len(parts)), 0 if early else 1, early)


def fits(version, wanted):
    """Whether a version meets a requirement such as ">=1.2, <2", "^1.4" or "1.3"."""
    have = numbers(version)
    for rule in wanted.split(","):
        sign, text = re.match(r"\s*(>=|<=|>|<|=|\^|~)?\s*([\w.+*-]*)", rule).groups()
        given = [p for p in text.partition("+")[0].partition("-")[0].split(".") if p.isdigit()]
        if not given:
            continue  # "*"
        need = numbers(text.replace(".*", ""))
        if sign in (">=", ">", "<=", "<"):
            ok = {">=": have >= need, ">": have > need, "<=": have <= need, "<": have < need}[sign]
        elif sign == "=":
            ok = have[: len(given)] == need[: len(given)]
        else:
            if sign == "~" or ("*" in text and sign != "^"):
                fixed = min(2, len(given))
            else:  # everything after the first number that isn't 0 may be newer
                fixed = next((i + 1 for i, p in enumerate(given) if p != "0"), len(given))
            ok = have >= need and have[:fixed] == need[:fixed]
        if not ok:
            return False
    return True


def like(pattern, key):
    return key.startswith(pattern[:-1]) if pattern.endswith("*") else pattern == key


def troubles(have):
    """What is wrong with the add-ons that are on, on this PC alone: sentences for the player."""
    out = [f"{key} is damaged. Install it again" for key, a in have.items() if a.get("broken")]
    on = {k: a for k, a in have.items() if a.get("on")}
    for key, a in on.items():
        name = a["name"]
        for need, version in a["needs"]:
            if need in BUILT_IN:
                continue
            other = have.get(need)
            if not other or other.get("broken"):
                out.append(f"{name} needs {need}, which isn't installed")
            elif not other["on"]:
                out.append(f"{name} needs {other['name']}, which is off")
            elif not fits(other["version"], version):
                out.append(f"{name} needs {other['name']} {version}, but {other['version']} is installed")
        for other_key, other in on.items():
            if other_key != key and any(like(c, other_key) for c in a["against"]):
                out.append(f"{name} and {other['name']} can't be on together")
    return out


# ---------------------------------------------------------------- what a round needs


def profile(s):
    """What this round of the career needs, the same on both PCs because it comes from the save.

    `modded` means it only runs outside the unchanged game, so never in EA's own lobbies.
    """
    year, modded = s["year"], s.get("cars", "game") != "game"
    needs = []
    if modded:
        base = packs.season_ids(year)[0]
        if base:
            needs.append(dict(id=base, name=f"SWOFTY {year}", version=None))
        if cars.supported(year):
            needs.append(dict(id=cars.ADDON, name="F1 Co-op upgrades", version=cars.stamp(s)))
    place = seasons.season(year)["rounds"][s["round"] - 1]["name"]
    if s["substitute"] == career.ANY_TRACK and place in packs.CIRCUITS:
        key, name = packs.CIRCUITS[place]
        needs.append(dict(id=key, name=name, version=None))
        modded = True
    return dict(
        schema=SCHEMA,
        season=year,
        round=s["round"],
        cars=career.car_year(year),
        grid=len(career.grid(s)),
        sessions=seasons.sessions(year, s["round"]),
        modded=modded,
        needs=needs,
    )


# ---------------------------------------------------------------- both PCs next to each other


def summary(checked):
    """What the friend's PC gets to know: no folders, no names of people, at most a few kB."""
    play = [(k, a) for k, a in checked["addons"].items() if a.get("gameplay") and a["on"]]
    ordered = all(a["place"] is not None for _, a in play)
    play.sort(key=lambda one: one[1]["place"] if ordered else one[0])
    return dict(
        schema=SCHEMA,
        game={k: checked["game"][k] for k in ("state", "count", "extras")},
        addons=[[k[:60], a["version"][:24], a["mark"], a["options"]] for k, a in play[:MOST]],
        more=max(0, len(play) - MOST),
        ordered=ordered,
        troubles=len(checked["troubles"]),
    )


def compare(mine, theirs, friend, need, told=()):
    """What keeps this pair from racing with the same content: dicts of text and what to do.

    `mine` and `theirs` are summaries and `need` is the round's profile. `told` has add-ons that
    the race page already asks for by name; missing ones get that mark. An empty list means that
    nothing differs.
    """
    if not theirs or not mine:
        return []  # still being looked at
    try:
        return _compare(mine, theirs, friend, need, told)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
        return [dict(told=False, text=f"{friend}'s list of add-ons can't be read", note="Check again on both PCs.")]


def _compare(mine, theirs, friend, need, told):
    out = []

    def say(text, note, known=False):
        out.append(dict(text=text, note=note, told=known))

    if not need["modded"]:
        if theirs["game"]["state"] == "changed":
            extras = int(theirs["game"]["extras"])
            changed = int(theirs["game"]["count"]) - extras
            what = [f"{n} {word} {'file' if n == 1 else 'files'}" for n, word in ((changed, "changed"), (extras, "extra")) if n]
            say(f"{friend}'s F1 25 has {' and '.join(what)}", "Their own F1 Co-op says what to do before you go online together.")
        return out
    here, there = ({k: rest for k, *rest in side["addons"]} for side in (mine, theirs))
    for key in sorted({*here, *there, *(n["id"] for n in need["needs"])}):
        a, b = here.get(key), there.get(key)
        if a == b and a:
            continue
        if a and b:
            if a[0] != b[0]:
                say(f"{key}: you have {a[0]}, {friend} has {b[0]}", "Update it on both PCs.")
            elif a[1] != b[1]:
                say(
                    f"{key} {a[0]} isn't the same on both PCs",
                    "One copy was changed or is damaged. Install it again on both.",
                )
            else:
                say(f"{key} has other settings on your PCs", "Choose the same ones in Swofty Launcher.")
        elif not a and not b:
            say(f"Neither of you has {key} on", "Install it in Swofty Launcher on both PCs.", key in told)
        elif a:
            say(f"{friend} doesn't have {key} on", "Install and turn it on there, or turn it off here.", key in told)
        else:
            say(f"You don't have {key} on", f"Install and turn it on here, or {friend} turns it off.", key in told)
    if not out and mine["ordered"] and theirs["ordered"] and [k for k in here if k in there] != [
        k for k in there if k in here
    ]:
        say("Your add-ons load in a different order", "Put them in the same order in Swofty Launcher.")
    if mine["more"] or theirs["more"]:
        say(f"Only the first {MOST} add-ons were compared", "Turn off the ones you don't need.")
    if theirs["troubles"]:
        say(f"{friend}'s add-ons have a problem", "Their own F1 Co-op says which one.")
    return out


def stamps():
    """Changes when the launcher's choices or Steam's files do. Quick enough for every moment."""
    folder, steam_game = packs.data_folder(), pc.steam_game()
    paths = [folder / "config.json", *folder.glob("profiles/*.json")] if folder else []
    for page in folder.glob("addons/*/swofty.json") if folder else ():
        paths += [page, page.parent]  # the same version can be installed again
    if steam_game:
        paths.append(steam_game.parent.parent / f"appmanifest_{pc.STEAM_APP}.acf")
    out = []
    for path in paths:
        try:
            out.append([str(path), path.stat().st_mtime_ns])
        except OSError:
            continue
    return out


def check(marks=None, stop=lambda: False):
    """Everything about this PC. Takes a second, or minutes the first time with season packs."""
    have = addons(marks=marks)
    return dict(game=game(stop=stop), addons=have, troubles=troubles(have))
