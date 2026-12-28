# Telemetry and the two-PC check

**No live race has been verified.** These listeners consume the game's own local telemetry. They never start the game, relay race traffic, modify a setting or install a mod. There is no supported historical multiplayer adapter here. For a live check, use a fresh, **invite-only** Online Custom lobby in a clean, officially launched game. Keep anti-cheat enabled.

## Check Melbourne independently of the companion server

1. On both PCs, record the current UDP settings. In the game's telemetry menu, enable UDP directed to `127.0.0.1`, port `20777`, broadcast off, format **2026**. Keep online names off. Leave any existing telemetry privacy restrictions in place. Close other listeners on this port. [EA explains how to select the output format](https://forums.ea.com/blog/f1-games-game-info-hub-en/ea-sports%E2%84%A2-f1%C2%AE25-2026-season-pack-udp-specification/12187347).
2. The host invites the guest to an unranked, private 2026 Australian GP. Select the normal Melbourne layout, official F1 cars and realistic performance with equal performance off. Use the same AI difficulty throughout. Fill the grid to 22 entries. For the Williams check, take Albon's seat (#23) on the host and Sainz's (#55) on the guest. If the game cannot provide the requested seats, preserve the diagnostic and stop. A custom number, changed AI identity or missing entry is a mismatch.
3. During a separate test session with both cars on the track, run the matching command below from the extracted folder. The probe waits up to 30 seconds for a session and participants packet. It exits after a single snapshot. With a custom local port, add `--port N`.

   **Host**

   ```powershell
   python -m companion.udp_cli --probe --year 2026 --out host-grid.json
   ```

   **Guest**

   ```powershell
   python -m companion.udp_cli --probe --year 2026 --out guest-grid.json
   ```

4. Compare the two local files privately. Check `matches`, empty `issues`, identical formula, AI, track, session type, format, active car count and car list. A probe cannot confirm invite privacy or that both PCs share a running race. Verify both cars can see each other move, both finish screens agree, and the models and liveries are right on both PCs. Both friends must confirm there was no disconnect, AI takeover or restart. If either driver doubts a result, leave it unapproved.
5. To collect a result, close the probe and start the companion capture on both PCs **before** the next competitive session. Keep it running through the finish screen. Restore your original UDP settings from step 1 after the test, including after an interruption. Only changes you manually made need to be reverted. The tools do not write to the game or its saves.

For the 2025 opener use `--year 2025` and 20 entries. Probe without `--year` to see the raw redacted inventory without a pass/fail verdict. With a career plan, use `--probe --plan plan.json` instead to compare that year's track and roster. A checked probe returns 0 for a matching grid, 1 for mismatches with diagnostics saved, or 2 for errors including a timeout. The export excludes packet names, network IDs, session UIDs, personal paths, invitation secrets and raw packet contents. Do not send raw UDP files, setup files or credentials with the diagnostic.

## Standalone capture and comparison

Each attempt has a fresh plan shared by both players. Supply the actual plan from the career, including the complete roster. The JSON must contain exactly `context` and `roster`. Context has `career`, `year`, one-based `round`, `session`, positive `attempt`, and EA `track`. Each roster key is a stable driver identity. The two human keys are `host` and `guest`. Entries have integer `team`, integer `number`, boolean `human` and, for the stock career's AI, the expected EA `driver_id`.

Run one capture per PC per attempt. Enter the comparison command privately where both files are available. These commands do not update a save.

```powershell
python -m companion.udp_cli --local host --plan plan.json --format 2026 --out host-report.json
python -m companion.udp_cli --local guest --plan plan.json --format 2026 --out guest-report.json
python -m companion.udp_cli --compare host-report.json guest-report.json --plan plan.json --format 2026
```

Reports include the plan, local session UID, role, settings, per-car evidence and classification. They are private between the two players. Use a new output file for every attempt. A comparison can also read **explicitly marked simulations** and identifies their source. It cannot certify provenance. The stock career rejects simulations.

## Packet interpretation

Source specifications are EA's [F1 25 v3 PDF](https://forums.ea.com/t5/s/tghpe58374/attachments/tghpe58374/f1-games-game-info-hub-en/61/4/Data%20Output%20from%20F1%2025%20v3.pdf) and [2026 Season Pack v1.2, Season 8 PDF](https://forums.ea.com/t5/s/tghpe58374/attachments/tghpe58374/f1-games-game-info-hub-en/61/10/Data%20Output%20from%20F1%2025%202026%20Season%20Pack%20%28Season%208%29.pdf). See the packet definitions, active-car FAQ and ID appendices, especially 2026 pp. 2, 4–6, 9–10, 12–13, 22 and 25–29.

| Version 1 packet | 2025 bytes | 2026 bytes | Use |
|---|---:|---:|---|
| 1 — session | 753 | 926 | Track, formula, race distance, spectator state, network, mode, weekend order, AI, equal performance |
| 2 — lap | 1,285 | 1,399 | Active or terminal status by vehicle index, including sparse indices |
| 4 — participants | 1,284 | 1,470 | 22 × 57 or 24 × 60 byte records, human flags, number, team and driver IDs |
| 8 — classification | 1,042 | 1,134 | Position, laps, start grid, status, reason, best lap, race time, penalty seconds and count |

- Each 29-byte little-endian header must agree on format, game version, local car and local UID across the captured attempt. Each PC can have a different UID and car ordering. Team and car number identify the planned seat. Network human driver sentinels are 255 in 2025 and 65535 in 2026. Driver, team and network IDs are all 16-bit in 2026. The collector detects a changed participant or network ID locally and strips network IDs and game names from output. Unknown AI IDs cannot enter a stock career. The appendix does not identify Ryo Hirakawa. Rafael Câmara's ID alone establishes no stock F1 seat.
- Only Online Custom (7), network enabled, equal performance off and the intended stock formula pass. Formula 0 is used for 2025 and 13 for 2026. Playing the 2025 season with 2026 packets is supported by the parser. Season 2026 and Madrid require 2026 packets.
- Use Short or One-Shot Qualifying. Only a **complete** terminal classification can count. A lone Q1, Q2, SQ1 or SQ2 cannot set the grid. Race codes 15 and 16 are interpreted as sprint and main race only when the reported weekend includes a preceding sprint shootout and the two races in order. This mapping is an inference from EA's session codes. A simple race is code 15. A complete qualifying result packet in multiplayer and the actual sprint weekend structure still need live confirmation.
- Packet 8 is the source of final position. Time in milliseconds excludes penalties. Record penalty seconds separately and preserve the game's final order, avoiding a second application. A DNF, DSQ, unclassified entry or retirement remains visible. Inactive, skipped, simulated, contradictory or missing classifications stop acceptance. Both players' results and evidence must agree exactly after rounding race times to milliseconds. Races with fewer winner laps than scheduled require review.
- Treat missing packets as missing evidence. The collector requires session and lap information within 3 seconds of classification and participants within 11 seconds, measured in session time. These conservative limits and exact agreement may reject valid sessions. UDP delivery is lossy. EA documents a single final race packet and does not guarantee a final qualifying packet. Packet loss, an unannounced takeover between participant updates or a forged local stream cannot be ruled out. Both finish-screen confirmations matter. If either capture fails, retain diagnostics, restart together with a fresh attempt and capture both PCs again. Do not substitute AI, a replay or a manual single-player result.

## Evidence

Run `python -m unittest companion.test_telemetry -v`. The tests use synthetic datagrams, actual Windows loopback sockets and subprocesses. They cover the two official layouts, both stock opening grids, differing session IDs and vehicle order, loss, corrupt/truncated input, duplicates, conflict, inactive seats, penalties, terminal results, wrong formula and changed human identity. A synthetic weekend test runs qualifying and a race through the host's normal approval and SQLite storage path, reloading after each action. Williams scored 6 + 4 points and advanced to round 2 on all three tested season/packet combinations (2025/2025, 2025/2026, 2026/2026). These fixtures provide no live on-track evidence.

One optional regression reads all five existing [upstream captured packets](https://github.com/derprofi1313/f1-multiplayer/tree/a8566836b08123a34c6b6be01ec9a1df40395f68/packages/core/tests/udp-2026) in place. It skips if the separate upstream checkout is absent. Those packets are excluded from the companion distribution. The recorded Melbourne qualification is offline (mode 4, formula 20), with one human, 21 reported active cars and 22 populated entries. Team 500 has #44 and #6, team 503 has #77 and #19, and team 509 has #88 and #94. The fixture puts #33 with #3 and #26 with #55 before Spain. Car #30 is labelled BRAHMS. The expected opening lineup requires Kvyat alongside Ricciardo and Verstappen alongside Sainz, before the [2016 Spanish GP move](https://www.formula1.com/en/latest/article/red-bull-replace-kvyat-with-verstappen.6hAlkqFP5IySZlBf9JOVrY). Its simulated race has UID zero. The separate DNF file contains a terminal damage classification. The captures therefore fail as evidence of matching two-player historical play.
