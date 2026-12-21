"""客户往来文档 folders, uploads, search, move, and contract-attachment backfill."""
import io
import os
import tempfile
import unittest
from pathlib import Path

import tests_pg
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
                insert into users (name, email, password_hash, role, created_at)
                values ('Admin', 'admin-docs@example.com', 'unused', 'admin', '2026-12-21T12:00:00')
                """
            )
            self.admin_id = cursor.lastrowid
            cursor = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Employee', 'employee-docs@example.com', 'unused', 'employee', '2026-12-21T12:00:00')
                """
            )
            self.employee_id = cursor.lastrowid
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

    def test_employee_can_view_but_cannot_upload(self):
        self.login(self.employee_id)
        response = self.client.get("/client-docs")
        self.assertEqual(response.status_code, 200)
        denied = self.client.post(
            "/client-docs/folders",
            data={"kind": "prospect", "name": "Sungrow"},
        )
        self.assertEqual(denied.status_code, 403)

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


if __name__ == "__main__":
    unittest.main()
