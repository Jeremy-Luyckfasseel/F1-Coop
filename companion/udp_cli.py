"""Standalone diagnostics and independent capture. Never advances a career."""

import argparse
import json
import sys
from pathlib import Path

from . import seasons, telemetry


def _unique(items):
    data = dict(items)
    if len(data) != len(items):
        raise ValueError("Duplicate JSON field")
    return data


def _read(path):
    if path.stat().st_size > 256 * 1024:
        raise ValueError("Unexpected JSON size")
    data = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object")
    return data


def williams_grid(year):
    """Stock Melbourne opener with both Williams seats occupied by friends."""
    roster = {}
    for team, pair in seasons.lineup(year, 1).items():
        for i, name in enumerate(pair):
            human = team == "williams"
            seat = dict(
                team=seasons.team_id(year, team),
                number=seasons.number(year, name),
                human=human,
            )
            if not human:
                seat["driver_id"] = telemetry.ai_driver_id(name)
            roster[("host", "guest")[i] if human else name] = seat
    return roster


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--probe", action="store_true", help="Only record redacted grid diagnostics"
    )
    group.add_argument(
        "--local", choices=("host", "guest"), help="Capture one private session"
    )
    group.add_argument(
        "--compare",
        nargs=2,
        type=Path,
        metavar=("HOST", "GUEST"),
        help="Compare two reports to the same plan offline",
    )
    parser.add_argument("--plan", type=Path, help="JSON with context and roster")
    parser.add_argument(
        "--year",
        type=int,
        choices=(2025, 2026),
        help="Probe a stock Melbourne opener with two Williams seats",
    )
    parser.add_argument("--out", type=Path, help="New .json file, default is stdout")
    parser.add_argument(
        "--format", type=int, choices=(2025, 2026), help="Require a specific UDP format"
    )
    parser.add_argument("--port", type=int, default=20777)
    parser.add_argument(
        "--timeout",
        type=float,
        help="Seconds. Default 30 for a probe or 3600 for capture",
    )
    args = parser.parse_args(argv)
    if args.out and (args.out.suffix.lower() != ".json" or args.out.exists()):
        parser.error("Choose a new .json file")
    if args.year and (not args.probe or args.plan):
        parser.error("--year is only for a probe without --plan")
    try:
        if args.plan:
            plan = _read(args.plan)
            if set(plan) != {"context", "roster"}:
                parser.error("Expected only context and roster in plan")
        if args.probe:
            if args.format:
                parser.error("Probe detects format automatically")
            if args.plan:
                ctx, roster = plan["context"], plan["roster"]
                telemetry.Collector(ctx, roster, "host")
                year, track = ctx["year"], ctx["track"]
            elif args.year:
                year, track, roster = args.year, 0, williams_grid(args.year)
            output = telemetry.probe(
                args.port, 30 if args.timeout is None else args.timeout
            )
            if args.plan or args.year:
                issues = telemetry.grid_issues(output, year, track, roster)
                output.update(expected_year=year, matches=not issues, issues=issues)
        else:
            if not args.plan:
                parser.error("A capture or comparison requires --plan")
            if args.compare:
                a, b = map(_read, args.compare)
                if a.get("local") != "host" or b.get("local") != "guest":
                    parser.error("Supply host then guest report")
                rows = telemetry.reconcile(plan["context"], plan["roster"], a, b)
                if args.format and a["format"] != args.format:
                    parser.error("Unexpected UDP format")
                output = dict(source=a["source"], format=a["format"], rows=rows)
            else:
                output = telemetry.capture(
                    plan["context"],
                    plan["roster"],
                    args.local,
                    args.port,
                    3600 if args.timeout is None else args.timeout,
                    args.format,
                )
        data = json.dumps(output, indent=2, allow_nan=False)
        if args.out:
            with args.out.open("x", encoding="utf-8") as file:
                print(data, file=file)
        else:
            print(data)
        if output.get("matches") is False:
            print(
                "Grid check failed. Review the redacted issues before driving.",
                file=sys.stderr,
            )
            return 1
        return 0
    except (ValueError, TimeoutError) as exc:
        parser.error(str(exc))
    except OSError as exc:
        parser.error(f"I/O failure ({exc.errno}). Check the files and UDP port.")


if __name__ == "__main__":
    raise SystemExit(main())
