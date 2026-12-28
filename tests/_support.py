"""Shared helpers for AI-Cards offline test harnesses.

- Resolves project/skin paths relative to this file (no hardcoded /tmp or /home paths).
- Ensures Cheetah3/configobj are importable from tests/.test-deps/, auto-running
  bootstrap_deps.py once if they are missing (e.g. right after a clean checkout).
- Loads a fresh copy of ai_cards_extensions.py per call (isolated module globals
  such as _NOAA_CACHE).
- Provides `prepared_skin()` context manager that copies templates to a
  TemporaryDirectory, strips `#errorCatcher Echo` so template errors raise, and
  restores the previous working directory on exit.
"""

import contextlib
import html
import importlib
import importlib.util
import os
import shutil
import subprocess
import sys

# Never drop __pycache__ into skins/ while loading modules for tests.
sys.dont_write_bytecode = True
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

TESTS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = TESTS_DIR.parent
SKIN_DIR = PROJECT_ROOT / 'skins' / 'AI-Cards'
MODULE_PATH = PROJECT_ROOT / 'bin' / 'user' / 'ai_cards_extensions.py'
DEPS_DIR = TESTS_DIR / '.test-deps'


def ensure_deps() -> None:
    """Make Cheetah3 and configobj importable, bootstrapping .test-deps if needed."""
    if DEPS_DIR.is_dir() and str(DEPS_DIR) not in sys.path:
        sys.path.insert(0, str(DEPS_DIR))

    def _can_import() -> bool:
        importlib.invalidate_caches()
        try:
            import configobj  # noqa: F401
            from Cheetah3.Template import Template  # noqa: F401
            return True
        except ImportError:
            return False

    if not _can_import():
        subprocess.run([sys.executable, str(TESTS_DIR / 'bootstrap_deps.py')], check=True)
        if str(DEPS_DIR) not in sys.path:
            sys.path.insert(0, str(DEPS_DIR))
        if not _can_import():
            raise RuntimeError('Cheetah3/configobj still not importable after bootstrap_deps.py')


def load_ai_cards(module_name: str = 'ai_cards_extensions_under_test'):
    """Load bin/user/ai_cards_extensions.py as a fresh module object."""
    ensure_deps()
    # Unique module name each call avoids collisions in sys.modules.
    unique_name = f'{module_name}_{os.getpid()}_{time.monotonic_ns()}'
    spec = importlib.util.spec_from_file_location(unique_name, MODULE_PATH)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[unique_name] = mod
    try:
        spec.loader.exec_module(mod)
    except Exception:
        sys.modules.pop(unique_name, None)
        raise
    return mod


@contextlib.contextmanager
def tz(tz_name: str):
    """Temporarily set process TZ and restore the previous setting on exit."""
    old_tz = os.environ.get('TZ')
    os.environ['TZ'] = tz_name
    time.tzset()
    try:
        yield
    finally:
        if old_tz is None:
            os.environ.pop('TZ', None)
        else:
            os.environ['TZ'] = old_tz
        time.tzset()


@contextlib.contextmanager
def prepared_skin():
    """Yield a Path to a throwaway skin copy (cwd set inside it) and clean up after.

    `#errorCatcher Echo` is stripped so Cheetah raises exceptions instead of
    echoing tracebacks into rendered HTML.
    """
    ensure_deps()
    old_cwd = os.getcwd()
    with tempfile.TemporaryDirectory(prefix='ai-cards-skin-test-') as tmp:
        skin_copy = Path(tmp) / 'AI-Cards'
        shutil.copytree(
            SKIN_DIR,
            skin_copy,
            ignore=shutil.ignore_patterns('__pycache__', 'bin', '.test-deps'),
        )
        for root, _dirs, files in os.walk(skin_copy):
            for fn in files:
                if fn.endswith(('.tmpl', '.inc')):
                    p = Path(root) / fn
                    text = p.read_text().replace('#errorCatcher Echo', '')
                    p.write_text(text)
        try:
            os.chdir(skin_copy)
            yield skin_copy
        finally:
            os.chdir(old_cwd)


class Val:
    """Simple WeeWX-like value wrapper exposing `.raw`."""
    def __init__(self, raw):
        self.raw = raw

    def __str__(self):
        return '' if self.raw is None else str(self.raw)


# Backwards-friendly aliases used by different templates/mocks
V = Val


class ElevVal:
    """Altitude wrapper with `.raw` and unit-carrying string form."""
    def __init__(self, raw, text=None):
        self.raw = raw
        self._text = str(raw) if text is None else text

    def __str__(self):
        return self._text


class TimeVal:
    """Timestamp wrapper supporting WeeWX's `.format(fmt)` and str()."""
    def __init__(self, ts):
        self.raw = ts

    def format(self, fmt):
        return (time.strftime(fmt, time.localtime(self.raw))
                .replace('AM', 'am').replace('PM', 'pm'))

    def __str__(self):
        return self.format('%-I:%M %p')


class NWSSkinMock:
    @staticmethod
    def esc(s):
        return html.escape(str(s))

    @staticmethod
    def hm(value, fmt='%-I:%M %p'):
        return value.format(fmt)

    @staticmethod
    def num_cell(value, suffix='&deg;'):
        raw = getattr(value, 'raw', value)
        if raw is None:
            return '&mdash;'
        return '%d%s' % (round(raw), suffix)

    @staticmethod
    def pop_cell(p):
        raw = getattr(getattr(p, 'pop', None), 'raw', None)
        return '%d%%' % round(raw) if raw is not None else '&mdash;'

    @staticmethod
    def wind_cell(p, unit):
        return 'NW 5 mph'

    @staticmethod
    def wind_text(p, unit):
        return 'NW 5 mph'


class NWSForecastMock:
    icon_sprite = '<svg style="display:none"></svg>'

    def __init__(self, records=None, days=None):
        self._records = list(records or [])
        self._days = list(days or [])

    def one_hour_forecasts(self):
        return self._records

    def twelve_hour_forecasts(self, n=1):
        return []

    def hour_days(self, recs):
        return self._days

    def alerts(self):
        return []

    def ordered(self, x):
        return x

    def icon(self, url, cls='wxi'):
        return '<svg class="%s"><use href="#icon"></use></svg>' % cls

    def nice_caps(self, s):
        return s


class FakeDB:
    """In-memory archive DB mock recording every genBatchRecords(ts1, ts2) call.

    Each instance gets a unique `database_name` by default so `_noaa_db_identity()`
    never reuses another fake database's cache entries.
    """
    _seq = 0

    def __init__(self, records, database_name=None):
        FakeDB._seq += 1
        self.recs = sorted(records, key=lambda r: r['dateTime'])
        self.calls = []
        self.database_name = database_name or f'fake_{FakeDB._seq}.sdb'

    def genBatchRecords(self, ts1, ts2):
        self.calls.append((ts1, ts2))
        return [r for r in self.recs if ts1 <= r['dateTime'] <= ts2]


def base_context(ai_cards, station=None, nwsforecast=None, extras=None):
    default_extras = dict(
        station_name='Nab Lake Weather', site_tagline='Weather', version='0.3.4',
        theme_default='auto', footer_note='Test', nws_lid_desc='Lowell-Middlesex MA',
        nws_office='BOX', nws_lid='MAZ005', logo_alt='logo', tide_location_label='Portsmouth',
    )
    if extras:
        default_extras.update(extras)
    default_station = SimpleNamespace(
        location='Nab Lake, Westford MA', latitude_f='42.62', longitude_f='-71.42',
        altitude='180 ft', altitude_f=Val(180.0),
    )
    if station is not None:
        default_station = station
    return {
        'Extras': SimpleNamespace(**default_extras),
        'station': default_station,
        'current': SimpleNamespace(dateTime=TimeVal(time.time())),
        'unit': SimpleNamespace(label=SimpleNamespace(windSpeed='mph')),
        'nwsforecast': nwsforecast if nwsforecast is not None else NWSForecastMock(),
        'nwsskin': NWSSkinMock,
        'nws_alerts': [],
        'ai_cards': ai_cards,
        'almanac': lambda **kw: None,
    }
