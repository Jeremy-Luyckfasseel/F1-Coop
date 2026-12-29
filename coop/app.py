"""The app on each PC: keeps the link alive, counts results, restarts the game, serves the window."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import nullcontext, suppress
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import sqlite3
import ssl
import threading
import time
import traceback
from zipfile import ZIP_DEFLATED, ZipFile

from . import VERSION, career, cars, content, evidence, live, lobby, meet, network, packs, pc, seasons, store, view
from .career import Offline, Refused, Stale, check

HOME = Path(os.environ.get("COOP_HOME") or Path(os.environ["LOCALAPPDATA"]) / "F1Coop")
DEFAULTS = dict(
    name="",
    careers=[],
    port=network.PORT,
    telemetry_port=live.PORT,
    telemetry_before=None,
    telemetry_auto=True,  # switch it on without asking
    direct=False,  # also let the friend in without the meeting points
    joined="",  # the invite that came along in the folder and has been used
    shortcut="",  # the folder that the shortcut on the desktop points to
    launch="steam",
    launch_mods=None,
    auto_restart=False,
    upgrades_build=None,  # the game's build when the upgrades were made
    last=None,
)
LOOK_AGAIN = 60  # seconds until changed game files are checked again; they may be put right
COPY_EVERY = 10  # seconds between the guest's copies of the save
COPY_EVERY_RELAY = 60  # the same when a public server passes everything on
ROOT = Path(__file__).resolve().parent.parent
JUST_COUNTED = 120  # seconds in which a second result of the same kind is probably the same one
BUSY = ("SQLITE_FULL", "SQLITE_BUSY", "SQLITE_CANTOPEN")
LINK_ERRORS = (OSError, ssl.SSLError, EOFError)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    with part.open("w", encoding="utf-8") as file:
        file.write(json.dumps(value, indent=1, ensure_ascii=False))
        file.flush()
        os.fsync(file.fileno())  # a power cut must not leave an empty file
    pc.patient(os.replace, part, path)


def read_settings(file):
    stored = json.loads(pc.patient(file.read_text, encoding="utf-8"))
    return {k: stored[k] for k in DEFAULTS if k in stored}


class App:
    def __init__(self, home=HOME, sounds=True, everyone=True):
        self.home = Path(home).resolve()
        self.everyone = everyone  # let other PCs connect, not only this one
        self.sounds = sounds
        self.lock = threading.RLock()
        self.moving = threading.Lock()  # opening waits until closing is done, also from two windows
        self.changed = threading.Condition()
        self.revision = 1
        self.settings = dict(DEFAULTS)
        file = self.home / "settings.json"
        self.notices = []
        spare = file.with_suffix(".bak")
        if file.is_file():
            try:
                self.settings.update(read_settings(file))
                with suppress(OSError):  # a full disk doesn't stop the app from opening
                    write_json(spare, self.settings)
            except (ValueError, TypeError):
                with suppress(OSError):
                    shutil.copy(file, file.with_suffix(".damaged"))
                try:
                    self.settings.update(read_settings(spare))
                    self.notice("The settings were damaged. F1 Co-op uses the ones from its last start")
                except (OSError, ValueError, TypeError):
                    self.notice("The settings were damaged, so F1 Co-op starts with new ones", "error")
        self.router = None
        self.link = None
        self.telemetry_tried = False
        self.content = None  # what is installed on this PC, once it was looked at
        self.content_seen = (None, -1e9)  # what that was based on, and when
        self.checking = False
        self.stop_checking = threading.Event()
        self.asked = False  # the player wants a check now, even while the game runs
        self.pool = ThreadPoolExecutor(4)

    # ------------------------------------------------------------ settings and small things

    def save(self):
        with self.lock:
            write_json(self.home / "settings.json", self.settings)

    def log_error(self, exc):
        """Unexpected errors go to errors.log, so a problem on one PC can be looked at later."""
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            file = self.home / "errors.log"
            old = file.read_text("utf-8")[-200_000:] if file.is_file() else ""
            now = time.strftime("%Y-%m-%d %H:%M:%S")
            text = "".join(traceback.format_exception(exc))
            file.write_text(f"{old}{now} F1 Co-op {VERSION}\n{text}\n", "utf-8")
        except (OSError, ValueError):
            pass

    def later(self, job, *args):
        """Run a job in the background."""

        def run():
            try:
                job(*args)
            except Exception as exc:
                self.log_error(exc)

        self.pool.submit(run)

    def poke(self):
        with self.changed:
            self.revision += 1
            self.changed.notify_all()

    def notice(self, text, kind="info"):
        with self.lock:
            self.notices.append(
                dict(id=secrets.token_hex(4), text=text, kind=kind, at=time.monotonic())
            )
            del self.notices[:-6]
        self.poke()

    def chime(self, urgent=False):
        if self.sounds:
            pc.chime(urgent)

    def entry(self, career_id):
        for item in self.settings["careers"]:
            if item["id"] == career_id:
                return item
        raise Refused("That career isn't on this PC")

    # ------------------------------------------------------------ starting, joining, leaving

    def new_career(self, p):
        check(self.link is None, "Close the open career first")
        state = career.new(
            p.get("name") or "Our career",
            p.get("host") or self.settings["name"] or "Host",
            p.get("guest") or "Friend",
            p.get("first", 2016),
            p.get("last", 2026),
            p.get("contracts", "real"),
            p.get("stand_ins", "pace"),
        )
        folder = self.home / "careers" / state["career"]
        network.create(folder, state)
        self.settings["name"] = state["players"]["host"]
        self._add(
            dict(
                id=state["career"],
                role="host",
                me="host",
                name=state["name"],
                folder=str(folder),
            )
        )
        self.open_career(state["career"])

    def join_career(self, p):
        check(self.link is None, "Close the open career first")
        code = network.read_invite(p.get("code", ""))
        name = career.clean_name(p.get("name") or self.settings["name"] or "Guest")
        self.settings["name"] = name
        me = code["who"]
        way = meet.Meet(code["key"])
        try:
            self._join(p, code, name, me, way)
        except BaseException:
            way.close()
            raise

    def _join(self, p, code, name, me, way):
        direct = [(a, code["port"]) for a in code["addresses"]]
        to, snap = reach([way, *direct], code["key"], me)
        state = snap["state"]
        career_id = state["career"]
        check(re.fullmatch("[0-9a-f]{16}", str(career_id)), "Your friend's career is damaged")
        known = [c for c in self.settings["careers"] if c["id"] == career_id]
        check(
            not known or known[0]["me"] == me,
            "That code is for your friend. Open the career from your list",
        )
        self._add(
            dict(
                id=career_id,
                role="guest",
                me=me,
                name=state["name"],
                key=code["key"].hex(),
                port=code["port"],
                addresses=code["addresses"],
            )
        )
        if state["players"][me] != name:
            for _ in range(5):
                try:
                    snap = network.request(to, me, code["key"])
                    network.request(to, me, code["key"], "rename", dict(name=name), snap)
                    break
                except Stale:
                    continue  # the host clicked something at the same moment
                except LINK_ERRORS:
                    break  # the name can still be changed under Settings
        if str(p.get("code", "")).strip() == self.invited():
            self.settings["joined"] = self.invited()
        self.open_career(career_id, way)

    def _add(self, item):
        with self.lock:
            rest = [c for c in self.settings["careers"] if c["id"] != item["id"]]
            self.settings["careers"] = [item, *rest]
            self.save()

    def open_career(self, career_id, way=None):
        check(self.link is None, "Close the open career first")
        self.link = Link(self, self.entry(career_id), way)
        self.telemetry_tried = False
        self.settings["last"] = career_id
        self.save()
        self.poke()

    def close_career(self):
        link, self.link = self.link, None
        if link:
            link.stop()
        self.close_port()
        self.poke()

    def take_over(self, career_id):
        """The guest continues from the copy on this PC, for when the host's PC is gone."""
        check(self.link is None, "Close the open career first")
        item = self.entry(career_id)
        check(item["role"] == "guest", "You already host this career")
        copy = self.home / "copies" / f"{career_id}.sqlite"
        check(copy.is_file(), "There is no copy of this career on this PC yet")
        self._adopt(copy, item)

    def restore_file(self, career_id, name):
        """Continue from one of the automatic backups in a new folder."""
        check(self.link is None, "Close the open career first")
        item = self.entry(career_id)
        check(item["role"] == "host", "Only the host has backups")
        old = Path(item["folder"])
        source = old / "backups" / Path(str(name)).name
        check(source.is_file(), "That backup doesn't exist")
        try:
            if (old / "career.sqlite").is_file():
                store.Store(old / "career.sqlite").keep()
        except (Refused, OSError, sqlite3.Error, KeyError, TypeError):
            pass  # a damaged save is why they go back
        self._adopt(source, item, old / "backups")

    def _adopt(self, source, item, before=None):
        folder = self.home / "careers" / f"{int(time.time())}-{secrets.token_hex(3)}"
        save = network.adopt(source, folder, item["me"])
        career_id = save.read()["state"]["career"]
        if before:  # everything they could go back to stays in the list
            files = store.backups(before)
            again = 1 + max((int(store.KEPT.match(f.name)[0][4:-1]) for f in files if store.KEPT.match(f.name)), default=0)
            (folder / "backups").mkdir()
            for file in files:
                name = file.name if store.KEPT.match(file.name) else f"kept{again}-{file.name}"
                try:
                    shutil.copy2(file, folder / "backups" / name)
                except OSError:
                    break  # the disk is full; they are still in the old folder
        self._add(
            dict(
                id=career_id,
                role="host",
                me=item["me"],
                name=item["name"],
                folder=str(folder),
            )
        )
        self.open_career(career_id)

    def forget(self, career_id):
        """Take a career off the list. Its files stay on the disk."""
        check(self.link is None, "Close the open career first")
        self.entry(career_id)
        with self.lock:
            self.settings["careers"] = [
                c for c in self.settings["careers"] if c["id"] != career_id
            ]
            self.save()

    def invited(self):
        """The code in the folder, when the friend made this zip."""
        try:
            return (ROOT / "invite.txt").read_text("ascii").strip()[:400]
        except (OSError, ValueError):
            return ""

    def make_zip(self):
        """F1 Co-op for the friend, with the invite code already in it."""
        check(self.link and self.link.hosting, "Only the host can invite")
        file = pc.desktop() / "F1 Co-op for your friend.zip"
        try:
            pack(ROOT, file, self.link.invite())
        except OSError as exc:
            raise Refused(f"The zip couldn't be made: {exc.strerror or exc}") from None
        pc.show_file(file)
        self.notice("The zip is on your desktop. Send it to your friend")

    def use_direct(self, on):
        """Accept connections from other PCs without the meeting points, or stop doing so."""
        check(self.link and self.link.hosting, "Only the host needs this")
        career_id = self.link.item["id"]
        self.settings["direct"] = on
        self.close_career()
        self.open_career(career_id)

    # ------------------------------------------------------------ this PC

    def open_port(self):
        check(self.link and self.link.hosting, "Only the host needs this")
        check(self.settings["direct"], "Turn on the other ways to connect first")
        router = pc.Router()
        self.link.public = router.map(self.link.server.server_address[1])
        self.router = router
        self.notice("Your router lets your friend in. Send the new invite code")

    def close_port(self):
        router, self.router = self.router, None
        if router:
            router.unmap()

    def telemetry_on(self):
        before = pc.enable_telemetry(self.settings["telemetry_port"])
        if self.settings["telemetry_before"] is None:
            self.settings["telemetry_before"] = before
        self.settings["telemetry_auto"] = True
        self.save()
        self.notice("Telemetry is on. Results now count by themselves")

    def auto_telemetry(self):
        """Switch the game's telemetry on, unless the player put it back or uses it already."""
        if self.telemetry_tried or not self.settings["telemetry_auto"]:
            return
        now = pc.telemetry()
        if now is None or now["locked"] or pc.game_running():
            return  # look again later
        self.telemetry_tried = True
        if not now["on"]:
            try:
                self.telemetry_on()
            except (Refused, OSError) as exc:
                self.notice(f"Telemetry couldn't be turned on: {exc}", "error")

    def telemetry_restore(self):
        check(self.settings["telemetry_before"], "The game's own setting is still in place")
        pc.write_telemetry(self.settings["telemetry_before"])
        self.settings["telemetry_before"] = None
        self.settings["telemetry_auto"] = False
        self.save()

    def make_report(self):
        """A zip on the desktop with what this PC saw, without names or addresses."""
        link = self.link
        check(link and link.snap, "Open a career first")
        s = link.snap["state"]
        log = self.home / "errors.log"
        try:
            events = link.ask("history")
        except Refused:
            events = None  # the friend's PC is off; the rest still helps
        about = dict(
            version=VERSION,
            player=link.me,
            hosting=link.hosting,
            connected=link.connected,
            way=link._way(),
            trouble=link.error,
            listener=link.listener_error,
            rivals=link.rivals,
            place=place(s),
            lobby=link.lobby,
            status=link.snap["status"],
            content=link._content(s) | dict(mine=self.content),
            sessions=events and [{k: e[k] for k in ("context", "source", "rows")} for e in events],
        )
        file = pc.desktop() / f"F1 Co-op report ({link.me}).zip"
        names = [*s["players"].values(), os.environ.get("USERNAME", ""), os.environ.get("COMPUTERNAME", "")]
        try:
            errors = log.read_text("utf-8", "replace") if log.is_file() else ""
            evidence.report(file, self.home / "evidence", about, errors, names)
        except OSError as exc:
            raise Refused(f"The report couldn't be made: {exc.strerror or exc}") from None
        pc.show_file(file)
        self.notice("The report is on your desktop")

    def check_content(self, asked=True):
        """Look at the game's files and the add-ons in the background. It only reads."""
        with self.lock:
            if self.checking:
                return
            self.checking, self.asked = True, asked
            self.stop_checking.clear()
        self.later(self._check_content)
        self.poke()

    def _check_content(self):
        try:
            stop = self.stop_checking.is_set
            self.content = content.check(content.Marks(self.home / "hashes.json", stop), stop)
        except content.Stopped:
            pass  # it goes on after the game
        finally:
            self.checking = False
            self.content_seen = (self.content_seen[0], time.monotonic())
            self.poke()

    def watch_content(self, sign):
        """Look again when something was installed or updated, but never while someone drives."""
        if sign is None:  # the game is running; look again afterwards
            self.content_seen = (None, self.content_seen[1])
            if self.checking and not self.asked:
                self.stop_checking.set()
            return
        if self.checking:
            return
        seen, when = self.content_seen
        odd = self.content and self.content["game"]["state"] == "changed"
        if sign != seen or (odd and time.monotonic() - when > LOOK_AGAIN):
            self.content_seen = (sign, time.monotonic())
            self.check_content(asked=False)

    def change_settings(self, p):
        clean = {}
        if "name" in p:
            clean["name"] = career.clean_name(p["name"])
        for key in ("port", "telemetry_port"):
            if key in p:
                check(
                    type(p[key]) is int and 1024 <= p[key] <= 65535,
                    "Ports are between 1024 and 65535",
                )
                clean[key] = p[key]
        if "auto_restart" in p:
            clean["auto_restart"] = p["auto_restart"] is True
        for key in ("launch", "launch_mods"):
            if key in p:
                value = p[key]
                if isinstance(value, str):  # Windows copies a path with quotes around it
                    value = value.strip().strip('"')
                    value = "steam" if value.lower() == "steam" else value
                check(
                    value in ("steam", None)
                    or (
                        isinstance(value, str)
                        and value.lower().endswith(".exe")
                        and Path(value).is_file()
                    ),
                    "Choose the program's .exe file",
                )
                clean[key] = value
        self.settings.update(clean)
        self.save()
        self.poke()

    def launcher_for(self, s):
        """Where these cars are started from: the game itself, or Swofty Launcher."""
        if s.get("cars", "game") == "game":
            return self.settings["launch"] or "steam"
        chosen = self.settings["launch_mods"] or packs.launcher()
        check(chosen, "Install Swofty Launcher for these cars")
        return str(chosen)

    def upgrades_on(self):
        """Put this round's upgrades on the real cars, through Swofty Launcher."""
        check(self.link and self.link.snap, "Open a career first")
        cars.install(self.link.snap["state"])
        self.settings["upgrades_build"] = pc.game_build()
        self.save()
        self.notice("This round's upgrades are in Swofty Launcher")

    def forwarded(self, port):
        """The player gave us a port of our own, and another program gets the game's data."""
        return self.settings["telemetry_port"] != live.PORT and bool(
            pc.udp_rivals(port)
        )

    def upgrades_off(self):
        cars.remove()
        self.notice("The upgrades are out of Swofty Launcher")

    def start_game(self):
        check(self.link and self.link.snap, "Open a career first")
        pc.start_program(self.launcher_for(self.link.snap["state"]))

    def restart_game(self, s):
        """Both PCs do this at the same moment once you both agree on a restart."""
        try:
            if pc.game_running():
                self.notice("Restarting: closing F1 25")
                pc.close_game()
                time.sleep(4)  # let Steam notice the game has closed
            program = self.launcher_for(s)
            pc.start_program(program)
            if "swofty" in program.lower():
                self.notice("Swofty Launcher is open. Press Play there to start again")
            else:
                self.notice("Restarting: F1 25 is starting again")
        except Refused as exc:
            self.notice(str(exc), "error")
        except OSError:
            self.notice("F1 25 couldn't be started. Start it yourself", "error")

    # ------------------------------------------------------------ the window's view

    def view(self):
        link = self.link
        s = self.settings
        now = pc.telemetry()
        return dict(
            version=VERSION,
            revision=self.revision,
            notices=[  # a window that opens later doesn't get the old ones again
                dict(id=n["id"], text=n["text"], kind=n["kind"])
                for n in self.notices
                if time.monotonic() - n["at"] < 60
            ],
            name=s["name"],
            invited=self.invited() if self.invited() != s["joined"] else "",
            can_zip=(ROOT / "runtime/pythonw.exe").is_file(),
            careers=[
                dict(
                    id=c["id"],
                    role=c["role"],
                    name=c["name"],
                    copy=(self.home / "copies" / f"{c['id']}.sqlite").is_file(),
                    backups=[] if link else backups(c),
                )
                for c in s["careers"]
            ],
            settings={
                k: s[k]
                for k in ("port", "telemetry_port", "auto_restart", "launch", "launch_mods", "direct")
            },
            pc=dict(
                game=pc.game_folder() is not None or s["launch"] != "steam",
                running=pc.game_running(),
                telemetry=bool(
                    now
                    and now["on"]
                    and (now["port"] == s["telemetry_port"] or self.forwarded(now["port"]))
                    and now["local"]
                    and now["format"] in ("2025", "2026")
                ),
                telemetry_known=now is not None and not now["locked"],
                telemetry_next=bool(
                    now and not now["on"] and s["telemetry_auto"] and not self.telemetry_tried
                ),
                telemetry_locked=pc.LOCKED if now and now["locked"] else "",
                telemetry_changed=s["telemetry_before"] is not None,
                vpn=pc.has_vpn(),
                swofty=bool(s["launch_mods"] or packs.launcher()),
            ),
            career=link.view() if link else None,
        )

    def wait(self, known, timeout=20):
        with self.changed:
            self.changed.wait_for(lambda: self.revision != known, timeout=timeout)
        return self.view()

    def do(self, op, p):
        """Everything the window's buttons can do."""
        simple = {
            "new": lambda: self.new_career(p),
            "join": lambda: self.join_career(p),
            "open": lambda: self.open_career(p.get("id")),
            "close": self.close_career,
            "take_over": lambda: self.take_over(p.get("id")),
            "restore_file": lambda: self.restore_file(p.get("id"), p.get("file")),
            "forget": lambda: self.forget(p.get("id")),
            "open_port": self.open_port,
            "make_zip": self.make_zip,
            "direct": lambda: self.use_direct(p.get("on") is True),
            "telemetry_on": self.telemetry_on,
            "telemetry_restore": self.telemetry_restore,
            "settings": lambda: self.change_settings(p),
            "start_game": self.start_game,
            "upgrades_on": self.upgrades_on,
            "upgrades_off": self.upgrades_off,
            "check_content": self.check_content,
            "make_report": self.make_report,
        }
        if op in simple:
            with self.moving if op in MOVES else nullcontext():
                simple[op]()
            self.poke()
            return None
        check(self.link is not None, "Open a career first")
        if op in ("history", "versions"):
            return self.link.ask(op)
        if op == "send_result":
            return self.link.send_held(p.get("uid"))
        if op == "drop_result":
            return self.link.drop_held(p.get("uid"))
        if op == "typed_result":
            return self.link.send_typed(p.get("rows"), p.get("at"))
        check(op in ACTIONS, "Unknown action")
        self.link.act(op, p, p.pop("at", None))
        return None

    def stop(self):
        self.stop_checking.set()
        self.close_career()
        self.pool.shutdown(wait=False)


MOVES = {"new", "join", "open", "close", "take_over", "restore_file", "forget", "direct"}
ACTIONS = {
    "rename",
    "seat",
    "upgrade",
    "negotiate",
    "sign",
    "begin",
    "accept",
    "simulate",
    "skip",
    "substitute",
    "restart",
    "undo",
    "cancel",
    "decline",
    "restore",
    "ai",
    "cars",
    "stand_ins",
}
ANYTIME = {"rename", "undo", "restore", "cancel", "decline", "ai", "cars"}  # these don't depend on the current session


def backups(item):
    """The automatic backups of a career this PC hosts, newest first."""
    if item["role"] != "host":
        return []
    out = []
    for path in store.backups(Path(item["folder"]) / "backups"):
        try:
            out.append(dict(file=path.name, at=path.stat().st_mtime))
        except OSError:
            continue
    return out


def pack(root, file, code):
    """The app's own folder as a zip, plus the invite code."""
    check((root / "runtime/pythonw.exe").is_file(), "Send your friend the zip you got yourself")
    part = file.with_suffix(".part")
    with ZipFile(part, "w", ZIP_DEFLATED) as out:
        for name in ("F1 Co-op.cmd", "README.md", "LICENSE"):
            if (root / name).is_file():
                out.write(root / name, f"F1 Co-op/{name}")
        for path in sorted(root.rglob("*")):
            name = path.relative_to(root)
            inside = len(name.parts) > 1 or name.suffix == ".md"
            if path.is_file() and inside and "__pycache__" not in name.parts and name.as_posix() != "README.md":
                out.write(path, f"F1 Co-op/{name.as_posix()}")
        out.writestr("F1 Co-op/invite.txt", code + "\n")
    pc.patient(os.replace, part, file)


def reach(targets, key, who):
    """Try all ways to the host at once: (the first that answers, what it said)."""
    refused = None
    why = "Your friend's PC doesn't answer. Is their F1 Co-op open?"
    pool = ThreadPoolExecutor(len(targets))
    try:
        jobs = {pool.submit(network.request, to, who, key): to for to in targets}
        for job in as_completed(jobs):
            try:
                return jobs[job], job.result()
            except Refused as exc:
                refused = exc
            except LINK_ERRORS:
                if isinstance(jobs[job], meet.Meet):
                    why = jobs[job].trouble()
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    if refused:
        raise refused
    raise Refused(why)


def sort_of(session):
    return "qualifying" if session.endswith("qualifying") else "race"


def place(s):
    """The moment in the career an action was meant for."""
    return [s["year"], s["round"], s["index"], s["phase"], s["attempt"]]


class Link:
    """One open career: the host's server, the connection, telemetry and the shared state."""

    def __init__(self, app, item, way=None):
        self.app, self.item = app, item
        self.hosting = item["role"] == "host"
        self.me = item["me"]  # which of the two players sits here
        self.snap = None
        self.error = ""
        self.connected = False
        self.running = True
        self.public = None
        self.server = self.listener = self.hotkey = None
        self.listener_error = ""
        self.rivals = []  # programs that wait for telemetry on our port
        self.mine = {}
        self.lobby = None  # what is wrong with the lobby the game is in now
        self.counted = (-1e9, "")  # when the last session counted here, and its kind
        self.pending = app.home / "results" / item["id"]
        self.held = self._kept()  # finished sessions that haven't counted yet, by UID
        self.outbox = queue.Queue()
        self.last_status = None
        self.restarts = None
        self.seen_votes = None
        self.mirrored = None  # the save's version in the guest's copy
        self.copied = -1e9
        self.copied_history = None
        self.copy_failed, self.copy_failures = -1e9, 0
        self.copy_anew = False  # the copy on this PC can't be the start of the next one
        self.withdrawn = False  # this player took their own request back
        if self.hosting:
            folder = Path(item["folder"])
            try:
                self.server = network.open_server(
                    folder, app.settings["port"], app.everyone and app.settings["direct"]
                )
            except (sqlite3.Error, FileNotFoundError, KeyError, json.JSONDecodeError):
                raise Refused("The save is damaged. Continue from a backup") from None
            except OSError:
                raise Refused(
                    f"Port {app.settings['port']} is in use. Is this career already open?"
                ) from None
            self.server.wake()
            threading.Thread(target=self.server.serve_forever, daemon=True).start()
            keys = json.loads((folder / "keys.json").read_text(encoding="ascii"))
            self.key = bytes.fromhex(keys[self.me])
            self.guest_key = bytes.fromhex(keys[career.other(self.me)])
            self.code = keys.get("code")
            self.port = self.server.server_address[1]
            self.targets = [("127.0.0.1", self.port)]
            self.meet = meet.Meet(self.guest_key, self.port)
        else:
            self.key = bytes.fromhex(item["key"])
            self.port = item["port"]
            self.meet = way or meet.Meet(self.key)
            self.targets = [self.meet, *((a, self.port) for a in item["addresses"])]
        self.target = self.targets[0]
        self._listen()
        if app.sounds:
            self.hotkey = pc.Hotkey(self.restart_key)
            self.hotkey.start()
        threading.Thread(target=self._follow, daemon=True).start()
        threading.Thread(target=self._report, daemon=True).start()
        if not self.hosting:
            threading.Thread(target=self._keep_copy, daemon=True).start()

    def _kept(self):
        """Results that were still waiting when F1 Co-op closed."""
        out = {}
        for path in sorted(self.pending.glob("*.json"), key=lambda p: p.stat().st_mtime):
            try:
                kept = json.loads(path.read_text("utf-8"))
                out[path.stem] = dict(
                    game=kept["game"],
                    at=kept["at"],
                    why=str(kept.get("why", "")),
                    by=kept.get("by"),
                    tried=False,
                )
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return out

    def _drop(self, uid):
        self.held.pop(uid, None)
        try:
            (self.pending / f"{uid}.json").unlink(missing_ok=True)
        except OSError:
            pass  # it can still be ignored in the window next time

    def _listen(self):
        with self.app.lock:  # never again once stop() has run
            if self.running:
                self._open_listener()

    def _open_listener(self):
        port = self.app.settings["telemetry_port"]
        if self.listener and self.listener.is_alive() and self.listener.wanted == port:
            return
        if self.listener:
            self.listener.stop()
        was = self.listener_error
        try:
            self.listener = live.Listener(self.on_game, port)
            self.listener.start()
            self.listener_error = ""
        except Refused as exc:
            self.listener = None
            self.listener_error = str(exc)
        if self.listener_error != was:
            self.app.poke()

    def stop(self):
        with self.app.lock:
            self.running = False
        try:
            if self.connected:
                self._request("leave")
        except (Refused, *LINK_ERRORS):
            pass
        if self.listener:
            self.listener.stop()
        if self.hotkey:
            self.hotkey.stop()
        self.meet.close()
        if self.server:
            self.server.shutdown()
            self.server.server_close()

    # ------------------------------------------------------------ staying connected

    def _request(self, op, payload=None, snap=None):
        return network.request(self.target, self.me, self.key, op, payload, snap)

    def _follow(self):
        """Hold one connection open and take over every change as it happens."""
        delay = 0.5
        while self.running:
            try:
                self.meet.news.clear()
                if len(self.targets) > 1 and not self.connected:
                    self.target, _ = reach(self.targets, self.key, self.me)
                with network.connection(self.target, self.me, self.key) as send:
                    self.last_status = None  # a host that restarted knows nothing about us
                    self.take(send("show"))
                    delay = 0.5
                    while self.running:
                        self.take(send("watch", dict(revision=self.snap["revision"])))
            except Refused as exc:
                self._lost(str(exc))
            except LINK_ERRORS:
                self._lost(
                    "The career on this PC doesn't answer. Trying again"
                    if self.hosting
                    else self.meet.trouble()
                )
            for _ in range(int(delay * 10)):
                if not self.running:
                    return
                if self.meet.news.is_set():  # the friend just opened F1 Co-op
                    delay = 0.5
                    break
                time.sleep(0.1)
            delay = min(5 if self.hosting else 15, delay * 2)

    def _lost(self, why):
        if self.running and (self.connected or self.error != why):
            self.connected, self.error = False, why
            self.app.poke()

    def take(self, snap):
        """A newer state arrived. Older ones can't overwrite it."""
        with self.app.lock:  # two threads can bring the same news; each change counts once
            old = self.snap
            if old and snap["version"] < old["version"]:
                return
            self.snap = snap
            self.connected, self.error = True, ""
            s = snap["state"]
            if (
                old
                and old["state"]["phase"] == "weekend"
                and s["events"] > old["state"]["events"]
            ):
                self.counted = (time.monotonic(), sort_of(career.session(old["state"])))
            trouble = snap.get("backup_error")
            if trouble and trouble != (old or {}).get("backup_error"):
                self.app.notice(f"The host's PC couldn't write a backup: {trouble}", "error")
            if old and (
                s["events"] > old["state"]["events"]
                or s["restarts"] > old["state"]["restarts"]
            ):
                # Forget results of the session that has now counted or starts again. Others,
                # like a race that was driven before qualifying was agreed on, stay.
                for uid, item in list(self.held.items()):
                    # A simulated session doesn't say which one it was, so the player decides.
                    simulated = item["game"]["session"].get("simulated")
                    if simulated or not self._judge(old["state"], item)[0]:
                        continue
                    if self._still_to_come(old["state"], item):
                        item["why"] = "Is this the qualifying for the main race?"
                        self._keep(uid, item)
                    else:
                        self._drop(uid)
            if self.item["name"] != s["name"]:
                self.item["name"] = s["name"]
                self.app.save()
            if old:
                self._watch_no(old["state"], s)
            self._watch_restart(s, snap["restart_age"])
            self._watch_votes(s)
            self._recheck(s)
        self.app.poke()

    def _watch_restart(self, s, age):
        before, self.restarts = self.restarts, s["restarts"]
        if before is None or s["restarts"] <= before:
            return
        if age > 30:
            self.app.notice("You two agreed on a restart while this PC was offline")
        elif s.get("restart_how") == "game":
            self.app.later(self.app.restart_game, s)
        else:
            self.app.notice("Restart agreed. Start the session again from the lobby")

    def _watch_no(self, before, s):
        """The friend turned a request down: it is gone while nothing else moved."""
        mine = before["votes"].get(self.me)
        if mine and self.me not in s["votes"] and place(before) == place(s):
            if self.withdrawn or before["restarts"] != s["restarts"]:
                self.withdrawn = False
            elif mine == ["undo"] and any(before[k] != s[k] for k in ("dev", "offers", "next")):
                self.app.notice(
                    "Upgrades or contracts changed, so your question to take back the session "
                    "is gone. Ask again if you still want to"
                )
            else:
                self.app.notice(f"{s['players'][career.other(self.me)]} said no")

    def _watch_votes(self, s):
        """Make a sound when the friend asks for something, and accept restarts if wanted."""
        friend = career.other(self.me)
        vote = s["votes"].get(friend)
        report = s["reports"].get(friend)
        key = [vote, report and report["uid"]]
        if key == self.seen_votes:
            return
        first, self.seen_votes = self.seen_votes is None, key
        if first or not vote:
            return
        if vote[0] == "restart":
            if self.app.settings["auto_restart"] and s["votes"].get(self.me) != vote:
                self.app.later(self._quiet, "restart", dict(how=vote[1]), place(s))
            else:
                self.app.chime(urgent=True)
        elif s["votes"].get(self.me) != vote:
            self.app.chime()

    def _quiet(self, op, p, at):
        try:
            self.act(op, p, at)
        except Refused as exc:
            self.app.notice(str(exc), "error")

    def _copy(self):
        """The guest keeps a complete copy, a few seconds behind at most."""
        now = time.monotonic()
        if self.hosting or not (self.snap and self.connected):
            return
        version, history = self.snap["version"], self.snap["state"]["history"]
        if self.mirrored == version:
            return
        relayed = self.target is self.meet and self.meet.way == "relay"
        every = COPY_EVERY_RELAY if relayed and COPY_EVERY else COPY_EVERY
        if history == self.copied_history and now - self.copied < every:
            return  # a finished session never waits
        if now - self.copy_failed < every:
            return
        self.copied = now
        target = self.app.home / "copies" / f"{self.item['id']}.sqlite"
        part = target.with_suffix(".new")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if not self._fetch(part, target, 1 if relayed else 0):
                return  # the career was closed; the rest comes next time
            network.Store(part).verify()
            pc.patient(os.replace, part, target)
            self.mirrored, self.copied_history = version, history
            self.copy_failures = 0
        except (Offline, *LINK_ERRORS):
            self._copy_trouble()  # what already arrived stays
        except (Refused, KeyError, TypeError, ValueError, sqlite3.Error) as exc:
            # A full or busy disk says nothing about the copy itself.
            if getattr(exc, "sqlite_errorname", "SQLITE_ERROR") not in BUSY:
                self.copy_anew = True
            self._scrap(part)
            self._copy_trouble()

    def _fetch(self, part, target, pause):
        """Bring the copy in `part` up to date, a piece at a time."""
        copy = network.Store(part)
        if not part.is_file():
            self._scrap(part)
            if target.is_file() and not self.copy_anew:
                try:
                    shutil.copyfile(target, part)
                except OSError:
                    self._scrap(part)
                    raise
            else:
                copy.blank()
        while True:
            piece = self._request("mirror", copy.end())
            if not self.running:
                return False
            if piece.get("again"):
                self._scrap(part)
                copy.blank()
            elif copy.add(piece):
                self.copy_anew = False
                return True
            else:
                time.sleep(pause)  # leaves room for results on a public server

    @staticmethod
    def _scrap(part):
        for path in (part, part.with_name(part.name + "-journal")):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass  # the next copy finds out

    def _copy_trouble(self):
        self.copy_failed = time.monotonic()  # tries again later
        self.copy_failures += 1
        if self.copy_failures == 4:
            self.app.notice(
                "This PC can't get a new copy of the career, so its last one is getting old. "
                "Is the disk full?",
                "error",
            )

    def _keep_copy(self):
        """On its own, so that a long copy never holds up a result."""
        while self.running:
            self._copy()
            time.sleep(0.5)

    # ------------------------------------------------------------ doing things

    def ask(self, op):
        try:
            return self._request(op)
        except LINK_ERRORS:
            raise Offline("Your friend's PC doesn't answer right now") from None

    def act(self, op, p, at=None):
        """Send one action. If the friend changed something first, look again and repeat it only
        when the career is still at the same moment."""
        if self.snap is None:
            raise Offline("Still connecting. Try again in a moment")
        if op == "cancel":
            self.withdrawn = True
        snap = self.snap
        at = at or place(snap["state"])
        for _ in range(6):
            if place(snap["state"]) != at and op not in ANYTIME:
                raise Stale("The career just moved on. Look again before you decide")
            try:
                self.take(self._request(op, p, snap))
                return
            except Stale:
                pass
            except LINK_ERRORS:
                raise Offline("Your friend's PC doesn't answer right now.") from None
            snap = self.ask("show")
            self.take(snap)
        raise Stale("You both clicked at once. Try again")

    def restart_key(self):
        """Ctrl+Alt+R: ask for a restart, or say yes to the friend's."""
        try:
            check(self.snap is not None, "Still connecting. Try again in a moment")
            s = self.snap["state"]
            asked = s["votes"].get(career.other(self.me)) or []
            how = asked[1] if asked[:1] == ["restart"] else "game"
            self.act("restart", dict(how=how), place(s))
            self.app.chime()
        except Refused as exc:
            self.app.notice(str(exc), "error")

    # ------------------------------------------------------------ results from the game

    def on_game(self, game):
        """Called on the telemetry thread with each finished session."""
        kind = live.KINDS.get(game["session"]["type"], "")
        if not game["session"].get("simulated") and kind not in (
            "qualifying",
            "sprint_qualifying",
            "race",
        ):
            return
        listener = self.listener
        if listener:
            try:
                reader = listener.reader
                evidence.keep(self.app.home / "evidence", game["uid"], dict(reader.raw), game["player"], reader.humans)
            except OSError as exc:
                self.app.log_error(exc)
        with self.app.lock:
            s = self.snap and self.snap["state"]
            item = dict(
                game=game,
                at=s and [s["year"], s["round"], s["restarts"]],
                why=self._doubt(s, game),
                by=s and career.stand_ins(s),
            )
            if not game["session"].get("simulated"):
                # The same result can come without its session number first.
                for uid, twin in list(self.held.items()):
                    if (
                        twin["game"]["session"].get("simulated")
                        and twin["game"]["cars"] == game["cars"]
                    ):
                        self._drop(uid)
            self.held[game["uid"]] = item | dict(tried=False)
            self._keep(game["uid"], item)
            if s:
                self._recheck(s)
        self.app.poke()

    def _keep(self, uid, item):
        try:
            kept = {k: item[k] for k in ("game", "at", "why", "by")}
            write_json(self.pending / f"{uid}.json", kept)
        except OSError as exc:
            self.app.log_error(exc)  # it still counts, as long as F1 Co-op stays open

    def _still_to_come(self, s, item):
        """A normal qualifying could pass for the sprint's, but this round still needs it."""
        later = seasons.sessions(s["year"], s["round"])[s["index"] + 1 :]
        return (
            live.KINDS.get(item["game"]["session"]["type"]) == "qualifying"
            and career.session(s) == "sprint_qualifying"
            and "qualifying" in later
        )

    def _doubt(self, s, game):
        """Why a result that just came in might belong to a session that already counted."""
        if not s or s["phase"] != "weekend" or game["session"].get("simulated"):
            return ""
        kind = "race" if game["session"]["type"] in live.RACES else "qualifying"
        when, last = self.counted
        if kind == last and time.monotonic() - when < JUST_COUNTED:
            return "This came in right after a session counted. Is it really a new one?"
        early = kind == "race" and sort_of(career.session(s)) == "qualifying"
        drove = self.me in s["reports"] or any(
            i["game"]["session"]["type"] not in live.RACES for i in self.held.values()
        )
        if early and not drove:
            return "This race came in while the career waited for qualifying. Is it this round's?"
        return ""

    def _judge(self, s, item):
        """(report, problem) for a finished session against what the career expects now."""
        game = item["game"]
        try:
            check(s["phase"] == "weekend", "There is no race weekend right now")
            rows, notes = live.match(game, career.context(s), career.grid(s), self.me)
        except Refused as exc:
            return None, str(exc)
        at = item["at"]
        if at is None:
            notes = ["You drove this before F1 Co-op reached your friend's PC.", *notes]
        elif at[:2] != [s["year"], s["round"]]:
            notes = ["You drove this before the career got to this round.", *notes]
        elif at[2:] not in ([], [s["restarts"]]):
            notes = ["You two restarted after this result came in.", *notes]
        elif item.get("by") not in (None, career.stand_ins(s)):
            notes = ["You two chose other cars after this result came in.", *notes]
        if item.get("why"):
            notes = [item["why"], *notes]
        notes = notes[:12]
        uid = f"{self.me}-{game['uid']}"
        report = dict(
            context=career.context(s), source="game", uid=uid, rows=rows, notes=notes
        )
        if game["session"].get("settings"):
            report["lobby"] = game["session"]["settings"]
        return report, ""

    def _recheck(self, s):
        """Send what is certain. Everything else waits in the window for a click."""
        for uid, item in list(self.held.items()):
            if item["tried"]:
                continue
            report, _ = self._judge(s, item)
            if report and not report["notes"]:
                item["tried"] = True
                self.outbox.put((uid, report))

    def _report(self):
        """Sends results and this PC's status. A result stays queued until it has arrived."""
        while self.running:
            self._status()
            self._listen()  # another program may have let go of the telemetry port
            try:
                self._look_at_lobby()
            except Exception as exc:  # advice may never keep a result from being sent
                self.app.log_error(exc)
            self.app.auto_telemetry()
            try:
                uid, report = self.outbox.get(timeout=2)
            except queue.Empty:
                continue
            told = False
            while self.running:
                s = self.snap["state"] if self.snap else None
                if s and (
                    s["phase"] != "weekend" or career.context(s) != report["context"]
                ):
                    # Restarted, or your friend's copy of this session already counted.
                    self._drop(uid)
                    break
                try:
                    self.act("report", report)
                    self._drop(uid)
                    self.app.notice("Result received from the game")
                    self.app.chime()
                    break
                except Offline as exc:
                    if not told:
                        told = True
                        self.app.notice(f"{exc} Your result is kept until it arrives", "error")
                    time.sleep(1)
                except Stale:
                    continue  # look at the new state; the check above decides
                except Refused as exc:
                    self._drop(uid)
                    self.app.notice(str(exc), "error")
                    break
            self.app.poke()

    def _look_at_lobby(self):
        """Say it at once when the game is in the wrong lobby or session."""
        s, listener = self.snap and self.snap["state"], self.listener
        now = lobby.look(s, self.me, listener.reader) if s and listener else None
        if now == self.lobby:
            return
        was, self.lobby = self.lobby, now
        new = [t for t in (now or {}).get("problems", ()) if t not in (was or {}).get("problems", ())]
        if new and now["where"] == "session":  # in the lobby you are still choosing
            self.app.notice(f"Check the lobby: {new[0]}", "error")
            self.app.chime(urgent=True)
        self.app.poke()

    def _status(self):
        s = self.snap["state"] if self.snap else None
        have = packs.installed()
        ids = packs.season_ids(s["year"]) if s else ()
        status = dict(
            running=pc.game_running(),
            telemetry=bool(self.listener and self.listener.heard),
            now=self.listener.now() if self.listener else None,
            pack=packs.for_year(s["year"], have)["ready"] if s else False,
            packs=[have.get(i) for i in ids if i],
            upgrades=have.get(cars.ADDON),
            build=pc.game_build(),
        )
        self.app.watch_content(None if status["running"] else [status["build"], have, content.stamps()])
        if self.app.content:
            status["content"] = content.summary(self.app.content)
        rivals = pc.udp_rivals(self.listener.port) if self.listener else []
        if (status, rivals) != (self.mine, self.rivals):
            self.mine, self.rivals = status, rivals
            self.app.poke()
        if status == self.last_status or not self.connected:
            return
        try:
            self._request("status", status)
            self.last_status = status
        except (Refused, *LINK_ERRORS):
            pass

    def send_held(self, uid):
        item = self.held.get(uid)
        check(item is not None and self.snap, "That result is gone")
        report, problem = self._judge(self.snap["state"], item)
        check(report is not None, problem)
        self.act("report", report)
        self._drop(uid)

    def drop_held(self, uid):
        self._drop(str(uid))
        self.app.poke()

    def send_typed(self, rows, at=None):
        """A finishing order the player typed in, for when telemetry was off."""
        check(self.snap is not None, "Still connecting. Try again in a moment")
        s = self.snap["state"]
        if at not in (None, place(s)):
            raise Stale("The career just moved on. That result was for another session")
        check(isinstance(rows, list), "The result is incomplete")
        clean = []
        for i, row in enumerate(rows, 1):
            check(isinstance(row, dict), "The result is malformed")
            out = row.get("status", "finished")
            clean.append(
                dict(
                    driver=row.get("driver"),
                    position=i,
                    status=out,
                    laps=0,
                    best_ms=1 if row.get("fastest") is True else 0,
                    time_ms=0,
                    penalty_s=0,
                )
            )
        uid = f"typed-{self.me}-{secrets.token_hex(6)}"
        self.act(
            "report",
            dict(context=career.context(s), source="typed", uid=uid, rows=clean, notes=[]),
            place(s),
        )

    # ------------------------------------------------------------ for the window

    def invite(self):
        if not self.hosting:
            return None
        friend = career.other(self.me)
        if self.code and not self.app.settings["direct"]:
            return network.short_invite(bytes.fromhex(self.code), friend)
        found = ([self.public] if self.public else []) + pc.addresses()
        return network.invite(self.guest_key, found, self.port, friend)

    def board(self):
        """Live timing with the drivers of the career's year, while the game sends it."""
        s, listener = self.snap and self.snap["state"], self.listener
        out = listener.board(s, self.me) if s and listener else None
        if out:
            teams = {t["id"]: t["name"] for t in seasons.season(s["year"])["teams"]}
            for car in out["cars"]:
                car["name"] = career.label(s, car["driver"])
                car["team"] = teams.get(car["team"], "")
        return out

    def _way(self):
        """How the friend is connected: straight, or through a public server."""
        friend = career.other(self.me)
        if not (self.connected and self.snap and self.snap["online"].get(friend)):
            return ""
        if self.target is self.meet or (self.hosting and self.meet.pipes):
            return self.meet.way
        return "direct"

    def _rebuilt(self):
        """The game was updated since the upgrades were made for it."""
        was, now = self.app.settings["upgrades_build"], self.mine.get("build")
        return bool(was and now and self.mine.get("upgrades") and was != now)

    def view(self):
        out = dict(
            role="host" if self.hosting else "guest",
            connected=self.connected,
            error=self.error,
            invite=self.invite(),
            way=self._way(),
            public=self.public is not None,
            listener_error=self.listener_error,
            rivals=self.rivals,
            mine=self.mine,
            lobby=self.lobby,
            rebuilt=self._rebuilt(),
            heard=bool(self.listener and self.listener.heard),
            hotkey=bool(self.hotkey and self.hotkey.works),
            held=[],
            state=None,
        )
        if not self.snap:
            return out
        s = self.snap["state"]
        for uid, item in list(self.held.items()):
            if item["tried"]:
                continue
            report, problem = self._judge(s, item)
            info = item["game"]["session"]
            out["held"].append(
                dict(
                    uid=uid,
                    kind="session"
                    if info.get("simulated")
                    else live.KINDS.get(info["type"], "session"),
                    track=info["track"],
                    notes=report["notes"] if report else [],
                    problem=problem,
                    rows=report["rows"] if report else [],
                )
            )
        out.update(
            at=place(s),
            online=self.snap["online"],
            versions=self.snap.get("versions", {}),
            status=self.snap["status"],
            state=view.build(s, self.me),
            content=self._content(s),
        )
        return out

    def _content(self, s):
        """The content check for the window: this PC, and what differs from the friend's."""
        need, mine = content.profile(s), self.app.content
        friend = career.other(self.me)
        out = dict(checking=self.app.checking, profile=need, mine=mine, differs=[])
        if mine and self.snap["online"].get(friend):
            theirs = (self.snap["status"].get(friend) or {}).get("content")
            told = [cars.ADDON, packs.season_ids(s["year"])[0]]
            out["differs"] = content.compare(
                content.summary(mine), theirs, s["players"][friend], need, told
            )
        return out
