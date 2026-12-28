"""Start F1 Co-op: `python -m coop`. Keeps running while you drive, then closes by itself."""

import argparse
import json
from pathlib import Path
import sys
import threading
import time
from urllib.request import ProxyHandler, build_opener

from . import VERSION, pc
from .app import HOME, ROOT, App
from .career import Refused, other
from .web import Window

PORT = 28520
IDLE = 600  # seconds without a window, a running game or an online friend


def already_open(url):
    """The version of the F1 Co-op that already runs there, or None."""
    try:
        opener = build_opener(ProxyHandler({}))
        with opener.open(url + "api/alive", timeout=2) as reply:
            said = json.loads(reply.read(1000))
        return said.get("version", "older") if said.get("app") == "F1 Co-op" else None
    except (OSError, ValueError, AttributeError):
        return None


def show_open(url, version):
    if version != VERSION:
        pc.message(
            f"Another version of F1 Co-op ({version}) is still running. "
            f"Choose Quit in its window, then open F1 Co-op {VERSION} again."
        )
    pc.open_window(url)


def in_use(app, window):
    if time.monotonic() - window.last_seen < IDLE or pc.game_running():
        return True
    # Only the host waits for the friend. If both did, neither app would ever close.
    link = app.link
    if not (link and link.hosting and link.connected and link.snap):
        return False
    return bool(link.snap["online"].get(other(link.me)))


def shortcut(app):
    """Once per folder, so a shortcut that the player throws away stays away."""
    if app.settings["shortcut"] != str(ROOT) and pc.make_shortcut(ROOT):
        app.settings["shortcut"] = str(ROOT)
        app.save()


def main():
    parser = argparse.ArgumentParser(prog="F1 Co-op", description=__doc__)
    parser.add_argument("--home", type=Path, default=HOME, help="where careers are kept")
    parser.add_argument("--port", type=int, default=PORT, help="port of the window")
    parser.add_argument("--no-window", action="store_true", help="only print the address")
    args = parser.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    if args.port and (version := already_open(url)):
        show_open(url, version)
        return
    app = App(args.home)
    threading.excepthook = lambda info: app.log_error(info.exc_value)
    try:
        window = Window(app, args.port)
    except OSError:
        if version := already_open(url):  # opened twice at the same moment
            show_open(url, version)
            return
        window = Window(app, 0)
    threading.Thread(target=window.serve_forever, daemon=True).start()
    last = app.settings["last"]
    if last and any(c["id"] == last for c in app.settings["careers"]):
        try:
            app.open_career(last)
        except Refused as exc:
            app.notice(str(exc), "error")
        except Exception as exc:  # the window has to open, so another save can be chosen
            app.log_error(exc)
            app.notice("Your last career couldn't be opened. Continue from a backup", "error")
    if sys.stdout:
        print(f"F1 Co-op {VERSION} on {window.url}", flush=True)
    if not args.no_window:
        pc.open_window(window.url)
        app.later(shortcut, app)
    try:
        idle = 0
        while idle < 6 and not window.quit.wait(5):
            # A PC that just woke up gets half a minute to show that the window is still there.
            idle = 0 if in_use(app, window) else idle + 1
    except KeyboardInterrupt:
        pass
    finally:
        app.stop()
        window.shutdown()


if __name__ == "__main__":
    main()
