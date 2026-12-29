# Can two friends race the old seasons together for free?

Checked on 29 December 2026 for F1 25 on Steam, build 26566308. Every claim below was looked up in its source, and then checked a second time in a separate round that tried to prove it wrong. Nothing in this report was tested by racing. The last section says what we couldn't find out.

## The short answer

| Goal | Verdict |
|---|---|
| One career for two, 2016 to 2026, kept the same on both PCs | **Works** in F1 Co-op, tested with two copies of the app on one PC |
| Both in the same live race against AI | **Should work** in F1 25's own private lobby. Not yet driven with F1 Co-op |
| The right calendar, drivers, points and contracts of each year | **Works** in F1 Co-op and on its live board, not on the game's own screen |
| The pace order of each year on track | **Approximated**: the year's fastest team gets the game's fastest car |
| The real cars and liveries of 2016 to 2024 in that shared race | **Blocked**. Every way we found switches off EA's anti-cheat or changes the game's multiplayer checks |

So the year is on track in the calendar, the grid size, the pace order and who scores what. It isn't in the shape and colours of the cars, and F1 Co-op says so in its window.

## A. The old cars in a shared race

- **Technically possible?** Yes, for others. Swofty Launcher sells it, and F1 Multiplayer contains code for it.
- **What it takes.** Season packs, a program inside the running game, and starting F1 25 without EA AntiCheat. Swofty's own manual says the launcher does that for every modded session, and that EA's terms don't cover it, [even offline](https://launcher.swofty.net/reference/safety.html).
- **With the anti-cheat on?** No way found. EA's [User Agreement](https://www.ea.com/legal/user-agreement) (17 December 2026, sections 2, 7 and 8) forbids changing the game or getting around its protection. It allows suspensions and bans. EA offers no official car, livery or driver mods for F1 25. Its Steam Workshop is for car setups.
- **Paid?** Racing together through Swofty needs Supporter access, from $5 a month for one of the two. The other can come along as a guest.
- **Only liveries, in the normal lobby?** We found no report that it works and several warnings against it. We didn't try it, because a wrong guess could cost an account.
- **Tested:** nothing. **Uncertain:** how often EA really acts against offline mods. We found no confirmed case and no promise that there won't be one.
- **Decision:** not built. F1 Co-op doesn't help anyone past an anti-cheat, a multiplayer check or a paywall.

**What we do instead.** The game's own 2025 or 2026 cars stand in, by pace. Going by team name, as before, put cars 1.6 to 2.8 places wrong on average, and gave 2017's slow McLaren the fastest car. Going by pace, that is 0. How fast the game's own cars are compared with each other is still an estimate.

## B. Our own private multiplayer

- **Technically possible?** Not without changing the game. F1 25 has no server program, no kit for developers and no official way in for other programs. Its telemetry only goes out.
- **F1 Multiplayer's rooms** change three checks inside the running game: who may host, the encryption between players, and a repeated check that the game itself reports as a kick for cheating (`native/src/core/netplay.cpp`). That is exactly what we don't do.
- **F1 25's own LAN mode** is the exception, and no document of ours mentioned it before. [EA lists LAN](https://www.ea.com/games/f1/f1-25/faq) among the modes for the 2026 cars, and [Steam lists it too](https://store.steampowered.com/app/3059520/). It is official and keeps the anti-cheat on. One video description says you can join by typing an address. If that works over a free private network such as Tailscale, you can race without EA's lobby servers.
- **Paid?** No. **Tested:** nothing. **Uncertain:** if it takes AI cars, how many players, if it needs EA's servers, and if it works between two homes. It still wouldn't bring the old cars.
- **Another game?** Automobilista 2 has F1-style cars for some of these years, and players report private lobbies filled with AI. It costs $19.99 to $39.99 per PC, and F1 Co-op would need a new way to read its results. Not built.

## C. Seasons and content, managed for free

| Part | State |
|---|---|
| What each round needs, worked out from the save, so it's the same on both PCs | Built (`coop/content.py`, `profile`) |
| Is the game unchanged? Compared with Steam's own list of its 55,612 files | Built, tested on this PC with the real game and with a made-up one |
| Which add-ons, versions, files and settings differ between the PCs | Built, tested with two copies of the app |
| Missing or clashing add-ons, wrong versions, load order | Built, tested with made-up add-ons |
| Handing over what is ours: the save, the season data, the app itself in the zip | Works |
| Handing over other people's add-ons | Not built. The season packs carry no licence that allows it, and several older ones were taken offline over rights. Each player gets them from their maker |
| Installing into the game's folder and putting it back | Not built. EA doesn't allow it, and F1 Co-op itself needs no file in there |

- **With the anti-cheat on?** Yes. It only reads files, from outside, and not while the game runs.
- **Paid?** No. **Uncertain:** copies from the EA app or Epic have no list from Steam, so there it says "can't be checked".
- The idea of a fingerprint per add-on, and which ones have to match, comes from F1 Multiplayer. The code here is our own.

## D. The career and the results

- **Technically possible?** Yes, and it needs nothing from the game but its telemetry, an official output that EA documents for other programs.
- **Works, in tests with two copies of the app:** seats, points, contracts, upgrades, seasons, restarts, results that differ, repeat or come late, a crash of the host in the middle, clicks at the same moment, damaged saves, taking over from the friend's copy, different versions.
- **New:** F1 Co-op reads the game's lobby and session settings, and says it before the race when something is wrong: the wrong cars, circuit, session, number of cars, AI level, or settings that differ from your last race.
- **With the anti-cheat on?** Yes. **Paid?** No. The two public message services are free and promise nothing.
- **Uncertain:** if the game fills in these settings for a guest. In the one real recording we have, from an offline session, most of them were empty. F1 Co-op then stays silent instead of guessing.
- **Not possible:** two players in EA's own career with 2026 cars. EA [left that out](https://steamstore-a.akamaihd.net/news/externalpost/steam_community_announcements/1834602721188445). The career lives in F1 Co-op instead.

## E. F1 25's normal multiplayer

- **Technically possible?** Yes. EA confirms AI cars in lobbies, a choice of car category there, and the 2026 cars in Unranked Multiplayer and LAN.
- **What it takes:** F1 25 on both PCs, fully updated, and the 2026 Season Pack for 2016 and 2026. Madrid only runs with the 2026 cars.
- **With the anti-cheat on?** Yes, this is the normal game. **Paid?** Nothing besides the game.
- **Tested:** starting, closing and telemetry on one PC. **Not tested:** a real lobby of two with AI. [The test for your two PCs](TWO-PC-TEST.md) does exactly this.
- **Uncertain:** the most AI cars a private lobby takes, and if both of you can take the same team.

## F1 Co-op, F1 Multiplayer and Swofty side by side

| | F1 Co-op 1.4.0 | [F1 Multiplayer](https://github.com/derprofi1313/f1-multiplayer) (2 Nov 2026) | [Swofty Launcher](https://launcher.swofty.net/) 1.13.65 |
|---|---|---|---|
| Price for racing together | Free | Free | From $5 a month for one of you |
| EA's anti-cheat | Stays on, unless you choose Swofty's cars | Off | Off |
| Racing together | The game's own lobby | Its own rooms, by changing the game | Its own rooms and servers |
| Works with today's game | The parts we could test alone | Probably not: made for an older build, and [a user reports that](https://github.com/derprofi1313/f1-multiplayer/issues/90) | Yes, says Swofty |
| Cars of 2016 to 2024 | The game's cars stand in | Needs packs under names that no longer exist | Yes, season packs |
| Career for two, 2016 to 2026 | Yes, outside the game | Yes, outside the game. Inside it is listed as future work | Yes, inside the game |
| Real drivers of the year | In F1 Co-op and on its live board | On the cars | On the cars |
| Contracts and upgrades | Yes | Yes, with more: practice programmes, rivals, a driver market for the AI | Yes, the game's own |
| Connecting | Invite code, no open port | One open port at the host | Account at Swofty |
| A result counts when | Both PCs agree, or you accept it | One player reports it | Not looked at |
| Content check | Reads both PCs and names what differs | Yes, and can fix it | Yes, and installs it |
| Licence | AGPL | AGPL | Since 17 November 2026 only for noncommercial use |

**What we took from F1 Multiplayer:** the ideas named above, and the numbers listed in [THIRD_PARTY.md](THIRD_PARTY.md). **What we didn't:** everything that works inside the game. **From today's Swofty Launcher** we can't take code, because its licence doesn't fit ours.

The mention of Swofty in F1 Co-op stays an optional choice that was already there. F1 Co-op then hands over to that program and says that it runs without the anti-cheat. It is off in every new career.

## What blocks the original goal

1. **EA's anti-cheat and terms.** Without EA's permission there is no allowed way to show other cars in a shared race. No amount of programming changes that.
2. **Rights.** The cars and liveries of 2016 to 2024 belong to teams and to Formula 1. We found no pack for F1 25 whose maker shows permission.

It would open up if EA allowed cosmetic mods, or added older cars itself.

## What we couldn't find out

- Everything marked "uncertain" above. A real session with two PCs answers most of it.
- The mod sites and EA's forum refuse automatic visits, so we read those only through search results.
- With the older telemetry format, the 2026 cars reportedly come under other numbers (220 to 230). F1 Co-op understands them now, but nobody saw that here in the game.
- EA's patch notes of 13 November 2026 say telemetry can be limited for offline and underage accounts, without saying what.
