#!/usr/bin/env python3
"""NOAA 3-table Annual Climatological Summary verification suite.

Verifies:
- Strict character-slice alignment of every header label, month row, summary cell,
  divider, group header (DAYS OF RAIN / OVER), and centered section title.
- Independent reference calculation of every monthly and summary metric.
- 16-point compass mapping (incl. SSE fix) and elevation formatting.
- Partial years (blank future months), empty years (no fake data), cache TTLs.
- End-to-end Cheetah3 render of yearly.html.tmpl with multiple year panes.
"""

import datetime
import html
import math
import os
import re
import sys
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import ElevVal, FakeDB, TimeVal, V, base_context, ensure_deps, load_ai_cards, prepared_skin, tz

ensure_deps()
from Cheetah3.Template import Template  # noqa: E402

MONTH_ABBR = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
              "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
DIRS16 = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
          "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

TEMP_SPEC = [
    ('', '', 'YR', 2, 'r'), ('', '', 'MO', 2, 'r'), ('', 'MEAN', 'MAX', 5, 'r'), ('', 'MEAN', 'MIN', 5, 'r'),
    ('', '', 'MEAN', 5, 'r'), ('DEP.', 'FROM', 'NORM', 6, 'r'), ('HEAT', 'DEG', 'DAYS', 6, 'r'), ('COOL', 'DEG', 'DAYS', 6, 'r'),
    ('', '', 'HI', 5, 'r'), ('', '', 'DATE', 5, 'r'), ('', '', 'LOW', 5, 'r'), ('', '', 'DATE', 5, 'r'),
    ('', 'MAX', '>=90', 5, 'r'), ('', 'MAX', '<=32', 5, 'r'), ('', 'MIN', '<=32', 5, 'r'), ('', 'MIN', '<=0', 5, 'r'),
]
PRECIP_SPEC = [
    ('', '', 'YR', 2, 'r'), ('', '', 'MO', 2, 'r'), ('', '', 'TOTAL', 6, 'r'), ('DEP.', 'FROM', 'NORM', 6, 'r'),
    ('MAX', 'OBS.', 'DAY', 5, 'r'), ('', '', 'DATE', 5, 'r'), ('', '', '.01', 5, 'r'), ('', '', '.10', 5, 'r'), ('', '', '1.00', 5, 'r'),
]
WIND_SPEC = [
    ('', '', 'YR', 2, 'r'), ('', '', 'MO', 2, 'r'), ('', '', 'AVG.', 6, 'r'), ('', '', 'HI', 5, 'r'),
    ('', '', 'DATE', 5, 'r'), ('', 'DOM', 'DIR', 5, 'c'),
]


def make_year_records(year, months=range(1, 13)):
    recs = []
    for mo in months:
        is_leap = (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))
        dim = 31 if mo in (1, 3, 5, 7, 8, 10, 12) else (30 if mo in (4, 6, 9, 11) else (29 if is_leap else 28))
        prev_deg = (292.5 + (mo - 1) * 15.0) % 360.0
        for d in range(1, dim + 1):
            seasonal = {1: 20, 2: 25, 3: 40, 4: 55, 5: 70, 6: 82, 7: 88, 8: 85, 9: 72, 10: 55, 11: 38, 12: 22}[mo]
            day_mid = seasonal + ((d * 7) % 21) - 10
            for q in range(48):
                hr = (q * 30) // 60
                mn = (q * 30) % 60
                ts = int(datetime.datetime(year, mo, d, hr, mn).timestamp())
                phase = ((hr + mn / 60.0) - 15.0) / 24.0 * 2 * math.pi
                temp = day_mid - 12.0 * math.cos(phase)
                wspd = 5.0 + ((d + q) % 7)
                wdir = (prev_deg + ((q % 5) - 2) * 4.0) % 360.0
                if d == 10 and hr == 14 and q % 2 == 0:
                    wspd = 45.0 + mo  # unique peak wind on day 10
                    wdir = (180.0 + mo * 10.0) % 360.0
                rain = 0.0
                if d in (3, 13, 23):
                    rain = 0.01 if q == 12 else 0.0            # 0.01 exact on 3 days
                if d in (5, 15):
                    rain = 0.05 if q in (10, 20) else 0.0        # 0.10 exact on 2 days
                if d == 18:
                    rain = 0.125 if q < 12 else 0.0              # 1.50 on day 18 (max day)
                recs.append({'dateTime': ts, 'outTemp': round(temp, 4), 'windSpeed': wspd, 'windDir': wdir, 'rain': rain})
    return recs


def ref_year_calc(recs, year, months=range(1, 13)):
    res = {}
    for mo in months:
        by_d = {}
        for r in recs:
            lt = time.localtime(r['dateTime'])
            if lt.tm_year == year and lt.tm_mon == mo:
                by_d.setdefault(lt.tm_mday, []).append(r)
        if not by_d:
            continue
        dhis, dlos, ddms, hdds, cdds = [], [], [], [], []
        ge90 = le32max = le32min = le0 = 0
        hi_t = max(r['outTemp'] for rs in by_d.values() for r in rs)
        lo_t = min(r['outTemp'] for rs in by_d.values() for r in rs)
        hi_day = min(d for d, rs in by_d.items() if max(x['outTemp'] for x in rs) == hi_t)
        lo_day = min(d for d, rs in by_d.items() if min(x['outTemp'] for x in rs) == lo_t)
        rain_tot = 0.0
        day_rains = {}
        w_all = []
        vx = vy = 0.0
        for d, rs in by_d.items():
            ts = [x['outTemp'] for x in rs]
            ws = [x['windSpeed'] for x in rs]
            r_rain = [x['rain'] for x in rs]
            dhi, dlo = max(ts), min(ts)
            dm = (dhi + dlo) / 2.0
            dhis.append(dhi)
            dlos.append(dlo)
            ddms.append(dm)
            hdds.append(max(65.0 - dm, 0.0))
            cdds.append(max(dm - 65.0, 0.0))
            if dhi >= 90.0:
                ge90 += 1
            if dhi <= 32.0:
                le32max += 1
            if dlo <= 32.0:
                le32min += 1
            if dlo <= 0.0:
                le0 += 1
            dr = sum(r_rain)
            day_rains[d] = dr
            rain_tot += dr
            w_all.extend(ws)
            for x in rs:
                rad = math.radians(x['windDir'])
                vx += x['windSpeed'] * math.sin(rad)
                vy += x['windSpeed'] * math.cos(rad)
        max_dr = max(day_rains.values())
        max_dr_day = min(d for d, v in day_rains.items() if v == max_dr)
        deg = (math.degrees(math.atan2(vx, vy)) + 360.0) % 360.0
        res[mo] = dict(
            mean_max=sum(dhis) / len(dhis), mean_min=sum(dlos) / len(dlos), mean_t=sum(ddms) / len(ddms),
            heat=str(int(round(sum(hdds)))), cool=str(int(round(sum(cdds)))),
            hi_t=hi_t, hi_day=hi_day, lo_t=lo_t, lo_day=lo_day,
            ge90=ge90, le32max=le32max, le32min=le32min, le0=le0,
            rain_total=rain_tot, max_day_rain=max_dr, max_rain_day=max_dr_day,
            o01=sum(1 for v in day_rains.values() if round(v, 4) >= 0.01),
            o10=sum(1 for v in day_rains.values() if round(v, 4) >= 0.10),
            o100=sum(1 for v in day_rains.values() if round(v, 4) >= 1.00),
            avg_w=sum(w_all) / len(w_all), hi_w=max(w_all),
            hi_w_day=min(d for d, rs in by_d.items() if max(x['windSpeed'] for x in rs) == max(w_all)),
            dom=DIRS16[int(round(deg / 22.5)) % 16],
        )
    return res


def split_sections(text):
    lines = text.splitlines()
    ti = next(i for i, l in enumerate(lines) if 'TEMPERATURE (' in l)
    pi = next(i for i, l in enumerate(lines) if 'PRECIPITATION (' in l)
    wi = next(i for i, l in enumerate(lines) if 'WIND SPEED (' in l)
    return (ti, pi), (pi, wi), (wi, len(lines)), lines


def trim_block(lines, a, b):
    blk = list(lines[a:b])
    while blk and not blk[-1].strip():
        blk.pop()
    return blk


def spans_for(spec, col_gap='  '):
    starts, widths = [], []
    pos = 0
    for c in spec:
        starts.append(pos)
        widths.append(c[3])
        pos += c[3] + len(col_gap)
    return starts, widths


def check_table(label, tbl_lines, ncols_spec, col_gap='  '):
    """Strict character-slice alignment verification for one rendered table."""
    div_idxs = [i for i, l in enumerate(tbl_lines) if l and set(l) == {'-'}]
    assert len(div_idxs) == 2, f'{label}: expected 2 dividers, got {len(div_idxs)}'
    d1, d2 = div_idxs
    starts, widths = spans_for(ncols_spec, col_gap)
    expected_width = widths[-1] + starts[-1]
    assert len(tbl_lines[d1]) == expected_width, f'{label}: divider1 width mismatch'
    assert len(tbl_lines[d2]) == expected_width, f'{label}: divider2 width mismatch'
    assert d2 - d1 - 1 == 12, f'{label}: expected 12 month rows, got {d2 - d1 - 1}'

    header_label_lines = [l for l in tbl_lines[1:d1] if l.strip()]
    is_precip = (label == 'PRECIPITATION')
    for hl_i, hl in enumerate(header_label_lines):
        masked = list(hl)
        if is_precip and hl_i in (0, 1):
            gs, ge = starts[6], starts[8] + widths[8]
            for k in range(gs, min(ge, len(masked))):
                masked[k] = ' '
        for match in re.finditer(r'\S+', ''.join(masked)):
            s, e = match.start(), match.end()
            assert any(st <= s and e <= st + w for st, w in zip(starts, widths)), (
                f'{label}: header word {match.group()!r} at [{s}:{e}] crosses column boundary: {hl!r}'
            )

    # Verify exact top/mid/bottom labels inside each column's own slice.
    for ci, (st, w, col) in enumerate(zip(starts, widths, ncols_spec)):
        for lvl in range(3):
            exp_lbl = col[lvl]
            if not exp_lbl:
                continue
            found = any(exp_lbl in (hl[st:st + w] if st < len(hl) else '') for hl in header_label_lines)
            assert found, f'{label}: label {exp_lbl!r} not found in col {ci} slice [{st}:{st + w}]'

    rows = tbl_lines[d1 + 1:d2] + [tbl_lines[d2 + 1]]
    for r_i, row_line in enumerate(rows):
        for c_i, (st, w, c) in enumerate(zip(starts, widths, ncols_spec)):
            seg = row_line[st:st + w]
            if c_i < len(widths) - 1:
                gap_seg = row_line[st + w: starts[c_i + 1]] if st + w < len(row_line) else ''
                assert gap_seg.strip() == '', f'{label} row {r_i}: text bleeds into gap {c_i}: {gap_seg!r}'
            if not seg.strip():
                continue
            l_off = len(seg) - len(seg.lstrip())
            r_off = len(seg.rstrip())
            abs_l, abs_r = st + l_off, st + r_off
            if c[4] == 'r':
                assert abs_r == st + w, f'{label} row {r_i} col {c_i}: right edge {abs_r} != {st + w}'
            elif c[4] == 'c':
                center_val = (abs_l + abs_r - 1) / 2.0
                center_col = st + (w - 1) / 2.0
                assert abs(center_val - center_col) <= 0.5, f'{label} row {r_i} col {c_i}: center mismatch'

    print(f'{label}: alignment OK (width={expected_width}, {len(header_label_lines)} label lines, 12 rows + summary)')

    if is_precip:
        gs, ge = starts[6], starts[8] + widths[8]
        exp_c = gs + (ge - gs - 1) / 2.0
        for hl_i, phrase in ((0, 'DAYS OF RAIN'), (1, 'OVER')):
            seg = header_label_lines[hl_i][gs:ge]
            assert phrase in seg and 'DEP.' not in seg and 'MAX' not in seg
            i = header_label_lines[hl_i].index(phrase)
            cpos = i + (len(phrase) - 1) / 2.0
            assert abs(cpos - exp_c) <= 0.5, f'{phrase} not centered over rain-day span'
        print('PRECIPITATION group headers DAYS OF RAIN / OVER centered OK')

    return starts, widths


def parse_rows_by_col(tbl_lines, starts, widths):
    d1 = next(i for i, l in enumerate(tbl_lines) if l and set(l) == {'-'})
    d2 = next(i for i, l in enumerate(tbl_lines) if l and set(l) == {'-'} and i > d1)
    out = [[tbl_lines[d1 + 1 + r][st:st + w].strip() for st, w in zip(starts, widths)] for r in range(d2 - d1 - 1)]
    s_vals = [tbl_lines[d2 + 1][st:st + w].strip() for st, w in zip(starts, widths)]
    return out, s_vals


def test_full_year():
    year = 2025
    recs = make_year_records(year)
    m = load_ai_cards()
    ext = m.AICardsExtensions(generator=type('G', (), {
        'config_dict': {
            'Station': {'location': 'Nab Lake, Westford MA', 'latitude': '42.62071', 'longitude': '-71.42698'},
            'Extras': {'nws_lid': 'MAZ005'},
        }
    })())
    db = FakeDB(recs)
    ext.db_lookup = lambda: db
    txt = ext.generate_noaa_year_summary(year, 'Nab Lake, Westford MA', ElevVal(180.0), '42.62071', '-71.42698')
    assert len(db.calls) == 1, f'Expected 1 DB query for year, got {len(db.calls)}'

    t_sec, p_sec, w_sec, all_lines = split_sections(txt)
    assert all_lines[0] == f'ANNUAL CLIMATOLOGICAL SUMMARY for {year}'
    assert 'NAME: Nab Lake, Westford MA' in all_lines[2]
    assert 'CITY: Westford' in all_lines[2] and 'STATE: MA' in all_lines[2]
    assert 'ELEV: 180 ft' in all_lines[3], f'ELEV line wrong: {all_lines[3]}'
    assert 'LAT: 42-37.24 N' in all_lines[3] and 'LONG: 071-25.62 W' in all_lines[3]
    assert all_lines[2].index('CITY:') == 33 and all_lines[2].index('STATE:') == 53
    assert all_lines[3].index('LAT:') == 17 and all_lines[3].index('LONG:') == 36

    titles = [all_lines[t_sec[0]], all_lines[p_sec[0]], all_lines[w_sec[0]]]
    centers = [(len(t) - len(t.lstrip())) + (len(t.rstrip()) - 1) for t in titles]
    assert len(set(centers)) == 1, f'Section title centers differ: {centers}'

    t_lines = trim_block(all_lines, t_sec[0], t_sec[1])
    p_lines = trim_block(all_lines, p_sec[0], p_sec[1])
    w_lines = trim_block(all_lines, w_sec[0], w_sec[1])
    ts, tw = check_table('TEMPERATURE', t_lines, TEMP_SPEC)
    ps, pw = check_table('PRECIPITATION', p_lines, PRECIP_SPEC)
    ws, ww = check_table('WIND', w_lines, WIND_SPEC)

    ref = ref_year_calc(recs, year)
    t_rows, t_sum = parse_rows_by_col(t_lines, ts, tw)
    for mo in range(1, 13):
        e = ref[mo]
        exp = [str(year % 100), str(mo), f"{e['mean_max']:.1f}", f"{e['mean_min']:.1f}", f"{e['mean_t']:.1f}",
               '0.0', e['heat'], e['cool'], f"{e['hi_t']:.1f}", str(e['hi_day']), f"{e['lo_t']:.1f}", str(e['lo_day']),
               str(e['ge90']), str(e['le32max']), str(e['le32min']), str(e['le0'])]
        assert t_rows[mo - 1] == exp, f'Temp row month {mo} mismatch: {t_rows[mo - 1]} != {exp}'

    t_stats = list(ref.values())
    assert t_sum[0] == '' and t_sum[1] == '' and t_sum[5] == '0.0'
    assert t_sum[2:5] == [f"{sum(e['mean_max'] for e in t_stats) / 12:.1f}",
                          f"{sum(e['mean_min'] for e in t_stats) / 12:.1f}",
                          f"{sum(e['mean_t'] for e in t_stats) / 12:.1f}"]
    assert int(t_sum[6]) == sum(int(e['heat']) for e in t_stats)
    assert int(t_sum[7]) == sum(int(e['cool']) for e in t_stats)
    max_hi = max(e['hi_t'] for e in t_stats)
    max_hi_mo = min(mo for mo in range(1, 13) if ref[mo]['hi_t'] == max_hi)
    assert t_sum[8] == f'{max_hi:.1f}' and t_sum[9] == MONTH_ABBR[max_hi_mo - 1]
    min_lo = min(e['lo_t'] for e in t_stats)
    min_lo_mo = min(mo for mo in range(1, 13) if ref[mo]['lo_t'] == min_lo)
    assert t_sum[10] == f'{min_lo:.1f}' and t_sum[11] == MONTH_ABBR[min_lo_mo - 1]
    assert [int(x) for x in t_sum[12:]] == [sum(e[k] for e in t_stats) for k in ('ge90', 'le32max', 'le32min', 'le0')]
    print('TEMPERATURE 12 rows + summary match independent reference math OK')

    p_rows, p_sum = parse_rows_by_col(p_lines, ps, pw)
    for mo in range(1, 13):
        e = ref[mo]
        exp = [str(year % 100), str(mo), f"{e['rain_total']:.2f}", '0.00', f"{e['max_day_rain']:.2f}",
               str(e['max_rain_day']), str(e['o01']), str(e['o10']), str(e['o100'])]
        assert p_rows[mo - 1] == exp, f'Precip row month {mo} mismatch: {p_rows[mo - 1]} != {exp}'
    assert p_rows[0][4:9] == ['1.50', '18', '6', '3', '1'], f'Exact threshold/max-day check failed: {p_rows[0]}'
    tot_rain = sum(ref[mo]['rain_total'] for mo in range(1, 13))
    assert p_sum[2] == f'{tot_rain:.2f}' and p_sum[4] == '1.50' and p_sum[5] == 'JAN'
    assert [int(x) for x in p_sum[6:]] == [sum(ref[mo][k] for mo in range(1, 13)) for k in ('o01', 'o10', 'o100')]
    print('PRECIPITATION 12 rows + summary (exact .01/.10/1.00 counts & true daily max) match reference OK')

    w_rows, w_sum = parse_rows_by_col(w_lines, ws, ww)
    for mo in range(1, 13):
        e = ref[mo]
        exp = [str(year % 100), str(mo), f"{e['avg_w']:.1f}", f"{e['hi_w']:.1f}", str(e['hi_w_day']), e['dom']]
        assert w_rows[mo - 1] == exp, f'Wind row month {mo} mismatch: {w_rows[mo - 1]} != {exp}'
    hi_ws = max(e['hi_w'] for e in ref.values())
    hi_w_mo = min(mo for mo in range(1, 13) if ref[mo]['hi_w'] == hi_ws)
    assert w_sum[3] == f'{hi_ws:.1f}' and w_sum[4] == MONTH_ABBR[hi_w_mo - 1]
    print('WIND 12 rows + summary (vector-mean DOM DIR, HI day/month) match reference OK')


def test_compass_and_elevation():
    m = load_ai_cards()
    assert m.AICardsExtensions.get_wind_dir({'windDir': 157.5}) == 'SSE'
    assert m.AICardsExtensions.get_wind_dir({'windDir': 202.5}) == 'SSW'
    assert m.AICardsExtensions.get_wind_dir({'windDir': 270.0}) == 'W'
    assert m.AICardsExtensions.get_wind_dir({'windDir': 0.0}) == 'N'
    print('16-point compass mapping (incl. fixed SSE) OK')

    assert m.AICardsExtensions._format_noaa_elev(ElevVal(180.0)) == '180 ft'
    assert m.AICardsExtensions._format_noaa_elev('180 ft') == '180 ft'
    assert m.AICardsExtensions._format_noaa_elev(ElevVal('180 ft')) == '180 ft'
    assert m.AICardsExtensions._format_noaa_elev('250 feet') == '250 ft'
    assert m.AICardsExtensions._format_noaa_elev('75 m') == '75 m'
    print('Elevation formatting cases OK')


def test_negative_temps():
    year = 2025
    recs = []
    for d in range(1, 32):
        for h in range(0, 24, 2):
            ts = int(datetime.datetime(year, 1, d, h).timestamp())
            t = -22.5 if h in (2, 4) else -12.5
            recs.append({'dateTime': ts, 'outTemp': t, 'windSpeed': 10.0, 'windDir': 157.5, 'rain': 0.0})
    m = load_ai_cards()
    ext = m.AICardsExtensions(generator=type('G', (), {'config_dict': {'Station': {}}})())
    ext.db_lookup = lambda: FakeDB(recs)
    txt = ext.generate_noaa_year_summary(year, 'Cold', '180 ft', '42.6', '-71.4')
    jan_rows = [l for l in txt.splitlines() if l.split()[:2] == ['25', '1']]
    assert len(jan_rows) == 3, jan_rows
    assert '-12.5' in jan_rows[0] and '-22.5' in jan_rows[0]
    assert jan_rows[2].split()[-1] == 'SSE'
    print('5-char negative temps (-22.5 / -12.5) untruncated and SSE wind direction OK')


def test_partial_and_empty():
    year = 2025
    recs_p = make_year_records(year, months=[1, 2, 3])
    m = load_ai_cards()
    ext_p = m.AICardsExtensions(generator=type('G', (), {'config_dict': {'Station': {'location': 'Nab Lake, Westford MA'}}})())
    db_p = FakeDB(recs_p)
    ext_p.db_lookup = lambda: db_p
    txt_p = ext_p.generate_noaa_year_summary(year, 'Nab Lake, Westford MA', ElevVal(180.0), '42.62071', '-71.42698')
    assert len(db_p.calls) == 1
    t_sec, p_sec, _w_sec, lns = split_sections(txt_p)

    divs = [i for i, l in enumerate(lns) if l and set(l) == {'-'}]
    t_blk = lns[divs[0] + 1:divs[1]]
    assert len(t_blk) == 12
    for mo in range(1, 13):
        if mo <= 3:
            assert len(t_blk[mo - 1].split()) == 16
        else:
            assert t_blk[mo - 1].split() == [f'{year % 100:02d}', str(mo)], f'Empty month row: {t_blk[mo - 1]!r}'

    check_table('TEMPERATURE', trim_block(lns, t_sec[0], t_sec[1]), TEMP_SPEC)
    check_table('PRECIPITATION', trim_block(lns, p_sec[0], p_sec[1]), PRECIP_SPEC)
    check_table('WIND', trim_block(lns, _w_sec[0], _w_sec[1]), WIND_SPEC)
    print('Partial year (Jan-Mar only) blank future months + alignment OK')

    ext_e = m.AICardsExtensions(generator=type('G', (), {'config_dict': {'Station': {}}})())
    ext_e.db_lookup = lambda: FakeDB([])
    txt_e = ext_e.generate_noaa_year_summary(2019, 'Test', '180 ft', '42.6', '-71.4')
    assert 'ANNUAL CLIMATOLOGICAL SUMMARY for 2019' in txt_e
    assert 'NO ARCHIVE DATA AVAILABLE FOR THIS YEAR' in txt_e
    assert '---' not in txt_e
    print('Empty DB year handling OK')


def test_cache_ttls():
    m = load_ai_cards()
    y_now = time.localtime().tm_year
    ext_c = m.AICardsExtensions(generator=type('G', (), {'config_dict': {'Station': {}}})())
    ext_c.db_lookup = lambda: FakeDB(make_year_records(y_now, months=[1, 2]))
    ext_c.generate_noaa_year_summary(y_now, 'T', ElevVal(180.0), '42.6', '-71.4')
    cur_entries = [v for v in m._NOAA_CACHE.values() if v['ttl'] == 900]
    assert cur_entries, 'Current year cache should use 900s TTL'

    ext_c.db_lookup = lambda: FakeDB([])
    ext_c.generate_noaa_year_summary(y_now - 1, 'T', ElevVal(180.0), '42.6', '-71.4')
    past = [v for k, v in m._NOAA_CACHE.items() if k[1] == y_now - 1]
    assert past and all(v['ttl'] is None for v in past), 'Past year cache should have ttl=None'
    print('Year cache TTLs (past=None permanent, current=900s) preserved OK')


def test_template_render():
    m = load_ai_cards()

    class ExtYear(m.AICardsExtensions):
        def __init__(self):
            super().__init__(generator=type('G', (), {'config_dict': {'Station': {'location': 'Nab Lake, Westford MA', 'latitude': '42.62071', 'longitude': '-71.42698'}}})())
            self._db = FakeDB(make_year_records(2025) + make_year_records(2024, months=[1, 2]))
            self.db_lookup = lambda: self._db

        def get_available_years(self):
            return [2025, 2024]

    ext_y = ExtYear()
    station = SimpleNamespace(location='Nab Lake, Westford MA', latitude_f='42.62071', longitude_f='-71.42698',
                              altitude=ElevVal(180.0), altitude_f=V(180.0))
    with prepared_skin() as skin_copy:
        t = Template(file=str(skin_copy / 'yearly.html.tmpl'), searchList=[base_context(ext_y, station=station)])
        out = str(t)  # render while cwd is inside skin_copy for relative #include paths
    assert 'NOAA Annual Climatological Summary Format' in out
    pres = re.findall(r'<pre class="noaa-report-pre"[^>]*>(.*?)</pre>', out, re.S)
    assert len(pres) == 2, f'Expected 2 year panes, got {len(pres)}'
    p0 = html.unescape(pres[0])
    assert 'ANNUAL CLIMATOLOGICAL SUMMARY for 2025' in p0
    assert 'TEMPERATURE (°F), HEAT BASE 65.0, COOL BASE 65.0' in p0
    assert 'PRECIPITATION (in)' in p0 and 'WIND SPEED (mph)' in p0
    opts = re.findall(r'<option value="(\d+)">(\d+)</option>', out)
    assert ('2025', '2025') in opts and ('2024', '2024') in opts
    print('E2E Cheetah3 render of yearly.html.tmpl PASSED (2 year panes, 3 tables per pane, dropdown intact)')


def main():
    with tz('America/New_York'):
        test_full_year()
        test_compass_and_elevation()
        test_negative_temps()
        test_partial_and_empty()
        test_cache_ttls()
        test_template_render()
    print('\nALL YEARLY NOAA TESTS PASSED')


if __name__ == '__main__':
    main()
