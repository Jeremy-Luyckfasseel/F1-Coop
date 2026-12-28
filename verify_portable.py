"""Exercise the actual release in isolation. No installed game or personal save is needed."""

from pathlib import Path
import json
import socket
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from zipfile import ZipFile

from companion import compat
from companion.test_compat import fake_game
from companion.test_telemetry import packets

BASE = Path(__file__).resolve().parent
RELEASE = BASE / "dist" / "F1-Coop-0.1.0-win64.zip"


def main():
    with tempfile.TemporaryDirectory() as tmp:
        cwd = Path(tmp)
        app = cwd / "with spaces"
        with ZipFile(RELEASE) as f:
            assert not any(
                name.endswith((".key", ".sqlite", ".erp", ".bin"))
                for name in f.namelist()
            )
            f.extractall(app)
        program = app / "runtime" / "python.exe"
        base = [program, "-X", "utf8", "-m", "companion"]

        def run(*args, lines=""):
            proc = subprocess.run(
                [*base, *args],
                input=lines,
                capture_output=True,
                encoding="utf-8",
                cwd=cwd,
                timeout=30,
            )
            assert not proc.returncode, proc.stderr
            assert "Action incomplete" not in proc.stdout, proc.stdout
            return proc.stdout

        def weekend(reopen):
            proc = subprocess.Popen(
                [*base, "host", "career", "--port", "0"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                cwd=cwd,
                encoding="utf-8",
            )
            try:
                line = proc.stdout.readline()
                assert "Host listening" in line, line
                port = line.split()[4]

                def host(lines):
                    return run(
                        "play", "career", "--port", port, lines=lines + "\nquit\n"
                    )

                def guest(lines):
                    return run(
                        "join",
                        "127.0.0.1",
                        "career/guest.key",
                        "--port",
                        port,
                        lines=lines + "\nquit\n",
                    )

                if not reopen:
                    assert "Kvyat" in host("grid")
                    assert "guest" in guest("source")
                    assert (
                        next(cwd.glob("source-*.zip")).read_bytes()
                        == (app / "corresponding-source.zip").read_bytes()
                    )
                    for session in ("qualifying", "race"):
                        assert session in host("ready")
                        guest("ready\nsimulate")
                        host("simulate\nreview\napprove")
                        guest("review\napprove")
                else:
                    host("show")
                    guest("show")
                    a = host("show\nstandings\ndiagnostic")
                    b = guest("show\nstandings\ndiagnostic")
                    assert "Bahrain" in a and "Bahrain" in b
                    snapshots = list(cwd.glob("diagnostic-*.json"))
                    assert len(snapshots) == 2
                    left, right = [p.read_bytes() for p in snapshots]
                    assert left == right
                    assert json.loads(left)["events"] == 2
                    for key in ("host", "guest"):
                        assert (
                            cwd / "career" / (key + ".key")
                        ).read_bytes() not in left
                    assert all(
                        p not in left
                        for p in (b"127.0.0.1", b"Users", b"uid", b"career")
                    )
                    (BASE / "evidence").mkdir(exist_ok=True)
                    (BASE / "evidence" / "diagnostic-rehearsal.json").write_bytes(left)
            finally:
                proc.terminate()
                proc.wait(timeout=8)

        run("new", "career")
        weekend(False)
        run("backup", "career", "snapshot.sqlite")
        run("recover", "snapshot.sqlite", "recovered")
        weekend(True)
        print(
            "Passed isolated host, both consoles, source offer, rehearsal, backup and recovery, cold restart and matching Bahrain diagnostics."
        )
        # Distinct loopback ports stand in for the two local game installations.
        profile = fake_game(cwd)
        with (
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first,
            socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second,
        ):
            for sock in (first, second):
                sock.bind(("127.0.0.1", 0))
            targets = [sock.getsockname() for sock in (first, second)]
        for i, k in enumerate(("host", "guest")):
            report = compat.inspect_pc(profile, 2026)
            report["telemetry_port"] = targets[i][1]
            (cwd / f"{k}.json").write_text(json.dumps(report), encoding="utf-8")
        run("new", "telemetry", "--year", "2026", "--mode", "stock")
        proc = subprocess.Popen(
            [*base, "host", "telemetry", "--port", "0"],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            cwd=cwd,
            encoding="utf-8",
        )
        try:
            line = proc.stdout.readline()
            assert "Host listening" in line, line
            port = line.split()[4]

            def console(i, cmd):
                args = (
                    ("play", "telemetry")
                    if i == 0
                    else ("join", "127.0.0.1", "telemetry/guest.key")
                )
                return run(*args, "--port", port, lines=cmd + "\nquit\n")

            console(0, "check host.json")
            console(1, "check guest.json")
            for j, session in enumerate(("qualifying", "race")):
                console(0, "ready")
                console(1, "ready")
                with (
                    ThreadPoolExecutor(max_workers=2) as pool,
                    socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
                ):
                    captures = [pool.submit(console, i, "capture") for i in (0, 1)]
                    for i, future in enumerate(captures):
                        data = packets(
                            2026,
                            session=session,
                            guest=bool(i),
                            uid=1000 + 100 * j + i,
                            native=2026,
                        )
                        # Send the final classification late. The receiver must wait.
                        deadline = time.monotonic() + 15
                        n = 0
                        while not future.done() and time.monotonic() < deadline:
                            for kind in (1, 4, 2) if n < 12 else (1, 4, 2, 8):
                                sender.sendto(data[kind], targets[i])
                            time.sleep(0.03)
                            n += 1
                        assert "Saved pending-" in future.result(timeout=5)
                assert "Matching reports" in console(0, "review\napprove")
                console(1, "review\napprove")
            assert len(list(cwd.glob("pending-*.json"))) == 4
            for i in (0, 1):
                final = console(i, "standings\nhistory 2")
                assert (
                    "R2 " in final and "10 pts" in final and "SECRET" not in final
                ), final
            print(
                "Passed four synthetic UDP captures on the packaged consoles, dual approvals and Williams 10 points at round 2."
            )
        finally:
            proc.terminate()
            proc.wait(timeout=8)


if __name__ == "__main__":
    main()
