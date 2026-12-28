# What is tested

Version 1.3.1. The app was checked on one Windows 11 PC with F1 25 on Steam (build 26566308) and Swofty Launcher 1.13.24.

**No race has been driven with F1 Co-op yet, and it hasn't run on your two PCs together.** Treat it as ready for a first evening together, not as proven.

## Checked by itself

`python -m tests` runs 216 tests. They cover:

- the full career from 2016 to 2026: 237 rounds, 528 sessions, both players changing teams on the way
- points, sprints and countback of each year, contracts, being dropped by a team, joining your friend's team, upgrades, undo
- the live board: every year's own drivers, and the same ones as in the result
- results read from telemetry for every year, with that year's own cars and with the game's cars standing in. The packets are made up from the grids, plus three really recorded ones
- two complete copies of the app on one PC: joining, results that match, differ or arrive late, restarts, the host or the friend dropping out, the friend taking over from their copy and the old host joining again
- results that still wait for a click, a closed app, a full disk or qualifying to be agreed first
- a player who leaves early, a late copy of an old race, a result from before a restart, both PCs on different versions
- a save cut off halfway, damaged saves, backups, 50 clicks at once
- finding each other with only the invite code: straight from PC to PC, through the relay, with a line that loses 15% of everything, a router that changes ports, services that restart or are gone, and strangers who repeat what they saw. These use stand-ins for the public services
- wrong invite codes, garbage on the port, other websites trying to reach the window

## Random play

`tools/soak.py` plays the way nobody plans it. It only runs on GitHub's computers, when asked for.

- **The rules:** complete careers with random results, clicks, contracts, restarts and going back. A second, separate calculation of the points and standings has to agree after every session.
- **Two copies of the app:** one of them crashes, the connection drops, both click at once, a career is closed halfway. No session may be lost or count twice.
- **A robot in both windows:** it presses every button and fills in nonsense. No error, no empty page, no strange text.
- **One career from 2016 to 2026:** about 520 sessions. The save ends at 18 MB, a click takes less than 0.1 seconds, and after a session the friend's PC fetches about 65 kB for its copy.

The telemetry is made up here too. It says nothing about the real game.

## Checked over the real internet

Two of GitHub's computers found each other with only the invite code, through the real ntfy.sh and Mosquitto servers.

- **Straight from PC to PC:** worked in one of the runs, within a second. A change then took about 0.2 seconds.
- **Through the Mosquitto server:** worked every time it was needed. The first connection took 8 to 17 seconds, once 35 when that server was slow, and a change mostly 1 to 2 seconds.

Which of the two your homes get is still open. The host's router here uses a different port for every connection, which makes the direct way harder.

## Checked on this PC

| What | Result |
|---|---|
| The live board above other windows | Works in Edge with made-up race data. Never tried above the real game |
| The zip in an empty folder, with its own Python | Starts, saves, stops, makes the shortcut and the zip for a friend. All tests pass. Checked on a computer at GitHub since 1.3.0 |
| Upgrades on the 2026 cars | Swofty Launcher built them outside the game folder. Ferrari went from 771 to 779 kg, Aston Martin from 802 to 810. The game folder was the same before and after |
| Starting, closing and restarting the real game | Works twice in a row, with the anti-cheat on, from the menus. Closing took 24 and 15 seconds, starting about 45 seconds, or two minutes when Steam still had to start. The telemetry setting was turned on and then put back exactly as it was. Never tried in the middle of a race |

## Only the two of you can check

| Year | What is still open |
|---|---|
| 2025, 2026 | A private lobby with two players and AI, and both PCs reporting the same result. If the suggested AI level feels right |
| 2016 to 2024 | The same, with the game's cars standing in |
| 2016 to 2024 with season packs | Everything in the game. The packs aren't installed, and racing together with them costs money |

F1 Co-op recognises the stand-in cars by the team numbers in the game's telemetry. Those come from two open-source telemetry readers, and only a real lobby can confirm them. If a number is missing, the result waits for a click. If two were swapped, F1 Co-op wouldn't notice, so compare the first result with the game's.

Also open: the connection between your homes and which way it takes, and what the game keeps of a Two Player Career when both close it in the middle of a race.

## Known limits

- The Restart race button closes and starts the game. F1 25 has no known way to restart a race for two players from inside, and the career here never loads or changes the game's own career.
- The game keeps its own driver names on screen. Only F1 Co-op and its live board show the drivers of the year.
- The game's cars don't change with your upgrades or with the year. Only the suggested AI level does. Upgrades on the cars themselves work for 2025 and 2026 alone, through Swofty Launcher.
- Racing the real 2016 to 2024 cars together isn't possible for free with today's version of the game.
- What an upgrade is worth, on paper and in kilograms or AI level, is an estimate.
- 23 of the 237 rounds are on circuits that F1 25 doesn't have. Some others have today's layout.
- Results come from both PCs. If only one saw the finish, the other player has to accept it.
