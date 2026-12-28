#!/usr/bin/env python3
"""NOAA monthly summary alignment, label placement, and daily-value tests."""

import datetime
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import FakeDB, load_ai_cards, tz

NCOLS = [
    ('', '', 'DAY', 3, 'c'),
    ('', 'MEAN', 'TEMP', 6, 'r'),
    ('', '', 'HIGH', 6, 'r'),
    ('', '', 'TIME', 8, 'r'),
    ('', '', 'LOW', 6, 'r'),
    ('', '', 'TIME', 8, 'r'),
    ('HEAT', 'DEG', 'DAYS', 7, 'r'),
    ('COOL', 'DEG', 'DAYS', 7, 'r'),
    ('', '', 'RAIN', 6, 'r'),
    ('AVG', 'WIND', 'SPEED', 6, 'r'),
    ('', '', 'HIGH', 6, 'r'),
    ('', '', 'TIME', 8, 'r'),
    ('', 'DOM', 'DIR', 5, 'c'),
]
COL_GAP = '  '


def make_month_records(year, month):
    """15-minute archive records for every day of the given month (local time)."""
    next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
    d = datetime.date(year, month, 1)
    end = datetime.date(next_y, next_m, 1)
    recs = []
    while d < end:
        for h in range(24):
            for mi in (0, 15, 30, 45):
                # Vary high/low times and temperatures across days; include 7-char
                # timestamps (10:20am, 10:35pm) and gust peaks at varying hours.
                ts = int(datetime.datetime(d.year, d.month, d.day, h, mi).timestamp())
                val = 40.0 + 15.0 * math.sin((h - 3) / 24.0 * 6.283 + (d.day % 5) * 0.3)
                if h == 10 and mi == 0 and d.day % 3 == 1:
                    val = 58.0 + (d.day % 5)
                if h == 12 and mi == 15 and d.day % 3 == 2:
                    val = 61.0 + (d.day % 5)
                if h == 14 and mi == 0 and d.day % 3 == 0:
                    val = 63.0 + (d.day % 5)
                if h == 22 and mi == 15:
                    val = 24.0 + (d.day % 4)
                recs.append({
                    'dateTime': ts,
                    'outTemp': val,
                    'windSpeed': 5.0 + (d.day % 9) if (h == 13 and mi == 15) else (2.0 + (d.day % 3)),
                    'windDir': 225.0 if h != 13 else 247.5,
                    'rain': 0.01 if (d.day % 3 == 0 and h == 8 and mi == 0) else 0.0,
                })
        d += datetime.timedelta(days=1)
    return recs


def check_table_layout(text, expected_days):
    lines = text.splitlines()
    div_idx = [i for i, ln in enumerate(lines) if ln and set(ln) == {'-'}]
    assert len(div_idx) == 2, f'Expected exactly 2 full dividers, got {len(div_idx)}'
    d1, d2 = div_idx
    widths = [c[3] for c in NCOLS]
    expected_width = sum(widths) + len(COL_GAP) * (len(NCOLS) - 1)
    assert len(lines[d1]) == expected_width, f'Top divider width {len(lines[d1])} != {expected_width}'
    assert len(lines[d2]) == expected_width, f'Bottom divider width {len(lines[d2])} != {expected_width}'
    assert d1 - 1 >= 2, 'Missing header label lines above top divider'

    starts = []
    pos = 0
    for w in widths:
        starts.append(pos)
        pos += w + len(COL_GAP)

    # 1. Exact label placement: each label line's column slice equals its label.
    lbl_lines = lines[d1 - 3:d1]
    for ci, (st, w, col) in enumerate(zip(starts, widths, NCOLS)):
        for lvl in range(3):
            seg = lbl_lines[lvl][st:st + w].strip()
            assert seg == col[lvl], (
                f'Label mismatch level {lvl} col {ci}: got {seg!r}, expected {col[lvl]!r} '
                f'in slice [{st}:{st + w}] of {lbl_lines[lvl]!r}'
            )

    # 2. Row count & per-cell slice/alignment checks.
    data_rows = lines[d1 + 1:d2]
    summary_row = lines[d2 + 1]
    assert len(data_rows) == expected_days, f'Expected {expected_days} day rows, got {len(data_rows)}'

    for r_i, raw_row in enumerate(data_rows):
        row_line = raw_row.ljust(expected_width)  # rows are rstripped by the generator
        for ci, (st, w, col) in enumerate(zip(starts, widths, NCOLS)):
            seg = row_line[st:st + w]
            assert seg.strip(), f'Row {r_i} col {ci} unexpectedly empty: {row_line!r}'
            expected_cell = seg.strip().center(w) if col[4] == 'c' else seg.strip().rjust(w)
            assert seg == expected_cell, f'Row {r_i} col {ci} misaligned: {seg!r} (align={col[4]})'
            if ci < len(widths) - 1:
                gap_seg = raw_row[st + w:starts[ci + 1]]
                assert gap_seg == COL_GAP, f'Row {r_i} gap {ci} polluted: {gap_seg!r}'

    # Data row DAY column matches 01..NN in order.
    assert [r[0:3].strip() for r in data_rows] == [f'{d:02d}' for d in range(1, expected_days + 1)]

    # 3. Summary row: exact column slices and summary alignment rules.
    summary_row = summary_row.ljust(expected_width)
    summary_aligns = [c[4] for c in NCOLS]
    summary_aligns[3] = summary_aligns[5] = summary_aligns[11] = 'c'
    summary_aligns[0] = summary_aligns[12] = None  # blank in summary
    for ci, (st, w) in enumerate(zip(starts, widths)):
        seg = summary_row[st:st + w]
        al = summary_aligns[ci]
        if al is None:
            assert seg.strip() == '', f'Summary blank col {ci} not blank: {seg!r}'
        else:
            assert seg.strip(), f'Summary col {ci} empty: {summary_row!r}'
            exp = seg.strip().center(w) if al == 'c' else seg.strip().rjust(w)
            assert seg == exp, f'Summary col {ci} misaligned: {seg!r} != {exp!r}'
        if ci < len(widths) - 1:
            gap_seg = summary_row[st + w:starts[ci + 1]]
            assert gap_seg == COL_GAP, f'Summary gap {ci} polluted: {gap_seg!r}'

    # 4. Seven-character timestamps (e.g. 10:20am / 10:35pm) must appear untruncated.
    assert any(len(r[s:s + 8].strip()) == 7 for r in data_rows for s in (starts[3], starts[5], starts[11])), (
        'Expected at least one 7-char time string in TIME columns'
    )

    # 5. Header labels horizontally overlap their data column values (>= 2 chars).
    assert lines[d1 - 1][0:3] == 'DAY'
    for token, col_i in [('TEMP', 1), ('HIGH', 2), ('LOW', 4), ('RAIN', 8), ('SPEED', 9), ('DIR', 12)]:
        s, e = starts[col_i], starts[col_i] + widths[col_i]
        ds = data_rows[0][s:e]
        d_start = s + (len(ds) - len(ds.lstrip()))
        d_end = d_start + len(ds.strip()) - 1
        found = False
        for hl in lbl_lines:
            pos = hl.find(token, s)
            if pos != -1 and pos + len(token) <= e + 2:
                h_end = pos + len(token) - 1
                overlap = min(d_end, h_end) - max(d_start, pos) + 1
                assert overlap >= 2, f'{token} overlaps data by only {overlap} chars'
                found = True
        assert found, f'{token} not found overlapping col {col_i}'
    return data_rows, summary_row


def main():
    with tz('America/New_York'):
        # Normal 31-day month
        recs = make_month_records(2026, 12)
        m = load_ai_cards()
        ext = m.AICardsExtensions(generator=type('G', (), {
            'config_dict': {'Station': {'location': 'Nab Lake, Westford MA', 'latitude': '42.62071', 'longitude': '-71.42698'}}
        })())
        db = FakeDB(recs)
        ext.db_lookup = lambda: db
        txt = ext.generate_noaa_month_summary(2026, 12, 'Nab Lake, Westford MA', '180.0 ft', '42.62071', '-71.42698')
        assert len(db.calls) == 1, f'Expected 1 DB query for month, got {len(db.calls)}'
        data_rows, summary_row = check_table_layout(txt, 31)
        print('Dec 2026 (31 days): 1 DB query, all header/data/summary slices aligned OK')

        # Leap February (29 days)
        recs_f = make_month_records(2024, 2)
        m = load_ai_cards()
        ext.db_lookup = lambda: FakeDB(recs_f)
        txt_f = ext.generate_noaa_month_summary(2024, 2, 'Nab Lake, Westford MA', '180.0 ft', '42.62071', '-71.42698')
        check_table_layout(txt_f, 29)
        print('Feb 2024 (leap, 29 days): alignment OK')

        # Empty DB
        m = load_ai_cards()
        ext.db_lookup = lambda: FakeDB([])
        import re
        txt_e = ext.generate_noaa_month_summary(2025, 6, 'Nab Lake, Westford MA', '180.0 ft', '42.62071', '-71.42698')
        assert 'NO ARCHIVE DATA AVAILABLE FOR THIS MONTH' in txt_e
        assert not [ln for ln in txt_e.splitlines() if re.match(r'^\s*\d{2}\s', ln)], (
            'Empty DB month should not emit any day rows'
        )
        print('Empty DB branch OK')

    print('ALL NOAA MONTH ALIGNMENT ASSERTIONS PASSED')


if __name__ == '__main__':
    main()
