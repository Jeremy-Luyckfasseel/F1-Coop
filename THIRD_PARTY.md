# Other people's work

| What | From | Licence |
|---|---|---|
| `coop/data/development.json`, how a team's pace moves between those points (`coop/career.py`), the weight per lap time estimate (`coop/cars.py`) and the recorded packets in `tests/packets` | [F1 Multiplayer](https://github.com/derprofi1313/f1-multiplayer/tree/a8566836b08123a34c6b6be01ec9a1df40395f68) at that revision, a fork of Swofty Launcher for F1 25, copyright 2026 Jacob Nardella (Swofty) and contributors. Changed here since 24 December 2026 | AGPL-3.0-or-later, see [LICENSE](LICENSE) |
| The idea of a fingerprint per add-on, which add-ons have to match, the order they load in, and checking the lobby's settings from the telemetry (`coop/content.py`, `coop/lobby.py`). Written anew here, no code was copied | The same revision of F1 Multiplayer | AGPL-3.0-or-later |
| `runtime/` in the zip | [Python](https://www.python.org/) 3.15.2 for Windows, unchanged except for its search path file | PSF licence, in `runtime/LICENSE.txt` |
| `coop/data/roots.pem` | The public ISRG Root X1 certificate of [Let's Encrypt](https://letsencrypt.org/certificates/), unchanged | Public certificate |

The telemetry's team numbers and layouts in `coop/live.py` are facts from EA's own telemetry specifications for F1 25 (v3) and the 2026 Season Pack (v1.2). They were first looked up in [Pits n' Giggles](https://github.com/ashwin-nat/pits-n-giggles) and [RaceIQ](https://github.com/SpeedHQ/RaceIQ). That the 2026 cars have other numbers in the older format comes from [f1-telemetry-client](https://github.com/z0mt3c/f1-telemetry-client/pull/3). No code was copied from any of them.

The season data was put together from public results. [SEASONS.md](SEASONS.md) lists the sources. No game files, add-ons, artwork or logos are included.
