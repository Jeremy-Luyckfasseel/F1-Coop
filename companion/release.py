"""Build the portable Windows companion from a fixed, inspected source allowlist."""

import argparse
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

from . import VERSION

ROOT = Path(__file__).resolve().parent.parent
RUNTIME = "python-3.15.2-embed-amd64.zip"
RUNTIME_SHA = "d012f3aa29cf07436dae8aea1fec0fd195c2612a0b059b1f915ae0afb9ad1f62"
FILES = [
    "README.md",
    "STATUS.md",
    "SEASONS.md",
    "CONTENT.md",
    "UDP.md",
    "UPSTREAM.md",
    "LICENSE",
    "THIRD_PARTY.md",
    "build.ps1",
    "coop.cmd",
    "extract_development.py",
    "team-id.patch",
    "windows-swap.patch",
    "rust-fixtures.json",
    "rust_fixtures.py",
    "verify_portable.py",
    "companion/data/seasons.json",
    "companion/data/development.json",
    "templates/ea-example.json",
    *[
        f"companion/{m}.py"
        for m in (
            "__init__",
            "__main__",
            "network",
            "store",
            "career",
            "release",
            "compat",
            "telemetry",
            "seasons",
            "replay",
            "udp_cli",
            "test_career",
            "test_compat",
            "test_seasons",
            "test_telemetry",
            "test_release",
        )
    ],
    *[f"templates/{year}/season.json" for year in range(2016, 2027)],
    *[
        f"companion/fixtures/content/{m}/swofty.json"
        for m in ("season", "real", "core")
    ],
]


def _bundle(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, value in sorted(files.items()):
            # Stored, fixed-time entries avoid any dependency on the builder's compressor.
            info = ZipInfo(name, (2026, 12, 24, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 0x20
            archive.writestr(info, value)
    return stream.getvalue()


def _files():
    result = {}
    for name in FILES:
        path = ROOT / name
        if path.resolve() != path:
            raise ValueError("Unexpected linked source file")
        data = path.read_bytes().replace(b"\r\n", b"\n")
        if name.endswith(".cmd"):
            data = data.replace(b"\n", b"\r\n")
        result[name] = data
    return result


def source_archive():
    # Build snapshots include only source. Never walk or send a live player's directory.
    path = ROOT / "corresponding-source.zip"
    if not path.is_file():
        path = ROOT / "dist" / "corresponding-source.zip"
    if (
        path.is_file()
        and not path.is_symlink()
        and path.stat().st_size <= 5 * 1024 * 1024
    ):
        raw = path.read_bytes()
        with ZipFile(BytesIO(raw)) as zipped:
            if sorted(zipped.namelist()) == sorted(FILES) and raw == _bundle(_files()):
                return raw
    raise ValueError(
        "Source archive unavailable. Host must run the release build first."
    )


def build(runtime):
    if sha256(runtime).hexdigest() != RUNTIME_SHA:
        raise ValueError(
            "Unexpected Python package. Check the SHA-256 from python.org."
        )
    files = _files()
    source = _bundle(files)
    files["corresponding-source.zip"] = source
    with ZipFile(BytesIO(runtime)) as zipped:
        for name in zipped.namelist():
            if "/" in name or "\\" in name:
                raise ValueError("Unexpected runtime layout")
            data = zipped.read(name)
            if name == "python315._pth":
                data = b"python315.zip\r\n.\r\n..\r\n"
            files["runtime/" + name] = data
    sums = [
        sha256(value).hexdigest() + "  " + name for name, value in sorted(files.items())
    ]
    files["SHA256SUMS.txt"] = ("\n".join(sums) + "\n").encode()
    return source, _bundle(files)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runtime", type=Path, default=ROOT / "dist" / RUNTIME)
    args = parser.parse_args()
    folder = ROOT / "dist"
    folder.mkdir(exist_ok=True)
    source, release = build(args.runtime.read_bytes())
    for name, data in (
        ("corresponding-source.zip", source),
        (f"F1-Coop-{VERSION}-win64.zip", release),
    ):
        (folder / name).write_bytes(data)
        print(name, sha256(data).hexdigest())


if __name__ == "__main__":
    main()
