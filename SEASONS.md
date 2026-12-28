# What each year needs

**All two-PC checks are pending.** The following targets describe the career data. No year has passed an on-track art, roster, handling or shared-result check. See [content audit](CONTENT.md) for the rights and multiplayer blockers.

Run these in the release folder to inspect one season. The second command reads an inventory produced on that PC. Omit `--scan` to see the targets without any installation. The season command only prints data and cannot grant a live start.

```powershell
python -m companion.compat scan --year 2016 --output check-2016.json
python -m companion.seasons 2016 --scan check-2016.json
python -m companion.compat template --year 2016 --output intake-2016.json
python -m unittest companion.test_seasons -v
```

## Year-by-year evidence

Each year links to its official F1 race record. The **grid** column counts active targets before replacing two occupants with the players. **Pace** shows estimated early qualifying deficits from the quickest timed team, in percent. **Circuits** counts rounds with a matching normal-direction ID and nonempty local track folder on one Steam PC, build 26566308. An asterisk count flags how many of those require a substantially older layout. Availability in a private lobby remains untested.

| Year | Car geometry | Livery | Grid targets and changes | Estimated pace, first three | Circuits | Both PCs |
|---|---|---|---|---|---|---|
| [2016](https://www.formula1.com/en/results/2016/races) | Missing | Missing | 11/22 · Vandoorne, Kvyat/Verstappen, Ocon | Mercedes 0, Ferrari +0.60, Red Bull +1.52 | 18/21 · 4* | Pending |
| [2017](https://www.formula1.com/en/results/2017/races) | Missing | Missing | 10/20 · Manor gone, Giovinazzi/Wehrlein, Button, di Resta, Gasly, Sainz, Hartley | Mercedes 0, Ferrari +0.33, Red Bull +1.48 | 18/20 · 4* | Pending |
| [2018](https://www.formula1.com/en/results/2018/races) | Missing | Missing | 10/20 · Force India changes entrant at Spa | Ferrari 0, Mercedes +0.19, Red Bull +0.77 | 18/21 · 4* | Pending |
| [2019](https://www.formula1.com/en/results/2019/races) | Missing | Missing | 10/20 · Albon/Gasly at Spa | Mercedes 0, Ferrari +0.33, Red Bull +1.01 | 18/21 · 4* | Pending |
| [2020](https://www.formula1.com/en/results/2020/races) | Missing | Missing | 10/20 · Hülkenberg, Russell, Aitken, Fittipaldi | Mercedes 0, Red Bull +1.21, Racing Point +1.46 | 11/17 · 2* | Pending |
| [2021](https://www.formula1.com/en/results/2021/races) | Missing | Missing | 10/20 · Kubica at Zandvoort and Monza | Mercedes 0, Red Bull +0.05, McLaren +0.66 | 18/22 · 1* | Pending |
| [2022](https://www.formula1.com/en/results/2022/races) | Missing | Missing | 10/20 · Hülkenberg/Vettel, de Vries for Albon | Ferrari 0, Red Bull +0.14, Mercedes +1.02 | 21/22 · 2* | Pending |
| [2023](https://www.formula1.com/en/results/2023/races) | Missing | Missing | 10/20 · de Vries, Ricciardo, Lawson | Red Bull 0, Ferrari +0.33, Aston Martin +0.53 | 22/22 | Pending |
| [2024](https://www.formula1.com/en/results/2024/races) | 2024 folder only | Unverified | 10/20 · Bearman in two teams, Colapinto, Lawson, Doohan | Red Bull 0, Ferrari +0.36, Aston Martin +0.43 | 24/24 | Pending |
| [2025](https://www.formula1.com/en/results/2025/races) | Stock files found | Stock, unverified | 10/20 · Lawson/Tsunoda, Doohan/Colapinto | McLaren 0, Red Bull +0.19, Ferrari +0.36 | 24/24 | Pending |
| [2026](https://www.formula1.com/en/results/2026/races) | Stock files found | Stock, unverified | 11/22 · Audi, Cadillac, Lawson, Tsunoda, Hirakawa, Câmara | Mercedes 0, McLaren +0.53, Ferrari +0.59 | 22/23 | Pending |

“Missing” means no verified authorized multiplayer package for that season on this machine. A 2024 model folder or telemetry ID alone does not establish a selectable 2024 F1 grid. For 2025 and 2026 a stock lobby may have a fixed roster different from the one requested. A launch or a successful hash comparison cannot settle this. Confirm identities against both screens and the two reports. Stock R&D effects have no authorized write interface in this build.

## Per-team intake

For **each** chassis below, the intake needs that year's geometry, the correct season livery with the two number variants, two driver identities and numbers, AI slots and a separately verified relative handling baseline. Preserve creator permission for multiplayer use. Chassis designations are identification targets. No meshes, sponsor marks, game handling data or year-specific alternate liveries are supplied. Standard year liveries are the target. Special event designs, sponsor changes, later aero packages and revised bodywork remain unverified.

[Season data](companion/data/seasons.json) stores the team, chassis, driver pairs, numbers, per-round changes and source timing URLs. The season command prints exact team keys, opening pairs and subsequent replacements by round. The intake command emits the required fields for each selected year.

| Year | Chassis required by entrant |
|---|---|
| 2016 | Mercedes W07 · Red Bull Racing RB12 · Ferrari SF16-H · Williams FW38 · McLaren MP4-31 · Haas VF-16 · Force India VJM09 · Renault R.S.16 · Toro Rosso STR11 · Sauber C35 · Manor MRT05 |
| 2017 | Mercedes W08 · Red Bull Racing RB13 · Ferrari SF70H · Williams FW40 · McLaren MCL32 · Haas VF-17 · Force India VJM10 · Renault R.S.17 · Toro Rosso STR12 · Sauber C36 |
| 2018 | Mercedes W09 · Red Bull Racing RB14 · Ferrari SF71H · Williams FW41 · McLaren MCL33 · Haas VF-18 · Force India VJM11 · Renault R.S.18 · Toro Rosso STR13 · Sauber C37 |
| 2019 | Mercedes W10 · Red Bull Racing RB15 · Ferrari SF90 · Williams FW42 · McLaren MCL34 · Haas VF-19 · Racing Point RP19 · Renault R.S.19 · Toro Rosso STR14 · Alfa Romeo C38 |
| 2020 | Mercedes W11 · Red Bull Racing RB16 · Ferrari SF1000 · Williams FW43 · McLaren MCL35 · Haas VF-20 · Racing Point RP20 · Renault R.S.20 · AlphaTauri AT01 · Alfa Romeo C39 |
| 2021 | Mercedes W12 · Red Bull Racing RB16B · Ferrari SF21 · Williams FW43B · McLaren MCL35M · Haas VF-21 · Aston Martin AMR21 · Alpine A521 · AlphaTauri AT02 · Alfa Romeo C41 |
| 2022 | Mercedes W13 · Red Bull Racing RB18 · Ferrari F1-75 · Williams FW44 · McLaren MCL36 · Haas VF-22 · Aston Martin AMR22 · Alpine A522 · AlphaTauri AT03 · Alfa Romeo C42 |
| 2023 | Mercedes W14 · Red Bull Racing RB19 · Ferrari SF-23 · Williams FW45 · McLaren MCL60 · Haas VF-23 · Aston Martin AMR23 · Alpine A523 · AlphaTauri AT04 · Alfa Romeo C43 |
| 2024 | Mercedes W15 · Red Bull Racing RB20 · Ferrari SF-24 · Williams FW46 · McLaren MCL38 · Haas VF-24 · Aston Martin AMR24 · Alpine A524 · RB VCARB 01 · Kick Sauber C44 |
| 2025 | Mercedes W16 · Red Bull Racing RB21 · Ferrari SF-25 · Williams FW47 · McLaren MCL39 · Haas VF-25 · Aston Martin AMR25 · Alpine A525 · Racing Bulls VCARB 02 · Kick Sauber C45 |
| 2026 | [Mercedes W17](https://www.formula1.com/en/teams/mercedes) · [Red Bull Racing RB22](https://www.formula1.com/en/teams/red-bull-racing) · [Ferrari SF-26](https://www.formula1.com/en/teams/ferrari) · [Williams FW48](https://www.formula1.com/en/teams/williams) · [McLaren MCL40](https://www.formula1.com/en/teams/mclaren) · [Haas VF-26](https://www.formula1.com/en/teams/haas) · [Aston Martin AMR26](https://www.formula1.com/en/teams/aston-martin) · [Alpine A526](https://www.formula1.com/en/teams/alpine) · [Racing Bulls VCARB 03](https://www.formula1.com/en/teams/racing-bulls) · [Audi R26](https://www.formula1.com/en/teams/audi) · [Cadillac MAC-26](https://www.formula1.com/en/teams/cadillac) |

## Circuit audit

I compared the 11 official race lists linked above with the calendar, the direction and track IDs on pages 25–27 of [EA's Season 8 UDP specification](https://forums.ea.com/t5/s/tghpe58374/attachments/tghpe58374/f1-games-game-info-hub-en/61/10/Data%20Output%20from%20F1%2025%202026%20Season%20Pack%20%28Season%208%29.pdf), and the installed `environment_package/tracks` directory. The reviewed fork had 238 rounds and 10 null track IDs. The revised table has **237 rounds, 30 sprints and 528 competitive sessions**. Of these rounds 193 have a candidate venue with no flagged major redesign, 21 have a known major difference and 23 have no matching layout. These are counts of rounds, so repeated circuits count twice. The audit does not certify trackside signage, resurfacing, kerb, pit, DRS or smaller corner changes.

| Year | Unmapped or absent by round | Major layout substitution by round |
|---|---|---|
| 2016 | 4 Sochi, 12 Hockenheim, 16 Sepang | 1 Melbourne, 5 Barcelona, 15 Singapore, 21 Abu Dhabi |
| 2017 | 4 Sochi, 15 Sepang | 1 Melbourne, 5 Barcelona, 14 Singapore, 20 Abu Dhabi |
| 2018, 2019 | 8 Paul Ricard, 11 Hockenheim, 16 Sochi | 1 Melbourne, 5 Barcelona, 15 Singapore, 21 Abu Dhabi |
| 2020 | 9 Mugello, 10 Sochi, 11 Nürburgring, 12 Portimão, 14 Istanbul Park, 16 Sakhir Outer | 6 Barcelona, 17 Abu Dhabi |
| 2021 | 3 Portimão, 7 Paul Ricard, 15 Sochi, 16 Istanbul Park | 4 Barcelona |
| 2022 | 12 Paul Ricard | 6 Barcelona, 17 Singapore |
| 2023–25 | None identified | None flagged |
| 2026 | 16 Sepang | None flagged |

- The older IDs 1, 18 and 28 are absent from this build's track list. The [2020 Sakhir race used the Outer Track](https://www.formula1.com/en/results/2020/races/1060/sakhir/race-result), so it cannot use the regular Bahrain ID 3. Keep the two 2020 Spielberg trips, the two 2020 Silverstone trips and the two 2021 Spielberg trips distinct by year and round. Reverse layouts 39–41 are excluded.
- Recheck the missing chicane at [Albert Park](https://www.formula1.com/en/latest/article/leclerc-vs-verstappen-part-iii-and-more-overtaking-what-to-watch-for-in-the.zNj8mPUrTqJ1FuK8zKZIm), the [Barcelona final sector](https://www.formula1.com/en/latest/article/circuit-de-barcelona-catalunya-to-feature-new-configuration-for-2023-spanish.6ZQgemg7eOlAJbBtu56PHE), the [Singapore stadium section](https://www.formula1.com/en/video/2023-singapore-gp-fp2-go-onboard-with-carlos-sainz-to-see-the-track-layout-changes-to-the-marina-bay-circuit.1777114545510001074) and [Yas Marina's changes](https://www.formula1.com/en/latest/article/formula-1-renews-abu-dhabi-grand-prix-contract-until-2030.4oNR96dTUunnErAiruurFd). The modern layouts are approximations even if both players have the same files.
- In the [final 2026 calendar](https://www.formula1.com/en/racing/2026), Madrid is round 14, ID 42. A nonempty Madrid directory was observed. Barcelona remains round 7, ID 4. There is no Saudi round, and the [Bahrain GP was held in Malaysia](https://www.formula1.com/en/results/2026/races/1308/bahrain/race-result). Use Sepang as the target for round 16. The normal Sakhir files do not satisfy that requirement.
- If a circuit is missing, agree on a substitute both scans support or both explicitly skip it. A rehearsal can use simulated sessions with both players' approvals. The stock path does not import synthetic classifications.

## Who is in the car

The catalog follows weekend entries and stand-ins. It assumes two allocated cars per team. It does not force historical practice accidents, withdrawals, DNS, engine penalties or disqualifications into a new career. One consequence is that [Sargeant's 2024 Melbourne car was withdrawn](https://www.formula1.com/en/results/2024/races/1231/australia/starting-grid), but its allocated seat is retained here. The players take the chosen seats after historical changes are applied. A stand-in cannot evict a player, and a displaced driver is not added as an extra car. One edited season may therefore differ from the history books.

For Melbourne 2016 the [qualifying entry list](https://www.formula1.com/en/results/2016/races/938/australia/qualifying) has Hamilton and Rosberg, Kvyat at Red Bull, Verstappen at Toro Rosso, Palmer at Renault and Manor present. The Williams pair occupy Massa #19 and Bottas #77. [The swap takes effect in Spain](https://www.formula1.com/en/latest/article/red-bull-replace-kvyat-with-verstappen.6hAlkqFP5IySZlBf9JOVrY). Check both starting screens and both final screens independently. The stored upstream solo packet is unsuitable as a reference grid.

Notable cases include Hartley's change from [#39 in Austin](https://www.formula1.com/en/results/2017/races/975/united-states/race-result) to [#28 in Mexico](https://www.formula1.com/en/results/2017/races/976/mexico/race-result). In 2018 the [FIA admitted a replacement Force India entry at Spa](https://api.fia.com/news/fia-approves-mid-season-entry-racing-point-force-india). Prior constructor points are excluded from subsequent rankings, while [the drivers keep their points](https://www.fia.com/file/72067/download?token=S5mo-Qbv). The companion keeps one Silverstone development lineage as a career convention.

For 2026 check [Lawson](https://www.formula1.com/en/results/2026/drivers/LIALAW01/liam-lawson) at Red Bull and [Tsunoda](https://www.formula1.com/en/results/2026/drivers/YUKTSU01/yuki-tsunoda) at Racing Bulls for rounds 12–14. The baseline pairings return for Baku. At Haas [Hirakawa #50](https://www.formula1.com/en/results/2026/races/1298/mexico/race-result) enters at Mexico and [Câmara #51](https://www.formula1.com/en/results/2026/races/1299/brazil/race-result) from Brazil [through the finale](https://www.formula1.com/en/results/2026/drivers/RAFCAM01/rafael-camara). Hirakawa lacks a verified stock UDP mapping. A driver ID elsewhere in EA's table also cannot establish that the driver is available for this particular car.

## Pace, rules and limits

The team inputs are the quickest qualifying laps across all phases from three early weekends per year. Each year's `qualifying` array links directly to the three official F1 tables. The rounds are 1, 2 and 3, except in 2020 when they are 1, 3 and 4. I checked the 336 team samples against the 33 linked tables. For each weekend compute the percentage deficit against the quickest team, then take the median of those three deficits. In [Australia 2016](https://www.formula1.com/en/results/2016/races/938/australia/qualifying), for example, the inputs are 83.837 s for Mercedes and 85.458 s for Williams. The other two samples are [Bahrain](https://www.formula1.com/en/results/2016/races/939/bahrain/qualifying) and [China](https://www.formula1.com/en/results/2016/races/940/china/qualifying). These produce an estimated 1.607% Williams gap. The rehearsal rating is the nearest integer to 94 minus eight times the percentage gap, floored at zero. This scale is an assumption. Three weekends mix driver quality, weather, track evolution and elimination effects. They do not measure race fuel pace, in-season development or actual F1 25 handling.

Any permitted handling adapter would need identical before-and-after tests on both PCs. Use equal performance off, fixed assists, weather, setup, fuel, tyres, AI difficulty and track conditions. Compare at least three repeated five-lap runs per car with the same driver, remove invalid and out laps, compare median clean times and run a control with no upgrade. Verify teammate and AI effects separately. Log each PC's version, matching hashes, measured deltas and spread. No handling adapter or measured in-game delta is supplied.

- The 2016 [elimination format](https://www.formula1.com/en/latest/article/f1-set-for-new-elimination-style-qualifying-format.BtpcUKUqCoI9qniCjY9Vt) used 22/15/8 slots for the first two weekends. From [China](https://www.formula1.com/en/latest/article/qualifying-officially-reverts-to-previous-format-for-china.21asqvgjEvAjMKGglpAjKq) use 22/16/10, then 20/15/10 in 2017–25 and 22/16/10 in [2026](https://www.formula1.com/en/results/2026/races/1279/australia/qualifying). The companion records final qualifying classifications. These cut counts describe the intended sessions. It cannot impose timed knockouts or the original tyre rules in a custom lobby.
- In [2021](https://www.formula1.com/en/results/2021/races/1072/great-britain/sprint-results) the sprint paid 3/2/1. [From 2022](https://www.formula1.com/en/results/2022/races/1109/emilia-romagna/sprint-results) it pays 8 through 1. The sprint set the race grid in 2021–22, with pole credited to the sprint winner in 2021 and the qualifier in 2022. The 2023 race qualifying ran first, followed by sprint qualifying and the sprint. Since 2024 the sprint sessions precede race qualifying. Both have independent grids. See [F1's sprint history](https://www.formula1.com/en/latest/article/the-beginners-guide-to-the-f1-sprint.55yJBEiF7vYkZEwSV9lZJ9) and [2026 schedule](https://www.formula1.com/en/latest/article/formula-1-and-fia-announce-2026-sprint-calendar.3PyLPAazrBNe8kQIS3wOfY).
- Full race points are 25/18/15/12/10/8/6/4/2/1. The fastest valid lap adds one for a top-ten finisher [in 2019–24](https://www.formula1.com/en/latest/article/from-fastest-lap-to-increased-rookie-running-7-rule-changes-you-need-to-know.pgdSMDnDyv1aJUgtcKPp6). The helper implements [2021 half points](https://www.fia.com/sites/default/files/formula_1_-_sporting_regulations_-_2021_-_iss_12_-_2021-11-11.pdf#page=5), the [2022 suspension condition](https://www.fia.com/sites/default/files/formula_1_-_sporting_regulations_-_2022_-_iss_4_-_2022-02-18.pdf#page=5) and the [tiered reductions](https://www.fia.com/sites/default/files/fia_2024_formula_1_sporting_regulations_-_issue_4_-_2024-02-13.pdf#page=6). A completed short game race uses its scheduled game length. The helper requires evidence of the year-specific minimum laps when scoring reduced distances. Shortened live events are held for review. Both players must check the finish screen, classification, penalties, laps and eligibility, including any late retirement classified by the stewards. The tool treats only a finished status as points-eligible.
- Points ties use race finish countback, then qualifying countback [in 2026 under A2](https://api.fia.com/system/files/documents/fia_2026_f1_regulations_-_section_a_general_provisions_-_iss_02_-_2026-02-27.pdf#page=9). There is no automated FIA discretion for [earlier exact ties](https://api.fia.com/system/files/documents/fia_2025_formula_1_sporting_regulations_-_issue_5_-_2025-04-30.pdf#page=6). A shared finishing position or inconclusive evidence needs adjudication before recording a unique winner.
