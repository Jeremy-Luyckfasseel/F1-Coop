# Which seasons can we race?

**No permitted free route to a live Melbourne 2016 grid was verified.** A year can pass only after both computers show the right cars, paint, drivers and relative pace in one private race with anti-cheat intact. This is still pending for every season. Stock 2025 and 2026 are candidates for the paired check in [UDP.md](UDP.md).

## What the sources establish

- The [Classic Seasons author's withdrawal notice](https://www.overtake.gg/downloads/f1-classic-seasons-2016-to-2024-swofty-addon-not-available-anymore.88117/updates) identifies an asset permission problem. No withdrawn release was fetched. The reviewed fork expects `swofty.classic-seasons` and `swofty.classic-seasons-2016`. The current products have different IDs, dependencies and capabilities.
- [Swofty 1.10.104](https://launcher.swofty.net/releases/1.10.104.html) groups seasons with separate livery packs. The [2016 catalog entry](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2016) describes 11 teams, 22 drivers, Manor, era chassis and handling, imitation sponsors, 21 rounds and three optional track add-ons. It advertises Grand Prix and Time Trial. [The companion livery listing](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2016-real) describes authentic branding. The two public listings give no license for multiplayer use or redistribution of the full assets. Credits for specific components do not settle that question.
- Swofty's [1.11 announcement](https://launcher.swofty.net/news/1.11.0.html) advertises access-controlled private rooms with add-ons and a LAN lobby. Its [1.12.10 notes](https://launcher.swofty.net/releases/1.12.10.html) mention a Supporter path and an invited guest for the separate Co-op feature. The [safety guide](https://launcher.swofty.net/reference/safety.html) still says modded play disables anti-cheat and runs offline. The documents disagree. I found no confirmation that a free add-on session can preserve anti-cheat or that EA authorizes this route. No launcher, relay, downloaded DLL, entitlement workaround or multiplayer patch was used.
- [SERPs 2016](https://www.overtake.gg/downloads/f1-2016-season-mod-serps.86546/) remaps the modern grid, omits the historical drivers and explicitly excludes online modes. [2016 Cars for Career Mode](https://www.overtake.gg/downloads/f1-2016-cars-for-f1-25-career-mode.87752/) ports assets onto ten teams, leaving Manor out. Neither passes.
- [EA's F1 25 FAQ](https://www.ea.com/games/f1/f1-25/faq) lists the 2026 pack for unranked multiplayer and LAN. [EA's invitation guidance](https://help.ea.com/en/articles/f1/f1-25/how-to-cross-play/) covers friends and custom lobbies. The candidate across home networks is an invite-only, unmodified game lobby. Game traffic stays with the game. Confirm exact AI grid, team seats, realistic performance and telemetry separately on both PCs. A private companion connection proves none of them.

## Season inventory

The linked columns give the package versions returned by the public registry on 24 December 2026. All 18 were listed and marked approved, with no withdrawal flag at inspection. Only metadata was read. I did not verify download access, the contents of the archives or licensing. Each base listing declares native code, launcher 1.10.15 or later and `swofty.core >=0.2.13`. The separate branding package requires launcher 1.7.4 or later, the same core minimum and the indicated minimum base. Keep this dependency order when comparing an existing local inventory. No installation is requested.

The year links lead to the required team-by-team chassis, assets, opener and estimated qualifying gaps. The **geometry** and **livery** columns describe catalog candidates, with stock file presence for 2025–26. **Seats** are historical targets including the two replacements. **Pace** is an estimate from qualifying times, never a measured game effect. **Tracks** count races mapped to local track files, including repeated tracks and all listed layout differences. Exact per-round limitations are in [SEASONS.md](SEASONS.md).

| Year | Geometry / base | Livery / minimum base | Seats | Pace | Tracks on this PC | Major layout substitutions |
|---|---|---|---:|---|---:|---:|
| [2016](templates/2016/season.json) | [Era chassis 1.0.15](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2016) | [Real 1.0.7](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2016-real) / 1.0.9 | 22 | Estimate | 18/21 | 4 |
| [2017](templates/2017/season.json) | [Unverified 1.0.13](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2017) | [Real 1.0.7](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2017-real) / 1.0.9 | 20 | Estimate | 18/20 | 4 |
| [2018](templates/2018/season.json) | [Distinct cars 1.0.17](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2018) | [Real 1.0.8](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2018-real) / 1.0.12 | 20 | Estimate | 18/21 | 4 |
| [2019](templates/2019/season.json) | [Team chassis 1.0.19](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2019) | [Real 1.0.10](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2019-real) / 1.0.6 | 20 | Estimate | 18/21 | 4 |
| [2020](templates/2020/season.json) | [Team chassis 1.0.24](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2020) | [Real 1.1.12](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2020-real) / 1.0.9 | 20 | Estimate | 11/17 | 2 |
| [2021](templates/2021/season.json) | [Team chassis 1.0.21](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2021) | [Real 1.1.11](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2021-real) / 1.0.9 | 20 | Estimate | 18/22 | 1 |
| [2022](templates/2022/season.json) | [Custom chassis 1.0.22](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2022) | [Real 1.1.12](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2022-real) / 1.0.22 | 20 | Estimate | 21/22 | 2 |
| [2023](templates/2023/season.json) | [Team chassis 1.0.13](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2023) | [Real 1.1.10](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2023-real) / 1.0.13 | 20 | Estimate | 22/22 | 0 |
| [2024](templates/2024/season.json) | [Team chassis 1.0.11](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2024) | [Real 1.0.8](https://api.f1.swofty.net/v1/addons/swofty.swofty-seasons-2024-real) / 1.0.11 | 20 | Estimate | 24/24 | 0 |
| [2025](templates/2025/season.json) | Stock files | Stock, visual check pending | 20 | Estimate | 24/24 | 0 |
| [2026](templates/2026/season.json) | Season Pack files | Stock, visual check pending | 22 | Estimate | 22/23 | 0 |

All 2016–24 bases advertise parody branding. The separate "Real" packages remain unverified. A listed championship, a file hash or an optional 2024 vehicle directory does not establish a selectable historical grid. For 2016–24 we lack a permitted live interface for chassis, paint, entrants and historical AI pace. For **every** year we lack a verified permitted way to apply shared car upgrades in that private race. The companion never writes car data.

## Read-only comparison on the two PCs

Close the game after saving settings. From the extracted folder, the host and guest each run the corresponding command. The first run with `--year 2016` should confirm the historical block. Use `--year 2026` and fresh filenames for the stock check. Exchange only these reports privately. Run the third command on either computer with both files.

```powershell
python -m companion.compat scan --year 2016 --output host.json
python -m companion.compat scan --year 2016 --output guest.json
python -m companion.compat compare host.json guest.json --year 2016
```

- **Steam** uses the registry, library list and app manifest 3059520. Supply `--game-dir "D:\SteamLibrary\steamapps\common\F1 25"` to select another library.
- **EA app** users can copy [the private profile example](templates/ea-example.json), replace the sample executable path and numeric build, then run `python -m companion.compat scan my-profile.json --year 2026 --output ea-report.json`. Keep the profile local. The build selection is manual. Cross-store equivalence is unverified and the checker blocks a mismatched store or build.
- The scanner reads the UDP element in the game's local settings. Supply `udp_xml` if Documents is redirected. Manual fields are `telemetry`, `telemetry_enabled`, `telemetry_port`, `telemetry_loopback`, `installed` and `track_ids`. Manual statements cannot supply missing executable, car or circuit hashes. A session still has to deliver matching packets. Ports can differ across PCs.
- Supply existing add-on folders in `addons` in actual load order to audit them. The scanner compares versions, required ranges, resolved load-after patterns, conflicts, native flags, licensing declarations and recursive SHA-256 fingerprints of names and bytes. It recognizes numeric three-part releases and the fork's eight-digit hexadecimal build suffix. Unsupported schema or expressions fail closed. Add-ons, staged art or a detected launcher proxy block all live starts.
- The automatic inventory hashes the selected executable, team ERPs and track common ERPs. It checks for a `swofty` directory and local `version.dll`. It cannot certify a vanilla installation, detect every third-party file, verify ownership or detect all packs installed in other launcher libraries. Select those folders explicitly when auditing. Never use public matchmaking for this test.
- Reports contain versioned technical fields, hashes and allowlisted identifiers. Unknown manifest IDs are hashed. They omit paths, usernames, IP addresses, names of private add-ons, account data, keys and launch options. Never share the input profile. Files are created exclusively, so select a fresh output name after a change. A successful scan means inventory only. Compare exits 0 for matching stock prerequisites, 1 for blockers and 2 for input or I/O errors.

## Adapter evidence

`declarative-v1` reads schema-1 manifest compatibility fields, then follows the static content package through vehicle, vehicle package, livery, file-operation target, driver and AI-slot references. In a checkout the following read-only audit uses the fork's miniature metadata fixture. It should exit **1**.

```powershell
$mini = 'f1-multiplayer/packages/core/tests/fixtures/classic-seasons-mini'
python -m companion.compat audit "$mini/swofty.classic-seasons-2016" --support "$mini/swofty.classic-seasons" --year 2016
python -m companion.compat audit companion/fixtures/content/season --year 2016
```

The first audit counted 11 teams, 22 entries and 10 distinct AI profiles. Red Bull and Toro Rosso differ from the actual Australian opener. Manor shares a profile, and archive references are unavailable or incomplete. This is a reduced test fixture. It cannot prove how any complete pack behaves. The second audit exercises **synthetic** schema-1 manifests based on the published dependency metadata. It fails on missing static content. Actual current native registration, per-vehicle references, driver bindings, AI assignments, geometry and visual fidelity remain unknown. No native registration code is run.

## Original or authorized art intake

1. Copy the desired year's template folder into a private staging directory outside all game and launcher directories. Each row specifies the team, chassis, driver pair, timing baseline and required filenames. Provide one separate UV-mapped, self-contained GLB 2.0 mesh and one PNG texture per team. Include all eleven teams in 2016 and 2026 and all ten teams in each other year. Dedicated variations, race-specific branding and layout art still require separate visual review.
2. Enter each team's source, license and permission (`original` or `authorized-private-use`), its distinct 16-bit team ID below 65535 and an independent AI slot. These are intake identifiers unless confirmed by a permitted integration. Only use material you own or can lawfully use. Blank templates intentionally fail validation.
3. Run `python -m companion.compat validate private/2016 --year 2016` on your staging copy. To include its combined fingerprint and team IDs in a comparison report, set the private profile's `season_dir` to that folder. Stage only assets and their manifest. No tool copies them to the game.
4. The validator checks year and team coverage, driver pair, chassis, baseline, unique IDs, distinct file hashes, the first GLB primitive's vertex/UV accessor bounds and PNG container framing and CRCs. It rejects links and junctions in staged trees. It does not render files, evaluate imagery, decode compressed pixels or grant permission. Content passing the validator remains **blocked for multiplayer** until an authorized interface, actual profiles and paired on-track tests exist.
