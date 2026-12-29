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
import time
import unicodedata

from .career import ANY_TRACK, PLAYERS, Refused, check, context, grid as current_grid, other

PORT = 20777
HEADER = struct.Struct("<H5BQfIIBB")
SIZES = {
    2025: {1: 753, 2: 1285, 4: 1284, 8: 1042, 9: 954},
    2026: {1: 926, 2: 1399, 4: 1470, 8: 1134, 9: 1062},
}
CAR = {2025: struct.Struct("<BBBBBBB32s18x"), 2026: struct.Struct("<BHHHBBB32s18x")}
RESULT = struct.Struct("<7BId3B24x")
LAP = struct.Struct("<I10xHBHB4xf4x14B11x")
SEAT = {2025: struct.Struct("<BB34x5xB"), 2026: struct.Struct("<BH34x5xB")}
# Where the session packet has the lobby's settings.
SETTINGS = dict(length=671, damage=687, damage_rate=688, collisions=689, corner_cutting=693,
                parc_ferme=694, safety_car=696, formation_lap=698, red_flags=700)
FRESH = 5  # seconds after which the live board counts as over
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
CARS = 24
# The telemetry's numbers for the game's own teams, as our team IDs: 2025 cars, then 2026 cars.
# The same as in the appendix of EA's own specification.
OWN = (
    "mercedes ferrari red_bull williams silverstone enstone faenza haas mclaren hinwil cadillac"
).split()
GAME_TEAMS = {i: (2025, t) for i, t in enumerate(OWN[:10])} | {
    476 + i: (2026, t) for i, t in enumerate(OWN)
}


def team_number(fmt, team):
    """The 2025 format has one byte for a team, so the 2026 cars reportedly come as 220 to 230."""
    return team + 256 if fmt == 2025 and team + 256 in GAME_TEAMS else team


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
        length=struct.unpack_from("<H", b, 4)[0],
        online=b[125],
        mode=b[665],
        equal=b[679],
        ai=b[640],
        # All zero means that the game didn't say.
        settings=found if any((found := {k: b[at] for k, at in SETTINGS.items()}).values()) else {},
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
            team=team_number(fmt, team),
            number=number,
            name=name.split(b"\0")[0].decode("utf-8", "replace"),
        )
    return cars


def read_seats(fmt, packet):
    """Everyone in the lobby before the session starts."""
    count = packet[HEADER.size]
    seats = list(SEAT[fmt].iter_unpack(packet[HEADER.size + 1 :]))[:count]
    return [dict(human=ai == 0, team=team_number(fmt, team), ready=ready == 1) for ai, team, ready in seats]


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


def read_laps(packet):
    """Where every car is right now."""
    rows = {}
    body = packet[HEADER.size : HEADER.size + LAP.size * CARS]
    for i in range(len(body) // LAP.size):
        last, _, _, gap, minutes, far, position, lap, pit, *_, status = LAP.unpack_from(
            body, i * LAP.size
        )
        if position:
            rows[i] = dict(
                position=position,
                lap=lap,
                last_ms=last,
                gap_ms=minutes * 60_000 + gap,
                far=far if math.isfinite(far) else 0.0,
                pit=pit > 0,
                out=status in (4, 5, 6, 7),
            )
    return rows


class Reader:
    """Collects the packets of each session. feed() returns a finished session once."""

    def __init__(self):
        self.uid = None
        self.session = self.cars = self.result = None
        self.player = None
        self.laps = (-1e9, b"")  # when the last positions came in, and the packet itself
        self.seats = (-1e9, [])  # the same for the players in the lobby
        self.humans = set()  # cars a person drove at any moment of this session
        self.raw = {}  # the packets that the last result was made from
        self.done = set()

    def feed(self, packet):
        head = header(packet)
        if head is None:
            return None
        fmt, kind, uid, player = head
        if kind == 9:
            self.seats = (time.monotonic(), read_seats(fmt, packet))
            return None
        # A session the game simulated sends only its result, without a number of its own.
        # Other packets without a number come from menus and say nothing about a session.
        simulated = uid == 0
        if simulated and not (kind == 8 and self.session and self.cars):
            return None
        if uid != self.uid and not simulated:
            self.uid = uid
            self.session = self.cars = self.result = self.player = None
            self.humans, self.raw = set(), {}
        if player < CARS:  # someone who watches after retiring has no car: 255
            self.player = player
        if kind == 2:
            self.laps = (time.monotonic(), packet)
            return None  # many times a second, and only read when the live board asks
        self.raw[kind] = packet
        if kind == 1:
            self.session = read_session(packet)
        elif kind == 4:
            self.cars = read_cars(fmt, packet)
            self.humans |= {i for i, c in self.cars.items() if c["human"]}
        else:
            self.result = read_result(packet)
            self.body = sha256(packet[HEADER.size :]).hexdigest()[:24]
            self.mark = str(uid or self.body)
        if not (self.session and self.cars and self.result):
            return None
        if self.mark in self.done:
            return None
        self.done |= {self.mark, self.body}  # the game can repeat a result without its number
        return dict(
            uid=self.mark,
            session={**self.session, "simulated": True} if simulated else self.session,
            player=self.player,
            cars=self.join(self.cars, self.humans, self.result),
        )

    @staticmethod
    def join(cars, humans, rows):
        """The cars together with these rows about them."""
        return [
            {
                **cars[i],
                **row,
                "index": i,
                "human": i in humans,
                "left": i in humans and not cars[i]["human"],
            }
            for i, row in rows.items()
            if i in cars
        ]

    def waiting(self):
        """The players in the lobby while it is open, else None."""
        when, seats = self.seats
        return seats if time.monotonic() - when <= FRESH else None

    def positions(self):
        """(session, player's car, cars) while someone drives, else None."""
        when, packet = self.laps
        # Another thread asks this, so a new session can begin halfway.
        session, cars, humans, player = self.session, self.cars, self.humans, self.player
        if not session or not cars or time.monotonic() - when > FRESH:
            return None
        return session, player, self.join(cars, humans, read_laps(packet))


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
        return [
            "The game sent this without a session number, as it does for a simulated session. "
            f"Count it as the {wanted}?"
        ]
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
    found, left, more = identify(cars, game["player"], ctx["year"], grid, who)
    notes += more

    names = real_names(grid)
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


def real_names(grid):
    return {d: (c["original"] if d in PLAYERS else d) for d, c in grid.items()}


def identify(cars, player, year, grid, who):
    """Which driver of this round's grid every car is: (car index to driver, absent, notes)."""
    check(
        len(cars) <= len(grid),
        f"The game had {len(cars)} cars, but this grid has {len(grid)}",
    )
    cars = sorted(cars, key=lambda c: (c["number"], c["name"], c["index"]))
    found, notes = {}, []
    me = next((c for c in cars if c["index"] == player), None)
    check(me is not None and me["human"], "You weren't driving in that session")
    found[me["index"]] = who
    mates = [c for c in cars if c["human"] and c is not me]
    if len(mates) > 1:  # someone who left early doesn't count when the friend is still there
        mates = [c for c in mates if not c.get("left")]
    check(len(mates) <= 1, "There were more than two players in that session")
    friend = other(who)
    if mates:
        found[mates[0]["index"]] = friend

    names = real_names(grid)
    left = [d for d in grid if d not in found.values()]
    if not mates or mates[0].get("left"):
        notes.append("Your friend wasn't in the session at the end. An AI finished it.")
    if me.get("left"):
        notes.append("You weren't in the car at the end. An AI finished it.")

    # The game's own cars can stand in for another year's, and multiplayer lobbies can fill them
    # with made-up drivers. Then the team says who it is: an AI Ferrari is that year's Ferrari.
    # The players themselves are known already, whatever car they took.
    own = {c["index"]: GAME_TEAMS.get(c["team"]) for c in cars}
    stock = all(own[c["index"]] for c in cars if not c["human"])

    plays = {c["car"]: c["team"] for c in grid.values()}

    def team_of(car):
        """The team this car counts as. Which one plays which is career.stand_ins."""
        team = own[car["index"]][1]
        return plays.get(team, team)

    if stock:
        # The names only help to tell two team-mates apart, and only in the same year.
        tests = [
            lambda d, c: own[c["index"]]
            and own[c["index"]] == (year, grid[d]["team"])
            and same_driver(names[d], c["name"])
        ]
    else:
        tests = [
            lambda d, c: same_driver(names[d], c["name"]),
            lambda d, c: grid[d]["number"] == c["number"],
        ]
    for test in tests:
        for car in cars:
            if car["index"] in found:
                continue
            hits = [d for d in left if test(d, car)]
            if len(hits) == 1:
                found[car["index"]] = hits[0]
                left.remove(hits[0])
    if stock:
        for car in cars:
            if car["index"] in found:
                continue
            mine = [d for d in left if grid[d]["team"] == team_of(car)]
            if mine:
                found[car["index"]] = min(mine, key=lambda d: grid[d]["slot"])
                left.remove(found[car["index"]])
    for car in cars:
        if car["index"] not in found:
            driver = left.pop(0)
            found[car["index"]] = driver
            shown = car["name"].title() or f"car {car['number']}"
            notes.append(f"{shown} isn't on this grid. Counted as {names[driver]}.")

    # The AI team-mate shows which team a player really drove for.
    teams = {
        c["team"]: team_of(c) if stock else grid[found[c["index"]]]["team"]
        for c in cars
        if (own[c["index"]] if stock else not c["human"])
    }
    for car in [me, *mates]:
        driver = found[car["index"]]
        if teams.get(car["team"], grid[driver]["team"]) != grid[driver]["team"]:
            whose = "You" if driver == who else "Your friend"
            notes.append(f"{whose} drove another team's car than the career says.")

    return found, left, notes


class Listener(threading.Thread):
    """Reads the game's telemetry on this PC until stop(). on_result gets each finished session."""

    def __init__(self, on_result, port=PORT):
        super().__init__(daemon=True)
        self.on_result = on_result
        self.wanted = port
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

    def board(self, s, who):
        """The running order right now with the drivers of the career's year, or None."""
        now = self.reader.positions()
        if now is None or s["phase"] != "weekend":
            return None
        session, player, cars = now
        ctx, grid = context(s), current_grid(s)
        if ctx["track"] not in (ANY_TRACK, session["track"]) or not cars:
            return None
        try:
            found, _, _ = identify(cars, player, ctx["year"], grid, who)
        except Refused:
            return None
        cars.sort(key=lambda c: c["position"])
        lead, length = cars[0]["far"], session["length"]
        return dict(
            race=session["type"] in RACES,
            kind=KINDS.get(session["type"], "session").replace("_", " "),
            lap=max(c["lap"] for c in cars),
            laps=session["laps"],
            cars=[
                dict(
                    driver=found[c["index"]],
                    team=grid[found[c["index"]]]["team"],
                    shown="" if c["human"] else c["name"].title(),
                    down=max(0, int((lead - c["far"]) / length)) if length else 0,
                    **{k: c[k] for k in ("position", "lap", "last_ms", "gap_ms", "pit", "out")},
                )
                for c in cars
            ],
        )

    def now(self):
        """What the game is doing, for the status line on both PCs."""
        info = self.reader.session
        if not self.heard or not info:
            return None
        return dict(track=info["track"], kind=KINDS.get(info["type"], "session"))

    def stop(self):
        self.running = False
        self.socket.close()
