"""Run every test, a few at a time: `python -m tests`. Add words to run only matching tests."""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import subprocess
import sys
import time
import unittest

ROOT = Path(__file__).resolve().parent.parent


def names(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from names(item)
        else:
            yield item.id()


def run(group):
    done = subprocess.run(
        [sys.executable, "-X", "utf8", "-m", "unittest", *group],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=300,
    )
    return done.returncode, done.stderr


def main():
    words = sys.argv[1:]
    every = [n for n in names(unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))) if not words or any(w in n for w in words)]
    groups = {}
    for n in every:  # these tests mostly wait, so each gets its own process
        groups.setdefault(n if any(t in n for t in (".test_app.", ".test_meet.", ".test_two_apps.")) else n.rsplit(".", 2)[0], []).append(n)
    begin, failed = time.monotonic(), 0
    with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
        for code, said in pool.map(run, groups.values()):
            if code:
                failed += 1
                print(said)
    print(f"{len(every)} tests in {time.monotonic() - begin:.0f} s, {f'{failed} groups FAILED' if failed else 'all passed'}")
    return bool(failed) or not every


if __name__ == "__main__":
    sys.exit(main())
