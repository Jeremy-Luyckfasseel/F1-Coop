# What is tested

Version 1.0.0, checked on one Windows 11 PC with F1 25 on Steam (build 26566308) and Swofty Launcher 1.13.24.

**No race has been driven with F1 Co-op yet, and it hasn't run on two PCs.** Treat it as ready for a first evening together, not as proven.

## Checked by itself

`python -m tests` runs 132 tests. They cover:

- the full career from 2016 to 2026: 237 rounds, 528 sessions, both players changing teams on the way
- points, sprints and countback of each year, contracts, upgrades, undo
- results read from telemetry for every year. The packets are made up from the grids, plus three really recorded ones
- two complete copies of the app on one PC: joining, results that match, differ or arrive late, restarts, the host or the friend dropping out, the friend taking over from their copy and the old host joining again
- results that still wait for a click, a closed app, a full disk or qualifying to be agreed first
- a save cut off halfway, damaged saves, backups, 50 clicks at once
- wrong invite codes, garbage on the port, other websites trying to reach the window

## Checked on this PC

| What | Result |
|---|---|
| The zip in an empty folder, with its own Python | Starts, saves, stops. All tests pass |
| Upgrades on the 2026 cars | Swofty Launcher built them outside the game folder. Ferrari went from 771 to 779 kg, Aston Martin from 802 to 810. The game folder was the same before and after |
| Starting, closing and restarting the real game | Works twice in a row, with the anti-cheat on, from the menus. Closing took 24 and 15 seconds, starting about 45 seconds, or two minutes when Steam still had to start. The telemetry setting was turned on and then put back exactly as it was. Never tried in the middle of a race |

## Only the two of you can check

| Year | What is still open |
|---|---|
| 2025, 2026 | A private lobby with two players and AI in the right seats, and both PCs reporting the same result. How an upgrade feels on track |
| 2016 to 2024 | Everything in the game. The season packs aren't installed, so their cars, drivers, telemetry and shared rooms are untested |

Also open: the connection between your homes, the friend's copy from the EA app instead of Steam, and what the game keeps of a Two Player Career when both close it in the middle of a race.

## Known limits

- The Restart race button closes and starts the game. F1 25 has no known way to restart a race for two players from inside, and the career here never loads or changes the game's own career.
- Upgrades can't be put on the 2016 to 2024 cars yet. Their add-ons have to be installed before that can be built.
- What an upgrade is worth, on paper and in kilograms, is an estimate.
- 23 of the 237 rounds are on circuits that F1 25 doesn't have. Some others have today's layout.
- Results come from both PCs. If only one saw the finish, the other player has to accept it.
