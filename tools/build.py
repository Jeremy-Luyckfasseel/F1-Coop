"""Make the zip for both PCs: the app with its full source, and Python itself.

    python tools/build.py
"""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from urllib.request import urlopen
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from coop import VERSION  # noqa: E402

PYTHON = "3.15.2"
RUNTIME = f"python-{PYTHON}-embed-amd64.zip"
RUNTIME_SHA = "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62"
SKIP = (".github/", "F1-25-Coop-2016-2026-Codex.md")


def runtime():
    file = ROOT / "dist" / RUNTIME
    if not file.is_file():
        file.parent.mkdir(exist_ok=True)
        with urlopen(f"https://www.python.org/ftp/python/{PYTHON}/{RUNTIME}", timeout=60) as page:
            file.write_bytes(page.read())
    if sha256(file.read_bytes()).hexdigest() != RUNTIME_SHA:
        sys.exit(f"{file} isn't the expected Python. Delete it and try again")
    return file


def main():
    # Only files that git knows, so careers, keys and logs can never end up in the zip.
    names = subprocess.check_output(["git", "-C", str(ROOT), "ls-files", "-z"], text=True, encoding="utf-8")
    names = [n for n in names.split("\0") if n and not n.startswith(SKIP)]
    target = ROOT / "dist" / f"F1-Coop-{VERSION}.zip"
    with ZipFile(runtime()) as python, ZipFile(target, "w", ZIP_DEFLATED) as out:

        def put(name, data):
            info = ZipInfo(f"F1 Co-op/{name}", (2026, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            out.writestr(info, data)

        for name in sorted(names):
            put(name, (ROOT / name).read_bytes())
        for name in python.namelist():
            data = python.read(name)
            if name.endswith("._pth"):
                data = b"python315.zip\r\n.\r\n..\r\n"
            put(f"runtime/{name}", data)
    print(target, f"{target.stat().st_size / 1e6:.1f} MB", sha256(target.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
