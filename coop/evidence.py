"""Proof that the two of you really raced together, and a report for when something goes wrong.

Of every session that finishes, the game's own last packets are kept on this PC, without the names
of real people in them. Two reports next to each other show whether both PCs saw the same race:

    python -m coop.evidence first.zip second.zip
"""

import base64
import json
import os
from pathlib import Path
import re
import sys
import time
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from . import VERSION, live

KEEP = 60  # sessions
SAFE = re.compile(r"\w{1,40}")


def nameless(packet, people=()):
    """The packet without the names of people. The game's made-up drivers keep theirs.
    `people` are cars that someone drove earlier, before an AI took over."""
    fmt, kind = live.header(packet)[:2]
    if kind == 4:
        entry, size = live.CAR[fmt], 32
        before = entry.size - size - 18
    elif kind == 9:
        entry, before, size = live.SEAT[fmt], 4 if fmt == 2025 else 5, 32
    else:
        return packet
    out, at = bytearray(packet), live.HEADER.size + 1
    for i, start in enumerate(range(at, at + (len(packet) - at) // entry.size * entry.size, entry.size)):
        if out[start] == 0 or (kind == 4 and i in people):
            out[start + before : start + before + size] = bytes(size)
    return bytes(out)


def keep(folder, uid, packets, player, people):
    """Store one finished session, and let the oldest ones go."""
    if not SAFE.fullmatch(uid):
        return
    folder.mkdir(parents=True, exist_ok=True)
    data = {k: base64.b64encode(nameless(p, people)).decode("ascii") for k, p in packets.items()}
    page = dict(uid=uid, version=VERSION, at=int(time.time()), packets=data, player=player, people=sorted(people))
    (folder / f"{uid}.json").write_text(json.dumps(page), "utf-8")
    old = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime)[:-KEEP]
    for path in old:
        path.unlink(missing_ok=True)


def impersonal(text, names=()):
    """Without the Windows account's folder, player names and addresses."""
    home = str(Path.home())
    for form in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
        text = re.sub(re.escape(form), "~", text, flags=re.I)
    text = re.sub(r"\b\d{1,3}(\.\d{1,3}){3}\b", "(address)", text)
    text = re.sub(r"(?<![\w:])(?=[0-9a-f:]*::|(?:[0-9a-f]+:){7})[0-9a-f:]{4,}", "(address)", text, flags=re.I)
    for name in sorted(filter(None, names), key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", "(player)", text)
    return text


def clean(value, names):
    if isinstance(value, str):
        return impersonal(value, names)
    if isinstance(value, dict):
        return {k: clean(v, names) for k, v in value.items()}
    return [clean(v, names) for v in value] if isinstance(value, (list, tuple)) else value


def report(file, folder, about, errors="", names=()):
    """One zip with everything that helps, and nothing personal."""
    part = file.with_suffix(".part")
    with ZipFile(part, "w", ZIP_DEFLATED) as out:
        out.writestr("report.json", json.dumps(clean(about, names), indent=1, ensure_ascii=False))
        if errors:
            out.writestr("errors.log", impersonal(errors, names))
        for path in sorted(folder.glob("*.json")):
            out.write(path, f"sessions/{path.name}")
    os.replace(part, file)


# ---------------------------------------------------------------- two reports next to each other


def read(file):
    """(what the report says, {session UID: the finished session as that PC saw it})."""
    games = {}
    with ZipFile(file) as pack:
        about = json.loads(pack.read("report.json"))
        for name in pack.namelist():
            if name.startswith("sessions/"):
                page, reader, game = json.loads(pack.read(name)), live.Reader(), None
                for kind in ("1", "4", "8"):
                    if kind in page["packets"]:
                        game = reader.feed(base64.b64decode(page["packets"][kind])) or game
                if game:
                    # Someone who retires and watches has no car in the last packets.
                    game["player"] = page["player"]
                    for car in game["cars"]:
                        car["human"] = car["index"] in page["people"]
                    games[game["uid"]] = game
    return about, games


def together(a, b):
    """Why these two views aren't one shared race, or [] when they are."""
    out = []
    if a["session"].get("simulated") or b["session"].get("simulated"):
        out.append("simulated, not driven")
    if a["player"] == b["player"]:
        out.append("both reports come from the same car")
    people = [{c["index"] for c in g["cars"] if c["human"]} for g in (a, b)]
    if people[0] != people[1] or people[0] != {a["player"], b["player"]}:
        out.append("the two of you weren't the only people in it")
    order = [
        [(c["index"], c["position"], c["status"], c["laps"]) for c in sorted(g["cars"], key=lambda c: c["position"])]
        for g in (a, b)
    ]
    if order[0] != order[1]:
        out.append("the results differ")
    if len(order[0]) <= 2:
        out.append("there were no AI cars")
    return out


def main(files):
    if len(files) != 2:
        print(__doc__)
        return 2
    try:
        (about_a, a), (about_b, b) = map(read, files)
    except (OSError, BadZipFile, KeyError, ValueError, TypeError) as exc:
        print(f"That isn't a report from F1 Co-op: {exc}")
        return 2
    print(f"F1 Co-op {about_a.get('version')} and {about_b.get('version')}")
    good = 0
    for uid in sorted({*a, *b}):
        game = a.get(uid) or b[uid]
        kind = live.KINDS.get(game["session"]["type"], "session").replace("_", " ")
        label = f"{kind} at circuit {game['session']['track']}, {len(game['cars'])} cars"
        if uid not in a or uid not in b:
            print(f"- {label}: only one PC has it")
            continue
        wrong = together(a[uid], b[uid])
        good += not wrong
        print(f"- {label}: {'; '.join(wrong) if wrong else 'both PCs raced it together, same result'}")
    print(f"{good} shared session(s) with the same result on both PCs")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
