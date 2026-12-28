"""Verify the optional Rust test inputs, or restore missing ones from upstream v1.7.18."""

import argparse
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen


HERE = Path(__file__).resolve().parent
BASE = "https://raw.githubusercontent.com/Swofty-Developments/SwoftyLauncher/v1.7.18/"
ALLOWED = re.compile(
    r"(native/test/tracks/fixture/(tracks.tsv|expected/[a-z0-9_]+\.json)|addons/custom-grid-size/(swofty\.json|db/grid\.json|tracks/[a-z0-9_]+\.json))"
)


def verify(download=False):
    repo = (HERE / "f1-multiplayer").resolve(strict=True)
    records = json.loads((HERE / "rust-fixtures.json").read_bytes())
    if len(records) != 35:
        raise ValueError("Incomplete test inventory")
    for name, pin in records.items():
        dest = repo / name
        if not ALLOWED.fullmatch(name) or dest.resolve() != dest:
            raise ValueError("Unexpected test file path")
        missing = not dest.exists()
        if missing:
            if not download:
                raise FileNotFoundError(name)
            with urlopen(BASE + name, timeout=30) as reply:
                raw = reply.read(4 * 1024 * 1024)
        else:
            raw = dest.read_bytes()
        if hashlib.sha256(raw).hexdigest() != pin["sha256"]:
            raise ValueError("Unexpected test file contents in " + name)
        if missing:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("xb") as f:
                f.write(raw)
    print("Verified 35 local v1.7.18 test inputs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fetch", action="store_true", help="Fetch missing test files only"
    )
    verify(parser.parse_args().fetch)
