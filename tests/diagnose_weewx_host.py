#!/usr/bin/env python3
"""HOST-ONLY read-only diagnostic — run ON the WeeWX server, not locally.

Checks which ai_cards_extensions.py module WeeWX actually imports on the host,
verifies solar helpers, finds generated forecast_hourly.html files, and reports
whether the old hourly detail table markup is still present.

Usage (on the WeeWX host):
    sudo python3 tests/diagnose_weewx_host.py
    sudo python3 tests/diagnose_weewx_host.py --config /etc/weewx/weewx.conf

Not part of `run_all.py` because it reads /etc/weewx and /var/www on a live host.
"""

import argparse
import datetime
import glob
import importlib
import os
import re
import sys
import time


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--config', default='/etc/weewx/weewx.conf', help='Path to weewx.conf')
    args = parser.parse_args()

    for p in ('/usr/share/weewx', '/usr/share/weewx/src'):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.append(p)

    import configobj
    cfg = configobj.ConfigObj(args.config)
    print('WEEWX_ROOT:', cfg.get('WEEWX_ROOT'), 'USER_ROOT:', cfg.get('USER_ROOT'))
    st = cfg.get('Station', {})
    print('Station raw lat/lon:', repr(st.get('latitude')), repr(st.get('longitude')))

    for p in (str(cfg.get('USER_ROOT', '/etc/weewx')) + '/bin', '/etc/weewx/bin', '/usr/share/weewx/bin', '/etc/weewx'):
        if os.path.isdir(p) and p not in sys.path:
            sys.path.insert(0, p)

    try:
        mod = importlib.import_module('user.ai_cards_extensions')
        print('Imported user.ai_cards_extensions from:', getattr(mod, '__file__', None))
        print('Has is_night_hour in that module:', hasattr(getattr(mod, 'AICardsExtensions', object), 'is_night_hour'))
    except Exception as e:
        print('Normal import failed:', type(e).__name__, e)

    mpath = '/etc/weewx/bin/user/ai_cards_extensions.py'
    if os.path.exists(mpath):
        import importlib.util
        spec = importlib.util.spec_from_file_location('diag_ai_cards', mpath)
        m2 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m2)
        ext = m2.AICardsExtensions(generator=type('DummyGen', (), {'config_dict': cfg})())
        print('Direct-load has is_night_hour:', hasattr(ext, 'is_night_hour'))
        if hasattr(ext, 'is_night_hour'):
            print('Resolved (lat, lon):', ext._station_lat_lon())
            now = time.time()
            lt = time.localtime(now)
            noon = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 12, 0, 0, 0, 0, -1))
            di = ext.daylight_info(noon)
            print('daylight_info today:', di['sunrise'], 'to', di['sunset'])
            for h in (0, 5, 6, 7, 16, 17, 18, 23):
                ts = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, h, 0, 0, 0, 0, -1))
                print('  %02d:00 -> is_night_hour=%s' % (h, ext.is_night_hour(ts)))

    print('--- Generated HTML files ---')
    roots = {'/var/www', '/var/lib/weewx', '/srv'}
    wr = str(cfg.get('WEEWX_ROOT', ''))
    sc_path = '/etc/weewx/skins/AI-Cards/skin.conf'
    sc = configobj.ConfigObj(sc_path) if os.path.exists(sc_path) else {}
    for sec in (cfg, cfg.get('StdReport', {}), cfg.get('StdReport', {}).get('AICardsReport', {}), sc, sc.get('AICardsReport', {})):
        try:
            hr = sec.get('HTML_ROOT')
        except Exception:
            hr = None
        if hr:
            hr = str(hr)
            if not hr.startswith('/'):
                hr = os.path.join(wr, hr) if wr else hr
            if os.path.isabs(hr):
                roots.add(hr)
                print('HTML_ROOT candidate:', hr)
    paths = sorted(set(p for r in roots if os.path.isdir(r) for p in glob.glob(os.path.join(r, '**', 'forecast_hourly.html'), recursive=True)))
    if not paths:
        print('No forecast_hourly.html found in', sorted(roots))
    for p in paths:
        with open(p) as f:
            s = f.read()
        print(p)
        print('  mtime:', datetime.datetime.fromtimestamp(os.path.getmtime(p)))
        print('  OLD template marker ("Hourly detail table") present:', ('Hourly detail table' in s))
        m = re.search(r'<div class="daysun">(.*?)</div>', s, re.S)
        print('  first daysun:', m.group(1).strip() if m else 'NOT FOUND')
        pane = re.search(r'<div class="day-pane is-active".*?<tbody>(.*?)</tbody>', s, re.S)
        if pane:
            rows = re.findall(r'<tr class="([^"]*)">\s*<td class="hour-time">([^<]+)</td>', pane.group(1))
            print('  active pane hours:', ' '.join('%s:%s' % (hm.strip(), 'N' if 'nightrow' in cls else 'D') for cls, hm in rows))


if __name__ == '__main__':
    main()
