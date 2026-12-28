"""Historical championship data and scoring. Source notes and assumptions in SEASONS.md."""

import json
from collections import Counter
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from statistics import median

YEARS = range(2016, 2027)

# EA's 2026 Season Pack v1.2 UDP appendix, normal direction only.
# These IDs are protocol values. A folder or an ID alone does not establish access.
TRACK_IDS = {
    "melbourne": 0,
    "shanghai": 2,
    "bahrain": 3,
    "catalunya": 4,
    "monaco": 5,
    "montreal": 6,
    "silverstone": 7,
    "hungaroring": 9,
    "spa_francorchamps": 10,
    "monza": 11,
    "singapore": 12,
    "suzuka": 13,
    "abu_dhabi": 14,
    "texas": 15,
    "brazil": 16,
    "austria": 17,
    "mexico": 19,
    "baku": 20,
    "zandvoort": 26,
    "imola": 27,
    "jeddah": 29,
    "miami": 30,
    "las_vegas": 31,
    "losail": 32,
    "madrid": 42,
}

_LAYOUT_CHANGES = {
    0: (2022, "Old Albert Park with the Turn 9–10 chicane"),
    4: (2023, "Barcelona with final-sector chicane"),
    12: (2023, "Marina Bay with the old stadium section"),
    14: (2021, "Yas Marina before the 2021 redesign"),
}

_DATA = json.loads(
    (Path(__file__).parent / "data" / "seasons.json").read_text(encoding="utf-8")
)


def _check_year(year):
    if type(year) is not int or year not in YEARS:
        raise ValueError("Select an integer year between 2016 and 2026")


def _names(drivers):
    return [name for name, _ in drivers]


def _layout(year, track_id):
    if track_id is None:
        return "No matching normal-direction layout in the Season 8 UDP appendix"
    if track_id in _LAYOUT_CHANGES:
        changed, original = _LAYOUT_CHANGES[track_id]
        if year < changed:
            return f"{original} required. Stock layout is a substitute."
    return ""


@lru_cache(maxsize=11)
def _catalog(year):
    raw = _DATA[str(year)]
    pole_times = [
        min(t) for t in zip(*(team["qualifying_ms"] for team in raw["teams"].values()))
    ]
    teams = []
    for key, team in raw["teams"].items():
        # Compare each team's quicker car with that weekend's quickest qualifying lap.
        gaps = [
            100 * (t / pole - 1) for t, pole in zip(team["qualifying_ms"], pole_times)
        ]
        gap = median(gaps)
        teams.append(
            {
                "id": key,
                "name": team["name"],
                "chassis": team["chassis"],
                "drivers": _names(team["drivers"]),
                "gap_percent": round(gap, 3),
            }
        )
    rounds = []
    for index, row in enumerate(raw["rounds"], 1):
        event, name, track_id, sprint = row[:4]
        changes = row[4] if len(row) == 5 else {}
        rounds.append(
            {
                "round": index,
                "event": event,
                "name": name,
                "track_id": track_id,
                "layout_note": _layout(year, track_id),
                "sprint": sprint,
                "changes": {team: _names(pair) for team, pair in changes.items()},
            }
        )
    return {"year": year, "teams": teams, "rounds": rounds}


def season(year):
    """Copy the season so a caller's overrides cannot mutate another career."""
    _check_year(year)
    return deepcopy(_catalog(year))


def _weekend(year, round_number):
    _check_year(year)
    rounds = _catalog(year)["rounds"]
    if type(round_number) is not int or not 1 <= round_number <= len(rounds):
        raise ValueError(f"{year} has rounds 1 through {len(rounds)}")
    return rounds[round_number - 1]


@lru_cache(maxsize=256)
def _seats(year, round_number):
    raw = _DATA[str(year)]
    seats = {key: team["drivers"] for key, team in raw["teams"].items()}
    for row in raw["rounds"][:round_number]:
        if len(row) == 5:
            seats.update(row[4])
    return seats


def lineup(year, round_number):
    """Actual entrant pairs for this round before the career replaces any seats."""
    _weekend(year, round_number)
    return {key: _names(pair) for key, pair in _seats(year, round_number).items()}


def constructor_key(year, round_number, team_slug):
    """Keep 2018 Force India points separate before the new Spa entry."""
    _weekend(year, round_number)
    if team_slug not in _seats(year, round_number):
        raise ValueError("Unknown constructor in this season")
    if year == 2018 and round_number <= 12 and team_slug == "silverstone":
        return "sahara_force_india"
    return team_slug


def number(year, driver_name, round_number=1):
    """Current race number, including temporary numbers. Inactive drivers return None."""
    _weekend(year, round_number)
    for pair in _seats(year, round_number).values():
        for name, value in pair:
            if name == driver_name:
                return value
    return None


def sessions(year, round_number):
    """Competitive sessions, in order. Each qualifying result is a final classification."""
    weekend = _weekend(year, round_number)
    if not weekend["sprint"]:
        return ["qualifying", "race"]
    if year < 2023:
        return ["qualifying", "sprint", "race"]
    if year == 2023:
        return ["qualifying", "sprint_qualifying", "sprint", "race"]
    return ["sprint_qualifying", "sprint", "qualifying", "race"]


def grid_source(year, round_number, kind):
    """Grid basis before penalties. Qualifying sessions have no previous grid."""
    if kind not in sessions(year, round_number):
        raise ValueError("Session is not part of this weekend")
    if kind == "sprint":
        return "qualifying" if year < 2023 else "sprint_qualifying"
    if kind == "race":
        return (
            "sprint"
            if year < 2023 and _weekend(year, round_number)["sprint"]
            else "qualifying"
        )
    return None


_RACE = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
_SPRINT = (8, 7, 6, 5, 4, 3, 2, 1)
_REDUCED = (
    (6, 4, 3, 2, 1),
    (13, 10, 8, 6, 5, 4, 3, 2, 1),
    (19, 14, 12, 10, 8, 6, 4, 3, 2, 1),
)


def scoring(
    year,
    kind,
    position,
    fastest=False,
    classified=True,
    *,
    distance=1.0,
    minimum_laps=True,
    suspended=True,
):
    """Score one final position after penalties.

    distance is a fraction of the *agreed game race*, even in a short weekend.
    For shortened events the caller must establish the year's minimum lap test.
    suspended indicates a race stopped and not resumed, relevant through 2022.
    """
    _check_year(year)
    if kind not in ("qualifying", "sprint_qualifying", "sprint", "race"):
        raise ValueError("Unknown competitive session")
    if not 0 <= distance <= 1:
        raise ValueError("Distance must be a fraction in [0, 1]")
    if (
        not classified
        or not minimum_laps
        or distance == 0
        or kind.endswith("qualifying")
    ):
        return 0
    if type(position) is not int or not 1 <= position <= 22:
        raise ValueError("Expected a classified position of 1 through 22")
    if kind == "sprint":
        if year < 2021:
            raise ValueError("No sprints before 2021")
        if year == 2021:
            points = max(0, 4 - position)
            return points / 2 if suspended and distance < 0.75 else points
        if distance < 0.5 and (year > 2022 or suspended):
            return 0
        return _SPRINT[position - 1] if position <= 8 else 0
    if position > 10:
        return 0
    bonus = int(
        bool(fastest) and 2019 <= year <= 2024 and (year < 2022 or distance >= 0.5)
    )
    if distance >= 0.75 or (year <= 2022 and not suspended):
        return _RACE[position - 1] + bonus
    if year < 2022:
        return (_RACE[position - 1] + bonus) / 2
    table = _REDUCED[int(distance >= 0.25) + int(distance >= 0.5)]
    return (table[position - 1] if position <= len(table) else 0) + bonus


def tiebreak(positions, year=None, qualifying=()):
    """Compare descending after points. A remaining tie requires adjudication."""
    if year is not None:
        _check_year(year)

    def counts(values):
        totals = Counter(values)
        return tuple(totals[p] for p in range(1, 23))

    return counts(positions) + (counts(qualifying) if year == 2026 else ())
