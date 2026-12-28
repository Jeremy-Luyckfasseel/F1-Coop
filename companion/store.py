"""An append-only version journal with immutable, content-addressed race history."""

from contextlib import closing
from pathlib import Path
import json
import sqlite3
import zlib

from . import career
from .career import check, digest, encode


class Store:
    def __init__(self, path):
        self.path = Path(path)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.execute("PRAGMA synchronous=FULL")
        return db

    def initialize(self, state):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE versions(n INTEGER PRIMARY KEY, actor TEXT, action TEXT, hash TEXT, body BLOB);
                CREATE TABLE events(hash TEXT PRIMARY KEY, body BLOB);
                CREATE TABLE used(player TEXT, uid TEXT, PRIMARY KEY(player, uid));
            """)
            self._save(db, 1, "host", "create", state)
            db.commit()

    @staticmethod
    def _save(db, n, who, op, state):
        db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?)",
            (n, who, op, digest(state), zlib.compress(encode(state), 1)),
        )

    @staticmethod
    def _decode(blob, expected):
        try:
            value = json.loads(zlib.decompress(blob))
        except (ValueError, zlib.error) as exc:
            raise ValueError("Unreadable snapshot. Recover a verified backup.") from exc
        check(
            digest(value) == expected, "Checksum mismatch. Recover a verified backup."
        )
        return value

    def _load(self, db, n=None):
        row = (
            db.execute("SELECT n,hash,body FROM versions ORDER BY n DESC LIMIT 1")
            if n is None
            else db.execute("SELECT n,hash,body FROM versions WHERE n=?", (n,))
        ).fetchone()
        check(row is not None, "Unknown version")
        state = self._decode(row[2], row[1])
        check(state["schema"] == 1, "Unknown save schema")
        check(
            state.get("rules") == career.RULES,
            "Save requires its original career rules and season data",
        )
        return dict(version=row[0], state=state, checksum=row[1])

    def read(self, version=None):
        with closing(self.connect()) as db:
            return self._load(db, version)

    def versions(self):
        with closing(self.connect()) as db:
            return db.execute(
                "SELECT n,actor,action FROM versions ORDER BY n DESC LIMIT 40"
            ).fetchall()

    def reopen(self):
        """Check committed history, invalidate previous lobby consent and retain staged evidence."""
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            snap = self._load(db)
            s = snap["state"]
            self._events(db, s, 1000)
            s.update(joined=[], ready=[], approved=[], votes={})
            if (
                not s["reports"]
                and s["phase"] == "weekend"
                and (s["checks"] or s["mode"] == "stock")
            ):
                s["checks"] = {}
                career.reset_attempt(s)
            if digest(s) != snap["checksum"]:
                self._save(db, snap["version"] + 1, "host", "reopen", s)
            db.commit()

    def history(self, limit=1):
        check(type(limit) is int and 1 <= limit <= 1000, "Invalid history size")
        with closing(self.connect()) as db:
            state = self._load(db)["state"]
            return self._events(db, state, limit)

    def _events(self, db, s, limit):
        head = s["history"]
        out = []
        for _ in range(min(s["events"], limit)):
            row = db.execute("SELECT body FROM events WHERE hash=?", (head,)).fetchone()
            check(row is not None, "Missing event")
            event = self._decode(row[0], head)
            out.append(event)
            head = event["parent"]
        check(limit < s["events"] or not head, "History length mismatch")
        return out

    def backup(self, destination):
        dest = Path(destination)
        with dest.open("xb"):
            pass
        with closing(self.connect()) as db, closing(sqlite3.connect(dest)) as copy:
            db.backup(copy)
            check(
                copy.execute("PRAGMA integrity_check").fetchone() == ("ok",),
                "Backup failed",
            )
        saved = Store(dest)
        saved.history(1000)
        return saved.read()["checksum"]

    def write(self, who, career_id, base, op, payload, *, before_commit=None):
        check(
            who in career.PLAYERS
            and type(base) is int
            and isinstance(op, str)
            and isinstance(payload, dict),
            "Invalid action envelope",
        )
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            snap = self._load(db)
            s = snap["state"]
            check(career_id == s["career"], "Wrong career")
            check(
                snap["version"] == base,
                "Stale version. Resume and inspect before retrying.",
            )
            if op == "restore":
                version = payload.get("version")
                check(
                    who == "host" and type(version) is int and 1 <= version < base,
                    "Host must select a previous version",
                )
                prior = self._load(db, version)["state"]
                check(prior["career"] == s["career"], "Invalid restore")
                self._events(db, prior, 1000)
                prior.update(attempt=s["attempt"], joined=[], checks={})
                career.reset_attempt(prior)
                s = prior
            else:
                event = career.apply(s, who, op, payload)
                if op == "report":
                    try:
                        db.execute(
                            "INSERT INTO used VALUES(?,?)", (who, payload["uid"])
                        )
                    except sqlite3.IntegrityError as exc:
                        raise ValueError("Session UID already used") from exc
                if event is not None:
                    event["parent"] = s["history"]
                    s["history"] = digest(event)
                    db.execute(
                        "INSERT INTO events VALUES(?,?)",
                        (s["history"], zlib.compress(encode(event))),
                    )
                    s["events"] += 1
            if digest(s) == snap["checksum"]:
                db.rollback()
                return snap
            self._save(db, base + 1, who, op, s)
            if before_commit is not None:
                before_commit()
            db.commit()
            return self._load(db, base + 1)
