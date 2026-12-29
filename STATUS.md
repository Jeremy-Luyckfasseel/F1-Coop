# What is tested

Version 1.4.0, 29 December 2026. The app was checked on one Windows 11 PC with F1 25 on Steam (build 26566308).

**No race has been driven with F1 Co-op yet, and it hasn't run on your two PCs together.** Treat it as ready for a first evening together, not as proven.

| | |
|---|---|
| **Works, as far as tests can show** | The career, its saves and the copy on the other PC. The connection. Reading results. Checking the game's files, the add-ons and the lobby |
| **An estimate or a stand-in** | The cars of 2016 to 2024. How fast the game's cars are compared with each other. What an upgrade is worth. The AI level |
| **Blocked** | The real old cars in a shared race for free, and the drivers' names on the game's own screen. [Why](MODDED-MULTIPLAYER-FEASIBILITY.md) |
| **Next step** | [The test on two PCs](TWO-PC-TEST.md). Nobody can do that one alone |

There are four kinds of proof below: tests that run by themselves, a made-up game, one real PC, and two real PCs. Only the last one can show that a shared race works, and it hasn't been done.

## Checked by itself

```powershell
python -X utf8 -m tests
```

290 tests passed on 29 December 2026, twice in a row, in about 72 seconds. Before 1.4.0 there were 216. They cover:

- the full career from 2016 to 2026: 237 rounds, 528 sessions, both players changing teams on the way
- points, sprints and countback of each year, contracts, being dropped by a team, joining your friend's team, upgrades, undo
- the live board: every year's own drivers, and the same ones as in the result
- results read from telemetry for every year, with that year's own cars and with the game's cars standing in. The packets are made up from the grids, plus three really recorded ones
- two complete copies of the app on one PC: joining, results that match, differ or arrive late, restarts, the host or the friend dropping out, the friend taking over from their copy and the old host joining again
- results that still wait for a click, a closed app, a full disk or qualifying to be agreed first
- a player who leaves early, a late copy of an old race, a result from before a restart, both PCs on different versions
- a save cut off halfway, damaged saves, backups, 50 clicks at once
- finding each other with only the invite code: straight from PC to PC, through the relay, with a line that loses 15% of everything, a router that changes ports, services that restart or are gone, and strangers who repeat what they saw. These use stand-ins for the public services
- which of the game's cars plays which team, by pace or by name, in every year
- the game's files against a list like Steam's: unchanged, changed, extra, missing, and a list that is damaged or gone
- add-ons that are missing, off, another version, the same version with other files, other settings, in another order, clashing or damaged
- the lobby: wrong car, year, circuit, sessions, AI level or settings, a third player, playing alone, a LAN game
- reports that show whether two PCs saw the same race, without names or addresses in them
- wrong invite codes, garbage on the port, other websites trying to reach the window

**Two separate programs.** `python -X utf8 -m tests test_two_apps` starts the real app twice, as on two PCs, with a made-up game:

| What goes wrong | What has to happen |
|---|---|
| Different versions of F1 Co-op | Both windows say so, and it's over after an update |
| Another version, a changed file or a missing add-on on one PC | The other PC names it, and it goes away when fixed |
| The host's app is killed, and the friend's too, with a result waiting | The result arrives later and counts once |
| The same result three times, six clicks at once | Everything counts once |
| Different results | Nothing counts until one of you accepts |
| The save is destroyed | The host goes on from a backup, or the friend from the copy |

## Random play

`tools/soak.py` plays the way nobody plans it. It only runs on GitHub's computers, when asked for. It last ran for 1.3.1, not yet for 1.4.0.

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
| The check of the game's files | All 55,612 files are the same as in Steam's list. It takes about a second. It read the one Swofty add-on here too |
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

F1 Co-op recognises the cars by the team numbers in the game's telemetry. All 21 are the same as in EA's own specification. A real lobby still has to show that the game follows it, so compare the first result with the game's.

Also open: if the game tells F1 Co-op the lobby's settings, for the host and for the guest. In the one real recording, from an offline session, most were empty, and then F1 Co-op says nothing about them. F1 25's own LAN mode: if it takes AI cars, and if it works between two homes. The connection between your homes and which way it takes, and what the game keeps of a Two Player Career when both close it in the middle of a race.

## Known limits

- The Restart race button closes and starts the game. F1 25 has no known way to restart a race for two players from inside, and the career here never loads or changes the game's own career.
- The game keeps its own driver names on screen. Only F1 Co-op and its live board show the drivers of the year.
- The game's cars don't change with your upgrades or with the year. Only the suggested AI level does. Upgrades on the cars themselves work for 2025 and 2026 alone, through Swofty Launcher.
- Racing the real 2016 to 2024 cars together isn't possible for free in a way EA allows.
- What an upgrade is worth, on paper and in kilograms or AI level, is an estimate.
- 23 of the 237 rounds are on circuits that F1 25 doesn't have. Some others have today's layout.
- The check of the game's files needs Steam's list. For a copy from the EA app it says that it can't check.
- F1 Co-op reads which add-ons you have, but never installs or passes on those of others.
- Results come from both PCs. If only one saw the finish, the other player has to accept it.
