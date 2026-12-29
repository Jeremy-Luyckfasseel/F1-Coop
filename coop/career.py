"""The career rules. Pure functions over one JSON state; Store wraps every change in a transaction.

Nothing here talks to the game or the network, so all of it is covered by the tests.
"""

from hashlib import sha256
import json
from pathlib import Path
import random
import secrets

from . import seasons

SCHEMA = 2
PLAYERS = ("host", "guest")
STATUSES = ("finished", "dnf", "dsq", "nc", "retired", "dns")
ROW = {"driver", "position", "status", "laps", "best_ms", "time_ms", "penalty_s"}
ANY_TRACK = -1  # a round driven on an add-on circuit, whose telemetry ID isn't known up front

# Real in-season development per team, relative to the opening rounds (percent of a lap).
# Interpolation adapted from F1 Multiplayer's league/lineup.rs (AGPL-3.0-or-later).
CHECKPOINTS = json.loads(
    (Path(__file__).parent / "data" / "development.json").read_text(encoding="utf-8")
)

# What one delivered level is worth in lap time (percent), what it costs and how long it takes.
DEPARTMENTS = {
    "aero": dict(name="Aerodynamics", gain=0.06, cost=300, step=100, rounds=2),
    "chassis": dict(name="Chassis", gain=0.05, cost=250, step=90, rounds=2),
    "power": dict(name="Powertrain", gain=0.07, cost=350, step=120, rounds=3),
    "durability": dict(name="Durability", gain=0.0, cost=200, step=60, rounds=1),
}
MAX_LEVEL = 8
PATIENCE = 2.0  # places behind the team's goal, on average, before a team drops its driver
FEW_RACES = 5  # too few races to judge anyone on
PERCENT_PER_AI = 0.12  # lap time per point of AI level, F1Laps' estimate for the 2026 cars
FAIL_CHANCE = 0.12
NEW_RULES = (2017, 2022, 2026)  # big regulation changes wipe more of last year's work
MAX_CARRY = 0.6

# Estimated driver pace against an average F1 driver, percent of a lap (minus is faster).
# Only used when you simulate a session; on track the game's own AI decides.
SKILL = {
    "Max Verstappen": -0.22,
    "Lewis Hamilton": -0.18,
    "Charles Leclerc": -0.14,
    "Fernando Alonso": -0.14,
    "Lando Norris": -0.13,
    "George Russell": -0.12,
    "Oscar Piastri": -0.10,
    "Sebastian Vettel": -0.10,
    "Nico Rosberg": -0.10,
    "Daniel Ricciardo": -0.09,
    "Carlos Sainz": -0.08,
    "Valtteri Bottas": -0.06,
    "Pierre Gasly": -0.05,
    "Kimi Räikkönen": -0.05,
    "Alexander Albon": -0.05,
    "Jenson Button": -0.05,
    "Nico Hülkenberg": -0.04,
    "Sergio Pérez": -0.03,
    "Kimi Antonelli": -0.05,
    "Lance Stroll": 0.05,
    "Nicholas Latifi": 0.18,
    "Nikita Mazepin": 0.25,
    "Logan Sargeant": 0.15,
    "Rio Haryanto": 0.12,
    "Sergey Sirotkin": 0.08,
    "Robert Kubica": 0.12,
}


class Refused(ValueError):
    """An action the rules don't allow. The message is shown to the player as it is."""


class Stale(Refused):
    """The other player changed the career first."""


class Offline(Refused):
    """The host's PC doesn't answer. Nothing was changed."""


def check(ok, reason):
    if not ok:
        raise Refused(reason)


def encode(value):
    return json.dumps(
        value, separators=(",", ":"), sort_keys=True, allow_nan=False
    ).encode()


def digest(value):
    return sha256(encode(value)).hexdigest()


def other(who):
    return PLAYERS[1 - PLAYERS.index(who)]


def rng(s, *key):
    """A generator that gives the same answer on both PCs and after every reload."""
    return random.Random(digest([s["career"], *key]))


def clean_name(value):
    check(isinstance(value, str), "Enter a name")
    value = " ".join(value.split())
    check(1 <= len(value) <= 24 and value.isprintable(), "Names are 1 to 24 characters")
    return value


# ---------------------------------------------------------------- starting a career and a year


def new(
    name="Our career",
    host="Host",
    guest="Guest",
    first=2016,
    last=2026,
    contracts="real",
    stand_ins="pace",
):
    check(
        type(first) is int and type(last) is int and 2016 <= first <= last <= 2026,
        "Choose years between 2016 and 2026",
    )
    check(contracts in ("real", "free"), "Unknown contract rules")
    check(stand_ins in ("pace", "name"), "Unknown choice of cars")
    s = dict(
        schema=SCHEMA,
        career=secrets.token_hex(8),
        name=clean_name(name),
        options=dict(first=first, last=last, contracts=contracts),
        players={"host": clean_name(host), "guest": clean_name(guest)},
        driver={w: dict(acclaim=40.0, money=0.0) for w in PLAYERS},
        attempt=0,
        restarts=0,
        history="",
        events=0,
        before=None,
        years=[],
        records={},
        news=[],
        latest=None,
        dev={},
        seats={"host": ["williams", 0], "guest": ["williams", 1]},
        deals={},
        stand_ins=stand_ins,
    )
    begin_year(s, first)
    for who in PLAYERS:
        s["deals"][who] = opening_deal(s, who)
    say(s, f"Welcome to {first}. Pick your seats before the first session.")
    return s


def opening_deal(s, who):
    team, slot = s["seats"][who]
    return dict(
        team=team,
        slot=slot,
        until=s["year"],
        salary=salary_for(s, s["year"], team, s["driver"][who]["acclaim"]),
    )


def begin_year(s, year):
    old = s["dev"]
    s.update(
        year=year,
        round=1,
        phase="weekend",
        results={},
        teams={},
        offers={},
        walked=[],  # [player, team] talks that broke down; they don't start again this year
        next={},
        duel=dict(qualifying=[0, 0], race=[0, 0]),
        form={w: [0, 0] for w in PLAYERS},  # races, and places ahead of the goal in total
        dev={},
    )
    keep = 1 / 6 if year in NEW_RULES else 1 / 3
    for team in seasons.season(year)["teams"]:
        key = team["id"]
        carry = min(MAX_CARRY, gain(old[key]) * keep) if key in old else 0.0
        s["dev"][key] = dict(
            carry=round(carry, 4),
            parts={d: 0 for d in DEPARTMENTS},
            points=400,
            queue=[],
        )
    start_round(s)


def start_round(s):
    s.update(index=0, substitute=None, grids={})
    reset_attempt(s)


def reset_attempt(s):
    s.update(reports={}, votes={}, attempt=s["attempt"] + 1)


def say(s, text):
    s["news"].append(dict(year=s["year"], round=s["round"], text=text))
    del s["news"][:-60]


def label(s, driver):
    return s["players"].get(driver, driver)


def team_name(year, team):
    return next(t["name"] for t in seasons.season(year)["teams"] if t["id"] == team)


# ---------------------------------------------------------------- cars, teams and the grid


def gain(dev):
    """Lap time a team's own development is worth, in percent."""
    return dev["carry"] + sum(
        DEPARTMENTS[d]["gain"] * n for d, n in dev["parts"].items()
    )


def real_delta(year, round_number, team):
    points = CHECKPOINTS[str(year)].get(team) or []
    if not points:
        return 0.0
    at = (round_number - 0.5) / len(seasons.season(year)["rounds"])
    value = points[0]["delta"]
    for a, b in zip(points, points[1:]):
        part = max(0, min(1, (at - a["at"]) / (b["at"] - a["at"])))
        value += part * (b["delta"] - a["delta"])
    return value - points[0]["delta"]


def gaps(s):
    """Each team's gap to the fastest car this round, percent of a lap."""
    raw = {
        t["id"]: t["gap_percent"]
        + real_delta(s["year"], s["round"], t["id"])
        - gain(s["dev"][t["id"]])
        for t in seasons.season(s["year"])["teams"]
    }
    best = min(raw.values())
    return {k: round(v - best, 4) for k, v in raw.items()}


def ranking(s, year=None):
    """Teams from fastest to slowest: this round, or as they really started another year."""
    if year is None or year == s["year"]:
        pace = gaps(s)
    else:
        pace = {t["id"]: t["gap_percent"] for t in seasons.season(year)["teams"]}
    return sorted(pace, key=lambda k: (pace[k], k))


def car_year(year):
    """Which of the game's own cars suit a year: 2026 has the eleven teams that 2016 needs."""
    return 2026 if year in (2016, 2026) else 2025


def stand_ins(s):
    """Which of the game's own cars plays each team this round: {career's team: game's team}.

    By name, a Renault is an Alpine, whatever that car is worth. By pace, the fastest team of the
    year gets the game's fastest car, and so on. Upgrades count in that order, so a team that
    overtakes another one in development really drives the quicker car from then on.
    """
    order = ranking(s)
    if s["year"] >= 2025 or s.get("cars", "game") != "game" or s.get("stand_ins", "name") == "name":
        return {t: "cadillac" if t == "manor" else t for t in order}
    stock = seasons.season(car_year(s["year"]))["teams"]
    return dict(zip(order, (t["id"] for t in sorted(stock, key=lambda t: (t["gap_percent"], t["id"])))))


def ai_level(s):
    """The AI level for this round, so your upgrades count in a race with the game's own cars.

    The game's cars never change, so the AI moves instead: when a player's car is better against
    the field than the car they really drive, the AI gets slower. With two teams it is the average.
    """
    usual = s.get("ai")
    if usual is None or s["phase"] != "weekend":
        return None
    pace = gaps(s)
    stock = {t["id"]: t["gap_percent"] for t in seasons.season(car_year(s["year"]))["teams"]}
    middle, stock_middle = (sum(p.values()) / len(p) for p in (pace, stock))
    better, cars = 0.0, stand_ins(s)
    for team, _ in s["seats"].values():
        better += ((middle - pace[team]) - (stock_middle - stock[cars[team]])) / 2
    return max(0, min(110, round(usual - better / PERCENT_PER_AI)))


def target(s, team):
    """The finish a team expects from its driver."""
    return 2 * ranking(s).index(team) + 2


def current(s):
    return seasons.season(s["year"])["rounds"][s["round"] - 1]


def session(s):
    check(s["phase"] == "weekend", "There is no race weekend right now")
    return seasons.sessions(s["year"], s["round"])[s["index"]]


def context(s):
    """What a result has to belong to. Anything else is a different session."""
    return dict(
        career=s["career"],
        year=s["year"],
        round=s["round"],
        session=session(s),
        attempt=s["attempt"],
        track=current(s)["track_id"] if s["substitute"] is None else s["substitute"],
    )


def grid(s):
    """Everyone on this round's grid. The two players replace the drivers whose seats they took."""
    year, rd = s["year"], s["round"]
    seats = {tuple(v): k for k, v in s["seats"].items()}
    cars, stock = {}, stand_ins(s)
    for team, drivers in seasons.lineup(year, rd).items():
        for slot, person in enumerate(drivers):
            driver = seats.get((team, slot), person)
            check(driver not in cars, "The same driver is on the grid twice")
            cars[driver] = dict(
                team=team,
                car=stock[team],  # the game's own car that plays it
                slot=slot,
                original=person,
                number=seasons.number(year, person, rd),
            )
    check(set(PLAYERS) <= cars.keys(), "A player has no seat")
    return cars


# ---------------------------------------------------------------- results


def valid_rows(s, rows):
    cars = grid(s)
    check(isinstance(rows, list) and len(rows) == len(cars), "The result is incomplete")
    seen = set()
    for position, row in enumerate(rows, 1):
        check(isinstance(row, dict) and set(row) == ROW, "The result is malformed")
        driver = row["driver"]
        check(
            isinstance(driver, str) and driver in cars and driver not in seen,
            "The result has an unknown or repeated driver",
        )
        seen.add(driver)
        check(row["position"] == position, "The finishing order has a gap")
        check(row["status"] in STATUSES, "The result has an unknown status")
        for field, limit in (
            ("laps", 255),
            ("penalty_s", 255),
            ("best_ms", 2**32 - 1),
            ("time_ms", 86_400_000),
        ):
            check(
                type(row[field]) is int and 0 <= row[field] <= limit,
                "The result has an impossible time or lap count",
            )
    return rows


def valid_report(s, who, report):
    check(
        isinstance(report, dict)
        and set(report) - {"lobby"} == {"context", "source", "uid", "rows", "notes"},
        "The result is malformed",
    )
    lobby = report.get("lobby", {})
    check(
        isinstance(lobby, dict)
        and len(lobby) <= 20
        and all(type(v) is int and 0 <= v <= 255 for v in lobby.values()),
        "The result is malformed",
    )
    check(
        report["context"] == context(s),
        "That result belongs to another session or an earlier attempt",
    )
    check(report["source"] in ("game", "typed"), "Unknown kind of result")
    uid = report["uid"]
    check(isinstance(uid, str) and 1 <= len(uid) <= 80, "The result has no session ID")
    notes = report["notes"]
    check(
        isinstance(notes, list)
        and len(notes) <= 12
        and all(isinstance(n, str) and len(n) <= 200 for n in notes),
        "The result is malformed",
    )
    valid_rows(s, report["rows"])


def fastest_lap(rows):
    timed = [r for r in rows if r["best_ms"] and r["status"] not in ("dsq", "dns")]
    best = min(timed, key=lambda r: (r["best_ms"], r["position"]), default=None)
    return best["driver"] if best else None


def essence(rows):
    """What must match on both PCs: order, status, laps, penalties and who was fastest.

    Lap times of other cars can differ by a few milliseconds between two PCs in a network race.
    """
    return [
        [r["driver"], r["status"], r["laps"], r["penalty_s"]] for r in rows
    ], fastest_lap(rows)


def agree(s):
    """The rows to count when both reports say the same, or None. A typed result has no laps or
    penalties, so against one only the order counts, and the fastest lap when it names one."""
    a, b = (s["reports"].get(w) for w in PLAYERS)
    if not (a and b):
        return None
    if a["source"] == b["source"]:
        return a["rows"] if essence(a["rows"]) == essence(b["rows"]) else None
    typed, game = (a, b) if a["source"] == "typed" else (b, a)

    def order(report):
        return [[r["driver"], r["status"]] for r in report["rows"]]

    quickest = fastest_lap(typed["rows"])
    if order(typed) == order(game) and quickest in (None, fastest_lap(game["rows"])):
        return game["rows"]
    return None


def simulate(s):
    """A reproducible made-up session, for circuits you can't drive."""
    ctx = context(s)
    kind = ctx["session"]
    cars = grid(s)
    pace = gaps(s)
    race = kind in ("sprint", "race")
    source = seasons.grid_source(s["year"], s["round"], kind)
    start = s["grids"].get(source, {}) if race else {}
    laps = (50 if kind == "race" else 17) if race else 1
    fail = 0.10 - 0.006 * (s["year"] - 2016)
    timed, out = [], []
    for driver, car in sorted(cars.items()):
        r = rng(s, "simulate", ctx, driver)
        levels = s["dev"][car["team"]]["parts"]["durability"]
        percent = pace[car["team"]] + SKILL.get(driver, 0.0)
        lap = 80_000 * (1 + percent / 100)
        if race and r.random() < max(0.01, fail - 0.008 * levels):
            done = r.randrange(laps)
            best = round(lap * 1.02 + r.uniform(0, 900)) if done else 0
            out.append((-done, driver, done, best))
            continue
        spread = r.gauss(0, 90 if race else 260)
        total = laps * (lap + spread) + start.get(driver, 0) * (350 if race else 0)
        best = round(lap + r.uniform(300, 1300)) if race else round(total)
        timed.append((round(total), driver, laps, best))
    rows = []
    for total, driver, done, best in sorted(timed):
        rows.append((driver, "finished", done, best, total))
    for _, driver, done, best in sorted(out):
        rows.append((driver, "dnf", done, best, 0))
    return [
        dict(
            driver=d,
            position=i,
            status=st,
            laps=n,
            best_ms=best,
            time_ms=total,
            penalty_s=0,
        )
        for i, (d, st, n, best, total) in enumerate(rows, 1)
    ]


def blank():
    return dict(points=0, finishes=[], qualifying=[])


def score(s, rows, kind):
    cars = grid(s)
    quickest = fastest_lap(rows)
    s["grids"][kind] = {r["driver"]: r["position"] for r in rows}
    pole = "sprint" if s["year"] == 2021 and current(s)["sprint"] else "qualifying"
    for row in rows:
        driver, pos = row["driver"], row["position"]
        team = cars[driver]["team"]
        classified = row["status"] == "finished"
        points = seasons.scoring(
            s["year"], kind, pos, fastest=driver == quickest, classified=classified
        )
        entry = seasons.constructor_key(s["year"], s["round"], team)
        for table, key in ((s["results"], driver), (s["teams"], entry)):
            line = table.setdefault(key, blank())
            line["points"] += points
            if classified and kind in ("race", "qualifying"):
                line["finishes" if kind == "race" else "qualifying"].append(pos)
        record = s["records"].setdefault(
            driver,
            dict(starts=0, points=0, wins=0, podiums=0, poles=0, fastest=0, titles=0),
        )
        record["points"] += points
        record["poles"] += int(kind == pole and classified and pos == 1)
        if kind == "race":
            record["starts"] += int(row["status"] != "dns")
            record["wins"] += int(classified and pos == 1)
            record["podiums"] += int(classified and pos <= 3)
            record["fastest"] += int(driver == quickest)
        row.update(points=points, team=team)


def rank(s, constructors=False):
    """The standings and everyone still level on the lead after countback."""
    table = s["teams" if constructors else "results"]

    def key(name):
        line = table[name]
        return (
            line["points"],
            seasons.tiebreak(line["finishes"], s["year"], line["qualifying"]),
        )

    names = set(table)
    if constructors and s["year"] == 2018 and s["round"] >= 13:
        names.discard("sahara_force_india")
    ordered = sorted(sorted(names), key=key, reverse=True)
    return ordered, [k for k in ordered if key(k) == key(ordered[0])]


def finish_session(s, rows, source, reports):
    ctx = context(s)
    kind = ctx["session"]
    rows = [dict(r) for r in rows]
    score(s, rows, kind)
    place = {r["driver"]: r for r in rows}
    if kind in s["duel"]:
        a, b = (place[w]["position"] for w in PLAYERS)
        s["duel"][kind][int(b < a)] += 1
    event = dict(
        context=ctx,
        event=current(s)["event"],
        source=source,
        rows=rows,
        uids={w: r["uid"] for w, r in reports.items()},
        notes=sorted({n for r in reports.values() for n in r["notes"]}),
        seats=s["seats"],
        names=dict(s["players"]),
        numbers={d: c["number"] for d, c in grid(s).items()},
    )
    # How the lobby was set, so the next one can be compared with it. Qualifying doesn't say it all.
    seen = [r["lobby"] for r in reports.values() if r.get("lobby")]
    if seen and not kind.endswith("qualifying"):
        # Only what both PCs saw alike, so neither gets a warning about the other's view.
        s["lobby"] = {k: v for k, v in seen[0].items() if all(r.get(k) == v for r in seen)}
    s["latest"] = dict(
        year=s["year"],
        round=s["round"],
        session=kind,
        winner=rows[0]["driver"],
        source=source,
    )
    if kind == "race":
        headline(s, rows)
        earn(s, place)
        advance(s)
    else:
        s["index"] += 1
        reset_attempt(s)
    return event


def headline(s, rows):
    where = current(s)["event"]
    parts = [f"{where}: {label(s, rows[0]['driver'])} wins."]
    for who in PLAYERS:
        row = next(r for r in rows if r["driver"] == who)
        goal = target(s, s["seats"][who][0])
        if row["status"] != "finished":
            parts.append(f"{s['players'][who]} didn't finish.")
        else:
            verdict = "beats" if row["position"] <= goal else "misses"
            parts.append(
                f"{s['players'][who]} is P{row['position']} and {verdict} the team's P{goal} goal."
            )
    say(s, " ".join(parts))


def earn(s, place):
    """Resource points for the team, plus acclaim and pay for the driver, after each race."""
    rounds = len(seasons.season(s["year"])["rounds"])
    for team in {t for t, _ in s["seats"].values()}:
        s["dev"][team]["points"] += 250
    for who in PLAYERS:
        team = s["seats"][who][0]
        row = place[who]
        goal = target(s, team)
        done = row["status"] == "finished"
        ahead = goal - row["position"] if done else -6
        s["dev"][team]["points"] += max(
            0, min(200, 60 + 20 * ahead + 4 * int(row["points"]))
        )
        form = s.setdefault("form", {w: [0, 0] for w in PLAYERS})
        form[who] = [form[who][0] + 1, form[who][1] + max(-6, ahead)]
        change = max(-3.0, min(4.0, 0.6 * ahead)) + (1.5 if row["position"] == 1 else 0)
        me = s["driver"][who]
        me["acclaim"] = round(max(0.0, min(100.0, me["acclaim"] + change)), 2)
        me["money"] = round(me["money"] + s["deals"][who]["salary"] / rounds, 3)


# ---------------------------------------------------------------- moving through the calendar


def advance(s):
    rounds = len(seasons.season(s["year"])["rounds"])
    if s["round"] < rounds:
        s["round"] += 1
        deliver(s)
        start_round(s)
        if s["round"] == window_round(s["year"]):
            open_window(s)
        return
    close_year(s)


def close_year(s):
    drivers, champions = rank(s) if s["results"] else ([], [])
    teams, best = rank(s, True) if s["teams"] else ([], [])
    if len(champions) == 1:
        s["records"][champions[0]]["titles"] += 1
    s["years"].append(
        dict(
            year=s["year"],
            champion=champions,
            constructor=best,
            drivers=[[d, s["results"][d]["points"]] for d in drivers],
            teams=[[t, s["teams"][t]["points"]] for t in teams],
            seats=s["seats"],
            duel=s["duel"],
        )
    )
    if champions:
        names = " and ".join(label(s, c) for c in champions)
        say(s, f"{names} {'is' if len(champions) == 1 else 'share'} {s['year']} champion.")
    if s["year"] == s["options"]["last"]:
        s["phase"] = "finished"
        reset_attempt(s)
        return
    s["phase"] = "winter"
    reset_attempt(s)
    judge_drivers(s)
    open_window(s)


def deliver(s):
    """Upgrades due this round arrive. Some fail in the factory, as in the game."""
    for team, dev in s["dev"].items():
        waiting = []
        for job in dev["queue"]:
            if job["due"] > s["round"]:
                waiting.append(job)
                continue
            dept = DEPARTMENTS[job["dept"]]
            where = f"{team_name(s['year'], team)} {dept['name'].lower()} upgrade"
            if (
                rng(s, "deliver", team, s["year"], job["id"]).random()
                < FAIL_CHANCE
            ):
                dev["points"] += job["cost"] // 2
                say(s, f"{where} failed. Half the points are back.")
            else:
                dev["parts"][job["dept"]] += 1
                say(s, f"{where} is on the car.")
        dev["queue"] = waiting


def upgrade_cost(dev, dept):
    """Price of the next level, counting the ones being built."""
    level = dev["parts"][dept] + sum(j["dept"] == dept for j in dev["queue"])
    d = DEPARTMENTS[dept]
    return None if level >= MAX_LEVEL else d["cost"] + d["step"] * level


def order_upgrade(s, who, dept):
    check(s["phase"] == "weekend", "R&D is closed in the winter")
    check(dept in DEPARTMENTS, "Choose a department")
    dev = s["dev"][s["seats"][who][0]]
    check(len(dev["queue"]) < 3, "The factory is full. Wait for a delivery")
    cost = upgrade_cost(dev, dept)
    check(cost is not None, "This department is fully developed")
    check(dev["points"] >= cost, "Your team doesn't have enough resource points")
    due = s["round"] + DEPARTMENTS[dept]["rounds"]
    check(
        due <= len(seasons.season(s["year"])["rounds"]),
        "It wouldn't arrive before the season ends",
    )
    dev["points"] -= cost
    dev["jobs"] = dev.get("jobs", 0) + 1
    dev["queue"].append(
        dict(id=dev["jobs"], dept=dept, due=due, cost=cost, by=who)
    )


# ---------------------------------------------------------------- contracts


def window_round(year):
    """Next year's talks open around the summer break."""
    return round(len(seasons.season(year)["rounds"]) * 0.6) + 1


def salary_for(s, year, team, acclaim):
    """Millions a year. Better teams and better reputations pay more."""
    order = ranking(s, year)
    strength = 1 - order.index(team) / (len(order) - 1)
    return round((0.8 + 14 * strength**2) * (0.5 + acclaim / 100), 1)


def wanted(s, year, team):
    """The acclaim a team looks for."""
    order = ranking(s, year)
    return 85 * (1 - order.index(team) / (len(order) - 1))


def average(s, who):
    """Places ahead of the team's goal per race this season, or None after too few races."""
    races, total = s.get("form", {}).get(who, (0, 0))
    return total / races if races >= FEW_RACES else None


def at_risk(s, who):
    """This player's results are bad enough for the team to look for someone else."""
    score = average(s, who)
    return s["options"]["contracts"] == "real" and score is not None and score < -PATIENCE


def judge_drivers(s):
    """After the last race a team ends the contract of a player who stayed far below its goal."""
    if s["year"] >= s["options"]["last"]:
        return
    for who in PLAYERS:
        team = s["seats"][who][0]
        if not at_risk(s, who) or who in s["next"]:
            continue  # a new contract from the summer stands
        s["deals"][who]["dropped"] = True
        s["walked"].append([who, team])
        s["offers"].get(who, {}).pop(team, None)
        name = team_name(s["year"], team)
        say(s, f"{name} drops {s['players'][who]} after a season far below the team's goal.")


def friends_team(s, who):
    """You can always join your friend: the team they drive for next year talks to you too."""
    mate = s["next"].get(other(who)) or running_deal(s, other(who))
    if not mate or who not in s["offers"] or who in s["next"]:
        return
    team, year = mate["team"], s["year"] + 1
    if team in s["offers"][who] or [who, team] in s["walked"]:
        return
    if team == s["seats"][who][0] and at_risk(s, who):
        return
    s["offers"][who][team] = dict(
        salary=salary_for(s, year, team, s["driver"][who]["acclaim"]),
        patience=3,
        agreed=False,
    )


def running_deal(s, who):
    """A contract that carries on next year, if the team still exists."""
    deal = s["deals"][who]
    year = s["year"] + 1
    if deal.get("dropped"):
        return None
    if deal["until"] >= year and deal["team"] in seasons.lineup(year, 1):
        return deal
    return None


def buyout(s, who):
    deal = running_deal(s, who)
    return round(0.5 * deal["salary"] * (deal["until"] - s["year"]), 1) if deal else 0.0


def open_window(s):
    year = s["year"] + 1
    if year > s["options"]["last"]:
        return
    order = ranking(s, year)
    for who in PLAYERS:
        if who in s["next"]:
            continue
        acclaim = s["driver"][who]["acclaim"]
        offers = dict(s["offers"].get(who, {}))  # talks from the summer go on
        for team in order:
            if team in offers or [who, team] in s["walked"]:
                continue
            if team == s["seats"][who][0] and at_risk(s, who):
                continue
            r = rng(s, "offer", who, year, team, s["phase"])
            need = wanted(s, year, team) + r.uniform(-6, 6)
            if team == s["seats"][who][0]:
                need -= 12
            if acclaim < need and team not in order[-3:]:
                continue
            offers[team] = dict(
                salary=salary_for(s, year, team, acclaim),
                patience=3,
                agreed=False,
            )
        s["offers"][who] = offers
    for who in PLAYERS:
        friends_team(s, who)
        if s["phase"] == "weekend" and at_risk(s, who):
            name = team_name(s["year"], s["seats"][who][0])
            say(s, f"{name} warns {s['players'][who]}: get closer to the team's goal or lose the seat.")
    say(s, f"The {year} driver market is open. Check your offers.")


def ceiling(s, who, team):
    """The most a team will pay. The app never shows it."""
    year = s["year"] + 1
    first = salary_for(s, year, team, s["driver"][who]["acclaim"])
    return round(first * (1.05 + 0.35 * rng(s, "ceiling", who, year, team).random()), 1)


def negotiate(s, who, team, salary):
    offer = s["offers"].get(who, {}).get(team)
    check(offer is not None, "That team hasn't made you an offer")
    check(who not in s["next"], "You've already signed for next year")
    check(offer["patience"] > 0, "They've made their final offer")
    check(not offer["agreed"], "You already agreed a salary. Sign it or leave it")
    check(type(salary) in (int, float) and salary <= 200, "Ask for $200M at most")
    check(salary > offer["salary"], "Ask for more than their offer")
    most = ceiling(s, who, team)
    if salary <= most:
        offer.update(salary=round(float(salary), 1), agreed=True)
        return
    offer["patience"] -= 1
    if offer["patience"] == 0 and team not in ranking(s, s["year"] + 1)[-3:]:
        del s["offers"][who][team]
        s["walked"].append([who, team])
        name = team_name(s["year"] + 1, team)
        say(s, f"{name} walked away from talks with {s['players'][who]}.")
        return
    if most > offer["salary"]:
        offer["salary"] = round((offer["salary"] + most) / 2, 1)


def free_slots(s, who, team):
    """Seats at a team the other player hasn't got for next year."""
    mate = s["next"].get(other(who)) or running_deal(s, other(who))
    return [i for i in (0, 1) if not mate or [mate["team"], mate["slot"]] != [team, i]]


def sign(s, who, team, slot, years):
    year = s["year"] + 1
    check(year <= s["options"]["last"], "This is the last season")
    check(s["phase"] == "winter" or who in s["offers"], "The driver market isn't open yet")
    check(who not in s["next"], "You've already signed for next year")
    check(isinstance(team, str) and team in seasons.lineup(year, 1), "Choose a team")
    check(type(years) is int and 1 <= years <= 3, "Contracts are 1 to 3 years")
    check(type(slot) is int and slot in (0, 1), "Choose a seat")
    check(slot in free_slots(s, who, team), "Your friend has that seat")
    price = 0.0
    if s["options"]["contracts"] == "real":
        offer = s["offers"].get(who, {}).get(team)
        check(offer is not None, "That team hasn't made you an offer")
        check(
            team != s["seats"][who][0] or not at_risk(s, who),
            "Your team won't renew while your results are this far below its goal",
        )
        salary = offer["salary"]
        current_deal = running_deal(s, who)
        if current_deal and team != current_deal["team"]:
            price = buyout(s, who)
            check(
                s["driver"][who]["money"] >= price,
                f"Leaving early costs ${price}M and you don't have it",
            )
    else:
        salary = salary_for(s, year, team, s["driver"][who]["acclaim"])
    s["driver"][who]["money"] = round(s["driver"][who]["money"] - price, 3)
    s["next"][who] = dict(team=team, slot=slot, until=year + years - 1, salary=salary)
    say(
        s,
        f"{s['players'][who]} signs for {team_name(year, team)} until {year + years - 1}.",
    )
    friends_team(s, other(who))


def begin_next(s):
    check(s["phase"] == "winter", "The season isn't over yet")
    deals = {}
    for who in PLAYERS:
        deal = s["next"].get(who) or running_deal(s, who)
        check(deal is not None, f"{s['players'][who]} still needs a contract")
        deals[who] = deal
    a, b = (deals[w] for w in PLAYERS)
    check(
        [a["team"], a["slot"]] != [b["team"], b["slot"]],
        "You can't both have the same seat",
    )
    s["deals"] = deals
    s["seats"] = {w: [d["team"], d["slot"]] for w, d in deals.items()}
    begin_year(s, s["year"] + 1)
    say(s, f"The {s['year']} season begins.")


# ---------------------------------------------------------------- what the players can do


def both(s, who, vote):
    """Record a request. True once the other player asked for the same thing."""
    s["votes"][who] = vote
    return s["votes"].get(other(who)) == vote


def apply(s, who, op, p):
    """Change the state. Returns the finished session's event, "undo", or None."""
    check(who in PLAYERS and isinstance(p, dict), "Unknown player")
    if op in ("upgrade", "negotiate", "sign"):
        # Taking a result back also takes these back, so an earlier yes no longer covers it.
        s["votes"] = {w: v for w, v in s["votes"].items() if v != ["undo"]}
    if op == "rename":
        s["players"][who] = clean_name(p.get("name"))
    elif op == "ai":
        level = p.get("level")
        check(type(level) is int and 0 <= level <= 110, "The AI level goes from 0 to 110")
        s["ai"] = level
    elif op == "cars":
        check(p.get("cars") in ("game", "swofty"), "Choose which cars you drive")
        if s.get("cars", "game") != p["cars"]:
            check(  # both PCs have to read one weekend's results with the same cars
                stand_ins(s) == stand_ins(s | dict(cars=p["cars"]))
                or s["phase"] != "weekend"
                or (s["index"] == 0 and not s["reports"]),
                "This weekend has already started. Change it before the next one",
            )
            s["cars"] = p["cars"]
            chosen = "the game's own cars" if p["cars"] == "game" else "Swofty Launcher's cars"
            say(s, f"{s['players'][who]} switched to {chosen}.")
    elif op == "stand_ins":
        by = p.get("by")
        check(by in ("pace", "name"), "Unknown choice of cars")
        check(s["phase"] != "weekend" or s["index"] == 0, "This weekend has already started")
        if both(s, who, ["stand_ins", by]):
            s["stand_ins"] = by
            reset_attempt(s)  # a result that is already in was read with the other cars
            say(s, "The game's cars now go by " + ("pace: fast teams get fast cars." if by == "pace" else "team name."))
    elif op == "cancel":
        s["votes"].pop(who, None)
    elif op == "decline":
        s["votes"].pop(other(who), None)
    elif op == "undo":
        check(s["before"] is not None, "There is nothing to take back")
        if both(s, who, ["undo"]):
            return "undo"
    elif op == "sign":
        sign(s, who, p.get("team"), p.get("slot"), p.get("years"))
    elif op == "negotiate":
        negotiate(s, who, p.get("team"), p.get("salary"))
    elif op == "begin":
        check(s["phase"] == "winter", "The season isn't over yet")
        if both(s, who, ["begin"]):
            begin_next(s)
    elif op == "upgrade":
        order_upgrade(s, who, p.get("dept"))
    elif op == "seat":
        choose_seat(s, who, p.get("team"), p.get("slot"))
    elif op in ("report", "accept", "simulate", "skip", "substitute", "restart"):
        return weekend(s, who, op, p)
    else:
        raise Refused("Unknown action")
    return None


def choose_seat(s, who, team, slot):
    check(
        s["phase"] == "weekend" and s["events"] == 0 and s["index"] == 0,
        "Seats are only free to choose before the first session",
    )
    check(not s["reports"], "A result is already in")
    check(
        isinstance(team, str)
        and team in seasons.lineup(s["year"], s["round"])
        and type(slot) is int
        and slot in (0, 1),
        "Choose a seat on this grid",
    )
    check(s["seats"][other(who)] != [team, slot], "Your friend has that seat")
    s["seats"][who] = [team, slot]
    s["deals"][who] = opening_deal(s, who)


def weekend(s, who, op, p):
    kind = session(s)
    if op == "report":
        valid_report(s, who, p)
        s["reports"][who] = p
        rows = agree(s)
        if rows:
            typed = all(r["source"] == "typed" for r in s["reports"].values())
            return finish_session(s, rows, "typed" if typed else "game", s["reports"])
    elif op == "accept":
        theirs = s["reports"].get(other(who))
        check(theirs is not None, "Your friend hasn't sent a result")
        check(p.get("uid") == theirs["uid"], "Your friend sent a newer result")
        return finish_session(s, theirs["rows"], theirs["source"], {other(who): theirs})
    elif op == "simulate":
        if both(s, who, ["simulate", s["attempt"]]):
            return finish_session(s, simulate(s), "simulated", {})
    elif op == "skip":
        check(s["index"] == 0, "This weekend has already started")
        if both(s, who, ["skip"]):
            ctx = context(s)
            event = dict(
                context=ctx,
                event=current(s)["event"],
                source="skipped",
                rows=[],
                uids={},
                notes=[],
                seats=s["seats"],
                names=dict(s["players"]),
                numbers={},
            )
            s["latest"] = dict(year=s["year"], round=s["round"], session=kind, winner=None, source="skipped")
            say(s, f"You left out {current(s)['event']}.")
            advance(s)
            return event
    elif op == "substitute":
        track = p.get("track")
        known = set(seasons.TRACK_IDS.values()) | {ANY_TRACK}
        check(track is None or track in known, "Choose a circuit from the list")
        check(s["index"] == 0, "This weekend has already started")
        if both(s, who, ["substitute", track]):
            s["substitute"] = track
            reset_attempt(s)
    elif op == "restart":
        how = p.get("how")
        check(how in ("game", "lobby"), "Unknown kind of restart")
        if both(s, who, ["restart", how]):
            s["restarts"] += 1
            s["restart_how"] = how
            reset_attempt(s)
            say(s, f"You restarted {kind.replace('_', ' ')} in {current(s)['event']}.")
    return None
