"""Extract only league pace checkpoints from the pinned AGPL source, no game assets."""

import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT / "f1-multiplayer"
REV = "a8566836b08123a34c6b6be01ec9a1df40395f68"
ORDER = "mercedes ferrari red_bull mclaren silverstone enstone williams faenza hinwil haas".split()


def main():
    raw = subprocess.check_output(
        ["git", "-C", str(REPO), "show", REV + ":packages/core/src/league/seasons.json"]
    )
    years = json.loads(raw)["years"]
    data = {}
    for year, season in years.items():
        order = ORDER + (
            ["manor"] if year == "2016" else ["cadillac"] if year == "2026" else []
        )
        assert [x["slot"] for x in season["teams"]] == list(range(1, len(order) + 1))
        data[year] = {
            k: t.get("development", [])
            for k, t in zip(order, season["teams"], strict=True)
        }
    path = ROOT / "coop" / "data" / "development.json"
    path.write_text(
        json.dumps(data, sort_keys=True, separators=(",", ":")) + "\n",
        encoding="utf-8",
        newline="\n",
    )


if __name__ == "__main__":
    main()
