import hashlib
import json
import re
import tempfile
import unittest
import uuid
from unittest.mock import patch
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from PIL import Image
import test_expense_on_behalf as fixture
import photo_worker
import field_work


class FieldWorkTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture.ExpenseOnBehalfTest()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.module = self.fixture.app
        self.http = self.fixture.http
        self.root = Path(self.fixture.temp.name) / 'shared'
        self.module.SHARED_PHOTOS_DIR = str(self.root)
        self.module.app.static_folder = str(fixture.ROOT / 'static')
        self.csrf = self.http.get('/api/field/session').json['csrf']
        self.capture_time = (datetime.now(timezone.utc) - timedelta(days=2)).replace(hour=23,minute=30,second=0,microsecond=0)
        photo = BytesIO()
        Image.new('RGB', (2600, 1950), 'green').save(photo, 'JPEG')
        self.photo = photo.getvalue()

    def upload(self, **overrides):
        data = dict(client_id=uuid.uuid4().hex, order_id=str(self.fixture.order),
                    user_id=str(self.fixture.people['Submitter']), captured_at=self.capture_time.isoformat(),
                    timezone_name='Pacific/Kiritimati', latitude='52.1', longitude='4.3', accuracy='8',
                    source='camera', note='Equipment check', photo=(BytesIO(self.photo), 'photo.jpg'))
        data.update(equipment_number='BESB-2B6-1', position_number='B6-1', equipment_session=uuid.uuid4().hex,
                    no_equipment_number='false')
        data.update(overrides)
        return self.http.post('/api/field/photos', data=data, headers={'X-Field-Token':self.csrf})

    def test_offline_capture_date_compression_and_worker_stable_filename(self):
        response = self.upload()
        self.assertEqual(response.status_code, 200, response.text)
        with self.module.app.app_context():
            row = self.module.db().execute('select * from field_photos').fetchone()
        expected_date = (self.capture_time + timedelta(hours=14)).date().isoformat()
        self.assertEqual(row['capture_date'], expected_date)
        path = self.root / row['relative_path']
        self.assertEqual(path.parent.name, expected_date)
        self.assertIn(f"-u{self.fixture.people['Submitter']}-", path.name)
        with Image.open(path) as photo:
            self.assertEqual(photo.format,'JPEG')
            self.assertLessEqual(max(photo.size),1800)
        old_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(photo_worker.rename_existing_pictures_by_datetime(self.root / 'SO-DELEGATE'),0)
        self.assertEqual(photo_worker.clean_duplicate_pictures(self.root / 'SO-DELEGATE'),0)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),old_hash)

    def test_retry_is_idempotent_and_collision_is_rejected(self):
        key = uuid.uuid4().hex
        first = self.upload(client_id=key)
        retry = self.upload(client_id=key)
        self.assertTrue(retry.json['duplicate'])
        self.assertEqual(first.json['id'],retry.json['id'])
        self.photo = self.photo + b'extra'
        self.assertEqual(self.upload(client_id=key).status_code,409)

    def test_legacy_invalid_photo_id_is_repaired_idempotently(self):
        first = self.upload(client_id='undefined', source='file', watermark_source='original', location_verified='false', manual_capture_date='2026-09-11')
        retry = self.upload(client_id='undefined', source='file', watermark_source='original', location_verified='false', manual_capture_date='2026-09-11')
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(retry.status_code, 200, retry.text)
        self.assertTrue(retry.json['duplicate'])
        with self.module.app.app_context():
            self.assertEqual(self.module.db().execute('select count(*) from field_photos').fetchone()[0], 1)
        with self.module.app.app_context():
            self.assertEqual(self.module.db().execute('select count(*) from field_photos').fetchone()[0],1)

    def test_uploaded_photo_immediately_available_in_nas_date_folder(self):
        self.assertEqual(self.upload().status_code, 200)
        day = (self.capture_time + timedelta(hours=14)).date().isoformat()
        response = self.http.get('/shared-photos/browse', query_string={'path':'SO-DELEGATE', 'day':day})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json['images']), 1)
        self.assertEqual(response.json['status']['completed'], 1)
        self.assertIn('/pictures/' + day + '/', response.json['images'][0]['path'])
        with self.http.get(response.json['images'][0]['thumbnail']) as thumbnail:
            self.assertEqual(thumbnail.status_code, 200)

    def test_invalid_coordinates_time_image_and_owner_rejected(self):
        for changes in ({'latitude':'nan'}, {'accuracy':'-1'}, {'longitude':'inf'},
                        {'timezone_name':'Unknown/Zone'}, {'captured_at':'2026-09-01'},
                        {'captured_at':(datetime.now(timezone.utc)+timedelta(days=2)).isoformat()},
                        {'photo':(BytesIO(b'not an image'),'fake.jpg')}):
            with self.subTest(changes=changes):
                self.assertEqual(self.upload(**changes).status_code,422)
        self.assertEqual(self.upload(user_id=str(self.fixture.people['Beneficiary'])).status_code,200)
        with self.module.app.app_context():
            owner = self.module.db().execute('select user_id from field_photos order by id desc').fetchone()['user_id']
        self.assertEqual(owner, self.fixture.people['Submitter'])
        self.assertEqual(self.upload(equipment_number='', no_equipment_number='false').status_code,422)

    def test_device_session_metadata_is_saved_and_empty_number_is_explicit(self):
        session_id = uuid.uuid4().hex
        self.assertEqual(self.upload(equipment_number='INV-42', position_number='TOP', container_number='LYGU0217133',
                                     pump_fuse_numbers='1/2/3/4/5',
                                     technician_user_id=str(self.fixture.people['Beneficiary']),
                                     equipment_session=session_id).status_code, 200)
        self.assertEqual(self.upload(equipment_number='', position_number='LEFT', equipment_session=session_id, no_equipment_number='true').status_code, 200)
        with self.module.app.app_context():
            rows = self.module.db().execute('''select equipment_number, position_number, container_number, pump_fuse_numbers,
                                              equipment_session, technician_user_id, technician_name, user_id
                                       from field_photos order by id''').fetchall()
        self.assertEqual(tuple(rows[0]), ('INV-42', 'TOP', 'LYGU0217133', '1/2/3/4/5', session_id,
                                         self.fixture.people['Beneficiary'], 'Beneficiary', self.fixture.people['Submitter']))
        self.assertEqual(tuple(rows[1]), ('', 'LEFT', '', '', session_id,
                                         self.fixture.people['Submitter'], 'Submitter', self.fixture.people['Submitter']))

    def test_session_lists_technicians_and_invalid_technician_is_rejected(self):
        session = self.http.get('/api/field/session').json
        self.assertIn({'id': self.fixture.people['Submitter'], 'name': 'Submitter'}, session['technicians'])
        self.assertIn({'id': self.fixture.people['Beneficiary'], 'name': 'Beneficiary'}, session['technicians'])
        response = self.upload(technician_user_id='999999')
        self.assertEqual(response.status_code, 422)
        self.assertEqual(response.json['error'], '请选择有效的施工员。')

    def test_nameplate_recognition_prefers_labeled_machine_number(self):
        completed = type('Result', (), {'returncode':0, 'stdout':b'Machine Type LCI-400CR-01AZ-3487U\nManufacture Year 2024\nMachine Number 1023231239085\n'})()
        with patch.object(field_work.subprocess, 'run', return_value=completed):
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo':(BytesIO(self.photo),'plate.jpg')},
                                      headers={'X-Field-Token':self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['candidates'], ['1023231239085'])
        self.assertEqual(response.json['equipment_model'], 'LCI-400CR-01AZ-3487U')

    def test_nameplate_recognition_tolerates_ocr_label_damage_and_unlabeled_long_number(self):
        damaged = type('Result', (), {'returncode':0, 'stdout':b'Machlne Nurnber\n1023231239551\n'})()
        with patch.object(field_work.subprocess, 'run', return_value=damaged) as run:
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo':(BytesIO(self.photo),'plate.jpg')},
                                      headers={'X-Field-Token':self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['candidates'], ['1023231239551'])
        self.assertGreaterEqual(run.call_count, 2)

        invalid = type('Result', (), {'returncode':0, 'stdout':b'Machine Number INV-1023231239551\n123456789012\n'})()
        with patch.object(field_work.subprocess, 'run', return_value=invalid):
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo':(BytesIO(self.photo),'plate.jpg')},
                                      headers={'X-Field-Token':self.csrf})
        self.assertEqual(response.json['candidates'], [])

    def test_tongfei_nameplate_returns_machine_type_and_machine_number(self):
        plate = (
            'Inverter Liquid Cooling Unit\n'
            'Machine Type = LCI-400CR-01AZ-3487U Refrigerant R134a\n'
            'Machine Number = 1023240407536 Manufacture Year 2024\n'
        )
        completed = type('Result', (), {'returncode': 0, 'stdout': plate.encode('utf-8'), 'stderr': b''})()
        with patch.object(field_work.subprocess, 'run', return_value=completed) as run:
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo': (BytesIO(self.photo), 'plate.jpg')},
                                      headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['candidates'], ['1023240407536'])
        self.assertEqual(response.json['equipment_model'], 'LCI-400CR-01AZ-3487U')
        self.assertIn('utf-8', response.content_type.lower())
        command = run.call_args_list[0].args[0]
        self.assertIn('eng', command)
        self.assertNotIn('chi_sim+eng', command)

    def test_controller_fault_ocr_returns_simplified_chinese(self):
        screen = (
            '当前故障\n'
            '2026/11/17 23:00:10 2级故障 故障码175\n'
            'P3 水泵3干磨故障\n'
            '2026/11/17 23:00:10 2级故障 故障码168\n'
            'P2 水泵2干磨故障\n'
            'page 1/2\n'
        )
        completed = type('Result', (), {'returncode': 0, 'stdout': screen.encode('utf-8'), 'stderr': b''})()
        with patch.object(field_work.subprocess, 'run', return_value=completed) as run:
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo': (BytesIO(self.photo), 'screen.jpg'), 'mode': 'controller_fault'},
                                      headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        body = response.get_data()
        self.assertIn('水泵3干磨故障'.encode('utf-8'), body)
        self.assertNotIn('\\u6c34'.encode('ascii'), body)
        self.assertIn('故障码175', response.json['fault_text'])
        self.assertIn('P2 水泵2干磨故障', response.json['fault_text'])
        self.assertNotIn('page', response.json['fault_text'].casefold())
        command = run.call_args_list[0].args[0]
        self.assertIn('chi_sim+eng', command)
        self.assertIn('--oem', command)
        self.assertEqual(run.call_count, 2)

    def test_controller_fault_prefers_vision_model_over_ocr(self):
        payload = {
            'fault_codes': ['175'],
            'fault_text': ['2026/11/17 23:00:10 2级故障 故障码175', 'P3 水泵3干磨故障', 'page 1/2'],
            'display_text': ['当前故障'],
        }
        with patch.object(field_work, '_vision_settings_for_scene',
                          return_value={'model':'vision-model','base_url':'http://vision.test','api_key':'k'}), \
             patch.object(field_work, 'read_vision_json', return_value=payload), \
             patch.object(field_work.subprocess, 'run', side_effect=AssertionError('OCR must not run when vision answers')):
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo': (BytesIO(self.photo), 'screen.jpg'), 'mode': 'controller_fault'},
                                      headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['source'], 'llm')
        self.assertIn('P3 水泵3干磨故障', response.json['fault_text'])
        self.assertNotIn('page', response.json['fault_text'].casefold())

    def test_controller_fault_falls_back_to_ocr_when_vision_is_unavailable(self):
        # OCR 候选要求「故障码行 + 描述行」成对：码行含故障码，下一行是描述（含『故障』等关键词）。
        completed = type('Result', (), {'returncode': 0, 'stdout': '2级故障 故障码175\nP3 水泵3干磨故障\n'.encode('utf-8'), 'stderr': b''})()
        with patch.object(field_work, '_vision_settings_for_scene', return_value=None), \
             patch.object(field_work, '_vision_settings_for_nameplate', return_value=None), \
             patch.object(field_work, '_run_tesseract', return_value=completed):
            response = self.http.post('/api/field/recognize-equipment',
                                      data={'photo': (BytesIO(self.photo), 'screen.jpg'), 'mode': 'controller_fault'},
                                      headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json['source'], 'ocr')
        self.assertIn('故障码175', response.json['fault_text'])

    def test_repair_device_fields_follow_group_confirmation(self):
        repair_id = uuid.uuid4().hex
        created = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'fault': '线束接头松动', 'no_equipment_number': True},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(created.status_code, 200, created.text)
        updated = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'action': 'update_device', 'equipment_number': '1023240407536',
                  'equipment_model': 'LCI-400CR', 'position_number': '62-S1',
                  'container_number': 'lygu0217133', 'fault': ''},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(updated.status_code, 200, updated.text)
        with self.module.app.app_context():
            row = self.module.db().execute(
                'select equipment_number, position_number, container_number, fault from field_repairs where id = ?',
                (repair_id,),
            ).fetchone()
        self.assertEqual(row['container_number'], 'LYGU0217133')
        self.assertEqual(row['position_number'], '62-S1')
        self.assertEqual(row['equipment_number'], '1023240407536')
        self.assertEqual(row['fault'], '线束接头松动')

    def test_repair_work_content_saves_without_completing(self):
        repair_id = uuid.uuid4().hex
        created = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'equipment_number': '1023240407536', 'equipment_model': 'LCI-400CR',
                  'fault': '线束接头松动', 'no_equipment_number': False},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(created.status_code, 200, created.text)
        work = '检测保险丝，发现保险丝完好。重新插拔接头并用扎带紧固。'
        saved = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'action': 'save_work', 'work_content': work},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        with self.module.app.app_context():
            row = self.module.db().execute(
                'select work_content, completed_date from field_repairs where id = ?', (repair_id,)
            ).fetchone()
        self.assertEqual(row['work_content'], work)
        self.assertIsNone(row['completed_date'])
        empty = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'action': 'save_work', 'work_content': '   '},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(empty.status_code, 422)

    def test_repair_fault_stores_long_simplified_chinese(self):
        fault = '水泵3干磨故障。' * 400
        self.assertGreater(len(fault), 1000)
        self.assertLessEqual(len(fault), 4000)
        response = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={
                'id': uuid.uuid4().hex,
                'equipment_number': '1023240407536',
                'equipment_model': 'LCI-400CR-01AZ-3487U',
                'position_number': 'B6-1',
                'container_number': 'LYGU0217133',
                'fault': fault,
                'no_equipment_number': False,
            },
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(response.status_code, 200, response.text)
        with self.module.app.app_context():
            row = self.module.db().execute(
                'select fault, equipment_model, equipment_number from field_repairs'
            ).fetchone()
        self.assertEqual(row['fault'], fault)
        self.assertEqual(row['equipment_model'], 'LCI-400CR-01AZ-3487U')
        self.assertEqual(row['equipment_number'], '1023240407536')
        listed = self.http.get(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(listed.status_code, 200, listed.text)
        self.assertIn('水泵3干磨故障'.encode('utf-8'), listed.get_data())
        self.assertEqual(listed.json['rows'][0]['fault'], fault)

    def test_ledger_json_delete_token_and_photo_delete(self):
        upload = self.upload()
        self.assertEqual(upload.status_code, 200, upload.text)
        photo_id = upload.json['id']
        with self.module.app.app_context():
            row = self.module.db().execute('select * from field_photos where id = ?', (photo_id,)).fetchone()
        relative = Path(row['relative_path'])
        original_path = self.root / relative
        thumb_path = self.root / relative.parts[0] / 'thumbnails' / relative.parts[2] / relative.parts[3]
        self.assertTrue(original_path.exists())

        # employee (Submitter): list ok, but can_delete False and no token
        listing = self.http.get('/api/field/photos').json
        mine = next(r for r in listing['rows'] if r['id'] == photo_id)
        self.assertFalse(mine['can_delete'])
        self.assertNotIn('delete_token', mine)

        # manager: can_delete True with a signed token
        self.fixture.login('Manager')
        listing = self.http.get('/api/field/photos').json
        mine = next(r for r in listing['rows'] if r['id'] == photo_id)
        self.assertTrue(mine['can_delete'])
        token = mine['delete_token']
        self.assertGreater(len(token), 20)

        # bogus token -> 409
        response = self.http.post('/api/field/photos/delete', json={'token': 'bogus'},
                                  headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 409)

        # valid token -> row gone, files gone
        response = self.http.post('/api/field/photos/delete', json={'token': token},
                                  headers={'X-Field-Token': self.csrf})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json['ok'])
        self.assertEqual(response.json['deleted'], 1)
        with self.module.app.app_context():
            self.assertIsNone(self.module.db().execute('select id from field_photos where id = ?', (photo_id,)).fetchone())
        self.assertFalse(original_path.exists())
        self.assertFalse(thumb_path.exists())

    def test_watermark_password_and_adjusted_time_metadata(self):
        with self.module.app.app_context():
            self.module.set_setting('field_watermark_time_password', 'plain-test-password')
            self.module.db().commit()
        wrong = self.http.post('/api/field/verify-watermark-password', json={'password':'wrong'}, headers={'X-Field-Token':self.csrf})
        right = self.http.post('/api/field/verify-watermark-password', json={'password':'plain-test-password'}, headers={'X-Field-Token':self.csrf})
        self.assertEqual(wrong.status_code, 403)
        self.assertEqual(right.status_code, 200)
        adjusted = '2010-05-06T07:08:09+00:00'
        response = self.upload(photo_type='equipment', watermark_at=adjusted, batch_id=uuid.uuid4().hex)
        self.assertEqual(response.status_code, 200, response.text)
        with self.module.app.app_context():
            row = self.module.db().execute('select photo_type, watermark_at, batch_id from field_photos').fetchone()
        self.assertEqual(row['photo_type'], 'equipment')
        self.assertEqual(row['watermark_at'], adjusted)
        self.assertTrue(row['batch_id'])

    def test_adjusted_watermark_controls_archive_day_in_local_timezone(self):
        for stamp, day, clock in [('2026-09-11T22:00:00+00:00','2026-09-11','170000'),
                                  ('2026-09-12T02:00:00+00:00','2026-09-11','210000')]:
            with self.subTest(stamp=stamp):
                response=self.upload(watermark_at=stamp,timezone_name='America/Chicago')
                self.assertEqual(response.status_code,200,response.text)
                self.assertEqual(response.json['capture_date'],day)
                with self.module.app.app_context():
                    row=self.module.db().execute('select * from field_photos where id=?',(response.json['id'],)).fetchone()
                self.assertEqual(row['captured_at'],self.capture_time.isoformat())
                self.assertEqual(row['capture_date_source'],'watermark')
                self.assertEqual(Path(row['relative_path']).parent.name,day)
                self.assertTrue(Path(row['relative_path']).name.startswith('20260911_'+clock))
                self.assertTrue((self.root / row['relative_path']).exists())

    def test_selected_photo_can_keep_its_original_watermark(self):
        response = self.upload(source='file', watermark_source='original', location_verified='false')
        self.assertEqual(response.status_code, 422)
        self.assertTrue(response.json['needs_capture_date'])
        with self.module.app.app_context():
            self.assertEqual(self.module.db().execute('select count(*) from field_photos').fetchone()[0], 0)
        response = self.upload(source='file', watermark_source='original', location_verified='false', manual_capture_date='2026-09-11')
        self.assertEqual(response.status_code, 200, response.text)
        with self.module.app.app_context():
            row = self.module.db().execute('select source, watermark_source, location_verified from field_photos').fetchone()
        self.assertEqual(dict(row), {'source': 'file', 'watermark_source': 'original', 'location_verified': 0})
        listed = self.http.get('/api/field/photos').json['rows'][0]
        self.assertEqual(listed['watermark_source'], 'original')
        self.assertEqual(self.upload(source='camera', watermark_source='original').status_code, 422)
        generated = self.upload(source='file', watermark_source='system', location_verified='false', latitude='0', longitude='0', accuracy='100000',
                                watermark_at=(self.capture_time - timedelta(hours=1)).isoformat(), photo_type='arrival')
        self.assertEqual(generated.status_code, 200, generated.text)
        with self.module.app.app_context():
            generated_row = self.module.db().execute('select location_verified, photo_type, capture_date_source, watermark_at from field_photos where id = ?', (generated.json['id'],)).fetchone()
        self.assertEqual((generated_row['location_verified'], generated_row['photo_type'], generated_row['capture_date_source']), (0, 'arrival', 'watermark'))
        self.assertEqual(self.upload(source='camera', watermark_source='system', location_verified='false').status_code, 422)
        repaired = self.upload(client_id='old-draft', source='file', watermark_source='original',
                               location_verified='false', captured_at='invalid', timezone_name='Old/Phone', latitude='nan', manual_capture_date='2026-09-11')
        self.assertEqual(repaired.status_code, 200, repaired.text)
        repaired_source = self.upload(client_id='old-source', source='undefined', watermark_source='original',
                                      location_verified='false', manual_capture_date='2026-09-11')
        self.assertEqual(repaired_source.status_code, 200, repaired_source.text)
        self.assertEqual(self.upload(source='undefined', watermark_source='system').status_code, 422)

    def test_csrf_login_and_permission_required(self):
        self.csrf = 'invalid'
        self.assertEqual(self.upload().status_code,403)
        with self.http.session_transaction() as session:
            session.clear()
        self.assertEqual(self.http.get('/api/field/session').status_code,401)
        self.assertEqual(self.upload().status_code,401)

    def test_thumbnail_preview_falls_back_when_thumbnail_missing(self):
        photo_id = self.upload().json['id']
        with self.module.app.app_context():
            row = self.module.db().execute(
                'select relative_path from field_photos where id = ?', (photo_id,)
            ).fetchone()
        relative = Path(row['relative_path'])
        thumb_path = self.root / relative.parts[0] / 'thumbnails' / relative.parts[2] / relative.parts[3]
        thumb_path.unlink(missing_ok=True)
        with self.http.get(f'/field/photos/{photo_id}?thumb=1') as response:
            self.assertEqual(response.status_code, 200)
            self.assertIn('image/jpeg', response.headers['Content-Type'])

    def test_photo_register_scoped_by_service_order_access(self):
        photo_id = self.upload().json['id']
        # 内部员工看全部工单照片。
        self.fixture.login('Beneficiary')
        self.assertEqual(len(self.http.get('/api/field/photos').json['rows']), 1)
        self.assertEqual(self.http.get(f'/field/photos/{photo_id}').status_code,200)
        # 外部员工未指派工单时看不到照片，预览直链同样拒绝。
        self.fixture.login('External')
        self.assertEqual(self.http.get('/api/field/session').json['orders'],[])
        self.assertEqual(self.http.get('/api/field/session').json['ledger_orders'],[])
        self.assertEqual(self.http.get('/api/field/photos').json['rows'],[])
        self.assertEqual(self.http.get(f'/field/photos/{photo_id}').status_code,404)
        # 指派工单后即可看到该工单照片。
        with self.module.app.app_context():
            db = self.module.db()
            db.execute('insert into user_service_orders (user_id, service_order_id, assigned_by, assigned_at) values (?,?,?,?)',
                       (self.fixture.people['External'], self.fixture.order, self.fixture.people['Manager'], self.module.now()))
            db.commit()
        self.fixture.login('External')
        self.assertEqual(len(self.http.get('/api/field/photos').json['rows']), 1)
        self.assertEqual(self.http.get(f'/field/photos/{photo_id}').status_code,200)
        # 外部管理员只看本客户工单；客户不符或缺失时一律拒绝。
        with self.module.app.app_context():
            db = self.module.db()
            db.execute("insert into clients (client_number,name,short_name,created_at) values ('C-1','Site','Site',?)",
                       (self.module.now(),))
            client_id = db.execute('select id from clients where client_number = ?', ('C-1',)).fetchone()['id']
            db.execute("insert into users (name,email,password_hash,role,client_id,is_active,created_at) values ('Vendor','vendor@test.invalid','unused','external_manager',?,1,?)",
                       (client_id, self.module.now()))
            db.execute("insert into users (name,email,password_hash,role,client_id,is_active,created_at) values ('Other','other@test.invalid','unused','external_manager',null,1,?)",
                       (self.module.now(),))
            db.commit()
            self.fixture.people['Vendor'] = db.execute('select id from users where name = ?', ('Vendor',)).fetchone()['id']
            self.fixture.people['Other'] = db.execute('select id from users where name = ?', ('Other',)).fetchone()['id']
            db.execute('update service_orders set client_id = ? where id = ?', (client_id, self.fixture.order))
            db.commit()
        self.fixture.login('Vendor')
        self.assertEqual(len(self.http.get('/api/field/photos').json['rows']), 1)
        self.assertEqual(self.http.get(f'/field/photos/{photo_id}').status_code,200)
        self.fixture.login('Other')
        self.assertEqual(self.http.get('/api/field/photos').json['rows'],[])
        self.assertEqual(self.http.get(f'/field/photos/{photo_id}').status_code,404)
        # 管理角色不受影响。
        self.fixture.login('Manager')
        listing = self.http.get('/api/field/photos')
        self.assertEqual(len(listing.json['rows']),1)
        self.assertIn('no-store',listing.headers['Cache-Control'])
        with self.http.get(f'/field/photos/{photo_id}?thumb=1') as response:
            self.assertEqual(response.status_code,200)
            self.assertIn('no-store',response.headers['Cache-Control'])
        self.assertEqual(self.http.get('/reports/field-photos').status_code,200)
        page = self.http.get('/reports/field-photos')
        self.assertIn('name="order_id"', page.text)
        self.assertIn('全部工单', page.text)
        self.assertIn('SO-DELEGATE', page.text)
        self.assertEqual(self.http.get('/api/field/photos?q=unknown').json['rows'],[])
        self.assertEqual(self.http.get('/api/field/photos?order_id=999999').json['rows'], [])
        self.assertEqual(self.http.get('/api/field/photos.xlsx?q=Equipment').status_code,200)

    def test_ledger_filters_by_site_and_photo_type(self):
        # v0.1.242: 照片台账新增「站点」「照片类型」筛选字段
        self.assertEqual(self.upload(photo_type='equipment').status_code, 200, )
        self.assertEqual(self.upload(photo_type='arrival', equipment_number='BESB-9Z9-9').status_code, 200)
        self.fixture.login('Manager')
        rows = self.http.get('/api/field/photos', query_string={'photo_type': 'arrival'}).json['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['photo_type'], 'arrival')
        rows = self.http.get('/api/field/photos', query_string={'photo_type': 'equipment'}).json['rows']
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['photo_type'], 'equipment')
        rows = self.http.get('/api/field/photos', query_string={'site': 'Site'}).json['rows']
        self.assertEqual(len(rows), 2)
        self.assertEqual(self.http.get('/api/field/photos', query_string={'site': '不存在的站点'}).json['rows'], [])
        page = self.http.get('/reports/field-photos')
        self.assertEqual(page.status_code, 200)
        for name in ('name="site"', 'name="photo_type"', 'name="technician"'):
            self.assertIn(name, page.text)
        field_page = self.http.get('/field/')
        self.assertEqual(field_page.status_code, 200)
        self.assertIn('name="photo_type"', field_page.text, '手机端台账也要能按照片类型筛选')

    def test_repair_register_groups_device_photos_and_exports_manual_fields(self):
        session_id = uuid.uuid4().hex
        for note in ('Before repair', 'After repair'):
            response = self.upload(equipment_number='10232502W0738', position_number='4A1-4',
                                   container_number='LYGU0217133', pump_fuse_numbers='1/2/3/4/5',
                                   equipment_session=session_id, batch_id='batch-one', photo_type='equipment', note=note)
            self.assertEqual(response.status_code, 200, response.text)
        response = self.upload(equipment_number='10232502W0738', position_number='4A1-4',
                               container_number='LYGU0217133', pump_fuse_numbers='4/6',
                               equipment_session=uuid.uuid4().hex, batch_id='batch-two',
                               photo_type='equipment', note='Fuse replaced')
        self.assertEqual(response.status_code, 200, response.text)
        # 进场 / 离场 / 自检即使带着设备字段，也不得混入设备维修清单。
        for kind in ('arrival', 'departure', 'safety'):
            self.assertEqual(self.upload(equipment_number='10232502W0738', position_number='4A1-4',
                                         photo_type=kind).status_code, 200)
        self.fixture.login('Manager')
        page = self.http.get('/reports/field-repairs')
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        for value in ('10232502W0738', '4A1-4', 'LYGU0217133', '3 张'):
            self.assertIn(value, body)
        for header in ('<th>设备型号</th>', '<th>工作内容</th>'):
            self.assertIn(header, body)
        self.assertNotIn('6 张', body)
        self.assertIn('photo_type=equipment', body)
        self.assertIn('position_number=4A1-4', body)
        self.assertEqual(body.count('<td>10232502W0738</td>'), 1)
        export = self.http.get('/api/field/repairs.xlsx')
        self.assertEqual(export.status_code, 200)
        self.assertIn('spreadsheetml', export.content_type)

    def test_repair_register_merges_sessions_by_position_and_fills_blank_fields(self):
        # 2026-11-17：同一位置号先拍铭牌（没填位置号），再补拍集装箱号；
        # 另一条重复拍摄同位置时，台账按位置号合成一行，空栏位用同位置的记录补齐。
        def photo(**fields):
            row = dict(id=0, order_id=1, order_number='SO-MERGE', capture_date='2026-11-17',
                       position_number='', container_number='', equipment_number='1023240407536',
                       equipment_model='', work_content='', pump_fuse_numbers='', note='',
                       technician_name='Tech', employee_name='Tech', repair_phase='',
                       equipment_session='', completed_date='')
            row.update(fields)
            return row

        photos = [
            photo(id=1, equipment_session='nameplate-session'),
            photo(id=2, equipment_session='nameplate-session', position_number='62-S1'),
            photo(id=3, equipment_session='container-session', position_number='62-S1',
                  container_number='708772-9', equipment_model='LCI-400CR-01AZ-3487U',
                  work_content='检测保险丝，用扎带紧固接头。'),
        ]
        rows = field_work.group_repair_photos(photos)
        self.assertEqual(len(rows), 1)
        merged = rows[0]
        self.assertEqual(merged['position_number'], '62-S1')
        self.assertEqual(merged['container_number'], '708772-9')
        self.assertEqual(merged['equipment_model'], 'LCI-400CR-01AZ-3487U')
        self.assertEqual(merged['work_content'], '检测保险丝，用扎带紧固接头。')
        self.assertEqual(merged['photo_count'], 3)
        self.assertEqual(merged['photo_ids'], [1, 2, 3])

    def test_repair_register_keeps_conflicting_nameplates_apart(self):
        # 同一位置号下铭牌号互相冲突，说明不是同一台设备，不能合并成一行。
        def photo(**fields):
            row = dict(id=0, order_id=1, order_number='SO-CONFLICT', capture_date='2026-11-17',
                       position_number='62-S1', container_number='708772-9', equipment_number='',
                       equipment_model='', work_content='', pump_fuse_numbers='', note='',
                       technician_name='Tech', employee_name='Tech', repair_phase='',
                       equipment_session='', completed_date='')
            row.update(fields)
            return row

        rows = field_work.group_repair_photos([
            photo(id=1, equipment_session='a', equipment_number='1023240407536'),
            photo(id=2, equipment_session='b', equipment_number='1023240407999'),
        ])
        self.assertEqual(len(rows), 2)
        self.assertEqual([row['equipment_number'] for row in rows], ['1023240407536', '1023240407999'])

    def test_repair_register_merges_distinct_work_content(self):
        # 两条记录各有不同的工作内容时保留两条并合到同一行，用 ' / ' 连接。
        def photo(**fields):
            row = dict(id=0, order_id=1, order_number='SO-WORK', capture_date='2026-11-17',
                       position_number='63-S1', container_number='708767-3', equipment_number='1023240407536',
                       equipment_model='', work_content='', pump_fuse_numbers='', note='',
                       technician_name='Tech', employee_name='Tech', repair_phase='',
                       equipment_session='', completed_date='')
            row.update(fields)
            return row

        rows = field_work.group_repair_photos([
            photo(id=1, equipment_session='a', work_content='更换保险'),
            photo(id=2, equipment_session='b', work_content='紧固接头'),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['work_content'], '更换保险 / 紧固接头')

    def test_repair_text_form_keeps_merged_sources_separate(self):
        # 同一位置号的两条维修记录合成一行时，编辑表单仍按来源分别列出。
        # 内容相同的照片备注合成一项，并写明会一起更新哪些照片。
        repair_a = 'a' * 32
        repair_b = 'b' * 32
        sentence = '检测故障。暂时没有可替换保险丝。需要购买保险丝后再替换。'

        def photo(**fields):
            row = dict(id=0, order_id=7, order_number='SO2611005', capture_date='2026-11-20',
                       position_number='1B3-1', container_number='BOX1', equipment_number='NAME-1',
                       equipment_model='LCI-400CR', work_content='', fault='', result='',
                       pump_fuse_numbers='', note='', fault_note='', technician_name='Tech',
                       employee_name='Tech', repair_phase='', equipment_session='', completed_date='',
                       repair_id='')
            row.update(fields)
            return row

        rows = field_work.group_repair_photos([
            photo(id=11, equipment_session=repair_a, repair_id=repair_a, repair_phase='before',
                  fault='保险丝熔断', work_content=sentence, result='待更换', note='旧备注',
                  fault_note='屏幕故障说明'),
            photo(id=12, equipment_session=repair_a, repair_id=repair_a, repair_phase='after',
                  fault='保险丝熔断', work_content=sentence, result='待更换', note='旧备注'),
            photo(id=21, equipment_session=repair_b, repair_id=repair_b, repair_phase='before',
                  position_number='1B3-1', fault='接头松动', work_content='紧固接头', result='已完成',
                  note='另一条备注'),
        ])
        self.assertEqual(len(rows), 1)
        self.assertIn(sentence, rows[0]['work_content'])
        self.assertIn('紧固接头', rows[0]['work_content'])
        form = field_work.repair_text_form(rows[0])
        self.assertEqual(form['title'], 'SO2611005 · 2026-11-20 · 1B3-1')
        self.assertEqual([item['id'] for item in form['repairs']], [repair_a, repair_b])
        self.assertEqual(form['repairs'][0]['work_content'], sentence)
        self.assertEqual(form['repairs'][0]['fault'], '保险丝熔断')
        self.assertEqual(form['repairs'][0]['result'], '待更换')
        self.assertEqual(form['repairs'][1]['work_content'], '紧固接头')
        self.assertNotIn(' / ', form['repairs'][0]['work_content'])
        self.assertEqual(form['notes'][0]['photo_ids'], [11, 12])
        self.assertIn('#11（维修前）', form['notes'][0]['label'])
        self.assertIn('#12（维修后）', form['notes'][0]['label'])
        self.assertEqual(form['notes'][1]['photo_ids'], [21])
        self.assertEqual(form['fault_notes'][0]['photo_ids'], [11])
        self.assertEqual(form['fault_notes'][0]['fault_note'], '屏幕故障说明')

    def _repair_with_photos(self, repair_id, position, work, note, result='待更换', fault='保险丝熔断', fault_note=''):
        created = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'equipment_number': 'NAME-1', 'equipment_model': 'LCI-400CR',
                  'position_number': position, 'container_number': 'BOX1', 'fault': fault,
                  'no_equipment_number': False},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(created.status_code, 200, created.text)
        before = self.upload(equipment_number='NAME-1', position_number=position, container_number='BOX1',
                             equipment_session=repair_id, repair_phase='before', photo_type='equipment', note=note)
        self.assertEqual(before.status_code, 200, before.text)
        after = self.upload(equipment_number='NAME-1', position_number=position, container_number='BOX1',
                            equipment_session=repair_id, repair_phase='after', photo_type='equipment', note=note,
                            fault_note=fault_note)
        self.assertEqual(after.status_code, 200, after.text)
        completed = self.http.post(
            f'/api/field/orders/{self.fixture.order}/repair-records',
            json={'id': repair_id, 'action': 'complete', 'work_content': work, 'result': result},
            headers={'X-Field-Token': self.csrf},
        )
        self.assertEqual(completed.status_code, 200, completed.text)
        return before.json['id'], after.json['id']

    def test_ledger_text_edit_updates_source_records_only(self):
        sentence = '检测故障。暂时没有可替换保险丝。需要购买保险丝后再替换。'
        repair_a = uuid.uuid4().hex
        repair_b = uuid.uuid4().hex
        photos_a = self._repair_with_photos(repair_a, '1B3-1', sentence, '旧备注', result='待更换', fault_note='屏幕故障说明')
        photos_b = self._repair_with_photos(repair_b, '1B3-1', '紧固接头', '另一条备注', result='已完成', fault='接头松动')
        with self.module.app.app_context():
            before_rows = {
                row['id']: dict(row) for row in self.module.db().execute(
                    '''select id, note, fault_note, position_number, container_number, equipment_number,
                              captured_at, watermark_at, relative_path, content_hash, photo_type
                       from field_photos order by id'''
                )
            }
            repair_before = dict(self.module.db().execute(
                '''select fault, work_content, result, position_number, container_number, equipment_number, completed_date
                   from field_repairs where id = ?''',
                (repair_a,),
            ).fetchone())
        page = self.http.get('/reports/field-repairs', query_string={'order_id': self.fixture.order})
        self.assertEqual(page.status_code, 200)
        body = page.get_data(as_text=True)
        self.assertIn('data-repair-edit', body)
        self.assertIn(sentence, body)
        self.fixture.login('Manager')
        manager_csrf = self.http.get('/api/field/session').json['csrf']
        page = self.http.get('/reports/field-repairs', query_string={'order_id': self.fixture.order})
        body = page.get_data(as_text=True)
        self.assertIn(sentence, body)
        match = re.search(r'<script type="application/json" id="repairEditors">(.*?)</script>', body)
        self.assertIsNotNone(match)
        editors = json.loads(match.group(1))
        form = next(item for item in editors.values() if sentence in {repair['work_content'] for repair in item['repairs']})
        self.assertEqual({repair['id'] for repair in form['repairs']}, {repair_a, repair_b})
        note_group = next(item for item in form['notes'] if item['note'] == '旧备注')
        self.assertCountEqual(note_group['photo_ids'], list(photos_a))
        too_long = self.http.post(
            '/api/field/repairs/text',
            json={'repairs': [{'id': repair_a, 'fault': '保险丝熔断', 'work_content': '超' * 2001, 'result': '待更换'}]},
            headers={'X-Field-Token': manager_csrf},
        )
        self.assertEqual(too_long.status_code, 422)
        with self.module.app.app_context():
            unchanged = self.module.db().execute(
                'select work_content from field_repairs where id = ?', (repair_a,),
            ).fetchone()
        self.assertEqual(unchanged['work_content'], sentence)
        edited = []
        for repair in form['repairs']:
            if repair['id'] == repair_a:
                edited.append({
                    'id': repair_a,
                    'fault': '保险丝已更换',
                    'fault_handling': (repair.get('fault_handling') or ''),
                    'work_content': '已购买保险丝并完成更换。',
                    'result': '已更换',
                    'position_number': 'SHOULD-NOT-STICK',
                    'container_number': 'SHOULD-NOT-STICK',
                })
            else:
                edited.append(repair)
        saved = self.http.post(
            '/api/field/repairs/text',
            json={
                'repairs': edited,
                'notes': [{'photo_ids': note_group['photo_ids'], 'note': '保险丝已更换。'}],
                'fault_notes': [{'photo_ids': [photos_a[1]], 'fault_note': '屏幕已恢复'}],
            },
            headers={'X-Field-Token': manager_csrf},
        )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertGreaterEqual(saved.json['changed'], 2)
        with self.module.app.app_context():
            repair = self.module.db().execute(
                '''select fault, work_content, result, position_number, container_number, equipment_number, completed_date
                   from field_repairs where id = ?''',
                (repair_a,),
            ).fetchone()
            other = self.module.db().execute(
                'select fault, work_content, result from field_repairs where id = ?', (repair_b,),
            ).fetchone()
            photos = {
                row['id']: dict(row) for row in self.module.db().execute(
                    '''select id, note, fault_note, position_number, container_number, equipment_number,
                              captured_at, watermark_at, relative_path, content_hash, photo_type
                       from field_photos'''
                )
            }
            logs = self.module.db().execute(
                '''select user_name, action, entity_type, entity_id, summary, created_at
                   from audit_logs where action = 'update' and entity_type in ('field_repair', 'field_photo')
                   order by id'''
            ).fetchall()
        self.assertEqual(repair['work_content'], '已购买保险丝并完成更换。')
        self.assertEqual(repair['fault'], '保险丝已更换')
        self.assertEqual(repair['result'], '已更换')
        self.assertEqual(repair['position_number'], repair_before['position_number'])
        self.assertEqual(repair['container_number'], repair_before['container_number'])
        self.assertEqual(repair['equipment_number'], repair_before['equipment_number'])
        self.assertEqual(str(repair['completed_date']), str(repair_before['completed_date']))
        self.assertEqual(other['work_content'], '紧固接头')
        self.assertEqual(other['fault'], '接头松动')
        self.assertEqual(other['result'], '已完成')
        for photo_id in photos_a:
            current = photos[photo_id]
            original = before_rows[photo_id]
            self.assertEqual(current['note'], '保险丝已更换。')
            for column in ('position_number', 'container_number', 'equipment_number', 'captured_at',
                           'watermark_at', 'relative_path', 'content_hash', 'photo_type'):
                self.assertEqual(current[column], original[column])
        self.assertEqual(photos[photos_a[1]]['fault_note'], '屏幕已恢复')
        self.assertEqual(photos[photos_a[0]]['fault_note'], before_rows[photos_a[0]]['fault_note'])
        for photo_id in photos_b:
            self.assertEqual(photos[photo_id]['note'], '另一条备注')
            self.assertEqual(photos[photo_id]['content_hash'], before_rows[photo_id]['content_hash'])
        self.assertTrue(logs)
        self.assertTrue(all(row['user_name'] == 'Manager' and row['created_at'] for row in logs))
        self.assertIn('field_repair', {row['entity_type'] for row in logs})
        self.assertIn(repair_a, {row['entity_id'] for row in logs})
        self.assertTrue(any('已购买保险丝并完成更换' in (row['summary'] or '') for row in logs))
        refreshed = self.http.get('/reports/field-repairs', query_string={'order_id': self.fixture.order})
        refreshed_body = refreshed.get_data(as_text=True)
        self.assertIn('已购买保险丝并完成更换。', refreshed_body)
        self.assertIn('保险丝已更换。', refreshed_body)
        self.assertIn('紧固接头', refreshed_body)
        self.assertNotIn(sentence, refreshed_body)
        self.assertNotIn('旧备注', refreshed_body)
        read_back = self.http.get(
            f'/api/field/repairs/order/{self.fixture.order}',
            query_string={'date': str(repair_before['completed_date'])},
        )
        self.assertEqual(read_back.status_code, 200, read_back.text)
        self.assertIn('保险丝已更换', read_back.json['text'])
        self.assertIn('已购买保险丝并完成更换。', read_back.json['text'])
        self.assertNotIn(sentence, read_back.json['text'])
        missing = self.http.post('/api/field/repairs/text', json={'repairs': [{
            'id': repair_a, 'fault': '保险丝已更换', 'work_content': '已购买保险丝并完成更换。', 'result': '已更换',
        }]}, headers={'X-Field-Token': 'not-the-token'})
        self.assertEqual(missing.status_code, 403)
        with self.module.app.app_context():
            viewer = self.module.db().execute(
                '''insert into users (name,email,password_hash,role,is_active,created_at)
                   values (?,?,?,?,?,?)''',
                ('Viewer', 'viewer@test.invalid', 'unused', 'external_manager', 1, self.module.now()),
            ).lastrowid
            self.module.db().commit()
        self.fixture.people['Viewer'] = viewer
        self.fixture.login('Viewer')
        viewer_page = self.http.get('/reports/field-repairs', query_string={'order_id': self.fixture.order})
        self.assertEqual(viewer_page.status_code, 200)
        self.assertNotIn('data-repair-edit', viewer_page.get_data(as_text=True))
        viewer_csrf = self.http.get('/api/field/session').json['csrf']
        denied = self.http.post(
            '/api/field/repairs/text',
            json={'repairs': [{'id': repair_a, 'fault': '不该写上', 'work_content': '不该写上', 'result': '不该写上'}]},
            headers={'X-Field-Token': viewer_csrf},
        )
        self.assertEqual(denied.status_code, 403)
        with self.module.app.app_context():
            untouched = self.module.db().execute(
                'select fault, work_content, result from field_repairs where id = ?', (repair_a,),
            ).fetchone()
        self.assertEqual(untouched['work_content'], '已购买保险丝并完成更换。')

    def test_public_shell_has_no_employee_data_and_manifest_exists(self):
        with self.http.session_transaction() as session:
            session.clear()
        response = self.http.get('/field/')
        self.assertEqual(response.status_code,200)
        self.assertNotIn('Submitter',response.text)
        self.assertNotIn('SO-DELEGATE',response.text)
        self.assertEqual(self.http.get('/field/manifest.webmanifest').json['scope'],'/field/')
        with self.http.get('/field/sw.js') as response:
            self.assertEqual(response.status_code,200)

    def test_field_shell_uses_selected_language_and_caches_translations(self):
        with self.http.session_transaction() as session:
            session['language'] = 'es'
        response = self.http.get('/field/')
        self.assertEqual(response.status_code, 200)
        self.assertIn('<html lang="es">', response.text)
        self.assertIn('name="language"', response.text)
        self.assertIn('/static/field-i18n.js', response.text)
        self.assertIn('/static/field-work.js?v=', response.text)
        self.assertIn('/static/field-work.css?v=', response.text)
        self.assertIn('id="openCamera"', response.text)
        self.assertNotIn('id="confirmDevice"', response.text)
        self.assertNotIn('id="photoPreview"', response.text)
        translations = (fixture.ROOT / 'static' / 'field-i18n.js').read_text(encoding='utf-8')
        worker = (fixture.ROOT / 'static' / 'field-sw.js').read_text(encoding='utf-8')
        self.assertIn("'现场工作':'Trabajo de campo'", translations)
        self.assertIn('window.fieldTranslate', translations)
        self.assertIn('/static/field-i18n.js', worker)
        self.assertIn('cache.put(url.pathname, response.clone())', worker)
        self.assertIn('self.skipWaiting()', worker)
        field_script = (fixture.ROOT / 'static' / 'field-work.js').read_text(encoding='utf-8')
        self.assertIn("fieldText(' 照片仍保存到 ')", field_script)
        self.assertIn('id="ledgerOrder" name="order_id"', response.text)
        self.assertIn("new Option(fieldText('全部工单'), '')", field_script)

    def test_system_photo_picker_uses_a_direct_native_input_click(self):
        script = (fixture.ROOT / 'static' / 'field-work.js').read_text(encoding='utf-8')
        page = (fixture.ROOT / 'templates' / 'field_work.html').read_text(encoding='utf-8')
        self.assertIn('class="native-photo-picker button"', page)
        self.assertIn('id="photoFile" type="file" accept="image/*,.heic,.heif,.avif" multiple', page)
        self.assertNotIn('id="photoFile" type="file" accept="image/*" capture="environment"', page)
        photo_file = page.split('id="photoFile"', 1)[1].split('>', 1)[0]
        self.assertNotIn('capture=', photo_file)
        self.assertNotIn('id="photoFile" type="file" accept="image/*" hidden', page)
        self.assertIn("$('photoFile').addEventListener('click', event =>", script)
        self.assertNotIn("$('photoFile').click()", script)
        self.assertLess(script.index("$('photoFile').addEventListener('change'"), script.index("await makeContext('file', selection)"))
        self.assertIn("Array.from($('photoFile').files || [])", script)
        self.assertIn('for (const file of files)', script)
        self.assertNotIn('id="scanNameplate"', page)
        self.assertIn('id="recognizeDevice" class="ocr-button"', page)
        self.assertIn('id="recognitionDialog"', page)
        self.assertIn('id="recognizedNumber" class="recognized-number"', page)
        self.assertIn('id="ocrGuide" class="ocr-guide"', page)
        self.assertIn('cropWidth = Math.round(video.videoWidth * .82)', script)
        self.assertIn("document.body.classList.toggle('recognition-mode', recognitionOnly)", script)
        field_css = (fixture.ROOT / 'static' / 'field-work.css').read_text(encoding='utf-8')
        self.assertIn('.recognition-mode .camera-actions', field_css)
        self.assertIn('width:100vw!important', field_css)
        self.assertIn('.camera-active .camera-actions{position:fixed', field_css)
        self.assertIn("window.scrollTo({left:0", script)
        self.assertNotIn('.camera-active #deviceSession:not([hidden])', field_css)
        self.assertIn("$('confirmRecognizedNumber').addEventListener", script)
        self.assertNotIn('ocrTimer = setInterval(() => recognizeDevice(true), 2200)', script)
        self.assertIn('从相册选择', page)
        self.assertIn("batch?.type !== 'equipment'", script)
        self.assertIn('clearTimeout(ocrStartTimer)', script)
        self.assertIn("navigator.share({files:[file]", script)
        self.assertIn('保存到手机相册', script)
        self.assertIn('正在处理第 ${processingDone + 1}/${processingTotal} 张', script)
        self.assertIn("$('completeBatch').hidden = batchCount === 0 && !processingFiles", script)

    def test_watermark_omits_blank_optional_equipment_fields(self):
        script = (fixture.ROOT / 'static' / 'field-watermark.js').read_text(encoding='utf-8')
        self.assertIn("String(context.position_number || '').trim()", script)
        self.assertIn("String(context.container_number || '').trim()", script)

    def test_original_watermark_option_skips_system_overlay(self):
        script = (fixture.ROOT / 'static' / 'field-work.js').read_text(encoding='utf-8')
        self.assertIn("context.watermark_source !== 'original'", script)
        self.assertIn("watermarkSource:'original'", script)
        self.assertIn("if (!skipsLocation) {", script)
        self.assertIn("location_verified:!skipsLocation", script)
        self.assertIn("if (selection.watermarkSource === 'original') await keepOriginalFile(file,context)", script)
        self.assertIn("data.append('photo',photo.blob,photo.original_filename || photo.client_id+'.jpg')", script)
        self.assertIn("thumb.replaceWith(fallback)", script)
        backend = (fixture.ROOT / 'field_work.py').read_text(encoding='utf-8')
        self.assertIn("'HEIF', 'HEIC', 'AVIF'", backend)

    def test_repair_devices_filter_by_report_date(self):
        # 默认时区 Pacific/Kiritimati(+14) 与 UTC 相差一天：两张照片落在不同 capture_date
        self.assertEqual(self.upload(position_number='POS-A', note='one', photo_type='equipment').status_code, 200)
        self.assertEqual(self.upload(position_number='POS-B', note='two', photo_type='equipment',
                                     timezone_name='UTC').status_code, 200)
        with self.module.app.app_context():
            day = self.module.db().execute(
                'select capture_date from field_photos order by id limit 1').fetchone()['capture_date']
        everything = self.http.get(f'/api/field/repairs/order/{self.fixture.order}').json
        self.assertEqual(everything['count'], 2)
        same_day = self.http.get(f'/api/field/repairs/order/{self.fixture.order}',
                                 query_string={'date': day}).json
        self.assertEqual(same_day['count'], 1)
        self.assertIn('①位置号： POS-A', same_day['text'])
        self.assertNotIn('POS-B', same_day['text'])
        bad_format = self.http.get(f'/api/field/repairs/order/{self.fixture.order}',
                                   query_string={'date': '09/11/2026'})
        self.assertEqual(bad_format.status_code, 400)

    def test_service_description_read_button_contract(self):
        source = (fixture.ROOT / 'templates' / 'service_report_form.html').read_text(encoding='utf-8')
        # 全表单只有一个「读取」按钮，位于现场服务描述的 label 内（旁边），员工行不再有
        self.assertEqual(source.count('data-read-repair'), 1)
        label = source.split('现场服务描述', 1)[1].split('</label>', 1)[0]
        self.assertIn('data-read-repair', label)
        self.assertIn('data-work-desc', label)
        worker_template = source.split('<template', 1)[1].split('</template>', 1)[0]
        self.assertNotIn('data-read-repair', worker_template)
        # 员工行不再有「工作内容」输入（维修清单统一写入现场服务描述）
        self.assertNotIn('worker_work_description', source)
        # 按钮文案与紧凑样式；切换人员自动带出员工主数据出发地
        self.assertIn('自动读取工作日志', source)
        self.assertIn('read-repair-btn', source)
        self.assertIn('employeeOriginAddresses', source)
        # JS 按报告日期读取当天维修清单
        script = (fixture.ROOT / 'static' / 'service-report-repair-read.js').read_text(encoding='utf-8')
        self.assertIn('input[name="report_date"]', script)
        self.assertIn('?date=', script)


class RepairWorkTextTest(unittest.TestCase):
    """结案一次录入：整句优先、历史数据回退，纯函数不依赖数据库。"""

    @staticmethod
    def _row(**overrides):
        row = dict(position_number='POS-A', equipment_number='BESB-1',
                   fault='轴承异响', work_content='更换轴承', fault_handling='')
        row.update(overrides)
        return row

    def test_closeout_sentence_is_printed_verbatim(self):
        text = field_work.repair_work_text([self._row(
            fault_handling='机组异响报警，检查发现轴承磨损，已更换轴承并复测正常')])
        self.assertIn('①位置号： POS-A', text)
        self.assertIn('机组编号：BESB-1', text)
        self.assertIn('故障现象及处理：机组异响报警，检查发现轴承磨损，已更换轴承并复测正常', text)
        # 整句已含现象与处理，不再重复拼维修前故障和工作内容
        self.assertNotIn('轴承异响；更换轴承', text)

    def test_historical_rows_still_join_fault_and_work_content(self):
        text = field_work.repair_work_text([self._row()])
        self.assertIn('故障现象及处理：轴承异响；更换轴承', text)

    def test_blank_handling_falls_back_to_history(self):
        text = field_work.repair_work_text([self._row(fault_handling='   ')])
        self.assertIn('故障现象及处理：轴承异响；更换轴承', text)

    def test_handling_whitespace_is_normalized(self):
        text = field_work.repair_work_text([self._row(fault_handling='  已  更换  轴承  ')])
        self.assertIn('故障现象及处理：已 更换 轴承', text)

    def test_closeout_form_and_contract(self):
        html = (fixture.ROOT / 'templates' / 'field_work.html').read_text(encoding='utf-8')
        self.assertIn('故障现象及处理（结案时一次填写，日报自动读取）', html)
        self.assertIn('id="repairWork"', html)
        script = (fixture.ROOT / 'static' / 'field-work.js').read_text(encoding='utf-8')
        self.assertIn("fault_handling:handling", script)
        self.assertIn("action:'complete', fault_handling:handling", script)
        backend = (fixture.ROOT / 'field_work.py').read_text(encoding='utf-8')
        self.assertIn('FAULT_HANDLING_TEXT_LIMIT = 4000', backend)
        migration = fixture.ROOT / 'migrations' / 'postgresql' / '0329-field-repair-fault-handling.sql'
        self.assertIn('fault_handling', migration.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
