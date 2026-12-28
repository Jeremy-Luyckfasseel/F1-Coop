# F1 two-player career

**Test build only. Historical multiplayer is blocked.** [The evidence](CONTENT.md) does not establish a free, authorized 2016–24 route with anti-cheat intact. The game, anti-cheat, profiles and stock saves were left unchanged. Shared upgrades affect the rehearsal only. No live year, two-PC race, remote network or actual car handling change has passed verification.

| Scope | Reproduce | Observed on Windows |
|---|---|---|
| Current PC | `.\coop.cmd scan --year 2026 --output local.json` | Steam 26566308, both vehicle packages and 25 tracks including Madrid. UDP 2026 on loopback, disabled. Source and portable scans matched. |
| Companion | `.\coop.cmd test` | 60 tests from source. Portable tests omit the two optional checkout fixtures. |
| Career | `.\coop.cmd replay` | 11 years, 237 rounds, 528 simulated sessions, 6,406 matching client reloads through the 2026 finale. Two separate clients plus a host on loopback. |
| Resilience | `python verify_portable.py` after building | Cold restart to Bahrain, matching diagnostics and free source download. The suite also covers crashes during writes, conflicts, pending reports, stale submissions, backups, restore and a 2025–26 boundary on a disposable copy. |
| Rust | [Detailed reproduction](UPSTREAM.md) | Clone matched `a8566836b08123a34c6b6be01ec9a1df40395f68`. Pinned 1.95.0 baseline 163 league tests passed. 2026 team-ID truncation reproduced, patched and tested. |

Build with `.\build.ps1`. See [the audit by year](SEASONS.md) for missing layouts, roster and scoring limits. **Next** — follow [the paired checklist](README.md#first-test-together--one-stock-melbourne-race). The host creates the unmodified private 2026 Melbourne lobby, the guest joins by EA invitation and both run the redacted grid probe. Historical acceptance remains separate.
