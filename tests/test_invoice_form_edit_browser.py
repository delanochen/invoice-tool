"""Real browser check of the invoice edit and settlement-generation forms.

The edit page loads invoice-detail.js before invoice-form.js. A shared
top-level name used to stop the form script, so the add buttons did nothing
and the live total stayed at the placeholder.
"""

import threading
import unittest

import tests_pg

tests_pg.activate()
tests_pg.ensure_schema()

import app as app_module  # noqa: E402
from database import PostgreSQLConnection  # noqa: E402
from werkzeug.security import generate_password_hash  # noqa: E402
from werkzeug.serving import make_server  # noqa: E402


def _db():
    return PostgreSQLConnection()


class InvoiceFormBrowserTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = make_server("127.0.0.1", 0, app_module.app)
        cls.port = cls.server.server_port
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(timeout=5)

    def setUp(self):
        with _db() as db:
            if not db.execute("select id from users where role = 'admin' limit 1").fetchone():
                db.execute(
                    "insert into users (name, email, password_hash, role, is_active, default_language, created_at) "
                    "values ('Browser Admin', 'invoice-form-admin@example.com', ?, 'admin', 1, 'zh-CN', '2026-12-22T00:00:00')",
                    (generate_password_hash("browser-admin-pass"),),
                )
            self.user_id = db.execute(
                "insert into users (name, email, password_hash, role, is_active, default_language, created_at) "
                "values ('Browser Finance', 'invoice-form-finance@example.com', ?, 'finance', 1, 'zh-CN', '2026-12-22T00:00:00') returning id",
                (generate_password_hash("browser-finance-pass"),),
            ).fetchone()["id"]
            self.client_id = db.execute(
                "insert into clients (client_number, name, short_name, created_at) "
                "values ('CL-FORM', 'Form Client', 'Form', '2026-12-22T00:00:00') returning id"
            ).fetchone()["id"]
            self.project_id = db.execute(
                "insert into projects (name, default_amount, tax_rate, is_active, created_at, project_type) "
                "values ('Form Labor', 0, 0, 1, '2026-12-22T00:00:00', 'invoice') returning id"
            ).fetchone()["id"]
            for project_name in ("Technical Services", "Travel Expenses Reimbursement", "Mileage Reimbursement"):
                if not db.execute("select id from projects where name = ? and project_type = 'invoice'", (project_name,)).fetchone():
                    db.execute(
                        "insert into projects (name, default_amount, tax_rate, is_active, created_at, project_type) "
                        "values (?, 0, 0, 1, '2026-12-22T00:00:00', 'invoice')",
                        (project_name,),
                    )
            self.order_id = db.execute(
                "insert into service_orders (order_number, client_id, client_name, site_address, "
                "client_order_number, status, start_date, created_by, created_at) "
                "values ('SO-FORM', ?, 'Site', '1 Test St', 'PO-FORM', 'open', '2026-11-01', ?, '2026-12-22T00:00:00') returning id",
                (self.client_id, self.user_id),
            ).fetchone()["id"]
            self.open_order_id = db.execute(
                "insert into service_orders (order_number, client_id, client_name, site_address, "
                "client_order_number, status, start_date, created_by, created_at) "
                "values ('SO-FORM-NEW', ?, 'Site', '1 Test St', 'PO-FORM-NEW', 'open', '2026-11-01', ?, '2026-12-22T00:00:00') returning id",
                (self.client_id, self.user_id),
            ).fetchone()["id"]
            series_id = db.execute(
                "insert into customer_reimbursement_series (service_order_id, created_at) "
                "values (?, '2026-12-22T00:00:00') returning id",
                (self.open_order_id,),
            ).fetchone()["id"]
            self.reimbursement_id = db.execute(
                "insert into customer_reimbursements (series_id, service_order_id, file_name, stored_filename, "
                "status, is_current, total_amount, labor_total, created_by, created_at) "
                "values (?, ?, 'settle.pdf', 'settle.pdf', 'approved', true, 230, 230, ?, '2026-12-22T00:00:00') returning id",
                (series_id, self.open_order_id, self.user_id),
            ).fetchone()["id"]
            self.invoice_id = db.execute(
                "insert into invoices (invoice_number, client_id, service_order_id, issue_date, due_date, currency, notes, status, created_by, created_at) "
                "values ('INV-FORM-EDIT', ?, ?, '2026-11-30', '2026-12-30', 'USD', 'Thank you', 'draft', ?, '2026-12-22T00:00:00') returning id",
                (self.client_id, self.order_id, self.user_id),
            ).fetchone()["id"]
            db.execute(
                "insert into invoice_items (invoice_id, project_id, description, amount, tax_rate) values (?, ?, 'Form Labor', 230, 0)",
                (self.invoice_id, self.project_id),
            )
            db.commit()

    def _frame(self, page, path):
        page.goto(f"http://127.0.0.1:{self.port}{path}", wait_until="networkidle")
        page.wait_for_timeout(800)
        for frame in page.frames:
            if path.split("?")[0] in frame.url:
                return frame
        self.fail(f"invoice frame not found for {path}: {[frame.url for frame in page.frames]}")

    def test_edit_page_computes_total_and_add_buttons_append_rows(self):
        from playwright.sync_api import sync_playwright

        errors = []
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True, channel="chrome")
            except Exception:
                browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
            page.goto(f"http://127.0.0.1:{self.port}/login", wait_until="networkidle")
            page.fill("input[name=email]", "invoice-form-finance@example.com")
            page.fill("input[name=password]", "browser-finance-pass")
            page.click("button[type=submit], input[type=submit]")
            page.wait_for_timeout(500)

            edit = self._frame(page, f"/invoices/{self.invoice_id}/edit")
            self.assertEqual(errors, [])
            total = edit.locator("#invoiceLiveTotal").inner_text()
            self.assertNotIn("—", total)
            self.assertIn("$230.00", total)
            before = edit.locator("#items .item-row").count()
            edit.click("#addLine")
            edit.wait_for_timeout(300)
            self.assertEqual(edit.locator("#items .item-row").count(), before + 1)
            added = edit.locator("#items .item-row").nth(before)
            self.assertTrue(added.locator("select").is_visible())
            self.assertGreater(added.locator("select option").count(), 1)
            # An incomplete row must not navigate or destroy the amount just entered.
            added.locator("[name=amount]").fill("37.50")
            edit.locator("[data-invoice-submit]").click()
            self.assertEqual(added.locator("[name=amount]").input_value(), "37.50")
            self.assertEqual(edit.locator("#items .item-row").count(), before + 1)
            added.locator("select").select_option(str(self.project_id))
            added.locator("[name=amount]").fill("37.50")
            edit.click("#addDeduction")
            edit.wait_for_timeout(300)
            self.assertEqual(edit.locator("#items .item-row").count(), before + 2)
            deduction = edit.locator("#items .item-row[data-deduction='1']")
            self.assertEqual(deduction.count(), 1)
            self.assertEqual(deduction.locator("[name=item_tax_rate]").input_value(), "0")
            deduction.locator("select").select_option(str(self.project_id))
            deduction.locator("input[aria-label='扣款金额']").fill("-15")
            deduction.locator("input[aria-label='扣款原因']").fill("客户扣款")
            self.assertIn("$252.50", edit.locator("#invoiceLiveTotal").inner_text())
            edit.locator("[data-invoice-submit]").click()
            page.wait_for_timeout(800)
            self.assertEqual(errors, [])
            browser.close()

        with _db() as db:
            rows = db.execute(
                "select description, amount, tax_rate from invoice_items where invoice_id = ? order by id",
                (self.invoice_id,),
            ).fetchall()
            invoice = db.execute("select invoice_number, status from invoices where id = ?", (self.invoice_id,)).fetchone()
        self.assertEqual(invoice["invoice_number"], "INV-FORM-EDIT")
        self.assertEqual(invoice["status"], "completed")
        self.assertEqual([(row["description"], float(row["amount"]), float(row["tax_rate"])) for row in rows], [
            ("Form Labor", 230.0, 0.0),
            ("Form Labor", 37.5, 0.0),
            ("客户扣款", -15.0, 0.0),
        ])

    def test_settlement_generation_form_add_buttons_work(self):
        from playwright.sync_api import sync_playwright

        errors = []
        with sync_playwright() as playwright:
            try:
                browser = playwright.chromium.launch(headless=True, channel="chrome")
            except Exception:
                browser = playwright.chromium.launch(headless=True)
            page = browser.new_page()
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(f"http://127.0.0.1:{self.port}/login", wait_until="networkidle")
            page.fill("input[name=email]", "invoice-form-finance@example.com")
            page.fill("input[name=password]", "browser-finance-pass")
            page.click("button[type=submit], input[type=submit]")
            page.wait_for_timeout(500)
            form = self._frame(
                page,
                f"/invoices/new?service_order_id={self.open_order_id}&customer_reimbursement_id={self.reimbursement_id}",
            )
            self.assertEqual(errors, [])
            total = form.locator("#invoiceLiveTotal").inner_text()
            self.assertNotIn("—", total)
            before = form.locator("#items .item-row").count()
            form.click("#addLine")
            form.wait_for_timeout(300)
            added = form.locator("#items .item-row").nth(before)
            self.assertTrue(added.locator("select").is_visible())
            added.locator("select").select_option(str(self.project_id))
            added.locator("[name=amount]").fill("37.50")
            self.assertEqual(added.locator("[name=amount]").input_value(), "37.50")
            form.click("#addDeduction")
            form.wait_for_timeout(300)
            self.assertEqual(form.locator("#items .item-row").count(), before + 2)
            self.assertEqual(form.locator("#items .item-row[data-deduction='1']").count(), 1)
            self.assertEqual(errors, [])
            browser.close()


if __name__ == "__main__":
    unittest.main()
