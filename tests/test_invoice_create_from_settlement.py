"""新建发票 POST：明细行是（项目, 金额, 说明），单张结算和合并开票都要能保存。"""

import unittest

import tests_pg

tests_pg.activate()

import app as app_module  # noqa: E402
from database import PostgreSQLConnection  # noqa: E402
from invoice_tool.invoices.forms import invoice_items_from_form  # noqa: E402


def _db():
    return PostgreSQLConnection()


class _Form:
    def __init__(self, lists):
        self.lists = lists

    def getlist(self, name):
        return list(self.lists.get(name, []))


class _Request:
    def __init__(self, lists):
        self.form = _Form(lists)


class InvoiceItemRowsTest(unittest.TestCase):
    def test_three_field_rows_sum_the_amount(self):
        class Connection:
            def execute(self, _sql, _params=()):
                return self

            def fetchone(self):
                return {"id": 4, "name": "Labor", "tax_rate": 0}

        rows = invoice_items_from_form(
            db=lambda: Connection(),
            request=_Request({
                "project_id": ["4"],
                "amount": ["80.5"],
                "item_description": ["现场人工"],
            }),
            to_float=float,
        )
        self.assertEqual(len(rows), 1)
        project, amount, description = rows[0]
        self.assertEqual(project["name"], "Labor")
        self.assertEqual(amount, 80.5)
        self.assertEqual(description, "现场人工")


class InvoiceCreatePostTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app_module.app
        cls.app.config.update(TESTING=True)

    def setUp(self):
        self.client = self.app.test_client()
        with _db() as db:
            self.user_id = db.execute(
                "insert into users (name, email, password_hash, role, is_active, default_language, created_at) "
                "values (?, ?, 'unused', 'finance', 1, 'zh-CN', '2026-11-30T00:00:00') returning id",
                ("Invoice Finance", "invoice-save-finance@example.com"),
            ).fetchone()["id"]
            self.client_id = db.execute(
                "insert into clients (client_number, name, short_name, created_at) "
                "values (?, ?, ?, '2026-11-30T00:00:00') returning id",
                ("CL-INV", "Invoice Client", "Inv"),
            ).fetchone()["id"]
            self.project_id = db.execute(
                "insert into projects (name, default_amount, tax_rate, is_active, created_at, project_type) "
                "values ('Invoice Labor', 0, 0, 1, '2026-11-30T00:00:00', 'invoice') returning id"
            ).fetchone()["id"]
            self.order_a = self._order(db, "SO-INV-A")
            self.order_b = self._order(db, "SO-INV-B")
            self.reimb_a = self._settlement(db, self.order_a, 150)
            self.reimb_b = self._settlement(db, self.order_b, 80)
        with self.client.session_transaction() as session:
            session["user_id"] = self.user_id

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

    def _post(self, **extra):
        data = {
            "save_token": extra.pop("save_token"),
            "client_id": str(self.client_id),
            "service_order_id": str(extra.pop("service_order_id")),
            "invoice_number": extra.pop("invoice_number"),
            "issue_date": "2026-11-30",
            "due_date": "2026-12-30",
            "currency": "USD",
            "notes": "",
            "project_id": str(self.project_id),
            "amount": extra.pop("amount", "120.00"),
            "item_description": "现场人工",
        }
        data.update(extra)
        return self.client.post("/invoices/new", data=data)

    def test_post_creates_invoice_from_one_settlement(self):
        response = self._post(
            save_token="invoice-one-token",
            service_order_id=self.order_a,
            invoice_number="INV-ONE-SETTLEMENT",
            customer_reimbursement_id=str(self.reimb_a),
            amount="150.00",
        )
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
        self.assertIn("/invoices/", response.headers["Location"])
        with _db() as db:
            invoice = db.execute(
                "select * from invoices where invoice_number = ?",
                ("INV-ONE-SETTLEMENT",),
            ).fetchone()
            item = db.execute(
                "select description, amount from invoice_items where invoice_id = ?",
                (invoice["id"],),
            ).fetchone()
            linked = db.execute(
                "select invoice_id from customer_reimbursements where id = ?",
                (self.reimb_a,),
            ).fetchone()
        self.assertIsNotNone(invoice)
        self.assertEqual(item["description"], "现场人工")
        self.assertEqual(float(item["amount"]), 150.0)
        self.assertEqual(linked["invoice_id"], invoice["id"])

    def test_post_creates_one_invoice_for_two_settlements(self):
        response = self._post(
            save_token="invoice-merge-token",
            service_order_id=self.order_a,
            invoice_number="INV-MERGED-SETTLEMENTS",
            customer_reimbursement_ids=f"{self.reimb_a},{self.reimb_b}",
            amount="230.00",
        )
        self.assertEqual(response.status_code, 302, response.get_data(as_text=True))
        with _db() as db:
            invoice = db.execute(
                "select id from invoices where invoice_number = ?",
                ("INV-MERGED-SETTLEMENTS",),
            ).fetchone()
            linked = db.execute(
                "select id, invoice_id from customer_reimbursements where id in (?, ?) order by id",
                (self.reimb_a, self.reimb_b),
            ).fetchall()
        self.assertIsNotNone(invoice)
        self.assertEqual([row["invoice_id"] for row in linked], [invoice["id"], invoice["id"]])

    def test_failed_save_returns_to_the_same_settlement(self):
        response = self._post(
            save_token="invoice-zero-token",
            service_order_id=self.order_a,
            invoice_number="INV-ZERO-SHOULD-FAIL",
            customer_reimbursement_id=str(self.reimb_a),
            amount="0",
        )
        self.assertEqual(response.status_code, 302)
        location = response.headers["Location"]
        self.assertIn(f"customer_reimbursement_id={self.reimb_a}", location)
        self.assertIn("/invoices/new", location)
        followed = self.client.get(location, follow_redirects=True)
        page = followed.get_data(as_text=True)
        self.assertIn("发票金额必须大于 0", page)
        self.assertNotIn("请从审核通过的工单结算生成发票。", page)
