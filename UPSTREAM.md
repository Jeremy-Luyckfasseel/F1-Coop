# Candidate review and source offer

The starting point is [F1 Multiplayer](https://github.com/derprofi1313/f1-multiplayer/tree/a8566836b08123a34c6b6be01ec9a1df40395f68), revision `a8566836b08123a34c6b6be01ec9a1df40395f68`. The freshly cloned default branch matched the requested revision byte for byte in Git before edits. I kept it local. Its [career guide](https://github.com/derprofi1313/f1-multiplayer/blob/a8566836b08123a34c6b6be01ec9a1df40395f68/docs/f1mp/news/career.md) describes the intended experience. Its [welcome post](https://github.com/derprofi1313/f1-multiplayer/blob/a8566836b08123a34c6b6be01ec9a1df40395f68/docs/f1mp/news/welcome.md) separates planned multiplayer invitations and shared native saves from the stand-in friend.

**Free corresponding source is included** in the portable folder and in `corresponding-source.zip`. An invited friend can type `source` at the console to receive that exact archive from the host. The server checks the allowlist and current contents before sending it. Keep the unpacked distribution intact. Put private settings and save folders outside the listed source files.

The companion is licensed under GNU AGPL version 3 or later. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY.md). Copyright for the original Swofty Launcher remains with Jacob Nardella (Swofty). Modifications here are dated 24 December 2026. The companion adapts the interpolation in `packages/core/src/league/lineup.rs` and uses only the development checkpoints from the pinned `seasons.json`. [The extractor](extract_development.py) regenerates them via Git. The new data and rules correct calendars, seats, track IDs and the older model's baseline. The executable distribution includes the independent Python source, data and tests. No Rust launcher, mod, proprietary game asset, packet capture, private profile or service credential is included. The separate optional Rust changes are supplied as a [source patch](team-id.patch) against the pinned checkout. The Python release runs without Rust or the upstream checkout.

## What actually runs in the candidate

| Path from the checkout | Effect and limit |
|---|---|
| `apps/launcher/src/career/{start,seats,actions}.rs` | Select or create a league and apply `Action::Seat`, through solo storage or a host action. Players choose which identity a slot replaces. |
| `packages/core/src/league/{mod,lineup}.rs`, `seasons.json` | Build yearly entries, substitutes, seat holders and pace. A seat in the original game box can differ from the actual driver for that round. The fork contains 238 rounds and 10 missing IDs. Compare [the audit](SEASONS.md). |
| `league/gamesync/{mod,identity,market,performance}.rs`, `careersync.rs`, launcher `career/gamesync.rs` | Read registry content, liveries, core drivers and AI slots. Build a deterministic add-on and enable it in the chosen profile. Preparation alone cannot prove game behavior. The mass model relies on Classic Seasons' slot offsets. Other handling coefficients are experimental. A missing year is a hard dependency. |
| `league/udp.rs`, launcher `career/{mod,actions}.rs` | Collect participant, timing, session and final data, queue reports and route them to a round. A simulated session can count. A one-sided report can reach `Action::Report`. The current companion instead requires two observations and two approvals. |
| `multiplayer/host/careers.rs` | Membership checks, optional base version, host application of actions, serializing a league and versioned saves. Old clients may omit the base version. The companion requires a version on every write. |
| `league/tests.rs`, `packages/core/tests/league_two_players.rs`, `multiplayer/testfriend.rs` | The 11-year test calls Simulate and NextSeason. The two-player integration uses generated reports. The stand-in exchanges control messages and counts datagrams. None proves two humans driving together. |

The fork advertises routes involving an online lock and a mod loader. Those were isolated from the work. I did not launch the game, loader, network relay or native helper, enable add-ons, download withdrawn files, or change anti-cheat. See [the authorization audit](CONTENT.md).

## Reproduce the optional Rust checks

Reviewed before running Cargo — the Rust 1.95.0 pin and components, workspace and crate manifests, Cargo.lock registry sources, core build script hashing the pipeline inputs, and launcher resource/news build script. The Node scripts include hook installation. No pnpm preparation, native build or launcher execution was needed. Only the pinned Rust toolchain, locked crate dependencies and standard Windows build tools are used for core testing. The pre-existing project includes third-party notices and the AGPL.

Run in PowerShell with Rustup and MSVC C++ Build Tools, from a **fresh separate directory containing the patch**. Leave an existing checkout and its changes intact.

```powershell
git clone https://github.com/derprofi1313/f1-multiplayer.git f1-multiplayer
Set-Location f1-multiplayer
git checkout --detach a8566836b08123a34c6b6be01ec9a1df40395f68
cargo test --locked -p swofty-core league
git apply --check ../team-id.patch ../windows-swap.patch
git apply ../team-id.patch ../windows-swap.patch
python ../rust_fixtures.py --fetch
cargo fmt --all
cargo fmt --all --check
cargo test --locked --offline -p swofty-core --no-fail-fast
cargo clippy --locked --offline -p swofty-core --all-targets -- -D warnings
Set-Location ..
python extract_development.py
```

The [first patch](team-id.patch) contains the functional changes before applying the pinned formatter. Rustfmt also corrected pre-existing style differences. The original parser returned 221 for team 477 and 244 for Hamilton's fixture team 500. The fix widens the 2026 team ID throughout reporting, retaining the 2025 one-byte field and its separate flag. The regression and real fixture cover both. Windows fixes retry transient locked edit-file replacements, test cache behavior against actual filesystem capabilities, isolate diagnostic fixtures from live EA logs and replace Unix test commands with a test child. The [second patch](windows-swap.patch) retries transient Windows sharing violations when renaming an update file and adds a test with a real, briefly exclusive Windows file handle. Nothing from this checkout needs to be installed in F1 25.

The clone omitted two sets of test data. The [track parity](https://github.com/Swofty-Developments/SwoftyLauncher/blob/v1.7.18/packages/core/tests/core_track_parity.rs) and [grid slider](https://github.com/Swofty-Developments/SwoftyLauncher/blob/v1.7.18/packages/core/tests/custom_grid_size.rs) test sources have the same Git blob IDs in the [original AGPL release](https://github.com/Swofty-Developments/SwoftyLauncher/blob/v1.7.18/LICENSE) and the reviewed fork. I used that tag's public text fixtures, including precomputed comparisons, and its declarative Custom Grid Size test inputs. The fixture script verifies a [pinned inventory](rust-fixtures.json). Only the explicit `--fetch` option requests missing files. It writes exclusively in the checkout, never over local changes. These inputs are absent from the portable archive. Do not copy these files to the game. The core suite includes optional cases that return early when no game directory was supplied. Test counts do not certify game-dependent cases.

## Windows companion build

Run `./build.ps1` from the extracted portable folder or with Python 3.15 in the source folder. The script fetches only the [official Python 3.15.2 x64 embeddable distribution](https://www.python.org/downloads/release/python-3152/) when missing and checks its published SHA-256. For an offline build place that archive in `dist/python-3.15.2-embed-amd64.zip` first. The runtime's `python315._pth` includes the parent folder for the packaged source. Its license remains in `runtime/LICENSE.txt`. The package uses the standard library, including [TLS pre-shared keys](https://docs.python.org/3.15/library/ssl.html#ssl.SSLContext.set_psk_server_callback) and [SQLite WAL](https://sqlite.org/wal.html). No pip packages are needed to play a rehearsal.

The build uses a fixed file list, timestamps, order and line endings. `SHA256SUMS.txt` covers the contents. To verify the source directly, run `python -m companion.release` with that verified runtime archive already present, then `python -m unittest discover -s companion -t . -v`, `python -m companion.replay`, `ruff format --check companion *.py` and `ruff check companion *.py` (expand the Python file names explicitly in PowerShell). Ruff 0.8.0 is a development tool only. Two optional tests read the pinned clone's existing telemetry and metadata fixtures if the checkout exists. The published Windows package omits those third-party captures.

After building, `python verify_portable.py` extracts the package into a new temporary directory and runs its own embedded Windows interpreter. It checks both consoles, verifies the source download, exercises a cold restart to Bahrain and feeds two separate loopback ports synthetic qualifying and race packets through the normal `capture` command. It writes one redacted rehearsal diagnostic in `evidence`. No game installation, raw game files or second PC are used.
