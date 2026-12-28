# Copyright 2026 Joe Greco / AI-Cards Skin
# SearchList extension to dynamically discover loaded/installed WeeWX extensions
# from weewx.conf [Extensions] and Python environment at server startup, plus
# robust record helpers for historical SVG graph generation and NOAA monthly reports.

import datetime
import gzip
import importlib
import importlib.metadata
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional

log = logging.getLogger(__name__)

# Known extension credits: author, project/docs URL, and GitHub repository.
# Used to enrich the list produced by `weectl extension list`.
KNOWN_EXTENSIONS = {
    'nws': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-nws/',
        'github': 'https://github.com/chaunceygardiner/weewx-nws',
    },
    'forecast': {
        'author': 'John A Kline (originally Matthew Wall)',
        'url': 'https://chaunceygardiner.github.io/weewx-forecast/',
        'github': 'https://github.com/chaunceygardiner/weewx-forecast',
    },
    'xtide': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-xtide/',
        'github': 'https://github.com/chaunceygardiner/weewx-xtide',
    },
    'loopdata': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-loopdata/',
        'github': 'https://github.com/chaunceygardiner/weewx-loopdata',
    },
    'celestial': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-celestial/',
        'github': 'https://github.com/chaunceygardiner/weewx-celestial',
    },
    'wxskyfield': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-skyfield/',
        'github': 'https://github.com/chaunceygardiner/weewx-skyfield',
    },
    'skyfield': {
        'author': 'John A Kline',
        'url': 'https://chaunceygardiner.github.io/weewx-skyfield/',
        'github': 'https://github.com/chaunceygardiner/weewx-skyfield',
    },
    'exfoliation': {
        'author': 'Matthew Wall',
        'url': 'https://github.com/matthewwall/weewx-exfoliation',
        'github': 'https://github.com/matthewwall/weewx-exfoliation',
    },
    # Lowercase key matches `found` keys (which are lowercased names).
    'ai-cards': {
        'author': 'Joe Greco',
        'url': 'https://github.com/on1krr/weewx-AI-Cards',
        'github': 'https://github.com/on1krr/weewx-AI-Cards',
    },
}

# Cache `weectl extension list` output so report cycles do not spawn a process
# every few minutes. Refreshed hourly or when weewx.conf / EXT_DIR changes.
_WEECTL_LIST_CACHE: Dict[str, Any] = {}
_WEECTL_CACHE_TTL = 3600


def _parse_weectl_extension_list(text: str) -> List[Dict[str, str]]:
    """Parse the fixed-width table printed by `weectl extension list`:
    `%(name)-18s%(version)-10s%(description)s`.
    """
    text = re.sub(r'\x1b\[[0-9;]*[A-Za-z]', '', text)
    result = []
    for line in text.splitlines():
        line = line.rstrip()
        low = line.lower()
        if not line.strip():
            continue
        if 'extension name' in low and 'version' in low and 'description' in low:
            continue
        if 'no extensions installed' in low or 'extension cache' in low:
            continue

        name, version, description = line[:18].strip(), line[18:28].strip(), line[28:].strip()
        if not name or not re.match(r'^[\w.+\-?!]+$', name) or not re.match(r'^[\w.+\-?!]+$', version or ''):
            parts = re.split(r'\s{2,}', line.strip(), maxsplit=2)
            if len(parts) >= 2:
                name, version = parts[0].strip(), parts[1].strip()
                description = parts[2].strip() if len(parts) > 2 else ''
            else:
                m = re.match(r'^(\S+)\s+(\S+)(?:\s+(.*))?$', line.strip())
                if not m:
                    continue
                name, version, description = m.group(1), m.group(2), (m.group(3) or '').strip()
        result.append({
            'name': name,
            'version': version,
            'description': description,
            'author': '',
            'url': '',
            'github': '',
        })
    return result


def _weectl_cache_signature(config_dict, config_path) -> str:
    root = str(config_dict.get('WEEWX_ROOT', '/') or '/')
    user_root = str(config_dict.get('USER_ROOT', 'bin/user'))
    ext_dir = config_dict.get('EXT_DIR') or os.path.join(user_root, 'installer')
    ext_dir = os.path.abspath(os.path.join(root, str(ext_dir)))
    stamps = []
    for path in (config_path, ext_dir):
        try:
            stamps.append(str(os.stat(path).st_mtime))
        except OSError:
            stamps.append('')
    return '|'.join(stamps)

try:
    from weewx.cheetahgenerator import SearchList, CheetahGenerator as _BaseCheetahGenerator
except ImportError:
    _BaseCheetahGenerator = None
    class SearchList:
        def __init__(self, generator=None):
            self.generator = generator


def _to_int(value):
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _accumulate_leaves(section):
    """Merge scalar options from a ConfigObj section and its ancestors."""
    merged = {}
    cur = section
    while cur is not None:
        for key, value in cur.items():
            if key not in merged and not hasattr(value, 'items'):
                merged[key] = value
        parent = getattr(cur, 'parent', None)
        if parent is cur:
            break
        cur = parent
    return merged

# ---------------------------------------------------------------------------
# Celestial page data helpers
#
# All almanac lookups are guarded so an extension that is missing, or an
# almanac tag that returns "N/A", degrades to an empty value rather than
# breaking report generation. Data is cached for an hour per local day so the
# analemma / lunar-month / star catalog calculations do not repeat every cycle.
# ---------------------------------------------------------------------------

_CELESTIAL_CACHE: Dict[str, Any] = {}
_CELESTIAL_CACHE_TTL = 3600

# NOAA monthly/annual summaries. Completed (past) periods never receive new
# archive records, so they are cached for the life of the process (ttl=None)
# instead of expiring and forcing a full historical re-scan every few hours.
# Only the in-progress current month / current year expire by time, and the
# monthly.html / yearly.html pages themselves are additionally gated to one
# generation per clock hour on daemon cycles by AICardsCheetahGenerator.
_NOAA_CACHE: Dict[Any, Dict[str, Any]] = {}
_NOAA_CACHE_PAST_TTL: Optional[int] = None
_NOAA_CACHE_CURRENT_TTL = 900
_NOAA_CACHE_MAX = 2000

_PLANETS = (
    ('mercury', 'Mercury', 0.387),
    ('venus', 'Venus', 0.723),
    ('earth', 'Earth', 1.000),
    ('mars', 'Mars', 1.524),
    ('jupiter', 'Jupiter', 5.203),
    ('saturn', 'Saturn', 9.537),
    ('uranus', 'Uranus', 19.191),
    ('neptune', 'Neptune', 30.069),
)

_BRIGHT_STARS = (
    ('sirius', 'Sirius'), ('canopus', 'Canopus'), ('arcturus', 'Arcturus'),
    ('vega', 'Vega'), ('capella', 'Capella'), ('rigel', 'Rigel'),
    ('procyon', 'Procyon'), ('betelgeuse', 'Betelgeuse'), ('achernar', 'Achernar'),
    ('hadar', 'Hadar'), ('altair', 'Altair'),
    ('aldebaran', 'Aldebaran'), ('antares', 'Antares'), ('spica', 'Spica'),
    ('pollux', 'Pollux'), ('fomalhaut', 'Fomalhaut'), ('deneb', 'Deneb'),
    ('regulus', 'Regulus'), ('adara', 'Adara'), ('castor', 'Castor'),
    ('dubhe', 'Dubhe'), ('polaris', 'Polaris'), ('alhena', 'Alhena'),
    ('acrux', 'Acrux'), ('kochab', 'Kochab'), ('mirfak', 'Mirfak'),
    ('alioth', 'Alioth'), ('bellatrix', 'Bellatrix'),
    ('alnilam', 'Alnilam'), ('alnair', 'Alnair'), ('alnitak', 'Alnitak'),
    ('algol', 'Algol'), ('alpheratz', 'Alpheratz'), ('almach', 'Almach'),
    ('alcyone', 'Alcyone'), ('denebola', 'Denebola'), ('mizar', 'Mizar'),
    ('merak', 'Merak'), ('rasalhague', 'Rasalhague'),
    ('schedar', 'Schedar'), ('caph', 'Caph'), ('elnath', 'Elnath'),
    ('alphard', 'Alphard'), ('hamal', 'Hamal'), ('diphda', 'Diphda'),
    ('avior', 'Avior'), ('miaplacidus', 'Miaplacidus'), ('aspidiske', 'Aspidiske'),
    ('peacock', 'Peacock'), ('suhail', 'Suhail'), ('menkent', 'Menkent'),
    ('shaula', 'Shaula'), ('sargas', 'Sargas'), ('kaus_australis', 'Kaus Australis'),
    ('proxima_centauri', 'Proxima Centauri'), ('barnards_star', "Barnard's Star"),
)

_SATELLITE_FALLBACK = ('iss', 'tiangong', 'terra', 'noaa_21')
_COMET_FALLBACK = ('halley', 'hale_bopp')


def _jget(obj: Any, path: str, default: Any = None) -> Any:
    """Safely walk a dotted attribute chain on a WeeWX almanac/tag object."""
    cur = obj
    for part in path.split('.'):
        if cur is None:
            return default
        try:
            cur = getattr(cur, part)
        except Exception:
            return default
    if cur is None:
        return default
    if callable(cur) and not hasattr(cur, 'format') and not hasattr(cur, 'raw'):
        try:
            cur = cur()
        except Exception:
            return default
    return cur


def _jtext(obj: Any, path: str, default: str = '') -> str:
    val = _jget(obj, path)
    if val is None:
        return default
    s = str(val).strip()
    return default if s in ('', 'N/A', 'None', 'n/a', '--') else s


def _jfloat(obj: Any, path: str = '', default: Optional[float] = None) -> Optional[float]:
    val = obj if not path else _jget(obj, path)
    if val is None:
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        # WeeWX ValueHelper objects stringify with units (e.g. "265.0°");
        # fall back to their numeric raw attribute when possible.
        raw = getattr(val, 'raw', None)
        if raw is not None:
            try:
                f = float(raw)
                return f if math.isfinite(f) else default
            except (TypeError, ValueError):
                pass
        return default


def _jraw(obj: Any, path: str, unit: str) -> Optional[float]:
    """Read a ValueHelper with its unit pinned, avoiding report-unit surprises."""
    val = _jget(obj, path)
    if val is None:
        return None
    conv = getattr(val, 'convert', None)
    if callable(conv):
        try:
            f = _jfloat(conv(unit), 'raw')
            if f is not None:
                return f
        except Exception:
            pass
    return _jfloat(val, 'raw')


def _jepoch(val: Any) -> Optional[float]:
    for path in ('unix_epoch.raw', 'raw'):
        f = _jfloat(val, path)
        if f is not None and f > 0:
            return f
    return None


def _jalm(almanac: Any, ts: Optional[float] = None, horizon: Optional[float] = None) -> Any:
    if almanac is None:
        return None
    kw = {}
    if ts is not None:
        kw['almanac_time'] = float(ts)
    if horizon is not None:
        kw['horizon'] = float(horizon)
    if not kw:
        return almanac
    try:
        return almanac(**kw)
    except Exception:
        return almanac


# ---------------------------------------------------------------------------
# Sunrise / sunset from station coordinates (NOAA solar equations, no external deps)
# ---------------------------------------------------------------------------

_SOLAR_ZENITH_DEG = 90.833  # official sunrise/sunset (refraction + solar disc radius)
_SOLAR_DAY_CACHE: Dict[Any, tuple] = {}


def _parse_coord(val: Any) -> Optional[float]:
    """Parse a coordinate from a float, ValueHelper/ValueTuple, or DMS string."""
    if val is None:
        return None
    raw = getattr(val, 'raw', None)
    if raw is not None:
        val = raw
    if isinstance(val, (tuple, list)) and val:
        val = val[0]
    f = _jfloat(val)
    if f is not None:
        return f
    s = str(val).strip().upper()
    if not s:
        return None
    parts = re.findall(r'\d+(?:\.\d+)?', s)
    if not parts:
        return None
    try:
        deg = float(parts[0])
        mins = float(parts[1]) if len(parts) > 1 else 0.0
        secs = float(parts[2]) if len(parts) > 2 else 0.0
        dec = deg + mins / 60.0 + secs / 3600.0
    except ValueError:
        return None
    if 'S' in s or 'W' in s or s.startswith('-'):
        dec = -abs(dec)
    return dec if math.isfinite(dec) else None


def _julian_day_number(year: int, month: int, day: int) -> int:
    a = (14 - month) // 12
    y = year + 4800 - a
    m = month + 12 * a - 3
    return day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


def _sun_eq_time_decl(jd: float) -> tuple:
    """NOAA equation of time (minutes) and solar declination (radians) at Julian Day jd."""
    t = (jd - 2451545.0) / 36525.0
    rad = math.pi / 180.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)
    mr = m * rad
    c = ((1.914602 - t * (0.004817 + 0.000014 * t)) * math.sin(mr)
         + (0.019993 - 0.000101 * t) * math.sin(2.0 * mr)
         + 0.000289 * math.sin(3.0 * mr))
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    lam = true_long - 0.00569 - 0.00478 * math.sin(omega * rad)
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.815 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(omega * rad)
    decl = math.asin(math.sin(eps * rad) * math.sin(lam * rad))
    y = math.tan(eps * rad / 2.0) ** 2
    l0r = l0 * rad
    eq_rad = (y * math.sin(2.0 * l0r)
              - 2.0 * e * math.sin(mr)
              + 4.0 * e * y * math.sin(mr) * math.cos(2.0 * l0r)
              - 0.5 * y * y * math.sin(4.0 * l0r)
              - 1.25 * e * e * math.sin(2.0 * mr))
    return 4.0 * eq_rad / rad, decl


def _solar_day(lat: float, lon: float, year: int, month: int, day: int) -> tuple:
    """Return ``(sunrise_ts, sunset_ts, kind)`` for calendar date (year, month, day).

    ``kind`` is ``'normal'``, ``'always_day'`` (midnight sun), or ``'always_night'``
    (polar night). Timestamps are absolute Unix epochs, so comparisons with any
    hour timestamp are independent of timezone offsets and DST transitions.
    """
    key = (round(lat, 4), round(lon, 4), int(year), int(month), int(day))
    cached = _SOLAR_DAY_CACHE.get(key)
    if cached is not None:
        return cached

    rad = math.pi / 180.0
    midnight_utc = datetime.datetime(
        int(year), int(month), int(day), tzinfo=datetime.timezone.utc
    ).timestamp()
    # Seed noon near local mean solar noon before iterating on equation of time.
    noon_utc_min = 720.0 - 4.0 * lon
    result = (None, None, 'always_night')
    for _ in range(3):
        jd_noon = (midnight_utc + noon_utc_min * 60.0) / 86400.0 + 2440587.5
        eqtime, decl = _sun_eq_time_decl(jd_noon)
        cos_h = (
            math.cos(_SOLAR_ZENITH_DEG * rad) - math.sin(lat * rad) * math.sin(decl)
        ) / (math.cos(lat * rad) * math.cos(decl))
        if cos_h > 1.0:
            result = (None, None, 'always_night')
            break
        if cos_h < -1.0:
            result = (None, None, 'always_day')
            break
        ha_deg = math.acos(cos_h) / rad
        noon_utc_min = 720.0 - 4.0 * lon - eqtime
        sr_ts = midnight_utc + (noon_utc_min - 4.0 * ha_deg) * 60.0
        ss_ts = midnight_utc + (noon_utc_min + 4.0 * ha_deg) * 60.0
        result = (sr_ts, ss_ts, 'normal')

    if len(_SOLAR_DAY_CACHE) > 512:
        _SOLAR_DAY_CACHE.clear()
    _SOLAR_DAY_CACHE[key] = result
    return result


def _jclock(ts: Optional[float], with_date: bool = False) -> str:
    if not ts:
        return ''
    fmt = '%a %b %-d, %-I:%M %p' if with_date else '%-I:%M %p'
    try:
        return time.strftime(fmt, time.localtime(float(ts)))
    except Exception:
        return ''


def _jduration(secs: Optional[float]) -> str:
    if secs is None:
        return ''
    total = int(round(float(secs)))
    sign = '-' if total < 0 else ''
    total = abs(total)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    mins, sec = divmod(rem, 60)
    if days:
        return '%s%dd %dh' % (sign, days, hours)
    if hours:
        return '%s%dh %dm' % (sign, hours, mins)
    if mins:
        return '%s%dm' % (sign, mins)
    return '%s%ds' % (sign, sec)


def _jangle_clock(deg: Optional[float]) -> str:
    """Format an angle in degrees (15° per hour) as a 12-hour clock string."""
    if deg is None:
        return ''
    try:
        hours = (float(deg) % 360.0) / 15.0
        h = int(hours)
        m = int(round((hours - h) * 60))
        if m == 60:
            h, m = (h + 1) % 24, 0
        suffix = 'AM' if h < 12 else 'PM'
        hh = h % 12 or 12
        return '%d:%02d %s' % (hh, m, suffix)
    except (TypeError, ValueError):
        return ''


def _jlocal_noon(year: int, month: int, day: int) -> float:
    ts = time.mktime((year, month, day, 12, 0, 0, -1, -1, -1))
    try:
        ts += time.localtime(ts).tm_isdst * 3600
    except Exception:
        pass
    return ts


# Sky-dome star field and constellation stick figures.  Read the Hipparcos
# star catalog and constellation polylines shipped with weewx-skyfield (credit:
# Hipparcos Catalogue; constellation figures adapted from Stellarium's "modern"
# sky culture, CC BY-SA 4.0) and project them with original astronomy math.
_SKY_CACHE: Dict[str, Any] = {'key': None, 'stars': [], 'lines': []}
_SKY_MAG_LIMIT = 4.6


def _jsky_dir() -> str:
    override = os.environ.get('AI_CARDS_SKYFIELD_USER_ROOT', '')
    if override and os.path.isfile(os.path.join(override, 'wxskyfield_stars.dat.gz')):
        return override
    here = os.path.dirname(os.path.abspath(__file__))
    for candidate in (here, '/etc/weewx/bin/user'):
        if os.path.isfile(os.path.join(candidate, 'wxskyfield_stars.dat.gz')):
            return candidate
    return here


def _jload_sky() -> Dict[str, Any]:
    """Load (mag <= limit) Hipparcos stars and constellation polylines, cached by mtime."""
    directory = _jsky_dir()
    star_path = os.path.join(directory, 'wxskyfield_stars.dat.gz')
    line_path = os.path.join(directory, 'wxskyfield_lines.dat')
    try:
        key = (star_path, line_path, os.path.getmtime(star_path), os.path.getmtime(line_path))
    except OSError:
        return {'stars': [], 'lines': []}
    if _SKY_CACHE.get('key') == key:
        return _SKY_CACHE

    by_hip: Dict[int, tuple] = {}
    try:
        with gzip.open(star_path, 'rt') as f:
            for line in f:
                fields = line.split('|')
                if len(fields) < 10:
                    continue
                try:
                    mag = float(fields[5])
                    if mag > _SKY_MAG_LIMIT:
                        continue
                    hip = int(fields[1])
                    ra = float(fields[8])
                    dec = float(fields[9])
                except (ValueError, IndexError):
                    continue
                by_hip[hip] = (ra, dec, mag)
    except (OSError, EOFError):
        by_hip = {}

    polylines = []
    try:
        with open(line_path, 'rt') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                parts = line.split()
                if len(parts) < 3:
                    continue
                abbr = parts[0]
                try:
                    hips = [int(h) for h in parts[1:]]
                except ValueError:
                    continue
                pts = [by_hip[h] for h in hips if h in by_hip]
                if len(pts) > 1:
                    polylines.append({'abbr': abbr, 'pts': pts})
    except OSError:
        polylines = []

    _SKY_CACHE['key'] = key
    _SKY_CACHE['stars'] = [{'hip': hip, 'ra': ra, 'dec': dec, 'mag': mag}
                           for hip, (ra, dec, mag) in by_hip.items()]
    _SKY_CACHE['lines'] = polylines
    return _SKY_CACHE


def _jalt_az(ra_deg: float, dec_deg: float, lat_deg: float, lst_deg: float) -> tuple:
    """Topocentric-ish alt/az in degrees from J2000 RA/Dec and local sidereal time."""
    ha = math.radians((lst_deg - ra_deg + 180.0) % 360.0 - 180.0)
    dec = math.radians(dec_deg)
    lat = math.radians(lat_deg)
    sin_alt = math.sin(dec) * math.sin(lat) + math.cos(dec) * math.cos(lat) * math.cos(ha)
    alt = math.degrees(math.asin(max(-1.0, min(1.0, sin_alt))))
    y = -math.sin(ha) * math.cos(dec)
    x = math.sin(dec) * math.cos(lat) - math.cos(dec) * math.sin(lat) * math.cos(ha)
    az = math.degrees(math.atan2(y, x)) % 360.0
    return (round(alt, 1), round(az, 1))


def _jsky_projection(almanac: Any, lat: Optional[float]) -> Dict[str, Any]:
    """Project the Hipparcos star field and constellation polylines for the sky dome."""
    if lat is None:
        return {'field': [], 'lines': []}
    lst = _jfloat(almanac, 'sidereal_time')
    if lst is None:
        return {'field': [], 'lines': []}
    sky = _jload_sky()
    field = []
    for s in sky.get('stars', []):
        alt, az = _jalt_az(s['ra'], s['dec'], lat, lst)
        if alt > -2:
            field.append({'alt': alt, 'az': az, 'mag': round(s['mag'], 2)})
    field.sort(key=lambda s: s['mag'])
    lines = []
    for poly in sky.get('lines', []):
        pts = []
        for ra, dec, _mag in poly['pts']:
            alt, az = _jalt_az(ra, dec, lat, lst)
            if alt > -2:
                pts.append({'alt': alt, 'az': az})
        if len(pts) > 1:
            lines.append({'abbr': poly['abbr'], 'pts': pts})
    return {'field': field, 'lines': lines}


class AICardsExtensions(SearchList):
    """Dynamically gathers metadata about all loaded/installed WeeWX extensions
    from `weewx.conf` [Extensions] and Python module runtime at server startup,
    exposing `$installed_extensions`, safe record helpers, and NOAA monthly report generation.
    """

    def __init__(self, generator=None):
        SearchList.__init__(self, generator)
        self.generator = generator
        self.config_dict = getattr(generator, 'config_dict', {}) if generator else {}
        self.timespan = None
        self.db_lookup = None

    def get_extension_list(self, timespan=None, db_lookup=None) -> List[Dict[str, Any]]:
        self.timespan = timespan
        self.db_lookup = db_lookup
        try:
            extensions = self.discover_extensions()
        except Exception:
            extensions = []
        return [
            {
                'installed_extensions': extensions,
                'ai_cards': self,
            }
        ]

    def get_archive_records(self, time_delta: int = 86400, step_secs: int = 0) -> List[Dict[str, Any]]:
        """Fetch real database archive records directly from WeeWX's database manager,
        optionally downsampling by `step_secs` (e.g. 3600 for 1 hour, 10800 for 3 hours).
        """
        records = []
        if hasattr(self, 'db_lookup') and self.db_lookup:
            try:
                dbm = self.db_lookup()
                stop_ts = self.timespan.stop if (self.timespan and hasattr(self.timespan, 'stop')) else int(time.time())
                start_ts = stop_ts - int(time_delta)
                raw_records = list(dbm.genBatchRecords(start_ts, stop_ts))
                if raw_records:
                    if step_secs <= 0:
                        records = raw_records
                    else:
                        last_bucket = -1
                        for r in raw_records:
                            ts = self.get_raw(r, 'dateTime')
                            if ts is not None:
                                bucket = int(ts) // int(step_secs)
                                if bucket != last_bucket:
                                    records.append(r)
                                    last_bucket = bucket
                        if not records and raw_records:
                            records = raw_records
                    if records:
                        return records
            except Exception:
                pass
        return self._mock_records(time_delta, step_secs if step_secs > 0 else 300)

    def _mock_records(self, time_delta: int, step_secs: int = 300) -> List[Dict[str, Any]]:
        """Generate mock records for offline rendering tests."""
        now = int(time.time())
        t0 = now - int(time_delta)
        step = max(int(step_secs), 300)
        recs = []
        curr_ts = t0
        i = 0
        while curr_ts <= now:
            recs.append({
                'dateTime': curr_ts,
                'outTemp': 50.0 + (i % 15) - 5,
                'dewpoint': 40.0 + (i % 10) - 3,
                'outHumidity': 60 + (i % 25),
                'windSpeed': 5.0 + (i % 8),
                'windGust': 8.0 + (i % 12),
                'windDir': 270,
                'rain': 0.01 if i % 12 == 0 else 0.0,
                'barometer': 29.90 + (i % 10) * 0.01,
                'radiation': 200.0 + (i % 400) if (i % 24 < 14) else 0.0,
            })
            curr_ts += step
            i += 1
        return recs

    def get_archive_time_bounds(self) -> tuple:
        """Return ``(first_ts, last_ts)`` of the historical WeeWX archive.

        Queried directly at report generation time (never cached) so year
        rollover and newly imported historical records show up on the next
        report cycle without restarting WeeWX.
        """
        dbm = None
        try:
            if getattr(self, 'db_lookup', None):
                dbm = self.db_lookup()
        except Exception:
            dbm = None
        if dbm is None:
            return (None, None)

        first_ts = last_ts = None
        try:
            first_ts = dbm.firstGoodStamp()
            last_ts = dbm.lastGoodStamp()
        except Exception:
            first_ts = last_ts = None

        if first_ts is None or last_ts is None:
            try:
                table = getattr(dbm, 'table_name', 'archive')
                row = dbm.getSql("SELECT MIN(dateTime), MAX(dateTime) FROM %s" % table)
                if row:
                    if first_ts is None:
                        first_ts = row[0]
                    if last_ts is None:
                        last_ts = row[1]
            except Exception:
                pass
        return (first_ts, last_ts)

    def get_available_months(self) -> List[Dict[str, Any]]:
        """Return every month from the first archive record through the current month.

        Computed from the database bounds and the current local date on each
        report generation, so newly reached years appear automatically.
        """
        today = datetime.date.today()
        first_ts, _last_ts = self.get_archive_time_bounds()
        start = None
        if first_ts is not None:
            try:
                first_dt = datetime.date.fromtimestamp(float(first_ts))
                if first_dt <= today:
                    start = datetime.date(first_dt.year, first_dt.month, 1)
            except (OverflowError, OSError, TypeError, ValueError):
                start = None
        if start is None:
            # Offline / empty archive fallback: most recent 12 months.
            year, month = today.year, today.month - 11
            while month <= 0:
                month += 12
                year -= 1
            start = datetime.date(year, month, 1)

        end = datetime.date(today.year, today.month, 1)
        out = []
        curr = start
        # Guard against corrupt timestamps: at most 100 years of months.
        while curr <= end and len(out) < 1200:
            out.append({
                'year': curr.year,
                'month': curr.month,
                'key': f"{curr.year}-{curr.month:02d}",
                'label': curr.strftime('%B %Y'),
            })
            if curr.month == 12:
                curr = datetime.date(curr.year + 1, 1, 1)
            else:
                curr = datetime.date(curr.year, curr.month + 1, 1)
        out.reverse()
        return out

    def get_available_years(self) -> List[int]:
        """Return every year from the first archive record through the current year (newest first)."""
        today = datetime.date.today()
        first_ts, _last_ts = self.get_archive_time_bounds()
        start_year = None
        if first_ts is not None:
            try:
                y = datetime.date.fromtimestamp(float(first_ts)).year
                if y <= today.year:
                    start_year = max(y, today.year - 100)
            except (OverflowError, OSError, TypeError, ValueError):
                start_year = None
        if start_year is None:
            years = sorted(list({m['year'] for m in self.get_available_months()}), reverse=True)
            return years or [today.year]
        return list(range(today.year, start_year - 1, -1))

    def get_noaa_reports_dict(self, station_name: Any = '', altitude: Any = '', latitude: Any = '', longitude: Any = '') -> List[Dict[str, Any]]:
        """Return generated NOAA monthly summary report objects for all available months."""
        months = self.get_available_months()
        reports = []
        for m in months:
            text = self.generate_noaa_month_summary(m['year'], m['month'], station_name, altitude, latitude, longitude)
            reports.append({
                'key': m['key'],
                'year': m['year'],
                'month': m['month'],
                'label': m['label'],
                'text': text,
            })
        return reports

    def get_noaa_year_reports_dict(self, station_name: Any = '', altitude: Any = '', latitude: Any = '', longitude: Any = '') -> List[Dict[str, Any]]:
        """Return generated NOAA annual summary report objects for all available years."""
        years = self.get_available_years()
        reports = []
        for yr in years:
            text = self.generate_noaa_year_summary(yr, station_name, altitude, latitude, longitude)
            reports.append({
                'key': str(yr),
                'year': yr,
                'label': f"Annual Summary {yr}",
                'text': text,
            })
        return reports

    def _noaa_db_identity(self) -> str:
        """Identify the archive database without its mtime (which changes on
        every archive record, so it cannot be used as a cache invalidation key).
        """
        parts = []
        try:
            dbm = self.db_lookup() if getattr(self, 'db_lookup', None) else None
            if dbm is not None:
                parts.append(str(getattr(dbm, 'database_name', '')))
        except Exception:
            pass
        root = str(self.config_dict.get('WEEWX_ROOT', '') or '')
        if root:
            parts.append(root)
        return '|'.join(parts)

    @staticmethod
    def _noaa_cache_get(key: Any, ttl: Optional[int]) -> Optional[str]:
        entry = _NOAA_CACHE.get(key)
        if not entry:
            return None
        if ttl is not None and (time.time() - entry['ts']) >= ttl:
            return None
        return entry['text']

    @staticmethod
    def _noaa_cache_put(key: Any, text: str, ttl: Optional[int] = None) -> None:
        now = time.time()
        if len(_NOAA_CACHE) >= _NOAA_CACHE_MAX and key not in _NOAA_CACHE:
            # Prefer evicting expired time-limited entries first.
            for k in list(_NOAA_CACHE.keys()):
                ent = _NOAA_CACHE.get(k) or {}
                ent_ttl = ent.get('ttl')
                if ent_ttl is not None and (now - ent.get('ts', 0)) >= ent_ttl:
                    _NOAA_CACHE.pop(k, None)
            if len(_NOAA_CACHE) >= _NOAA_CACHE_MAX:
                # Still over the cap: drop the oldest entries to make room.
                oldest = sorted(_NOAA_CACHE.items(), key=lambda kv: kv[1].get('ts', 0))
                for k, _ in oldest[:len(_NOAA_CACHE) - _NOAA_CACHE_MAX + 1]:
                    _NOAA_CACHE.pop(k, None)
        _NOAA_CACHE[key] = {'ts': now, 'ttl': ttl, 'text': text}

    def generate_noaa_month_summary(self, year: int, month: int, station_name: Any = '', altitude: Any = '', latitude: Any = '', longitude: Any = '') -> str:
        """Generate standard NOAA Monthly Weather Summary text for a specified year and month."""
        s_name = str(station_name.raw if hasattr(station_name, 'raw') else (station_name or self.config_dict.get('Station', {}).get('location', 'Nab Lake Weather')))
        s_alt = str(altitude.raw if hasattr(altitude, 'raw') else (altitude or self.config_dict.get('Station', {}).get('altitude', '30 ft')))
        s_lat = str(latitude.raw if hasattr(latitude, 'raw') else (latitude or self.config_dict.get('Station', {}).get('latitude', '42.5')))
        s_lon = str(longitude.raw if hasattr(longitude, 'raw') else (longitude or self.config_dict.get('Station', {}).get('longitude', '-71.0')))

        now_tt = time.localtime()
        cache_key = ('month', year, month, self._noaa_db_identity(), (s_name, s_alt, s_lat, s_lon))
        cache_ttl = (_NOAA_CACHE_CURRENT_TTL
                     if (year, month) == (now_tt.tm_year, now_tt.tm_mon)
                     else _NOAA_CACHE_PAST_TTL)
        cached_text = self._noaa_cache_get(cache_key, cache_ttl)
        if cached_text is not None:
            return cached_text

        lat_str = str(self._format_noaa_lat(s_lat))
        lon_str = str(self._format_noaa_lon(s_lon))

        month_date = datetime.date(year, month, 1)
        month_name = month_date.strftime('%B').upper()

        # Single column specification drives headers, dividers, data rows and
        # the summary row so every column stays vertically aligned even when
        # time strings vary in length (e.g. '10:35pm' vs '2:00pm').
        ncols = [
            # (top label, middle label, bottom label, width, align)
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
        col_gap = '  '

        def _cell(val, width, align):
            s = str(val)[:width]
            if align == 'r':
                return s.rjust(width)
            if align == 'c':
                return s.center(width)
            return s.ljust(width)

        def _row(values, aligns=None):
            if aligns is None:
                return col_gap.join(
                    _cell(v, c[3], c[4]) for v, c in zip(values, ncols)
                ).rstrip()
            return col_gap.join(
                _cell(v, c[3], a) for v, c, a in zip(values, ncols, aligns)
            ).rstrip()

        table_width = sum(c[3] for c in ncols) + len(col_gap) * (len(ncols) - 1)
        header_lines = [
            f"MONTHLY SUMMARY FOR: {month_name} {year}".center(table_width).rstrip(),
            f"NAME: {s_name}   ELEV: {s_alt}   LAT: {lat_str}   LONG: {lon_str}",
            "TEMPERATURE (°F), RAIN (in), WIND SPEED (mph)".center(table_width).rstrip(),
            "",
            col_gap.join(_cell(c[0], c[3], 'c') for c in ncols).rstrip(),
            col_gap.join(_cell(c[1], c[3], 'c') for c in ncols).rstrip(),
            col_gap.join(_cell(c[2], c[3], 'c') for c in ncols).rstrip(),
            "-" * table_width,
        ]

        days_in_month = 31
        if month in (4, 6, 9, 11):
            days_in_month = 30
        elif month == 2:
            is_leap = (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))
            days_in_month = 29 if is_leap else 28

        day_stats = []
        has_db = bool(hasattr(self, 'db_lookup') and self.db_lookup)
        if has_db:
            try:
                dbm = self.db_lookup()
                # One DB query for the entire month instead of one per day,
                # bucketed by local calendar day. Results are identical to
                # per-day queries (same record order and arithmetic).
                next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)
                ts1 = int(datetime.datetime(year, month, 1, 0, 0, 0).timestamp())
                ts2 = int(datetime.datetime(next_y, next_m, 1, 0, 0, 0).timestamp()) - 1
                by_day = {}
                for r in dbm.genBatchRecords(ts1, ts2):
                    rts = self.get_raw(r, 'dateTime')
                    if rts is None:
                        continue
                    dnum = int(time.localtime(rts).tm_mday)
                    if 1 <= dnum <= days_in_month:
                        by_day.setdefault(dnum, []).append(r)

                for d in range(1, days_in_month + 1):
                    recs = by_day.get(d, [])
                    if recs:
                        t_vals = []
                        w_vals = []
                        r_vals = []
                        for r in recs:
                            tv = self.get_raw(r, 'outTemp')
                            if tv is not None:
                                t_vals.append(tv)
                            wv = self.get_raw(r, 'windSpeed')
                            if wv is not None:
                                w_vals.append(wv)
                            rv = self.get_raw(r, 'rain')
                            if rv is not None:
                                r_vals.append(rv)

                        if t_vals:
                            hi_t = max(t_vals)
                            lo_t = min(t_vals)
                            mean_t = sum(t_vals) / len(t_vals)
                            hi_rec = next(r for r in recs if self.get_raw(r, 'outTemp') == hi_t)
                            lo_rec = next(r for r in recs if self.get_raw(r, 'outTemp') == lo_t)
                            hi_time = self.get_time(self.get_raw(hi_rec, 'dateTime'), '%-I:%M%p').lower()
                            lo_time = self.get_time(self.get_raw(lo_rec, 'dateTime'), '%-I:%M%p').lower()
                            heat_deg = max(65.0 - mean_t, 0.0)
                            cool_deg = max(mean_t - 65.0, 0.0)
                            tot_rain = sum(r_vals) if r_vals else 0.0
                            avg_w = sum(w_vals) / len(w_vals) if w_vals else 0.0
                            hi_w = max(w_vals) if w_vals else 0.0
                            hi_w_rec = next((r for r in recs if self.get_raw(r, 'windSpeed') == hi_w), recs[0])
                            hi_w_time = self.get_time(self.get_raw(hi_w_rec, 'dateTime'), '%-I:%M%p').lower()
                            dom_dir = self.get_wind_dir(hi_w_rec) or 'N'

                            day_stats.append({
                                'day': d, 'mean_t': mean_t, 'hi_t': hi_t, 'hi_time': hi_time,
                                'lo_t': lo_t, 'lo_time': lo_time, 'heat': heat_deg, 'cool': cool_deg,
                                'rain': tot_rain, 'avg_w': avg_w, 'hi_w': hi_w, 'hi_w_time': hi_w_time,
                                'dom_dir': dom_dir
                            })
            except Exception:
                pass

        lines = list(header_lines)
        if not day_stats and has_db:
            lines.append("")
            lines.append("NO ARCHIVE DATA AVAILABLE FOR THIS MONTH")
            text = "\n".join(lines)
            self._noaa_cache_put(cache_key, text, cache_ttl)
            return text

        if not day_stats:
            for d in range(1, days_in_month + 1):
                day_stats.append({
                    'day': d, 'mean_t': 64.0 + (d % 5), 'hi_t': 75.0 + (d % 8), 'hi_time': '2:15pm',
                    'lo_t': 52.0 + (d % 4), 'lo_time': '6:30am', 'heat': 1.0, 'cool': 0.0,
                    'rain': 0.12 if d % 7 == 0 else 0.0, 'avg_w': 4.2, 'hi_w': 14.0, 'hi_w_time': '3:10pm',
                    'dom_dir': 'SW'
                })

        tot_rain = sum(s['rain'] for s in day_stats)
        tot_heat = sum(s['heat'] for s in day_stats)
        tot_cool = sum(s['cool'] for s in day_stats)
        mean_month_t = sum(s['mean_t'] for s in day_stats) / len(day_stats)
        max_hi_t = max(s['hi_t'] for s in day_stats)
        min_hi_t = min(s['hi_t'] for s in day_stats)
        max_lo_t = max(s['lo_t'] for s in day_stats)
        min_lo_t = min(s['lo_t'] for s in day_stats)
        max_hi_t_day = next(s['day'] for s in day_stats if s['hi_t'] == max_hi_t)
        min_hi_t_day = next(s['day'] for s in day_stats if s['hi_t'] == min_hi_t)
        max_lo_t_day = next(s['day'] for s in day_stats if s['lo_t'] == max_lo_t)
        min_lo_t_day = next(s['day'] for s in day_stats if s['lo_t'] == min_lo_t)

        max_daily_rain = max(s['rain'] for s in day_stats)
        max_rain_day = next(s['day'] for s in day_stats if s['rain'] == max_daily_rain)
        days_rain_01 = sum(1 for s in day_stats if s['rain'] >= 0.01)
        days_rain_10 = sum(1 for s in day_stats if s['rain'] >= 0.10)
        days_rain_100 = sum(1 for s in day_stats if s['rain'] >= 1.00)

        for s in day_stats:
            lines.append(_row([
                f"{s['day']:02d}",
                f"{s['mean_t']:.1f}",
                f"{s['hi_t']:.1f}",
                s['hi_time'],
                f"{s['lo_t']:.1f}",
                s['lo_time'],
                f"{s['heat']:.1f}",
                f"{s['cool']:.1f}",
                f"{s['rain']:.2f}",
                f"{s['avg_w']:.1f}",
                f"{s['hi_w']:.1f}",
                s['hi_w_time'],
                s['dom_dir'],
            ]))

        max_hi_w = max(s['hi_w'] for s in day_stats)
        max_hi_w_day = next(s['day'] for s in day_stats if s['hi_w'] == max_hi_w)
        mean_avg_w = sum(s['avg_w'] for s in day_stats) / len(day_stats)
        lines.append("-" * table_width)
        # Summary row: mean of daily means, extreme high/low with day of month
        # (centered in the TIME columns), degree-day/rain totals, mean wind and
        # peak wind speed with its day of month.
        summary_aligns = [c[4] for c in ncols]
        summary_aligns[3] = summary_aligns[5] = summary_aligns[11] = 'c'
        lines.append(_row([
            '',
            f"{mean_month_t:.1f}",
            f"{max_hi_t:.1f}", str(max_hi_t_day),
            f"{min_lo_t:.1f}", str(min_lo_t_day),
            f"{tot_heat:.1f}", f"{tot_cool:.1f}",
            f"{tot_rain:.2f}", f"{mean_avg_w:.1f}", f"{max_hi_w:.1f}", str(max_hi_w_day),
            '',
        ], summary_aligns))
        lines.append("")
        lines.append("")
        lines.append(f"MAX MAXIMUM: {max_hi_t:.1f} ON {month:02d}/{max_hi_t_day:02d}/{year % 100:02d}")
        lines.append(f"MIN MAXIMUM: {min_hi_t:.1f} ON {month:02d}/{min_hi_t_day:02d}/{year % 100:02d}")
        lines.append(f"MAX MINIMUM: {max_lo_t:.1f} ON {month:02d}/{max_lo_t_day:02d}/{year % 100:02d}")
        lines.append(f"MIN MINIMUM: {min_lo_t:.1f} ON {month:02d}/{min_lo_t_day:02d}/{year % 100:02d}")
        lines.append("")
        lines.append(f"MAXIMUM RAIN IN A DAY: {max_daily_rain:5.2f} ON {month:02d}/{max_rain_day:02d}/{year % 100:02d}")
        lines.append(f"DAYS WITH RAIN > 0.01 in: {days_rain_01}")
        lines.append(f"DAYS WITH RAIN > 0.10 in: {days_rain_10}")
        lines.append(f"DAYS WITH RAIN > 1.00 in: {days_rain_100}")

        text = "\n".join(lines)
        self._noaa_cache_put(cache_key, text, cache_ttl)
        return text

    @staticmethod
    def _noaa_column_table(ncols, col_gap='  '):
        """Build layout helpers for a fixed-column monospace report table.

        Every ncols entry is (top_label, mid_label, bottom_label, width, align).
        One column spec drives header label lines, dividers, data rows, and the
        summary row, so a header label and its data always occupy the exact same
        character slice and columns can never drift apart vertically.
        """
        widths = [c[3] for c in ncols]
        table_width = sum(widths) + len(col_gap) * (len(ncols) - 1)
        starts = []
        pos = 0
        for w in widths:
            starts.append(pos)
            pos += w + len(col_gap)

        def cell(val, width, align):
            s = str(val)[:width]
            if align == 'r':
                return s.rjust(width)
            if align == 'l':
                return s.ljust(width)
            return s.center(width)

        def row(values, aligns=None):
            if aligns is None:
                cells = [cell(v, c[3], c[4]) for v, c in zip(values, ncols)]
            else:
                cells = [cell(v, c[3], a) for v, c, a in zip(values, ncols, aligns)]
            return col_gap.join(cells).rstrip()

        def label_lines(group_spans=None):
            # Build full-width (non-rstripped) lines first so group spans at the
            # right edge still have their exact slice bounds available.
            raw_lines = [
                col_gap.join(cell(c[idx], c[3], 'c') for c in ncols)
                for idx in range(3)
            ]
            if group_spans:
                for line_idx, first_col, last_col, text in group_spans:
                    s0 = starts[first_col]
                    s1 = starts[last_col] + widths[last_col]
                    span_w = s1 - s0
                    seg = str(text)[:span_w].center(span_w)
                    raw_lines[line_idx] = raw_lines[line_idx][:s0] + seg + raw_lines[line_idx][s1:]
            out = [ln.rstrip() for ln in raw_lines]
            # Drop any leading all-blank label lines (e.g. wind table has no top labels).
            while out and not out[0]:
                out.pop(0)
            return out

        return {
            'width': table_width,
            'starts': starts,
            'divider': '-' * table_width,
            'row': row,
            'label_lines': label_lines,
        }

    @staticmethod
    def _vector_compass(vx: float, vy: float) -> str:
        deg = (math.degrees(math.atan2(vx, vy)) + 360.0) % 360.0
        return AICardsExtensions._compass16(deg)

    def generate_noaa_year_summary(self, year: int, station_name: Any = '', altitude: Any = '', latitude: Any = '', longitude: Any = '') -> str:
        """Generate NOAA Annual Climatological Summary text for a specified year.

        Three separate tables (Temperature, Precipitation, Wind Speed) matching
        the classic climatological layout, each driven by a single column spec
        so every header label sits directly over its data column.
        Degree days, mean max/min, threshold day counts, daily max rain, and
        rain-over day counts are computed from per-calendar-day archive data
        using one DB query for the whole year.
        """
        year = int(year)
        s_name = str(station_name.raw if hasattr(station_name, 'raw') else (station_name or self.config_dict.get('Station', {}).get('location', 'Nab Lake Weather')))
        s_alt = self._format_noaa_elev(altitude)
        s_lat = str(latitude.raw if hasattr(latitude, 'raw') else (latitude or self.config_dict.get('Station', {}).get('latitude', '42.5')))
        s_lon = str(longitude.raw if hasattr(longitude, 'raw') else (longitude or self.config_dict.get('Station', {}).get('longitude', '-71.0')))

        cache_key = ('year', year, self._noaa_db_identity(), (s_name, s_alt, s_lat, s_lon))
        cache_ttl = (_NOAA_CACHE_CURRENT_TTL
                     if year == time.localtime().tm_year
                     else _NOAA_CACHE_PAST_TTL)
        cached_text = self._noaa_cache_get(cache_key, cache_ttl)
        if cached_text is not None:
            return cached_text

        lat_str = str(self._format_noaa_lat(s_lat))
        lon_str = str(self._format_noaa_lon(s_lon))

        # CITY / STATE from Station config if set, else parsed from location
        # (e.g. 'Nab Lake, Westford MA' -> CITY: Westford, STATE: MA).
        st_cfg = self.config_dict.get('Station', {}) or {}
        city = str(st_cfg.get('city', '') or '').strip()
        state = str(st_cfg.get('state', '') or '').strip()
        if ',' in s_name:
            _, after_comma = s_name.split(',', 1)
            tokens = after_comma.strip().split()
            parsed_state = ''
            parsed_city = after_comma.strip()
            if len(tokens) >= 2 and len(tokens[-1]) == 2 and tokens[-1].isalpha():
                parsed_state = tokens[-1].upper()
                parsed_city = ' '.join(tokens[:-1])
            if not city:
                city = parsed_city
            if not state:
                state = parsed_state
        elif not city:
            city = s_name
        if not state:
            ex_cfg = self.config_dict.get('Extras', {}) or {}
            lid = str(ex_cfg.get('nws_lid') or ex_cfg.get('lid') or '').strip()
            if len(lid) >= 2 and lid[:2].isalpha():
                state = lid[:2].upper()

        header_block = [
            f"ANNUAL CLIMATOLOGICAL SUMMARY for {year}",
            "",
            f"{'NAME: ' + s_name:<33s}{'CITY: ' + city:<20s}STATE: {state}".rstrip(),
            f"{'ELEV: ' + s_alt:<17s}{'LAT: ' + lat_str:<19s}LONG: {lon_str}",
        ]

        # Column specs: (top, mid, bottom, width, align).
        temp_cols = [
            ('', '', 'YR', 2, 'r'),
            ('', '', 'MO', 2, 'r'),
            ('', 'MEAN', 'MAX', 5, 'r'),
            ('', 'MEAN', 'MIN', 5, 'r'),
            ('', '', 'MEAN', 5, 'r'),
            ('DEP.', 'FROM', 'NORM', 6, 'r'),
            ('HEAT', 'DEG', 'DAYS', 6, 'r'),
            ('COOL', 'DEG', 'DAYS', 6, 'r'),
            ('', '', 'HI', 5, 'r'),
            ('', '', 'DATE', 5, 'r'),
            ('', '', 'LOW', 5, 'r'),
            ('', '', 'DATE', 5, 'r'),
            ('', 'MAX', '>=90', 5, 'r'),
            ('', 'MAX', '<=32', 5, 'r'),
            ('', 'MIN', '<=32', 5, 'r'),
            ('', 'MIN', '<=0', 5, 'r'),
        ]
        precip_cols = [
            ('', '', 'YR', 2, 'r'),
            ('', '', 'MO', 2, 'r'),
            ('', '', 'TOTAL', 6, 'r'),
            ('DEP.', 'FROM', 'NORM', 6, 'r'),
            ('MAX', 'OBS.', 'DAY', 5, 'r'),
            ('', '', 'DATE', 5, 'r'),
            ('', '', '.01', 5, 'r'),
            ('', '', '.10', 5, 'r'),
            ('', '', '1.00', 5, 'r'),
        ]
        wind_cols = [
            ('', '', 'YR', 2, 'r'),
            ('', '', 'MO', 2, 'r'),
            ('', '', 'AVG.', 6, 'r'),
            ('', '', 'HI', 5, 'r'),
            ('', '', 'DATE', 5, 'r'),
            ('', 'DOM', 'DIR', 5, 'c'),
        ]
        col_gap = '  '
        t_tbl = self._noaa_column_table(temp_cols, col_gap)
        p_tbl = self._noaa_column_table(precip_cols, col_gap)
        w_tbl = self._noaa_column_table(wind_cols, col_gap)
        section_width = t_tbl['width']

        MONTH_ABBR = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
                      "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
        yr2 = f"{year % 100:02d}"
        is_leap = (year % 4 == 0 and (year % 100 != 0 or year % 400 == 0))

        mrows: List[Optional[Dict[str, Any]]] = []
        has_db = bool(hasattr(self, 'db_lookup') and self.db_lookup)

        if has_db:
            try:
                dbm = self.db_lookup()
                # Single DB query for the entire year, bucketed by local (month, day).
                ts1 = int(datetime.datetime(year, 1, 1, 0, 0, 0).timestamp())
                ts2 = int(datetime.datetime(year + 1, 1, 1, 0, 0, 0).timestamp()) - 1
                by_day: Dict[Any, list] = {}
                for r in dbm.genBatchRecords(ts1, ts2):
                    rts = self.get_raw(r, 'dateTime')
                    if rts is None:
                        continue
                    lt = time.localtime(rts)
                    if lt.tm_year != year:
                        continue
                    by_day.setdefault((int(lt.tm_mon), int(lt.tm_mday)), []).append(r)

                for m in range(1, 13):
                    days_in_m = 31 if m in (1, 3, 5, 7, 8, 10, 12) else (30 if m in (4, 6, 9, 11) else (29 if is_leap else 28))

                    sum_dhi = sum_dlo = sum_dmean = 0.0
                    heat_exact = cool_exact = 0.0
                    n_tdays = 0
                    hi_t = lo_t = None
                    hi_day = lo_day = 0
                    ge90 = le32_max = le32_min = le0_min = 0

                    rain_total = 0.0
                    max_day_rain = None
                    max_rain_day = 0
                    nr_days = 0
                    over_01 = over_10 = over_100 = 0

                    sum_w = 0.0
                    cnt_w = 0
                    hi_w = None
                    hi_w_day = 0
                    vx = vy = ux = uy = 0.0

                    for d in range(1, days_in_m + 1):
                        recs = by_day.get((m, d), [])
                        if not recs:
                            continue

                        t_vals = []
                        w_vals = []
                        r_vals = []
                        for r in recs:
                            tv = self.get_raw(r, 'outTemp')
                            if tv is not None:
                                t_vals.append(tv)
                            wv = self.get_raw(r, 'windSpeed')
                            if wv is not None:
                                w_vals.append(wv)
                                wd = self.get_raw(r, 'windDir')
                                if wd is not None:
                                    try:
                                        rad = math.radians(float(wd))
                                        vx += wv * math.sin(rad)
                                        vy += wv * math.cos(rad)
                                        ux += math.sin(rad)
                                        uy += math.cos(rad)
                                    except Exception:
                                        pass
                            rv = self.get_raw(r, 'rain')
                            if rv is not None:
                                r_vals.append(rv)

                        if t_vals:
                            d_hi = max(t_vals)
                            d_lo = min(t_vals)
                            # Classic climatological daily mean = (high + low) / 2.
                            d_mean = (d_hi + d_lo) / 2.0
                            sum_dhi += d_hi
                            sum_dlo += d_lo
                            sum_dmean += d_mean
                            n_tdays += 1
                            heat_exact += max(65.0 - d_mean, 0.0)
                            cool_exact += max(d_mean - 65.0, 0.0)
                            if d_hi >= 90.0:
                                ge90 += 1
                            if d_hi <= 32.0:
                                le32_max += 1
                            if d_lo <= 32.0:
                                le32_min += 1
                            if d_lo <= 0.0:
                                le0_min += 1
                            if hi_t is None or d_hi > hi_t:
                                hi_t = d_hi
                                hi_day = d
                            if lo_t is None or d_lo < lo_t:
                                lo_t = d_lo
                                lo_day = d

                        if r_vals:
                            day_rain = sum(r_vals)
                            rain_total += day_rain
                            nr_days += 1
                            if max_day_rain is None or day_rain > max_day_rain:
                                max_day_rain = day_rain
                                max_rain_day = d
                            # Round to 4 decimals so gauge-tip sums like
                            # 0.01+0.02 never miss >= thresholds on float dust.
                            dr4 = round(day_rain, 4)
                            if dr4 >= 0.01:
                                over_01 += 1
                            if dr4 >= 0.10:
                                over_10 += 1
                            if dr4 >= 1.00:
                                over_100 += 1

                        if w_vals:
                            day_hi_w = max(w_vals)
                            if hi_w is None or day_hi_w > hi_w:
                                hi_w = day_hi_w
                                hi_w_day = d
                            sum_w += sum(w_vals)
                            cnt_w += len(w_vals)

                    if n_tdays == 0 and nr_days == 0 and cnt_w == 0:
                        mrows.append(None)
                        continue

                    if abs(vx) < 1e-9 and abs(vy) < 1e-9:
                        vx_m, vy_m = ux, uy
                    else:
                        vx_m, vy_m = vx, vy
                    dom_dir = self._vector_compass(vx_m, vy_m) if (abs(vx_m) > 1e-9 or abs(vy_m) > 1e-9) else 'N'

                    mrows.append({
                        'month': m,
                        'month_abbr': MONTH_ABBR[m - 1],
                        'mean_max': (sum_dhi / n_tdays) if n_tdays else None,
                        'mean_min': (sum_dlo / n_tdays) if n_tdays else None,
                        'mean_t': (sum_dmean / n_tdays) if n_tdays else None,
                        # Climate normals table not configured -> 0.0 departure,
                        # matching the requested climatological layout.
                        'heat_days': int(round(heat_exact)) if n_tdays else None,
                        'cool_days': int(round(cool_exact)) if n_tdays else None,
                        'hi_t': hi_t,
                        'hi_day': hi_day if hi_t is not None else None,
                        'lo_t': lo_t,
                        'lo_day': lo_day if lo_t is not None else None,
                        'ge90': ge90 if n_tdays else None,
                        'le32_max': le32_max if n_tdays else None,
                        'le32_min': le32_min if n_tdays else None,
                        'le0_min': le0_min if n_tdays else None,
                        'rain_total': rain_total if nr_days else None,
                        'max_day_rain': max_day_rain,
                        'max_rain_day': max_rain_day if max_day_rain is not None else None,
                        'over_01': over_01 if nr_days else None,
                        'over_10': over_10 if nr_days else None,
                        'over_100': over_100 if nr_days else None,
                        'avg_w': (sum_w / cnt_w) if cnt_w else None,
                        'hi_w': hi_w,
                        'hi_w_day': hi_w_day if hi_w is not None else None,
                        'dom_dir': dom_dir if cnt_w else None,
                        'vx': vx_m,
                        'vy': vy_m,
                        'ux': ux,
                        'uy': uy,
                    })
            except Exception:
                mrows = [None] * 12

        def _f1(v):
            return '' if v is None else f"{v:.1f}"

        def _f2(v):
            return '' if v is None else f"{v:.2f}"

        def _i(v):
            return '' if v is None else str(int(v))

        lines = list(header_block)
        if not any(m is not None for m in mrows):
            lines.append("")
            lines.append("NO ARCHIVE DATA AVAILABLE FOR THIS YEAR")
            text = "\n".join(lines)
            self._noaa_cache_put(cache_key, text, cache_ttl)
            return text

        # ---- 1. TEMPERATURE table ----
        lines.append("")
        lines.append("")
        lines.append(f"TEMPERATURE (°F), HEAT BASE 65.0, COOL BASE 65.0".center(section_width).rstrip())
        lines.extend(t_tbl['label_lines']())
        lines.append(t_tbl['divider'])
        for idx, m in enumerate(mrows):
            mo_num = idx + 1
            if m is None:
                vals = [yr2, str(mo_num)] + [''] * 14
            else:
                vals = [
                    yr2, str(mo_num), _f1(m['mean_max']), _f1(m['mean_min']), _f1(m['mean_t']),
                    '0.0', _i(m['heat_days']), _i(m['cool_days']),
                    _f1(m['hi_t']), _i(m['hi_day']), _f1(m['lo_t']), _i(m['lo_day']),
                    _i(m['ge90']), _i(m['le32_max']), _i(m['le32_min']), _i(m['le0_min']),
                ]
            lines.append(t_tbl['row'](vals))
        lines.append(t_tbl['divider'])

        t_stats = [m for m in mrows if m is not None and m['mean_t'] is not None]
        if t_stats:
            n_ts = len(t_stats)
            max_hi_t = max(m['hi_t'] for m in t_stats)
            min_lo_t = min(m['lo_t'] for m in t_stats)
            max_hi_t_m = next(m for m in t_stats if m['hi_t'] == max_hi_t)
            min_lo_t_m = next(m for m in t_stats if m['lo_t'] == min_lo_t)
            t_sum_vals = [
                '', '',
                _f1(sum(m['mean_max'] for m in t_stats) / n_ts),
                _f1(sum(m['mean_min'] for m in t_stats) / n_ts),
                _f1(sum(m['mean_t'] for m in t_stats) / n_ts),
                '0.0',
                str(sum(m['heat_days'] for m in t_stats)),
                str(sum(m['cool_days'] for m in t_stats)),
                _f1(max_hi_t), max_hi_t_m['month_abbr'],
                _f1(min_lo_t), min_lo_t_m['month_abbr'],
                str(sum(m['ge90'] for m in t_stats)),
                str(sum(m['le32_max'] for m in t_stats)),
                str(sum(m['le32_min'] for m in t_stats)),
                str(sum(m['le0_min'] for m in t_stats)),
            ]
            lines.append(t_tbl['row'](t_sum_vals))

        # ---- 2. PRECIPITATION table ----
        lines.append("")
        lines.append("")
        lines.append("PRECIPITATION (in)".center(section_width).rstrip())
        lines.append("")
        p_spans = [
            (0, 6, 8, 'DAYS OF RAIN'),
            (1, 6, 8, 'OVER'),
        ]
        lines.extend(p_tbl['label_lines'](group_spans=p_spans))
        lines.append(p_tbl['divider'])
        for idx, m in enumerate(mrows):
            mo_num = idx + 1
            if m is None:
                vals = [yr2, str(mo_num)] + [''] * 7
            else:
                vals = [
                    yr2, str(mo_num), _f2(m['rain_total']), '0.00',
                    _f2(m['max_day_rain']), _i(m['max_rain_day']),
                    _i(m['over_01']), _i(m['over_10']), _i(m['over_100']),
                ]
            lines.append(p_tbl['row'](vals))
        lines.append(p_tbl['divider'])

        p_stats = [m for m in mrows if m is not None and m['rain_total'] is not None]
        if p_stats:
            tot_rain = sum(m['rain_total'] for m in p_stats)
            max_day_rain = max(m['max_day_rain'] for m in p_stats)
            max_rain_m = next(m for m in p_stats if m['max_day_rain'] == max_day_rain)
            p_sum_vals = [
                '', '', _f2(tot_rain), '0.00',
                _f2(max_day_rain), max_rain_m['month_abbr'],
                str(sum(m['over_01'] for m in p_stats)),
                str(sum(m['over_10'] for m in p_stats)),
                str(sum(m['over_100'] for m in p_stats)),
            ]
            lines.append(p_tbl['row'](p_sum_vals))

        # ---- 3. WIND SPEED table ----
        lines.append("")
        lines.append("")
        lines.append("WIND SPEED (mph)".center(section_width).rstrip())
        lines.append("")
        lines.extend(w_tbl['label_lines']())
        lines.append(w_tbl['divider'])
        for idx, m in enumerate(mrows):
            mo_num = idx + 1
            if m is None:
                vals = [yr2, str(mo_num)] + [''] * 4
            else:
                vals = [
                    yr2, str(mo_num), _f1(m['avg_w']), _f1(m['hi_w']),
                    _i(m['hi_w_day']), m['dom_dir'] or '',
                ]
            lines.append(w_tbl['row'](vals))
        lines.append(w_tbl['divider'])

        w_stats = [m for m in mrows if m is not None and m['avg_w'] is not None]
        if w_stats:
            avg_w = sum(m['avg_w'] for m in w_stats) / len(w_stats)
            hi_w = max(m['hi_w'] for m in w_stats)
            hi_w_m = next(m for m in w_stats if m['hi_w'] == hi_w)
            y_vx = sum(m['vx'] for m in w_stats)
            y_vy = sum(m['vy'] for m in w_stats)
            if abs(y_vx) < 1e-9 and abs(y_vy) < 1e-9:
                y_vx = sum(m['ux'] for m in w_stats)
                y_vy = sum(m['uy'] for m in w_stats)
            year_dom_dir = self._vector_compass(y_vx, y_vy) if (abs(y_vx) > 1e-9 or abs(y_vy) > 1e-9) else 'N'
            w_sum_vals = [
                '', '', _f1(avg_w), _f1(hi_w), hi_w_m['month_abbr'], year_dom_dir,
            ]
            lines.append(w_tbl['row'](w_sum_vals))

        text = "\n".join(lines)
        self._noaa_cache_put(cache_key, text, cache_ttl)
        return text

    def _mock_records(self, time_delta: int, step_secs: int = 300) -> List[Dict[str, Any]]:
        """Generate mock records for offline rendering tests."""
        now = int(time.time())
        t0 = now - int(time_delta)
        step = max(int(step_secs), 300)
        recs = []
        curr_ts = t0
        i = 0
        while curr_ts <= now:
            recs.append({
                'dateTime': curr_ts,
                'outTemp': 50.0 + (i % 15) - 5,
                'dewpoint': 40.0 + (i % 10) - 3,
                'outHumidity': 60 + (i % 25),
                'windSpeed': 5.0 + (i % 8),
                'windGust': 8.0 + (i % 12),
                'windDir': 270,
                'rain': 0.01 if i % 12 == 0 else 0.0,
                'barometer': 29.90 + (i % 10) * 0.01,
                'radiation': 200.0 + (i % 400) if (i % 24 < 14) else 0.0,
            })
            curr_ts += step
            i += 1
        return recs

    @staticmethod
    def _format_noaa_elev(alt_val: Any) -> str:
        """Format station elevation as '<n> ft' (or 'm' if metric label present)."""
        unit = 'ft'
        s_full = str(alt_val)
        sl = s_full.lower()
        if 'meter' in sl or re.search(r'\d\s*m\b', sl):
            unit = 'm'
        raw = alt_val.raw if hasattr(alt_val, 'raw') else alt_val
        try:
            val = float(str(raw).split()[0])
            return f"{val:.0f} {unit}"
        except Exception:
            m = re.search(r'-?\d+(?:\.\d+)?', s_full)
            if m:
                return f"{float(m.group(0)):.0f} {unit}"
            return s_full.strip()

    @staticmethod
    def _format_noaa_lat(lat_val: Any) -> str:
        if hasattr(lat_val, 'raw'):
            lat_val = lat_val.raw
        try:
            val = float(str(lat_val).split()[0])
            direction = 'N' if val >= 0 else 'S'
            val = abs(val)
            deg = int(val)
            minutes = (val - deg) * 60.0
            return f"{deg:02d}-{minutes:05.2f} {direction}"
        except Exception:
            return str(lat_val)

    @staticmethod
    def _format_noaa_lon(lon_val: Any) -> str:
        if hasattr(lon_val, 'raw'):
            lon_val = lon_val.raw
        try:
            val = float(str(lon_val).split()[0])
            direction = 'E' if val >= 0 else 'W'
            val = abs(val)
            deg = int(val)
            minutes = (val - deg) * 60.0
            return f"{deg:03d}-{minutes:05.2f} {direction}"
        except Exception:
            return str(lon_val)

    @staticmethod
    def get_raw(r: Any, name: str) -> Optional[float]:
        """Safely extract raw numerical value of field `name` from `r`."""
        if r is None:
            return None
        val = None

        if isinstance(r, dict):
            val = r.get(name)
        elif hasattr(r, '__getitem__'):
            try:
                val = r[name]
            except Exception:
                val = None

        if val is None and hasattr(r, name):
            try:
                val = getattr(r, name)
            except Exception:
                val = None

        if val is not None and hasattr(val, 'raw'):
            val = val.raw

        if val is None:
            return None

        try:
            return float(val)
        except Exception:
            return None

    @staticmethod
    def get_time(ts: Any, fmt: str = '%a %-I:%M %p') -> str:
        """Format a unix timestamp into a time string using the local system time."""
        if ts is None:
            return ''
        try:
            t_float = float(ts.raw) if hasattr(ts, 'raw') else float(ts)
            return time.strftime(fmt, time.localtime(t_float))
        except Exception:
            return ''

    def _station_lat_lon(self, latitude: Any = None, longitude: Any = None) -> tuple:
        """Resolve station coordinates from explicit args or ``[Station]`` config."""
        lat = _parse_coord(latitude)
        lon = _parse_coord(longitude)
        if lat is None or lon is None:
            st = self.config_dict.get('Station', {}) if isinstance(self.config_dict, dict) else {}
            if lat is None:
                lat = _parse_coord(st.get('latitude'))
            if lon is None:
                lon = _parse_coord(st.get('longitude'))
        if lat is None or lon is None:
            return (None, None)
        if not (-90.0 <= lat <= 90.0) or not (-360.0 <= lon <= 360.0):
            return (None, None)
        return (lat, lon)

    def is_night_hour(self, ts: Any, latitude: Any = None, longitude: Any = None) -> bool:
        """True when ``ts`` (an hour's start epoch or time tag) is before sunrise or after sunset.

        Day/night is computed from solar position for the station's latitude and
        longitude on that local calendar date, not from NWS ``isDaytime`` flags.
        """
        t_float = _jepoch(ts)
        if t_float is None:
            t_float = _jfloat(ts)
        if t_float is None:
            return False
        lat, lon = self._station_lat_lon(latitude, longitude)
        if lat is None or lon is None:
            return False
        try:
            lt = time.localtime(t_float)
            sr_ts, ss_ts, kind = _solar_day(lat, lon, lt.tm_year, lt.tm_mon, lt.tm_mday)
        except Exception:
            return False
        if kind == 'always_day':
            return False
        if kind == 'always_night':
            return True
        return bool(t_float < sr_ts or t_float >= ss_ts)

    def daylight_info(self, ts: Any, latitude: Any = None, longitude: Any = None) -> Dict[str, Any]:
        """Return sunrise/sunset epoch and clock strings for the local date of ``ts``.

        ``sunrise`` and ``sunset`` are ``'7:13 am'``-style strings (empty on polar
        day/night dates when there is no sunrise or sunset).
        """
        info: Dict[str, Any] = {'sunrise': '', 'sunset': '', 'sunrise_ts': None, 'sunset_ts': None}
        t_float = _jepoch(ts)
        if t_float is None:
            t_float = _jfloat(ts)
        if t_float is None:
            return info
        lat, lon = self._station_lat_lon(latitude, longitude)
        if lat is None or lon is None:
            return info
        try:
            lt = time.localtime(t_float)
            sr_ts, ss_ts, kind = _solar_day(lat, lon, lt.tm_year, lt.tm_mon, lt.tm_mday)
        except Exception:
            return info
        if kind == 'normal' and sr_ts is not None and ss_ts is not None:
            info['sunrise_ts'] = sr_ts
            info['sunset_ts'] = ss_ts
            info['sunrise'] = time.strftime('%I:%M %p', time.localtime(sr_ts)).lstrip('0').lower()
            info['sunset'] = time.strftime('%I:%M %p', time.localtime(ss_ts)).lstrip('0').lower()
        return info

    @staticmethod
    def _compass16(deg: float) -> str:
        directions = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
                      "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
        return directions[int(round(deg / 22.5)) % 16]

    @staticmethod
    def get_wind_dir(r: Any) -> str:
        """Return compass ordinal direction string for wind direction in record `r`."""
        deg = AICardsExtensions.get_raw(r, 'windDir')
        if deg is None:
            return ''
        try:
            return AICardsExtensions._compass16(float(deg))
        except Exception:
            return ''

    # ------------------------------------------------------------------
    # Celestial pages: cached, guarded almanac data for the six subpages
    # ------------------------------------------------------------------

    def celestial_json(self, page: Any, almanac: Any = None, lat: Any = None, lon: Any = None) -> str:
        """Return JSON-safe celestial data for embedding in a <script> tag."""
        try:
            data = self.celestial_data(page, almanac, lat, lon)
            return json.dumps(data, separators=(',', ':'), default=str).replace('</', '<\\/')
        except Exception as e:
            log.debug("AI-Cards: celestial_data(%s) failed: %s", page, e)
            return '{}'

    def celestial_data(self, page: Any, almanac: Any = None, lat: Any = None, lon: Any = None) -> Dict[str, Any]:
        page = str(page or 'today')
        day = time.strftime('%Y-%m-%d', time.localtime())
        key = (page, day, str(lat), str(lon))
        cached = _CELESTIAL_CACHE.get(key)
        if cached and (time.time() - cached['ts']) < _CELESTIAL_CACHE_TTL:
            return cached['data']
        if len(_CELESTIAL_CACHE) > 24:
            _CELESTIAL_CACHE.clear()

        now = time.time()
        sats = self._celestial_configured('Satellites') or list(_SATELLITE_FALLBACK)
        comets = self._celestial_configured('Comets') or list(_COMET_FALLBACK)
        data: Dict[str, Any] = {
            'page': page,
            'coords': self._celestial_coords(lat, lon),
            'generated': int(now),
            'satellite_tags': sats,
            'chips': self._celestial_chips(almanac, now, sats),
        }
        data['sun_moon'] = self._celestial_sun_moon(almanac, now)
        data['bodies'] = self._celestial_bodies_now(almanac, sats)
        data['shower'] = self._celestial_shower(almanac)
        if page == 'sun':
            data['sun'] = self._celestial_sun(almanac, now)
        elif page == 'moon':
            data['moon'] = self._celestial_moon(almanac, now)
        elif page == 'planets':
            data['planets'] = self._celestial_planets(almanac)
        elif page == 'stars':
            data['stars'] = self._celestial_stars(almanac, sats, comets,
                                                 self._celestial_coords(lat, lon).get('lat_deg'))
        elif page == 'satellites':
            data['satellites'] = self._celestial_satellites(almanac, sats, comets)
            data['sky'] = self._celestial_stars(almanac, [], [],
                                               self._celestial_coords(lat, lon).get('lat_deg'))['dome']

        _CELESTIAL_CACHE[key] = {'ts': now, 'data': data}
        return data

    @staticmethod
    def _celestial_coords(lat: Any, lon: Any) -> Dict[str, Any]:
        def fmt(v: Any, pos: str, neg: str) -> str:
            f = _jfloat(v)
            return '' if f is None else '%.2f° %s' % (abs(f), pos if f >= 0 else neg)
        return {
            'lat': fmt(lat, 'N', 'S'),
            'lon': fmt(lon, 'E', 'W'),
            'lat_deg': _jfloat(lat),
            'lon_deg': _jfloat(lon),
        }

    def _celestial_configured(self, section: str) -> List[str]:
        try:
            cfg = self.config_dict or {}
            sky = cfg.get('Skyfield', {}) if isinstance(cfg, dict) else {}
            sub = sky.get(section, {}) if hasattr(sky, 'get') else {}
            if hasattr(sub, 'keys'):
                return [str(k).strip().lower() for k in sub.keys()
                        if str(k).strip() and not str(k).startswith('#')]
        except Exception:
            pass
        return []

    @staticmethod
    def _celestial_label(almanac: Any, tag: str) -> str:
        name = _jtext(almanac, tag + '.label') or _jtext(almanac, tag + '.name')
        if name and '<' not in name and len(name) < 60:
            return name
        return tag.replace('_', ' ').title()

    @staticmethod
    def _celestial_time_tag(alm: Any, path: str, with_date: bool = False) -> Dict[str, Any]:
        val = _jget(alm, path)
        ts = _jepoch(val)
        return {'text': _jclock(ts, with_date) or _jtext(alm, path),
                'clock': _jclock(ts),
                'date': _jclock(ts, True),
                'ts': ts}

    def _celestial_chips(self, almanac: Any, now: float, sats: List[str]) -> List[Dict[str, Any]]:
        dark = _jalm(almanac, horizon=-18)
        items: List[Dict[str, Any]] = []

        def add(label: str, sub: str, ts: Optional[float], kind: str = ''):
            if ts and ts > now - 1800:
                items.append({'label': label, 'sub': sub, 'ts': round(ts, 1), 'kind': kind})

        add('Sunrise', 'Sun', _jepoch(_jget(almanac, 'sun.next_rising')), 'sun')
        add('Sunset', 'Sun', _jepoch(_jget(almanac, 'sun.next_setting')), 'sun')
        add('Dark sky', 'Astronomical twilight ends', _jepoch(_jget(dark, 'sun.next_setting')), 'dark')
        add('Full moon', _jclock(_jepoch(_jget(almanac, 'next_full_moon')), True),
            _jepoch(_jget(almanac, 'next_full_moon')), 'moon')
        add('New moon', _jclock(_jepoch(_jget(almanac, 'next_new_moon')), True),
            _jepoch(_jget(almanac, 'next_new_moon')), 'moon')
        add('Equinox', _jclock(_jepoch(_jget(almanac, 'next_equinox')), True),
            _jepoch(_jget(almanac, 'next_equinox')), 'season')
        add('Solstice', _jclock(_jepoch(_jget(almanac, 'next_solstice')), True),
            _jepoch(_jget(almanac, 'next_solstice')), 'season')
        add('Perihelion', 'Earth closest to the Sun', _jepoch(_jget(almanac, 'next_perihelion')), 'orbit')
        add('Aphelion', 'Earth farthest from the Sun', _jepoch(_jget(almanac, 'next_aphelion')), 'orbit')
        add('Supermoon', _jclock(_jepoch(_jget(almanac, 'next_supermoon')), True),
            _jepoch(_jget(almanac, 'next_supermoon')), 'moon')
        add('Meteor shower', _jtext(almanac, 'next_meteor_shower.label') or 'Peak',
            _jepoch(_jget(almanac, 'next_meteor_shower.peak')), 'meteor')
        eclipse_ts = _jepoch(_jget(almanac, 'next_eclipse'))
        eclipse_sub = ' '.join(x for x in (_jtext(almanac, 'next_eclipse_type'),
                                           _jtext(almanac, 'next_eclipse_kind')) if x)
        if eclipse_sub:
            eclipse_sub += ' · ' + _jclock(eclipse_ts, True)
        add('Eclipse', eclipse_sub.strip(' ·'), eclipse_ts, 'eclipse')

        for tag in sats[:6]:
            name = self._celestial_label(almanac, tag)
            pass_ts = _jepoch(_jget(almanac, tag + '.next_visible_pass.visible_start'))
            if pass_ts:
                add(name + ' pass', 'Next visible pass', pass_ts, 'satellite')

        items.sort(key=lambda c: c['ts'])
        seen = set()
        unique = []
        for chip in items:
            sig = chip['label']
            if sig not in seen:
                seen.add(sig)
                unique.append(chip)
        return unique[:8]

    def _celestial_sun_moon(self, almanac: Any, now: float) -> Dict[str, Any]:
        dark = _jalm(almanac, horizon=-18)
        today = self._celestial_time_tag(almanac, 'sun.rise')
        sunset = self._celestial_time_tag(almanac, 'sun.set')
        tomorrow_alm = _jalm(almanac, now + 86400)
        yesterday_alm = _jalm(almanac, now - 86400)
        t_rise = tomorrow_alm.sun.rise if tomorrow_alm else None
        t_set = tomorrow_alm.sun.set if tomorrow_alm else None
        y_rise = yesterday_alm.sun.rise if yesterday_alm else None
        y_set = yesterday_alm.sun.set if yesterday_alm else None
        day_len = (sunset['ts'] - today['ts']) if (today['ts'] and sunset['ts']) else None
        y_len = (_jepoch(y_set) - _jepoch(y_rise)) if (_jepoch(y_set) and _jepoch(y_rise)) else None
        delta = (day_len - y_len) if (day_len is not None and y_len is not None) else None
        delta_txt = ''
        if delta is not None:
            delta_txt = ('%s longer than yesterday' if delta >= 0 else '%s shorter than yesterday') % _jduration(abs(delta))

        fullness = _jtext(almanac, 'moon_fullness')
        phase_pct = _jfloat(almanac, 'moon.phase')
        if phase_pct is None:
            frac = _jfloat(almanac, 'moon.moon_phase')
            phase_pct = round(frac * 100, 1) if frac is not None else None
        return {
            'sunrise': today,
            'sunrise_tomorrow': _jclock(_jepoch(t_rise)),
            'sunset': sunset,
            'sunset_tomorrow': _jclock(_jepoch(t_set)),
            'daylight': _jduration(day_len),
            'daylight_delta': delta_txt,
            'dark_sky': _jclock(_jepoch(_jget(dark, 'sun.next_setting'))),
            'dawn': _jclock(_jepoch(_jget(dark, 'sun.next_rising'))),
            'moon_phase': _jtext(almanac, 'moon_phase'),
            'moon_fullness': fullness,
            'moon_illum': round(phase_pct, 1) if phase_pct is not None else None,
            'moon_rise': self._celestial_time_tag(almanac, 'moon.rise'),
            'moon_set': self._celestial_time_tag(almanac, 'moon.set'),
            'moon_transit': self._celestial_time_tag(almanac, 'moon.transit'),
            'moon_alt': _jfloat(almanac, 'moon.alt'),
            'moon_az': _jfloat(almanac, 'moon.az'),
        }

    def _celestial_bodies_now(self, almanac: Any, sats: List[str]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        specs = [('sun', 'Sun', 'sun'), ('moon', 'Moon', 'moon')]
        specs += [(tag, name, 'planet') for tag, name, _ in _PLANETS if tag != 'earth']
        for tag, name, kind in specs:
            alt = _jfloat(almanac, tag + '.alt')
            az = _jfloat(almanac, tag + '.az')
            if alt is None or az is None:
                continue
            out.append({
                'name': name, 'tag': tag, 'kind': kind,
                'alt': round(alt, 1), 'az': round(az, 1),
                'mag': _jfloat(almanac, tag + '.mag'),
                'const': _jtext(almanac, tag + '.constellation.abbr'),
                'up': alt > 0,
            })
        for tag in sats[:8]:
            alt = _jfloat(almanac, tag + '.alt')
            az = _jfloat(almanac, tag + '.az')
            if alt is None or az is None:
                continue
            out.append({
                'name': self._celestial_label(almanac, tag),
                'tag': tag, 'kind': 'satellite',
                'alt': round(alt, 1), 'az': round(az, 1),
                'sunlit': _jtext(almanac, tag + '.sunlit') or None,
                'up': alt > 0,
            })
        return out

    @staticmethod
    def _celestial_shower(almanac: Any) -> Dict[str, Any]:
        return {
            'name': _jtext(almanac, 'next_meteor_shower.label') or _jtext(almanac, 'next_meteor_shower.name'),
            'peak': _jclock(_jepoch(_jget(almanac, 'next_meteor_shower.peak')), True),
            'zhr': _jtext(almanac, 'next_meteor_shower.zhr'),
            'parent': _jtext(almanac, 'next_meteor_shower.parent'),
            'radiant_alt': _jfloat(almanac, 'next_meteor_shower.radiant_alt'),
            'radiant_az': _jfloat(almanac, 'next_meteor_shower.radiant_az'),
        }

    def _celestial_sun(self, almanac: Any, now: float) -> Dict[str, Any]:
        year = time.localtime(now).tm_year
        analemma = []
        for week in range(54):
            ts = _jlocal_noon(year, 1, 1) + week * 7 * 86400
            if time.localtime(ts).tm_year > year:
                break
            a = _jalm(almanac, ts)
            alt = _jfloat(a, 'sun.alt')
            az = _jfloat(a, 'sun.az')
            if alt is None or az is None:
                continue
            analemma.append({
                't': int(ts), 'd': time.strftime('%b %-d', time.localtime(ts)),
                'alt': round(alt, 2), 'az': round(az, 2),
                'today': abs(ts - now) < 43200,
            })

        rise = _jepoch(_jget(almanac, 'sun.rise'))
        sunset = _jepoch(_jget(almanac, 'sun.set'))
        path = []
        if rise and sunset:
            t = rise - 1800
            while t <= sunset + 1800 and len(path) < 48:
                a = _jalm(almanac, t)
                alt = _jfloat(a, 'sun.alt')
                az = _jfloat(a, 'sun.az')
                if alt is not None and az is not None:
                    path.append({'t': int(t), 'alt': round(alt, 2), 'az': round(az, 2)})
                t += 1800

        seasons = []
        for key, label in (('next_vernal_equinox', 'Vernal equinox'),
                           ('next_summer_solstice', 'Summer solstice'),
                           ('next_autumnal_equinox', 'Autumnal equinox'),
                           ('next_winter_solstice', 'Winter solstice')):
            ts = _jepoch(_jget(almanac, key))
            if ts:
                seasons.append({'label': label, 'ts': int(ts), 'when': _jclock(ts, True)})
        seasons.sort(key=lambda s: s['ts'])

        eq_sign = _jtext(almanac, 'equation_of_time')
        rise_az = _jfloat(_jalm(almanac, rise), 'sun.az') if rise else None
        return {
            'analemma': analemma,
            'path': path,
            'sunrise_az': round(rise_az, 1) if rise_az is not None else '',
            'transit': self._celestial_time_tag(almanac, 'sun.transit'),
            'equation_of_time': eq_sign,
            'solar_time': _jangle_clock(_jfloat(almanac, 'solar_time')),
            'sidereal_time': _jangle_clock(_jfloat(almanac, 'sidereal_time')),
            'solar_time_deg': _jfloat(almanac, 'solar_time'),
            'seasons': seasons,
            'perihelion': self._celestial_time_tag(almanac, 'next_perihelion', True),
            'aphelion': self._celestial_time_tag(almanac, 'next_aphelion', True),
        }

    def _celestial_moon(self, almanac: Any, now: float) -> Dict[str, Any]:
        prev_new = _jepoch(_jget(almanac, 'previous_new_moon'))
        next_new = _jepoch(_jget(almanac, 'next_new_moon'))
        month = []
        if prev_new and next_new and next_new > prev_new:
            t = prev_new
            while t <= next_new + 3600 and len(month) < 33:
                a = _jalm(almanac, t)
                pct = _jfloat(a, 'moon.phase')
                frac = _jfloat(a, 'moon.moon_phase')
                if pct is None and frac is not None:
                    pct = frac * 100
                month.append({
                    't': int(t), 'd': time.strftime('%b %-d', time.localtime(t)),
                    'phase': round(pct, 1) if pct is not None else None,
                    'frac': round(frac, 4) if frac is not None else (round(pct / 100.0, 4) if pct is not None else None),
                    'name': _jtext(a, 'moon_phase'),
                    'today': abs(t - now) < 43200,
                })
                t += 86400

        phases = []
        for key, label in (('next_first_quarter_moon', 'First quarter'),
                           ('next_full_moon', 'Full moon'),
                           ('next_last_quarter_moon', 'Last quarter'),
                           ('next_new_moon', 'New moon')):
            ts = _jepoch(_jget(almanac, key))
            if ts:
                phases.append({'label': label, 'ts': int(ts), 'when': _jclock(ts, True)})
        phases.sort(key=lambda p: p['ts'])

        return {
            'month': month,
            'phases': phases,
            'supermoon': self._celestial_time_tag(almanac, 'next_supermoon', True),
            'perigee': self._celestial_time_tag(almanac, 'moon.next_perigee', True),
            'apogee': self._celestial_time_tag(almanac, 'moon.next_apogee', True),
            'perigee_km': _jtext(almanac, 'moon.distance.km'),
            'eclipse': self._celestial_time_tag(almanac, 'next_lunar_eclipse', True),
            'eclipse_type': _jtext(almanac, 'next_lunar_eclipse_type'),
            'solar_eclipse': self._celestial_time_tag(almanac, 'next_solar_eclipse', True),
        }

    def _celestial_planets(self, almanac: Any) -> Dict[str, Any]:
        def hlong(owner: Any, tag: str) -> Optional[float]:
            val = _jfloat(owner, tag + '.hlong')
            return val if val is not None else _jraw(owner, tag + '.hlongitude', 'degree_compass')

        def elong(owner: Any, tag: str) -> Optional[float]:
            val = _jfloat(owner, tag + '.elong')
            return val if val is not None else _jraw(owner, tag + '.elongation', 'degree')

        rows = []
        earth_hlong = None
        for tag, name, orbit_au in _PLANETS:
            if tag == 'earth':
                earth_hlong = hlong(almanac, 'sun')
                rows.append({
                    'name': 'Earth', 'tag': 'earth', 'au': orbit_au,
                    'hlong': round(earth_hlong, 2) if earth_hlong is not None else None,
                    'sun_au': 1.0, 'mag': None, 'phase': None, 'const': '',
                    'rise': '', 'transit': '', 'set': '', 'elong': None, 'dist': '',
                })
                continue
            hl = hlong(almanac, tag)
            sun_au = _jfloat(almanac, tag + '.sun_distance')
            if sun_au is None:
                sun_au = _jraw(almanac, tag + '.distance_from_sun', 'astronomical_unit')
            rows.append({
                'name': name, 'tag': tag, 'au': orbit_au,
                'hlong': round(hl, 2) if hl is not None else None,
                'sun_au': round(sun_au, 3) if sun_au is not None else None,
                'mag': _jfloat(almanac, tag + '.mag'),
                'phase': _jfloat(almanac, tag + '.phase'),
                'const': _jtext(almanac, tag + '.constellation.abbr'),
                'rise': _jclock(_jepoch(_jget(almanac, tag + '.rise'))),
                'transit': _jclock(_jepoch(_jget(almanac, tag + '.transit'))),
                'set': _jclock(_jepoch(_jget(almanac, tag + '.set'))),
                'elong': elong(almanac, tag),
                'dist': _jtext(almanac, tag + '.distance'),
            })
        return {'rows': rows,
                'earth_hlong': round(earth_hlong or 0.0, 2)}

    def _celestial_stars(self, almanac: Any, sats: List[str], comets: List[str],
                         lat: Optional[float] = None) -> Dict[str, Any]:
        stars = []
        for tag, name in _BRIGHT_STARS:
            mag = _jfloat(almanac, tag + '.mag')
            alt = _jfloat(almanac, tag + '.alt')
            az = _jfloat(almanac, tag + '.az')
            if mag is None or alt is None or az is None:
                continue
            stars.append({
                'name': name, 'tag': tag,
                'mag': round(mag, 2), 'alt': round(alt, 1), 'az': round(az, 1),
                'const': _jtext(almanac, tag + '.constellation.abbr'),
                'rise': _jclock(_jepoch(_jget(almanac, tag + '.rise'))),
                'transit': _jclock(_jepoch(_jget(almanac, tag + '.transit'))),
                'set': _jclock(_jepoch(_jget(almanac, tag + '.set'))),
            })
        stars.sort(key=lambda s: (s['mag'], s['name']))
        dome = [{'name': s['name'], 'kind': 'star', 'alt': s['alt'], 'az': s['az'], 'mag': s['mag']}
                for s in stars if s['alt'] > -5]
        for tag, name, kind in (('sun', 'Sun', 'sun'), ('moon', 'Moon', 'moon')):
            alt, az = _jfloat(almanac, tag + '.alt'), _jfloat(almanac, tag + '.az')
            if alt is not None and az is not None and alt > -5:
                dome.append({'name': name, 'kind': kind, 'alt': round(alt, 1), 'az': round(az, 1),
                             'mag': _jfloat(almanac, tag + '.mag')})
        for tag, name, _ in _PLANETS:
            if tag == 'earth':
                continue
            alt, az = _jfloat(almanac, tag + '.alt'), _jfloat(almanac, tag + '.az')
            if alt is not None and az is not None and alt > -5:
                dome.append({'name': name, 'kind': 'sun', 'alt': round(alt, 1),
                             'az': round(az, 1), 'mag': _jfloat(almanac, tag + '.mag')})
        for tag in list(sats) + list(comets):
            alt, az = _jfloat(almanac, tag + '.alt'), _jfloat(almanac, tag + '.az')
            if alt is not None and az is not None and alt > -5:
                dome.append({'name': self._celestial_label(almanac, tag),
                             'kind': 'satellite' if tag in sats else 'comet',
                             'alt': round(alt, 1), 'az': round(az, 1)})
        projection = _jsky_projection(almanac, lat)
        if not projection['field']:
            # Fallback if the Hipparcos catalog is unavailable: named stars only.
            projection['field'] = [{'alt': s['alt'], 'az': s['az'], 'mag': s['mag']}
                                   for s in stars if s['alt'] > -2]
        return {'stars': stars[:10], 'dome': dome,
                'field': projection['field'], 'lines': projection['lines']}

    def _celestial_satellites(self, almanac: Any, sats: List[str], comets: List[str]) -> Dict[str, Any]:
        rows = []
        for tag in sats:
            name = self._celestial_label(almanac, tag)
            visible = _jget(almanac, tag + '.next_visible_pass')
            whole = _jget(almanac, tag + '.next_pass')
            def compass(obj, path):
                unit = 'degree' if path.endswith('altitude') else 'degree_compass'
                deg = _jraw(obj, path, unit)
                return _jtext(obj, path + '.ordinal_compass') or (
                    '%s°' % round(deg, 0) if deg is not None else '')
            raw_vis = _jget(visible, 'visible')
            rows.append({
                'name': name, 'tag': tag,
                'alt': _jfloat(almanac, tag + '.alt'),
                'az': _jfloat(almanac, tag + '.az'),
                'sunlit': _jtext(almanac, tag + '.sunlit') or None,
                'distance': _jtext(almanac, tag + '.distance'),
                'elements_age': _jtext(almanac, tag + '.elements_age'),
                'pass_rise': _jclock(_jepoch(_jget(whole, 'rise')), True),
                'pass_set': _jclock(_jepoch(_jget(whole, 'set')), True),
                'pass_max_alt': _jraw(whole, 'max_altitude', 'degree'),
                'visible': bool(raw_vis) and str(raw_vis).lower() not in ('n/a', 'none', 'false', '0'),
                'vis_start': _jclock(_jepoch(_jget(visible, 'visible_start')), True),
                'vis_start_ts': _jepoch(_jget(visible, 'visible_start')),
                'vis_end': _jclock(_jepoch(_jget(visible, 'visible_end')), True),
                'vis_peak': _jclock(_jepoch(_jget(visible, 'visible_peak')), True),
                'vis_peak_alt': _jraw(visible, 'visible_peak_altitude', 'degree'),
                'vis_duration': _jtext(visible, 'visible_duration'),
                'vis_start_az': compass(visible, 'visible_start_azimuth'),
                'vis_peak_az': compass(visible, 'visible_peak_azimuth'),
                'vis_end_az': compass(visible, 'visible_end_azimuth'),
                'vis_start_az_deg': _jraw(visible, 'visible_start_azimuth', 'degree_compass'),
                'vis_peak_az_deg': _jraw(visible, 'visible_peak_azimuth', 'degree_compass'),
                'vis_end_az_deg': _jraw(visible, 'visible_end_azimuth', 'degree_compass'),
                'rise_az': compass(whole, 'rise_azimuth'),
                'culm_az': compass(whole, 'culmination_azimuth'),
                'set_az': compass(whole, 'set_azimuth'),
            })
        rows.sort(key=lambda r: (r['vis_start_ts'] is None, r['vis_start_ts'] or 0))
        comet_rows = []
        for tag in comets:
            mag = _jfloat(almanac, tag + '.mag')
            comet_rows.append({
                'name': _jtext(almanac, tag + '.label') or tag.title(),
                'mag': round(mag, 1) if mag is not None else None,
                'alt': _jfloat(almanac, tag + '.alt'),
                'az': _jfloat(almanac, tag + '.az'),
                'rise': _jclock(_jepoch(_jget(almanac, tag + '.rise'))),
                'set': _jclock(_jepoch(_jget(almanac, tag + '.set'))),
                'distance': _jtext(almanac, tag + '.distance'),
                'const': _jtext(almanac, tag + '.constellation.abbr'),
            })
        return {'rows': rows, 'comets': comet_rows,
                'next_visible': next((r for r in rows if r['vis_start_ts']), None)}

    def _config_path(self) -> str:
        cfg = self.config_dict if isinstance(self.config_dict, dict) else {}
        path = cfg.get('config_path') or os.environ.get('WEEWX_CONFIG') or ''
        if not path:
            for candidate in ('/etc/weewx/weewx.conf', os.path.join(str(cfg.get('WEEWX_ROOT', '/') or '/'), 'weewx.conf')):
                if os.path.isfile(candidate):
                    path = candidate
                    break
        return str(path)

    def _weectl_extensions(self) -> List[Dict[str, str]]:
        """Run `weectl extension list` (cached) and parse its installed-extension table."""
        config_path = self._config_path()
        signature = _weectl_cache_signature(self.config_dict, config_path)
        cached = _WEECTL_LIST_CACHE.get(config_path)
        if cached and cached['signature'] == signature and (time.time() - cached['ts']) < _WEECTL_CACHE_TTL:
            return cached['extensions']

        root = str(self.config_dict.get('WEEWX_ROOT', '') or '')
        candidates = []
        found_bin = shutil.which('weectl')
        if found_bin:
            candidates.append([found_bin])
        if root:
            for p in (os.path.join(root, 'bin', 'weectl'), os.path.join(root, 'weectl.py')):
                if os.path.isfile(p):
                    candidates.append([sys.executable, p] if p.endswith('.py') else [p])

        for cmd in candidates:
            args = list(cmd) + ['extension', 'list']
            if config_path:
                args.append('--config=%s' % config_path)
            try:
                proc = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                      text=True, timeout=15, check=False)
            except (OSError, subprocess.SubprocessError) as e:
                log.debug("AI-Cards: 'weectl extension list' via %s failed: %s", cmd[0], e)
                continue
            if proc.returncode == 0 and proc.stdout:
                extensions = _parse_weectl_extension_list(proc.stdout)
                if extensions:
                    _WEECTL_LIST_CACHE[config_path] = {
                        'ts': time.time(), 'signature': signature, 'extensions': extensions
                    }
                    return extensions
        return []

    def discover_extensions(self) -> List[Dict[str, str]]:
        found: Dict[str, Dict[str, str]] = {}

        # Primary source: the installed extension table from `weectl extension list`.
        for entry in self._weectl_extensions():
            found[entry['name'].lower().strip()] = entry

        ext_config = {}
        if isinstance(self.config_dict, dict):
            for k, v in self.config_dict.items():
                if str(k).lower() == 'extensions' and isinstance(v, dict):
                    ext_config = v
                    break

        if not ext_config:
            cfg_path = self.config_dict.get('config_path') or '/etc/weewx/weewx.conf'
            try:
                import configobj
                co = configobj.ConfigObj(cfg_path, encoding='utf-8')
                for k, v in co.items():
                    if str(k).lower() == 'extensions' and isinstance(v, dict):
                        ext_config = v
                        break
            except Exception:
                pass

        if isinstance(ext_config, dict):
            for ext_name, val in ext_config.items():
                key = ext_name.lower()
                v_version = v_author = v_url = v_desc = ''
                if isinstance(val, dict):
                    v_version = str(val.get('version', '')).strip()
                    v_author = str(val.get('author', '')).strip()
                    v_url = str(val.get('url', val.get('home_page', ''))).strip()
                    v_desc = str(val.get('description', '')).strip()
                elif isinstance(val, str):
                    v_version = str(val).strip()

                if key in found:
                    entry = found[key]
                    if not entry['version'] and v_version: entry['version'] = v_version
                    if not entry['author'] and v_author: entry['author'] = v_author
                    if not entry['url'] and v_url: entry['url'] = v_url
                    if not entry['description'] and v_desc: entry['description'] = v_desc
                else:
                    found[key] = {
                        'name': ext_name,
                        'version': v_version,
                        'author': v_author,
                        'url': v_url,
                        'github': '',
                        'description': v_desc,
                    }

        for mod_name, mod in list(sys.modules.items()):
            if mod and mod_name.startswith('user.'):
                parts = mod_name.split('.')
                if len(parts) == 2:
                    short_name = parts[1].lower()
                    if short_name in ('ai_cards_extensions', 'nwsskin'):
                        continue

                    ver = getattr(mod, 'VERSION', getattr(mod, '__version__', getattr(mod, 'version', '')))
                    author = getattr(mod, 'AUTHOR', getattr(mod, '__author__', getattr(mod, 'author', '')))
                    url = getattr(mod, 'URL', getattr(mod, '__url__', getattr(mod, 'url', getattr(mod, 'home_page', ''))))
                    doc = (getattr(mod, '__doc__', '') or '').strip()
                    first_doc_line = doc.split('\n')[0].strip() if doc else ''

                    if short_name in found:
                        entry = found[short_name]
                        if not entry['version'] and ver: entry['version'] = str(ver).strip()
                        if not entry['author'] and author: entry['author'] = str(author).strip()
                        if not entry['url'] and url: entry['url'] = str(url).strip()
                        if not entry['github'] and url and 'github.com/' in str(url):
                            entry['github'] = str(url).strip()
                        if not entry['description'] and first_doc_line and not first_doc_line.startswith('Copyright'):
                            entry['description'] = first_doc_line
                    else:
                        found[short_name] = {
                            'name': short_name,
                            'version': str(ver).strip() if ver else '',
                            'author': str(author).strip() if author else '',
                            'url': str(url).strip() if url else '',
                            'github': str(url).strip() if url and 'github.com/' in str(url) else '',
                            'description': first_doc_line if (first_doc_line and not first_doc_line.startswith('Copyright')) else '',
                        }

        try:
            for dist in importlib.metadata.distributions():
                p_name = dist.metadata.get('Name', '')
                if p_name.lower().startswith('weewx-') or p_name.lower().startswith('user-'):
                    short_key = p_name.lower().replace('weewx-', '').replace('user-', '')
                    key = p_name.lower()

                    m_author = (dist.metadata.get('Author') or dist.metadata.get('Author-email') or '').strip()
                    m_url = (dist.metadata.get('Home-page') or dist.metadata.get('Project-URL') or '').strip()
                    m_version = (dist.metadata.get('Version') or '').strip()
                    m_desc = (dist.metadata.get('Summary') or '').strip()

                    target_key = short_key if short_key in found else (key if key in found else None)
                    if target_key:
                        entry = found[target_key]
                        if not entry['version'] and m_version: entry['version'] = m_version
                        if not entry['author'] and m_author: entry['author'] = m_author
                        if not entry['url'] and m_url: entry['url'] = m_url
                        if not entry['github'] and (m_url or m_author) and 'github.com/' in str(m_url):
                            entry['github'] = str(m_url).strip()
                        if not entry['description'] and m_desc: entry['description'] = m_desc
                    else:
                        found[key] = {
                            'name': p_name,
                            'version': m_version,
                            'author': m_author,
                            'url': m_url,
                            'github': m_url if 'github.com/' in str(m_url) else '',
                            'description': m_desc,
                        }
        except Exception:
            pass

        if 'ai-cards' not in found:
            found['ai-cards'] = {
                'name': 'AI-Cards',
                'version': getattr(self.config_dict.get('Extras', {}), 'version', '0.3.0'),
                'author': 'Joe Greco',
                'url': '',
                'github': '',
                'description': 'Palo Alto Weather-inspired skin for WeeWX v5',
            }

        for k, entry in found.items():
            base_k = k.replace('weewx-', '')
            known = KNOWN_EXTENSIONS.get(k) or KNOWN_EXTENSIONS.get(base_k)
            if known:
                if not entry['author'] and known['author']:
                    entry['author'] = known['author']
                if not entry['url'] and known['url']:
                    entry['url'] = known['url']
                if not entry['github'] and known['github']:
                    entry['github'] = known['github']
            desc = entry.get('description', '')
            if desc:
                # Clean up descriptions that reference discrete source files (.py)
                desc = re.sub(r'\b\w+\.py\b', '', desc, flags=re.I)
                desc = re.sub(r'\b(bin/user/|user/)\w+\b', '', desc, flags=re.I)
                desc = re.sub(r'\s{2,}', ' ', desc).strip(' ,.-')
                entry['description'] = desc

        res = list(found.values())
        res.sort(key=lambda x: str(x.get('name', '')).lower())
        return res


if _BaseCheetahGenerator is None:
    class _BaseCheetahGenerator:
        def __init__(self, *args, **kwargs):
            self.config_dict = args[0] if args else {}
            self.gen_ts = args[2] if len(args) > 2 else None

        def generate(self, section, section_name, gen_ts):
            return 0


class AICardsCheetahGenerator(_BaseCheetahGenerator):
    """CheetahGenerator that limits selected templates to one generation
    per local clock hour on daemon report cycles.

    Gated templates:
      - forecast_hourly -> forecast_hourly.html
      - monthly         -> monthly.html (NOAA monthly summaries)
      - yearly          -> yearly.html  (NOAA annual summaries)

    Daemon report cycles pass ``gen_ts=None`` to the generator, whereas
    ``weectl report run`` always supplies a generation timestamp (the last
    archive timestamp by default, or --epoch/--date when given). Manual
    ``weectl report run`` invocations and historical ``gen_ts`` runs therefore
    always bypass these gates and regenerate immediately.

    On daemon cycles the output file's mtime supplies the hour state: the first
    report cycle in each new local clock hour regenerates the file, and later
    cycles in the same hour skip it. Restart-safe without an extra state file.
    """

    HOURLY_REPORT = 'forecast_hourly'
    HOURLY_REPORTS = {
        'forecast_hourly': 'forecast_hourly.html.tmpl',
        'monthly': 'monthly.html.tmpl',
        'yearly': 'yearly.html.tmpl',
    }

    def generate(self, section, section_name, gen_ts):
        subsections = getattr(section, 'sections', None)
        if subsections is None:
            subsections = list(section.keys())
        for report_name, default_tmpl in self.HOURLY_REPORTS.items():
            if report_name in subsections and not self._allow_hourly(section, report_name, default_tmpl):
                log.debug("AI-Cards: skipping '%s' until the first report cycle of the next hour",
                          report_name)
                del section[report_name]
        return super().generate(section, section_name, gen_ts)

    def _report_target(self, section, report_name, default_tmpl) -> str:
        report_dict = _accumulate_leaves(section[report_name])
        template = report_dict.get('template', default_tmpl)
        html_root = report_dict.get('HTML_ROOT', 'public_html')
        target_name = os.path.basename(str(template))
        if target_name.endswith('.tmpl'):
            target_name = target_name[:-5]
        # Same join as CheetahGenerator._prepGen (absolute HTML_ROOT overrides
        # WEEWX_ROOT automatically via os.path.join).
        return os.path.join(str(self.config_dict.get('WEEWX_ROOT', '')),
                            str(html_root),
                            os.path.dirname(str(template)),
                            target_name)

    def _allow_hourly(self, section, report_name: Optional[str] = None,
                      default_tmpl: Optional[str] = None) -> bool:
        # Explicit regeneration runs (weectl report run, historical gen_ts)
        # always bypass the gate.
        if getattr(self, 'gen_ts', None) is not None:
            return True

        report_name = report_name or self.HOURLY_REPORT
        default_tmpl = default_tmpl or self.HOURLY_REPORTS.get(report_name, 'forecast_hourly.html.tmpl')
        target = self._report_target(section, report_name, default_tmpl)

        now_tt = time.localtime()
        hour_key = now_tt[:4]  # (year, mon, mday, hour)
        try:
            mtime_tt = time.localtime(os.path.getmtime(target))
        except OSError:
            # Output file does not exist yet (or is unreadable): generate it.
            return True
        # Allow on the first daemon report cycle of each local clock hour.
        return mtime_tt[:4] != hour_key
