# F1 co-op 2016–2026 · Windows test build

**The historical game mod is blocked.** This release contains a two-player career rehearsal, a stock-game telemetry companion and read-only compatibility tools. No 2016–24 grid can start in live mode. Stock 2025 and 2026 still require a test on two PCs. Team development changes rehearsal times only. Nothing here installs content into F1 25 or controls its multiplayer.

[Current status](STATUS.md) · [Season and circuit audit](SEASONS.md) · [Packs, rights and asset intake](CONTENT.md) · [UDP checks](UDP.md) · [Build, licenses and free source](UPSTREAM.md)

## First test together — one stock Melbourne race

Use this check to separate game and network availability from career synchronization. Stop on any mismatch. This is a **2026** control. Melbourne 2016 has a separate acceptance checklist below.

1. **Both** extract the same Windows x64 ZIP into a private, writable folder outside the game, Steam, OneDrive and stock saves. Open PowerShell in that folder. There is no installer. Use unmodified Steam or EA app copies, the official 2026 pack, anti-cheat on and disposable lobby settings. Note the original telemetry values. In F1 25 enable UDP, format 2026, 127.0.0.1, port 20777, broadcast off. Exit the game to save. Keep other telemetry listeners closed.
2. **Host** runs `.\coop.cmd scan --year 2026 --output host.json`. **Guest** runs `.\coop.cmd scan --year 2026 --output guest.json`. For EA app use the [manual profile](CONTENT.md#read-only-comparison-on-the-two-pcs). Exchange just the scans privately. Host runs `.\coop.cmd compare host.json guest.json --year 2026`. Resolve every blocker before the test. A match establishes only the scanned prerequisites.
3. **Host** starts F1 25 normally and creates an invite-only unranked custom lobby in the 2026 season. Choose Australia, dry weather, realistic performance, equal performance off, a short qualifier and a five-lap race if offered. Take Williams #23. **Guest** accepts the EA invitation and takes Williams #55. Fill the other seats with the year's AI. If the game cannot provide those settings or 22 proper cars, stop and record the missing option.
4. **Both** run their probe at the start of qualifying. Host uses `.\coop.cmd --probe --year 2026 --out host-grid.json`, guest uses `.\coop.cmd --probe --year 2026 --out guest-grid.json`. Compare `matches`, issues, car lists, equal performance and circuit. Verify the models and paint on both screens. Both drivers must see the other's movements on track in the same race. Check positions, penalties and statuses on both finish screens. Record any disconnect or AI replacement. See [UDP.md](UDP.md) for what the probe cannot prove. This test needs no companion server.
5. **Both** close the game and restore the telemetry values recorded in step 1 if ending the test. Retain the redacted scans and grid probes privately. Never send a profile, access key, raw UDP capture or save as a diagnostic.

## Host and guest setup

Use the following steps for a new disposable save. For remote use the two PCs need a private route to the host on TCP 28516, such as an existing routed private network between the homes. EA's invitation carries only the race. The companion provides no internet relay, NAT traversal or firewall configuration. If the PCs cannot reach one another, the game-only check above still works independently. Leave security settings intact. Do not expose this service publicly.

**Host** creates a folder with a new name. Run the first command once and the second whenever resuming. Keep the host terminal open. `--network` listens on all IPv4 interfaces. Omit it for localhost testing.

```powershell
.\coop.cmd new private\practice --mode rehearsal --year 2016
.\coop.cmd host private\practice --network
```

Open a second PowerShell in the same extracted folder for the host's driver.

```powershell
.\coop.cmd play private\practice
```

**Guest** receives only `private\practice\guest.key` via a trusted private channel. Save it as `guest.key` in the extracted folder. Substitute the host's reachable private address below. For two consoles on one PC, use 127.0.0.1 and the local path `private\practice\guest.key`.

```powershell
.\coop.cmd join HOST_PRIVATE_ADDRESS .\guest.key
```

The two keys are different random secrets. The host driver role is restricted to loopback. Keep the host key private. The console displays the free source offer. Enter `source` to download it. Both PCs and the save must have the same rules fingerprint, including the calendar, development data and scoring logic. Keep the original ZIP beside your backup. Commands below are typed **inside** a driver console.

### Drive the companion through one weekend

- Type `show` to refresh after your friend acts. Every edit targets a version. If a stale edit is refused, type `show`, check the round and retry only if still appropriate. `grid` lists both Williams seats and all AI. Before the first result either player can change seats, for example `seat ferrari 2`. Each seat number is 1 or 2. A collision is refused.
- For each rehearsal session, take turns in this order. Host enters `show`, `ready`. Guest enters `show`, `ready`, `simulate`. Host enters `show`, `simulate`, `review`, `approve`. Guest enters `review`, `approve`. Enter one command per line. Repeat for the race. Both should now see Bahrain on `show`. Use `standings`, `history 2`, `records` and `years` to inspect the save. Only the second approval commits the classification.
- At a missing circuit both enter the same `substitute 3` for Bahrain or `skip`, before readiness. Use the actual numeric ID from the season report. A substitute must be present on both stock scans. `cancel` withdraws a vote. Rehearsal also permits an explicit simulated weekend. Stock mode blocks all simulated reports. No automatic advancement on missing evidence.
- `unready` cancels a start before a report is in. Once either report arrives, a replacement requires both to enter `restart`, then both must ready again. A repeated track still has a separate round and attempt. Neither disconnection nor a single report advances a session.
- Between rounds in rehearsal, use `upgrade engine` or `upgrade aero`. Each team starts with four credits. Engine costs four for two rating units and aero costs two for one, capped at four levels each. Teams with a player earn two credits per race. A teammate shares the same budget. Up to four units carry into a team's next real baseline at one third of the previous benefit, rounded down. Timing uses estimated opening pace plus the fork's interpolated change from its first checkpoint (no 2026 checkpoints), simulated traffic and the previous grid. These are design assumptions. No actual car upgrade is applied.
- Both sign one-year contracts in winter. Try `sign williams 1` and `sign ferrari 2`. The console lists the next year's team IDs. Vacated teams retain development. A disappearing team needs a new seat choice. Players occupy physical team seats. The displaced historical drivers remain identifiable in the results history. Other seats follow historical changes. The model allows free negotiation and does not simulate native salary or buyout menus.

### Submit actual stock results

Create a **separate** save using `.\coop.cmd new private\stock --mode stock --year 2026`, then use `host`, `play` and `join` as above with its own keys. Recreate the verified lobby for a fresh attempt. Do not use a probe and a capture on the same port together.

1. Upload fresh inventory each weekend. Host uses `show`, `check host.json`. Guest uses `show`, `check guest.json`. Both inspect `show` and `grid`. Before each competitive session, host uses `show`, `ready`, guest uses `show`, `ready`.
2. **Both** enter `capture` before the qualifying session starts. Each capture listens on its own PC and saves a pending report before sending it. If upload fails, use `show`. If your side is missing and the attempt is unchanged use `submit pending-host-....json` or the displayed guest filename. A lost final UDP packet cannot be reconstructed.
3. Host and guest each enter `review` to refresh and inspect both classifications. Check them against the finish screens. Host uses `approve` first. Guest enters `review` again, then `approve`. If evidence disagrees, either driver was replaced or the game advanced too quickly, hold the session. Restart only by agreement. Repeat from readiness for the race, including any sprint sessions in the indicated order.
4. Check `history 2` and `standings`, then `leave`. Stop the server with Ctrl+C. Restart it and reconnect both consoles. Compare `show`, `standings` and `diagnostic` after both have joined. The two exports should agree on version, state and history. The data contain content hashes and build metadata. They omit secrets, local paths and game UIDs.

**Short year-change test.** To exercise the boundary without a full season create a stock save with `--year 2025 --round 24`. Use `.\coop.cmd backup private\boundary boundary.sqlite`, then `.\coop.cmd recover boundary.sqlite private\copy` and host the copy with its own new invitation. Use 2025 scans, Abu Dhabi and 20 entries. Finish the qualifying and race checks and sign both contracts. Check that the 2025 record survives, points reset and 2026 Australia has Audi and Cadillac in a 22-car grid. Scan again for 2026, check the stock lobby and drive the opener. This boundary has been exercised with synthetic packets. The actual year change still needs both PCs.

## Recovery and privacy

- Use `leave` to withdraw readiness. `quit` closes just that console. Rejoin with the same commands and use `resume` after restoring. If evidence is pending, the host keeps it for review. Server restart clears old consent. Stock scans without pending reports must be repeated after a restart. Missing or disagreeing reports never authorize a finish.
- `versions` lists recent saves. Only the host driver can type `restore 12 confirm` to intentionally branch from version 12. This clears pending evidence in the new head. The previous head remains a recoverable version. For an independent backup run `.\coop.cmd backup private\practice weekend.sqlite`. Recover with `.\coop.cmd recover weekend.sqlite private\recovered` using an unused directory, then use the new keys. Prefer a local disk. Do not sync the live SQLite database or copy it while active.
- No game files, Windows settings, anti-cheat configuration or stock saves are modified by the tools. If a run crashes, restore any game settings you changed manually. Before removing the extracted folder, keep a verified backup and your private save folder elsewhere. Never distribute a used folder. Share only the clean ZIP.

## Melbourne 2016 acceptance gate

Keep this pending until there is documented permission, no anti-cheat changes, free access for both drivers and compatible content. Inspect [the template](templates/2016/season.json) and [track gaps](SEASONS.md). Check 11 distinct historical team chassis and correct liveries on both PCs, 22 entrants including both Williams drivers, Hamilton and Rosberg at Mercedes, Manor, Palmer, Kvyat at Red Bull and Verstappen at Toro Rosso. Confirm the pre-2022 layout or explicitly agree to its substitute. Test pace and team upgrades under the controlled conditions in the audit. Drive qualifying and the short race together. Compare both classifications, restart and verify Bahrain and identical points. A name change, reskin, solo capture, simulated friend or automated replay does not pass this gate.

## Run the checks

Use `.\coop.cmd test` and `.\coop.cmd replay`. For the longer Python commands in the other guides, replace `python` with `.\runtime\python.exe` when using the portable build. The [build notes](UPSTREAM.md) explain the optional Rust checks.
