"""Look for bugs by playing at random, for a computer at GitHub.

    python tools/soak.py rules <number> <seconds>   whole careers, every rule checked after each click
    python tools/soak.py full <number>              one career 2016-2026 with real saves and backups
    python tools/soak.py pair <number> <seconds>    two copies of the app, with crashes and lost connections
    python tools/soak.py robot <number> <seconds> <folder>   a robot clicks everything in two real windows

The number decides what is random, so a problem can be played again.
"""

import collections
from http.client import HTTPConnection, HTTPException
import json
import os
from pathlib import Path
import random
import re
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import traceback
from urllib.request import Request, urlopen
import zlib

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from coop import career, seasons, store, view  # noqa: E402
from coop.career import PLAYERS, Refused  # noqa: E402
from tests import helpers  # noqa: E402

RACE = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
SPRINTS = {2021: (3, 2, 1)}


def expect(ok, why):
    if not ok:
        raise AssertionError(why)


# ---------------------------------------------------------------- what must always be true


def points(year, kind, row, rows):
    """The points of a finished session, written down again on purpose."""
    if row["status"] != "finished" or kind.endswith("qualifying"):
        return 0
    table = SPRINTS.get(year, (8, 7, 6, 5, 4, 3, 2, 1)) if kind == "sprint" else RACE
    got = table[row["position"] - 1] if row["position"] <= len(table) else 0
    timed = [r for r in rows if r["best_ms"] and r["status"] not in ("dsq", "dns")]
    if kind == "race" and 2019 <= year <= 2024 and row["position"] <= 10 and timed:
        got += min(timed, key=lambda r: (r["best_ms"], r["position"]))["driver"] == row["driver"]
    return got


def check_books(s, events):
    """Standings, team points and records follow from the sessions that counted, once each."""
    years = collections.defaultdict(collections.Counter)
    teams = collections.defaultdict(collections.Counter)
    wins, starts, seen = collections.Counter(), collections.Counter(), set()
    for e in events:
        ctx = e["context"]
        moment = (ctx["year"], ctx["round"], ctx["session"])
        expect(moment not in seen, f"{moment} counted twice")
        seen.add(moment)
        for row in e["rows"]:
            got = points(ctx["year"], ctx["session"], row, e["rows"])
            expect(got == row["points"], f"{moment}: {row} should be {got} points")
            years[ctx["year"]][row["driver"]] += got
            teams[ctx["year"]][seasons.constructor_key(ctx["year"], ctx["round"], row["team"])] += got
            if ctx["session"] == "race":
                wins[row["driver"]] += row["status"] == "finished" and row["position"] == 1
                starts[row["driver"]] += row["status"] != "dns"
    tables = {y["year"]: (dict(y["drivers"]), dict(y["teams"])) for y in s["years"]}
    if s["phase"] == "weekend":
        tables[s["year"]] = tuple({k: v["points"] for k, v in s[t].items()} for t in ("results", "teams"))
    for year, (drivers, constructors) in tables.items():
        if year == 2018:  # Force India's first points left the table when the team changed hands
            teams[year].pop("sahara_force_india", 0), constructors.pop("sahara_force_india", 0)
        expect({k: v for k, v in years[year].items() if v} == {k: v for k, v in drivers.items() if v}, f"{year}: wrong driver points")
        expect({k: v for k, v in teams[year].items() if v} == {k: v for k, v in constructors.items() if v}, f"{year}: wrong team points")
    for driver, record in s["records"].items():
        expect((record["wins"], record["starts"]) == (wins[driver], starts[driver]), f"wrong record for {driver}")


def words(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            yield from words(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from words(v, f"{path}[{i}]")
    elif isinstance(value, str):
        yield path, value


def check_state(s):
    year = s["year"]
    expect(s["options"]["first"] <= year <= s["options"]["last"], "a year outside the career")
    a, b = (s["seats"][w] for w in PLAYERS)
    expect(a != b, "both players in one seat")
    lineup = seasons.lineup(year, s["round"])
    expect(a[0] in lineup and b[0] in lineup, "a team that doesn't exist this year")
    people = {p for pair in lineup.values() for p in pair}
    cars = career.grid(s)
    expect(len(cars) == sum(len(p) for p in lineup.values()) and set(cars) - set(PLAYERS) <= people, "wrong grid")
    for w in PLAYERS:
        me = s["driver"][w]
        expect(me["money"] >= 0 and 0 <= me["acclaim"] <= 100, f"money or reputation of {w}: {me}")
    for team, dev in s["dev"].items():
        expect(dev["points"] >= 0 and len(dev["queue"]) <= 3, f"{team}: {dev}")
        expect(all(0 <= n <= career.MAX_LEVEL for n in dev["parts"].values()), f"{team}: {dev}")
        expect(all(j["due"] > s["round"] for j in dev["queue"]) or s["phase"] != "weekend", f"{team}: late upgrade")
    for w in PLAYERS:
        v = view.build(s, w)
        json.dumps(v, allow_nan=False)
        for path, text in words(v):
            expect("None" not in text and "{" not in text, f"odd text at {path}: {text!r}")
        m = v["market"]
        if s["phase"] == "winter" and not m["ready"][w]:
            fine = [c for c in m["choices"] if c["seats"] and c["buyout"] <= s["driver"][w]["money"]]
            expect(fine, f"{w} can't sign anywhere for {year + 1}")


# ---------------------------------------------------------------- playing


def made_up(s, r, skill):
    """A believable result. Skill says how many places a player gains on the team's goal."""
    cars = career.grid(s)
    order = career.ranking(s)
    at = {d: 2 * order.index(c["team"]) + r.gauss(0, 4) - skill.get(d, 0) for d, c in cars.items()}
    out = {d: r.choice(["dnf", "dnf", "dnf", "dsq", "dns", "nc", "retired"]) for d in cars if r.random() < 0.07}
    if r.random() < 0.01:
        out = dict.fromkeys(cars, "dnf")
    rows = []
    for i, d in enumerate(sorted(cars, key=lambda d: (d in out, at[d])), 1):
        status = out.get(d, "finished")
        rows.append(dict(driver=d, position=i, status=status, laps=0 if status == "dns" else 50, penalty_s=r.choice([0, 0, 0, 5, 10]),
                         best_ms=0 if status == "dns" else r.randrange(80_000, 90_000), time_ms=5_000_000 + i if status == "finished" else 0))
    return rows


class Player:
    """Plays a career through its save file, as the two apps do."""

    def __init__(self, r, folder, **options):
        self.r = r
        self.skill = {w: r.choice([-9, -4, 0, 0, 4, 12]) for w in PLAYERS}
        self.busy = r.choice([0.05, 0.3, 0.6])
        self.store = store.Store(folder / "career.sqlite")
        self.store.create(career.new(**options))
        self.snap = self.store.read()
        self.did = collections.Counter()

    def do(self, who, op, **p):
        """True when it was allowed."""
        before = self.snap
        try:
            self.snap = self.store.write(who, before["state"]["career"], before["version"], op, p)
        except Refused as exc:
            self.did[f"no: {op}"] += 1
            self.why = str(exc)
            expect(self.store.read()["checksum"] == before["checksum"], f"{op} was refused but changed something")
            return False
        self.did[op] += 1
        s = self.snap["state"]
        expect(s["attempt"] >= before["state"]["attempt"], "an attempt came back")
        check_state(s)
        return True

    def both(self, op, **p):
        first, second = self.r.sample(PLAYERS, 2)
        return self.do(first, op, **p) and self.do(second, op, **p)

    def session(self):
        s, r = self.snap["state"], self.r
        count, dice = s["events"], r.random()
        if dice < 0.45:
            self.both("simulate")
        elif dice < 0.47 and s["index"] == 0:
            self.both("skip")
        else:
            rows = made_up(s, r, self.skill)
            mine = helpers.report(s, rows, uid=f"x{r.getrandbits(60)}")
            theirs = helpers.report(s, [dict(x, best_ms=x["best_ms"]) for x in rows], uid=f"y{r.getrandbits(60)}")
            expect(self.do("host", "report", **mine), self.why if hasattr(self, "why") else "")
            if dice < 0.55:  # the friend's PC saw something else
                other = helpers.report(s, made_up(s, r, self.skill), uid=f"z{r.getrandbits(60)}")
                self.do("guest", "report", **other)
                if self.snap["state"]["events"] == count:
                    self.do("guest", "accept", uid=mine["uid"])
            else:
                self.do("guest", "report", **theirs)
        s = self.snap["state"]
        expect(s["events"] == count + 1, f"{s['events'] - count} sessions counted instead of 1")

    def something(self):
        """A random click by a random player, sensible or not."""
        s, r, who = self.snap["state"], self.r, self.r.choice(PLAYERS)
        teams = list(seasons.lineup(min(s["year"] + 1, 2026), 1))
        offers = list(s["offers"].get(who, {})) or teams
        op = r.choices(
            ["upgrade", "seat", "negotiate", "sign", "undo", "restart", "substitute", "cancel", "decline", "rename", "ai", "cars", "restore", "begin", "again"],
            [12, 3, 5, 3, 1, 1, 1, 1, 1, 1, 1, 1, 0.2, 1, 1],
        )[0]
        if op == "upgrade":
            self.do(who, op, dept=r.choice([*career.DEPARTMENTS, "wings"]))
        elif op == "seat":
            self.do(who, op, team=r.choice(list(seasons.lineup(s["year"], s["round"]))), slot=r.choice([0, 1, 2]))
        elif op == "negotiate":
            team = r.choice(offers)
            offer = s["offers"].get(who, {}).get(team, dict(salary=5))
            self.do(who, op, team=team, salary=round(offer["salary"] * r.uniform(0.9, 1.6), 1))
        elif op == "sign":
            self.do(who, op, team=r.choice(offers), slot=r.choice([0, 1]), years=r.choice([1, 2, 3, 4]))
        elif op == "undo":
            back, before = s["before"], s
            if self.both(op) and back and not self.snap["state"]["votes"]:
                old, now = self.store.read(back)["state"], self.snap["state"]
                for key in ("results", "teams", "dev", "driver", "deals", "next", "round", "index", "year", "years", "records", "seats"):
                    expect(old[key] == now[key], f"taking back {before['events']} left another {key}")
        elif op == "restart":
            count = s["restarts"]
            if self.both(op, how=r.choice(["game", "lobby"])):
                expect(self.snap["state"]["restarts"] == count + 1, "the restart didn't happen once")
        elif op == "substitute":
            self.both(op, track=r.choice([None, 3, 7, 32, -1, 999]))
        elif op == "rename":
            self.do(who, op, name=r.choice(["Ann", "Ben", "Zoë 🏎", "x" * 24, "x" * 25, " ", "<b>Max</b>"]))
        elif op == "ai":
            self.do(who, op, level=r.choice([0, 55, 88, 110, 111]))
        elif op == "cars":
            self.do(who, op, cars=r.choice(["game", "swofty", "other"]))
        elif op == "restore":
            self.do(who, op, version=r.randrange(max(1, self.snap["version"] - 40), self.snap["version"] + 2))
        elif op == "begin":
            self.do(who, op)
        elif op == "again" and s["latest"]:  # a result that arrives late
            self.do(who, "simulate")
        else:
            self.do(who, op)

    def winter(self):
        r = self.r
        for who in r.sample(PLAYERS, 2):
            for _ in range(60):
                s = self.snap["state"]
                m = view.build(s, who)["market"]
                if s["phase"] != "winter" or (m["ready"][who] and r.random() < 0.5) or who in s["next"]:
                    break
                fine = [c for c in m["choices"] if c["seats"] and c["buyout"] <= s["driver"][who]["money"]]
                if not fine:
                    break
                c = r.choice(fine)
                expect(self.do(who, "sign", team=c["team"], slot=r.choice(c["seats"])["slot"], years=r.choice([1, 2, 3])),
                       f"the window offers {c} but signing says: {getattr(self, 'why', '')}")
        if self.snap["state"]["phase"] == "winter":
            year = self.snap["state"]["year"]
            self.both("begin")
            s = self.snap["state"]
            expect(s["year"] == year + 1, f"{year + 1} doesn't start: {getattr(self, 'why', '')}")

    def play(self, stop=lambda s: False):
        while (s := self.snap["state"])["phase"] != "finished" and not stop(s):
            while self.r.random() < self.busy:
                self.something()
            phase = self.snap["state"]["phase"]
            if phase == "weekend":
                self.session()
            elif phase == "winter":
                self.winter()
        return self


def options(r):
    first = r.choice([2016, 2016, 2018, 2020, 2021, 2023, 2024, 2025, 2026])
    return dict(host="Ann", guest="Ben", first=first, last=min(2026, first + r.choice([0, 1, 2, 3, 10])), contracts=r.choice(["real", "real", "free"]))


def rules(number, seconds):
    r, end, did = random.Random(number), time.monotonic() + seconds, collections.Counter()
    connect = store.Store.connect

    def quick(self):
        db = connect(self)
        db.execute("PRAGMA synchronous=OFF")
        return db

    store.Store.connect, store.Store.autobackup = quick, lambda self: None
    careers = sessions = 0
    while time.monotonic() < end:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            chosen = options(r)
            player = Player(r, Path(folder), **chosen)
            try:
                player.play(lambda s: time.monotonic() > end)
                check_books(player.snap["state"], player.store.history())
            except Exception:
                s = player.snap["state"]
                print(f"PROBLEM with {number}, career {careers}: {chosen}, {s['year']} round {s['round']} {s['phase']}")
                raise
            careers, sessions = careers + 1, sessions + player.snap["state"]["events"]
            did += player.did
    print(f"{careers} careers, {sessions} sessions, no problems:", dict(did.most_common()))


def full(number):
    """How a long career behaves with everything on: size of the save, time per click."""
    r, timed = random.Random(number), {}

    def watch(where, name):
        job = getattr(where, name)

        def run(*args, **options):
            begin = time.monotonic()
            try:
                return job(*args, **options)
            finally:
                n, total = timed.get(name, (0, 0))
                timed[name] = (n + 1, total + time.monotonic() - begin)

        setattr(where, name, run)

    watch(store.Store, "autobackup"), watch(store.Store, "write"), watch(store.Store, "read"), watch(view, "build")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        begin = time.monotonic()
        player = Player(r, Path(folder), first=2016, last=2026)
        player.busy = 0.75
        copy, sent = store.Store(Path(folder) / "friend.sqlite"), 0
        copy.blank()
        for year in range(2016, 2027):
            t, version = time.monotonic(), player.snap["version"]
            player.play(lambda s: s["year"] > year)
            spent = time.monotonic() - t
            print(f"{year}: {spent:.0f} s, {1000 * spent / (player.snap['version'] - version):.0f} ms a save, "
                  f"file {player.store.path.stat().st_size / 1e6:.1f} MB", flush=True)
            t, pieces, done = time.monotonic(), 0, False
            while not done:
                piece = player.store.news(**copy.end())
                sent, pieces, done = sent + len(json.dumps(piece)), pieces + 1, copy.add(piece)
            copy.verify()
            expect(copy.end() == player.store.end(), "the friend's copy stays behind")
            print(f"  friend's copy: {pieces} pieces in {time.monotonic() - t:.1f} s, {sent / 1e6:.1f} MB sent so far", flush=True)
        print({k: f"{n} times, {1000 * s / n:.0f} ms" for k, (n, s) in timed.items()}, flush=True)
        took = time.monotonic() - begin
        s, save = player.snap["state"], player.store
        piece = json.dumps(save.news(**(copy.end() | dict(version=player.snap["version"] - 4, checksum=save.read(player.snap["version"] - 4)["checksum"]))))
        print(f"after one session the friend's copy needs {len(piece) / 1000:.0f} kB")
        t = time.monotonic()
        for level in range(5):
            player.do("host", "ai", level=level)
        click = (time.monotonic() - t) / 5
        t = time.monotonic()
        copy = save.backup(Path(folder) / "copy.sqlite")
        with sqlite3.connect(copy) as db:
            tables = {name: db.execute(f"SELECT COUNT(*), SUM(LENGTH(body)) / 1000 FROM {name}").fetchone() for name in ("versions", "events")}
        print(f"{s['events']} sessions and {player.snap['version']} saves in {took:.0f} s; save {save.path.stat().st_size / 1e6:.1f} MB, "
              f"copy {copy.stat().st_size / 1e6:.1f} MB in {time.monotonic() - t:.2f} s, {len(zlib.compress(copy.read_bytes(), 6)) / 1e6:.1f} MB packed; "
              f"a click {click:.2f} s; what is in it:", tables)
        check_books(s, save.history())
        save.verify()


# ---------------------------------------------------------------- two real apps


class Side:
    """One player's app in its own process. It can crash and start again."""

    def __init__(self, who, folder, broker, port, relay=0, **env):
        self.env = env  # COOP_TEST_VERSION, COOP_TEST_STEAM and SWOFTY_DATA_DIR make this PC another one
        self.who, self.home, self.broker, self.port, self.relay = who, folder / who, broker, port, relay
        self.home.mkdir()
        self.telemetry = port + 1
        (self.home / "settings.json").write_text(json.dumps(dict(port=port + 2, telemetry_port=self.telemetry, telemetry_auto=False)), "utf-8")
        self.url = f"http://127.0.0.1:{port}/"
        self.start()

    def start(self):
        self.run = subprocess.Popen([sys.executable, "-X", "utf8", __file__, "app", str(self.home), str(self.port), str(self.broker), str(self.relay)],
                                    env=os.environ | self.env)
        end = time.monotonic() + 30
        while True:
            try:
                page = urlopen(self.url, timeout=5).read().decode()
                self.token = re.search(r'name="coop" content="([\w-]+)"', page)[1]
                return
            except OSError:
                expect(time.monotonic() < end, f"{self.who}'s app doesn't start")
                time.sleep(0.1)

    def kill(self):
        self.run.kill()
        self.run.wait()

    def ask(self, path, data=None):
        with urlopen(Request(self.url + path, data and json.dumps(data).encode(), {"X-Coop": self.token}), timeout=90) as reply:
            return json.loads(reply.read())

    def do(self, op, **p):
        """What went wrong, or an empty text."""
        said = self.ask("api/do", dict(op=op, payload=p)).get("error", "")
        expect("errors.log" not in said, f"{self.who} {op}: {said}{self.log()}")
        return said

    def view(self):
        v = self.ask("api/state")
        expect("failed" not in v, f"{self.who}'s window failed{self.log()}")
        return v

    @property
    def state(self):
        c = self.view()["career"]
        return c and c["state"]

    def log(self):
        file = self.home / "errors.log"
        return "\n" + file.read_text("utf-8")[-6000:] if file.is_file() else ""

    def save(self):
        item = json.loads((self.home / "settings.json").read_text("utf-8"))["careers"][0]
        return store.Store(Path(item["folder"]) / "career.sqlite")


def app(home, port, broker, relay):
    """The real program, without a desktop, a game or the internet."""
    from coop import __main__ as main, app as app_module, meet, network, pc

    home = Path(home)
    if version := os.environ.get("COOP_TEST_VERSION"):
        network.VERSION = app_module.VERSION = main.VERSION = version
    if steam := os.environ.get("COOP_TEST_STEAM"):
        pc.steam_folder, pc.game_running = lambda: Path(steam), lambda names=(): False
        app_module.LOOK_AGAIN = 1
    app_module.JUST_COUNTED = 0  # here two races can follow each other within seconds
    meet.NTFY, meet.STUN, meet.MQTT, meet.secure = None, (), ("127.0.0.1", int(broker)), lambda raw, host: raw
    if relay == "1":  # routers that never let the two through
        meet.Udp.punch = lambda *args: None
    pc.telemetry_file = lambda: home / "none.xml"
    pc.desktop = lambda: home
    pc.start_program = lambda target: None
    pc.close_game = lambda *a, **k: None
    pc.show_file = lambda path: None
    pc.addresses = lambda: ["127.0.0.1"]
    sys.argv = ["coop", "--no-window", "--port", port, "--home", str(home)]
    main.main()


def until(test, seconds, why):
    end = time.monotonic() + seconds
    while not (found := test()):
        expect(time.monotonic() < end, why() if callable(why) else why)
        time.sleep(0.1)
    return found


class Nothing:
    def addCleanup(self, *args):
        pass


class Pair:
    def __init__(self, r, folder, port=28700, ready=None, relay=0, **chosen):
        self.r, self.broker = r, helpers.Broker(Nothing())
        at = self.broker.server.getsockname()[1]
        self.host, self.guest = Side("host", folder, at, port, relay), Side("guest", folder, at, port + 10, relay)
        self.sides = (self.host, self.guest)
        try:
            self.begin(r, ready, chosen)
        except BaseException:
            self.stop()
            raise

    def begin(self, r, ready, chosen):
        expect(not self.host.do("new", host="Ann", **chosen), "no career")
        code = until(lambda: (self.host.view()["career"] or {}).get("invite"), 20, "no invite")
        if ready:  # skip a part of the career, straight in the save
            self.host.do("close")
            player = Player.__new__(Player)
            player.r, player.skill, player.busy, player.did = r, dict(host=3, guest=0), 0.3, collections.Counter()
            player.store = self.host.save()
            player.snap = player.store.read()
            player.play(ready)
            expect(not self.host.do("open", id=player.snap["state"]["career"]), "doesn't open")
        said = self.guest.do("join", code=code, name="Ben")
        expect(not said, f"joining: {said}")
        self.together()

    def together(self, seconds=75):
        """Both windows show the same career, and both players are online."""
        def test():
            a, b = (x.view()["career"] for x in self.sides)
            if not (a and b and a["state"] and b["state"] and a["connected"] and b["connected"] and all(a["online"].values()) and all(b["online"].values())):
                return None
            a, b = a["state"], b["state"]
            keys = ("events", "year", "round", "index", "phase", "votes", "seats", "teams", "garage", "news", "calendar", "players", "reports", "duel")
            tables = [[(d["id"], d["points"], d["place"]) for d in x["drivers"]] for x in (a, b)]
            return a if tables[0] == tables[1] and all(a[k] == b[k] for k in keys) else None
        return until(test, seconds, lambda: f"the two don't come together: {[{k: v for k, v in (x.view()['career'] or {}).items() if k in ('connected', 'error', 'online', 'way')} for x in self.sides]}")

    def drive(self, sides, order=None):
        s = self.host.save().read()["state"]
        order = order or self.r.sample(list(career.grid(s)), len(career.grid(s)))
        track = 7 if career.context(s)["track"] == career.ANY_TRACK else None  # they agreed on any circuit
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as out:
            for side in sides:
                for data in helpers.packets(s, side.who, order=order, uid=self.r.getrandbits(50), track=track):
                    out.sendto(data, ("127.0.0.1", side.telemetry))

    def logs(self):
        for side in self.sides:
            expect(not side.log(), f"{side.who}:{side.log()}")

    def stop(self):
        for side in self.sides:
            side.run.kill()


def insist(side, op, **p):
    """Click again when the line was just gone, like a player would."""
    at, end, again = side.view()["career"]["at"], time.monotonic() + 40, False
    while said := side.do(op, at=at, **p):
        if again and "moved on" in said:
            return  # the first click had arrived after all
        again = True
        expect("doesn't answer" in said or "Still connecting" in said, said)
        expect(time.monotonic() < end, said)
        time.sleep(1)


def settle(two, count):
    """Whatever is still open for this session, the players decide it together."""
    natural = time.monotonic() + 12  # what was driven may still be on its way
    for _ in range(40):
        s = two.together()
        if s["events"] > count:
            return s
        if time.monotonic() < natural:
            time.sleep(0.5)
            continue
        for side in two.sides:
            c = side.view()["career"]
            for g in c["held"]:
                side.do("drop_result", uid=g["uid"])
        theirs = s["reports"]
        if theirs["host"]:
            two.guest.do("accept", uid=theirs["host"]["uid"])
        elif theirs["guest"]:
            two.host.do("accept", uid=theirs["guest"]["uid"])
        else:
            two.host.do("simulate"), two.guest.do("simulate")
    raise AssertionError("the session never counts")


def pair(number, seconds):
    r, end, did = random.Random(number), time.monotonic() + seconds, collections.Counter()
    folder = Path(tempfile.mkdtemp())
    two = Pair(r, folder, relay=number % 2, first=2025, last=2026)
    try:
        s = two.together()
        while time.monotonic() < end and s["phase"] == "weekend":
            count, version = s["events"], two.host.save().read()["version"]
            what = r.choices(["drive", "simulate", "crash host", "crash guest", "line", "restart", "clicks", "close", "undo"], [6, 3, 2, 2, 3, 1, 4, 1, 1])[0]
            did[what] += 1
            if what == "drive":
                two.drive(two.sides)
                until(lambda: two.host.state["events"] > count, 40, lambda: f"a driven session doesn't count by itself: {[side.view()['career']['held'] for side in two.sides]}")
                s = two.together()
                expect(s["events"] == count + 1, "a session counted twice")
            elif what == "simulate":
                for side in two.sides:
                    insist(side, "simulate")
                s = two.together()
                expect(s["events"] == count + 1, "a simulated session didn't count once")
            elif what.startswith("crash"):
                side = two.host if what == "crash host" else two.guest
                order = r.random() < 0.6
                if order:
                    two.drive(two.sides)
                    time.sleep(r.uniform(0, 1.5))
                side.kill()
                time.sleep(r.uniform(0, 2))
                side.start()
                expect(two.host.save().verify().read()["version"] >= version, "a save got lost")
                s = settle(two, count) if order else two.together()
                expect(s["events"] == count + order, f"{s['events'] - count} sessions counted after a crash")
            elif what == "line":
                two.broker.hang_up()
                if r.random() < 0.5:
                    two.drive(two.sides)
                    s = settle(two, count)
                    expect(s["events"] == count + 1, "a session didn't count once after the line broke")
                else:
                    s = two.together()
            elif what == "restart":
                before = two.host.save().read()["state"]["restarts"]
                for side in two.sides:
                    insist(side, "restart", how="lobby")
                s = two.together()
                expect(two.host.save().read()["state"]["restarts"] == before + 1, "the restart didn't happen once")
            elif what == "clicks":
                for _ in range(8):
                    side = r.choice(two.sides)
                    op, p = r.choice([("upgrade", dict(dept=r.choice(list(career.DEPARTMENTS)))), ("rename", dict(name=r.choice(["Ann", "Ben", "Zoë"]))),
                                      ("ai", dict(level=r.randrange(111))), ("history", {}), ("versions", {}), ("cancel", {}), ("decline", {})])
                    side.do(op, **p)
                s = two.together()
            elif what == "close":
                side = r.choice(two.sides)
                side.do("close")
                expect(not (said := side.do("open", id=side.view()["careers"][0]["id"])), said)
                s = two.together()
            elif what == "undo" and count:
                for side in two.sides:
                    insist(side, "undo")
                s = two.together()
                expect(s["events"] == count - 1, "a session wasn't taken back once")
            two.logs()
        save = two.host.save().verify()
        check_books(save.read()["state"], save.history())
        copy = two.guest.home / "copies" / f"{save.read()['state']['career']}.sqlite"
        until(copy.is_file, 20, "the guest has no copy")
        store.Store(copy).verify()
        two.logs()
        print(f"{s['events']} sessions, no problems:", dict(did))
    except BaseException:
        print(f"PROBLEM with {number} after {dict(did)}", *(side.log() for side in two.sides))
        print("last sessions:", [(e["event"], e.get("source"), e["uids"]) for e in two.host.save().history(3)] if two.host.state["events"] else "none")
        raise
    finally:
        two.stop()


# ---------------------------------------------------------------- the robot

ROBOT = r"""
const [dice, pick, text] = arguments;
const root = [...document.querySelectorAll('dialog[open]')].pop() || document.body;
const never = /^(Quit|Start career|Join career|Remove|Host it here|Continue from here|Try my router|Keep it on top of the game|Go back|Close the small board)$/;
const rare = /^(Close career|Turn on|Back to the normal way|Leave out this weekend|Take it back|Restart|Go back to this|Start F1 25)/;
const all = [...root.querySelectorAll('button, summary, input, select')].filter((e) => !e.disabled && e.getClientRects().length
  && !never.test(e.textContent.trim()) && !(e.tagName === 'BUTTON' && rare.test(e.textContent.trim()) && dice > 0.12));
if (!all.length) return 'nothing';
const e = all[Math.floor(pick * all.length)], name = (e.textContent.trim() || e.id || e.getAttribute('aria-label') || e.type).slice(0, 40);
if (e.tagName === 'SELECT') { e.selectedIndex = Math.floor(dice * e.options.length); e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); return 'choose ' + (e.id || 'status'); }
if (e.tagName === 'INPUT' && !['checkbox', 'radio'].includes(e.type)) { e.focus(); e.value = text; e.dispatchEvent(new Event('input', { bubbles: true })); e.dispatchEvent(new Event('change', { bubbles: true })); return 'type in ' + (e.id || 'position'); }
e.click();
return name;
"""
LOOK = r"""
const shown = document.body.innerText, odd = shown.match(/.{0,60}(\bundefined\b|\bNaN\b|\[object|\bnull\b|\bInfinity\b).{0,40}/);
const wide = document.documentElement.scrollWidth > innerWidth + 1;
return { odd: odd && odd[0], trouble: (shown.match(/.{0,80}(errors\.log|Malformed|has a problem).{0,80}/) || [null])[0], wide, page: (document.querySelector('[aria-current=page]') || {}).textContent || 'start',
  empty: !document.getElementById('page').innerText.trim() };
"""
SCENES = [
    dict(first=2018, last=2019),
    dict(first=2025, last=2026, ready=lambda s: s["round"] >= 23),
    dict(first=2024, last=2026, ready=lambda s: s["phase"] == "winter"),
    dict(first=2026, last=2026, ready=lambda s: s["round"] >= 21),
    dict(first=2016, last=2018, contracts="free", ready=lambda s: s["round"] >= 14),
    dict(first=2021, last=2022, ready=lambda s: s["round"] >= 9),
]


class Edge:
    def __init__(self, port):
        self.line = HTTPConnection("127.0.0.1", port, timeout=60)  # one line for everything, or Windows runs out of ports
        driver = Path(os.environ["EDGEWEBDRIVER"]) / "msedgedriver.exe"
        self.run = subprocess.Popen([driver, f"--port={port}"], stdout=subprocess.DEVNULL)
        until(lambda: self.alive(), 20, "Edge doesn't start")
        self.windows = []

    def alive(self):
        try:
            return self.send("GET", "/status")["ready"]
        except (OSError, HTTPException):
            return False

    def send(self, how, path, data=None):
        try:
            self.line.request(how, path, json.dumps(data or {}) if how == "POST" else None, {"Content-Type": "application/json"})
            reply = self.line.getresponse()
            said = reply.read()
        except (OSError, HTTPException):
            self.line.close()
            raise
        expect(reply.status == 200, said.decode()[:1500])
        return json.loads(said)["value"]

    def open(self, url, size="1280,1000"):
        made = self.send("POST", "/session", dict(capabilities=dict(alwaysMatch={
            "browserName": "MicrosoftEdge", "ms:loggingPrefs": {"browser": "ALL"},
            "ms:edgeOptions": {"args": ["--headless=new", f"--window-size={size}", "--no-first-run"]}})))
        window = f"/session/{made['sessionId']}"
        self.send("POST", window + "/url", dict(url=url))
        return window

    def js(self, window, code, *args):
        return self.send("POST", window + "/execute/sync", dict(script=code, args=args))

    def errors(self, window):
        return [x["message"] for x in self.send("POST", window + "/se/log", dict(type="browser")) if x["level"] == "SEVERE"]

    def picture(self, window, file):
        import base64

        file.write_bytes(base64.b64decode(self.send("GET", window + "/screenshot")))


def basics(edge, two, windows, odd):
    """Things a random click rarely shows."""
    host, window = two.host, windows[two.host]
    page = "document.querySelectorAll('#tabs button')[{}].click();"
    press = "const b = [...document.querySelectorAll('button')].filter((b) => b.textContent.trim() === {!r}).pop(); if (!b) return 'no button'; b.focus(); b.click();"

    def wrong(test, what):
        if not test:
            odd[f"basics: {what}"] = ""

    edge.js(window, page.format(5) + press.format("Show saves"))
    time.sleep(1)
    wrong(edge.js(window, "return !!ui.saves"), "the saves don't show")
    host.do("close")
    host.do("open", id=host.view()["careers"][0]["id"])
    two.together()
    time.sleep(1)
    wrong(edge.js(window, "return !!S && ui.saves === null"), "another career's saves stay in the list")
    if two.host.state["phase"] != "weekend":
        return
    edge.js(window, page.format(0) + press.format("Restart from the lobby"))  # the keyboard stays where it was
    time.sleep(1)
    wrong(edge.js(window, "return document.activeElement.textContent") == "Restart from the lobby", "the keyboard loses its place")
    host.do("cancel")
    time.sleep(0.5)
    edge.js(window, press.format("Type in the result"))
    edge.js(window, "window.call_ = call; call = async () => { throw new Error('no answer') };" + press.format("Send result"))
    time.sleep(0.5)
    wrong(edge.js(window, "return !!document.querySelector('dialog[open]')"), "a typed result is lost when it can't be sent")
    top = "const t = document.querySelector('.toast').getBoundingClientRect(); return document.elementsFromPoint(t.x + 5, t.y + 5)[0].className + '|' + document.querySelector('#toasts').matches(':popover-open')"
    wrong("true" in edge.js(window, top), "messages lie under a dialog")
    edge.js(window, "call = window.call_;" + press.format("Send result"))
    time.sleep(1)
    wrong(not edge.js(window, "return !!document.querySelector('dialog[open]')"), "the dialog stays after the result was sent")
    wrong(two.host.state["reports"]["host"], "the typed result didn't arrive")


def robot(number, seconds, folder):
    r, out = random.Random(number), Path(folder)
    out.mkdir(exist_ok=True)
    scene = dict(SCENES[number % len(SCENES)])
    home = Path(tempfile.mkdtemp())
    two = Pair(r, home, **scene)
    edge = Edge(28790)
    did, odd = collections.Counter(), {}
    texts = ["", "0", "1", "5", "20.5", "-3", "999999", "Zoë", "steam", "C:\\nothing.exe", "abc"]
    try:
        windows = {side: edge.open(side.url, size) for side, size in zip(two.sides, ("1280,1000", "700,1000"))}
        time.sleep(2)
        for side, window in windows.items():
            for i, page in enumerate(("race", "car", "contracts", "standings", "season", "settings")):
                edge.js(window, f"document.querySelectorAll('#tabs button')[{i}].click()")
                edge.picture(window, out / f"{number}-{side.who}-{page}.png")
                look = edge.js(window, LOOK)
                if look["wide"]:
                    odd.setdefault(f"{side.who} {page}: wider than the window", 1)
        basics(edge, two, windows, odd)
        end, clicks = time.monotonic() + seconds, 0
        while time.monotonic() < end:
            clicks += 1
            time.sleep(0.02)
            for side, window in windows.items():
                done = edge.js(window, ROBOT, r.random(), r.random(), r.choice(texts))
                did[re.sub(r"[\d.]+", "#", done)] += 1
                look = edge.js(window, LOOK)
                for why in (look["odd"], look["trouble"], look["empty"] and "empty page"):
                    if why and why not in odd:
                        odd[why] = f"{side.who}, page {look['page']}, after {done!r}"
                        edge.picture(window, out / f"{number}-odd-{len(odd)}.png")
                for error in edge.errors(window):
                    if error not in odd:
                        odd[error] = f"{side.who}, page {look['page']}, after {done!r}"
            if clicks % 25 == 0:
                for side in two.sides:
                    v = side.view()
                    if v["career"] is None and v["careers"]:
                        said = side.do("open", id=v["careers"][0]["id"])
                        did[f"open again: {said or 'yes'}"] += 1
            now = two.host.save().read()["state"]
            if clicks % 40 == 0 and now["phase"] == "weekend" and career.context(now)["track"] is not None:
                two.drive(r.choice([two.sides, two.sides, two.sides[:1], two.sides[1:]]))
        for side, window in windows.items():
            edge.js(window, "for (const d of document.querySelectorAll('dialog')) d.close()")
            edge.picture(window, out / f"{number}-{side.who}-end.png")
            time.sleep(2)  # the last click may still be closing or opening the career
            if not side.view()["career"]:
                said = side.do("open", id=side.view()["careers"][0]["id"])
                expect(not said, f"{side.who} can't open the career again: {said}")
        s = two.together()
        save = two.host.save().verify()
        check_books(save.read()["state"], save.history())
        for side in two.sides:
            if side.log():
                odd[f"errors.log of {side.who}{side.log()}"] = ""
        print(f"{sum(did.values())} clicks, now {s['year']} round {s['round']} {s['phase']}, {s['events']} sessions\n", dict(did.most_common()))
        return bool(odd)
    finally:
        for what, where in odd.items():
            print("ODD:", what, "|", where)
        edge.run.kill()
        two.stop()


def main():
    what, *args = sys.argv[1:]
    if what == "app":
        return app(*args)
    if not os.environ.get("GITHUB_ACTIONS"):
        sys.exit("Only for a computer at GitHub")
    if what == "rules":
        return rules(int(args[0]), float(args[1]))
    if what == "full":
        return full(int(args[0]))
    if what == "pair":
        return pair(int(args[0]), float(args[1]))
    return robot(int(args[0]), float(args[1]), args[2])


if __name__ == "__main__":
    sys.exit(main())
