"""The save file: every change is a new version, finished sessions are an unbroken hash chain.

SQLite commits each action completely or not at all, so a crash or power cut leaves the last
finished action in place. After every session a second, checked copy goes to backups/.
"""

from contextlib import closing, suppress
from pathlib import Path
import base64
import json
import os
import re
import sqlite3
import zlib

from . import career, pc
from .career import check, digest, encode

KEEP_BACKUPS = 10
PIECE = 256 * 1024  # bytes of the save that go to the friend's copy at once
TABLES = """
    BEGIN IMMEDIATE;
    CREATE TABLE versions(n INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
        actor TEXT, action TEXT, hash TEXT, body BLOB);
    CREATE TABLE events(hash TEXT PRIMARY KEY, body BLOB);
    CREATE TABLE used(uid TEXT PRIMARY KEY);
"""
KEPT = re.compile(r"kept\d+-")  # backups from before the career went on from an older one


def backups(folder):
    """The automatic backups in a folder, newest save first."""

    def age(path):
        version = path.stem.rpartition("-v")[2]
        return int(version) if version.isdigit() else 0, path.name

    return sorted(Path(folder).glob("*.sqlite"), key=age, reverse=True)


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.backup_error = ""

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
        except sqlite3.Error:
            db.close()  # else Windows keeps a damaged file in use, and nothing can replace it
            raise
        return db

    def create(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        check(not self.path.exists(), "A career is already saved there")
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(TABLES)
            self._save(db, 1, "host", "create", state)
            db.commit()
        return self

    @staticmethod
    def _save(db, n, who, op, state):
        db.execute(
            "INSERT INTO versions(n,actor,action,hash,body) VALUES(?,?,?,?,?)",
            (n, who, op, digest(state), zlib.compress(encode(state), 1)),
        )

    @staticmethod
    def _decode(blob, expected):
        try:
            value = json.loads(zlib.decompress(blob))
        except (ValueError, zlib.error) as exc:
            raise career.Refused("The save is damaged. Restore a backup.") from exc
        check(digest(value) == expected, "The save is damaged. Restore a backup.")
        return value

    def _load(self, db, n=None):
        row = db.execute(
            "SELECT n,hash,body FROM versions WHERE n=COALESCE(?,(SELECT MAX(n) FROM versions))",
            (n,),
        ).fetchone()
        check(row is not None, "That version doesn't exist")
        state = self._decode(row[2], row[1])
        check(
            state.get("schema") == career.SCHEMA,
            "This save needs a different version of F1 Co-op",
        )
        return dict(version=row[0], state=state, checksum=row[1])

    def read(self, version=None):
        with closing(self.connect()) as db:
            return self._load(db, version)

    def versions(self, limit=60):
        """Recent saves, newest first, with where the career was at that point."""
        with closing(self.connect()) as db:
            rows = db.execute(
                "SELECT n,at,actor,action,body FROM versions ORDER BY n DESC LIMIT ?",
                (limit,),
            ).fetchall()
        out = []
        for n, at, actor, action, body in rows:
            s = json.loads(zlib.decompress(body))
            out.append(
                dict(
                    version=n,
                    at=at,
                    actor=actor,
                    action=action,
                    year=s["year"],
                    round=s["round"],
                    phase=s["phase"],
                    events=s["events"],
                )
            )
        return out

    def history(self, limit=1000):
        check(type(limit) is int and 1 <= limit <= 1000, "Invalid history size")
        with closing(self.connect()) as db:
            return self._events(db, self._load(db)["state"], limit)

    def _events(self, db, s, limit):
        head = s["history"]
        out = []
        for _ in range(min(s["events"], limit)):
            row = db.execute("SELECT body FROM events WHERE hash=?", (head,)).fetchone()
            check(row is not None, "The race history is damaged. Restore a backup.")
            event = self._decode(row[0], head)
            out.append(event)
            head = event["parent"]
        check(limit < s["events"] or not head, "The race history is damaged.")
        return out

    def verify(self):
        damaged = "The save is damaged. Restore a backup."
        try:
            with closing(self.connect()) as db:
                check(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), damaged)
            self.history(1000)
        except (sqlite3.DatabaseError, KeyError, TypeError) as exc:
            raise career.Refused(damaged) from exc
        return self

    def backup(self, destination):
        """Write a checked copy. It replaces destination only once it is complete."""
        dest = Path(destination)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_suffix(".part")
        part.unlink(missing_ok=True)
        try:
            with closing(self.connect()) as db, closing(sqlite3.connect(part)) as copy:
                db.backup(copy)
                copy.execute("PRAGMA journal_mode=DELETE")
            Store(part).verify()
            pc.patient(os.replace, part, dest)
        finally:
            part.unlink(missing_ok=True)  # a half copy on a full disk
        return dest

    # The friend's copy grows along: versions and events are only ever added, so it asks for
    # what comes after its own last ones.

    def blank(self):
        """The start of a copy."""
        with closing(self.connect()) as db:
            db.executescript(TABLES)
            db.commit()

    def end(self):
        """How far a copy is."""
        with closing(self.connect()) as db:
            row = db.execute("SELECT n,hash FROM versions ORDER BY n DESC LIMIT 1").fetchone()
            event = db.execute("SELECT COALESCE(MAX(rowid),0) FROM events").fetchone()[0]
        return dict(version=row[0] if row else 0, checksum=row[1] if row else "", event=event)

    @staticmethod
    def _print(db, used):
        """Equal in two saves only when they hold the same."""
        return digest(
            [
                db.execute("SELECT n,hash FROM versions ORDER BY n").fetchall(),
                db.execute("SELECT rowid,hash FROM events ORDER BY rowid").fetchall(),
                used,
            ]
        )

    def news(self, version, checksum, event):
        """The next piece for a copy that ends there. The last piece has the fingerprint."""
        check(type(version) is int and type(event) is int, "Malformed request")
        with closing(self.connect()) as db:
            db.execute("BEGIN")  # everything below looks at the same moment
            row = db.execute("SELECT hash FROM versions WHERE n=?", (version,)).fetchone()
            if version and (row is None or row[0] != checksum):
                return dict(again=True)  # the career went on from an older backup
            room, out = PIECE, dict(versions=[], events=[])
            for name, sql, last in (
                ("versions", "SELECT n,at,actor,action,hash,body FROM versions WHERE n>? ORDER BY n", version),
                ("events", "SELECT rowid,hash,body FROM events WHERE rowid>? ORDER BY rowid", event),
            ):
                for *rest, body in db.execute(sql, (last,)):
                    if room <= 0:
                        return out
                    out[name].append([*rest, base64.b64encode(body).decode("ascii")])
                    room -= len(body)
            out["used"] = [u for (u,) in db.execute("SELECT uid FROM used ORDER BY uid")]
            out["print"] = self._print(db, out["used"])
            return out

    def add(self, piece):
        """Put a piece in this copy, completely or not at all. True when nothing is missing."""
        versions, events = (
            [(*rest, base64.b64decode(body, validate=True)) for *rest, body in piece[name]]
            for name in ("versions", "events")
        )
        for *_, expected, body in versions + events:
            self._decode(body, expected)
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            db.executemany(
                "INSERT INTO versions(n,at,actor,action,hash,body) VALUES(?,?,?,?,?,?)", versions
            )
            db.executemany("INSERT INTO events(rowid,hash,body) VALUES(?,?,?)", events)
            done = "print" in piece
            if done:
                db.execute("DELETE FROM used")
                db.executemany("INSERT INTO used VALUES(?)", [(u,) for u in piece["used"]])
                check(self._print(db, piece["used"]) == piece["print"], "The copy isn't the same")
            db.commit()
        return done

    def keep(self):
        """A backup of this moment."""
        snap = self.read()
        s = snap["state"]
        # The save's version keeps counting after going back, so no backup replaces another one.
        name = f"{s['events']:04}-{s['year']}-r{s['round']:02}-v{snap['version']:06}.sqlite"
        return self.backup(self.path.parent / "backups" / name)

    def autobackup(self):
        folder = self.keep().parent
        own = [path for path in backups(folder) if not KEPT.match(path.name)]
        for old in own[KEEP_BACKUPS:]:
            with suppress(PermissionError):  # in use for a moment; it goes next time
                old.unlink(missing_ok=True)

    def write(self, who, career_id, base, op, payload, *, before_commit=None):
        check(
            type(base) is int and isinstance(op, str) and isinstance(payload, dict),
            "Unknown action",
        )
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            snap = self._load(db)
            s = snap["state"]
            check(career_id == s["career"], "That's a different career")
            if snap["version"] != base:
                raise career.Stale("Your friend was just ahead of you. Try again")
            if op == "restore":
                version = payload.get("version")
                check(type(version) is int and 1 <= version < base, "Choose an older save")
                s = self._rewind(db, s, version)
                event = None
            else:
                if op == "report":
                    uid = payload.get("uid")
                    seen = db.execute("SELECT 1 FROM used WHERE uid=?", (uid,))
                    check(
                        isinstance(uid, str) and seen.fetchone() is None,
                        "That session already counted",
                    )
                event = career.apply(s, who, op, payload)
            if event == "undo":
                undone = self._events(db, s, 1)[0]
                s = self._rewind(db, s, s["before"])
                db.executemany(
                    "DELETE FROM used WHERE uid=?",
                    [(u,) for u in undone["uids"].values()],
                )
                career.say(s, f"You took back {undone['event']}.")
            elif event is not None:
                event["parent"] = s["history"]
                s["history"] = digest(event)
                s["events"] += 1
                s["before"] = base
                db.execute(
                    "INSERT OR IGNORE INTO events VALUES(?,?)",
                    (s["history"], zlib.compress(encode(event))),
                )
                db.executemany(
                    "INSERT OR IGNORE INTO used VALUES(?)",
                    [(u,) for u in event["uids"].values()],
                )
            if digest(s) == snap["checksum"]:
                db.rollback()
                return snap
            self._save(db, base + 1, who, op, s)
            if before_commit is not None:
                before_commit()
            db.commit()
            result = self._load(db, base + 1)
        if event is not None:
            try:
                self.autobackup()
                self.backup_error = ""
            except (OSError, sqlite3.Error, career.Refused) as exc:
                # The save itself is committed; a full disk must not lose the race.
                self.backup_error = str(exc) or type(exc).__name__
        return result

    def _rewind(self, db, s, version):
        """An older state as the new head. Attempts never repeat, so late results can't match."""
        prior = self._load(db, version)["state"]
        self._events(db, prior, 1000)
        prior.update(attempt=s["attempt"], restarts=s["restarts"], players=s["players"])
        for choice in ("ai", "cars", "stand_ins"):  # how you play now, not part of the career's past
            prior.pop(choice, None)
            if choice in s:
                prior[choice] = s[choice]
        career.reset_attempt(prior)
        return prior
