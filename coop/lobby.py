"""Is the lobby the one this round needs? Told before the race counts, not after it.

A problem means that the session won't count as it is. A hint is something to look at.

Everything here comes from the telemetry the game sends to this PC. Two of its packets help: the
list of players while you are still in the lobby, and the settings of the session once it loads.
The offsets are from EA's F1 25 v3 and 2026 Season Pack v1.2 telemetry specifications.
"""

from collections import Counter

from . import career, live, seasons
from .career import ANY_TRACK, PLAYERS, Refused
from .view import VENUES

NOT_CHOSEN = (255, 65535)
# Settings that only the lobby's host can change. A race that differs from the last one gets a
# question; the first race decides what is normal.
SAME = dict(
    length="session length",
    damage="car damage",
    damage_rate="car damage rate",
    collisions="collisions",
    corner_cutting="corner cutting",
    parc_ferme="parc fermé",
    safety_car="safety car",
    formation_lap="formation lap",
    red_flags="red flags",
)
RACE_ONLY = {"collisions", "safety_car", "formation_lap", "red_flags"}


def cars(s):
    """{the game's team number: its name} for the cars this year is driven with."""
    year = career.car_year(s["year"])
    names = {t["id"]: t["name"] for t in seasons.season(year)["teams"]}
    return {n: names[t] for n, (y, t) in live.GAME_TEAMS.items() if y == year}


def wanted(s):
    """The team number each player has to take."""
    year, plays = career.car_year(s["year"]), career.stand_ins(s)
    number = {t: n for n, (y, t) in live.GAME_TEAMS.items() if y == year}
    return {w: number[plays[s["seats"][w][0]]] for w in PLAYERS}


def before(s, entries):
    """What is wrong in the lobby itself, from its list of players."""
    people = [e for e in entries if e["human"]]
    taken = [e["team"] for e in people if e["team"] not in NOT_CHOSEN]
    names, need, out = cars(s), wanted(s), []
    if len(people) > 2:
        out.append(f"There are {len(people)} players in the lobby. The career is for the two of you.")
    other = {live.GAME_TEAMS[t][0] for t in taken if t in live.GAME_TEAMS} - {career.car_year(s["year"])}
    if other:
        out.append(f"The lobby has the {min(other)} cars. This year needs the {career.car_year(s['year'])} cars.")
    elif len(people) == 2 and len(taken) == 2:
        # The lobby doesn't say which of the two you are, so look at both cars together.
        if Counter(taken) != Counter(need.values()):
            each = " and ".join(f"{s['players'][w]} takes {names[need[w]]}" for w in PLAYERS)
            out.append(f"You don't have the right cars yet: {each}.")
    return dict(where="lobby", players=len(people), ready=sum(e["ready"] for e in people), problems=out, hints=[])


def during(s, who, session, player, entries):
    """What is wrong in the session that is running, or None when it isn't one for the career."""
    people = sum(e["human"] for e in entries)
    if people > 2 or (people < 2 and not session["online"]):
        return None  # a race with others, or alone; a LAN game may not call itself online
    ctx, grid, out, hints = career.context(s), career.grid(s), [], []
    left = seasons.sessions(s["year"], s["round"])[s["index"] :]
    track, here = ctx["track"], session["track"]
    if track is None:
        out.append("This round's circuit isn't in the game. Agree on another one first.")
    elif track not in (ANY_TRACK, here):
        out.append(f"This is {VENUES.get(here, 'another circuit')}, but the round is at {VENUES[track]}.")
    kinds = Counter(live.KINDS.get(k, "") for k in session["weekend"])
    if kinds:
        missing = [k for k in left if k.endswith("qualifying") and not kinds[k]]
        if kinds["race"] < sum(not k.endswith("qualifying") for k in left):
            if not kinds["race"]:
                missing.append("race")
            elif left[0] != "sprint":  # else it's this one, and the race gets its own lobby
                missing.append("sprint")
        if missing:
            gone = " and no ".join(k.replace("_", " ") for k in missing)
            hints.append(f"This lobby has no {gone}. The career still needs that.")
    if live.KINDS.get(session["type"], "") in ("qualifying", "sprint_qualifying", "race"):
        # The game's sprint weekends have another order than some years. A result that comes
        # early waits for its turn, so it's fine as long as the right session still follows.
        order = session["weekend"]
        later = order[order.index(session["type"]) + 1 :] if session["type"] in order else []
        wrong = _misfit(ctx["session"], session)
        if wrong and all(_misfit(ctx["session"], session | dict(type=k)) for k in later):
            out.append(f"{wrong}.")
    if session["equal"] == 1:
        out.append("Equal performance is on, so every car is the same. Choose realistic.")
    if s.get("cars", "game") == "game":
        out += _cars(s, who, player, entries, grid)
    level = career.ai_level(s)
    if level is not None and session["ai"] and session["ai"] != level:
        hints.append(f"The AI level is {session['ai']}. F1 Co-op suggests {level} for this round.")
    race, last = session["type"] in live.RACES, s.get("lobby") or {}
    changed = [
        name
        for key, name in SAME.items()
        if key in session["settings"]
        and key in last
        and session["settings"][key] != last[key]
        and (race or key not in RACE_ONLY)
    ]
    if changed:
        hints.append(f"Not the same as in your last race: {', '.join(changed)}.")
    return dict(where="session", players=people, ready=0, problems=out, hints=hints)


def _misfit(kind, session):
    try:
        live.right_session(kind, session)
    except Refused as exc:
        return str(exc)
    return ""


def _cars(s, who, player, entries, grid):
    names, need, out = cars(s), wanted(s), []
    other = {live.GAME_TEAMS[e["team"]][0] for e in entries if e["team"] in live.GAME_TEAMS}
    if other and career.car_year(s["year"]) not in other:
        return [f"These are the {min(other)} cars. This year needs the {career.car_year(s['year'])} cars."]
    if len(entries) != len(grid):
        less = len(entries) < len(grid)
        out.append(
            f"There are {len(entries)} cars and this grid has {len(grid)}. "
            + ("The others count as not started." if less else "The result can't count.")
        )
    me = next((e for e in entries if e["index"] == player and e["human"]), None)
    mates = [e for e in entries if e["human"] and e is not me]
    if me and not mates:
        out.append("Your friend isn't in this session.")
    for driver, car in ((who, me), (career.other(who), mates[0] if len(mates) == 1 else None)):
        if car and car["team"] not in (need[driver], *NOT_CHOSEN):
            whose = "You drive" if driver == who else f"{s['players'][driver]} drives"
            out.append(f"{whose} {names.get(car['team'], 'another car')}, but it should be {names[need[driver]]}.")
    return out


def look(s, who, reader):
    """The check for right now, or None when the game isn't in a lobby or a shared session."""
    if s["phase"] != "weekend":
        return None
    now = reader.positions()
    if now and str(reader.uid) in reader.done:
        return None  # the results screen: the career has moved on, the game not yet
    if now:
        session, player, entries = now
        return during(s, who, session, player, entries) if entries else None
    waiting = reader.waiting()
    if waiting and s.get("cars", "game") == "game":
        return before(s, waiting)
    return None
