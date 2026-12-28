"""End-to-end offline rehearsal through two clients, TLS and the actual save journal."""

from contextlib import contextmanager, closing
import json
import multiprocessing as mp
from pathlib import Path
import tempfile
import time

from . import career as c, network as net, seasons
from .store import Store


def _worker(pipe, who, address, key):
    snap = None
    with pipe, net.connection(address, who, key) as send:
        while True:
            op, p = pipe.recv()
            if op == "stop":
                return
            try:
                if op == "simulate":
                    op, p = "report", c.simulate(snap["state"], who)
                result = send(op, snap, p)
                if op == "history":
                    previous = ""
                    for event in reversed(result):
                        c.check(event["parent"] == previous, "Broken history chain")
                        previous = c.digest(event)
                    c.check(
                        previous == snap["state"]["history"]
                        and len(result) == snap["state"]["events"],
                        "History diverged",
                    )
                    reply = ("ok", previous)
                else:
                    snap = result
                    reply = ("ok", snap if op == "show" else snap["checksum"])
            except (OSError, ValueError, EOFError) as exc:
                reply = ("error", str(exc))
            try:
                pipe.send(reply)
            except (OSError, EOFError):
                return


def _host(pipe, directory):
    store = Store(directory / "career.sqlite")
    keys = {k: net.read_key(directory / (k + ".key")) for k in c.PLAYERS}
    with (
        closing(store.connect()) as keep,
        net.Server(("127.0.0.1", 0), store, keys) as server,
    ):
        store.reopen()
        keep.execute("SELECT COUNT(*) FROM versions").fetchone()
        pipe.send(server.server_address)
        server.serve_forever()


class Pair:
    def __init__(self, directory):
        self.directory = directory
        self.workers = {}
        self.processes = []
        self.ctx = mp.get_context("spawn")
        self.reads = 0

    def spawn(self, fn, *args):
        local, remote = self.ctx.Pipe()
        proc = self.ctx.Process(target=fn, args=(remote, *args))
        proc.start()
        self.processes.append(proc)
        remote.close()
        return local

    def start(self):
        startup = self.spawn(_host, self.directory)
        c.check(startup.poll(30), "Host startup timed out")
        self.address = startup.recv()
        startup.close()
        for who in c.PLAYERS:
            key = net.read_key(self.directory / (who + ".key"))
            self.workers[who] = self.spawn(_worker, who, self.address, key)
        self.sync()

    def stop(self):
        for pipe in self.workers.values():
            if not pipe.closed:
                try:
                    pipe.send(("stop", {}))
                except OSError:
                    pass
                pipe.close()
        for p in reversed(self.processes):
            if p is not self.processes[0]:
                p.join(3)
            if p.is_alive():
                p.terminate()
            p.join(5)
            p.close()
        self.workers.clear()
        self.processes.clear()

    def receive(self, k):
        pipe = self.workers[k]
        c.check(pipe.poll(40), f"{k} timed out")
        kind, data = pipe.recv()
        if kind == "error":
            raise ValueError(data or "Connection closed")
        return data

    def sync(self, expected=None):
        for pipe in self.workers.values():
            pipe.send(("show", {}))
        a, b = [self.receive(k) for k in c.PLAYERS]
        c.check(
            a == b and (expected is None or expected == a["checksum"]),
            "Client state mismatch",
        )
        self.snap = a
        self.reads += 2
        return a["state"]

    def action(self, k, op, **kwargs):
        self.workers[k].send((op, kwargs))
        return self.sync(self.receive(k))

    def both(self, op, **kwargs):
        for k in c.PLAYERS:
            s = self.action(k, op, **kwargs)
        return s

    def verify_history(self):
        for pipe in self.workers.values():
            pipe.send(("history", {"limit": 1000}))
        for k in c.PLAYERS:
            c.check(
                self.receive(k) == self.snap["state"]["history"], "History mismatch"
            )


@contextmanager
def pair(directory):
    p = Pair(directory)
    try:
        p.start()
        yield p
    finally:
        p.stop()


def main():
    start = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "players"
        net.initialize(folder, c.new())
        with pair(folder) as p:
            s = p.both("join")
            expected = 0
            stats = []
            for year in seasons.YEARS:
                c.check(year == s["year"] and not s["results"], "Season reset")
                grid = c.grid(s)
                c.check(len(grid) == (22 if year in (2016, 2026) else 20), "Grid size")
                if year == 2026:
                    c.check(
                        {"cadillac", "hinwil"} <= s["development"].keys(),
                        "Missing 2026 team",
                    )
                s = p.action("host", "upgrade", part="engine")
                count = 0
                for rd in seasons.season(year)["rounds"]:
                    c.check(s["round"] == rd["round"], "Wrong round")
                    if year == 2016 and s["round"] in (1, 5):
                        g = c.grid(s)
                        c.check(
                            g["Max Verstappen"]["team"]
                            == ("faenza" if s["round"] == 1 else "red_bull"),
                            "Spain swap",
                        )
                    for session in seasons.sessions(year, rd["round"]):
                        c.check(c.context(s)["session"] == session, "Wrong session")
                        p.both("ready")
                        p.both("simulate")
                        s = p.both("approve")
                        expected += 1
                        count += 1
                        c.check(
                            not s["hold"] and s["events"] == expected,
                            "Uncounted result",
                        )
                p.verify_history()
                stats.append(
                    dict(
                        year=year,
                        rounds=s["round"],
                        entries=len(grid),
                        sessions=count,
                        version=p.snap["version"],
                        history_verified=True,
                    )
                )
                print(json.dumps(stats[-1]), flush=True)
                if year < 2026:
                    c.check(s["phase"] == "contracts", "Missing contract window")
                    p.action("host", "sign", team="williams", seat=1)
                    s = p.action(
                        "guest",
                        "sign",
                        team="ferrari" if year % 2 == 0 else "williams",
                        seat=2,
                    )
            c.check(
                s["phase"] == "finished" and len(s["years"]) == 11,
                "Career not finished",
            )
            c.check(
                s["records"]["host"]["starts"] == sum(x["rounds"] for x in stats),
                "Lost starts",
            )
            before = p.snap["state"]
            p.stop()
            p.start()
            c.check(dict(before, joined=[]) == p.snap["state"], "Reopen failed")
            p.verify_history()
            print(
                json.dumps(
                    dict(
                        simulation_only=True,
                        seasons=len(stats),
                        rounds=sum(x["rounds"] for x in stats),
                        sessions=expected,
                        client_snapshot_reloads=p.reads,
                        elapsed_seconds=round(time.monotonic() - start, 1),
                        finished=True,
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
