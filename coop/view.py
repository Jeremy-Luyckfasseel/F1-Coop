"""Everything the window shows, worked out from the saved state. No rules live here."""

from . import career, cars as upgrades, packs, seasons
from .career import PLAYERS, other

# A circuit that suits the missing one and wasn't on that year's calendar, best first.
STAND_INS = {
    "Sepang": (3, 32, 29),
    "Sochi": (29, 31),
    "Hockenheim": (26, 27),
    "Paul Ricard": (27, 32, 30),
    "Mugello": (26, 32),
    "Nürburgring": (27, 32),
    "Portimão": (30, 29),
    "Istanbul Park": (32, 42),
}
SPARE = (27, 26, 32, 29, 30, 31, 42)
VENUES = {
    0: "Melbourne",
    2: "Shanghai",
    3: "Bahrain",
    4: "Barcelona",
    5: "Monaco",
    6: "Montreal",
    7: "Silverstone",
    9: "Budapest",
    10: "Spa",
    11: "Monza",
    12: "Singapore",
    13: "Suzuka",
    14: "Abu Dhabi",
    15: "Austin",
    16: "São Paulo",
    17: "Spielberg",
    19: "Mexico City",
    20: "Baku",
    26: "Zandvoort",
    27: "Imola",
    29: "Jeddah",
    30: "Miami",
    31: "Las Vegas",
    32: "Lusail",
    42: "Madrid",
}


def stand_in(year, venue):
    if venue == "Sakhir Outer":
        return 3  # the same circuit, only the longer lap
    used = {r["track_id"] for r in seasons.season(year)["rounds"]}
    for track in (*STAND_INS.get(venue, ()), *SPARE):
        if track not in used:
            return track
    return 32


def build(s, me):
    year = s["year"]
    data = seasons.season(year)
    teams = {t["id"]: t for t in data["teams"]}
    entries = {**{k: t["name"] for k, t in teams.items()}}
    entries["sahara_force_india"] = "Sahara Force India"
    if year == 2018 and s["round"] >= 13:
        entries["silverstone"] = "Racing Point Force India"
    cars = career.grid(s)
    models = {t["id"]: t["name"] for t in seasons.season(career.car_year(year))["teams"]}
    plays = {c["team"]: models[c["car"]] for c in cars.values()}
    pace = career.gaps(s)
    order = career.ranking(s)
    here = data["rounds"][s["round"] - 1]
    friend = other(me)

    def person(driver):
        return dict(
            id=driver,
            name=career.label(s, driver),
            me=driver == me,
            friend=driver == friend,
            team=cars[driver]["team"] if driver in cars else None,
            number=cars[driver]["number"] if driver in cars else None,
        )

    def standing(constructors):
        table = s["teams" if constructors else "results"]
        names, level = career.rank(s, constructors) if table else ([], [])
        rows = []
        for i, key in enumerate(names, 1):
            line = table[key]
            row = dict(
                place=i,
                points=line["points"],
                wins=line["finishes"].count(1),
                level=line["points"] > 0 and len(level) > 1 and key in level,
            )
            rows.append(
                row | (dict(id=key, name=entries.get(key, key)) if constructors else person(key))
            )
        return rows

    def report(who):
        r = s["reports"].get(who)
        return r and dict(uid=r["uid"], source=r["source"], notes=r["notes"], rows=r["rows"])

    def garage(who):
        team = s["seats"][who][0]
        dev = s["dev"][team]
        return dict(
            team=team,
            points=dev["points"],
            carry=dev["carry"],
            gain=round(career.gain(dev), 3),
            queue=[
                dict(q, name=career.DEPARTMENTS[q["dept"]]["name"]) for q in dev["queue"]
            ],
            parts=[
                dict(
                    id=d,
                    name=info["name"],
                    level=dev["parts"][d],
                    max=career.MAX_LEVEL,
                    cost=career.upgrade_cost(dev, d),
                    rounds=info["rounds"],
                    gain=info["gain"],
                )
                for d, info in career.DEPARTMENTS.items()
            ],
        )

    out = dict(
        id=s["career"],
        name=s["name"],
        options=s["options"],
        me=me,
        friend=friend,
        players=s["players"],
        year=year,
        round=s["round"],
        rounds=len(data["rounds"]),
        phase=s["phase"],
        events=s["events"],
        can_undo=s["before"] is not None,
        votes=s["votes"],
        reports={w: report(w) for w in PLAYERS},
        latest=s["latest"] and dict(s["latest"], winner=career.label(s, s["latest"]["winner"])),
        event=here["event"],
        venue=here["name"],
        layout_note=here["layout_note"],
        track=here["track_id"],
        substitute=s["substitute"],
        addon_circuit=packs.CIRCUITS.get(here["name"]),
        stand_in=stand_in(year, here["name"]) if here["track_id"] is None else None,
        index=s["index"],
        sessions=seasons.sessions(year, s["round"]),
        pack=packs.for_year(year),
        cars=s.get("cars", "game"),
        car_year=career.car_year(year),
        stand_ins=s.get("stand_ins", "name") if year < 2025 else None,
        ai=dict(usual=s.get("ai"), level=career.ai_level(s)),
        upgrades=dict(
            wanted=upgrades.stamp(s) if upgrades.supported(year) else None,
            installed=upgrades.on_cars(),
            weights=upgrades.kilograms(s) if upgrades.supported(year) else None,
        ),
        seats={
            w: dict(
                team=t,
                team_name=teams[t]["name"],
                chassis=teams[t]["chassis"],
                car=plays[t],
                slot=slot,
                instead_of=cars[w]["original"],
                number=cars[w]["number"],
                goal=career.target(s, t),
            )
            for w, (t, slot) in s["seats"].items()
        },
        choose_seats=s["phase"] == "weekend" and s["events"] == 0 and not s["reports"],
        grid=[
            dict(
                id=t,
                name=teams[t]["name"],
                chassis=teams[t]["chassis"],
                car=plays[t],
                gap=pace[t],
                drivers=sorted(
                    (person(d) | dict(slot=c["slot"], original=c["original"]) for d, c in cars.items() if c["team"] == t),
                    key=lambda d: d["slot"],
                ),
            )
            for t in order
        ],
        drivers=standing(False),
        teams=standing(True),
        duel=s["duel"],
        driver={
            w: dict(
                s["driver"][w],
                deal=dict(s["deals"][w], team_name=teams.get(s["deals"][w]["team"], {}).get("name")),
                record=s["records"].get(w),
                average=career.average(s, w),
                at_risk=career.at_risk(s, w)
                and year < s["options"]["last"]
                and w not in s["next"],
            )
            for w in PLAYERS
        },
        garage={w: garage(w) for w in PLAYERS},
        calendar=[
            dict(
                round=r["round"],
                event=r["event"],
                venue=r["name"],
                sprint=r["sprint"],
                missing=r["track_id"] is None,
            )
            for r in data["rounds"]
        ],
        years=[
            dict(
                year=y["year"],
                champion=[career.label(s, c) for c in y["champion"]],
                constructor=[
                    next((t["name"] for t in seasons.season(y["year"])["teams"] if t["id"] == c), c)
                    for c in y["constructor"]
                ],
                players={
                    w: dict(
                        team=career.team_name(y["year"], y["seats"][w][0]),
                        points=next((p for d, p in y["drivers"] if d == w), 0),
                        place=next((i for i, (d, _) in enumerate(y["drivers"], 1) if d == w), None),
                    )
                    for w in PLAYERS
                },
            )
            for y in s["years"]
        ],
        news=s["news"][::-1][:25],
        circuits=[dict(id=i, name=VENUES[i]) for i in sorted(VENUES, key=VENUES.get)],
        market=None,
    )
    if year < s["options"]["last"] and s["phase"] != "finished":
        out["market"] = market(s, me)
    return out


def market(s, me):
    """Contract talks for next year, from this player's side."""
    year = s["year"] + 1
    teams = {t["id"]: t for t in seasons.season(year)["teams"]}
    order = career.ranking(s, year)
    lineup = seasons.lineup(year, 1)
    free = s["options"]["contracts"] == "free"
    offers = s["offers"].get(me, {})
    keep = career.running_deal(s, me)
    choices = []
    for team in order:
        offer = offers.get(team)
        if not offer and not free:
            continue
        choices.append(
            dict(
                team=team,
                name=teams[team]["name"],
                chassis=teams[team]["chassis"],
                rank=order.index(team) + 1,
                salary=offer["salary"]
                if not free
                else career.salary_for(s, year, team, s["driver"][me]["acclaim"]),
                patience=0 if free else offer["patience"],
                agreed=free or offer["agreed"],
                seats=[
                    dict(slot=i, driver=lineup[team][i]) for i in career.free_slots(s, me, team)
                ],
                buyout=career.buyout(s, me) if keep and keep["team"] != team and not free else 0,
            )
        )
    return dict(
        year=year,
        open=me in s["offers"] or s["phase"] == "winter",
        opens=career.window_round(s["year"]),
        choices=choices,
        keep=keep and dict(keep, name=teams[keep["team"]]["name"]),
        signed={
            w: d and dict(d, name=teams[d["team"]]["name"])
            for w in PLAYERS
            for d in [s["next"].get(w)]
        },
        ready={
            w: w in s["next"] or career.running_deal(s, w) is not None for w in PLAYERS
        },
    )
