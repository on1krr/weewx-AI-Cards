#!/usr/bin/env python3
"""Download and unpack test-only third-party dependencies into tests/.test-deps/.

Why this exists:
- The local machine runs Python 3.14 without pip and without WeeWX installed.
- Cheetah3 3.2.6.post1 publishes compiled wheels only up to CPython 3.9, so we use
  its pure-Python source tarball and copy the package tree to BOTH `Cheetah/` and
  `Cheetah3/` (the `Cheetah3` namespace is expected by our imports while internal
  Cheetah modules import `Cheetah.*`).
- configobj 5.0.9 is pure Python (`py2.py3-none-any` wheel, includes `validate/`).
- Python 3.13 removed the stdlib `cgi` module; Cheetah imports `cgi` at module load,
  so on Python >= 3.13 we write a tiny `cgi.py` compatibility shim into `.test-deps/`.

All downloads come from PyPI's official JSON API and are verified against the
SHA-256 digest published by PyPI. Nothing is installed into system Python and
nothing is placed inside `skins/` or `weewx-AI-Cards/`.

Usage:
    python3 tests/bootstrap_deps.py           # bootstrap if missing or outdated
    python3 tests/bootstrap_deps.py --force   # rebuild .test-deps from scratch
"""

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

TESTS_DIR = Path(__file__).resolve().parent
DEPS_DIR = TESTS_DIR / '.test-deps'
MARKER_NAME = '.bootstrap-marker.json'

# (package_name, version, filename, kind)
SPECS = [
    ('Cheetah3', '3.2.6.post1', 'Cheetah3-3.2.6.post1.tar.gz', 'cheetah_sdist'),
    ('configobj', '5.0.9', 'configobj-5.0.9-py2.py3-none-any.whl', 'configobj_wheel'),
]

CGI_SHIM = '''"""Minimal stdlib cgi compatibility shim for Python >= 3.13 (test use only)."""
import html
import urllib.parse

escape = html.escape


def parse_qs(*args, **kwargs):
    return urllib.parse.parse_qs(*args, **kwargs)


def parse_qsl(*args, **kwargs):
    return urllib.parse.parse_qsl(*args, **kwargs)


def parse_header(line):
    parts = [p.strip() for p in line.split(';')]
    key = parts[0]
    pdict = {}
    for item in parts[1:]:
        if '=' in item:
            k, v = item.split('=', 1)
            pdict[k.strip().lower()] = v.strip().strip('"')
    return key, pdict


class FieldStorage:  # pragma: no cover - Cheetah only touches this in CGI mode
    def __init__(self, *args, **kwargs):
        raise NotImplementedError('cgi shim FieldStorage is not supported in offline tests')
'''


def _expected_marker() -> dict:
    return {
        'python': [sys.version_info.major, sys.version_info.minor],
        'packages': {pkg: ver for pkg, ver, _fn, _kind in SPECS},
    }


def _is_safe_member(name: str) -> bool:
    p = Path(name)
    return not p.is_absolute() and '..' not in p.parts


def _fetch_pypi_archive(pkg: str, version: str, filename: str, dest_dir: Path) -> Path:
    url = f'https://pypi.org/pypi/{pkg}/{version}/json'
    print(f'Fetching metadata: {url}')
    with urllib.request.urlopen(url, timeout=30) as resp:
        meta = json.load(resp)

    entry = None
    for f in meta.get('urls', []):
        if f.get('filename') == filename:
            entry = f
            break
    if entry is None:
        raise RuntimeError(f'{pkg}=={version}: file {filename!r} not found in PyPI metadata')

    expected_sha = entry['digests']['sha256']
    archive_path = dest_dir / filename
    print(f'Downloading {filename} ...')
    hasher = hashlib.sha256()
    with urllib.request.urlopen(entry['url'], timeout=60) as resp, open(archive_path, 'wb') as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            hasher.update(chunk)
            out.write(chunk)

    actual_sha = hasher.hexdigest()
    if actual_sha != expected_sha:
        archive_path.unlink(missing_ok=True)
        raise RuntimeError(
            f'SHA-256 mismatch for {filename}: got {actual_sha}, expected {expected_sha}'
        )
    print(f'Verified SHA-256: {actual_sha}')
    return archive_path


def _extract_cheetah_sdist(archive: Path, target_dir: Path) -> None:
    with tarfile.open(archive, 'r:gz') as tf:
        members = [
            m for m in tf.getmembers()
            if _is_safe_member(m.name)
            and (m.name.split('/')[1:2] == ['Cheetah'])
        ]
        tf.extractall(target_dir, members=members, filter='data')

    src_pkg = next(target_dir.glob('Cheetah3-*/Cheetah'))
    if not src_pkg.is_dir():
        raise RuntimeError(f'Cheetah package directory not found inside {archive}')

    for pkg_name in ('Cheetah', 'Cheetah3'):
        dst = DEPS_DIR / pkg_name
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src_pkg, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))


def _extract_configobj_wheel(archive: Path, target_dir: Path) -> None:
    allowed_roots = ('configobj/', 'validate/', 'configobj-5.0.9.dist-info/')
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            name = info.filename
            if not _is_safe_member(name) or not name.startswith(allowed_roots):
                continue
            if '__pycache__' in name or name.endswith('.pyc'):
                continue
            # Extract into staging and copy clean package dirs over afterwards.
            zf.extract(info, target_dir)

    for sub in ('configobj', 'validate', 'configobj-5.0.9.dist-info'):
        src = target_dir / sub
        if not src.exists():
            raise RuntimeError(f'Expected {sub} missing from {archive.name}')
        dst = DEPS_DIR / sub
        if dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(src, dst, ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))


def _verify_imports() -> None:
    import warnings
    sys.path.insert(0, str(DEPS_DIR))
    import importlib
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', SyntaxWarning)
        for mod in ('configobj', 'Cheetah3.Template', 'Cheetah.Template'):
            importlib.import_module(mod)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--force', action='store_true', help='Rebuild .test-deps even if already bootstrapped')
    args = parser.parse_args()

    marker_path = DEPS_DIR / MARKER_NAME
    if not args.force and marker_path.is_file():
        try:
            existing = json.loads(marker_path.read_text())
        except Exception:
            existing = None
        if existing == _expected_marker():
            try:
                _verify_imports()
                print(f'Dependencies already bootstrapped in {DEPS_DIR} (use --force to rebuild).')
                return 0
            except Exception:
                print('Existing .test-deps failed import check; rebuilding...')

    DEPS_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='ai-cards-bootstrap-') as tmp:
        tmp_path = Path(tmp)
        for pkg, ver, filename, kind in SPECS:
            archive = _fetch_pypi_archive(pkg, ver, filename, tmp_path)
            if kind == 'cheetah_sdist':
                _extract_cheetah_sdist(archive, tmp_path / f'{pkg}-extract')
            elif kind == 'configobj_wheel':
                _extract_configobj_wheel(archive, tmp_path / f'{pkg}-extract')
            else:
                raise RuntimeError(f'Unknown kind: {kind}')

    if sys.version_info >= (3, 13):
        (DEPS_DIR / 'cgi.py').write_text(CGI_SHIM)
        print('Wrote Python >= 3.13 cgi.py compatibility shim.')

    marker_path.write_text(json.dumps(_expected_marker(), indent=2) + '\n')
    _verify_imports()
    print(f'Success: test dependencies installed into {DEPS_DIR}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
