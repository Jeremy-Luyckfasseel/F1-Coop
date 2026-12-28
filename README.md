# F1 Co-op

An F1 career for two friends on two PCs, from 2016 to 2026, driven in F1 25. You each pick a seat, in the same team or as rivals. F1 Co-op keeps the career: calendar, points, contracts, upgrades and saves. There is no server. One of you hosts, the other connects straight to that PC.

[What is tested and what isn't](STATUS.md)

## Set it up

Do this on both PCs, with the same zip.

1. Unzip `F1-Coop-1.2.0.zip` anywhere and open **F1 Co-op.cmd**. Windows may ask about the network the first time. Allow it, or your friend can't connect.
2. Not in the same house? Install [Tailscale](https://tailscale.com/download) (free) and sign in, each with your own account. On the host's PC, open the [machine list](https://login.tailscale.com/admin/machines), choose **Share** next to that PC and send the link to your friend.
3. One of you starts a career and sends the invite code. The other pastes it under **Join your friend**.
4. Close F1 25 and choose **Turn on telemetry** on the Race weekend page. That's how F1 Co-op reads your results. In Settings you can restore the game's own setting.

## Play a weekend

1. The Race weekend page says who drives what, where, and which sessions are left. Set up the same session in the game.
2. Drive. When the results screen appears on both PCs and they match, the result counts by itself.
3. If they don't match, or one PC missed it, the page shows both and one of you accepts the other's. You can also type a result in.

**Restart race**, or Ctrl+Alt+R while you drive, asks your friend. When they say yes, both PCs close F1 25 and start it again, and nothing from the unfinished race counts. That takes about a minute. With Swofty Launcher you press Play there yourself. In Settings you can agree to every restart automatically. Don't save in the middle of a session, because the game would continue from there.

Some circuits aren't in F1 25, such as Sochi and Sepang. Agree on another circuit, simulate the weekend or leave it out.

## Contracts

Before the first qualifying you both pick any seat: the same team or different ones. After that it depends on what you chose when you started the career.

- **Teams make offers and can drop you.** Around the summer break, teams offer you a contract for next year of 1, 2 or 3 seasons. With 1 year you choose again every season. When your friend has a team, that team also talks to you, so you can drive together. If you finish more than 2 places below the team's goal on average, the team drops you after the last race. The Contracts page warns you while you're at risk. Then you pick another team that wants you. There is always at least one. Leaving a longer contract early costs money.
- **Pick any team every year.** You both choose freely before each season and can't be dropped.

## The cars of each year

| Years | In the game |
|---|---|
| 2025 and 2026 | The game's own cars and drivers. |
| 2017 to 2024 | The 2025 cars stand in. An Alpine counts as the Renault of 2019, and so on. |
| 2016 | The 2026 cars stand in, because 2016 also had eleven teams. A Cadillac counts as the Manor. |

2016 and 2026 need the 2026 Season Pack on both PCs.

This is free and uses the unchanged game: you meet in a private lobby with AI. The calendar, drivers, points and pace order in F1 Co-op are those of the real year. The cars you see on track aren't.

**The drivers.** The game puts its own names on the AI cars, and nothing free changes that in a shared lobby. F1 Co-op gives every car the driver of that year, so results, tables and news have the 2018 drivers in 2018. While you drive, the **Live board** on the Race weekend page shows them too. **Keep it on top of the game** puts it in a small window above F1 25. For that, set the game to windowed fullscreen, and turn off the game's own list in its on-screen display settings if you like.

**Upgrades** change your team's pace in F1 Co-op: simulated sessions, team goals and offers. The game's own cars never change, so for real races F1 Co-op can suggest an AI level each round. You still set it in the game yourself, and you can ignore the suggestion. Fill in the level you usually race at. A better car means slower AI, a worse car means faster AI. It's an estimate.

**The real old cars** need [Swofty Launcher](https://launcher.swofty.net/) and its free season packs. The launcher can also put your upgrades on the 2025 and 2026 cars as weight. It starts F1 25 without EA's anti-cheat, which EA's terms don't cover. Driving alone is free, but racing together goes through its rooms, and one of you needs its paid Supporter access. We found no free way around that which works with today's version of the game. You choose the cars under **Car upgrades**.

## Your saves

Every click saves at once, and the friend's PC gets a full copy within seconds. After each session the host's PC also makes a backup. If the host's PC breaks, the friend chooses **Host it here** and sends a new code. You both keep your own driver. Everything is in `%LOCALAPPDATA%\F1Coop`, apart from the game's own saves, which F1 Co-op never touches.

## When something doesn't work

- **Your friend can't connect.** Both need the same version of F1 Co-op, and F1 Co-op has to be open on the host's PC. Check that Tailscale is on for both. An antivirus with its own firewall has to allow Python and TCP port 28516.
- **Results don't come in.** SimHub and wheel software often use the same telemetry port, and only one program gets the data. F1 Co-op names the program it finds. Close it, or let it forward the data to another port and fill that in under Settings.
- **Restart race can't close the game.** The game or Steam runs as administrator. Turn that off.
- **Anything else:** look in `errors.log` in the folder above.

## For developers

Windows and Python 3.15, no packages.

```powershell
python -m coop
```

```powershell
python -m tests
```

```powershell
python tools/build.py
```

[AGPL-3.0-or-later](LICENSE). The zip contains the complete source, so whoever gets the app has it. [Other people's work](THIRD_PARTY.md), [where the season data comes from](SEASONS.md). Not connected to EA, Formula 1 or Swofty.
