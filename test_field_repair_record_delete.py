import json
import unittest
import uuid

from itsdangerous import URLSafeTimedSerializer

import test_field_work as field_fixture


class RepairRecordDeleteTest(unittest.TestCase):
    def setUp(self):
        self.f = field_fixture.FieldWorkTest()
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.http = self.f.http
        self.module = self.f.module
        self.f.fixture.login('Manager')
        # app.now() 走公司时区设置，需要应用上下文；抽离 timezone 模块后这里必须显式进入。
        with self.module.app.app_context():
            self.day = self.module.now()[:10]
        self.repair_ids = [uuid.uuid4().hex, uuid.uuid4().hex]
        for repair_id, number in zip(self.repair_ids, ('111', '222')):
            created = self.http.post(
                f'/api/field/orders/{self.f.fixture.order}/repair-records',
                json={'id': repair_id, 'equipment_number': number, 'equipment_model': 'LCI-400CR',
                      'job_mode': 'repair', 'no_equipment_number': False},
                headers={'X-Field-Token': self.f.csrf},
            )
            self.assertEqual(created.status_code, 200, created.text)
            completed = self.http.post(
                f'/api/field/orders/{self.f.fixture.order}/repair-records',
                json={'id': repair_id, 'action': 'complete', 'work_content': '测试维修',
                      'result': '已完成', 'service_report': {
                          'mode': 'repair', 'analysis': '测试分析', 'steps': '测试步骤',
                          'warranty': '质保内',
                      }},
                headers={'X-Field-Token': self.f.csrf},
            )
            self.assertEqual(completed.status_code, 200, completed.text)

    def reports(self):
        return self.http.get(
            f'/api/field/orders/{self.f.fixture.order}/chiller-reports',
            query_string={'date': self.day},
        )

    def delete(self, token, csrf=None):
        return self.http.post('/api/field/repairs/record/delete', json={'token': token},
                              headers={'X-Field-Token': csrf or self.f.csrf})

    def modes(self):
        with self.module.app.app_context():
            rows = self.module.db().execute(
                'select id, service_report_data from field_repairs where id in (?, ?) order by equipment_number',
                self.repair_ids,
            ).fetchall()
        return [json.loads(row['service_report_data'])['mode'] for row in rows]

    def test_delete_report_hides_download_and_keeps_photos(self):
        listed = self.reports()
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertEqual([row['label'] for row in listed.json['rows']], ['111', '222'])
        token = listed.json['rows'][0]['delete_token']
        self.assertTrue(token)
        response = self.delete(token)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['deleted'], 1)
        self.assertEqual([row['label'] for row in self.reports().json['rows']], ['222'])
        self.assertEqual(self.modes(), ['void', 'repair'])
        self.assertEqual(self.delete(token).status_code, 409)
        with self.module.app.app_context():
            logs = self.module.db().execute(
                "select * from audit_logs where entity_type = 'field_repair' and action = 'delete'"
            ).fetchall()
        self.assertEqual(len(logs), 1)
        self.assertEqual(logs[0]['entity_id'], self.repair_ids[0])

    def test_permission_csrf_and_signed_token(self):
        token = self.reports().json['rows'][0]['delete_token']
        self.assertEqual(self.delete(token, 'wrong').status_code, 403)
        self.assertEqual(self.delete(token + 'tampered').status_code, 409)
        self.f.fixture.login('Submitter')
        self.assertIsNone(self.reports().json['rows'][0]['delete_token'])
        self.assertEqual(self.delete(token).status_code, 403)
        self.assertEqual(self.modes(), ['repair', 'repair'])

    def test_second_report_on_same_device_merges_into_one_row(self):
        """同一台设备当天多次结案只占一行，记录明细挂在 records 下。"""
        repeat = uuid.uuid4().hex
        for action, payload in (
            ('open', {'id': repeat, 'equipment_number': '111', 'equipment_model': 'LCI-400CR',
                      'job_mode': 'repair', 'no_equipment_number': False}),
            ('complete', {'id': repeat, 'action': 'complete', 'work_content': '再次处理',
                          'result': '已完成', 'service_report': {
                              'mode': 'repair', 'analysis': '复测分析', 'steps': '复测步骤',
                              'warranty': '质保内',
                          }}),
        ):
            response = self.http.post(
                f'/api/field/orders/{self.f.fixture.order}/repair-records',
                json=payload, headers={'X-Field-Token': self.f.csrf},
            )
            self.assertEqual(response.status_code, 200, response.text)
        listed = self.reports().json
        self.assertEqual([row['label'] for row in listed['rows']], ['111', '222'])
        self.assertEqual([row['count'] for row in listed['rows']], [2, 1])
        self.assertEqual(len(listed['rows'][0]['records']), 2)
        self.assertEqual(listed['record_count'], 3)
        # 合并后的每一行都能单独删除其中一条记录。
        self.assertIsNone(listed['rows'][0]['delete_token'])
        self.assertTrue(all(record['delete_token'] for record in listed['rows'][0]['records']))
        deleted = self.delete(listed['rows'][0]['records'][0]['delete_token'])
        self.assertEqual(deleted.status_code, 200, deleted.text)
        after = self.reports().json
        self.assertEqual([row['count'] for row in after['rows']], [1, 1])
        self.assertTrue(after['rows'][0]['delete_token'])

    def test_unfinished_record_cannot_be_deleted(self):
        pending = uuid.uuid4().hex
        created = self.http.post(
            f'/api/field/orders/{self.f.fixture.order}/repair-records',
            json={'id': pending, 'equipment_number': '333', 'job_mode': 'repair', 'no_equipment_number': False},
            headers={'X-Field-Token': self.f.csrf},
        )
        self.assertEqual(created.status_code, 200, created.text)
        signer = URLSafeTimedSerializer(self.module.app.secret_key, salt='delete-field-repair-record')
        token = signer.dumps({'user': self.f.fixture.people['Manager'], 'repair': pending})
        response = self.delete(token)
        self.assertEqual(response.status_code, 409)
        self.assertIn('已结案', response.json['error'])


if __name__ == '__main__':
    unittest.main()
