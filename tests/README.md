# AI-Cards Test Harnesses

Offline tests for the `skins/AI-Cards` skin and `bin/user/ai_cards_extensions.py`
module. They live in `tests/` at the repository root (outside `skins/` and `bin/`)
and are **never** included in the `weectl` extension tarball or installed onto
the WeeWX server. `tests/.test-deps/` and Python bytecode caches are gitignored.

## Quick start

```bash
# Bootstrap test-only dependencies (Cheetah3, configobj, cgi shim on Python >= 3.13)
# into tests/.test-deps/. Only needed once, or after deleting tests/.test-deps/.
python3 tests/bootstrap_deps.py

# Run all test suites (each runs in its own isolated Python process):
python3 tests/run_all.py

# Or run selected suites:
python3 tests/run_all.py test_noaa_year.py test_noaa_month.py

# Or run an individual script directly (auto-bootstraps deps if missing):
python3 tests/test_noaa_year.py
```

If `tests/.test-deps/` is missing or incomplete (for example after a fresh
checkout), the test scripts automatically run `bootstrap_deps.py` the first time
they need Cheetah3 or configobj.

## What `bootstrap_deps.py` downloads

Downloads from PyPI's official JSON API and verifies PyPI's SHA-256 digest for each file:

- **Cheetah3 3.2.6.post1** — source tarball (pure Python). Its package directory
  `Cheetah/` is copied into `.test-deps/` as both `Cheetah/` and `Cheetah3/` so
  both `import Cheetah3.Template` and Cheetah's internal `from Cheetah import ...`
  imports resolve.
- **configobj 5.0.9** — pure-Python wheel (`configobj/` and `validate/` packages).
- **`cgi.py` shim** — written locally into `.test-deps/` on Python >= 3.13, where
  the standard-library `cgi` module was removed but Cheetah still imports it.

To rebuild dependencies from scratch or update the pinned versions:

```bash
python3 tests/bootstrap_deps.py --force
```

`tests/.test-deps/` is disposable: deleting it and re-running the tests will
re-download and re-verify everything cleanly (requires network access once).

## Test suites

| Script | What it verifies |
| --- | --- |
| `test_noaa_month.py` | NOAA monthly summary column slices, header label placement, alignment of data & summary cells, 7-char times, leap February, single DB query per month, empty-DB message. |
| `test_noaa_perf_and_gate.py` | 1 DB query per month/year, exact equivalence to legacy per-day math (incl. DST months & missing days), past/current cache TTLs, cache eviction, hourly daemon gating and `weectl report run` bypass, target path resolution. |
| `test_noaa_e2e.py` | Recursive subsection deletion safety with interleaved siblings (matching WeeWX's `CheetahGenerator.generate` loop) and full Cheetah3 render of `monthly.html.tmpl` across 3 month panes. |
| `test_noaa_year.py` | 3-table Annual Climatological Summary: strict character-slice alignment of headers, `DAYS OF RAIN`/`OVER` group banners, 12 month rows and summary rows; independent reference math; negative temperatures; compass `SSE` fix; elevation units; partial/empty years; cache TTLs; full `yearly.html.tmpl` render. |
| `test_forecast_hourly_render.py` | `forecast_hourly.html.tmpl` rendering across 5 latitudes/seasons (incl. polar night), verifying every row's `nightrow` class against station solar sunrise/sunset (`is_night_hour`) with deliberately inverted NWS `isDaytime` flags. Pass `--save-html DIR` to write HTML previews. |

## Host-only diagnostic (not run by `run_all.py`)

`diagnose_weewx_host.py` is read-only and intended to be copied to / run **on the
WeeWX server** to check which module `/etc/weewx` actually imports and inspect
generated `forecast_hourly.html` files under `HTML_ROOT`:

```bash
# On your workstation, copy it to the server, then on the WeeWX server run:
sudo python3 diagnose_weewx_host.py --config /etc/weewx/weewx.conf
```
