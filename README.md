# AI-Cards — WeeWX v5 Skin (`weewx-AI-Cards`)

An original, responsive card-based weather skin for **WeeWX 5**, inspired by the
layout clarity and color palette of the Palo Alto Weather site. All templates,
CSS, JavaScript, SVG charts, and page text are original — no third-party skin
assets or text are copied.

- **Author:** Joe Greco
- **Current version:** 0.3.4 (see [`changelog`](changelog))
- **License:** [MIT](LICENSE)
- **Default branding:** `Nab Lake Weather` (fully configurable in `skin.conf`)

## Pages and navigation

Every page includes a persistent **NWS alert banner** and a **Light / Dark / Auto**
theme toggle (saved in your browser's `localStorage` under `ai_cards_theme`).

Main masthead navigation:

**Current · Forecast · Radar · History · Celestial · Loopdata · About**

| Section | Pages (secondary pills) |
| --- | --- |
| **Current** | `index.html` — live station conditions (temperature with heat index/wind chill, humidity, dew point, wind & gusts, barometer, rain rate, solar radiation, UV index) plus NWS forecast summary and tide summary |
| **Forecast** | **7 Day** (`forecast.html`), **Hourly** (`forecast_hourly.html`), **Alerts** (`alerts.html`), **Tides** (`tides.html`) |
| **Radar** | **Radar** (`radar.html`: local NWS office loop `K<office>_loop.gif`, regional `NORTHEAST` loop, and `CONUS` loop), **Models** (`models.html`) |
| **History** | **Graphs** (`history.html` with Day / Week / Month / Year trend tabs: `history.html`, `history_week.html`, `history_month.html`, `history_year.html`), **Highs & Lows** (`statistics.html`), **Monthly** (`monthly.html` NOAA monthly summary), **Yearly** (`yearly.html` NOAA Annual Climatological Summary) |
| **Celestial** | **Today** (`celestial.html`, default), **Sun** (`celestial_sun.html`), **Moon** (`celestial_moon.html`), **Planets** (`celestial_planets.html`), **Stars** (`celestial_stars.html`), **Satellites** (`celestial_satellites.html`) |
| **Loopdata** | Links to `loopdata/index.html` (served if you install `weewx-loopdata` alongside this skin) |
| **About** | Station info plus installed/credited WeeWX extensions discovered via `weectl extension list` |

### Highlights

- **NWS forecasts and icons from `weewx-nws` itself** — uses `$nwsforecast` text,
  day/night periods, `icon_sprite()` / `icon()` drawn icons, and `$nwsskin`
  formatting helpers (rain-chance droplet, wind chips, wind/number formatting).
- **Night shading on the hourly forecast** — each hourly row is shaded using
  actual sunrise/sunset at your station's latitude/longitude, independent of
  NWS `isDaytime` flags (works at high latitudes and polar night).
- **NOAA monthly & annual summaries built for speed and clean alignment** —
  strict shared column specs, daily degree days, threshold/rain-day counts, and
  vector-mean wind direction. Fetches archive data in **one DB query per
  month/year** (not per day), caches completed periods, and regenerates
  `forecast_hourly.html`, `monthly.html`, and `yearly.html` only on the **first
  report cycle of each clock hour** during normal daemon runs (manual
  `weectl report run` always regenerates immediately).
- **History charts** — separate Solar (W/m²) and UV Index panels with independent
  scales and crosshair hover readouts, plus full-archive year/month selectors.
- **Six original Celestial pages** — powered by `$almanac` from `weewx-skyfield` /
  `weewx-celestial`, with guarded/cached lookups in `AICardsExtensions` and
  original SVG charts in `js/celestial.js` (analemma, sun arcs, lunar phase strip,
  sky dome with Hipparcos stars and constellation figures, satellite pass views).
  Celestial tags degrade gracefully to `N/A`/empty values if a tag or extension
  is unavailable.
- **Search-list & Cheetah extensions** in `bin/user/ai_cards_extensions.py`:
  - `user.ai_cards_extensions.AICardsExtensions` — provides `$ai_cards` helpers.
  - `user.ai_cards_extensions.AICardsCheetahGenerator` — configured in
    `skin.conf` `[Generators] generator_list`; handles the hourly report gates.

## Requirements

1. **WeeWX 5.x** installed with `weectl` (tested on Ubuntu LTS package layout;
   `weectl` also supports pip/venv installs automatically).
2. **`[Station]` latitude and longitude** set accurately in `weewx.conf` —
   NWS forecasts/alerts, celestial positions, and hourly night shading all use
   station coordinates.
3. **Companion extensions** (install these **before** installing AI-Cards):

   | Extension | Version target | Purpose | Project |
   | --- | --- | --- | --- |
   | `weewx-nws` | 6.1+ | NWS 7-day & hourly forecasts, CAP alerts, forecast icons, `$nwsskin` helpers (`$nwsforecast`) | [chaunceygardiner/weewx-nws](https://github.com/chaunceygardiner/weewx-nws) |
   | `weewx-xtide` | 3.x | Tide predictions (`$xtide.events()`); also requires the XTide `tide` binary and harmonics data on your system | [chaunceygardiner/weewx-xtide](https://github.com/chaunceygardiner/weewx-xtide) |
   | `weewx-skyfield` | 2.x | `$almanac` Sun/Moon/planet/star/satellite tags; also ships `wxskyfield_stars.dat.gz` and `wxskyfield_lines.dat` (read from `bin/user` for the sky dome) | [chaunceygardiner/weewx-skyfield](https://github.com/chaunceygardiner/weewx-skyfield) |
   | `weewx-celestial` | 9.10+ (optional alternative/complement) | Additional `$almanac` tags | [chaunceygardiner/weewx-celestial](https://github.com/chaunceygardiner/weewx-celestial) |
   | `weewx-loopdata` (optional) | current | Populates the **Loopdata** masthead link (`loopdata/index.html`); without it that one link will not resolve | [chaunceygardiner/weewx-loopdata](https://github.com/chaunceygardiner/weewx-loopdata) |

   Follow each extension's own README for `weectl extension install` commands and
   dependencies (e.g. Skyfield ephemeris files, XTide harmonics).

   > **Geographic note:** NWS forecasts and alerts come from `api.weather.gov` and
   > cover the United States and its territories. Outside NWS coverage, local
   > station/history pages still work, but NWS forecast/alert pages will be empty.

## Installation (`weectl`)

> **Run `weectl` with plain `sudo` (as root)** — e.g. `sudo weectl extension install ...`.
> Do **not** use `sudo -u weewx` for `weectl extension install`, and do run
> `git clone` as your normal user (not root).
>
> **Tip for `git clone`:** clone onto a normal local filesystem owned by your
> user. On NFS mounts that squash file ownership to `nobody:nogroup`, git will
> refuse to run with *"dubious ownership"* or permission errors.

### Option A — Install directly from GitHub

Installs the latest `main` branch archive:

```bash
sudo weectl extension install https://github.com/on1krr/weewx-AI-Cards/archive/refs/heads/main.tar.gz
```

(Or use a tagged release asset URL such as
`.../releases/download/v0.3.4/weewx-AI-Cards-0.3.4.tar.gz` once a release is published.)

### Option B — Clone and install from a local checkout

```bash
git clone https://github.com/on1krr/weewx-AI-Cards.git
cd weewx-AI-Cards
sudo weectl extension install .
```

### What `install.py` does

- Copies `bin/user/ai_cards_extensions.py` into WeeWX's user module directory
  (typically `/etc/weewx/bin/user/` on Ubuntu package installs).
- Copies the `skins/AI-Cards/` runtime files (templates, includes, CSS, JS, favicon,
  `skin.conf`) into WeeWX's skins directory (`/etc/weewx/skins/AI-Cards/`).
- Adds this stanza under `[StdReport]` in `weewx.conf` (without hardcoding
  `HTML_ROOT`, so it inherits `[StdReport]` `HTML_ROOT` by default):

  ```ini
  [StdReport]
      [[AICardsReport]]
          skin = AI-Cards
          enable = True
  ```

It does **not** overwrite your `[Station]` coordinates or companion-extension
sections, and `tests/` is never installed onto WeeWX.

## Post-install configuration

Edit `/etc/weewx/weewx.conf` to verify the companion settings below.

### 1. NWS (`weewx-nws`)

`weewx-nws`'s installer normally creates `[NWS]`, `[[nws_binding]]`, and
`[[nws_sqlite]]` for you. Make sure `User-Agent` identifies your site with a real
contact address (NWS API requirement):

```ini
[NWS]
    data_binding = nws_binding
    User-Agent = "MyWeatherSite (your-contact@example.com)"
```

### 2. XTide (`weewx-xtide`)

```ini
[XTide]
    location = "Seavey Island, Portsmouth Harbor, New Hampshire"
    # prog = /usr/local/bin/tide   # only if `tide` is not on WeeWX's default PATH
```

The `location` string must match an XTide station name available on your machine.
Verify it by running `tide` (see `man tide`) as the user WeeWX runs as. Also set
the matching display label in `skin.conf` (`tide_location_label`, see below).

### 3. Skyfield satellites and comets (optional customization)

The Celestial **Satellites** and **Stars** pages look up the satellite/comet keys
configured under `[Skyfield]` so `weewx-skyfield` computes their positions:

```ini
[Skyfield]
    # ... settings from weewx-skyfield's docs ...
    [[Satellites]]
        iss = ...
        tiangong = ...
    [[Comets]]
        halley = ...
```

If those subsections are empty, the skin falls back to built-in lists
(`iss`, `tiangong`, `terra`, `noaa_21` and `halley`, `hale_bopp`). For a body to
produce live positions, `weewx-skyfield` must have its orbital elements / data
configured per its own documentation.

### 4. Choose where pages are written (`HTML_ROOT`)

By default `AICardsReport` inherits `[StdReport]` `HTML_ROOT` (on Ubuntu package
installs, commonly `/var/www/html/weewx`). To publish to its own web directory,
set `HTML_ROOT` in the report stanza:

```ini
[StdReport]
    [[AICardsReport]]
        skin = AI-Cards
        enable = True
        HTML_ROOT = /var/www/html/AI-Cards
```

Make sure your web server serves that directory (and that `loopdata/` exists
there too if you use the Loopdata link and `weewx-loopdata`).

### 5. Restart WeeWX and generate the first reports

```bash
sudo systemctl restart weewx
sudo weectl report run AICardsReport --config=/etc/weewx/weewx.conf
```

Run the plain `weectl report run` command above — do **not** add
`--epoch=$(date +%s)` (passing an explicit epoch changes internal timestamp state
and is unnecessary; plain `weectl report run` already bypasses the hourly gates
and regenerates every page immediately).

### Migrating from `weewx-forecast`

AI-Cards does **not** use `weewx-forecast`; forecasts/alerts come from `weewx-nws`
and tides from `weewx-xtide`. If migrating an older setup:

- Remove `user.forecast.ForecastVariables` from any report-level
  `search_list_extensions` override.
- Confirm `skin.conf` `[CheetahGenerator]` `search_list_extensions` is intact
  (`user.xtide.XTideVariables, user.nws.NWSForecastVariables, user.nwsskin.NWSSkin, user.ai_cards_extensions.AICardsExtensions`)
  and that `[Generators]` `generator_list` is
  `user.ai_cards_extensions.AICardsCheetahGenerator, weewx.reportengine.CopyGenerator`.
  You normally do not need to edit `skin.conf` for these — they ship configured.

## Customizing branding and display labels

Edit `skins/AI-Cards/skin.conf` under `/etc/weewx/skins/AI-Cards/skin.conf` after
installation (back it up before future extension upgrades so your edits aren't
overwritten). In `[Extras]`:

| Option | Default | Meaning |
| --- | --- | --- |
| `station_name` | `"Nab Lake Weather"` | Header, footer, and page-title station name |
| `site_tagline` | `"Local weather, forecasts, and alerts"` | Subtitle/tagline |
| `site_url` | `""` | Optional canonical site URL used in metadata |
| `theme_default` | `"auto"` | Default theme: `light`, `dark`, or `auto` (browser choice still persists) |
| `nws_office` | `"BOX"` | NWS radar office ID for the local RIDGE loop `K<office>_loop.gif` (e.g. `BOX`, `GYX`, `OKX`) |
| `nws_regional_radar_url` | `.../NORTHEAST_loop.gif` | Regional radar GIF URL used on the Radar page |
| `nws_lid` / `nws_lid_desc` | `"MAZ005"` / `"Lowell-Middlesex MA"` | **Display-only** zone labels (forecasts/alerts use station lat/lon via `weewx-nws`) |
| `nws_alerts_url` | NWS search URL for `MAZ005` | External "NWS official alerts" link on the Alerts page |
| `tide_location_label` | `"Seavey Island, Portsmouth Harbor, New Hampshire"` | Display label on tide cards (actual tide predictions come from `[XTide] location`) |
| `logo_alt` / `footer_note` | `"Station logo"` / `"Powered by WeeWX"` | Branding/footer strings |

After changing `skin.conf`, restart WeeWX (or run `sudo weectl report run AICardsReport`).

## Upgrading and uninstalling

- **Upgrade:** re-run `sudo weectl extension install ...` with the newer archive
  or checkout. Back up any custom edits in `/etc/weewx/skins/AI-Cards/skin.conf`
  first, then restart WeeWX.
- **Uninstall:** `sudo weectl extension uninstall AI-Cards` (then restart WeeWX).
  This removes the installed extension files and the `AICardsReport` stanza.

## Running the test suite

A standalone offline regression suite lives in [`tests/`](tests/README.md) and is
**not** part of the WeeWX extension payload. It runs without WeeWX installed and
without touching `/etc/weewx`.

```bash
# Run all 5 suites in isolated subprocesses.
# On first run it automatically downloads SHA-256-verified Cheetah3 and configobj
# from PyPI into tests/.test-deps/ (network needed once; gitignored).
python3 tests/run_all.py

# Run a subset:
python3 tests/run_all.py test_noaa_year.py test_noaa_month.py
```

There is also a read-only **host-only diagnostic** (`tests/diagnose_weewx_host.py`,
not run by `run_all.py`) you can copy to a live WeeWX server to verify which
`ai_cards_extensions.py` is imported and check generated `forecast_hourly.html`
timestamps/night-row counts. See [`tests/README.md`](tests/README.md) for details.

## Repository layout

```
.
├── install.py                        # weectl extension installer
├── changelog                         # Version history
├── LICENSE                           # MIT license
├── README.md
├── bin/
│   └── user/
│       └── ai_cards_extensions.py    # SearchList + Cheetah generator extensions
├── skins/
│   └── AI-Cards/
│       ├── skin.conf
│       ├── weewx.conf.snippet        # Reference only (not installed by install.py)
│       ├── css/AI-Cards.css
│       ├── js/AI-Cards.js
│       ├── js/celestial.js
│       ├── includes/*.inc
│       └── *.html.tmpl
└── tests/                            # Offline regression suite (not installed)
```

## Credits and acknowledgements

- **Skin & extension author:** Joe Greco
- **Layout & palette inspiration:** Palo Alto Weather (Tempestas-style) card
  layout clarity. All AI-Cards templates, styling, scripts, charts, and prose are
  original work.
- **Built on WeeWX** (<https://www.weewx.com/>) and companion extensions by
  **John A. Kline** (`weewx-nws`, `weewx-xtide`, `weewx-skyfield`,
  `weewx-celestial`, `weewx-loopdata`).
- **Sky-dome star catalog & constellation figures:** star positions derive from
  the **Hipparcos Catalogue**; constellation polylines are adapted from
  **Stellarium's "modern" sky culture (CC BY-SA 4.0)**. Both data files
  (`wxskyfield_stars.dat.gz`, `wxskyfield_lines.dat`) are read at runtime from the
  `weewx-skyfield` installation and are **not** redistributed in this repository.

## License

Released under the [MIT License](LICENSE) (`Copyright (c) 2026 Joe Greco`).
Third-party data and companion extensions remain under their own licenses.
