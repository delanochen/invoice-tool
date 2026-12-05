"""Local invoices-*.dump retention. Never touches other filenames."""
import importlib.util
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
import sys
import tempfile
import unittest
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parents[1]
CHICAGO = ZoneInfo('America/Chicago')
NOW = datetime(2026, 6, 15, 16, 0, tzinfo=CHICAGO)
TODAY = NOW.date()


def load_module():
    path = ROOT / 'scripts' / 'prune_local_backups.py'
    spec = importlib.util.spec_from_file_location('prune_local_backups', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class RetentionPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def names(self, *days_and_times):
        found = []
        for day, times in days_and_times:
            for stamp in times:
                found.append(f'invoices-{day.strftime("%Y%m%d")}-{stamp}.dump')
        return found

    def test_recent_week_keeps_every_dump_and_collapses_older_days(self):
        recent = TODAY - timedelta(days=6)
        boundary = TODAY - timedelta(days=7)
        daily = TODAY - timedelta(days=179)
        expired = TODAY - timedelta(days=180)
        names = self.names(
            (TODAY, ('010000', '235959')),
            (recent, ('080000', '090000')),
            (boundary, ('010000', '180000')),
            (daily, ('010000', '220000')),
            (expired, ('010000', '020000')),
        )
        names.extend([
            'invoice-test-20260615-120000.dump',
            'readme.txt',
            'invoices-20260231-120000.dump',
            'invoices-20260615-246000.dump',
            '.backup-retention-last-run',
            '.offsite-backup-state.json',
        ])
        delete, skipped, untouched = self.mod.select_deletions(names, TODAY)
        self.assertEqual(set(delete), {
            f'invoices-{(boundary).strftime("%Y%m%d")}-010000.dump',
            f'invoices-{(daily).strftime("%Y%m%d")}-010000.dump',
            f'invoices-{(expired).strftime("%Y%m%d")}-010000.dump',
            f'invoices-{(expired).strftime("%Y%m%d")}-020000.dump',
        })
        self.assertEqual(set(skipped), {
            'invoices-20260231-120000.dump',
            'invoices-20260615-246000.dump',
        })
        self.assertIn('invoice-test-20260615-120000.dump', untouched)
        self.assertIn('readme.txt', untouched)
        self.assertIn('.offsite-backup-state.json', untouched)

    def test_never_deletes_the_newest_dump_even_when_it_is_ancient(self):
        older = TODAY - timedelta(days=400)
        newer = TODAY - timedelta(days=399)
        names = [
            f'invoices-{older.strftime("%Y%m%d")}-120000.dump',
            f'invoices-{newer.strftime("%Y%m%d")}-120000.dump',
        ]
        delete, _skipped, _untouched = self.mod.select_deletions(names, TODAY)
        self.assertEqual(delete, [names[0]])
        only = [names[0]]
        delete, _skipped, _untouched = self.mod.select_deletions(only, TODAY)
        self.assertEqual(delete, [])

    def test_chicago_date_not_utc_date_selects_the_window(self):
        # 2026-06-15 04:30 UTC is still 2026-06-14 in America/Chicago (CDT, UTC-5).
        now = datetime(2026, 6, 15, 4, 30, tzinfo=timezone.utc)
        today = now.astimezone(CHICAGO).date()
        self.assertEqual(today.isoformat(), '2026-06-14')
        names = [
            'invoices-20260608-090000.dump',
            'invoices-20260608-180000.dump',
            'invoices-20260607-090000.dump',
            'invoices-20260607-180000.dump',
            'invoices-20260615-010000.dump',
        ]
        delete, skipped, _untouched = self.mod.select_deletions(names, today)
        self.assertEqual(skipped, [])
        self.assertEqual(delete, ['invoices-20260607-090000.dump'])

    def test_invalid_calendar_dates_and_leap_day(self):
        self.assertIsNone(self.mod.parse_dump_stamp('invoices-20250229-120000.dump'))
        self.assertIsNotNone(self.mod.parse_dump_stamp('invoices-20240229-120000.dump'))
        self.assertIsNone(self.mod.parse_dump_stamp('invoices-20260615-246000.dump'))
        self.assertIsNone(self.mod.parse_dump_stamp('invoice-test-20260615-120000.dump'))

    def test_unusable_clock_and_future_state_do_not_block_safely(self):
        self.assertFalse(self.mod.clock_is_usable(datetime(2019, 1, 1, tzinfo=CHICAGO)))
        self.assertFalse(self.mod.clock_is_usable(datetime(2110, 1, 1, tzinfo=CHICAGO)))
        self.assertTrue(self.mod.clock_is_usable(NOW))
        future = NOW + timedelta(days=2)
        self.assertTrue(self.mod.retention_due(future, NOW))
        self.assertFalse(self.mod.retention_due(NOW, NOW + timedelta(minutes=30)))
        self.assertTrue(self.mod.retention_due(NOW, NOW + timedelta(seconds=3600)))
        self.assertTrue(self.mod.retention_due(None, NOW))


class RetentionFilesystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load_module()

    def write(self, directory, name, payload=b'dump'):
        path = directory / name
        path.write_bytes(payload)
        return path

    def test_dry_run_hourly_gate_force_and_untouched_files(self):
        expired = TODAY - timedelta(days=200)
        expired_name = f'invoices-{expired.strftime("%Y%m%d")}-010000.dump'
        later_expired = f'invoices-{expired.strftime("%Y%m%d")}-020000.dump'
        keep_name = f'invoices-{TODAY.strftime("%Y%m%d")}-120000.dump'
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            self.write(directory, expired_name)
            self.write(directory, keep_name)
            self.write(directory, 'invoice-test-20260101-000000.dump', b'test')
            self.write(directory, 'notes.txt', b'keep')
            self.write(directory, 'invoices-20260231-000000.dump', b'bad')
            outside = directory / 'outside.txt'
            outside.write_text('safe', encoding='utf-8')
            link = directory / f'invoices-{(TODAY - timedelta(days=210)).strftime("%Y%m%d")}-030000.dump'
            link.symlink_to(outside)
            nested = directory / f'invoices-{(TODAY - timedelta(days=210)).strftime("%Y%m%d")}-040000.dump'
            nested.mkdir()
            output = StringIO()
            with redirect_stdout(output):
                preview = self.mod.prune_backups(directory, now=NOW, dry_run=True)
            self.assertEqual(preview['deleted'], 1)
            self.assertEqual(preview['names'], [expired_name])
            self.assertTrue((directory / expired_name).exists())
            self.assertFalse((directory / self.mod.STATE_NAME).exists())
            self.assertIn('dry_run=true', output.getvalue())
            self.assertIn('deleted=1', output.getvalue())

            output = StringIO()
            with redirect_stdout(output):
                first = self.mod.prune_backups(directory, now=NOW)
            self.assertEqual(first['status'], 'ok')
            self.assertFalse((directory / expired_name).exists())
            self.assertTrue((directory / keep_name).exists())
            self.assertEqual((directory / 'invoice-test-20260101-000000.dump').read_bytes(), b'test')
            self.assertEqual((directory / 'notes.txt').read_bytes(), b'keep')
            self.assertTrue((directory / 'invoices-20260231-000000.dump').exists())
            self.assertTrue(link.is_symlink())
            self.assertEqual(outside.read_text(encoding='utf-8'), 'safe')
            self.assertTrue(nested.is_dir())
            self.assertTrue((directory / self.mod.STATE_NAME).exists())

            self.write(directory, later_expired)
            output = StringIO()
            with redirect_stdout(output):
                skipped = self.mod.prune_backups(directory, now=NOW + timedelta(minutes=30))
            self.assertEqual(skipped['reason'], 'hourly')
            self.assertEqual(output.getvalue(), '')
            self.assertTrue((directory / later_expired).exists())

            with redirect_stdout(StringIO()):
                forced = self.mod.prune_backups(
                    directory, now=NOW + timedelta(minutes=30), force=True,
                )
            self.assertEqual(forced['deleted'], 1)
            self.assertFalse((directory / later_expired).exists())
            self.assertTrue((directory / keep_name).exists())

    def test_chicago_cutoff_is_applied_on_disk(self):
        now = datetime(2026, 6, 15, 4, 30, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            for name in (
                'invoices-20260608-090000.dump',
                'invoices-20260608-180000.dump',
                'invoices-20260607-090000.dump',
                'invoices-20260607-180000.dump',
                'invoices-20260615-010000.dump',
            ):
                self.write(directory, name)
            with redirect_stdout(StringIO()):
                result = self.mod.prune_backups(directory, now=now, force=True)
            self.assertEqual(result['names'], ['invoices-20260607-090000.dump'])
            remaining = {path.name for path in directory.iterdir()}
            self.assertIn('invoices-20260608-090000.dump', remaining)
            self.assertIn('invoices-20260608-180000.dump', remaining)
            self.assertNotIn('invoices-20260607-090000.dump', remaining)
            self.assertIn('invoices-20260607-180000.dump', remaining)
            self.assertIn('invoices-20260615-010000.dump', remaining)

    def test_broken_clock_deletes_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            older = directory / 'invoices-20180101-120000.dump'
            newer = directory / 'invoices-20180601-120000.dump'
            older.write_bytes(b'a')
            newer.write_bytes(b'b')
            output = StringIO()
            with redirect_stdout(output):
                result = self.mod.prune_backups(
                    directory, now=datetime(2019, 1, 1, tzinfo=CHICAGO),
                )
            self.assertEqual(result['reason'], 'clock')
            self.assertEqual(result['deleted'], 0)
            self.assertTrue(older.exists())
            self.assertTrue(newer.exists())
            self.assertIn('nothing deleted', output.getvalue())
            self.assertEqual(self.mod.main([
                '--backup-dir', folder, '--now', 'not-a-timestamp',
            ]), 0)
            self.assertTrue(older.exists())
            self.assertIsNone(self.mod.parse_now('2026-06-15T12:00:00'))
            self.assertIsNone(self.mod.parse_now('yesterday'))


if __name__ == '__main__':
    unittest.main()
