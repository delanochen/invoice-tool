"""Disk preflight, offsite copy, deploy wiring, and redacted PostgreSQL errors."""
import importlib.util
import json
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest import mock
import unittest


ROOT = Path(__file__).resolve().parents[1]
GIB = 1024 ** 3


def load_module(filename):
    path = ROOT / 'scripts' / filename
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class DeployScriptReferenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prod = (ROOT / 'scripts' / 'debian-auto-deploy.sh').read_text(encoding='utf-8')
        cls.test_deploy = (ROOT / 'scripts' / 'debian-test-deploy.sh').read_text(encoding='utf-8')

    def test_deploy_script_references_all_new_helpers(self):
        required = [
            'prune_docker_artifacts',
            'docker image prune -f',
            'docker builder prune -f --filter until=72h',
            'disk_preflight.py',
            'prune_local_backups.py',
            'offsite_backup_rclone.py',
            'OFFSITE_RCLONE_REMOTE',
            'OFFSITE_FOLDER',
            'OFFSITE_RETENTION_DAYS',
            'gdrive-backup',
            'Prasinos-DB-Backups',
            'retain_local_backups',
            'copy_offsite_backup',
        ]
        for snippet in required:
            self.assertIn(snippet, self.prod, snippet)
        for script in (self.prod, self.test_deploy):
            self.assertNotIn('docker volume prune', script)
            self.assertNotIn('docker system prune', script)
            self.assertNotIn('image prune -a', script)
            self.assertNotIn('builder prune -a', script)
            self.assertIn('docker image prune -f', script)
            self.assertIn('docker builder prune -f --filter until=72h', script)
        main = self.prod.split('if ! mkdir', 1)[1]
        self.assertLess(main.index('disk_preflight'), main.index('backup_database "$STAMP"'))
        self.assertLess(main.index('backup_database "$STAMP"'), main.index('retain_local_backups'))
        self.assertLess(main.index('retain_local_backups'), main.index('copy_offsite_backup'))
        self.assertLess(main.index('copy_offsite_backup'), main.index('already current:'))
        branch = main.split('if [ "$OLD_COMMIT" = "$NEW_COMMIT" ]; then', 1)[1].split('\nfi\n', 1)[0]
        self.assertIn('already current:', branch)
        self.assertNotIn('prune_docker_artifacts', branch)
        success = main.split('[ "$wait_ok" -eq 1 ] && {', 1)[1].split('deployment failed', 1)[0]
        self.assertLess(success.index('prune_docker_artifacts'), success.index('deployment healthy'))
        rollback = main.split('deployment failed', 1)[1]
        self.assertNotIn('prune_docker_artifacts', rollback)
        self.assertIn('skipping backup, build, and deploy', main)
        test_body = self.test_deploy.split('trap cleanup EXIT INT TERM', 1)[1]
        before_already = test_body.split('log "already current and healthy: $OLD_COMMIT"', 1)[0]
        self.assertNotIn('prune_docker_artifacts', before_already)
        before_healthy = test_body.split('log "test deployment healthy: $NEW_COMMIT"', 1)[0]
        self.assertIn('prune_docker_artifacts', before_healthy)

    def test_shell_scripts_parse(self):
        for name in ('debian-auto-deploy.sh', 'debian-test-deploy.sh'):
            result = subprocess.run(['sh', '-n', str(ROOT / 'scripts' / name)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_compose_services_cap_json_logs(self):
        base = (ROOT / 'docker-compose.yml').read_text(encoding='utf-8')
        overlay = (ROOT / 'deploy' / 'docker-compose.postgresql.yml').read_text(encoding='utf-8')
        test_compose = (ROOT / 'deploy' / 'docker-compose.test.yml').read_text(encoding='utf-8')
        for name in (
            'invoice-tool', 'cloudflared', 'cloudflared-2', 'photo-worker',
            'ai-interpret-worker', 'ai-review-worker',
        ):
            self.assertIn(f'  {name}:', base)
        self.assertEqual(base.count('max-size: "50m"'), 6)
        self.assertEqual(base.count('max-file: "3"'), 6)
        self.assertEqual(base.count('driver: json-file'), 6)
        self.assertIn('container_name: invoice-tool-postgres', overlay)
        self.assertEqual(overlay.count('max-size: "50m"'), 1)
        self.assertEqual(overlay.count('driver: json-file'), 1)
        self.assertIn('container_name: invoice-tool-test', test_compose)
        self.assertEqual(test_compose.count('max-size: "50m"'), 1)
        self.assertEqual(test_compose.count('max-file: "3"'), 1)


class DiskPreflightTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module('disk_preflight.py')

    def test_thresholds_use_strict_less_than(self):
        decide = self.mod.decide
        self.assertEqual(decide([{'bytes': 5 * GIB}]), 'ok')
        self.assertEqual(decide([{'bytes': 5 * GIB - 1}]), 'prune')
        self.assertEqual(decide([{'bytes': 1 * GIB}]), 'prune')
        self.assertEqual(decide([{'bytes': 1 * GIB - 1}]), 'skip')
        self.assertEqual(decide([{'bytes': 10 * GIB}, {'bytes': 100}]), 'skip')
        self.assertEqual(decide([{'bytes': None}]), 'ok')
        self.assertEqual(decide([]), 'ok')
        self.assertEqual(decide([{'bytes': -5}]), 'skip')

    def test_available_bytes_use_non_root_statvfs_and_df_fallback(self):
        with tempfile.TemporaryDirectory() as folder:
            measured = self.mod.available_bytes(folder)
            stats = os.statvfs(folder)
            self.assertEqual(measured, int(stats.f_bavail) * int(stats.f_frsize))
        with mock.patch('os.statvfs', side_effect=OSError('denied')):
            measured = self.mod.available_bytes('/tmp', runner=lambda argv: (0, ' Avail\n2048\n', ''))
        self.assertEqual(measured, 2048)
        with self.assertRaises(OSError):
            self.mod.available_bytes_df('/tmp', runner=lambda argv: (1, '', 'permission denied'))

    def test_report_uses_the_lower_path_and_main_prints_action(self):
        def measure(path):
            return {'/': 10 * GIB, '/var/lib/docker': GIB - 1}[path]
        report = self.mod.build_report(docker_dir='/var/lib/docker', measure=measure)
        self.assertEqual(report['action'], 'skip')
        self.assertTrue(any(line.startswith('ERROR DISK SPACE') for line in report['messages']))
        low = self.mod.build_report(
            docker_dir='/var/lib/docker',
            measure=lambda path: 4 * GIB,
        )
        self.assertEqual(low['action'], 'prune')
        self.assertTrue(any(line.startswith('WARNING DISK SPACE') for line in low['messages']))
        healthy = self.mod.build_report(docker_dir='/var/lib/docker', measure=lambda path: 6 * GIB)
        self.assertEqual(healthy['messages'], [])
        missing = self.mod.build_report(docker_dir=None, measure=lambda path: 6 * GIB)
        self.assertTrue(any('docker data directory was not found' in line for line in missing['messages']))
        with tempfile.TemporaryDirectory() as folder:
            found = self.mod.resolve_docker_data_dir(runner=lambda argv: (0, folder + '\n', ''))
            self.assertEqual(found, folder)
        stdout, stderr = StringIO(), StringIO()
        with mock.patch.object(self.mod, 'resolve_docker_data_dir', return_value='/var/lib/docker'), \
             mock.patch.object(self.mod, 'build_report', return_value={
                 'action': 'prune', 'messages': ['WARNING DISK SPACE: low'], 'measurements': [],
             }):
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = self.mod.main([])
        self.assertEqual(code, 0)
        self.assertEqual(stdout.getvalue().strip(), 'action=prune')
        self.assertIn('WARNING DISK SPACE', stderr.getvalue())


class OffsiteBackupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module('offsite_backup_rclone.py')

    def dump(self, directory, name):
        path = directory / name
        path.write_bytes(b'dump-bytes')
        return path

    def copy(self, directory, runner, env=None, now=None, which=None, dry_run=False):
        return self.mod.run_offsite(
            directory,
            env={} if env is None else env,
            now=now or datetime(2026, 6, 15, 16, 0, tzinfo=timezone.utc),
            runner=runner,
            which=which if which is not None else (lambda name: '/usr/bin/rclone' if name == 'rclone' else None),
            dry_run=dry_run,
        )

    def test_uploads_newest_dump_and_prunes_remote_without_logging_secrets(self):
        calls = []

        def runner(argv, timeout):
            calls.append((argv, timeout))
            if argv[1] == 'listremotes':
                return 0, 'gdrive-backup:\n', ''
            if argv[1] == 'copyto':
                return 0, '', 'refresh_token=abc123'
            if argv[1] == 'delete':
                return 0, '', ''
            raise AssertionError(argv)

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.dump(directory, 'invoices-20260615-010000.dump')
            newest = self.dump(directory, 'invoices-20260615-180000.dump')
            self.dump(directory, 'invoice-test-20260615-190000.dump')
            output = StringIO()
            with redirect_stdout(output):
                result = self.copy(directory, runner)
            copy = next(argv for argv, _timeout in calls if argv[1] == 'copyto')
            delete = next(argv for argv, _timeout in calls if argv[1] == 'delete')
            self.assertEqual(result['status'], 'uploaded')
            self.assertIn('--immutable', copy)
            self.assertEqual(copy[copy.index('--retries') + 1], '5')
            self.assertIn('--timeout', copy)
            self.assertEqual(copy[3], f'gdrive-backup:Prasinos-DB-Backups/{newest.name}')
            self.assertEqual(copy[2], str(newest))
            self.assertIn('--min-age', delete)
            self.assertEqual(delete[delete.index('--min-age') + 1], '365d')
            self.assertIn('invoices-*.dump', delete)
            self.assertNotIn('abc123', output.getvalue())
            state = json.loads((directory / '.offsite-backup-state.json').read_text(encoding='utf-8'))
            self.assertEqual(state['chicago_date'], '2026-06-15')
            self.assertTrue(state['uploaded'])
            self.assertTrue(state['pruned'])
            calls.clear()
            with redirect_stdout(StringIO()):
                again = self.copy(directory, runner, now=datetime(2026, 6, 15, 18, 0, tzinfo=timezone.utc))
            self.assertEqual(again['reason'], 'already-copied')
            self.assertEqual(calls, [])

    def test_missing_rclone_or_remote_warns_and_retries_are_hourly(self):
        which_calls = []

        def which(name):
            which_calls.append(name)
            return None

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.dump(directory, 'invoices-20260615-120000.dump')
            output = StringIO()
            now = datetime(2026, 6, 15, 16, 0, tzinfo=timezone.utc)
            with redirect_stdout(output):
                result = self.copy(directory, runner=lambda argv, timeout: (0, '', ''), now=now, which=which)
            self.assertEqual(result['reason'], 'missing-rclone')
            self.assertIn('WARNING', output.getvalue())
            self.assertIn('rclone is not installed', output.getvalue())
            which_calls.clear()
            with redirect_stdout(StringIO()):
                skipped = self.copy(
                    directory, runner=lambda argv, timeout: (0, '', ''),
                    now=now + timedelta(minutes=10), which=which,
                )
            self.assertEqual(skipped['reason'], 'hourly')
            self.assertEqual(which_calls, [])

            def runner(argv, timeout):
                if argv[1] == 'listremotes':
                    return 1, '', 'token=supersecret'
                raise AssertionError(argv)

            output = StringIO()
            with redirect_stdout(output):
                failed = self.copy(
                    directory, runner,
                    now=now + timedelta(hours=2),
                    which=lambda name: '/usr/bin/rclone',
                )
            self.assertEqual(failed['reason'], 'listremotes-failed')
            self.assertNotIn('supersecret', output.getvalue())
            self.assertIn('[redacted]', output.getvalue())

    def test_remote_settings_immutable_existing_file_and_retention_retry(self):
        calls = []

        def runner(argv, timeout):
            calls.append(argv)
            if argv[1] == 'listremotes':
                return 0, 'gdrive-backup:\nother:\n', ''
            if argv[1] == 'copyto':
                return 1, '', 'Failed to copy: immutable file already exists'
            if argv[1] == 'delete':
                return 1, '', 'password=hunter2'
            raise AssertionError(argv)

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.dump(directory, 'invoices-20260615-120000.dump')
            output = StringIO()
            now = datetime(2026, 6, 15, 16, 0, tzinfo=timezone.utc)
            with redirect_stdout(output):
                result = self.copy(directory, runner, env={
                    'OFFSITE_RCLONE_REMOTE': 'not a remote',
                    'OFFSITE_FOLDER': '../secrets',
                    'OFFSITE_RETENTION_DAYS': 'nope',
                }, now=now)
            self.assertEqual(result['reason'], 'retention-failed')
            self.assertNotIn('hunter2', output.getvalue())
            self.assertNotIn('not a remote', '\n'.join(' '.join(argv) for argv in calls))
            self.assertTrue(any('gdrive-backup:Prasinos-DB-Backups/' in ' '.join(argv) for argv in calls))
            self.assertTrue(any(argv[1] == 'delete' and '365d' in argv for argv in calls))
            calls.clear()
            with redirect_stdout(StringIO()):
                retry = self.copy(directory, runner, now=now + timedelta(hours=2))
            self.assertTrue(any(argv[1] == 'delete' for argv in calls))
            self.assertFalse(any(argv[1] == 'copyto' for argv in calls))
            self.assertEqual(retry['uploaded'], True)

    def test_dry_run_does_not_upload_or_record_success(self):
        calls = []

        def runner(argv, timeout):
            calls.append(argv[1])
            if argv[1] == 'listremotes':
                return 0, 'gdrive-backup:\n', ''
            raise AssertionError(argv)

        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.dump(directory, 'invoices-20260615-120000.dump')
            output = StringIO()
            with redirect_stdout(output):
                result = self.copy(directory, runner, dry_run=True)
            self.assertEqual(result['status'], 'dry-run')
            self.assertEqual(calls, ['listremotes'])
            self.assertIn('dry-run would upload', output.getvalue())
            self.assertFalse((directory / '.offsite-backup-state.json').exists())

    def test_unknown_immutable_flag_is_a_failure(self):
        self.assertFalse(self.mod._upload_succeeded(1, 'Error: unknown flag: --immutable'))
        self.assertTrue(self.mod._upload_succeeded(1, 'Failed to copy: immutable file already exists'))
        self.assertTrue(self.mod._upload_succeeded(0, ''))

    def test_main_swallows_errors_and_redacts_them(self):
        with tempfile.TemporaryDirectory() as folder:
            output = StringIO()
            with mock.patch.object(self.mod, 'run_offsite', side_effect=RuntimeError('password=hunter2')):
                with redirect_stdout(output):
                    code = self.mod.main(['--backup-dir', folder])
            self.assertEqual(code, 0)
            self.assertNotIn('hunter2', output.getvalue())
            self.assertIn('offsite backup: FAILED', output.getvalue())


class PostgresRuntimeErrorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module('check_postgresql_runtime.py')

    def test_failure_detail_redacts_dsn_and_password(self):
        stdout = json.dumps({
            'ok': False,
            'error_class': 'OperationalError',
            'error': 'failed postgresql://invoice_app:s3cret@postgres:5432/invoice_production password=hunter2',
        })
        detail = self.mod.failure_detail(stdout, 'token=abcdef')
        self.assertIn('OperationalError', detail)
        self.assertNotIn('s3cret', detail)
        self.assertNotIn('hunter2', detail)
        self.assertNotIn('invoice_production', detail)
        fallback = self.mod.failure_detail('', 'boom password=hunter2 postgres://app:pw@db/invoice_production')
        self.assertNotIn('hunter2', fallback)
        self.assertNotIn('pw@', fallback)

    def test_check_prints_redacted_class_and_message(self):
        payload = json.dumps({
            'ok': False,
            'error_class': 'OperationalError',
            'error': 'No space left on device password=hunter2',
        })

        def fake_run(argv, **kwargs):
            self.assertIn('invoice-tool', argv)
            completed = mock.Mock()
            completed.returncode = 1
            completed.stdout = payload
            completed.stderr = 'postgresql://invoice_app:s3cret@postgres/invoice_production'
            return completed

        stderr = StringIO()
        with mock.patch('subprocess.run', fake_run):
            with redirect_stderr(stderr):
                with self.assertRaises(RuntimeError) as caught:
                    self.mod.check('invoice-tool', 'invoice_production', 'postgres')
        message = str(caught.exception)
        self.assertIn('OperationalError', message)
        self.assertIn('No space left on device', message)
        self.assertNotIn('hunter2', message)
        self.assertNotIn('s3cret', message)
        self.assertNotIn('hunter2', stderr.getvalue())
        self.assertIn('error_class', self.mod.CHECK)
        self.assertIn('postgresql://[redacted]', self.mod.CHECK)


if __name__ == '__main__':
    unittest.main()
