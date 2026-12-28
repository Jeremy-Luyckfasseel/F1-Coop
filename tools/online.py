"""Two PCs find each other over the real internet with a throwaway career. Prints no addresses.

    python tools/online.py host  some-word
    python tools/online.py guest some-word
"""

from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from coop import career, meet, network  # noqa: E402
from coop.career import Refused  # noqa: E402
from coop.store import Store  # noqa: E402

BROKEN = (OSError, EOFError)


def services(way):
    until = time.monotonic() + 20
    while time.monotonic() < until and not all(b.up for b in way.boxes):
        time.sleep(0.2)
    print("online:", {type(b).__name__: b.up for b in way.boxes}, flush=True)


def host(key, wait):
    folder = Path(tempfile.mkdtemp()) / "career"
    network.create(folder, career.new("Test", "Ann", "Ben"))
    keys = json.loads((folder / "keys.json").read_text())
    (folder / "keys.json").write_text(json.dumps(keys | dict(guest=key.hex())))
    server = network.open_server(folder, 0, everyone=False)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    way = meet.Meet(key, server.server_address[1])
    services(way)
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if server.snapshot()["state"]["players"]["guest"] == "Done":
            time.sleep(5)
            print("the guest got through:", way.way)
            return way.close()
        time.sleep(0.5)
    sys.exit("the guest never came")


def guest(key, wait):
    way = meet.Meet(key)
    services(way)
    begin = time.monotonic()
    while True:
        try:
            snap = network.request(way, "guest", key)
            break
        except BROKEN as exc:
            if time.monotonic() - begin > wait:
                sys.exit(f"no connection: {way.trouble()} ({type(exc).__name__})")
            way.news.wait(5)
    print(f"connected after {time.monotonic() - begin:.1f} s: {way.way}", flush=True)
    for name in ("One", "Two", "Three"):
        at = time.monotonic()
        snap = network.request(way, "guest", key, "rename", dict(name=name), snap)
        print(f"  one change: {time.monotonic() - at:.2f} s")
    at = time.monotonic()
    copy = Store(Path(tempfile.mkdtemp()) / "copy.sqlite")
    copy.blank()
    while not copy.add(network.request(way, "guest", key, "mirror", copy.end())):
        pass
    size = copy.verify().path.stat().st_size
    print(f"  copy of the save, {size / 1000:.0f} kB: {time.monotonic() - at:.2f} s")
    network.request(way, "guest", key, "rename", dict(name="Done"), snap)
    way.close()


if __name__ == "__main__":
    role, word = sys.argv[1:3]
    if "relay" in sys.argv:  # as if both routers block everything
        meet.Udp.to = lambda *_: None
    if "ntfy" in sys.argv:  # as if Mosquitto's server is down
        meet.MQTT = None
    try:
        dict(host=host, guest=guest)[role](sha256(word.encode()).digest(), 150)
    except Refused as exc:
        sys.exit(str(exc))
