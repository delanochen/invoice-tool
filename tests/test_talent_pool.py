"""Talent pool CRUD, tags, filters, import, outreach, and SMS readiness."""

import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import tests_pg
from invoice_tool.talent_pool.import_parser import parse_upload
from invoice_tool.talent_pool.normalize import computed_age, normalize_phone
from invoice_tool.talent_pool.sms import SmsProvider, TwilioSmsProvider, load_sms_provider


ROOT = Path(__file__).resolve().parents[1]


SYNTHETIC_CANDIDATES = [
    {
        "id": "cand-synth-1",
        "full_name": "Alex Rivera",
        "phones": [{"normalized": "7135550101", "number": "(713) 555-0101", "sources": ["resume"]}],
        "emails": [{"address": "alex.rivera@example.com", "source": "resume"}],
        "location": "Houston, TX 77015",
        "applied_position": "Electrical Field Technician",
        "summary": "Bilingual English/Spanish electrician with OSHA 10.",
        "licenses_certifications": ["OSHA 10", "TDLR Journeyman"],
        "skills": ["wiring", "bilingual"],
        "linkedin": "https://www.linkedin.com/in/alex-rivera-example",
        "source": {"channel": "Nextdoor", "mailbox": "jobs@example.com"},
        "work_experience": [{"company": "Example Electric", "title": "Helper", "dates": "2022-2024", "details": "residential", "location": "Houston"}],
        "education": [],
    }
]

SYNTHETIC_FIELD_WORKERS = {
    "title": "synthetic field workers",
    "records": [
        {
            "id": "fw-synth-1",
            "name": "Jamie Chen",
            "phone": ["8325550199"],
            "email": ["jamie.chen@example.com"],
            "location": "Houston, TX",
            "languages": ["English", "Spanish"],
            "certifications": ["OSHA 30"],
            "trade_skills": ["commissioning technician"],
            "social_profiles": [{"platform": "LinkedIn", "handle": "jamie-chen", "url": "https://www.linkedin.com/in/jamie-chen-example"}],
            "source": "LinkedIn 每日加好友",
            "status": "已联系：dm，sent（2026-12-23）",
            "category": "direct_contact",
            "notes": "Willing to travel.",
        }
    ],
}


class TalentPoolParserTest(unittest.TestCase):
    def test_candidates_json_maps_core_fields_and_bilingual_tag(self):
        records = parse_upload(json.dumps(SYNTHETIC_CANDIDATES).encode("utf-8"), "candidates.json")
        self.assertEqual(len(records), 1)
        person = records[0]
        self.assertEqual(person["full_name"], "Alex Rivera")
        self.assertEqual(person["email"], "alex.rivera@example.com")
        self.assertEqual(normalize_phone(person["phone"]), "7135550101")
        self.assertEqual(person["source_channel"], "Nextdoor")
        self.assertTrue(person["bilingual"])
        self.assertIn("双语", person["tags"])
        self.assertIn("OSHA", person["tags"])
        self.assertEqual(person["city"], "Houston")

    def test_field_workers_json_maps_languages_and_source(self):
        records = parse_upload(json.dumps(SYNTHETIC_FIELD_WORKERS).encode("utf-8"), "field_workers.json")
        self.assertEqual(records[0]["full_name"], "Jamie Chen")
        self.assertEqual(records[0]["source_channel"], "LinkedIn")
        self.assertEqual(records[0]["status"], "contacted")
        self.assertEqual(records[0]["languages"], ["English", "Spanish"])
        morgan = parse_upload(
            json.dumps([{
                "full_name": "Morgan Blake",
                "summary": "Seeking helper role, English only.",
                "emails": [{"address": "morgan.blake@example.com"}],
            }]).encode("utf-8"),
            "candidates.json",
        )[0]
        self.assertEqual(morgan["languages"], ["English"])
        self.assertFalse(morgan["bilingual"])
        self.assertIn("可出差", records[0]["tags"])

    def test_csv_import_maps_standard_headers(self):
        csv_text = "name,phone,email,location,languages,age\nPat Lee,7135550111,pat.lee@example.com,Katy TX,English,29\n"
        records = parse_upload(csv_text.encode("utf-8"), "people.csv")
        self.assertEqual(records[0]["full_name"], "Pat Lee")
        self.assertEqual(records[0]["age"], 29)

    def test_age_from_birth_year(self):
        self.assertEqual(computed_age(2000, None), __import__("datetime").date.today().year - 2000)
        self.assertEqual(computed_age(None, 41), 41)
        self.assertIsNone(computed_age(None, None))


class TalentPoolSmsTest(unittest.TestCase):
    def test_unconfigured_provider_explains_twilio_hook(self):
        provider = load_sms_provider({})
        self.assertFalse(provider.configured())
        self.assertIn("TWILIO_ACCOUNT_SID", provider.configuration_help())
        with self.assertRaises(Exception):
            provider.send("7135550101", "hello")

    def test_twilio_provider_reads_env(self):
        provider = load_sms_provider(
            {
                "TALENT_SMS_PROVIDER": "twilio",
                "TWILIO_ACCOUNT_SID": "ACxxxxxxxx",
                "TWILIO_AUTH_TOKEN": "token",
                "TWILIO_FROM_NUMBER": "+17135550100",
            }
        )
        self.assertIsInstance(provider, TwilioSmsProvider)
        self.assertTrue(provider.configured())


class TalentPoolAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tests_pg.activate()
        tests_pg.ensure_schema()
        import app as app_module

        cls.module = app_module
        cls.module.app.config.update(TESTING=True, SECRET_KEY="test-secret")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.module.TALENT_POOL_DIR = os.path.join(self.temp.name, "talent-pool")
        os.makedirs(self.module.TALENT_POOL_DIR, exist_ok=True)
        self.module._talent_pool_service.storage_dir = self.module.TALENT_POOL_DIR
        self.module._talent_pool_service.outreach_delay_seconds = 0
        self.module._talent_pool_service.sms_provider = SmsProvider()
        with self.module.app.app_context():
            connection = self.module.db()
            connection.execute("delete from talent_outreach_logs")
            connection.execute("delete from talent_outreach_campaigns")
            connection.execute("delete from talent_person_tags")
            connection.execute("delete from talent_people")
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Talent Admin', 'talent-admin@example.com', 'unused', 'admin', '2026-12-27T12:00:00')
                """
            )
            self.admin_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Talent Employee', 'talent-employee@example.com', 'unused', 'employee', '2026-12-27T12:00:00')
                """
            )
            self.employee_id = cursor.lastrowid
            connection.commit()
        self.client = self.module.app.test_client()
        self.login(self.admin_id)
        self.sent = []

        def fake_send(to, subject, html, attachments=None):
            self.sent.append({"to": to, "subject": subject, "html": html})

        self.send_patch = patch.object(self.module._talent_pool_service, "send_email", side_effect=fake_send)
        self.send_patch.start()

    def tearDown(self):
        self.send_patch.stop()
        self.temp.cleanup()

    def login(self, user_id):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id

    def create_person(self, **overrides):
        payload = {
            "full_name": "Alex Rivera",
            "phone": "713-555-0101",
            "email": "alex.rivera@example.com",
            "location": "Houston, TX 77015",
            "city": "Houston",
            "source_channel": "Nextdoor",
            "role_category": "electrical_technician",
            "status": "new",
            "languages": "English, Spanish",
            "bilingual": "1",
            "birth_year": "1998",
            "licenses": "OSHA 10",
            "experience_summary": "Field wiring",
            "notes": "Available immediately",
        }
        payload.update(overrides)
        return self.client.post("/talent-pool/new", data=payload, follow_redirects=True)

    def test_nav_list_create_duplicate_and_employee_forbidden(self):
        page = self.client.get("/talent-pool")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("人才储备库", html)
        self.assertIn("批量发邮件", html)
        self.assertIn("批量发短信", html)
        created = self.create_person()
        self.assertEqual(created.status_code, 200)
        self.assertIn("Alex Rivera", created.get_data(as_text=True))
        duplicate = self.create_person(full_name="Alex Copy")
        self.assertEqual(duplicate.status_code, 400)
        self.assertIn("已存在相同邮箱或电话", duplicate.get_data(as_text=True))
        self.login(self.employee_id)
        denied = self.client.get("/talent-pool")
        self.assertEqual(denied.status_code, 403)

    def test_filter_by_tag_language_and_age_range(self):
        self.create_person()
        self.create_person(
            full_name="Older Worker",
            phone="713-555-0102",
            email="older.worker@example.com",
            languages="English",
            bilingual="",
            birth_year="1970",
        )
        with self.module.app.app_context():
            tags = {row["name"]: row["id"] for row in self.module._talent_pool_service.list_tags()}
            people = self.module._talent_pool_service.list_people({})
            alex = next(person for person in people if person["full_name"] == "Alex Rivera")
            self.module._talent_pool_service.apply_tags([alex["id"]], [tags["双语"]])
        tagged = self.client.get(f"/talent-pool?tag_id={tags['双语']}")
        html = tagged.get_data(as_text=True)
        self.assertIn("Alex Rivera", html)
        self.assertNotIn("Older Worker", html)
        aged = self.client.get("/talent-pool?min_age=18&max_age=35")
        aged_html = aged.get_data(as_text=True)
        self.assertIn("Alex Rivera", aged_html)
        self.assertNotIn("Older Worker", aged_html)
        spanish = self.client.get("/talent-pool?language=Spanish")
        self.assertIn("Alex Rivera", spanish.get_data(as_text=True))
        self.assertNotIn("Older Worker", spanish.get_data(as_text=True))

    def test_import_json_dedup_and_csv(self):
        response = self.client.post(
            "/talent-pool/import",
            data={"import_file": (io.BytesIO(json.dumps(SYNTHETIC_CANDIDATES).encode("utf-8")), "candidates.json")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("Alex Rivera", response.get_data(as_text=True))
        again = self.client.post(
            "/talent-pool/import",
            data={"import_file": (io.BytesIO(json.dumps(SYNTHETIC_CANDIDATES).encode("utf-8")), "candidates.json")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(again.status_code, 200)
        csv_bytes = "name,email,phone\nPat Lee,pat.lee@example.com,7135550111\n".encode("utf-8")
        csv_resp = self.client.post(
            "/talent-pool/import",
            data={"import_file": (io.BytesIO(csv_bytes), "people.csv")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("Pat Lee", csv_resp.get_data(as_text=True))
        with self.module.app.app_context():
            people = self.module._talent_pool_service.list_people({})
            names = [person["full_name"] for person in people]
            self.assertEqual(names.count("Alex Rivera"), 1)
            self.assertIn("Pat Lee", names)

    def test_bulk_email_skips_missing_address_and_logs_history(self):
        self.create_person()
        self.create_person(
            full_name="No Email",
            phone="713-555-0199",
            email="",
        )
        listing = self.client.get("/talent-pool")
        self.assertIn("No Email", listing.get_data(as_text=True))
        with self.module.app.app_context():
            people = self.module._talent_pool_service.list_people({})
            ids = [str(person["id"]) for person in people]
        preview = self.client.post(
            "/talent-pool/outreach/preview",
            json={"channel": "email", "person_ids": ids},
        )
        payload = preview.get_json()
        self.assertEqual(payload["sendable"], 1)
        self.assertEqual(payload["skipped"], 1)
        sent = self.client.post(
            "/talent-pool/outreach/send",
            data={
                "channel": "email",
                "subject": "Hello {{name}}",
                "body": "Hi {{name}}, we received your application.",
                "person_ids": ids,
            },
            follow_redirects=True,
        )
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["to"], "alex.rivera@example.com")
        self.assertIn("Alex Rivera", self.sent[0]["subject"])
        history = self.client.get("/talent-pool/outreach")
        self.assertIn("Hello", history.get_data(as_text=True))
        detail = self.client.get(f"/talent-pool/{ids[0]}")
        # either person may be first; open Alex specifically
        with self.module.app.app_context():
            alex = next(p for p in self.module._talent_pool_service.list_people({}) if p["full_name"] == "Alex Rivera")
        detail = self.client.get(f"/talent-pool/{alex['id']}")
        self.assertIn("alex.rivera@example.com", detail.get_data(as_text=True))
        self.assertIn("sent", detail.get_data(as_text=True))

    def test_bulk_sms_without_provider_is_blocked_and_logged_ui(self):
        self.create_person()
        page = self.client.get("/talent-pool")
        self.assertIn("TWILIO_ACCOUNT_SID", page.get_data(as_text=True))
        with self.module.app.app_context():
            person_id = self.module._talent_pool_service.list_people({})[0]["id"]
        preview = self.client.post(
            "/talent-pool/outreach/preview",
            json={"channel": "sms", "person_ids": [person_id]},
        )
        self.assertFalse(preview.get_json()["sms_configured"])
        blocked = self.client.post(
            "/talent-pool/outreach/send",
            data={"channel": "sms", "body": "Hello", "person_ids": [str(person_id)]},
            follow_redirects=True,
        )
        self.assertIn("尚未配置短信服务", blocked.get_data(as_text=True))

    def test_resume_upload_download_archive_and_tag_rename(self):
        created = self.create_person()
        with self.module.app.app_context():
            person = self.module._talent_pool_service.list_people({})[0]
        upload = self.client.post(
            f"/talent-pool/{person['id']}/edit",
            data={
                "full_name": person["full_name"],
                "phone": person["phone"],
                "email": person["email"],
                "role_category": "electrical_technician",
                "status": "in_pool",
                "resume": (io.BytesIO(b"%PDF-1.4 synthetic"), "resume.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(upload.status_code, 200)
        download = self.client.get(f"/talent-pool/{person['id']}/resume")
        self.assertEqual(download.status_code, 200)
        self.assertIn("resume.pdf", download.headers.get("Content-Disposition", ""))
        tags_page = self.client.post(
            "/talent-pool/tags",
            data={"action": "create", "name": "夜班", "color": "#1d4ed8"},
            follow_redirects=True,
        )
        self.assertIn("夜班", tags_page.get_data(as_text=True))
        archived = self.client.post(f"/talent-pool/{person['id']}/archive", follow_redirects=True)
        self.assertEqual(archived.status_code, 200)
        listing = self.client.get("/talent-pool")
        self.assertNotIn("Alex Rivera", listing.get_data(as_text=True))

    def test_repo_does_not_contain_real_hiring_files(self):
        tracked = os.popen("git ls-files").read().splitlines()
        forbidden = [path for path in tracked if path.endswith(("candidates.json", "field_workers.json"))]
        self.assertEqual(forbidden, [])


class TalentPoolMigrationTest(unittest.TestCase):
    def test_migration_is_run_by_production_deploy(self):
        deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0340.py", deploy)
        migration = (ROOT / "migrations/postgresql/0340-talent-pool.sql").read_text(encoding="utf-8")
        for table in (
            "talent_people",
            "talent_tags",
            "talent_person_tags",
            "talent_outreach_campaigns",
            "talent_outreach_logs",
        ):
            self.assertIn(table, migration)
        self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE", migration)
