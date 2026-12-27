"""Run the real delete handler in isolation, without production data or a database."""
import ast
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
import re


class FakeDB:
    def __init__(self, mode='repair'):
        self.row = dict(id='a' * 32, order_id=7, completed_date='2026-12-27',
                        service_report_data=json.dumps({'mode': mode, 'analysis': 'keep'}),
                        equipment_number='equipment', position_number='position')
        self.commits = 0
        self.writes = 0

    def execute(self, sql, values):
        if sql.startswith('select'):
            assert 'for update' in sql
            return SimpleNamespace(fetchone=lambda: self.row)
        assert sql.startswith('update field_repairs set service_report_data')
        self.row['service_report_data'] = values[0]
        self.writes += 1

    def commit(self):
        self.commits += 1


def handler(db, *, allowed=True, token_user=1):
    source = Path(__file__).resolve().parents[1] / 'field_work.py'
    root = ast.parse(source.read_text(encoding='utf-8-sig'))
    func = next(node for node in ast.walk(root)
                if isinstance(node, ast.FunctionDef) and node.name == 'delete_field_repair_record')
    func.decorator_list = []
    tree = ast.Module(body=[func], type_ignores=[])
    logs, permission_checks = [], []
    class Signer:
        def __init__(self, *args, **kwargs): pass
        def loads(self, token, max_age):
            assert token == 'signed' and max_age == 7200
            return {'user': token_user, 'repair': 'a' * 32}
    def abort(status):
        raise PermissionError(status)
    env = dict(
        check_write=lambda: None, api={
            'has_action_permission': lambda *args: allowed,
            'db': lambda: db, 'require_service_order': permission_checks.append,
            'log_action': lambda *args: logs.append(args),
        }, app=SimpleNamespace(secret_key='test'),
        request=SimpleNamespace(get_json=lambda **kw: {'token': 'signed'}),
        g=SimpleNamespace(user={'id': 1}), URLSafeTimedSerializer=Signer,
        BadSignature=ValueError, SignatureExpired=ValueError, abort=abort,
        jsonify=lambda **kwargs: kwargs, re=re, json=json,
    )
    exec(compile(tree, str(source), 'exec'), env)
    return env['delete_field_repair_record'], logs, permission_checks


class ReportDeleteTest(unittest.TestCase):
    def test_first_and_repeated_delete_are_success_and_log_once(self):
        db = FakeDB()
        delete, logs, checks = handler(db)
        self.assertEqual(delete(), {'ok': True, 'deleted': 1})
        self.assertEqual(delete(), {'ok': True, 'deleted': 0})
        self.assertEqual(db.writes, 1)
        self.assertEqual(db.commits, 1)
        self.assertEqual(len(logs), 1)
        self.assertEqual(checks, [7, 7])
        self.assertEqual(json.loads(db.row['service_report_data']), {'mode': 'void', 'analysis': 'keep'})

    def test_non_report_does_not_get_voided(self):
        db = FakeDB('batch')
        delete, logs, _ = handler(db)
        result, status = delete()
        self.assertEqual(status, 409)
        self.assertIn('error', result)
        self.assertEqual(db.writes, 0)
        self.assertFalse(logs)

    def test_permissions_are_enforced_even_when_already_deleted(self):
        db = FakeDB('void')
        delete, logs, _ = handler(db, allowed=False)
        with self.assertRaises(PermissionError):
            delete()
        delete, logs, _ = handler(db, token_user=2)
        with self.assertRaises(PermissionError):
            delete()
        self.assertEqual(db.writes, 0)


if __name__ == '__main__':
    unittest.main()
