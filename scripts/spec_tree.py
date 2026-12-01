"""Read-only inventory check. This lock is outside spec/, so no file excludes itself."""
import hashlib
import json
import os
import re
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from framework.spec import parse


def inventory(directory):
    files = {}
    if not directory.is_dir() or directory.is_symlink():
        raise ValueError('spec directory unavailable')
    def fail(error):
        raise error
    for base, dirs, names in os.walk(directory, followlinks=False, onerror=fail):
        for name in dirs + names:
            path = Path(base) / name
            if path.is_symlink() or getattr(path.lstat(), 'st_file_attributes', 0) & 1024:
                raise ValueError('links not in inventory: ' + name)
        for name in names:
            path = Path(base) / name
            if not path.is_file():
                raise ValueError('not a regular file: ' + name)
            files[path.relative_to(directory).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    if not files:
        raise ValueError('empty inventory')
    return dict(sorted(files.items()))


def validate_lock(lock, *, legacy=False):
    fields = {'format', 'algorithm', 'files', 'reason'}
    if not legacy:
        fields.add('previous_sha256')
    if (type(lock) is not dict or set(lock) != fields
            or type(lock['format']) is not int or lock['format'] != (1 if legacy else 2)
            or lock['algorithm'] != 'sha256-bytes'
            or not isinstance(lock['reason'], str) or not lock['reason'].strip()
            or not isinstance(lock['files'], dict) or not lock['files']
            or any(not is_digest(digest) for digest in lock['files'].values())
            or (not legacy and not is_digest(lock['previous_sha256']))):
        raise ValueError('invalid spec tree lock')


def is_digest(value):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{64}', value) is not None


def validate_history(lock, history):
    validate_lock(lock)
    seen = set()
    while lock['format'] == 2:
        previous = lock['previous_sha256']
        if previous in seen:
            raise ValueError('repeated spec tree history digest')
        seen.add(previous)
        raw = (history / (previous + '.json')).read_bytes()
        if hashlib.sha256(raw).hexdigest() != previous:
            raise ValueError('spec tree history digest mismatch: ' + previous)
        lock = parse(raw.decode('utf-8'))
        validate_lock(lock, legacy=isinstance(lock, dict) and lock.get('format') == 1)


def compare(directory, lock, *, history):
    validate_history(lock, history)
    expected = lock['files']; actual = inventory(directory)
    return { 'added': sorted(actual.keys()-expected.keys()), 'missing':sorted(expected.keys()-actual.keys()), 'changed':sorted(k for k in actual.keys() & expected.keys() if actual[k]!=expected[k]) }


if __name__ == '__main__':
    try:
        report = compare(ROOT/'spec', parse((ROOT/'scripts/spec-tree.lock.json').read_text(encoding='utf-8')),
                         history=ROOT/'scripts/spec-tree-history')
        print(json.dumps(report,sort_keys=True)); sys.exit(int(any(report.values())))
    except (OSError, ValueError) as error:
        print(str(error),file=sys.stderr); sys.exit(2)
