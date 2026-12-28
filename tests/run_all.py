#!/usr/bin/env python3
"""Run all local AI-Cards test suites in isolated subprocesses.

Each test script runs in its own Python process so module caches, monkeypatches,
and TZ settings cannot leak from one suite into another. Can be run from any
working directory:

    python3 tests/run_all.py
    python3 tests/run_all.py test_noaa_year.py test_noaa_month.py
"""

import subprocess
import sys
import time
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent

ALL_SUITES = [
    'test_noaa_month.py',
    'test_noaa_perf_and_gate.py',
    'test_noaa_e2e.py',
    'test_noaa_year.py',
    'test_forecast_hourly_render.py',
]


def main() -> int:
    selected = sys.argv[1:] or ALL_SUITES
    unknown = [s for s in selected if s not in ALL_SUITES]
    if unknown:
        print(f'Unknown suite(s): {unknown}. Available: {ALL_SUITES}', file=sys.stderr)
        return 2

    results = []
    for name in selected:
        script = TESTS_DIR / name
        print(f'\n{"=" * 72}\nRunning {name}\n{"=" * 72}', flush=True)
        t0 = time.monotonic()
        proc = subprocess.run([sys.executable, '-B', '-W', 'ignore', str(script)], cwd=str(TESTS_DIR.parent))
        dt = time.monotonic() - t0
        ok = (proc.returncode == 0)
        results.append((name, ok, dt, proc.returncode))
        print(f'--> {name}: {"PASS" if ok else "FAIL"} ({dt:.1f}s)', flush=True)

    print(f'\n{"=" * 72}\nSUMMARY\n{"=" * 72}')
    for name, ok, dt, rc in results:
        print(f'  {"PASS" if ok else "FAIL":4s}  {name:35s} {dt:6.1f}s' + ('' if ok else f'  (exit={rc})'))
    n_fail = sum(1 for _n, ok, _dt, _rc in results if not ok)
    print(f'\n{len(results) - n_fail}/{len(results)} suites passed.')
    return 1 if n_fail else 0


if __name__ == '__main__':
    raise SystemExit(main())
