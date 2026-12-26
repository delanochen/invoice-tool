"""Regression tests for manual work-order closure and reopening."""
import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path


REPO_DIR = Path(__file__).resolve().parent


class ServiceOrderCloseInvoiceCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        module_path = Path(cls.temp_dir.name) / "app.py"
        shutil.copyfile(REPO_DIR / "app.py", module_path)
        spec = importlib.util.spec_from_file_location("invoice_tool_close_invoice_check_test_app", module_path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        cls.module.app.template_folder = str(REPO_DIR / "templates")
        cls.module.app.static_folder = str(REPO_DIR / "static")

    @classmethod
    def tearDownClass(cls):
        cls.temp_dir.cleanup()

    def setUp(self):
        with self.module.app.app_context():
            connection = self.module.db()
            connection.execute("delete from invoices")
            connection.execute("delete from service_orders")
            connection.execute("delete from buyers")
            connection.execute("delete from manufacturers")
            connection.execute("delete from owners")
            connection.execute("delete from work_order_types")
            connection.execute("delete from clients")
            connection.execute("delete from users")
            self.user_id = connection.execute(
                """
                insert into users (name, email, password_hash, role, created_at)
                values ('Admin', 'admin@example.com', 'unused', 'admin', '2026-08-11T12:00:00')
                """
            ).lastrowid
            self.client_id = connection.execute(
                """
                insert into clients (client_number, name, short_name, created_at)
                values ('CLI999', 'Test client', 'Test', '2026-08-11T12:00:00')
                """
            ).lastrowid
            owner_id = connection.execute(
                "insert into owners (owner_number, name, created_at) values ('OWN999', 'Test owner', '2026-08-11T12:00:00')"
            ).lastrowid
            manufacturer_id = connection.execute(
                "insert into manufacturers (manufacturer_number, name, created_at) values ('MFG001', 'Default maker', '2026-08-11T12:00:00')"
            ).lastrowid
            self.buyer_id = connection.execute(
                """
                insert into buyers (
                    buyer_number, client_id, country, country_code, name, owner_id, owner,
                    manufacturer_id, detailed_address, equipment_manufacturer, created_at
                ) values ('BUY99999', ?, 'US', 'US', 'Test site', ?, 'Test owner', ?,
                          '100 Test St', 'Default maker', '2026-08-11T12:00:00')
                """,
                (self.client_id, owner_id, manufacturer_id),
            ).lastrowid
            self.work_order_type_id = connection.execute(
                """
                insert into work_order_types (code, name, description, is_active, created_at)
                values ('TEST', 'Test type', '', 1, '2026-08-11T12:00:00')
                """
            ).lastrowid
            self.order_id = connection.execute(
                """
                insert into service_orders (
                    order_number, client_id, buyer_id, manufacturer_id, client_name,
                    site_address, client_order_number, status, work_order_type_id,
                    region_code, country_code, created_by, created_at
                ) values ('SO2699999', ?, ?, ?, 'Test site', '100 Test St', 'CLIENT-SO-1',
                          'open', ?, 'americas', 'US', ?, '2026-08-11T12:00:00')
                """,
                (self.client_id, self.buyer_id, manufacturer_id, self.work_order_type_id, self.user_id),
            ).lastrowid
            connection.commit()

        self.http = self.module.app.test_client()
        with self.http.session_transaction() as session:
            session["user_id"] = self.user_id

    def _edit_form_data(self, status="open"):
        return {
            "client_id": str(self.client_id),
            "buyer_id": str(self.buyer_id),
            "site_address": "100 Test St",
            "client_order_number": "CLIENT-SO-1",
            "work_order_type_id": str(self.work_order_type_id),
            "status": status,
        }

    def _insert_invoice(self, status="issued"):
        with self.module.app.app_context():
            connection = self.module.db()
            connection.execute(
                """
                insert into invoices (
                    invoice_number, client_id, service_order_id, issue_date, due_date,
                    currency, notes, status, created_by, created_at
                ) values ('INV99999', ?, ?, '2026-09-01', '2026-10-01', 'USD', '',
                          ?, ?, '2026-09-01T12:00:00')
                """,
                (self.client_id, self.order_id, status, self.user_id),
            )
            connection.commit()

    def _order_status(self):
        with self.module.app.app_context():
            return self.module.db().execute(
                "select status from service_orders where id = ?", (self.order_id,)
            ).fetchone()["status"]

    def _post_status(self, status, reason=""):
        data = self._edit_form_data(status=status)
        data["close_reason"] = reason
        response = self.http.post(f"/service-orders/{self.order_id}/edit", data=data)
        self.assertEqual(response.status_code, 302)

    def test_manual_close_requires_reason(self):
        self._post_status("closed")
        self.assertEqual(self._order_status(), "open")

    def test_can_close_and_reopen_to_previous_status(self):
        self._post_status("not_started")
        self._post_status("closed", "Customer cancelled")
        self.assertEqual(self._order_status(), "closed")
        html = self.http.get(f"/service-orders/{self.order_id}/edit").get_data(as_text=True)
        self.assertIn("Customer cancelled", html)
        self.assertIn('value="reopen"', html)
        self._post_status("reopen")
        self.assertEqual(self._order_status(), "not_started")

    def test_active_invoice_blocks_manual_close(self):
        self._insert_invoice(status="completed")
        self._post_status("closed", "Customer cancelled")
        self.assertEqual(self._order_status(), "open")

    def test_void_invoice_does_not_block_manual_close(self):
        self._insert_invoice(status="void")
        self._post_status("closed", "Customer cancelled")
        self.assertEqual(self._order_status(), "closed")

    def test_completed_cannot_be_selected_manually(self):
        self._post_status("completed")
        self.assertEqual(self._order_status(), "open")

    def test_open_status_always_allowed(self):
        """不涉及变更为已完成时保存不受影响。"""
        response = self.http.post(f"/service-orders/{self.order_id}/edit", data=self._edit_form_data(status="open"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._order_status(), "open")

    def test_already_closed_without_invoice_can_resave(self):
        """历史遗留的已关闭但无发票工单，重新保存（状态不变）不应被拦。"""
        with self.module.app.app_context():
            self.module.db().execute(
                "update service_orders set status = 'closed' where id = ?", (self.order_id,)
            )
            self.module.db().commit()
        response = self.http.post(f"/service-orders/{self.order_id}/edit", data=self._edit_form_data(status="closed"))
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self._order_status(), "closed")

    def test_edit_form_offers_manual_close_without_invoice(self):
        html = self.http.get(f"/service-orders/{self.order_id}/edit").get_data(as_text=True)
        self.assertIn('<option value="closed">已关闭</option>', html)
        self.assertIn('name="close_reason"', html)


if __name__ == "__main__":
    unittest.main()
