"""Host-side career rules. All mutations run inside Store's atomic transaction."""

from hashlib import sha256
import json
from pathlib import Path
import random
import secrets

from . import seasons, telemetry, compat

PLAYERS = ("host", "guest")
CHECKPOINTS = json.loads(
    (Path(__file__).parent / "data" / "development.json").read_bytes()
)


def rules_digest():
    """Pin client-side grid, scoring, telemetry and compatibility behavior as one set."""
    root = Path(__file__).resolve().parent
    files = (
        "career.py",
        "seasons.py",
        "telemetry.py",
        "compat.py",
        "data/seasons.json",
        "data/development.json",
    )
    return digest(
        {
            name: sha256((root / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for name in files
        }
    )


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def encode(value):
    return json.dumps(
        value, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


RULES = rules_digest()


def new(mode="rehearsal", year=2016, start=1):
    check(mode in ("rehearsal", "stock"), "Unknown career mode")
    check(
        2016 <= year <= 2026 and 1 <= start <= len(seasons.season(year)["rounds"]),
        "Invalid start",
    )
    s = dict(
        schema=1,
        rules=RULES,
        career=secrets.token_hex(12),
        mode=mode,
        start=[year, start],
        attempt=0,
        history="",
        events=0,
        years=[],
        records={},
        joined=[],
        latest=None,
        seats={"host": ["williams", 0], "guest": ["williams", 1]},
        development={},
    )
    begin_year(s, year, start)
    return s


def begin_year(s, year, start=1):
    # Stable team IDs carry a small fraction of last season's benefit across rebrands.
    old = s["development"]
    s.update(
        year=year,
        round=start,
        phase="weekend",
        contracts={},
        checks={},
        results={},
        teams={},
        development={},
    )
    for t in seasons.season(year)["teams"]:
        k = t["id"]
        carry = min(4, gain(old[k]) // 3) if k in old else 0
        s["development"][k] = dict(carry=carry, aero=0, engine=0, budget=4)
    start_round(s)


def gain(parts):
    """Illustrative rating, never presented as a change to the installed car."""
    return parts["carry"] + 2 * parts["engine"] + parts["aero"]


def pace_at(s, team):
    """Adapted from F1 Multiplayer league/lineup.rs (AGPL-3.0-or-later).

    Apply movement since the opening checkpoint, since our baseline is early qualifying.
    """
    points = CHECKPOINTS[str(s["year"])][team["id"]]
    delta = 0.0
    if points:
        at = (s["round"] - 0.5) / len(seasons.season(s["year"])["rounds"])
        value = points[0]["delta"]
        for a, b in zip(points, points[1:]):
            fraction = max(0, min(1, (at - a["at"]) / (b["at"] - a["at"])))
            value += fraction * (b["delta"] - a["delta"])
        delta = value - points[0]["delta"]
    return team["pace"] - round(8 * delta) + gain(s["development"][team["id"]])


def start_round(s):
    s.update(index=0, substitute=None, grids={}, checks={})
    reset_attempt(s)


def reset_attempt(s):
    s.update(
        ready=[], reports={}, votes={}, approved=[], hold="", attempt=s["attempt"] + 1
    )


def current(s):
    return seasons.season(s["year"])["rounds"][s["round"] - 1]


def context(s):
    check(s["phase"] == "weekend", "No active weekend")
    return dict(
        career=s["career"],
        year=s["year"],
        round=s["round"],
        attempt=s["attempt"],
        session=seasons.sessions(s["year"], s["round"])[s["index"]],
        track=s["substitute"]
        if s["substitute"] is not None
        else current(s)["track_id"],
    )


def grid(s):
    """Seat contracts replace the two current occupants, never a global driver name."""
    year, rd = s["year"], s["round"]
    names = seasons.lineup(year, rd)
    seats = {tuple(v): k for k, v in s["seats"].items()}
    cars = {}
    for team, drivers in names.items():
        for slot, person in enumerate(drivers):
            driver = seats.get((team, slot), person)
            check(driver not in cars, "Duplicate driver on this grid")
            cars[driver] = {
                "team": team,
                "seat": slot + 1,
                "original": person,
                "number": seasons.number(year, person, rd),
            }
    check(
        len(cars) == len(names) * 2 and set(PLAYERS) <= cars.keys(), "Unresolved grid"
    )
    return cars


def roster(s):
    ids = (
        s["checks"].get("host", {}).get("team_ids", {})
        if s["mode"] == "stock"
        else {k: i for i, k in enumerate(sorted(s["development"]))}
    )
    out = {}
    for d, car in grid(s).items():
        team = ids.get(car["team"])
        check(type(team) is int and car["number"], "Unmapped team or race number")
        out[d] = dict(team=team, number=car["number"], human=d in PLAYERS)
        if s["mode"] == "stock" and d not in PLAYERS:
            identity = telemetry.ai_driver_id(d)
            check(identity is not None, "Missing verified AI identity for " + d)
            out[d]["driver_id"] = identity
    return out


def blockers(s):
    if s["mode"] == "rehearsal":
        return []
    if s["year"] < 2025:
        return ["Historical multiplayer blocked. No permitted on-track adapter."]
    if set(s["checks"]) != set(PLAYERS):
        return ["Both PCs must submit fresh compatibility reports"]
    a, b = (s["checks"][k] for k in PLAYERS)
    issues = list(compat.compare_reports(a, b, s["year"]))
    track = context(s)["track"]
    if track == 42 and any(x["telemetry"] != 2026 for x in (a, b)):
        issues.append("Madrid requires UDP format 2026")
    if track is None or any(track not in x["track_ids"] for x in (a, b)):
        issues.append("Track unavailable. Both must agree to a substitute or skip.")
    if not issues:
        try:
            roster(s)
        except ValueError as exc:
            issues.append(str(exc))
    return issues


def simulate(s, local):
    """Reproducible fictional results. Each player's client constructs its own submission."""
    check(
        s["mode"] == "rehearsal",
        "Simulated classifications cannot enter a stock career",
    )
    ctx = context(s)
    cars = grid(s)
    session = ctx["session"]
    race = session in ("sprint", "race")
    key = seasons.grid_source(s["year"], s["round"], session)
    positions = s["grids"].get(key, {}) if race else {}
    pace = {t["id"]: pace_at(s, t) for t in seasons.season(s["year"])["teams"]}
    seed = digest(ctx)
    times = []
    for i, (driver, car) in enumerate(sorted(cars.items())):
        rng = random.Random(seed + driver)
        lap = 80000 + int((100 - pace[car["team"]]) * 70) + rng.randint(-600, 600)
        lap = lap // len(cars) * len(cars) + i
        laps = 5 if race else 1
        elapsed = lap * laps + (
            positions.get(driver, 0) * 180 + rng.randint(0, 4800) if race else 0
        )
        times.append((elapsed, driver, lap))
    rows = [
        dict(
            driver=d,
            position=i,
            status="finished",
            laps=laps,
            best_ms=best,
            time_ms=total,
            penalty_s=0,
        )
        for i, (total, d, best) in enumerate(sorted(times), 1)
    ]
    return telemetry.fixture_report(ctx, roster(s), local, rows, local + "-" + seed)


def rank(s, constructors=False):
    table = s["teams" if constructors else "results"]

    def key(name):
        x = table[name]
        return (
            x["points"],
            seasons.tiebreak(x["finishes"], s["year"], x["qualifying"]),
        )

    eligible = set(table)
    if constructors and s["year"] == 2018 and s["round"] >= 13:
        eligible.discard("sahara_force_india")
    ordered = sorted(sorted(eligible), key=key, reverse=True)
    tied = [k for k in ordered if key(k) == key(ordered[0])]
    return ordered, tied


def empty_result():
    return dict(points=0, finishes=[], qualifying=[])


def score(s, rows, session):
    cars = grid(s)
    fastest = min(
        (r["best_ms"] for r in rows if r["best_ms"] and r["status"] != "dsq"),
        default=None,
    )
    fastest_count = sum(r["best_ms"] == fastest for r in rows if r["status"] != "dsq")
    check(
        not (session == "race" and 2019 <= s["year"] <= 2024 and fastest_count > 1),
        "Tied fastest laps need timing evidence. Do not assign a bonus by position.",
    )
    s["grids"][session] = {r["driver"]: r["position"] for r in rows}
    for row in rows:
        driver = row["driver"]
        team = cars[driver]["team"]
        pos = row["position"]
        classified = row["status"] == "finished"
        best = (
            row["best_ms"] == fastest and fastest_count == 1 and row["status"] != "dsq"
        )
        points = seasons.scoring(
            s["year"], session, pos, fastest=best, classified=classified
        )
        constructor = seasons.constructor_key(s["year"], s["round"], team)
        for table, k in ((s["results"], driver), (s["teams"], constructor)):
            line = table.setdefault(k, empty_result())
            line["points"] += points
            if classified and session in ("race", "qualifying"):
                line["finishes" if session == "race" else "qualifying"].append(pos)
        record = s["records"].setdefault(
            driver,
            dict(starts=0, points=0, wins=0, podiums=0, poles=0, fastest=0, titles=0),
        )
        record["points"] += points
        pole = "sprint" if s["year"] == 2021 and current(s)["sprint"] else "qualifying"
        record["poles"] += int(session == pole and classified and pos == 1)
        if session == "race":
            record["starts"] += 1
            record["wins"] += int(classified and pos == 1)
            record["podiums"] += int(classified and pos <= 3)
            record["fastest"] += int(best)
        row["points"] = points
        row["team"] = team


def advance(s):
    if s["round"] < len(seasons.season(s["year"])["rounds"]):
        s["round"] += 1
        start_round(s)
        return
    drivers, champ = rank(s)
    teams, constructor = rank(s, True)
    if len(champ) == 1:
        s["records"][champ[0]]["titles"] += 1
    s["years"].append(
        dict(
            year=s["year"],
            champion=champ,
            constructor=constructor,
            drivers={p: s["results"][p]["points"] for p in drivers},
            teams={p: s["teams"][p]["points"] for p in teams},
            seats=s["seats"],
            development=s["development"],
        )
    )
    s["phase"] = "finished" if s["year"] == 2026 else "contracts"
    reset_attempt(s)


def finalize(s):
    ctx = context(s)
    reports = s["reports"]
    rows = telemetry.reconcile(ctx, roster(s), reports["host"], reports["guest"])
    session = ctx["session"]
    score(s, rows, session)
    event = dict(
        context=ctx,
        source=reports["host"]["source"],
        rows=rows,
        uids={k: r["uid"] for k, r in reports.items()},
        evidence=digest(reports),
        original_track=current(s)["track_id"],
        seats=s["seats"],
        replaced={k: grid(s)[k]["original"] for k in PLAYERS},
    )
    s["latest"] = dict(context=ctx, winner=rows[0]["driver"], source=event["source"])
    if session == "race":
        for team in {t for t, _ in s["seats"].values()}:
            s["development"][team]["budget"] += 2
        advance(s)
    else:
        s["index"] += 1
        reset_attempt(s)
    return event


def seat(s, who, payload, contract):
    year = s["year"] + int(contract)
    team, seat = payload["team"], payload["seat"]
    check(
        isinstance(team, str)
        and team in seasons.lineup(year, 1)
        and type(seat) is int
        and seat in (1, 2),
        "Choose an existing team and seat 1 or 2",
    )
    assignments = s["contracts" if contract else "seats"]
    check(
        all(k == who or v != [team, seat - 1] for k, v in assignments.items()),
        "Seat taken",
    )
    assignments[who] = [team, seat - 1]
    if contract and len(assignments) == 2:
        s["seats"] = assignments
        begin_year(s, year)


def apply(s, who, op, p):
    """Return a history entry when an action completes a session or skips a weekend."""
    check(who in PLAYERS and isinstance(p, dict), "Bad action")
    if op in ("join", "resume"):
        if who not in s["joined"]:
            s["joined"].append(who)
        return
    check(who in s["joined"], "Join or resume first")
    if op == "leave":
        s["joined"].remove(who)
        if not s["reports"]:
            reset_attempt(s)
            s["checks"].pop(who, None)
        s["ready"] = []
        s["approved"] = []
        s["votes"] = {}
        return
    if op == "sign":
        check(s["phase"] == "contracts", "No contract window")
        seat(s, who, p, True)
        return
    ctx = context(s)
    if op == "cancel":
        s["votes"].pop(who, None)
        return
    if op == "restart":
        s["votes"][who] = ["restart"]
        if all(s["votes"].get(k) == ["restart"] for k in PLAYERS):
            reset_attempt(s)
        return
    if op == "unready":
        check(not s["reports"], "Reports received. Use paired restart.")
        reset_attempt(s)
        return
    if op in ("check", "seat", "upgrade", "skip", "substitute"):
        check(
            not s["ready"] and not s["reports"],
            "Weekend locked. Unready or restart first.",
        )
        if op == "check":
            compat.validate_report(p, s["year"])
            s["checks"][who] = p
        elif op == "seat":
            check(s["index"] == 0 and s["events"] == 0, "Sign new contracts in winter")
            seat(s, who, p, False)
        elif op == "upgrade":
            check(
                s["index"] == 0 and s["mode"] == "rehearsal",
                "Only simulated cars support upgrades between rounds",
            )
            team = s["seats"][who][0]
            dev = s["development"][team]
            part = p["part"]
            check(part in ("aero", "engine"), "Choose aero or engine")
            cost = 2 if part == "aero" else 4
            check(
                dev["budget"] >= cost and dev[part] < 4,
                "Insufficient team budget or part limit",
            )
            dev[part] += 1
            dev["budget"] -= cost
        else:
            check(s["index"] == 0, "The weekend has already started")
            track = p.get("track") if op == "substitute" else None
            if op == "substitute":
                known = {
                    r["track_id"]
                    for y in (2025, 2026)
                    for r in seasons.season(y)["rounds"]
                }
                check(
                    type(track) is int and track in known, "Choose a known circuit ID"
                )
                if s["mode"] == "stock":
                    check(
                        len(s["checks"]) == 2
                        and all(track in r["track_ids"] for r in s["checks"].values()),
                        "Both players must have that circuit",
                    )
            s["votes"][who] = [op, track]
            if all(s["votes"].get(k) == [op, track] for k in PLAYERS):
                if op == "skip":
                    advance(s)
                    return dict(context=ctx, source="skip", rows=[])
                s["substitute"] = track
                reset_attempt(s)
            return
        s["votes"] = {}
        return
    check(set(s["joined"]) == set(PLAYERS), "Both players must join")
    if op == "ready":
        issues = blockers(s)
        check(not issues, " / ".join(issues))
        check(not s["votes"], "Pending decision. Unready or agree on it.")
        if who not in s["ready"]:
            s["ready"].append(who)
        return
    check(
        len(s["ready"]) == 2 and not s["votes"],
        "Both must be ready with no pending decision",
    )
    if op == "report":
        expected = "simulation" if s["mode"] == "rehearsal" else "udp"
        check(
            p.get("source") == expected and p.get("local") == who,
            "Wrong report source or player",
        )
        telemetry.validate_report(ctx, roster(s), p)
        if expected == "udp":
            check(
                p["format"] == s["checks"][who]["telemetry"], "Wrong telemetry format"
            )
        check(
            who not in s["reports"], "Already submitted. Restart together to replace."
        )
        s["reports"][who] = p
        if len(s["reports"]) == 2:
            try:
                rows = telemetry.reconcile(
                    ctx, roster(s), s["reports"]["host"], s["reports"]["guest"]
                )
                if expected == "udp" and ctx["session"] in ("race", "sprint"):
                    check(
                        rows[0]["laps"] == p["evidence"]["scheduled_laps"],
                        "Shortened session needs review. No automatic full points.",
                    )
            except ValueError as exc:
                s["hold"] = str(exc)
        return
    if op == "approve":
        check(
            len(s["reports"]) == 2 and not s["hold"],
            s["hold"] or "Missing second report",
        )
        if who not in s["approved"]:
            s["approved"].append(who)
        if len(s["approved"]) == 2:
            return finalize(s)
        return
    raise ValueError("Unknown action")
