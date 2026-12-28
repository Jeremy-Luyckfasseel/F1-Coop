"""Start the app from the finished zip like a player would, and take pictures of the window.

Only for a computer at GitHub: it makes a shortcut and a zip on the desktop.

    python tools/try_zip.py <folder "F1 Co-op" from the zip> <folder for the pictures>
"""

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
from urllib.request import Request, urlopen
from zipfile import ZipFile

APP, OUT = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve()
EDGE = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")


class Copy:
    def __init__(self, app, port):
        self.url = f"http://127.0.0.1:{port}/"
        self.run = subprocess.Popen(
            [app / "runtime/python.exe", "-X", "utf8", "-m", "coop", "--no-window", "--port", str(port), "--home", tempfile.mkdtemp()], cwd=app
        )
        page = self.wait(lambda: urlopen(self.url).read().decode())
        self.token = re.search(r'name="coop" content="([\w-]+)"', page)[1]

    @staticmethod
    def wait(test, seconds=40):
        end = time.monotonic() + seconds
        while True:
            try:
                if found := test():
                    return found
            except OSError:
                pass
            if time.monotonic() > end:
                sys.exit("it took too long")
            time.sleep(0.3)

    def ask(self, path, data=None):
        with urlopen(Request(self.url + path, data and json.dumps(data).encode(), {"X-Coop": self.token}), timeout=60) as page:
            return json.loads(page.read())

    def do(self, op, **payload):
        reply = self.ask("api/do", dict(op=op, payload=payload))
        if reply.get("error"):
            sys.exit(f"{op}: {reply['error']}")

    def view(self):
        return self.ask("api/state")

    def picture(self, name):
        subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--window-size=1280,1500", "--timeout=5000", f"--user-data-dir={tempfile.mkdtemp()}", f"--screenshot={OUT / name}.png", self.url], timeout=60, capture_output=True)
        print(name, (OUT / f"{name}.png").is_file())


def main():
    if not os.environ.get("GITHUB_ACTIONS"):
        sys.exit("Only for a computer at GitHub")
    OUT.mkdir(exist_ok=True)
    one = Copy(APP, 28540)
    one.picture("1-start")
    one.do("new", host="Ann", guest="Ben", first=2018)
    one.wait(lambda: (one.view()["career"] or {}).get("state"))
    one.picture("2-host")
    one.do("make_zip")
    sys.path.insert(0, str(APP))
    from coop import pc

    gift = pc.desktop() / "F1 Co-op for your friend.zip"
    there = Path(tempfile.mkdtemp())
    with ZipFile(gift) as made:
        made.extractall(there)
    print("friend's zip:", f"{gift.stat().st_size / 1e6:.1f} MB")
    two = Copy(there / "F1 Co-op", 28541)
    two.picture("3-friend")
    begin = time.monotonic()
    two.do("join", code=two.view()["invited"], name="Ben")
    two.wait(lambda: (two.view()["career"] or {}).get("connected"))
    print(f"joined over the internet in {time.monotonic() - begin:.1f} s:", two.view()["career"]["way"])
    two.picture("4-joined")
    print("shortcut:", pc.make_shortcut(APP))
    one.run.terminate(), two.run.terminate()


if __name__ == "__main__":
    main()
