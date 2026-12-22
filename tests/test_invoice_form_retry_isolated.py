"""Invoice form controls and failed-save recovery without a database or production access."""
import inspect
import os
import threading
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from flask import Flask, abort, flash, g, redirect, render_template, request, url_for
from jinja2 import ChoiceLoader, DictLoader
from werkzeug.serving import make_server

from invoice_tool.invoices.editor_routes import register_invoice_editor_routes
from invoice_tool.invoices.forms import invoice_items_from_form

ROOT = Path(__file__).resolve().parents[1]
PROJECTS = [{"id": 1, "name": "Labor", "tax_rate": 0, "default_amount": 0},
            {"id": 2, "name": "Travel", "tax_rate": 0, "default_amount": 10}]
CLIENT = {"id": 1, "client_number": "CL", "name": "Test", "payment_term_id": None}
ORDER = {"id": 1, "order_number": "SO", "client_id": 1, "client_name": "Site",
         "client_order_number": "PO", "start_date": "2026-11-01"}
INVOICE = {"id": 1, "invoice_number": "INV-1", "client_id": 1, "service_order_id": 1,
           "created_by": 1, "status": "draft", "issue_date": "2026-12-21",
           "due_date": "2027-01-21", "currency": "USD", "notes": "test"}
ITEMS = [{"project_id": 1, "amount": 230, "tax_rate": 0, "description": "Labor"}]


class FakeDB:
    def execute(self, sql, params=()):
        if "from clients" in sql:
            rows = [CLIENT]
        elif "from service_orders" in sql:
            rows = [ORDER]
        elif "from projects" in sql:
            rows = PROJECTS if not params or "invoice_items" in sql else [p for p in PROJECTS if str(p["id"]) == str(params[0])]
        elif "from payment_terms" in sql:
            rows = []
        else:
            raise AssertionError(sql)
        return SimpleNamespace(fetchall=lambda: rows, fetchone=lambda: next(iter(rows), None))

    def rollback(self):
        pass

    def commit(self):
        pass


def make_app():
    app = Flask(__name__, template_folder=str(ROOT / "templates"), static_folder=str(ROOT / "static"))
    app.secret_key = "test-only"
    app.jinja_loader = ChoiceLoader([DictLoader({"base.html": """
       <html><head>{% block head %}{% endblock %}
       <link rel="stylesheet" href="/static/styles.css"><link rel="stylesheet" href="/static/system-grid.css">
       </head><body>{% for category, message in get_flashed_messages(with_categories=true) %}<p>{{ message }}</p>{% endfor %}
       {% block content %}{% endblock %}
       <script src="/static/vendor/tabulator/tabulator.min.js"></script><script src="/static/system-grid.js"></script>
       </body></html>"""}), app.jinja_loader])
    app.context_processor(lambda: {"app_version": "test"})
    database = FakeDB()
    saved = []

    def save(*args, **kwargs):
        rows = invoice_items_from_form(db=lambda: database, request=request, to_float=float)
        saved[:] = rows
        return 1

    def seed_user():
        g.user = {"id": 1, "role": "finance"}

    app.before_request(seed_user)
    values = dict(IntegrityError=RuntimeError, abort=abort, calculate_payment_due_date=lambda *_: date(2027, 1, 21),
                  can_create_invoice=lambda: True, claim_invoice_save_token=lambda *_: True,
                  create_invoice_from_form=save, customer_reimbursement_invoice_items=lambda _: ITEMS,
                  app_today=lambda: date(2026, 12, 21), db=lambda: database, flash=flash, g=g,
                  get_invoice_attachments=lambda _: [], is_external_user=lambda: False, is_manager=lambda: False,
                  load_invoice=lambda _: (INVOICE, CLIENT, ITEMS), log_action=lambda *_: None,
                  login_required=lambda f: f, next_invoice_number=lambda: "INV-NEW",
                  payment_term_rows=lambda: [], redirect=redirect, render_template=render_template, request=request,
                  require_customer_reimbursement=lambda _: ({"id": 9, "status": "approved", "invoice_id": None}, ORDER),
                  require_service_order=lambda _: ORDER, require_service_order_start_date=lambda _: None,
                  secrets=SimpleNamespace(token_urlsafe=lambda _: "token"), service_order_active_invoice=lambda _: None,
                  update_invoice_from_form=save, uploaded_attachments_from_request=lambda: [],
                  url_for=url_for, validate_attachment_uploads=lambda *_: True)
    register_invoice_editor_routes(app, **{
        name: (lambda v=values[name.removeprefix("_cb_resolve_")]: v)
        for name in inspect.signature(register_invoice_editor_routes).parameters if name != "app"
    })
    app.add_url_rule("/saved/<int:invoice_id>", "invoice_detail", lambda invoice_id: "saved")
    app.add_url_rule("/delete/<int:invoice_id>", "delete_invoice", lambda invoice_id: "")
    return app, saved


class InvoiceRetryTest(unittest.TestCase):
    def test_new_and_edit_validation_keep_submitted_rows_and_dates(self):
        app, saved = make_app()
        data = {"project_id": ["1", ""], "amount": ["230", "37.50"],
                "item_description": ["Labor", ""], "item_tax_rate": ["0", "0"],
                "notes": "", "invoice_number": "INV-1", "client_id": "1", "service_order_id": "1",
                "issue_date": "2026-12-21", "due_date": "2027-02-10", "currency": "USD",
                "customer_reimbursement_id": "9", "save_token": "token"}
        for path in ("/invoices/new", "/invoices/1/edit"):
            with self.subTest(path=path):
                response = app.test_client().post(path, data=data)
                self.assertEqual(response.status_code, 200)
                body = response.get_data(as_text=True)
                self.assertIn("第 2 行", body)
                self.assertIn('value="37.50"', body)
                self.assertIn('value="2027-02-10"', body)
                self.assertIn('value="1" data-tax="0" data-amount="0" selected', body)
                self.assertEqual(saved, [])
        data["project_id"][1] = "2"
        self.assertEqual(app.test_client().post("/invoices/1/edit", data=data).status_code, 302)
        self.assertEqual([row[1] for row in saved], [230, 37.5])

    def test_visible_dropdown_and_save_for_new_and_edit(self):
        from playwright.sync_api import sync_playwright
        app, saved = make_app()
        server = make_server("127.0.0.1", 0, app)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=True, executable_path=os.environ.get("INVOICE_TEST_CHROMIUM"))
                for path in ("/invoices/1/edit", "/invoices/new?customer_reimbursement_id=9"):
                    page = browser.new_page(viewport={"width": 850, "height": 700})
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    page.goto(f"http://127.0.0.1:{server.server_port}{path}")
                    page.click("#addLine")
                    added = page.locator("#items .item-row").last
                    self.assertTrue(added.locator("select").is_visible())
                    self.assertEqual(added.locator("select option").count(), 3)
                    added.locator("[name=amount]").fill("37.50")
                    page.click("[data-invoice-submit]")
                    self.assertEqual(added.locator("[name=amount]").input_value(), "37.50")
                    self.assertIn("请选择", page.locator("#invoiceLiveTotal").inner_text())
                    added.locator("select").select_option("2")
                    added.locator("[name=amount]").fill("37.50")
                    self.assertIn("$267.50", page.locator("#invoiceLiveTotal").inner_text())
                    page.click("[data-invoice-submit]")
                    page.wait_for_url("**/saved/1")
                    self.assertEqual([row[1] for row in saved], [230, 37.5])
                    self.assertEqual(errors, [])
                    page.close()
                browser.close()
        finally:
            server.shutdown()
            thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
