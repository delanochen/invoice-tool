"""Copy the newest local invoices dump to Google Drive once per Chicago day.

Operators install rclone on the deploy host and create a remote in the rclone
config of the account that runs the deploy (root, when systemd starts
invoice-tool-deploy.service). Defaults:

- OFFSITE_RCLONE_REMOTE=gdrive-backup
- OFFSITE_FOLDER=Prasinos-DB-Backups
- OFFSITE_RETENTION_DAYS=365

The upload is `rclone copyto` with --immutable, retries, and a timeout. After a
successful upload, files in that folder older than the retention period are
removed with `rclone delete --min-age`, limited to invoices-*.dump. Missing
rclone, a missing remote, and transfer errors are logged and do not fail the
caller. rclone output is redacted before it is logged. This script never
deletes local dumps and never prints rclone config contents.
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import prune_local_backups


STATE_NAME = '.offsite-backup-state.json'
DEFAULT_REMOTE = 'gdrive-backup'
DEFAULT_FOLDER = 'Prasinos-DB-Backups'
DEFAULT_RETENTION_DAYS = 365
ATTEMPT_INTERVAL_SECONDS = 3600
UPLOAD_TIMEOUT_SECONDS = 30 * 60
DELETE_TIMEOUT_SECONDS = 15 * 60
LIST_TIMEOUT_SECONDS = 30
_REMOTE_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$')
_FOLDER_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 _.-]{0,200}$')
_SECRET_RE = re.compile(
    r'(?i)(password|passwd|pwd|secret|token|client_secret|refresh_token|'
    r'access_token|authorization|bearer|api_key)(\s*[=:]\s*)(\S+)'
)
_POSTGRES_URL_RE = re.compile(r'(?i)\bpostgres(?:ql)?://[^\s\'"]+')
_USERINFO_RE = re.compile(r'(?i)(https?://)[^/\s:@]+:[^/\s@]+@')
_QUERY_SECRET_RE = re.compile(
    r'(?i)([?&](?:access_token|refresh_token|token|key|secret|password|client_secret)=)[^&\s]+'
)


def redact_text(text):
    value = '' if text is None else str(text)
    value = _POSTGRES_URL_RE.sub('postgresql://[redacted]', value)
    value = _USERINFO_RE.sub(r'\1[redacted]@', value)
    value = _QUERY_SECRET_RE.sub(r'\1[redacted]', value)
    value = _SECRET_RE.sub(r'\1\2[redacted]', value)
    return value


def _clean_remote(raw):
    value = '' if raw is None else str(raw).strip()
    if not value:
        return DEFAULT_REMOTE, None
    if _REMOTE_RE.fullmatch(value):
        return value, None
    return DEFAULT_REMOTE, (
        'offsite backup: WARNING invalid OFFSITE_RCLONE_REMOTE; '
        f'using {DEFAULT_REMOTE}'
    )


def _clean_folder(raw):
    value = '' if raw is None else str(raw).strip()
    if not value:
        return DEFAULT_FOLDER, None
    if '..' in value or '/' in value or '\\' in value or not _FOLDER_RE.fullmatch(value):
        return DEFAULT_FOLDER, (
            'offsite backup: WARNING invalid OFFSITE_FOLDER; '
            f'using {DEFAULT_FOLDER}'
        )
    return value, None


def _clean_days(raw):
    value = '' if raw is None else str(raw).strip()
    if not value:
        return DEFAULT_RETENTION_DAYS, None
    try:
        days = int(value)
    except ValueError:
        days = None
    if days is None or days < 1 or days > 3650:
        return DEFAULT_RETENTION_DAYS, (
            'offsite backup: WARNING invalid OFFSITE_RETENTION_DAYS; '
            f'using {DEFAULT_RETENTION_DAYS}'
        )
    return days, None


def _load_state(path):
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, UnicodeError, ValueError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _write_state(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    encoded = json.dumps(payload, sort_keys=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, 'w', encoding='utf-8') as handle:
        handle.write(encoded + '\n')
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def _attempt_allowed(state, now, interval_seconds):
    raw = state.get('last_attempt')
    if not raw:
        return True
    try:
        last = datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return True
    if last.tzinfo is None:
        last = last.replace(tzinfo=timezone.utc)
    try:
        delta = (now - last).total_seconds()
    except (OverflowError, TypeError, ValueError):
        return True
    if delta < 0:
        return True
    return delta >= interval_seconds


def _chicago_day(now):
    return now.astimezone(prune_local_backups.CHICAGO).date().isoformat()


def newest_dump(backup_dir):
    best = None
    try:
        entries = list(Path(backup_dir).iterdir())
    except OSError:
        return None
    for entry in entries:
        stamp = prune_local_backups.parse_dump_stamp(entry.name)
        if stamp is None:
            continue
        try:
            if entry.is_symlink() or not entry.is_file():
                continue
        except OSError:
            continue
        rank = (stamp, entry.name)
        if best is None or rank > best[0]:
            best = (rank, entry)
    return None if best is None else best[1]


def _default_runner(argv, timeout):
    try:
        completed = subprocess.run(
            argv, capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return 124, '', 'timeout'
    except OSError as exc:
        return 127, '', type(exc).__name__
    return completed.returncode, completed.stdout or '', completed.stderr or ''


def _upload_succeeded(returncode, stderr):
    if returncode == 0:
        return True
    text = (stderr or '').lower()
    # An existing immutable object is already the backup. An unknown-flag error
    # also mentions "immutable" and must stay a failure so the next attempt retries.
    return 'already exists' in text or 'file exists' in text or 'not overwriting' in text


def run_offsite(backup_dir, env=None, now=None, runner=None, which=None, dry_run=False,
                interval_seconds=ATTEMPT_INTERVAL_SECONDS):
    """Upload today's dump and prune the remote folder. Never raises for offsite errors."""
    messages = []

    def emit(text):
        safe = redact_text(text)
        messages.append(safe)
        print(safe, flush=True)

    result = {
        'status': 'skipped',
        'reason': '',
        'uploaded': False,
        'pruned': False,
        'destination': '',
        'messages': messages,
    }
    env = os.environ if env is None else env
    now = now or datetime.now(timezone.utc)
    runner = runner or _default_runner
    which = which or shutil.which
    try:
        today = _chicago_day(now)
    except (OverflowError, OSError, ValueError, TypeError) as exc:
        emit(f'offsite backup: FAILED clock error {type(exc).__name__}; deploy continues')
        result['reason'] = 'clock'
        return result
    remote, remote_warning = _clean_remote(env.get('OFFSITE_RCLONE_REMOTE'))
    folder, folder_warning = _clean_folder(env.get('OFFSITE_FOLDER'))
    days, days_warning = _clean_days(env.get('OFFSITE_RETENTION_DAYS'))
    for warning in (remote_warning, folder_warning, days_warning):
        if warning:
            emit(warning)
    backup_dir = Path(backup_dir)
    state_path = backup_dir / STATE_NAME
    state = _load_state(state_path)
    if state.get('chicago_date') == today and state.get('uploaded') and state.get('pruned'):
        result['status'] = 'skipped'
        result['reason'] = 'already-copied'
        result['uploaded'] = True
        result['pruned'] = True
        return result
    if not dry_run and not _attempt_allowed(state, now, interval_seconds):
        result['reason'] = 'hourly'
        result['uploaded'] = bool(state.get('uploaded')) and state.get('chicago_date') == today
        result['pruned'] = bool(state.get('pruned')) and state.get('chicago_date') == today
        return result
    rclone = which('rclone')
    attempt = {
        'chicago_date': state.get('chicago_date') or '',
        'uploaded': bool(state.get('uploaded')) and state.get('chicago_date') == today,
        'pruned': bool(state.get('pruned')) and state.get('chicago_date') == today,
        'last_attempt': now.astimezone(timezone.utc).isoformat(),
        'last_result': '',
    }
    if not rclone:
        emit(
            'offsite backup: WARNING rclone is not installed; skipping Google Drive copy '
            f'(remote {remote}, folder {folder})'
        )
        attempt['last_result'] = 'missing-rclone'
        result['reason'] = 'missing-rclone'
        if not dry_run:
            _save(state_path, attempt, result)
        return result
    code, stdout, stderr = runner([rclone, 'listremotes'], LIST_TIMEOUT_SECONDS)
    if code != 0:
        emit(
            'offsite backup: WARNING could not read rclone remotes; skipping Google Drive copy '
            f'({redact_text(stderr).strip() or "listremotes failed"})'
        )
        attempt['last_result'] = 'listremotes-failed'
        result['reason'] = 'listremotes-failed'
        if not dry_run:
            _save(state_path, attempt, result)
        return result
    configured = {line.strip() for line in (stdout or '').splitlines() if line.strip()}
    if f'{remote}:' not in configured:
        emit(
            f'offsite backup: WARNING remote {remote}: is not configured; '
            'skipping Google Drive copy'
        )
        attempt['last_result'] = 'missing-remote'
        result['reason'] = 'missing-remote'
        if not dry_run:
            _save(state_path, attempt, result)
        return result
    source = newest_dump(backup_dir)
    if source is None:
        emit('offsite backup: WARNING no invoices-YYYYMMDD-HHMMSS.dump to upload')
        attempt['last_result'] = 'no-dump'
        result['reason'] = 'no-dump'
        if not dry_run:
            _save(state_path, attempt, result)
        return result
    destination = f'{remote}:{folder}/{source.name}'
    result['destination'] = destination
    if not attempt['uploaded']:
        upload = [
            rclone, 'copyto', str(source), destination,
            '--immutable',
            '--retries', '5',
            '--retries-sleep', '10s',
            '--low-level-retries', '10',
            '--timeout', '10m',
            '--contimeout', '60s',
            '--stats', '0',
        ]
        if dry_run:
            emit(f'offsite backup: dry-run would upload {source.name} to {destination}')
        else:
            code, _stdout, stderr = runner(upload, UPLOAD_TIMEOUT_SECONDS)
            if not _upload_succeeded(code, stderr):
                emit(f'offsite backup: FAILED upload to {destination}: {redact_text(stderr).strip() or "rclone copyto failed"}')
                attempt['last_result'] = 'upload-failed'
                result['status'] = 'failed'
                result['reason'] = 'upload-failed'
                _save(state_path, attempt, result)
                return result
            emit(f'offsite backup: uploaded {source.name} to {destination}')
        attempt['uploaded'] = True
        attempt['chicago_date'] = today
    result['uploaded'] = True
    delete = [
        rclone, 'delete', f'{remote}:{folder}',
        '--min-age', f'{days}d',
        '--include', 'invoices-*.dump',
        '--retries', '3',
        '--low-level-retries', '5',
        '--timeout', '5m',
        '--stats', '0',
    ]
    if dry_run:
        emit(
            f'offsite backup: dry-run would delete {remote}:{folder}/invoices-*.dump '
            f'older than {days} days'
        )
        result['status'] = 'dry-run'
        result['reason'] = 'dry-run'
        result['pruned'] = False
        return result
    code, _stdout, stderr = runner(delete, DELETE_TIMEOUT_SECONDS)
    if code != 0:
        emit(
            f'offsite backup: WARNING remote retention failed for {remote}:{folder}/: '
            f'{redact_text(stderr).strip() or "rclone delete failed"}'
        )
        attempt['pruned'] = False
        attempt['last_result'] = 'retention-failed'
        attempt['chicago_date'] = today
        attempt['uploaded'] = True
        result['status'] = 'uploaded'
        result['reason'] = 'retention-failed'
        result['pruned'] = False
        _save(state_path, attempt, result)
        return result
    emit(f'offsite backup: deleted remote invoices-*.dump older than {days} days in {remote}:{folder}/')
    attempt['pruned'] = True
    attempt['uploaded'] = True
    attempt['chicago_date'] = today
    attempt['last_result'] = 'ok'
    result['status'] = 'uploaded'
    result['reason'] = 'ok'
    result['pruned'] = True
    _save(state_path, attempt, result)
    return result


def _save(path, attempt, result):
    try:
        _write_state(path, attempt)
    except OSError as exc:
        result['messages'].append(
            f'offsite backup: WARNING could not record state ({type(exc).__name__})'
        )
        print(result['messages'][-1], flush=True)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup-dir', required=True)
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    try:
        run_offsite(args.backup_dir, dry_run=args.dry_run)
    except Exception as exc:
        print(f'offsite backup: FAILED {type(exc).__name__}: {redact_text(exc)}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
