# F1 Co-op

An F1 career for two friends on two PCs, from 2016 to 2026, driven in F1 25. You each pick a seat, in the same team or as rivals. F1 Co-op keeps the career: calendar, points, contracts, upgrades and saves. There is no server. One of you hosts, the other connects straight to that PC.

[What is tested and what isn't](STATUS.md)

## Set it up

Do this on both PCs, with the same zip.

1. Unzip `F1-Coop-1.0.0.zip` anywhere and open **F1 Co-op.cmd**. Windows may ask about the network the first time. Allow it, or your friend can't connect.
2. Not in the same house? Install [Tailscale](https://tailscale.com/download) (free) and sign in, each with your own account. On the host's PC, open the [machine list](https://login.tailscale.com/admin/machines), choose **Share** next to that PC and send the link to your friend.
3. Close F1 25. In F1 Co-op, open Settings and choose **Turn on telemetry**. That's how it reads your results. You can restore the game's own setting there too.

Then one of you starts a career and sends the invite code. The other pastes it under **Join your friend**.

## Play a weekend

1. The Race weekend page says who drives what, where, and which sessions are left. Set up the same session in the game.
2. Drive. When the results screen appears on both PCs and they match, the result counts by itself.
3. If they don't match, or one PC missed it, the page shows both and one of you accepts the other's. You can also type a result in.

**Restart race**, or Ctrl+Alt+R while you drive, asks your friend. When they say yes, both PCs close F1 25 and start it again, and nothing from the unfinished race counts. That takes about a minute. If the cars run through Swofty Launcher, you press Play there yourself. In Settings you can agree to every restart automatically. Don't save in the middle of a session, because the game would continue from there.

Some circuits aren't in F1 25, such as Sochi and Sepang. Agree on another circuit, simulate the weekend or leave it out.

## The cars of each year

| Years | In the game |
|---|---|
| 2025 and 2026 | The game's own cars and drivers, in a private lobby with AI. |
| 2016 to 2024 | Free season packs for [Swofty Launcher](https://launcher.swofty.net/). It starts F1 25 without EA's anti-cheat, which EA's terms don't cover. Racing together goes through the launcher's rooms, and one of you needs its paid Supporter access. |

Upgrades you buy change your team's pace in F1 Co-op: simulated sessions, team goals and offers. For 2025 and 2026 you can also put them on the real cars, with **Put upgrades on the cars**. That uses Swofty Launcher too.

## Your saves

Every click saves at once. After each session the host's PC makes a backup and the friend's PC gets a full copy. If the host's PC breaks, the friend chooses **Host it here** and sends a new code. You both keep your own driver. Everything is in `%LOCALAPPDATA%\F1Coop`, apart from the game's own saves, which F1 Co-op never touches.

Something wrong? Look in `errors.log` in that folder.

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
