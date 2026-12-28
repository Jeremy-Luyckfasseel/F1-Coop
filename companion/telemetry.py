"""Read-only local F1 25 telemetry. See UDP.md for the two EA packet layouts.

One collector per attempt per PC. Pairing never uses names, local car indices,
packet timestamps or a shared game session UID.
"""

import math
import socket
import struct
import time
from copy import deepcopy


_HEADER = struct.Struct("<H5BQfIIBB")
_RESULT = struct.Struct("<7BId3B24x")
_DRIVER = {2025: struct.Struct("<6B51x"), 2026: struct.Struct("<BHHHBB51x")}
_SIZES = {
    2025: {1: 753, 2: 1285, 4: 1284, 8: 1042},
    2026: {1: 926, 2: 1399, 4: 1470, 8: 1134},
}
_STATUS = {3: "finished", 4: "dnf", 5: "dsq", 6: "nc", 7: "retired"}
_STOCK_FORMULA = {2025: 0, 2026: 13}
_SESSIONS = {"qualifying", "sprint_qualifying", "sprint", "race"}
_FIELDS = {"driver", "position", "status", "laps", "best_ms", "time_ms", "penalty_s"}
_REPORT = {
    "context",
    "roster",
    "local",
    "uid",
    "source",
    "format",
    "session_type",
    "rows",
    "evidence",
}

# EA F1 25 v3 and Season Pack v1.2 appendices. Spellings match seasons.py.
# This is an identity lookup only. A driver ID doesn't imply a selectable seat.
_AI_IDS = {
    "Carlos Sainz": 0,
    "Fernando Alonso": 3,
    "Lewis Hamilton": 7,
    "Max Verstappen": 9,
    "Nico Hülkenberg": 10,
    "Sergio Pérez": 14,
    "Valtteri Bottas": 15,
    "Esteban Ocon": 17,
    "Lance Stroll": 19,
    "George Russell": 50,
    "Lando Norris": 54,
    "Charles Leclerc": 58,
    "Pierre Gasly": 59,
    "Alexander Albon": 62,
    "Yuki Tsunoda": 94,
    "Oscar Piastri": 112,
    "Liam Lawson": 113,
    "Jack Doohan": 136,
    "Oliver Bearman": 147,
    "Isack Hadjar": 149,
    "Gabriel Bortoleto": 161,
    "Franco Colapinto": 162,
    "Kimi Antonelli": 165,
    "Arvid Lindblad": 188,
    "Rafael Câmara": 203,
}


def ai_driver_id(name):
    """EA UDP driver ID for native 2025/26 rosters or None if unverified."""
    return _AI_IDS.get(name)


def _check(condition, message):
    if not condition:
        raise ValueError(message)


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _label(value):
    return isinstance(value, str) and 1 <= len(value) <= 128 and value.isprintable()


def _plan(context, roster, local, live):
    _check(
        isinstance(context, dict)
        and set(context) == {"career", "year", "round", "attempt", "session", "track"}
        and _label(context.get("career")),
        "Invalid career context",
    )
    _check(_integer(context.get("year"), 2016, 2026), "Invalid year")
    _check(_integer(context.get("round"), 1, 100), "Invalid round")
    _check(_integer(context.get("attempt"), 1, 2**31 - 1), "Invalid attempt")
    session = context.get("session")
    _check(_label(session) and session in _SESSIONS, "Invalid session")
    _check(
        "track" in context
        and (
            _integer(context["track"], 0, 127)
            or (not live and context["track"] is None)
        ),
        "Missing or invalid EA track ID",
    )
    _check(isinstance(roster, dict) and 2 <= len(roster) <= 24, "Invalid grid size")
    cars = {}
    humans = set()
    for driver, car in roster.items():
        _check(
            _label(driver)
            and isinstance(car, dict)
            and car.keys() <= {"team", "number", "human", "driver_id"},
            "Invalid roster",
        )
        _check(_integer(car.get("team"), 0, 65534), "Invalid EA team ID")
        _check(_integer(car.get("number"), 1, 255), "Invalid race number")
        _check(type(car.get("human")) is bool, "Invalid human flag")
        if car["human"]:
            humans.add(driver)
        if "driver_id" in car:
            _check(
                not car["human"] and _integer(car["driver_id"], 0, 65534),
                "Invalid AI ID",
            )
        key = car["team"], car["number"]
        _check(key not in cars, "Ambiguous team and race number")
        cars[key] = driver
    _check(
        len(humans) == 2 and _label(local) and local in humans,
        "Expected two human seats including local driver",
    )
    return cars


def _kind(code, weekend):
    # Early qualifying stages cannot decide the full grid.
    # EA numbers races sequentially. A second race alone isn't conclusive
    # evidence of a sprint. Require an earlier shootout on a stock weekend.
    shootout = any(s in (10, 11, 12, 13, 14) for s in weekend)
    if 16 in weekend or shootout:
        _check(
            shootout
            and 15 in weekend
            and 16 in weekend
            and max(i for i, s in enumerate(weekend) if s in (10, 11, 12, 13, 14))
            < weekend.index(15)
            < weekend.index(16),
            "Ambiguous sprint weekend",
        )
    if code in (7, 8, 9):
        return "qualifying"
    if code in (12, 13, 14):
        return "sprint_qualifying"
    if code == 15:
        return "sprint" if 16 in weekend else "race"
    if code == 16 and 15 in weekend:
        return "race"
    raise ValueError("Ambiguous session or unfinished qualifying stage")


def _validate_settings(context, code, evidence):
    _check(
        isinstance(evidence, dict)
        and set(evidence)
        == {
            "online",
            "mode",
            "equal",
            "ai",
            "formula",
            "scheduled_laps",
            "weekend",
            "cars",
        },
        "Missing session evidence",
    )
    for field in ("online", "mode", "equal", "ai", "formula", "scheduled_laps"):
        _check(_integer(evidence[field], 0, 255), f"Invalid {field}")
    _check(evidence["online"] == 1 and evidence["mode"] == 7, "Online Custom required")
    _check(evidence["equal"] == 0, "Turn Equal Performance off")
    _check(evidence["ai"] <= 110, "Invalid AI difficulty")
    _check(
        evidence["formula"] == _STOCK_FORMULA.get(context["year"]),
        "Wrong formula or unsupported season for live capture",
    )
    weekend = evidence["weekend"]
    _check(
        isinstance(weekend, list)
        and len(weekend) <= 12
        and all(_integer(v, 1, 16) for v in weekend)
        and len(weekend) == len(set(weekend)),
        "Invalid weekend",
    )
    _check(
        _integer(code, 1, 18)
        and (not weekend or code in weekend)
        and _kind(code, weekend) == context["session"],
        "Wrong session",
    )
    if context["session"] in ("sprint", "race"):
        _check(evidence["scheduled_laps"] > 0, "Missing race distance")


def _validate_cars(report):
    cars, roster = report["evidence"]["cars"], report["roster"]
    _check(
        isinstance(cars, dict) and cars.keys() == roster.keys(),
        "Incomplete car evidence",
    )
    sentinel = 255 if report["format"] == 2025 else 65535
    ids = set()
    for driver, car in cars.items():
        _check(
            isinstance(car, dict)
            and set(car) == {"driver_id", "grid", "reason", "penalties"},
            "Invalid car evidence",
        )
        game_id = car["driver_id"]
        _check(
            _integer(game_id, 0, sentinel)
            and (game_id == sentinel) == roster[driver]["human"],
            "Unexpected human or AI replacement",
        )
        if game_id != sentinel:
            _check(
                game_id == roster[driver].get("driver_id", game_id)
                and game_id not in ids,
                "Wrong or duplicated AI driver",
            )
            ids.add(game_id)
        _check(
            _integer(car["grid"], 0, 24) and _integer(car["penalties"], 0, 255),
            "Invalid grid or penalty count",
        )
        _check(
            _integer(car["reason"], 1, 8) and car["reason"] != 4,
            "Invalid, inactive, skipped or simulated result",
        )


def validate_report(context, roster, report):
    """Validate one submission before persisting it. The caller authenticates local."""
    _check(
        isinstance(report, dict) and set(report) == _REPORT,
        "Missing or malformed report",
    )
    _check(
        report["context"] == context and report["roster"] == roster,
        "Stale attempt, session or grid",
    )
    _check(_label(report["uid"]), "Invalid local session UID")
    live = report["source"] == "udp"
    _plan(report["context"], report["roster"], report["local"], live)
    fmt, code, evidence = report["format"], report["session_type"], report["evidence"]
    _check(type(fmt) is int and type(code) is int, "Invalid format or type")
    if live:
        _check(
            fmt in _SIZES and len(roster) <= (22 if fmt == 2025 else 24),
            "Unsupported UDP format or size",
        )
        if fmt == 2025:
            _check(
                context["year"] != 2026
                and context["track"] != 42
                and all(c["team"] < 255 for c in roster.values()),
                "Track or team requires UDP 2026",
            )
        uid = report["uid"]
        _check(
            uid.isascii()
            and uid.isdecimal()
            and 0 < int(uid) < 2**64
            and str(int(uid)) == uid,
            "Invalid game UID",
        )
        _validate_settings(context, code, evidence)
        _validate_cars(report)
    else:
        _check(
            report["source"] == "simulation" and fmt == code == 0 and evidence == {},
            "Unknown report source or invalid simulation",
        )
    rows = report["rows"]
    _check(isinstance(rows, list) and len(rows) == len(roster), "Missing results")
    seen = set()
    for position, row in enumerate(rows, 1):
        _check(isinstance(row, dict) and set(row) == _FIELDS, "Malformed result")
        driver = row["driver"]
        _check(
            _label(driver) and driver in roster and driver not in seen,
            "Unknown or duplicate driver",
        )
        seen.add(driver)
        _check(
            _integer(row["position"], position, position),
            "Invalid or duplicate finishing position",
        )
        _check(row["status"] in _STATUS.values(), "Incomplete classification")
        if live:
            reason = evidence["cars"][driver]["reason"]
            _check(
                (reason == 2) == (row["status"] == "finished"),
                "Conflicting finish status and reason",
            )
        for field, limit in (
            ("laps", 255),
            ("penalty_s", 255),
            ("best_ms", 2**32 - 1),
            ("time_ms", 86400000),
        ):
            _check(_integer(row[field], 0, limit), f"Invalid {field}")
        if live and context["session"] in ("race", "sprint"):
            _check(
                row["laps"] <= evidence["scheduled_laps"], "More laps than scheduled"
            )
            if position == 1:
                _check(
                    row["status"] == "finished"
                    and row["laps"] > 0
                    and row["time_ms"] > 0,
                    "No classified winner",
                )


def fixture_report(context, roster, local, rows, uid):
    """Build a clearly marked simulation, including on an unavailable circuit."""
    report = deepcopy(
        dict(
            context=context,
            roster=roster,
            local=local,
            uid=str(uid),
            source="simulation",
            format=0,
            session_type=0,
            rows=rows,
            evidence={},
        )
    )
    validate_report(context, roster, report)
    return report


def reconcile(context, roster, host_report, guest_report):
    """Return one classification. Any disagreement means review, never a fallback."""
    for report in (host_report, guest_report):
        validate_report(context, roster, report)
    _check(host_report["local"] != guest_report["local"], "Missing second human report")
    for field in ("source", "format", "session_type", "evidence", "rows"):
        _check(
            host_report[field] == guest_report[field],
            f"Conflicting {field}, review both finish screens",
        )
    return deepcopy(host_report["rows"])


class Collector:
    """One local attempt. Discard and start a new attempt on any ValueError."""

    def __init__(self, context, roster, local, expected_format=None):
        self.context, self.roster, self.local = (
            deepcopy(context),
            deepcopy(roster),
            local,
        )
        self.cars = _plan(context, roster, local, live=True)
        _check(
            expected_format is None or expected_format in _SIZES,
            "Unsupported requested format",
        )
        self.expected_format = expected_format
        self.key = None
        self.settings = self.participants = self.final = None
        self.frames = {}
        self.driving = False
        self.lap_status = None
        self.failed = False
        self.emitted = False

    def feed(self, packet):
        """Return a report once, or None awaiting more evidence."""
        _check(not self.failed, "This capture already failed, review or restart")
        try:
            return self._feed(packet)
        except ValueError:
            self.failed = True
            raise

    def _feed(self, packet):
        _check(len(packet) >= _HEADER.size, "Truncated packet header")
        (
            fmt,
            year,
            major,
            minor,
            version,
            kind,
            uid,
            stamp,
            _,
            frame,
            player,
            secondary,
        ) = _HEADER.unpack_from(packet)
        if kind not in (1, 2, 4, 8):
            return None
        _check(
            fmt in _SIZES
            and (self.expected_format is None or fmt == self.expected_format),
            "Wrong UDP format",
        )
        _check(
            version == 1 and len(packet) == _SIZES[fmt][kind],
            "Unknown packet size or version",
        )
        _check(
            uid
            and math.isfinite(stamp)
            and secondary == 255
            and player < (22 if fmt == 2025 else 24),
            "Invalid game UID, time or local player",
        )
        key = fmt, year, major, minor, uid, player
        _check(
            self.key is None or key == self.key,
            "Session or driver changed, start a new attempt",
        )
        self.key = key
        body = packet[_HEADER.size :]
        if kind == 8 and self.final is not None:
            _check(body == self.final, "Conflicting final classifications")
            return None
        if kind == 1:
            _check(body[7] == self.context["track"], "Wrong circuit")
            _check(body[703] <= 12, "Invalid weekend length")
            settings = (
                body[6],
                dict(
                    online=body[125],
                    mode=body[665],
                    equal=body[679],
                    ai=body[640],
                    formula=body[8],
                    scheduled_laps=body[3],
                    weekend=list(body[704 : 704 + body[703]]),
                    cars={},
                ),
            )
            _validate_settings(self.context, *settings)
            _check(
                self.settings is None or settings == self.settings,
                "Session settings changed",
            )
            self.settings = settings
            self.driving |= body[15] == 0
        elif kind == 4:
            entries = self._participants(fmt, player, body)
            _check(
                self.participants is None or entries == self.participants,
                "Participant changed or disconnected",
            )
            self.participants = entries
        elif kind == 2:
            if kind in self.frames and frame < self.frames[kind][0]:
                return None
            self.lap_status = body[45:-2:57]
        else:
            _check(body[0] == len(self.roster), "Wrong final car count")
            self.final = body
        if kind not in self.frames or frame >= self.frames[kind][0]:
            self.frames[kind] = frame, stamp
        if len(self.frames) == 4 and not self.emitted:
            result = self._assemble(fmt, uid)
            self.emitted = True
            return result
        return None

    def _participants(self, fmt, player, body):
        sentinel = 255 if fmt == 2025 else 65535
        entries = {}
        networks = set()
        for i, (ai, driver_id, network, team, custom, number) in enumerate(
            _DRIVER[fmt].iter_unpack(body[1:])
        ):
            if number == 0:
                continue
            _check(custom == 0, "My Team cars are unsupported")
            driver = self.cars.get((team, number))
            _check(driver is not None, "Unmapped team and car number")
            human = self.roster[driver]["human"]
            _check(
                ai == int(not human) and human == (driver_id == sentinel),
                "Human or AI seat changed",
            )
            if human:
                _check(network not in networks, "Ambiguous player network IDs")
                networks.add(network)
            entries[i] = driver, driver_id, network
        _check(
            len(entries) == body[0] == len(self.roster)
            and {item[0] for item in entries.values()} == self.roster.keys(),
            "Incomplete or duplicated participants",
        )
        _check(
            player in entries and entries[player][0] == self.local,
            "Local driver in wrong seat",
        )
        return entries

    def _assemble(self, fmt, uid):
        _check(self.driving, "No local driving session observed")
        # EA sends participants at 5 s intervals. Never trust a stale grid if late
        # datagrams are lost, particularly around a guest disconnect.
        end = self.frames[8][1]
        for kind, maximum in ((1, 3), (2, 3), (4, 11)):
            _check(
                abs(end - self.frames[kind][1]) <= maximum,
                "Stale session, lap or participant data",
            )
        code, evidence = deepcopy(self.settings)
        rows = []
        for index, result in enumerate(_RESULT.iter_unpack(self.final[1:])):
            (
                position,
                laps,
                grid,
                _,
                _,
                status,
                reason,
                best,
                seconds,
                penalty,
                count,
                _,
            ) = result
            if index not in self.participants:
                _check(status in (0, 1) and not position, "Unmapped car classified")
                continue
            driver, game_id, _ = self.participants[index]
            _check(
                2 <= self.lap_status[index] <= 7, "Invalid or inactive final lap data"
            )
            _check(status in _STATUS, "Missing final status")
            _check(
                math.isfinite(seconds) and 0 <= seconds <= 86400, "Invalid final time"
            )
            rows.append(
                dict(
                    driver=driver,
                    position=position,
                    status=_STATUS[status],
                    laps=laps,
                    best_ms=best,
                    time_ms=round(seconds * 1000),
                    penalty_s=penalty,
                )
            )
            evidence["cars"][driver] = dict(
                driver_id=game_id, grid=grid, reason=reason, penalties=count
            )
        rows.sort(key=lambda row: row["position"])
        report = dict(
            context=self.context,
            roster=self.roster,
            local=self.local,
            source="udp",
            format=fmt,
            session_type=code,
            uid=str(uid),
            rows=rows,
            evidence=evidence,
        )
        validate_report(self.context, self.roster, report)
        return report


class Probe:
    """Redacted settings and car numbers, even for an incompatible or offline grid."""

    def __init__(self):
        self.key = None
        self.data = {}

    def feed(self, packet):
        _check(len(packet) >= _HEADER.size, "Truncated packet header")
        fmt, year, major, minor, version, kind, uid, *_ = _HEADER.unpack_from(packet)
        if kind not in (1, 4):
            return None
        _check(
            fmt in _SIZES and version == 1 and len(packet) == _SIZES[fmt][kind],
            "Unsupported UDP format, packet version or length",
        )
        if self.key != (fmt, year, major, minor, uid):
            self.key = fmt, year, major, minor, uid
            self.data = dict(format=fmt, game_year=year, major=major, minor=minor)
        body = packet[_HEADER.size :]
        if kind == 1:
            self.data.update(
                track=body[7],
                session_type=body[6],
                formula=body[8],
                distance=body[3],
                spectator=bool(body[15]),
                mode=body[665],
                online=body[125],
                equal=body[679],
                ai=body[640],
            )
        else:
            cars = []
            players = set()
            suspect = False
            for ai, driver, network, team, custom, number in _DRIVER[fmt].iter_unpack(
                body[1:]
            ):
                if number:
                    sentinel = 65535 if fmt == 2026 else 255
                    if custom or ai not in (0, 1) or (driver == sentinel) != (ai == 0):
                        suspect = True
                    if ai == 0:
                        suspect |= network in players
                        players.add(network)
                    cars.append(
                        dict(
                            team=team,
                            number=number,
                            human=ai == 0,
                            driver_id=driver if ai else None,
                        )
                    )
            self.data.update(
                active=body[0],
                suspect=suspect,
                cars=sorted(cars, key=lambda c: (c["team"], c["number"])),
            )
        if "cars" in self.data and "track" in self.data:
            return deepcopy(self.data)
        return None


def grid_issues(observed, year, track, roster):
    """Compare only public grid facts. Identity and race acceptance need separate checks."""
    issues = []
    if year not in _STOCK_FORMULA or observed["formula"] != _STOCK_FORMULA[year]:
        issues.append("No matching supported stock season")
    if year == 2026 and observed["format"] != 2026:
        issues.append("Select UDP 2026")
    if observed["online"] != 1 or observed["mode"] != 7:
        issues.append("Online Custom required")
    if observed["equal"] != 0:
        issues.append("Turn Equal Performance off")
    if observed["spectator"]:
        issues.append("Local driver is spectating")
    if observed["track"] != track:
        issues.append("Wrong or unavailable circuit")
    if observed["active"] != len(roster) or len(observed["cars"]) != len(roster):
        issues.append("Unexpected active or populated car count")
    if observed["suspect"] or sum(c["human"] for c in observed["cars"]) != 2:
        issues.append("Expected two distinct human racers and stock AI")
    cars = {(c["team"], c["number"]): c for c in observed["cars"]}
    if len(cars) != len(observed["cars"]):
        issues.append("Duplicate team and race number")
    for seat in roster.values():
        key = seat["team"], seat["number"]
        car = cars.get(key)
        place = f"Team {key[0]} car {key[1]}"
        if not car:
            issues.append(place + " missing")
        elif car["human"] != seat["human"]:
            issues.append(place + " human or AI mismatch")
        elif not car["human"] and car["driver_id"] != seat.get("driver_id"):
            issues.append(place + " AI identity unverified or wrong")
    return issues


def _listen(collector, port, timeout):
    _check(
        _integer(port, 1, 65535) and math.isfinite(timeout) and timeout > 0,
        "Invalid port or timeout",
    )
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", port))
        deadline = time.monotonic() + timeout
        while (remaining := deadline - time.monotonic()) > 0:
            receiver.settimeout(min(remaining, 1.0))
            try:
                packet = receiver.recv(65535)
            except TimeoutError:
                continue
            report = collector.feed(packet)
            if report is not None:
                return report
        if isinstance(collector, Probe):
            raise TimeoutError("Missing UDP session or participants")
        missing = {1: "session", 2: "lap", 4: "participants", 8: "classification"}
        raise TimeoutError(
            "Missing UDP "
            + ", ".join(v for k, v in missing.items() if k not in collector.frames)
        )


def probe(port=20777, timeout=30):
    """Collect a redacted diagnostic in one session, without producing a score."""
    return _listen(Probe(), port, timeout)


def capture(context, roster, local, port=20777, timeout=3600, expected_format=None):
    """Listen only on loopback. Never modify a game file, open a firewall or broadcast."""
    return _listen(Collector(context, roster, local, expected_format), port, timeout)
