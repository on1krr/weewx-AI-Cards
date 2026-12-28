#!/usr/bin/env python3
"""End-to-end tests:
1. Recursive subsection deletion safety in AICardsCheetahGenerator (interleaved siblings).
2. Full Cheetah3 render of monthly.html.tmpl against the real extension module.
"""

import datetime
import html as html_mod
import io
import os
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _support import FakeDB, base_context, ensure_deps, load_ai_cards, prepared_skin

ensure_deps()
import configobj  # noqa: E402
from Cheetah3.Template import Template  # noqa: E402


def test_recursive_gate_deletion():
    with tempfile.TemporaryDirectory(prefix='ai-cards-gate-e2e-') as tmp:
        for fn in ('forecast_hourly.html', 'monthly.html', 'yearly.html'):
            p = os.path.join(tmp, fn)
            with open(p, 'w') as f:
                f.write('old')
            lt = time.localtime(time.time())
            hour_start = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, 0, 0, 0, 0, -1))
            same_hour_ts = hour_start + 1
            os.utime(p, (same_hour_ts, same_hour_ts))

        cfg = configobj.ConfigObj(io.StringIO(
            f'HTML_ROOT = {tmp}\n'
            'WEEWX_ROOT = ""\n'
            '[CheetahGenerator]\n'
            '    [[ToDate]]\n'
            '        [[[index]]]\n'
            '            template = index.html.tmpl\n'
            '        [[[monthly]]]\n'
            '            template = monthly.html.tmpl\n'
            '        [[[forecast]]]\n'
            '            template = forecast.html.tmpl\n'
            '        [[[yearly]]]\n'
            '            template = yearly.html.tmpl\n'
            '        [[[radar]]]\n'
            '            template = radar.html.tmpl\n'
            '        [[[forecast_hourly]]]\n'
            '            template = forecast_hourly.html.tmpl\n'
            '        [[[about]]]\n'
            '            template = about.html.tmpl\n'
        ))

        m = load_ai_cards()
        gen = m.AICardsCheetahGenerator.__new__(m.AICardsCheetahGenerator)
        gen.config_dict = {'WEEWX_ROOT': ''}
        gen.gen_ts = None

        generated = []

        def base_gen(self, section, section_name, gen_ts):
            # Mimic WeeWX CheetahGenerator.generate's exact recursion:
            # `for subsection in section.sections: self.generate(...)`
            n = 0
            for subsection in section.sections:
                n += self.generate(section[subsection], subsection, gen_ts)
            if 'template' in section:
                generated.append(section['template'])
                n += 1
            return n

        orig = m._BaseCheetahGenerator.generate
        m._BaseCheetahGenerator.generate = base_gen
        try:
            gen.generate(cfg['CheetahGenerator'], 'CheetahGenerator', None)
        finally:
            m._BaseCheetahGenerator.generate = orig

        expected = ['about.html.tmpl', 'forecast.html.tmpl', 'index.html.tmpl', 'radar.html.tmpl']
        assert sorted(generated) == expected, f'Expected only ungated pages at same hour, got {generated}'
        print('Recursive deletion with interleaved siblings: SAFE ->', sorted(generated))


def test_monthly_template_render():
    m = load_ai_cards()
    y = time.localtime().tm_year - 1
    recs = []
    for mo in (10, 11, 12):
        nd = 31 if mo != 11 else 30
        for d in range(1, nd + 1):
            for h in range(0, 24, 3):
                dt = datetime.datetime(y, mo, d, h)
                recs.append({
                    'dateTime': int(dt.timestamp()),
                    'outTemp': 35.0 + d % 20 + h * 0.2,
                    'windSpeed': 5.0,
                    'windDir': 225,
                    'rain': 0.05 if h == 12 and d % 5 == 0 else 0.0,
                })
    db = FakeDB(recs)

    class Ext(m.AICardsExtensions):
        def __init__(self):
            super().__init__(generator=type('G', (), {'config_dict': {'Station': {'latitude': '42.6', 'longitude': '-71.4'}}})())
            self.db_lookup = lambda: db

        def get_available_months(self):
            return [
                {'key': f'{y}-10', 'year': y, 'month': 10, 'label': f'Oct {y}'},
                {'key': f'{y}-11', 'year': y, 'month': 11, 'label': f'Nov {y}'},
                {'key': f'{y}-12', 'year': y, 'month': 12, 'label': f'Dec {y}'},
            ]

        def get_available_years(self):
            return [y]

    ext = Ext()
    with prepared_skin() as skin_copy:
        t = Template(file=str(skin_copy / 'monthly.html.tmpl'), searchList=[base_context(ext)])
        out = str(t)  # render while cwd is inside skin_copy for relative #include paths
    pres = re.findall(r'<pre class="noaa-report-pre"[^>]*>(.*?)</pre>', out, re.S)
    assert len(pres) == 3, f'Expected 3 month panes, got {len(pres)}'
    first_pre = html_mod.unescape(pres[0])
    assert 'MONTHLY SUMMARY FOR: OCTOBER' in first_pre
    assert 'DAY   TEMP' in first_pre
    data_lines = [ln for ln in first_pre.splitlines() if re.match(r'^ \d\d ', ln)]
    assert len(data_lines) == 31, f'Expected 31 data lines in Oct pane, got {len(data_lines)}'
    print(f'monthly.html.tmpl render OK (3 panes: {len(pres)}, first pane has {len(data_lines)} day rows)')


def main():
    test_recursive_gate_deletion()
    test_monthly_template_render()
    print('E2E RENDER + RECURSIVE GATE PASSED')


if __name__ == '__main__':
    main()
