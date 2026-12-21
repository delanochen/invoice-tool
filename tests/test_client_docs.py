"""客户往来文档 folders, uploads, search, move, and contract-attachment backfill."""
import io
import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import tests_pg
from invoice_tool.client_docs.access import user_can_access_client_docs
from invoice_tool.client_docs.services import (
    classify_contract_filename,
    client_folder_name,
)


ROOT = Path(__file__).resolve().parents[1]


def _apply_migration():
    tests_pg.activate()
    sql = (ROOT / "migrations/postgresql/0335-client-docs.sql").read_text(encoding="utf-8")
    conn = tests_pg.connection()
    try:
        conn.execute(sql)
        conn.execute(sql)
    finally:
        conn.close()


def _runtime_role_url(role="invoice_app"):
    parsed = urlparse(tests_pg.database_url())
    host = parsed.hostname or "127.0.0.1"
    port = f":{parsed.port}" if parsed.port else ""
    netloc = f"{role}@{host}{port}"
    return urlunparse(parsed._replace(netloc=netloc))


class ClientDocsAccessTest(unittest.TestCase):
    def test_noby_and_ethan_identities_are_allowed(self):
        allowed = [
            {"name": "陈永明", "english_name": "", "email": "other@example.com"},
            {"name": "Noby Chen", "english_name": "", "email": "x@example.com"},
            {"name": "Owner", "english_name": "Noby", "email": "x@example.com"},
            {"name": "Staff", "english_name": "", "email": "NobyChen@PrasinosPower.com"},
            {"name": "陈亦珹", "english_name": "", "email": "ethan-docs@example.com"},
            {"name": "陈永", "english_name": "", "email": "y@example.com"},
            {"name": "Yong Chen", "english_name": "", "email": "y@example.com"},
            {"name": "Ethan", "english_name": "", "email": "y@example.com"},
        ]
        for user in allowed:
            self.assertTrue(user_can_access_client_docs(user), user)

    def test_other_users_are_denied(self):
        denied = [
            None,
            {"name": "Admin", "english_name": "", "email": "admin-docs@example.com"},
            {"name": "Manager", "english_name": "", "email": "manager-docs@example.com"},
            {"name": "Employee", "english_name": "Ethan Chenx", "email": "e@example.com"},
            {"name": "陈永明助手", "english_name": "", "email": "aide@example.com"},
            {"name": "Finance", "english_name": "Noby Chen Assistant", "email": "f@example.com"},
        ]
        for user in denied:
            self.assertFalse(user_can_access_client_docs(user), user)


class ClientDocsHelpersTest(unittest.TestCase):
    def test_folder_name_uses_customer_code_and_short_name(self):
        self.assertEqual(
            client_folder_name(
                {"client_number": "00004", "short_name": "HiTHIUM", "name": "HiTHIUM Ltd"}
            ),
            "00004 HiTHIUM",
        )

    def test_sop_manual_maps_to_site_folder_before_vendor_keyword(self):
        self.assertEqual(
            classify_contract_filename(
                "SOP_202_Hithium_Vendor_Manual_v1.2_Signed_Prasinos_Power.pdf"
            ),
            "sop",
        )
        self.assertEqual(classify_contract_filename("CT26004_Service_Agreement.pdf"), "agreements")
        self.assertEqual(classify_contract_filename("Sungrow_Quotation_2026.pdf"), "quotes")


class ClientDocsAppTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tests_pg.activate()
        tests_pg.ensure_schema()
        _apply_migration()
        import app as app_module

        cls.module = app_module
        cls.module.app.config.update(TESTING=True, SECRET_KEY="test-secret")

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.module.CLIENT_DOCS_DIR = os.path.join(self.temp.name, "client-docs")
        self.module.CONTRACT_ATTACHMENTS_DIR = os.path.join(self.temp.name, "contract-attachments")
        os.makedirs(self.module.CLIENT_DOCS_DIR, exist_ok=True)
        os.makedirs(self.module.CONTRACT_ATTACHMENTS_DIR, exist_ok=True)
        self.module._client_docs_service.storage_dir = self.module.CLIENT_DOCS_DIR
        self.module._client_docs_service.contract_attachments_dir = (
            self.module.CONTRACT_ATTACHMENTS_DIR
        )
        with self.module.app.app_context():
            connection = self.module.db()
            connection.execute("delete from client_doc_files")
            connection.execute("delete from client_doc_folders")
            connection.execute("delete from contract_attachments")
            connection.execute("delete from contracts")
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, english_name, created_at)
                values ('陈永明', 'nobychen@prasinospower.com', 'unused', 'admin', 'Noby Chen', '2026-12-21T12:00:00')
                """
            )
            self.admin_id = cursor.lastrowid
            self.noby_id = self.admin_id
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, english_name, created_at)
                values ('陈亦珹', 'ethan-docs@example.com', 'unused', 'manager', 'Yong Chen', '2026-12-21T12:00:00')
                """
            )
            self.ethan_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Employee', 'employee-docs@example.com', 'unused', 'employee', '2026-12-21T12:00:00')
                """
            )
            self.employee_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Other Admin', 'other-admin-docs@example.com', 'unused', 'admin', '2026-12-21T12:00:00')
                """
            )
            self.other_admin_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Manager', 'manager-docs@example.com', 'unused', 'manager', '2026-12-21T12:00:00')
                """
            )
            self.manager_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into clients (client_number, name, short_name, created_at)
                values ('00004', 'HiTHIUM Energy', 'HiTHIUM', '2026-12-21T12:00:00')
                """
            )
            self.client_id = cursor.lastrowid
            connection.commit()
        self.client = self.module.app.test_client()
        self.login(self.admin_id)

    def tearDown(self):
        self.temp.cleanup()

    def login(self, user_id):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id

    def test_nav_and_empty_page(self):
        response = self.client.get("/client-docs")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        self.assertIn("客户往来文档", html)
        self.assertIn("创建潜在客户文件夹", html)
        home = self.client.get("/service-orders")
        self.assertEqual(home.status_code, 200)
        self.assertIn("客户往来文档", home.get_data(as_text=True))

    def test_create_linked_and_prospect_folders_upload_move_search_delete(self):
        created = self.client.post(
            "/client-docs/folders",
            data={"kind": "client", "client_id": str(self.client_id)},
            follow_redirects=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertIn("00004 HiTHIUM", created.get_data(as_text=True))
        prospect = self.client.post(
            "/client-docs/folders",
            data={"kind": "prospect", "name": "Motivair"},
            follow_redirects=True,
        )
        self.assertIn("Motivair", prospect.get_data(as_text=True))
        with self.module.app.app_context():
            folder = self.module.db().execute(
                "select * from client_doc_folders where name = ?",
                ("00004 HiTHIUM",),
            ).fetchone()
        uploaded = self.client.post(
            "/client-docs/upload",
            data={
                "folder_id": str(folder["id"]),
                "attachments": (io.BytesIO(b"%PDF-1.4 test"), "kickoff.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("kickoff.pdf", uploaded.get_data(as_text=True))
        preset = self.client.post(
            "/client-docs/folders",
            data={
                "kind": "subfolder",
                "folder_id": str(folder["id"]),
                "preset_key": "agreements",
            },
            follow_redirects=True,
        )
        self.assertIn("协议合同", preset.get_data(as_text=True))
        with self.module.app.app_context():
            file_row = self.module.db().execute(
                "select * from client_doc_files where original_filename = ?",
                ("kickoff.pdf",),
            ).fetchone()
            child = self.module.db().execute(
                "select * from client_doc_folders where parent_id = ? and preset_key = ?",
                (folder["id"], "agreements"),
            ).fetchone()
        moved = self.client.post(
            f"/client-docs/files/{file_row['id']}/move",
            data={"target_folder_id": str(child["id"])},
            follow_redirects=True,
        )
        moved_html = moved.get_data(as_text=True)
        self.assertIn("kickoff.pdf", moved_html)
        self.assertIn("协议合同", moved_html)
        with self.module.app.app_context():
            moved_row = self.module.db().execute(
                "select folder_id from client_doc_files where id = ?",
                (file_row["id"],),
            ).fetchone()
        self.assertEqual(moved_row["folder_id"], child["id"])
        search = self.client.get("/client-docs?q=kickoff")
        self.assertIn("kickoff.pdf", search.get_data(as_text=True))
        preview = self.client.get(f"/client-docs/files/{file_row['id']}/preview")
        self.assertEqual(preview.status_code, 200)
        download = self.client.get(f"/client-docs/files/{file_row['id']}/download")
        self.assertEqual(download.status_code, 200)
        deleted = self.client.post(
            f"/client-docs/files/{file_row['id']}/delete",
            follow_redirects=True,
        )
        self.assertEqual(deleted.status_code, 200)
        with self.module.app.app_context():
            remaining = self.module.db().execute(
                "select id from client_doc_files where id = ?",
                (file_row["id"],),
            ).fetchone()
        self.assertIsNone(remaining)

    def _assert_denied_everywhere(self, user_id):
        self.login(user_id)
        home = self.client.get("/service-orders")
        self.assertEqual(home.status_code, 200)
        self.assertNotIn("客户往来文档", home.get_data(as_text=True))
        for path in (
            "/client-docs",
            "/client-docs?q=kickoff",
            "/client-docs/files/1/preview",
            "/client-docs/files/1/download",
        ):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 403, path)
        denied = self.client.post(
            "/client-docs/folders",
            data={"kind": "prospect", "name": "Sungrow"},
        )
        self.assertEqual(denied.status_code, 403)
        upload = self.client.post(
            "/client-docs/upload",
            data={"folder_id": "1", "attachments": (io.BytesIO(b"%PDF"), "x.pdf")},
            content_type="multipart/form-data",
        )
        self.assertEqual(upload.status_code, 403)

    def test_employee_cannot_see_or_access_client_docs(self):
        self._assert_denied_everywhere(self.employee_id)

    def test_manager_cannot_see_or_access_client_docs(self):
        self._assert_denied_everywhere(self.manager_id)

    def test_other_admin_cannot_see_or_access_client_docs(self):
        self._assert_denied_everywhere(self.other_admin_id)

    def test_ethan_can_see_upload_and_download(self):
        self.login(self.ethan_id)
        home = self.client.get("/service-orders")
        self.assertEqual(home.status_code, 200)
        self.assertIn("客户往来文档", home.get_data(as_text=True))
        page = self.client.get("/client-docs")
        self.assertEqual(page.status_code, 200)
        created = self.client.post(
            "/client-docs/folders",
            data={"kind": "prospect", "name": "EthanFolder"},
            follow_redirects=True,
        )
        self.assertEqual(created.status_code, 200)
        self.assertIn("EthanFolder", created.get_data(as_text=True))
        with self.module.app.app_context():
            folder = self.module.db().execute(
                "select * from client_doc_folders where name = ?",
                ("EthanFolder",),
            ).fetchone()
        uploaded = self.client.post(
            "/client-docs/upload",
            data={
                "folder_id": str(folder["id"]),
                "attachments": (io.BytesIO(b"%PDF-ethan"), "ethan.pdf"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(uploaded.status_code, 200)
        self.assertIn("ethan.pdf", uploaded.get_data(as_text=True))
        with self.module.app.app_context():
            file_row = self.module.db().execute(
                "select * from client_doc_files where original_filename = ?",
                ("ethan.pdf",),
            ).fetchone()
        preview = self.client.get(f"/client-docs/files/{file_row['id']}/preview")
        self.assertEqual(preview.status_code, 200)
        download = self.client.get(f"/client-docs/files/{file_row['id']}/download")
        self.assertEqual(download.status_code, 200)
        search = self.client.get("/client-docs?q=ethan")
        self.assertEqual(search.status_code, 200)
        self.assertIn("ethan.pdf", search.get_data(as_text=True))

    def test_backfill_copies_hithium_contract_and_sop_without_removing_originals(self):
        contract_dir = os.path.join(self.module.CONTRACT_ATTACHMENTS_DIR, "1")
        os.makedirs(contract_dir, exist_ok=True)
        agreement_name = "aaaaaaaaaaaaaaaaaaaaaaaa.pdf"
        sop_name = "bbbbbbbbbbbbbbbbbbbbbbbb.pdf"
        Path(contract_dir, agreement_name).write_bytes(b"%PDF-agreement")
        Path(contract_dir, sop_name).write_bytes(b"%PDF-sop")
        with self.module.app.app_context():
            db = self.module.db()
            cursor = db.execute(
                """
                insert into contracts (
                    contract_number, client_id, contract_type, title, status,
                    currency, created_by, created_at, updated_at
                ) values ('CT26004', ?, 'framework', 'HiTHIUM service', 'signed',
                          'USD', ?, '2026-12-21T12:00:00', '2026-12-21T12:00:00')
                """,
                (self.client_id, self.admin_id),
            )
            contract_id = cursor.lastrowid
            # Keep attachment directory aligned with the generated contract id.
            real_dir = os.path.join(self.module.CONTRACT_ATTACHMENTS_DIR, str(contract_id))
            if real_dir != contract_dir:
                os.rename(contract_dir, real_dir)
            db.execute(
                """
                insert into contract_attachments (
                    contract_id, original_filename, stored_filename, content_type,
                    uploaded_by, uploaded_at
                ) values (?, 'CT26004_Service_Agreement.pdf', ?, 'application/pdf', ?, ?)
                """,
                (contract_id, agreement_name, self.admin_id, "2026-12-21T12:00:00"),
            )
            db.execute(
                """
                insert into contract_attachments (
                    contract_id, original_filename, stored_filename, content_type,
                    uploaded_by, uploaded_at
                ) values (?, 'SOP_202_Hithium_Vendor_Manual_v1.2_Signed_Prasinos_Power.pdf',
                          ?, 'application/pdf', ?, ?)
                """,
                (contract_id, sop_name, self.admin_id, "2026-12-21T12:00:00"),
            )
            db.commit()
            first = self.module._client_docs_service.backfill_contract_attachments(self.admin_id)
            db.commit()
            second = self.module._client_docs_service.backfill_contract_attachments(self.admin_id)
            db.commit()
            folders = {
                row["name"]: row
                for row in db.execute("select * from client_doc_folders").fetchall()
            }
            files = db.execute(
                "select original_filename, source_kind from client_doc_files order by id"
            ).fetchall()
            attachments = db.execute("select * from contract_attachments").fetchall()
        self.assertEqual(first["copied"], 2)
        self.assertEqual(second["copied"], 0)
        self.assertEqual(second["skipped"], 2)
        self.assertIn("00004 HiTHIUM", folders)
        self.assertIn("协议合同", folders)
        self.assertIn("现场与SOP", folders)
        names = [row["original_filename"] for row in files]
        self.assertIn("CT26004_Service_Agreement.pdf", names)
        self.assertIn(
            "SOP_202_Hithium_Vendor_Manual_v1.2_Signed_Prasinos_Power.pdf", names
        )
        self.assertTrue(all(row["source_kind"] == "contract_attachment" for row in files))
        self.assertEqual(len(attachments), 2)
        self.assertTrue(
            os.path.isfile(
                os.path.join(
                    self.module.CONTRACT_ATTACHMENTS_DIR,
                    str(contract_id),
                    agreement_name,
                )
            )
        )
        self.assertTrue(
            os.path.isfile(
                os.path.join(
                    self.module.CONTRACT_ATTACHMENTS_DIR, str(contract_id), sop_name
                )
            )
        )
        page = self.client.get("/client-docs")
        self.assertIn("00004 HiTHIUM", page.get_data(as_text=True))
        detail = self.client.get(f"/contracts/{contract_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("CT26004_Service_Agreement.pdf", detail.get_data(as_text=True))
        preview = self.client.get(f"/contract-attachments/{attachments[0]['id']}")
        self.assertEqual(preview.status_code, 200)

    def test_migration_and_deploy_hook_are_wired(self):
        deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0335.py", deploy)
        sql = (ROOT / "migrations/postgresql/0335-client-docs.sql").read_text(encoding="utf-8")
        self.assertIn("CREATE TABLE IF NOT EXISTS public.client_doc_folders", sql)
        self.assertIn("source_contract_attachment_id", sql)
        self.assertIn("ARRAY['invoice_app', 'invoice_test']", sql)
        self.assertIn("GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.client_doc_folders", sql)
        self.assertIn("GRANT USAGE, SELECT ON SEQUENCE public.client_doc_folders_id_seq", sql)
        self.assertIn("GRANT USAGE, SELECT ON SEQUENCE public.client_doc_files_id_seq", sql)

    def test_missing_contract_file_does_not_break_page(self):
        with self.module.app.app_context():
            db = self.module.db()
            cursor = db.execute(
                """
                insert into contracts (
                    contract_number, client_id, contract_type, title, status,
                    currency, created_by, created_at, updated_at
                ) values ('CT26999', ?, 'framework', 'Missing file', 'signed',
                          'USD', ?, '2026-12-21T12:00:00', '2026-12-21T12:00:00')
                """,
                (self.client_id, self.admin_id),
            )
            contract_id = cursor.lastrowid
            db.execute(
                """
                insert into contract_attachments (
                    contract_id, original_filename, stored_filename, content_type,
                    uploaded_by, uploaded_at
                ) values (?, 'missing.pdf', 'ffffffffffffffffffffffff.pdf',
                          'application/pdf', ?, ?)
                """,
                (contract_id, self.admin_id, "2026-12-21T12:00:00"),
            )
            db.commit()
        page = self.client.get("/client-docs")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("客户往来文档", html)
        self.assertIn("磁盘上找不到", html)
        with self.module.app.app_context():
            copied = self.module.db().execute(
                "select count(*) as count from client_doc_files"
            ).fetchone()["count"]
        self.assertEqual(copied, 0)

    def test_backfill_continues_after_one_bad_attachment(self):
        contract_dir_ok = None
        with self.module.app.app_context():
            db = self.module.db()
            cursor = db.execute(
                """
                insert into contracts (
                    contract_number, client_id, contract_type, title, status,
                    currency, created_by, created_at, updated_at
                ) values ('CT26005', ?, 'framework', 'Partial files', 'signed',
                          'USD', ?, '2026-12-21T12:00:00', '2026-12-21T12:00:00')
                """,
                (self.client_id, self.admin_id),
            )
            contract_id = cursor.lastrowid
            contract_dir_ok = os.path.join(
                self.module.CONTRACT_ATTACHMENTS_DIR, str(contract_id)
            )
            os.makedirs(contract_dir_ok, exist_ok=True)
            Path(contract_dir_ok, "aaaaaaaaaaaaaaaaaaaaaaaa.pdf").write_bytes(b"%PDF-ok")
            db.execute(
                """
                insert into contract_attachments (
                    contract_id, original_filename, stored_filename, content_type,
                    uploaded_by, uploaded_at
                ) values (?, 'good.pdf', 'aaaaaaaaaaaaaaaaaaaaaaaa.pdf',
                          'application/pdf', ?, ?)
                """,
                (contract_id, self.admin_id, "2026-12-21T12:00:00"),
            )
            db.execute(
                """
                insert into contract_attachments (
                    contract_id, original_filename, stored_filename, content_type,
                    uploaded_by, uploaded_at
                ) values (?, 'gone.pdf', 'bbbbbbbbbbbbbbbbbbbbbbbb.pdf',
                          'application/pdf', ?, ?)
                """,
                (contract_id, self.admin_id, "2026-12-21T12:00:00"),
            )
            db.commit()
            result = self.module._client_docs_service.backfill_contract_attachments(
                self.admin_id
            )
            db.commit()
            files = db.execute(
                "select original_filename from client_doc_files"
            ).fetchall()
        self.assertEqual(result["copied"], 1)
        self.assertEqual(result["missing"], 1)
        self.assertEqual([row["original_filename"] for row in files], ["good.pdf"])
        page = self.client.get("/client-docs")
        self.assertEqual(page.status_code, 200)
        self.assertIn("good.pdf", self.client.get(
            f"/client-docs?q=good"
        ).get_data(as_text=True))

    def test_missing_tables_render_warning_instead_of_500(self):
        conn = tests_pg.connection()
        try:
            conn.execute("drop table if exists client_doc_files")
            conn.execute("drop table if exists client_doc_folders")
        finally:
            conn.close()
        try:
            page = self.client.get("/client-docs")
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn("客户往来文档", html)
            self.assertIn("数据表尚未就绪", html)
        finally:
            _apply_migration()

    def test_invoice_app_role_can_open_page_after_migration_grants(self):
        owner = tests_pg.connection()
        try:
            owner.execute(
                """
                DO $$ BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'invoice_app') THEN
                        CREATE ROLE invoice_app LOGIN;
                    END IF;
                END $$;
                """
            )
            db_name = owner.execute("select current_database()").fetchone()[0]
            owner.execute(f'GRANT CONNECT ON DATABASE "{db_name}" TO invoice_app')
            owner.execute("GRANT USAGE ON SCHEMA public TO invoice_app")
            for table in tests_pg.table_names(owner):
                if table.startswith("client_doc_"):
                    owner.execute(f'REVOKE ALL ON TABLE "{table}" FROM invoice_app')
                    continue
                owner.execute(
                    f'GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE "{table}" TO invoice_app'
                )
            sequences = owner.execute(
                """
                select sequence_name from information_schema.sequences
                where sequence_schema = 'public'
                """
            ).fetchall()
            for row in sequences:
                name = row[0]
                if name.startswith("client_doc_"):
                    owner.execute(f'REVOKE ALL ON SEQUENCE "{name}" FROM invoice_app')
                    continue
                owner.execute(f'GRANT USAGE, SELECT ON SEQUENCE "{name}" TO invoice_app')
            self.assertFalse(
                owner.execute(
                    "select has_table_privilege('invoice_app', 'public.client_doc_folders', 'SELECT')"
                ).fetchone()[0]
            )
        finally:
            owner.close()

        original_url = os.environ["DATABASE_URL"]
        os.environ["DATABASE_URL"] = _runtime_role_url()
        try:
            denied = self.client.get("/client-docs")
            self.assertEqual(denied.status_code, 200)
            self.assertIn("数据表尚未就绪", denied.get_data(as_text=True))
        finally:
            os.environ["DATABASE_URL"] = original_url

        _apply_migration()
        owner = tests_pg.connection()
        try:
            self.assertTrue(
                owner.execute(
                    "select has_table_privilege('invoice_app', 'public.client_doc_folders', 'SELECT')"
                ).fetchone()[0]
            )
            self.assertTrue(
                owner.execute(
                    "select has_table_privilege('invoice_app', 'public.client_doc_files', 'INSERT')"
                ).fetchone()[0]
            )
            self.assertTrue(
                owner.execute(
                    "select has_sequence_privilege('invoice_app', 'public.client_doc_folders_id_seq', 'USAGE')"
                ).fetchone()[0]
            )
        finally:
            owner.close()

        os.environ["DATABASE_URL"] = _runtime_role_url()
        try:
            page = self.client.get("/client-docs")
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn("客户往来文档", html)
            self.assertNotIn("数据表尚未就绪", html)
            created = self.client.post(
                "/client-docs/folders",
                data={"kind": "prospect", "name": "GrantCheck"},
                follow_redirects=True,
            )
            self.assertEqual(created.status_code, 200)
            self.assertIn("GrantCheck", created.get_data(as_text=True))
        finally:
            os.environ["DATABASE_URL"] = original_url


if __name__ == "__main__":
    unittest.main()
