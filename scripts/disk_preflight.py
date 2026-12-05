"""Report non-root free space on / and the Docker data directory.

Available bytes come from os.statvfs().f_bavail (blocks a non-root user can
use), multiplied by f_frsize. If statvfs cannot read a path, the fallback is
`df --output=avail -B1`, which is the same non-root figure.

Actions, using strict less-than against 5 GiB and 1 GiB:

- ok: every measured path has at least 5 GiB available
- prune: the lowest path is below 5 GiB and at least 1 GiB
- skip: the lowest path is below 1 GiB

The caller decides what to prune. This script never deletes anything.
Stdout is a single `action=` line. Warnings go to stderr.
"""
import argparse
import os
import subprocess
import sys


GIB = 1024 ** 3
WARN_BYTES = 5 * GIB
CRITICAL_BYTES = 1 * GIB


def available_bytes(path, runner=None):
    try:
        stats = os.statvfs(path)
    except OSError:
        stats = None
    if stats is not None:
        return int(stats.f_bavail) * int(stats.f_frsize)
    return available_bytes_df(path, runner=runner)


def available_bytes_df(path, runner=None):
    argv = ['df', '--output=avail', '-B1', '--', path]
    if runner is None:
        completed = subprocess.run(argv, capture_output=True, text=True, timeout=15)
        returncode, stdout, stderr = completed.returncode, completed.stdout, completed.stderr
    else:
        returncode, stdout, stderr = runner(argv)
    if returncode != 0:
        detail = (stderr or '').strip() or 'df failed'
        raise OSError(detail)
    lines = [line.strip() for line in (stdout or '').splitlines() if line.strip()]
    if len(lines) < 2:
        raise OSError('df returned no availability figure')
    try:
        return int(lines[-1])
    except ValueError as exc:
        raise OSError('df availability was not an integer') from exc


def decide(measurements, warn=WARN_BYTES, critical=CRITICAL_BYTES):
    usable = []
    for item in measurements:
        value = item.get('bytes')
        if isinstance(value, int):
            usable.append(0 if value < 0 else value)
    if not usable:
        return 'ok'
    lowest = min(usable)
    if lowest < critical:
        return 'skip'
    if lowest < warn:
        return 'prune'
    return 'ok'


def format_bytes(value):
    return f'{value} bytes ({value / GIB:.2f} GiB)'


def summary_line(measurements, action):
    parts = []
    for item in measurements:
        path = item.get('path') or '?'
        if isinstance(item.get('bytes'), int):
            parts.append(f'{path} available={format_bytes(item["bytes"])}')
        else:
            error = item.get('error') or 'unreadable'
            parts.append(f'{path} unreadable ({error})')
    detail = '; '.join(parts) if parts else 'no paths measured'
    if action == 'skip':
        prefix = 'ERROR DISK SPACE'
    elif action == 'prune':
        prefix = 'WARNING DISK SPACE'
    else:
        prefix = 'disk preflight'
    return (
        f'{prefix}: {detail}; '
        f'warn below {format_bytes(warn_bytes())}; '
        f'critical below {format_bytes(critical_bytes())}; '
        f'action={action}'
    )


def warn_bytes():
    return WARN_BYTES


def critical_bytes():
    return CRITICAL_BYTES


def resolve_docker_data_dir(runner=None):
    argv = ['docker', 'info', '--format', '{{.DockerRootDir}}']
    try:
        if runner is None:
            completed = subprocess.run(argv, capture_output=True, text=True, timeout=15)
            code, output = completed.returncode, completed.stdout
        else:
            code, output, _stderr = runner(argv)
        path = (output or '').strip()
        if code == 0 and path.startswith('/') and os.path.isdir(path):
            return path
    except (OSError, subprocess.SubprocessError):
        pass
    if os.path.isdir('/var/lib/docker'):
        return '/var/lib/docker'
    return None


def build_report(root='/', docker_dir=None, measure=available_bytes):
    paths = []
    for path in (root, docker_dir):
        if path and path not in paths:
            paths.append(path)
    measurements = []
    for path in paths:
        try:
            measurements.append({'path': path, 'bytes': int(measure(path)), 'error': None})
        except (OSError, subprocess.SubprocessError) as exc:
            measurements.append({'path': path, 'bytes': None, 'error': type(exc).__name__})
    action = decide(measurements)
    messages = []
    if any(item['bytes'] is None for item in measurements) or action != 'ok':
        messages.append(summary_line(measurements, action))
    if docker_dir is None:
        messages.append('WARNING DISK SPACE: docker data directory was not found; checked / only')
    return {'action': action, 'measurements': measurements, 'messages': messages}


def main(argv=None):
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    try:
        report = build_report(docker_dir=resolve_docker_data_dir())
    except Exception as exc:
        print(
            f'WARNING DISK SPACE: preflight failed ({type(exc).__name__}); continuing',
            file=sys.stderr,
        )
        print('action=ok')
        return 0
    for line in report['messages']:
        print(line, file=sys.stderr)
    print(f'action={report["action"]}')
    return 0


if __name__ == '__main__':
    sys.exit(main())
