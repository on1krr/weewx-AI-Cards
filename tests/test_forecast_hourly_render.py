#!/usr/bin/env python3
"""Render forecast_hourly.html.tmpl across latitudes/seasons and verify night-row shading.

Checks:
- Legacy "Hourly detail table" markup is absent; trend panels 24 and 144 exist.
- Every row's `nightrow` class matches `ai_cards.is_night_hour(startTime)`
  (station sunrise/sunset), even when NWS `isDaytime` is deliberately inverted.
- Specific Westford winter hours and Tromso polar-night behavior.

Pass `--save-html DIR` to also save the rendered HTML files to a directory for inspection.
"""

import argparse
import datetime
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import NWSForecastMock, NWSSkinMock, TimeVal, Val, load_ai_cards, prepared_skin, tz, ensure_deps

ensure_deps()
from Cheetah3.Template import Template  # noqa: E402


def run_case(skin_copy, name, tz_name, lat, lon, start_local, hours=168, save_dir=None):
    m_holder = run_case.ext_mod
    with tz(tz_name):
        start_ts = time.mktime(start_local + (0, 0, 0, 0, -1))
        start_ts = (start_ts // 3600) * 3600

        records = []
        for i in range(hours):
            ts = start_ts + i * 3600
            lt = time.localtime(ts)
            bogus_is_daytime = bool(lt.tm_hour < 6 or lt.tm_hour >= 12)  # deliberately inverted
            records.append(SimpleNamespace(
                startTime=TimeVal(ts),
                generatedTime='12/28/2026 2:00 PM',
                iconUrl='https://api.weather.gov/icons/land/day/skc?size=medium',
                shortForecast='Mostly Sunny',
                outTemp=Val(45 + (i % 15)),
                dewpoint=Val(32 + (i % 8)),
                outHumidity=Val(60),
                pop=Val(10),
                isDaytime=bogus_is_daytime,
            ))

        days = []
        day_map = {}
        for r in records:
            ts = r.startTime.raw
            lt = time.localtime(ts)
            key = '%04d-%02d-%02d' % (lt.tm_year, lt.tm_mon, lt.tm_mday)
            if key not in day_map:
                entry = SimpleNamespace(
                    key=key,
                    label=time.strftime('%a', lt),
                    datestr=time.strftime('%b %-d', lt),
                    date=datetime.date(lt.tm_year, lt.tm_mon, lt.tm_mday),
                    rows=[],
                )
                day_map[key] = entry
                days.append(entry)
            day_map[key].rows.append(r)

        ext = m_holder.AICardsExtensions(generator=None)
        ext.config_dict = {'Station': {'latitude': str(lat), 'longitude': str(lon)}}

        from _support import base_context
        ctx = base_context(
            ext,
            station=SimpleNamespace(location='Test', latitude_f=str(lat), longitude_f=str(lon), altitude='200 ft'),
            nwsforecast=NWSForecastMock(records=records, days=days),
            extras={
                'station_name': 'Nab Lake Weather', 'site_tagline': 'Weather', 'version': '0.3.4',
                'theme_default': 'auto', 'footer_note': 'Test', 'nws_lid_desc': 'Lowell-Middlesex MA',
            },
        )
        out = str(Template(file=str(skin_copy / 'forecast_hourly.html.tmpl'), searchList=[ctx]))

        if save_dir is not None:
            save_dir.mkdir(parents=True, exist_ok=True)
            (save_dir / f'forecast_hourly_{name}.html').write_text(out)

        assert 'Hourly detail table' not in out, 'Hourly detail table still present!'
        assert 'Click to toggle' not in out, 'Click to toggle still present!'
        assert 'trend-table' not in out, 'trend-table markup still present!'
        assert 'data-trend-table-panel' not in out, 'data-trend-table-panel still present!'
        assert 'data-trend-panel="24"' in out and 'data-trend-panel="144"' in out, 'trend chart panels missing!'

        # Keep TZ active here too: is_night_hour/daylight_info and localtime() depend on local TZ.
        pane_re = re.compile(r'<div class="day-pane[^"]*" data-day="([^"]+)">(.*?)(?=<div class="day-pane|<p class="card-footnote)', re.S)
        panes = pane_re.findall(out)
        assert len(panes) >= 5, 'Expected multiple day panes, got %d' % len(panes)
        total_night = 0
        total_rows = 0
        checked_labels = 0
        for key, body in panes:
            m_lbl = re.search(r'<div class="daysun">(.*?)</div>', body, re.S)
            assert m_lbl, 'Missing daysun label in pane %s' % key
            lbl = m_lbl.group(1).strip()
            tbody = body.split('<tbody>')[1].split('</tbody>')[0]
            trs = re.findall(r'<tr class="([^"]+)">\s*<td class="hour-time">([^<]+)</td>', tbody)
            exp_rows = day_map[key].rows
            assert len(trs) == len(exp_rows), 'Row count mismatch for %s: %d vs %d' % (key, len(trs), len(exp_rows))
            for cls, _htxt, rec in zip([t[0] for t in trs], [t[1] for t in trs], exp_rows):
                ts = rec.startTime.raw
                exp_night = ext.is_night_hour(ts)
                is_night = 'nightrow' in cls.split()
                assert is_night == exp_night, (
                    f'Mismatch at {time.strftime("%F %H:%M", time.localtime(ts))}: '
                    f'is_night={is_night} expected {exp_night}'
                )
                total_night += 1 if is_night else 0
                total_rows += 1
            assert 'daylight ' in lbl or 'hours forecast' in lbl
            if lbl.startswith('daylight '):
                checked_labels += 1
        print('PASS %-20s tz=%-18s lat=%7.2f lon=%8.2f | panes=%d rows=%d night_rows=%d labels=%d' % (
            name, tz_name, lat, lon, len(panes), total_rows, total_night, checked_labels))
        return out, ext, start_ts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--save-html', type=Path, default=None, help='Directory to save rendered HTML files into')
    args = parser.parse_args()

    m = load_ai_cards()
    run_case.ext_mod = m

    with prepared_skin() as skin_copy:
        # Case 1: Westford MA winter (short days)
        _out1, ext1, _start1 = run_case(skin_copy, 'westford_winter', 'America/New_York', 42.62, -71.43, (2026, 12, 28, 0), save_dir=args.save_html)

        with tz('America/New_York'):
            def ts_at(d, h):
                return time.mktime(d + (h, 0, 0, 0, 0, -1))
            for h, expect_night in [(0, True), (5, True), (6, True), (8, False), (12, False), (15, False), (17, True), (23, True)]:
                got = ext1.is_night_hour(ts_at((2026, 12, 29), h))
                assert got == expect_night, 'Westford Dec 29 %d:00 expected night=%s got %s' % (h, expect_night, got)
        print('Westford Dec 29 specific hour checks OK')

        # Case 2: Miami FL (subtropical)
        run_case(skin_copy, 'miami_summer', 'America/New_York', 25.7617, -80.1918, (2026, 6, 15, 0), save_dir=args.save_html)

        # Case 3: Anchorage AK winter (high latitude)
        run_case(skin_copy, 'anchorage_winter', 'America/Anchorage', 61.2181, -149.9003, (2026, 12, 28, 0), save_dir=args.save_html)

        # Case 4: Sydney AU summer (southern hemisphere)
        run_case(skin_copy, 'sydney_summer', 'Australia/Sydney', -33.8688, 151.2093, (2026, 12, 28, 0), save_dir=args.save_html)

        # Case 5: Tromso polar night (all rows night, graceful daysun fallback)
        out5, _ext5, _ = run_case(skin_copy, 'tromso_polar_night', 'Europe/Oslo', 69.6492, 18.9553, (2026, 12, 21, 0), save_dir=args.save_html)

    # Match an actual day-pane div (not the `data-day` buttons in the tab bar).
    m_pane = re.search(r'<div class="day-pane[^"]*"[^>]*>(.*?)(?=<div class="day-pane|<p class="card-footnote)', out5, re.S)
    assert m_pane, 'First day pane not found in polar-night output'
    tbody = m_pane.group(1).split('<tbody>')[1].split('</tbody>')[0]
    assert tbody.count('nightrow') == tbody.count('<tr') and tbody.count('<tr') > 0, 'Polar night should shade every row'
    print('Polar night all-rows shaded OK')

    print('ALL FORECAST_HOURLY RENDER TESTS PASSED')


if __name__ == '__main__':
    main()
