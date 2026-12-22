"""Invoice deduction lines: validation, totals, PDF text, and settlement sync."""

import re
import unittest
from decimal import Decimal
from io import BytesIO

from invoice_tool.invoices.forms import invoice_items_from_form, line_tax_rate
from invoice_tool.invoices.pdf import render_invoice_pdf
from invoice_tool.invoices.settlement_sync import sync_revised_settlement_invoice
from invoice_tool.invoices.totals import invoice_totals
from invoice_tool.presentation.formatting import money


def _request(lists):
    class Form:
        def getlist(self, name):
            return list(lists.get(name, []))

    class Request:
        def __init__(self):
            self.form = Form()

    return Request()


class _ProjectDB:
    def execute(self, _sql, _params=()):
        return self

    def fetchone(self):
        return {"id": 4, "name": "Labor", "tax_rate": 8}


class DeductionFormTest(unittest.TestCase):
    def _rows(self, **lists):
        return invoice_items_from_form(db=lambda: _ProjectDB(), request=_request(lists), to_float=float)

    def test_positive_and_negative_lines_are_kept(self):
        rows = self._rows(project_id=["4", "4"], amount=["230.00", "-15.50"], item_description=["Labor", "Chargeback"])
        self.assertEqual([row[1] for row in rows], [230.0, -15.5])
        self.assertEqual(rows[1][2], "Chargeback")
        self.assertEqual(line_tax_rate(rows[0][0], rows[0][1]), 8)
        self.assertEqual(line_tax_rate(rows[1][0], rows[1][1]), 0)

    def test_zero_line_beside_a_charge_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "发票明细金额不能为 0"):
            self._rows(project_id=["4", "4"], amount=["230", "0"])

    def test_only_a_zero_line_keeps_the_positive_total_error(self):
        with self.assertRaisesRegex(ValueError, "发票金额必须大于 0"):
            self._rows(project_id=["4"], amount=["0"])

    def test_nonzero_unselected_line_is_not_silently_dropped(self):
        with self.assertRaisesRegex(ValueError, "第 2 行"):
            self._rows(project_id=["4", ""], amount=["230", "37.50"])

    def test_misaligned_fields_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "发票明细不完整"):
            self._rows(project_id=["4"], amount=["230", "37.50"])

    def test_non_positive_total_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "发票金额必须大于 0"):
            self._rows(project_id=["4", "4"], amount=["10", "-10"])


class DeductionTotalsTest(unittest.TestCase):
    def test_negative_line_reduces_subtotal_tax_and_total(self):
        class Database:
            def execute(self, _sql, _params=()):
                return self

            def fetchall(self):
                return [{"amount": "1000.00", "tax_rate": "10"}, {"amount": "-150.00", "tax_rate": "0"}]

        self.assertEqual(
            invoice_totals(1, db=lambda: Database()),
            {"subtotal": 850.0, "tax": 100.0, "total": 950.0},
        )


class _Page:
    def __init__(self):
        self.left = []
        self.right = []

    def drawString(self, _x, _y, text):
        self.left.append(str(text))

    def drawRightString(self, _x, _y, text):
        self.right.append(str(text))

    def save(self):
        return None

    def __getattr__(self, _name):
        def _method(*_args, **_kwargs):
            return None

        return _method


class _Canvas:
    page = None

    def Canvas(self, *_args, **_kwargs):
        return self.page


class _Metrics:
    def registerFont(self, _font):
        return None

    @staticmethod
    def stringWidth(text, _font, size):
        return len(str(text)) * float(size) * 0.5


class _Colors:
    black = "black"

    @staticmethod
    def HexColor(_value):
        return "color"


class DeductionPdfTest(unittest.TestCase):
    def _render(self, description):
        page = _Page()
        canvas = _Canvas()
        canvas.page = page
        render_invoice_pdf(
            {"id": 7, "invoice_number": "INV-DED", "issue_date": "2026-11-30", "due_date": "2026-12-30", "currency": "USD", "notes": "Thank you."},
            {"name": "North Client", "address": "1 Test St", "country": "US"},
            [
                {"description": "Technical Services", "amount": 2300, "tax_rate": 0},
                {"description": description, "amount": -1500, "tax_rate": 0},
            ],
            A4=(595, 842),
            BytesIO=BytesIO,
            UnicodeCIDFont=lambda _name: object(),
            canvas=canvas,
            colors=_Colors,
            get_company_profile=lambda: {"name": "Prasinos Power LLC", "address": "Austin", "tax_note": "Tax note"},
            get_invoice_terms=lambda: "Due on receipt",
            get_payment_instructions=lambda: {
                "method": "Wire", "beneficiary": "Prasinos Power LLC", "bank_name": "Test Bank",
                "account_number": "000", "routing_number": "111", "swift_bic": "TESTUS00",
            },
            invoice_service_order=lambda _invoice: {"client_order_number": "PO-1", "order_number": "SO-1"},
            invoice_totals=lambda _invoice_id: {"subtotal": 800, "tax": 0, "total": 800},
            money=money,
            pdf_text=lambda value: "" if value is None else str(value),
            pdfmetrics=_Metrics(),
            invoice_linked_orders=lambda _invoice: [],
        )
        return page

    def test_english_pdf_draws_the_signed_deduction_and_stays_english(self):
        page = self._render("Customer chargeback")
        drawn = "\n".join(page.left + page.right)
        self.assertIn("$-1,500.00", page.right)
        self.assertIn("$800.00", page.right)
        for label in ("INVOICE", "Bill To", "Description", "Amount Due", "Subtotal", "Tax"):
            self.assertIn(label, drawn)
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", drawn))

    def test_user_entered_chinese_reason_is_the_only_chinese_text(self):
        page = self._render("客户扣款")
        drawn = "\n".join(page.left + page.right)
        self.assertIn("客户扣款", drawn)
        self.assertIn("$-1,500.00", page.right)
        without_reason = drawn.replace("客户扣款", "")
        self.assertIsNone(re.search(r"[\u4e00-\u9fff]", without_reason))


class _Result:
    def __init__(self, one=None, many=None):
        self.one = one
        self.many = many if many is not None else ([] if one is None else [one])

    def fetchone(self):
        return self.one

    def fetchall(self):
        return self.many


class _SyncConnection:
    dialect = "postgresql"

    def __init__(self, items, links):
        self.items = items
        self.links = links

    def execute(self, sql, params=()):
        if sql.startswith("select * from invoices"):
            return _Result({"id": 1, "status": "completed", "paid_at": None})
        if sql.startswith("select * from invoice_orders"):
            return _Result(many=[row for row in self.links if row["released_at"] is None])
        if "sum(amount)" in sql:
            total = sum(float(row["amount"]) for row in self.items if float(row["amount"]) >= 0)
            return _Result({"total": total})
        if sql.startswith("select * from invoice_items"):
            return _Result(many=list(self.items))
        if sql.startswith("update invoice_items set amount"):
            amount, item_id = params
            for row in self.items:
                if row["id"] == item_id:
                    row["amount"] = amount
            return _Result()
        if sql.startswith("update invoice_orders"):
            reimbursement_id, amount_cents, link_id = params
            for row in self.links:
                if row["id"] == link_id:
                    row["customer_reimbursement_id"] = reimbursement_id
                    row["amount_cents"] = amount_cents
            return _Result()
        if "posting_events" in sql:
            return _Result(None)
        raise AssertionError(sql)


class SettlementDeductionSyncTest(unittest.TestCase):
    def _api(self, connection):
        def items(reimbursement):
            return [{"project_id": 7, "amount": float(reimbursement["total_amount"]), "tax_rate": 0}]

        return {
            "db": lambda: connection,
            "accounting_base_enabled": lambda: False,
            "customer_reimbursement_invoice_items": items,
        }

    def _rows(self):
        return (
            [
                {"id": 1, "project_id": 7, "amount": 230, "tax_rate": 0, "description": "Labor"},
                {"id": 2, "project_id": 7, "amount": -15, "tax_rate": 0, "description": "Chargeback"},
            ],
            [
                {"id": 10, "service_order_id": 4, "amount_cents": 15000, "customer_reimbursement_id": 1, "released_at": None},
                {"id": 11, "service_order_id": 5, "amount_cents": 8000, "customer_reimbursement_id": 2, "released_at": None},
            ],
        )

    def test_revision_updates_the_settlement_line_and_keeps_the_deduction(self):
        items, links = self._rows()
        connection = _SyncConnection(items, links)
        sync_revised_settlement_invoice(
            self._api(connection),
            {"id": 1},
            {"id": 1, "service_order_id": 4, "total_amount": 150},
            {"id": 9, "service_order_id": 4, "total_amount": 160},
        )
        self.assertEqual(items[0]["amount"], 240)
        self.assertEqual(items[1]["amount"], -15)
        self.assertEqual(items[1]["description"], "Chargeback")
        self.assertEqual(links[0]["amount_cents"], 16000)
        self.assertEqual(links[0]["customer_reimbursement_id"], 9)
        self.assertEqual(links[1]["amount_cents"], 8000)

    def test_same_project_deduction_is_not_a_duplicate_settlement_line(self):
        items, links = self._rows()
        items[1]["project_id"] = 7
        sync_revised_settlement_invoice(
            self._api(_SyncConnection(items, links)),
            {"id": 1},
            {"id": 1, "service_order_id": 4, "total_amount": Decimal("150.00")},
            {"id": 9, "service_order_id": 4, "total_amount": Decimal("150.00")},
        )
        self.assertEqual(items[1]["amount"], -15)
        self.assertEqual(links[0]["amount_cents"], 15000)

    def test_amount_mismatch_still_fails_when_settlement_lines_do_not_match(self):
        items, links = self._rows()
        items[0]["amount"] = 200
        with self.assertRaisesRegex(ValueError, "金额不一致"):
            sync_revised_settlement_invoice(
                self._api(_SyncConnection(items, links)),
                {"id": 1},
                {"id": 1, "service_order_id": 4, "total_amount": 150},
                {"id": 9, "service_order_id": 4, "total_amount": 160},
            )
        self.assertEqual(items[1]["amount"], -15)


if __name__ == "__main__":
    unittest.main()
