#!/usr/bin/env python3
"""NOAA DB query counts, cache TTL/eviction rules, and hourly report gating tests."""

import datetime
import io
import os
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import ensure_deps, load_ai_cards, tz

ensure_deps()
import configobj  # noqa: E402


class G:
    config_dict = {'Station': {'location': 'Test', 'latitude': '42.62', 'longitude': '-71.42'}}


def synth_records(year, start_month, end_month, skip_days=()):
    recs = []
    d = datetime.date(year, start_month, 1)
    end = datetime.date(year + (1 if end_month == 12 else 0), (end_month % 12) + 1, 1)
    while d < end:
        if d.day not in skip_days:
            for i in range(96):
                dt = datetime.datetime(d.year, d.month, d.day, i // 4, (i % 4) * 15)
                ts = int(dt.timestamp())
                t = 50.0 + 20.0 * ((i / 96.0) - 0.5) + (d.day % 7) * 1.3
                if i == 40 and d.day % 10 == 3:
                    t = 78.9
                recs.append({
                    'dateTime': ts,
                    'outTemp': t,
                    'windSpeed': 3.0 + (i % 13),
                    'windDir': (i * 17) % 360,
                    'rain': 0.02 if (i % 29 == 0 and d.day % 4 == 0) else 0.0,
                })
        d += datetime.timedelta(days=1)
    return recs


def ref_month_day_stats(ext, recs, year, month, days_in_month):
    """Reference: exact legacy per-day query loop."""
    from _support import FakeDB
    db = FakeDB(recs)
    out = []
    for d in range(1, days_in_month + 1):
        ts1 = int(datetime.datetime(year, month, d, 0, 0, 0).timestamp())
        ts2 = int(datetime.datetime(year, month, d, 23, 59, 59).timestamp())
        rlist = db.genBatchRecords(ts1, ts2)
        if rlist:
            t_vals = [ext.get_raw(r, 'outTemp') for r in rlist if ext.get_raw(r, 'outTemp') is not None]
            w_vals = [ext.get_raw(r, 'windSpeed') for r in rlist if ext.get_raw(r, 'windSpeed') is not None]
            r_vals = [ext.get_raw(r, 'rain') for r in rlist if ext.get_raw(r, 'rain') is not None]
            if t_vals:
                hi_t = max(t_vals)
                lo_t = min(t_vals)
                mean_t = sum(t_vals) / len(t_vals)
                hi_rec = next(r for r in rlist if ext.get_raw(r, 'outTemp') == hi_t)
                lo_rec = next(r for r in rlist if ext.get_raw(r, 'outTemp') == lo_t)
                heat = max(65.0 - mean_t, 0.0)
                cool = max(mean_t - 65.0, 0.0)
                hi_w = max(w_vals) if w_vals else 0.0
                hi_w_rec = next((r for r in rlist if ext.get_raw(r, 'windSpeed') == hi_w), rlist[0])
                out.append((
                    d, round(mean_t, 1), round(hi_t, 1),
                    ext.get_time(ext.get_raw(hi_rec, 'dateTime'), '%-I:%M%p').lower(),
                    round(lo_t, 1),
                    ext.get_time(ext.get_raw(lo_rec, 'dateTime'), '%-I:%M%p').lower(),
                    round(heat, 1), round(cool, 1),
                    round(sum(r_vals) if r_vals else 0.0, 2),
                    round(sum(w_vals) / len(w_vals) if w_vals else 0.0, 1),
                    round(hi_w, 1),
                    ext.get_time(ext.get_raw(hi_w_rec, 'dateTime'), '%-I:%M%p').lower(),
                ))
    return out


def parse_month_rows(text):
    rows = []
    in_tbl = False
    passed_top_div = False
    for line in text.splitlines():
        if line.startswith('DAY'):
            in_tbl = True
            continue
        if line.startswith('----'):
            if in_tbl and passed_top_div:
                break
            if in_tbl:
                passed_top_div = True
            continue
        if in_tbl and passed_top_div:
            p = line.split()
            rows.append((
                int(p[0]), round(float(p[1]), 1), round(float(p[2]), 1), p[3],
                round(float(p[4]), 1), p[5], round(float(p[6]), 1), round(float(p[7]), 1),
                round(float(p[8]), 2), round(float(p[9]), 1), round(float(p[10]), 1), p[11],
            ))
    return rows


def make_cg_section(html_root):
    return configobj.ConfigObj(io.StringIO(
        f'HTML_ROOT = {html_root}\n'
        'WEEWX_ROOT = ""\n'
        '[CheetahGenerator]\n'
        '    [[ToDate]]\n'
        '        [[[forecast_hourly]]]\n'
        '            template = forecast_hourly.html.tmpl\n'
        '        [[[monthly]]]\n'
        '            template = monthly.html.tmpl\n'
        '        [[[yearly]]]\n'
        '            template = yearly.html.tmpl\n'
        '        [[[index]]]\n'
        '            template = index.html.tmpl\n'
    ))['CheetahGenerator']['ToDate']


def run_gates(m, gen, todate_section):
    """Run AICardsCheetahGenerator.generate on a ToDate subsection tree."""
    orig_base = m._BaseCheetahGenerator.generate
    seen = {}

    def capture(self, section, section_name, gen_ts):
        seen['keys'] = sorted(section.keys())
        return len(section.keys())

    m._BaseCheetahGenerator.generate = capture
    try:
        gen.generate(todate_section, 'ToDate', gen.gen_ts)
    finally:
        m._BaseCheetahGenerator.generate = orig_base
    return seen['keys']


def main():
    m = load_ai_cards()
    from _support import FakeDB

    with tz('America/New_York'):
        now_y = time.localtime().tm_year
        now_m = time.localtime().tm_mon

        # ---------------- 1. Single DB query per month + exact math equivalence ----------------
        for y, mo, dim, skip in [(now_y - 1, 3, 31, (5,)), (now_y - 1, 11, 30, ()), (2024, 2, 29, (10,))]:
            recs = synth_records(y, mo, mo, skip_days=skip)
            ext = m.AICardsExtensions(generator=G())
            db = FakeDB(recs)
            ext.db_lookup = lambda: db
            txt = ext.generate_noaa_month_summary(y, mo, 'Test', '100', '42.6', '-71.4')
            got = parse_month_rows(txt)
            ref = ref_month_day_stats(ext, recs, y, mo, dim)
            ref_fmt = [r for r in ref if r[0] not in skip]
            assert got == ref_fmt, f'Mismatch for {y}-{mo}:\ngot={got[:3]}\nref={ref_fmt[:3]}'
            assert len(db.calls) == 1, f'Expected 1 DB query for month, got {len(db.calls)}'
            print(f'Month {y}-{mo} (incl. missing days): 1 DB query, exact match to per-day math OK ({len(got)} rows)')

        # Year: 1 DB query, 12 month rows in temperature table
        y = now_y - 1
        ext = m.AICardsExtensions(generator=G())
        db = FakeDB(synth_records(y, 1, 12))
        ext.db_lookup = lambda: db
        ytxt = ext.generate_noaa_year_summary(y, 'Test', '100', '42.6', '-71.4')
        assert len(db.calls) == 1, f'Expected 1 DB query for year, got {len(db.calls)}'
        yrows = [int(line.split()[1]) for line in ytxt.splitlines()
                 if len(line.split()) == 16 and line.split()[0] == str(y % 100)]
        assert yrows == list(range(1, 13)), f'Expected temp month rows 1..12, got {yrows}'
        print(f'Year {y}: 1 DB query, 12 temperature month rows verified OK')

        # ---------------- 2. Cache TTL rules (past permanent, current 900s) ----------------
        m._NOAA_CACHE.clear()
        ext = m.AICardsExtensions(generator=G())
        db = FakeDB(synth_records(now_y, now_m, now_m))
        ext.db_lookup = lambda: db

        ext.generate_noaa_month_summary(now_y, now_m, 'Test', '100', '42.6', '-71.4')
        ext.generate_noaa_month_summary(now_y, now_m, 'Test', '100', '42.6', '-71.4')
        assert len(db.calls) == 1, f'Current month should cache within TTL, got {len(db.calls)} calls'
        for v in m._NOAA_CACHE.values():
            v['ts'] -= 901
        ext.generate_noaa_month_summary(now_y, now_m, 'Test', '100', '42.6', '-71.4')
        assert len(db.calls) == 2, f'Current month should re-query after 900s TTL, got {len(db.calls)} calls'
        print('Current month cache TTL (900s) behavior OK')

        m._NOAA_CACHE.clear()
        py, pm = now_y - 2, 4
        ext.generate_noaa_month_summary(py, pm, 'Test', '100', '42.6', '-71.4')
        assert len(db.calls) == 3, f'Expected 1 more DB query (total 3), got {len(db.calls)}'
        for v in m._NOAA_CACHE.values():
            v['ts'] -= 10 * 365 * 24 * 3600
        ext.generate_noaa_month_summary(py, pm, 'Test', '100', '42.6', '-71.4')
        assert len(db.calls) == 3, f'Past month should NOT expire with time, got {len(db.calls)} DB calls'
        print('Past month process-lifetime cache (no time expiry) OK')

        db_year = FakeDB(synth_records(now_y, 1, now_m))
        ext2 = m.AICardsExtensions(generator=G())
        ext2.db_lookup = lambda: db_year
        m._NOAA_CACHE.clear()
        ext2.generate_noaa_year_summary(now_y - 2, 'Test', '100', '42.6', '-71.4')
        for v in m._NOAA_CACHE.values():
            v['ts'] -= 10 * 365 * 24 * 3600
        ext2.generate_noaa_year_summary(now_y - 2, 'Test', '100', '42.6', '-71.4')
        assert len(db_year.calls) == 1, f'Past year should cache for process lifetime, got {len(db_year.calls)} calls'
        ext2.generate_noaa_year_summary(now_y, 'Test', '100', '42.6', '-71.4')
        for k, v in m._NOAA_CACHE.items():
            if k[1] == now_y:
                v['ts'] -= 901
        ext2.generate_noaa_year_summary(now_y, 'Test', '100', '42.6', '-71.4')
        assert len(db_year.calls) == 3, f'Current year should expire after 900s (total 3), got {len(db_year.calls)}'
        print('Past/current year cache TTL behavior OK')

        # Eviction with mix of permanent & expiring entries
        m._NOAA_CACHE.clear()
        orig_max = m._NOAA_CACHE_MAX
        try:
            m._NOAA_CACHE_MAX = 10
            for i in range(10):
                m.AICardsExtensions._noaa_cache_put(('past', i), 'x', ttl=None)
            m.AICardsExtensions._noaa_cache_put(('cur', 0), 'y', ttl=10)
            m._NOAA_CACHE[('cur', 0)]['ts'] -= 20
            m.AICardsExtensions._noaa_cache_put(('new', 0), 'z', ttl=None)
            assert ('new', 0) in m._NOAA_CACHE and len(m._NOAA_CACHE) <= 10
        finally:
            m._NOAA_CACHE_MAX = orig_max
        print('Cache eviction (prefers expired entries, respects cap) OK')

        # ---------------- 3. Hourly gate behavior on real ConfigObj ----------------
        with tempfile.TemporaryDirectory(prefix='ai_cards_gate_') as tmp:
            html_root = os.path.join(tmp, 'html')
            os.makedirs(html_root, exist_ok=True)

            gen = m.AICardsCheetahGenerator.__new__(m.AICardsCheetahGenerator)
            gen.config_dict = {'WEEWX_ROOT': tmp, 'Station': {}}
            gen.gen_ts = None

            def run_once():
                return run_gates(m, gen, make_cg_section(html_root))

            # 1) Daemon cycle, missing outputs -> all generated
            k1 = run_once()
            assert {'forecast_hourly', 'monthly', 'yearly', 'index'}.issubset(set(k1)), f'Missing files must all generate: {k1}'
            print('Gate: daemon cycle with missing outputs generates all 3 gated pages OK')

            # 2) Same hour mtime on outputs -> gated skipped, index kept
            now = time.time()
            for fn in ('forecast_hourly.html', 'monthly.html', 'yearly.html'):
                p = os.path.join(html_root, fn)
                with open(p, 'w') as f:
                    f.write('x')
                os.utime(p, (now, now))
            k2 = run_once()
            assert k2 == ['index'], f'Same-hour daemon cycle should skip all 3 gated reports: {k2}'
            print('Gate: same-hour daemon cycle skips forecast_hourly, monthly, yearly (keeps index) OK')

            # 3) After hour rollover (2 hours old mtimes) -> regenerated
            old_t = now - 7200
            for fn in ('forecast_hourly.html', 'monthly.html', 'yearly.html'):
                os.utime(os.path.join(html_root, fn), (old_t, old_t))
            k3 = run_once()
            assert {'forecast_hourly', 'monthly', 'yearly', 'index'}.issubset(set(k3)), f'New hour must regenerate all: {k3}'
            print('Gate: new-hour daemon cycle regenerates all 3 OK')

            # 4) Manual weectl report run (gen_ts non-None) bypasses gate
            for fn in ('forecast_hourly.html', 'monthly.html', 'yearly.html'):
                os.utime(os.path.join(html_root, fn), (now, now))
            gen.gen_ts = int(now)
            k4 = run_once()
            assert {'forecast_hourly', 'monthly', 'yearly', 'index'}.issubset(set(k4)), f'Manual run must bypass gate: {k4}'
            print('Gate: weectl report run (gen_ts non-None) bypasses gate immediately OK')

            # 5) Target path resolution (absolute + relative HTML_ROOT)
            s_abs = make_cg_section(html_root)
            assert gen._report_target(s_abs, 'monthly', 'monthly.html.tmpl') == os.path.join(html_root, 'monthly.html')
            assert gen._report_target(s_abs, 'yearly', 'yearly.html.tmpl') == os.path.join(html_root, 'yearly.html')
            assert gen._report_target(s_abs, 'forecast_hourly', 'forecast_hourly.html.tmpl') == os.path.join(html_root, 'forecast_hourly.html')
            s_abs.parent['HTML_ROOT'] = 'public_html'
            exp_rel = os.path.join(gen.config_dict['WEEWX_ROOT'], 'public_html', 'monthly.html')
            assert gen._report_target(s_abs, 'monthly', 'monthly.html.tmpl') == exp_rel
            print('Target path resolution (absolute + relative HTML_ROOT via parent chain) OK')

    print('ALL CACHE + DB + GATE TESTS PASSED')


if __name__ == '__main__':
    main()
