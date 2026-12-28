"""Results straight from the game, over the telemetry F1 25 sends to this PC.

The listener only reads UDP packets on this computer. It keeps the session, the participants and
the final classification, and `match` turns them into a result for the round the career expects.
Layouts: EA's F1 25 v3 and 2026 Season Pack v1.2 telemetry specifications.
"""

from hashlib import sha256
import math
import socket
import struct
import threading
import unicodedata

from .career import ANY_TRACK, PLAYERS, Refused, check, other

PORT = 20777
HEADER = struct.Struct("<H5BQfIIBB")
SIZES = {
    2025: {1: 753, 4: 1284, 8: 1042},
    2026: {1: 926, 4: 1470, 8: 1134},
}
CAR = {2025: struct.Struct("<BBBBBBB32s18x"), 2026: struct.Struct("<BHHHBBB32s18x")}
RESULT = struct.Struct("<7BId3B24x")
STATUS = {3: "finished", 4: "dnf", 5: "dsq", 6: "nc", 7: "retired"}
KINDS = {
    1: "practice",
    2: "practice",
    3: "practice",
    4: "practice",
    5: "Q1",
    6: "Q2",
    7: "qualifying",
    8: "qualifying",
    9: "qualifying",
    10: "SQ1",
    11: "SQ2",
    12: "sprint_qualifying",
    13: "sprint_qualifying",
    14: "sprint_qualifying",
    15: "race",
    16: "race",
    17: "race",
    18: "time trial",
}
RACES = (15, 16, 17)


def header(packet):
    """(format, packet kind, session UID, player's car) or None for anything we don't read."""
    if len(packet) < HEADER.size:
        return None
    fmt, _, _, _, version, kind, uid, _, _, _, player, _ = HEADER.unpack_from(packet)
    if fmt not in SIZES or version != 1 or SIZES[fmt].get(kind) != len(packet):
        return None
    return fmt, kind, uid, player


def read_session(packet):
    b = packet[HEADER.size :]
    count = b[703]
    weekend = list(b[704 : 704 + count]) if 1 <= count <= 12 else []
    return dict(
        type=b[6],
        track=struct.unpack_from("b", b, 7)[0],
        laps=b[3],
        online=b[125],
        mode=b[665],
        equal=b[679],
        ai=b[640],
        weekend=[w for w in weekend if 1 <= w <= 18],
    )


def read_cars(fmt, packet):
    cars = {}
    body = packet[HEADER.size + 1 :]
    for i, (ai, driver, net, team, _, number, _, name) in enumerate(
        CAR[fmt].iter_unpack(body)
    ):
        if number == 0 and team in (255, 65535):
            continue
        cars[i] = dict(
            human=ai == 0,
            team=team,
            number=number,
            name=name.split(b"\0")[0].decode("utf-8", "replace"),
        )
    return cars


def read_result(packet):
    rows = {}
    body = packet[HEADER.size + 1 :]
    for i, r in enumerate(RESULT.iter_unpack(body)):
        position, laps, grid, _, _, status, _, best, seconds, penalty, _, _ = r
        if position == 0:
            continue
        ok = math.isfinite(seconds) and 0 <= seconds <= 86_400
        rows[i] = dict(
            position=position,
            laps=laps,
            grid=grid,
            status=STATUS.get(status, "dnf"),
            best_ms=best,
            time_ms=round(seconds * 1000) if ok else 0,
            penalty_s=penalty,
        )
    return rows


class Reader:
    """Collects the packets of each session. feed() returns a finished session once."""

    def __init__(self):
        self.uid = None
        self.session = self.cars = self.result = None
        self.player = None
        self.done = set()

    def feed(self, packet):
        head = header(packet)
        if head is None:
            return None
        fmt, kind, uid, player = head
        # A session the game simulated sends only its result, without a number of its own.
        simulated = uid == 0 and kind == 8 and self.session and self.cars
        if uid != self.uid and not simulated:
            self.uid = uid
            self.session = self.cars = self.result = None
        self.player = player
        if kind == 1:
            self.session = read_session(packet)
        elif kind == 4:
            self.cars = read_cars(fmt, packet)
        else:
            self.result = read_result(packet)
            self.mark = str(uid or sha256(packet[HEADER.size :]).hexdigest()[:24])
        if not (self.session and self.cars and self.result):
            return None
        if self.mark in self.done:
            return None
        self.done.add(self.mark)
        return dict(
            uid=self.mark,
            session={**self.session, "simulated": True} if simulated else self.session,
            player=self.player,
            cars=[
                {**self.cars[i], **row, "index": i}
                for i, row in self.result.items()
                if i in self.cars
            ],
        )


# ---------------------------------------------------------------- from a session to a result


def plain(name):
    """Hülkenberg, HÜLKENBERG and HULKENBERG are the same driver."""
    text = unicodedata.normalize("NFKD", name.replace("ø", "o").replace("Ø", "O"))
    return "".join(c for c in text.upper() if c.isalnum())


def same_driver(full, shown):
    shown = plain(shown)
    return len(shown) >= 3 and plain(full).endswith(shown)


def right_session(expected, session):
    """Check it's the session the career waits for. Returns things a player should confirm."""
    code = session["type"]
    kind = KINDS.get(code, "unknown")
    wanted = expected.replace("_", " ")
    if session.get("simulated"):
        return [f"The game simulated this session. Count it as the {wanted}?"]
    if expected in ("qualifying", "sprint_qualifying"):
        if kind == expected:
            return []
        check(
            expected == "sprint_qualifying" and kind == "qualifying",
            f"The career is waiting for {wanted}, the game finished {kind.replace('_', ' ')}",
        )
        return ["The game ran normal qualifying. Count it as sprint qualifying?"]
    check(code in RACES, f"The career is waiting for the {wanted}, not {kind}")
    races = [w for w in session["weekend"] if w in RACES]
    if len(races) > 1 and code in races:
        first = races.index(code) == 0
        check(first == (expected == "sprint"), f"The career is waiting for the {wanted}")
        return []
    if expected == "sprint":
        return ["The game calls this a normal race. Count it as the sprint?"]
    return []


def match(game, ctx, grid, who):
    """Rows for the career plus notes. With notes, a player has to confirm before it's sent."""
    session = game["session"]
    notes = right_session(ctx["session"], session)
    track = ctx["track"]
    check(
        track is not None,
        "This circuit isn't in F1 25. Agree on another circuit, or simulate or skip it",
    )
    check(
        track in (ANY_TRACK, session["track"]),
        "The game was at a different circuit than this round",
    )
    cars = sorted(game["cars"], key=lambda c: c["position"])
    check(
        cars and len({c["position"] for c in cars}) == len(cars),
        "The game's result isn't complete",
    )
    check(len(cars) <= len(grid), f"The game had {len(cars)} cars, this grid has {len(grid)}")
    found = {}
    me = next((c for c in cars if c["index"] == game["player"]), None)
    check(me is not None and me["human"], "You weren't driving in that session")
    found[me["index"]] = who
    mates = [c for c in cars if c["human"] and c is not me]
    check(len(mates) <= 1, "There were more than two players in that session")
    friend = other(who)
    if mates:
        found[mates[0]["index"]] = friend

    names = {d: (c["original"] if d in PLAYERS else d) for d, c in grid.items()}
    left = [d for d in grid if d not in found.values()]
    if not mates:
        notes.append("Your friend wasn't in the session at the end. An AI finished it.")
    for test in (
        lambda d, c: same_driver(names[d], c["name"]),
        lambda d, c: grid[d]["number"] == c["number"],
    ):
        for car in cars:
            if car["index"] in found:
                continue
            hits = [d for d in left if test(d, car)]
            if len(hits) == 1:
                found[car["index"]] = hits[0]
                left.remove(hits[0])
    for car in cars:
        if car["index"] not in found:
            driver = left.pop(0)
            found[car["index"]] = driver
            shown = car["name"].title() or f"car {car['number']}"
            notes.append(f"{shown} isn't on this grid. Counted as {names[driver]}.")

    # The AI team-mate shows which team a player really drove for.
    teams = {
        c["team"]: grid[found[c["index"]]]["team"] for c in cars if not c["human"]
    }
    for car in [me, *mates]:
        driver = found[car["index"]]
        if teams.get(car["team"], grid[driver]["team"]) != grid[driver]["team"]:
            whose = "You" if driver == who else "Your friend"
            notes.append(f"{whose} drove another team's car than the career says.")

    fields = ("status", "laps", "best_ms", "time_ms", "penalty_s")
    rows = [
        dict(driver=found[c["index"]], position=i, **{f: c[f] for f in fields})
        for i, c in enumerate(cars, 1)
    ]
    if left:
        missing = ", ".join(names[d] for d in left)
        notes.append(f"Not in the game, so counted as not started: {missing}.")
        for driver in left:
            rows.append(
                dict(
                    driver=driver,
                    position=len(rows) + 1,
                    status="dns",
                    laps=0,
                    best_ms=0,
                    time_ms=0,
                    penalty_s=0,
                )
            )
    if session["type"] in RACES and not session.get("simulated"):
        done = rows[0]["laps"]
        if rows[0]["status"] != "finished" or done < session["laps"]:
            notes.append(f"The race stopped after {done} of {session['laps']} laps.")
    if session["equal"] == 1:
        notes.append("Equal performance was on, so every car was the same.")
    return rows, [n[:200] for n in notes[:12]]


class Listener(threading.Thread):
    """Reads the game's telemetry on this PC until stop(). on_result gets each finished session."""

    def __init__(self, on_result, port=PORT):
        super().__init__(daemon=True)
        self.on_result = on_result
        self.reader = Reader()
        self.running = True
        self.heard = 0
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            self.socket.bind(("127.0.0.1", port))
        except OSError:
            self.socket.close()
            raise Refused(
                f"Another program already uses telemetry port {port} (SimHub, for example)"
            ) from None
        self.socket.settimeout(0.5)
        self.port = self.socket.getsockname()[1]

    def run(self):
        while self.running:
            try:
                packet = self.socket.recv(4096)
            except TimeoutError:
                continue
            except ConnectionResetError:
                continue
            except OSError:
                break
            if header(packet) is None:
                continue
            self.heard += 1
            game = self.reader.feed(packet)
            if game is not None:
                self.on_result(game)

    def now(self):
        """What the game is doing, for the status line on both PCs."""
        info = self.reader.session
        if not self.heard or not info:
            return None
        return dict(track=info["track"], kind=KINDS.get(info["type"], "session"))

    def stop(self):
        self.running = False
        self.socket.close()
