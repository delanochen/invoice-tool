"""Retain invoices-YYYYMMDD-HHMMSS.dump files in a local backup directory.

Only that exact filename is eligible. Every other name, including
invoice-test dumps, state files, and unrelated archives, is left untouched.

Calendar days are America/Chicago dates taken from the filename stamp, which
is treated as Chicago wall time (the stamp itself has no timezone).

Age is the number of Chicago calendar days before today:

- age < 7 (today and the previous 6 days): keep every dump
- 7 <= age <= 179 (the 8th through the 180th day, counting today as day 1):
  keep only the newest dump of that Chicago calendar day
- age >= 180: delete
- the single newest dump is never deleted
- names that look like dumps but do not parse as a real timestamp are skipped
- a clock outside 2020-2100 deletes nothing

The default entry point runs at most once per hour. --force bypasses that
gate. --dry-run reports the same decisions and deletes nothing.
"""
import argparse
import os
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
from zoneinfo import ZoneInfo


CHICAGO = ZoneInfo('America/Chicago')
DUMP_NAME_RE = re.compile(r'^invoices-(\d{8})-(\d{6})\.dump$')
RECENT_DAYS = 7
DELETE_AGE_DAYS = 180
HOURLY_SECONDS = 3600
STATE_NAME = '.backup-retention-last-run'
MIN_CLOCK_YEAR = 2020
MAX_CLOCK_YEAR = 2100


def parse_dump_stamp(name):
    """Return a Chicago wall-time stamp, or None when the name is not a dump.

    A name that matches the digit pattern but is not a real calendar timestamp
    (for example February 31) returns None so the caller can skip it.
    """
    if not isinstance(name, str):
        return None
    match = DUMP_NAME_RE.fullmatch(name)
    if not match:
        return None
    try:
        stamp = datetime.strptime(match.group(1) + match.group(2), '%Y%m%d%H%M%S')
    except ValueError:
        return None
    return stamp.replace(tzinfo=CHICAGO)


def clock_is_usable(now):
    try:
        year = now.astimezone(CHICAGO).year
    except (OverflowError, OSError, ValueError, TypeError):
        return False
    return MIN_CLOCK_YEAR <= year <= MAX_CLOCK_YEAR


def select_deletions(names, today):
    """Return (delete_names, skipped_unparseable, untouched) for a directory listing.

    `today` is an America/Chicago date. `names` is an iterable of file names,
    not paths. Unparseable invoices-*.dump names are skipped. Every other
    non-matching name is counted as untouched and is not deleted.
    """
    parsed = []
    skipped = []
    untouched = []
    for name in names:
        if not isinstance(name, str) or '/' in name or '\\' in name or name in {'.', '..'}:
            untouched.append(name)
            continue
        if DUMP_NAME_RE.fullmatch(name):
            stamp = parse_dump_stamp(name)
            if stamp is None:
                skipped.append(name)
                continue
            parsed.append((name, stamp))
            continue
        if name.startswith('invoices-') and name.endswith('.dump'):
            skipped.append(name)
            continue
        untouched.append(name)
    if not parsed:
        return [], skipped, untouched
    newest_name = max(parsed, key=lambda item: (item[1], item[0]))[0]
    by_day = {}
    delete = []
    for name, stamp in parsed:
        if name == newest_name:
            continue
        age = (today - stamp.date()).days
        if age < RECENT_DAYS:
            continue
        if age >= DELETE_AGE_DAYS:
            delete.append(name)
            continue
        by_day.setdefault(stamp.date(), []).append((name, stamp))
    for items in by_day.values():
        items.sort(key=lambda item: (item[1], item[0]))
        delete.extend(name for name, _stamp in items[:-1])
    delete = [name for name in delete if name != newest_name]
    return delete, skipped, untouched


def _read_last_run(path):
    try:
        raw = path.read_text(encoding='utf-8').strip()
    except OSError:
        return None
    if not raw:
        return None
    try:
        last = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    return last


def retention_due(last_run, now, interval_seconds=HOURLY_SECONDS):
    if last_run is None:
        return True
    try:
        delta = (now - last_run).total_seconds()
    except (OverflowError, TypeError, ValueError):
        return True
    if delta < 0:
        # A future stamp means the clock stepped backwards. Run rather than
        # waiting out a timestamp that may never become current.
        return True
    return delta >= interval_seconds


def _write_state(path, now):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    payload = now.astimezone(timezone.utc).isoformat()
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(payload + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _safe_file(backup_dir, name):
    if not isinstance(name, str) or parse_dump_stamp(name) is None:
        return None
    root = Path(backup_dir).resolve()
    candidate = root / name
    try:
        if candidate.is_symlink() or not candidate.is_file():
            return None
        resolved = candidate.resolve()
    except OSError:
        return None
    if resolved.parent != root:
        return None
    return candidate


def prune_backups(backup_dir, now=None, dry_run=False, force=False, interval_seconds=HOURLY_SECONDS):
    """Apply retention. Returns a result dict and prints one summary line when it runs.

    Hourly skips are quiet. Clock problems and unexpected errors delete nothing.
    """
    backup_dir = Path(backup_dir)
    result = {
        'status': 'skipped',
        'reason': '',
        'deleted': 0,
        'kept': 0,
        'skipped_unparseable': 0,
        'untouched': 0,
        'dry_run': bool(dry_run),
        'names': [],
    }
    if now is None:
        result['reason'] = 'clock'
        print('backup retention: skipped; clock is not usable; nothing deleted')
        return result
    try:
        if not clock_is_usable(now):
            result['reason'] = 'clock'
            print('backup retention: skipped; clock is not usable; nothing deleted')
            return result
        today = now.astimezone(CHICAGO).date()
    except (OverflowError, OSError, ValueError, TypeError) as exc:
        result['reason'] = 'clock'
        print(f'backup retention: skipped; clock error {type(exc).__name__}; nothing deleted')
        return result
    state_path = backup_dir / STATE_NAME
    if not dry_run and not force and not retention_due(_read_last_run(state_path), now, interval_seconds):
        result['reason'] = 'hourly'
        return result
    if not backup_dir.is_dir():
        result['reason'] = 'missing-directory'
        print(f'backup retention: skipped; backup directory is missing: {backup_dir}')
        return result
    try:
        names = [entry.name for entry in backup_dir.iterdir()]
    except OSError as exc:
        result['reason'] = 'unreadable'
        print(f'backup retention: skipped; {type(exc).__name__} reading {backup_dir}; nothing deleted')
        return result
    try:
        delete_names, skipped, untouched = select_deletions(names, today)
    except (OverflowError, OSError, ValueError, TypeError) as exc:
        result['reason'] = 'clock'
        print(f'backup retention: skipped; {type(exc).__name__} while selecting dumps; nothing deleted')
        return result
    deleted = []
    for name in delete_names:
        path = _safe_file(backup_dir, name)
        if path is None:
            print(f'backup retention: skipped non-regular or unsafe file {name}')
            continue
        if dry_run:
            deleted.append(name)
            continue
        try:
            path.unlink()
        except OSError as exc:
            print(f'backup retention: FAILED to delete {name}: {type(exc).__name__}')
            continue
        deleted.append(name)
    parsed_count = sum(1 for name in names if parse_dump_stamp(name) is not None)
    result.update({
        'status': 'ok',
        'reason': 'dry-run' if dry_run else 'ran',
        'deleted': len(deleted),
        'kept': max(parsed_count - len(deleted), 0),
        'skipped_unparseable': len(skipped),
        'untouched': len(untouched),
        'names': deleted,
    })
    print(
        'backup retention: '
        f'deleted={result["deleted"]} kept={result["kept"]} '
        f'skipped_unparseable={result["skipped_unparseable"]} '
        f'untouched={result["untouched"]} dry_run={str(bool(dry_run)).lower()}'
    )
    if not dry_run:
        try:
            _write_state(state_path, now)
        except OSError as exc:
            print(f'backup retention: FAILED to record last run: {type(exc).__name__}')
    return result


def parse_now(raw):
    if raw is None or str(raw).strip() == '':
        return datetime.now(timezone.utc)
    try:
        parsed = datetime.fromisoformat(str(raw).strip())
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup-dir', required=True)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--force', action='store_true', help='Run even if the last pass was within the hour')
    parser.add_argument('--now', default='', help='ISO-8601 timestamp used instead of the system clock')
    args = parser.parse_args(argv)
    if args.now and parse_now(args.now) is None:
        print('backup retention: skipped; unparseable --now; nothing deleted')
        return 0
    try:
        result = prune_backups(
            args.backup_dir,
            now=parse_now(args.now),
            dry_run=args.dry_run,
            force=args.force,
        )
    except Exception as exc:
        print(f'backup retention: FAILED {type(exc).__name__}')
        return 1
    if result.get('reason') == 'error':
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
