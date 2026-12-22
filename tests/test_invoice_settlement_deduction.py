"""Settlement-generated invoices can take a negative deduction line.

Covers a consolidated invoice returned to draft, the edit page, PDF export,
and a later settlement revision sync. Accounting stays off for this flow:
a posted invoice cannot be returned to draft.
"""

import unittest
from io import BytesIO

import tests_pg

tests_pg.activate()
tests_pg.ensure_schema()

import app as app_module  # noqa: E402
from database import PostgreSQLConnection  # noqa: E402
from invoice_tool.invoices.settlement_sync import sync_revised_settlement_invoice  # noqa: E402
from pypdf import PdfReader  # noqa: E402


def _db():
    return PostgreSQLConnection()


class SettlementInvoiceDeductionTest(unittest.TestCase):
    def setUp(self):
        self.client_app = app_module.app
        self.client_app.config.update(TESTING=True)
        self.http = self.client_app.test_client()
        with _db() as db:
            row = db.execute("select value from settings where key = 'accounting_base_enabled'").fetchone()
            self._previous_accounting = row["value"] if row else None
            db.execute(
                "insert into settings (key, value) values ('accounting_base_enabled', '0') "
                "on conflict (key) do update set value = '0'"
            )
            self.user_id = db.execute(
                "insert into users (name, email, password_hash, role, is_active, default_language, created_at) "
                "values (?, ?, 'unused', 'finance', 1, 'zh-CN', '2026-11-30T00:00:00') returning id",
                ("Deduction Finance", "invoice-deduction-finance@example.com"),
            ).fetchone()["id"]
            self.admin_id = db.execute(
                "insert into users (name, email, password_hash, role, is_active, default_language, created_at) "
                "values (?, ?, 'unused', 'admin', 1, 'zh-CN', '2026-11-30T00:00:00') returning id",
                ("Deduction Admin", "invoice-deduction-admin@example.com"),
            ).fetchone()["id"]
            self.client_id = db.execute(
                "insert into clients (client_number, name, short_name, created_at) "
                "values (?, ?, ?, '2026-11-30T00:00:00') returning id",
                ("CL-DED", "Deduction Client", "Ded"),
            ).fetchone()["id"]
            self.project_id = db.execute(
                "insert into projects (name, default_amount, tax_rate, is_active, created_at, project_type) "
                "values ('Deduction Labor', 0, 0, 1, '2026-11-30T00:00:00', 'invoice') returning id"
            ).fetchone()["id"]
            self.order_a = self._order(db, "SO-DED-A")
            self.order_b = self._order(db, "SO-DED-B")
            self.reimb_a = self._settlement(db, self.order_a, 150)
            self.reimb_b = self._settlement(db, self.order_b, 80)
            db.commit()
        self._login(self.user_id)

    def _login(self, user_id):
        with self.http.session_transaction() as session:
            session["user_id"] = user_id

    def tearDown(self):
        with _db() as db:
            if self._previous_accounting is None:
                db.execute("delete from settings where key = 'accounting_base_enabled'")
            else:
                db.execute(
                    "update settings set value = ? where key = 'accounting_base_enabled'",
                    (self._previous_accounting,),
                )
            db.commit()

    def _order(self, db, number):
        return db.execute(
            "insert into service_orders (order_number, client_id, client_name, site_address, "
            "client_order_number, status, start_date, created_by, created_at) "
            "values (?, ?, 'Site', '1 Test St', ?, 'open', '2026-11-01', ?, '2026-11-30T00:00:00') returning id",
            (number, self.client_id, number, self.user_id),
        ).fetchone()["id"]

    def _settlement(self, db, order_id, total):
        series_id = db.execute(
            "insert into customer_reimbursement_series (service_order_id, created_at) "
            "values (?, '2026-11-30T00:00:00') returning id",
            (order_id,),
        ).fetchone()["id"]
        return db.execute(
            "insert into customer_reimbursements (series_id, service_order_id, file_name, stored_filename, "
            "status, is_current, total_amount, created_by, created_at) "
            "values (?, ?, 'settle.pdf', 'settle.pdf', 'approved', true, ?, ?, '2026-11-30T00:00:00') returning id",
            (series_id, order_id, total, self.user_id),
        ).fetchone()["id"]

    def _create(self, number, amounts, descriptions, token):
        return self.http.post("/invoices/new", data={
            "save_token": token,
            "client_id": str(self.client_id),
            "service_order_id": str(self.order_a),
            "invoice_number": number,
            "issue_date": "2026-11-30",
            "due_date": "2026-12-30",
            "currency": "USD",
            "notes": "Thank you for your business.",
            "customer_reimbursement_ids": f"{self.reimb_a},{self.reimb_b}",
            "project_id": [str(self.project_id) for _ in amounts],
            "amount": amounts,
            "item_description": descriptions,
        })

    def _invoice(self, number):
        with _db() as db:
            invoice = db.execute("select * from invoices where invoice_number = ?", (number,)).fetchone()
            items = db.execute(
                "select description, amount, tax_rate from invoice_items where invoice_id = ? order by id",
                (invoice["id"],),
            ).fetchall()
            links = db.execute(
                "select service_order_id, customer_reimbursement_id, amount_cents, released_at "
                "from invoice_orders where invoice_id = ? order by id",
                (invoice["id"],),
            ).fetchall()
            reimbursements = db.execute(
                "select id, invoice_id from customer_reimbursements where id in (?, ?) order by id",
                (self.reimb_a, self.reimb_b),
            ).fetchall()
        return invoice, items, links, reimbursements

    def test_create_from_two_settlements_keeps_links_when_a_deduction_is_included(self):
        response = self._create(
            "INV-DED-CREATE",
            ["230.00", "-15.00"],
            ["现场人工", "客户扣款"],
            "deduction-create-token",
        )
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
        invoice, items, links, reimbursements = self._invoice("INV-DED-CREATE")
        self.assertEqual([(row["description"], float(row["amount"]), float(row["tax_rate"])) for row in items], [
            ("现场人工", 230.0, 0.0),
            ("客户扣款", -15.0, 0.0),
        ])
        self.assertEqual(
            [(row["service_order_id"], row["amount_cents"]) for row in links],
            [(self.order_a, 15000), (self.order_b, 8000)],
        )
        self.assertTrue(all(row["released_at"] is None for row in links))
        self.assertEqual([row["invoice_id"] for row in reimbursements], [invoice["id"], invoice["id"]])

    def test_draft_edit_of_consolidated_invoice_adds_deduction_then_revision_sync(self):
        created = self._create("INV-DED-EDIT", ["230.00"], ["现场人工"], "deduction-edit-create")
        self.assertEqual(created.status_code, 302, created.get_data(as_text=True))
        invoice, _items, _links, _reimbursements = self._invoice("INV-DED-EDIT")
        self._login(self.admin_id)
        detail = self.http.get(f"/invoices/{invoice['id']}")
        detail_html = detail.get_data(as_text=True)
        self.assertNotIn("deduction=1", detail_html)
        self.assertNotIn('id="addDeduction"', detail_html)
        self.assertIn("管理员改状态", detail_html)

        returned = self.http.post(f"/invoices/{invoice['id']}/admin-status", data={"status": "draft"})
        self.assertEqual(returned.status_code, 302, returned.get_data(as_text=True))
        draft_detail = self.http.get(f"/invoices/{invoice['id']}")
        self.assertIn("deduction=1", draft_detail.get_data(as_text=True))
        self._login(self.user_id)
        edit = self.http.get(f"/invoices/{invoice['id']}/edit?deduction=1")
        edit_html = edit.get_data(as_text=True)
        self.assertEqual(edit.status_code, 200, edit_html)
        self.assertIn('id="addDeduction"', edit_html)
        self.assertNotIn('id="addDeduction" disabled', edit_html)
        self.assertNotIn('min="0.01"', edit_html)
        self.assertIn("INV-DED-EDIT", edit_html)
        self.assertIn("230", edit_html)

        zero = self.http.post(f"/invoices/{invoice['id']}/edit", data={
            "save_token": "deduction-zero",
            "client_id": str(self.client_id),
            "service_order_id": str(self.order_a),
            "invoice_number": "INV-SHOULD-NOT-STICK",
            "issue_date": "2026-11-30",
            "due_date": "2026-12-30",
            "currency": "USD",
            "notes": "Thank you for your business.",
            "project_id": [str(self.project_id), str(self.project_id)],
            "amount": ["230.00", "0"],
            "item_description": ["现场人工", "空行"],
        }, follow_redirects=True)
        self.assertIn("发票明细金额不能为 0", zero.get_data(as_text=True))
        wiped = self.http.post(f"/invoices/{invoice['id']}/edit", data={
            "save_token": "deduction-wiped",
            "client_id": str(self.client_id),
            "service_order_id": str(self.order_a),
            "invoice_number": "INV-DED-EDIT",
            "issue_date": "2026-11-30",
            "due_date": "2026-12-30",
            "currency": "USD",
            "notes": "Thank you for your business.",
            "project_id": [str(self.project_id), str(self.project_id)],
            "amount": ["230.00", "-230.00"],
            "item_description": ["现场人工", "扣完"],
        }, follow_redirects=True)
        self.assertIn("发票金额必须大于 0", wiped.get_data(as_text=True))
        unchanged, items, links, reimbursements = self._invoice("INV-DED-EDIT")
        self.assertEqual(unchanged["invoice_number"], "INV-DED-EDIT")
        self.assertEqual(unchanged["status"], "draft")
        self.assertEqual([float(row["amount"]) for row in items], [230.0])

        saved = self.http.post(f"/invoices/{invoice['id']}/edit", data={
            "save_token": "deduction-save",
            "client_id": str(self.client_id),
            "service_order_id": str(self.order_a),
            "invoice_number": "INV-SHOULD-NOT-STICK",
            "issue_date": "2026-11-30",
            "due_date": "2026-12-30",
            "currency": "USD",
            "notes": "Thank you for your business.",
            "project_id": [str(self.project_id), str(self.project_id)],
            "amount": ["230.00", "-15.00"],
            "item_description": ["现场人工", "客户扣款"],
        })
        self.assertEqual(saved.status_code, 302, saved.get_data(as_text=True))
        invoice, items, links, reimbursements = self._invoice("INV-DED-EDIT")
        self.assertEqual(invoice["invoice_number"], "INV-DED-EDIT")
        self.assertEqual(invoice["status"], "completed")
        self.assertEqual([(row["description"], float(row["amount"]), float(row["tax_rate"])) for row in items], [
            ("现场人工", 230.0, 0.0),
            ("客户扣款", -15.0, 0.0),
        ])
        self.assertEqual(
            [(row["service_order_id"], row["customer_reimbursement_id"], row["amount_cents"]) for row in links],
            [(self.order_a, self.reimb_a, 15000), (self.order_b, self.reimb_b, 8000)],
        )
        self.assertEqual([row["invoice_id"] for row in reimbursements], [invoice["id"], invoice["id"]])

        pdf = self.http.get(f"/invoices/{invoice['id']}/export-pdf")
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf.mimetype, "application/pdf")
        self.assertTrue(pdf.data.startswith(b"%PDF-"))
        text = "\n".join((page.extract_text() or "") for page in PdfReader(BytesIO(pdf.data)).pages)
        self.assertIn("INV-DED-EDIT", text)
        self.assertIn("客户扣款", text)
        self.assertTrue("$-15.00" in text or "-$15.00" in text or "-15.00" in text)
        self.assertIn("Amount Due", text)
        self.assertNotIn("发票合计", text)

        def settlement_items(reimbursement):
            return [{"project_id": self.project_id, "amount": float(reimbursement["total_amount"]), "tax_rate": 0}]

        with app_module.app.app_context():
            sync_revised_settlement_invoice(
                {
                    "db": app_module.db,
                    "accounting_base_enabled": app_module.accounting_base_enabled,
                    "customer_reimbursement_invoice_items": settlement_items,
                },
                {"id": invoice["id"]},
                {"id": self.reimb_a, "service_order_id": self.order_a, "total_amount": 150},
                {"id": self.reimb_a, "service_order_id": self.order_a, "total_amount": 160},
            )
            app_module.db().commit()
        invoice, items, links, reimbursements = self._invoice("INV-DED-EDIT")
        self.assertEqual([(row["description"], float(row["amount"])) for row in items], [
            ("现场人工", 240.0),
            ("客户扣款", -15.0),
        ])
        self.assertEqual(invoice["invoice_number"], "INV-DED-EDIT")
        self.assertEqual(
            [(row["service_order_id"], row["amount_cents"]) for row in links],
            [(self.order_a, 16000), (self.order_b, 8000)],
        )
        self.assertEqual([row["invoice_id"] for row in reimbursements], [invoice["id"], invoice["id"]])


if __name__ == "__main__":
    unittest.main()
