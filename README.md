# F1 Co-op

An F1 career for two friends on two PCs, from 2016 to 2026, driven in F1 25. You each pick a seat, in the same team or as rivals. F1 Co-op keeps the career: calendar, points, contracts, upgrades and saves. The career is saved on the PC of whoever starts it, with a copy on the other.

[What is tested and what isn't](STATUS.md) · [Your first evening: the test on two PCs](TWO-PC-TEST.md) · [Why the real old cars aren't in it](MODDED-MULTIPLAYER-FEASIBILITY.md)

## Set it up

1. Unzip `F1-Coop-1.4.0.zip` anywhere and open **F1 Co-op.cmd**. If Windows shows a blue warning, choose **More info** and **Run anyway**: the zip isn't signed. From then on there is a shortcut on your desktop.
2. Choose **Start career**.
3. Choose **Make the zip for my friend** and send them that zip. They unzip it, open **F1 Co-op.cmd** and choose **Join career**. The invite is already in it.

That's all. You don't need an account, Tailscale or router settings. Both PCs find each other as soon as F1 Co-op is open on both. F1 Co-op also turns on the game's telemetry, so it can read your results. In Settings you can put that back.

**Updating?** Choose **Quit** in the old one first, then open the new one. Your careers stay. Both PCs need the same version: F1 Co-op says so when they differ, and the host can make a new zip for the friend.

## Play a weekend

1. The Race weekend page says who drives what, where, and which sessions are left. Set up the same session in the game. **Before you start** checks it while you do: the game itself, your friend's PC, and the lobby. It warns when the cars, circuit, sessions or settings aren't the ones this round needs.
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
| 2017 to 2024 | The 2025 cars stand in. |
| 2016 | The 2026 cars stand in, because 2016 also had eleven teams. |

2016 and 2026 need the 2026 Season Pack on both PCs.

This is free and uses the unchanged game: you meet in a private lobby with AI. The calendar, drivers, points and pace order in F1 Co-op are those of the real year. The cars you see on track aren't.

**Which car plays which team** is your choice, for 2016 to 2024:

- **By pace**, for new careers. The fastest team of the year gets the game's fastest car, so the order on track fits the year. The liveries don't: the Ferrari of 2018 can be a McLaren. When your upgrades take your team past another one, you get the faster car.
- **By name.** An Alpine is the Renault of 2019. It looks more familiar, but the order on track is today's. Careers from before 1.4.0 keep this until you both change it under **Car upgrades**.

**The drivers.** The game puts its own names on the AI cars, and nothing free changes that in a shared lobby. F1 Co-op gives every car the driver of that year, so results, tables and news have the 2018 drivers in 2018. While you drive, the **Live board** on the Race weekend page shows them too. **Keep it on top of the game** puts it in a small window above F1 25. For that, set the game to windowed fullscreen, and turn off the game's own list in its on-screen display settings if you like.

**Upgrades** change your team's pace in F1 Co-op: simulated sessions, team goals and offers. The game's own cars never change, so for real races F1 Co-op can suggest an AI level each round. You still set it in the game yourself, and you can ignore the suggestion. Fill in the level you usually race at. A better car means slower AI, a worse car means faster AI. It's an estimate.

**The real old cars** need [Swofty Launcher](https://launcher.swofty.net/) and its free season packs. The launcher can also put your upgrades on the 2025 and 2026 cars as weight. It starts F1 25 without EA's anti-cheat, which EA's terms don't cover. Driving alone is free, but racing together goes through its rooms, and one of you needs its paid Supporter access. We found no free and allowed way around that. [The whole story](MODDED-MULTIPLAYER-FEASIBILITY.md). You choose the cars under **Car upgrades**.

## Your saves

Every click saves at once, and the friend's PC gets a full copy within seconds (up to a minute through a public server, but a finished session right away). After each session the host's PC also makes a backup. If the host's PC breaks, the friend chooses **Host it here** and sends a new code. You both keep your own driver. Everything is in `%LOCALAPPDATA%\F1Coop`, apart from the game's own saves, which F1 Co-op never touches.

## How you two are connected

The race itself runs in the game's own lobby, on EA's servers. EA doesn't let other programs use those, so F1 Co-op makes its own connection for the career.

- **Finding each other:** both PCs leave short encrypted notes at [ntfy.sh](https://ntfy.sh) and the [Mosquitto test server](https://test.mosquitto.org), two free public message services. Cloudflare and Google tell each PC what its address looks like from outside.
- **The career:** goes straight from PC to PC if your routers allow it. If they don't, the Mosquitto server passes it on, which is a little slower.
- **Who can read it:** only your two PCs. Everything is encrypted with a key from the invite code. The services do see your internet addresses, like every website you visit, and your friend's PC sees yours.
- **If those services are down:** you may not be able to connect for a while, because nobody guarantees them. Nothing gets lost, and results wait until you're connected again.

## When something doesn't work

- **Your friend can't connect.** Both need the same version of F1 Co-op, and it has to be open on both PCs. The first time can take half a minute. If it still doesn't work, open **Other ways to connect** below the invite code.
- **Results don't come in.** SimHub and wheel software often use the same telemetry port, and only one program gets the data. F1 Co-op names the program it finds. Close it, or let it forward the data to another port and fill that in under Settings.
- **Restart race can't close the game.** The game or Steam runs as administrator. Turn that off.
- **It says your F1 25 is changed.** A mod or another launcher left something behind. In Steam, open the game's properties, **Installed Files**, and verify them. F1 Co-op only reads the game's files.
- **Anything else:** choose **Make a report** under Settings. It puts a zip on your desktop with what this PC saw, without your names or addresses. `errors.log` in the folder above has the details.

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

Compare the reports of two PCs:

```powershell
python -m coop.evidence first.zip second.zip
```

[AGPL-3.0-or-later](LICENSE). The zip contains the complete source, so whoever gets the app has it. [Other people's work](THIRD_PARTY.md), [where the season data comes from](SEASONS.md). Not connected to EA, Formula 1 or Swofty.
