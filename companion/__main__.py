"""Private companion. Command line entry point for both Windows PCs."""

import argparse
import base64
import json
from pathlib import Path
import sqlite3
import sys
import time

from . import VERSION, career as c, network as net, telemetry, seasons
from .store import Store

HELP = """show | grid | standings | records | history [count] | years | plan
check FILE | seat TEAM 1|2 | upgrade aero|engine | sign TEAM 1|2
ready | unready | capture | submit FILE | simulate | review | approve
restart | skip | substitute TRACK_ID | cancel | resume | leave | quit
versions | restore VERSION confirm | diagnostic | source | help
Both players must approve matching reports. Restart discards pending reports by agreement.
Restore creates a new head at the selected version. Only the host can restore.
Use 'show' before acting when the other player has changed the save."""


def info(snap):
    s = snap["state"]
    print(
        f"v{snap['version']}  {s['mode'].upper()}  {s['year']}  {s['phase']}  •  {s['events']} decisions"
    )
    if s["phase"] == "weekend":
        ctx = c.context(s)
        rd = c.current(s)
        print(
            f"R{s['round']}  {rd['event']} / {rd['name']}  ·  {ctx['session']}  ·  attempt {s['attempt']}  ·  track {ctx['track']}"
        )
        if rd["layout_note"]:
            print(rd["layout_note"])
        if s["substitute"] is not None:
            print("Agreed substitute circuit in use")
        if s["mode"] == "stock":
            for issue in c.blockers(s):
                print("BLOCKED —", issue)
        print(
            "Joined",
            s["joined"],
            " Ready",
            s["ready"],
            " Reports",
            list(s["reports"]),
            " Approved",
            s["approved"],
        )
        if s["votes"]:
            print("Pending", s["votes"])
        if s["hold"]:
            print("HELD —", s["hold"])
        elif len(s["reports"]) == 2:
            print("Matching reports. Review both finish screens before approval.")
    elif s["phase"] == "contracts":
        print("Season ended. Both sign next year's contracts.", s["contracts"])
        print("Teams available", ", ".join(seasons.lineup(s["year"] + 1, 1)))
    else:
        print("Finale complete. See years, records and standings.")
    for player, (team, index) in s["seats"].items():
        print(
            f"{player:5}  {team} seat {index+1}  {s['results'].get(player,{}).get('points',0)} pts"
        )
    if s["latest"]:
        last = s["latest"]
        print("Last", last["source"], last["context"]["session"], "P1", last["winner"])


def show_grid(s):
    cars = c.grid(s)
    for team in seasons.season(s["year"])["teams"]:
        k = team["id"]
        pair = [
            f"#{car['number']} {name}" for name, car in cars.items() if car["team"] == k
        ]
        print(f"{k:13} {team['name']} {team['chassis']}  {' / '.join(pair)}")
        if s["mode"] == "rehearsal":
            print(f"   Estimated rating {c.pace_at(s,team)}", s["development"][k])
    print("Target roster only. Verify against the lobby and both grids.")
    for role in c.PLAYERS:
        print(f"{role} replaces {cars[role]['original']} for this round")


def print_rows(rows):
    for row in rows:
        print(
            f"{row['position']:2}  {row['driver']:22} {row['status']:8}  {row['laps']} laps  "
            f"{row['best_ms']/1000:.3f}s best  {row['time_ms']/1000:.3f}s raw  "
            f"+{row['penalty_s']}s  {row.get('points','-')} pts"
        )


def export(prefix, data):
    name = f"{prefix}-{time.time_ns()}"
    if isinstance(data, bytes):
        path = Path(name + ".zip")
        with path.open("xb") as f:
            f.write(data)
    else:
        path = Path(name + ".json")
        with path.open("x", encoding="utf-8") as f:
            print(json.dumps(data, indent=2, allow_nan=False), file=f)
    print("Saved", path)
    return path


def diagnostic(snap):
    s = snap["state"]
    keys = "mode year round phase attempt events ready approved".split()
    data = {k: s[k] for k in keys}
    data.update(
        build=VERSION,
        rules=c.RULES,
        version=snap["version"],
        pending=list(s["reports"]),
        conflict=bool(s["hold"]),
        history=s["history"],
        state=snap["checksum"],
    )
    if s["phase"] == "weekend":
        data.update(
            session=c.context(s)["session"],
            track=c.context(s)["track"],
            blockers=c.blockers(s),
        )
    data["checks"] = s["checks"]
    return data


def client(address, who, key):
    def send(op="show", snap=None, p=None):
        return net.request(address, who, key, op, snap, p)

    print(net.OFFER)
    snap = send("resume", send())
    print("Connected as", who, "• help lists commands • show refreshes")
    info(snap)
    while True:
        try:
            line = input(f"{who} v{snap['version']}> ").strip()
            op, _, arg = line.partition(" ")
            op = op.lower()
            s = snap["state"]
            data = {}
            if op in ("quit", "exit"):
                return
            if op in ("help", "?", ""):
                print(HELP)
                continue
            if op == "show":
                snap = send()
                info(snap)
                continue
            if op == "grid":
                show_grid(s)
                continue
            if op == "standings":
                for constructors in (False, True):
                    table = s["teams" if constructors else "results"]
                    order, winners = c.rank(s, constructors)
                    for i, k in enumerate(order, 1):
                        print(f"{i:2}  {k:24} {table[k]['points']:5} pts")
                    if len(winners) > 1:
                        print("Lead tied after countback. Review required.")
                continue
            if op in ("records", "years"):
                print(json.dumps(s[op], indent=2, ensure_ascii=False))
                continue
            if op == "review":
                snap = send()
                s = snap["state"]
                if s["hold"]:
                    print("HELD —", s["hold"])
                for author, report in s["reports"].items():
                    print(author, report["source"])
                    print_rows(report["rows"])
                if not s["reports"]:
                    print("No pending reports")
                continue
            if op == "history":
                for event in send("history", None, {"limit": int(arg or 1)}):
                    print(event["context"], event["source"])
                    print_rows(event["rows"])
                continue
            if op == "source":
                export("source", base64.b64decode(send("source"), validate=True))
                continue
            if op == "diagnostic":
                export("diagnostic", diagnostic(send()))
                continue
            if op == "versions":
                for row in send("versions"):
                    print(*row)
                continue
            if op == "plan":
                export("plan", dict(context=c.context(s), roster=c.roster(s)))
                continue
            if op in ("submit", "check"):
                from .udp_cli import _read

                data = _read(Path(arg.strip().strip('"')))
                if op == "submit":
                    telemetry.validate_report(c.context(s), c.roster(s), data)
                    op = "report"
                else:
                    c.compat.validate_report(data, s["year"])
            elif op == "capture":
                snap = send()
                s = snap["state"]
                c.check(
                    s["mode"] == "stock"
                    and len(s["ready"]) == 2
                    and who not in s["reports"],
                    "Both players must be ready for a new stock session",
                )
                settings = s["checks"][who]
                print(
                    "Listening on loopback. Start the session. Ctrl+C cancels capture."
                )
                try:
                    data = telemetry.capture(
                        c.context(s),
                        c.roster(s),
                        who,
                        port=settings["telemetry_port"],
                        expected_format=settings["telemetry"],
                    )
                except KeyboardInterrupt:
                    print("Capture cancelled")
                    continue
                path = export("pending-" + who, data)
                print("If delivery fails, inspect show and retry with submit", path)
                # The peer may have submitted first. Never send to a changed attempt.
                snap = send()
                c.check(
                    c.context(snap["state"]) == data["context"],
                    "Host advanced or restarted. Report retained.",
                )
                op = "report"
            elif op == "simulate":
                data = c.simulate(s, who)
                op = "report"
            elif op in ("seat", "sign"):
                team, number = arg.split()
                data = dict(team=team, seat=int(number))
            elif op == "upgrade":
                data = {"part": arg}
            elif op == "substitute":
                data = {"track": int(arg)}
            elif op == "restore":
                version, confirmation = arg.split()
                c.check(confirmation == "confirm", "Use restore VERSION confirm")
                data = {"version": int(version)}
            elif op not in (
                "ready",
                "unready",
                "approve",
                "join",
                "resume",
                "leave",
                "restart",
                "cancel",
                "skip",
            ):
                print(HELP)
                continue
            snap = send(op, snap, data)
            info(snap)
            if op == "leave":
                return
        except (OSError, ValueError, TypeError, KeyError) as exc:
            print("Action incomplete —", exc, "• show to refresh")
        except EOFError:
            return


def main():
    parser = argparse.ArgumentParser(description=__doc__, epilog=net.OFFER)
    sub = parser.add_subparsers(dest="cmd", required=True)
    create = sub.add_parser(
        "new", help="New private save. Both Williams seats by default."
    )
    create.add_argument("folder", type=Path)
    create.add_argument("--mode", choices=("rehearsal", "stock"), default="rehearsal")
    create.add_argument("--year", type=int, default=2016)
    create.add_argument("--round", type=int, default=1)
    host = sub.add_parser("host", help="Host or resume an existing career")
    host.add_argument("folder", type=Path)
    host.add_argument(
        "--network",
        action="store_true",
        help="Listen beyond loopback. Requires a private route.",
    )
    play = sub.add_parser("play", help="Host's local player console")
    play.add_argument("folder", type=Path)
    join = sub.add_parser("join", help="Guest console")
    join.add_argument("address")
    join.add_argument("invite", type=Path)
    for x in (host, play, join):
        x.add_argument("--port", default=net.PORT, type=int)
    backup = sub.add_parser("backup", help="Take a verified snapshot for safekeeping")
    backup.add_argument("folder", type=Path)
    backup.add_argument("out", type=Path)
    fork = sub.add_parser(
        "recover", help="Recover backup into a new private folder, rotating both keys"
    )
    fork.add_argument("backup", type=Path)
    fork.add_argument("folder", type=Path)
    args = parser.parse_args()
    if args.cmd == "new":
        net.initialize(args.folder, c.new(args.mode, args.year, args.round))
        print("Created", args.mode, "save. Only share guest.key privately.")
    elif args.cmd == "host":
        net.serve(args.folder, "0.0.0.0" if args.network else "127.0.0.1", args.port)
    elif args.cmd == "play":
        client(("127.0.0.1", args.port), "host", net.read_key(args.folder / "host.key"))
    elif args.cmd == "join":
        client((args.address, args.port), "guest", net.read_key(args.invite))
    elif args.cmd == "backup":
        db = Store(args.folder / "career.sqlite")
        c.check(db.path.is_file(), "Unknown save")
        print("Backup verified", db.backup(args.out))
    elif args.cmd == "recover":
        net.recover(args.backup, args.folder)
        print("Backup recovered. Send the replacement guest.key privately.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Stopped")
    except (OSError, ValueError, EOFError, sqlite3.Error) as exc:
        sys.exit(f"Could not complete — {exc}")
