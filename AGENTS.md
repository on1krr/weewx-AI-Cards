# AGENTS.md — Guidance for AI Coding Agents Working on AI-Cards

## Project overview
- **Name:** AI-Cards (`weewx-AI-Cards`), a WeeWX v5 skin and Python extension.
- **Author:** Joe Greco · **License:** MIT (`LICENSE`).
- **Repository:** https://github.com/on1krr/weewx-AI-Cards (default branch `main`).
- **Canonical local checkout:** `/usr/local/src/weewx-AI-Cards` (local ext4, owned `jgreco:jgreco`).
- `README.md` documents user-facing install, configuration, and features. Keep it accurate when behavior or options change.

## Repository layout and hard boundaries
- `install.py` — `weectl` `ExtensionInstaller` with an **explicit `files` list**.
  - Whenever you add, rename, or remove a runtime file under `bin/` or `skins/AI-Cards/`, update `install.py` to match.
  - Intentionally **not** installed: `skins/AI-Cards/weewx.conf.snippet` (reference only), `README.md` (root), and all of `tests/`.
- `bin/user/ai_cards_extensions.py` — the **single canonical module source**. Installed to WeeWX's `bin/user/` by `install.py`.
  - **Never** place a duplicate `ai_cards_extensions.py` inside `skins/AI-Cards/` (a stray copy there caused deployment confusion before).
- `skins/AI-Cards/` — templates (`*.html.tmpl`, `includes/*.inc`), `skin.conf`, `css/AI-Cards.css`, `js/AI-Cards.js`, `js/celestial.js`, `favicon.ico`.
- `tests/` — offline regression suite. **Never** include `tests/` in `weectl` release tarballs or in `install.py`.
  - `tests/.test-deps/` is gitignored and downloaded on demand from PyPI.

## Workstation & filesystem gotchas (important)
- **`/home/jgreco` is NFS** from `192.168.1.22` with ownership squashed to **`nobody:nogroup`**:
  - Do **not** create or run git repositories under `/home/jgreco` (causes "dubious ownership" and permission failures).
  - Do **not** run `git config --global ...` — `~/.gitconfig` is `nobody`-owned and not writable by `jgreco`. Use repo-local `git config` only (already set: `user.name`, `user.email`, `core.sshCommand`).
  - Do **not** put SSH keys or `~/.ssh/config` in `/home/jgreco/.ssh` (they become `nobody`-owned mode 600, unreadable by `jgreco`).
- **Git push over SSH is preconfigured for this repo:**
  - `origin` = `git@github.com:on1krr/weewx-AI-Cards.git`
  - Key and fingerprint-verified `known_hosts` live inside `.git/ssh/` (never tracked by git).
  - Plain `git push` works non-interactively as user `jgreco` — do not run `git` as `sudo` in this repo.
- **`/tmp` is tmpfs (RAM)** — contents vanish on reboot. Use Python `tempfile` for scratch outputs, not hardcoded `/tmp` paths.

## Running tests
```bash
python3 tests/run_all.py          # all 5 suites, each in an isolated subprocess
python3 tests/run_all.py test_noaa_year.py test_noaa_month.py   # subset
```
- No WeeWX installation or `/etc/weewx` needed. Tests never modify system files.
- On first run (or after deleting `tests/.test-deps/`), `tests/bootstrap_deps.py` downloads SHA-256-verified **Cheetah3 3.2.6.post1** and **configobj 5.0.9** from PyPI plus a `cgi.py` shim (Python ≥ 3.13) into `tests/.test-deps/` (requires internet once).
- Test conventions:
  - `tests/_support.py` loads the module from `bin/user/ai_cards_extensions.py` (`MODULE_PATH`). Run tests against that path.
  - Module caches (`_NOAA_CACHE`, `_CELESTIAL_CACHE`) are module-level — use a fresh `load_ai_cards()` per test case for isolation (`FakeDB` already gives unique DB names).
  - Cheetah `#include` paths resolve relative to cwd at render time — render inside `prepared_skin()`.
  - `is_night_hour()` uses local TZ — check night-row assertions inside `tz(...)` with matching local timestamps.
  - `tests/` runs with `sys.dont_write_bytecode = True` so caches don't pollute the skin tree.
- `tests/diagnose_weewx_host.py` is **host-only** (not run by `run_all.py`). Run on a live WeeWX server only via `sudo python3 diagnose_weewx_host.py --config /etc/weewx/weewx.conf`.

## Domain and branding invariants (do not regress)
- **Original work only:** Palo Alto Weather-inspired card layout and palette only — no copied HTML/CSS/JS/text/assets.
- **Canonical names:** skin folder `AI-Cards`, `css/AI-Cards.css`, `js/AI-Cards.js`, module `user.ai_cards_extensions` (`AICardsExtensions`, `AICardsCheetahGenerator`, `$ai_cards`), report `[[AICardsReport]]`.
- **Masthead:** `Current, Forecast, Radar, History, Celestial, Loopdata, About` (`Loopdata` → `loopdata/index.html`).
- **Subpage pills:**
  - Forecast: `7 Day`, `Hourly`, `Alerts`, `Tides`.
  - Radar: `Radar`, `Models`.
  - History: `Graphs`, `Highs & Lows`, `Monthly`, `Yearly` (`Graphs` page also has Day/Week/Month/Year trend tabs linking `history*.html`).
  - Celestial: `Today` (default, `celestial.html`), `Sun`, `Moon`, `Planets`, `Stars`, `Satellites`.
- **Alerts & themes:** NWS alert banner on every page; theme toggle (`light`/`dark`/`auto`) persisted as `localStorage` key `ai_cards_theme`.
- **`skin.conf` `[Extras]` defaults:** `station_name = "Nab Lake Weather"`, `nws_office = "BOX"`, `nws_lid = "MAZ005"`, `nws_lid_desc = "Lowell-Middlesex MA"`, `tide_location_label` = Seavey Island string, `version` matching release.
  - Radar uses `K${Extras.nws_office}_loop.gif`, `nws_regional_radar_url` (`NORTHEAST_loop.gif`), and `CONUS_loop.gif`.
  - `nws_lid` / `nws_lid_desc` are **display-only** labels; forecasts and alerts come from `weewx-nws` using `[Station]` latitude/longitude. Do not reintroduce `weewx-forecast`.
- **Integrations:** `$nwsforecast` + `$nwsskin` (icons drawn by `weewx-nws` via `$nwsforecast.icon_sprite`/`icon()`), `$xtide`, and `$almanac` (`weewx-skyfield` / `weewx-celestial`). Guard celestial tags so missing tags/extensions degrade gracefully rather than raising Cheetah errors.
- **Sky-dome data:** `wxskyfield_stars.dat.gz` and `wxskyfield_lines.dat` are read at runtime from `weewx-skyfield`'s `bin/user` directory. **Do not commit/vendor them into this repo** (Hipparcos + Stellarium CC BY-SA 4.0; attribution is documented in `README.md`).
- **Hourly gating & caching:** `AICardsCheetahGenerator` regenerates `forecast_hourly.html`, `monthly.html`, and `yearly.html` only on the first report cycle of each local clock hour during daemon runs; manual `weectl report run` bypasses the gate. NOAA monthly/yearly queries fetch **1 query per month/year** (not per day) and cache results.

## Live WeeWX host rules (when instructing the user)
- Direct SSH from this workstation to the WeeWX server is not available — give the user commands to run manually.
- Always use plain **`sudo weectl extension install ...`** (as root), **not** `sudo -u weewx`.
- Manual report generation on host: `sudo weectl report run AICardsReport --config=/etc/weewx/weewx.conf` (never append `--epoch=$(date +%s)`), then restart if needed with `sudo systemctl restart weewx`.
- Leave `/etc/weewx/skins/AI-Cards.pre-deploy/`, `weewx-jag.sav*`, and `weewx-jag.hold` untouched.

## Release checklist (keep version numbers in sync)
1. Bump **all four** together:
   - `install.py` → `version="X.Y.Z"`
   - `skins/AI-Cards/skin.conf` → `[Extras] version = "X.Y.Z"`
   - `README.md` → `Current version` line
   - `changelog` → new top entry
2. Run `python3 tests/run_all.py` and confirm **5/5 pass**.
3. Verify `install.py` `files` list covers every intended runtime file in `bin/` and `skins/AI-Cards/` (except `weewx.conf.snippet`).
4. Commit and push `main`, then create and push an annotated tag:
   ```bash
   git push origin main
   git tag -a vX.Y.Z -m "AI-Cards vX.Y.Z"
   git push origin vX.Y.Z
   ```
5. Build a clean release tarball from committed package files only (never commit `.tar.gz` into git — attach it to the GitHub Release):
   ```bash
   git archive --format=tar.gz --output=/tmp/weewx-AI-Cards-X.Y.Z.tar.gz \
       HEAD install.py changelog README.md LICENSE bin skins
   ```
   Verify `install.py` is at archive root and contains no `tests/` or caches. Attach it on `https://github.com/on1krr/weewx-AI-Cards/releases/new` to tag `vX.Y.Z`.
