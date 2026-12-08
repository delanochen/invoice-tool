import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

from flask import Flask, g
from werkzeug.exceptions import Forbidden

from employee_finance import (
    PAYMENT_STATUS_LABELS,
    _csv_value,
    _can_view_all_payments,
    _require_payment_access,
    payment_amounts,
    payment_transition_target,
)


ROOT = Path(__file__).resolve().parent


class EmployeeFinanceDomainTest(unittest.TestCase):
    def test_csv_value_accepts_english_and_chinese_headings(self):
        self.assertEqual(_csv_value({"account_name": " Operating "}, "account_name", "账户名称"), "Operating")
        self.assertEqual(_csv_value({"账户名称": "运营账户"}, "account_name", "账户名称"), "运营账户")
        self.assertEqual(_csv_value({}, "currency", "币种", default="USD"), "USD")

    def test_payment_visibility_is_self_only_for_employee(self):
        app = Flask(__name__)
        with app.test_request_context():
            g.user = {"id": 7, "role": "employee"}
            api = {"normalized_role": lambda: g.user["role"]}
            self.assertFalse(_can_view_all_payments(api))
            _require_payment_access(api, {"employee_id": 7})
            with self.assertRaises(Forbidden):
                _require_payment_access(api, {"employee_id": 8})

    def test_management_roles_can_view_all_employee_payments(self):
        app = Flask(__name__)
        for role in ("admin", "finance", "manager"):
            with app.test_request_context():
                g.user = {"id": 7, "role": role}
                api = {"normalized_role": lambda: g.user["role"]}
                self.assertTrue(_can_view_all_payments(api))
                _require_payment_access(api, {"employee_id": 8})

    def test_payment_amount_formula(self):
        self.assertEqual(
            payment_amounts("1000.005", "125.00", "-25.25"),
            (Decimal("1000.01"), Decimal("125.00"), Decimal("-25.25"), Decimal("849.76")),
        )

    def test_payment_amount_cannot_be_negative(self):
        with self.assertRaisesRegex(ValueError, "实付金额"):
            payment_amounts("10", "20", "0")
        with self.assertRaisesRegex(ValueError, "不能为负数"):
            payment_amounts("-1", "0", "0")

    def test_required_happy_path_is_explicit(self):
        steps = [
            ("draft", "submit", "pending_review"),
            ("pending_review", "approve", "approved"),
            ("approved", "ready", "pending_payment"),
            ("pending_payment", "mark_paid", "paid"),
            ("paid", "reconcile", "reconciled"),
        ]
        for source, action, target in steps:
            self.assertEqual(payment_transition_target(source, action), target)

    def test_exception_states_are_explicit(self):
        self.assertEqual(payment_transition_target("pending_review", "reject"), "rejected")
        self.assertEqual(payment_transition_target("pending_payment", "fail"), "payment_failed")
        self.assertEqual(payment_transition_target("payment_failed", "retry"), "pending_payment")
        self.assertIsNone(payment_transition_target("draft", "mark_paid"))
        self.assertEqual(
            set(PAYMENT_STATUS_LABELS),
            {"draft", "pending_review", "approved", "pending_payment", "paid", "reconciled",
             "rejected", "cancelled", "payment_failed"},
        )


class PostgreSQLFinanceMigrationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = (ROOT / "migrations" / "postgresql" / "0285-employee-finance-assets.sql").read_text(encoding="utf-8")

    def test_all_required_tables_are_in_one_postgresql_migration(self):
        for table in (
            "employee_payment_orders", "payment_order_sources", "payment_order_events",
            "employee_advances", "employee_advance_applications", "bank_accounts",
            "bank_transactions", "employee_salary_agreements", "assets", "asset_events", "asset_photos",
        ):
            self.assertIn(f"CREATE TABLE IF NOT EXISTS {table}", self.sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS attachment_stored_filename", self.sql)

    def test_advance_balance_is_derived_not_mutable(self):
        advance_block = self.sql.split("CREATE TABLE IF NOT EXISTS employee_advances", 1)[1].split(";", 1)[0]
        self.assertNotIn("remaining_balance", advance_block)
        self.assertNotIn("applied_balance", advance_block)
        self.assertIn("entry_type IN ('application','reversal')", self.sql)
        self.assertIn("amount numeric(14,2) NOT NULL CHECK (amount <> 0)", self.sql)

    def test_bank_evidence_is_separate_and_future_sync_fields_exist(self):
        transaction_block = self.sql.split("CREATE TABLE IF NOT EXISTS bank_transactions", 1)[1].split(";", 1)[0]
        self.assertIn("matched_payment_order_id", transaction_block)
        self.assertIn("external_transaction_id", transaction_block)
        self.assertIn("sync_source", transaction_block)
        self.assertIn("sync_status", transaction_block)
        self.assertIn("matched_payment_order_id bigint UNIQUE", transaction_block)

    def test_asset_qr_identity_is_stable(self):
        asset_block = self.sql.split("CREATE TABLE IF NOT EXISTS assets", 1)[1].split(";", 1)[0]
        self.assertIn("stable_id text NOT NULL UNIQUE", asset_block)
        module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn('url_for("asset_by_stable_id", stable_id=asset["stable_id"])', module)
        self.assertNotIn('url_for("asset_by_stable_id", employee', module)

    def test_employee_self_service_permission_is_seeded(self):
        self.assertIn("('employee','employee_payments',1", self.sql)
        self.assertIn("('employee','employee_payments','view',1", self.sql)
        module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn('clauses.append("p.employee_id=?")', module)
        self.assertIn('payment["employee_id"] != g.user["id"]', module)
        self.assertIn('method_labels=PAYMENT_METHOD_LABELS, can_view_all=can_view_all', module)
        template = (ROOT / "templates" / "employee_payments.html").read_text(encoding="utf-8")
        self.assertIn('{% if can_view_all %}<label class="erp-field">员工', template)
        self.assertIn("{% if has_action_permission('employee_payments','create') %}", template)
        runner = (ROOT / "scripts" / "upgrade_postgresql_0285.py").read_text(encoding="utf-8")
        self.assertIn('employee_payments\' and is_enabled=1', runner)
        self.assertIn('f"{len(TABLES)}|1|1|1"', runner)

    def test_payment_orders_have_only_salary_and_expense_categories(self):
        self.assertIn("payment_type IN ('salary','expense')", self.sql)
        module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn('"salary": "工资", "expense": "员工报销"', module)
        self.assertNotIn('"bonus": "奖金"', module)
        self.assertIn('payment_type="salary"', module)

    def test_consolidation_migration_backfills_approved_expenses(self):
        sql = (ROOT / "migrations" / "postgresql" / "0286-payment-order-consolidation.sql").read_text(encoding="utf-8")
        self.assertIn("SET payment_type = 'salary'", sql)
        self.assertIn("CHECK (payment_type IN ('salary','expense'))", sql)
        self.assertIn("FROM expenses", sql)
        self.assertIn("expenses.status = 'approved'", sql)
        self.assertIn("'expense:' || expenses.id::text", sql)
        self.assertIn("payment_order_sources", sql)
        self.assertIn("payment_order_events", sql)
        self.assertIn("expenses.payout_status = 'paid' THEN 'paid'", sql)
        self.assertIn("postgresql_0286_payment_order_consolidation", sql)
        runner = (ROOT / "scripts" / "upgrade_postgresql_0286.py").read_text(encoding="utf-8")
        self.assertIn('result.stdout.strip() == "1|1"', runner)

    def test_expense_approval_is_the_only_payment_order_entry_point(self):
        app_source = (ROOT / "app.py").read_text(encoding="utf-8")
        approval = (ROOT / "invoice_tool/employee_expenses/expense_approval_routes.py").read_text(encoding="utf-8")
        self.assertIn("ensure_expense_payment_order", approval)
        processing = (ROOT / "invoice_tool/employee_expenses/expense_reset_routes.py").read_text(encoding="utf-8")
        self.assertNotIn('action == "reimburse"', processing)
        self.assertNotIn('action == "reset_payout"', processing)
        template = (ROOT / "templates" / "expense_processing.html").read_text(encoding="utf-8")
        self.assertNotIn('value="reimburse"', template)
        payment_module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn('"报销付款已发放"', payment_module)
        self.assertIn('api["notify_expense_participants"]', payment_module)
        self.assertIn("def cancel_expense_payment_order", payment_module)
        self.assertIn("_reverse_advance_application(api, payment)", payment_module)
        self.assertIn("update payment_order_sources set source_number=?,amount=?", payment_module)

    def test_finance_entry_pages_use_erp_shell_and_working_dialogs(self):
        for filename in ("bank_accounts.html", "bank_transactions.html", "employee_advances.html", "employee_payments.html"):
            template = (ROOT / "templates" / filename).read_text(encoding="utf-8")
            self.assertIn('class="erp-app"', template)
            self.assertIn('class="erp-toolbar no-print"', template)
            self.assertIn('class="erp-body"', template)
            self.assertIn("modal-forms.js", template)
        accounts = (ROOT / "templates" / "bank_accounts.html").read_text(encoding="utf-8")
        self.assertIn("CSV 导入", accounts)
        self.assertIn("确认初始化", accounts)
        transactions = (ROOT / "templates" / "bank_transactions.html").read_text(encoding="utf-8")
        self.assertIn("手工录入", transactions)
        self.assertIn("下载银行流水导入模板", transactions)

    def test_bank_initialization_migration_is_additive_and_deployed(self):
        sql = (ROOT / "migrations" / "postgresql" / "0287-bank-account-initialization.sql").read_text(encoding="utf-8")
        for column in ("opening_balance_date", "initialized_at", "initialized_by"):
            self.assertIn(f"ADD COLUMN IF NOT EXISTS {column}", sql)
        runner = (ROOT / "scripts" / "upgrade_postgresql_0287.py").read_text(encoding="utf-8")
        self.assertIn('result.stdout.strip() == "3|1"', runner)
        deploy = (ROOT / "scripts" / "debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0287.py", deploy)

    def test_bank_import_and_advance_create_routes_are_exposed(self):
        module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn('action == "import"', module)
        self.assertIn('def initialize_bank_account(account_id):', module)
        self.assertIn('def bank_account_import_template():', module)
        self.assertIn('def bank_transaction_import_template():', module)
        self.assertIn('if not purpose: raise ValueError("借款用途不能为空。")', module)


    def test_payment_number_uses_one_prefix_per_type(self):
        """v0.1.343：工资 SL-、员工报销 ER-，各自独立流水池。

        以前两类共用 EP- 前缀 + 同一流水池（工资 EP-2609-0001~0007、报销接着
        0008 往下排），0286 迁移还留下第三种 EP-MIG-EXP-<id> 格式，光看单号
        分不清业务类型。详细回归见 test_payment_number_prefixes.py。
        """
        module = (ROOT / "employee_finance.py").read_text(encoding="utf-8")
        self.assertIn("PAYMENT_NUMBER_PREFIXES", module)
        self.assertIn('"salary": "SL"', module)
        self.assertIn('"expense": "ER"', module)
        self.assertIn("PAYMENT_NUMBER_PREFIXES[payment_type]", module)
        self.assertNotIn('_next_number(api, "EP", "employee_payment_orders"', module)

    def test_payment_number_migration_is_additive_and_deployed(self):
        sql = (ROOT / "migrations" / "postgresql" / "0289-payment-number-prefixes.sql").read_text(encoding="utf-8")
        self.assertIn("WHEN 'salary' THEN 'SL'", sql)
        self.assertIn("ELSE 'ER'", sql)
        self.assertIn("postgresql_0289_payment_number_prefixes", sql)
        runner = (ROOT / "scripts" / "upgrade_postgresql_0289.py").read_text(encoding="utf-8")
        self.assertIn("postgresql_0289_payment_number_prefixes", runner)
        deploy = (ROOT / "scripts" / "debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0289.py", deploy)


class _DecimalSafeConnection:
    """sqlite 不接受 Decimal；生产 PostgreSQL 接受。测试里统一转字符串。"""

    def __init__(self, connection):
        self._connection = connection

    def execute(self, sql, params=()):
        return self._connection.execute(
            sql, tuple(str(value) if isinstance(value, Decimal) else value for value in params)
        )

    def commit(self):
        return self._connection.commit()

    def rollback(self):
        return self._connection.rollback()


class SalaryAgreementEditDeleteRoutesTest(unittest.TestCase):
    """线下约定工资的编辑 / 删除（0.1.634）。

    用 sqlite 内存库直接挂真实路由：编辑改金额/生效期/状态并拦重叠；删除在
    已生成过 offline_salary 付款单时拒绝，未引用时真删。
    """

    def setUp(self):
        import sqlite3
        from functools import wraps

        from employee_finance import register_employee_finance_routes

        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        db = _DecimalSafeConnection(self.conn)
        self.conn.executescript(
            """
            create table employee_salary_agreements(
                id integer primary key autoincrement, employee_id integer, amount numeric,
                currency text, effective_from text, effective_to text,
                replaces_system_payroll integer, notes text, is_active integer,
                created_by integer, created_at text, updated_at text);
            create table employee_payment_orders(
                id integer primary key autoincrement, payment_number text,
                source_type text, source_id integer);
            """
        )
        self.conn.execute(
            "insert into employee_salary_agreements(employee_id,amount,currency,effective_from,"
            "effective_to,replaces_system_payroll,notes,is_active,created_by,created_at,updated_at)"
            " values(42,460,'USD','2026-12-01','2026-12-12',1,'',1,2,'x','x')"
        )
        self.conn.commit()

        app = Flask(__name__)
        app.secret_key = "test"

        def login_required(fn):
            @wraps(fn)
            def wrapper(*args, **kwargs):
                g.user = {"id": 2, "role": "admin"}
                return fn(*args, **kwargs)
            return wrapper

        self.logs = []
        register_employee_finance_routes(app, {
            "login_required": login_required,
            "db": lambda: db,
            "has_action_permission": lambda *args, **kwargs: True,
            "normalized_role": lambda: "admin",
            "now": lambda: "2026-12-08T10:00:00-06:00",
            "log_action": lambda *args: self.logs.append(args),
            "app_today": lambda: date(2026, 12, 8),
        })
        self.client = app.test_client()

    def _row(self, agreement_id=1):
        return self.conn.execute(
            "select * from employee_salary_agreements where id=?", (agreement_id,)
        ).fetchone()

    def test_edit_updates_amount_period_state_and_logs(self):
        response = self.client.post("/employee-payments/salary-agreements/1/edit", data={
            "amount": "520.00", "effective_from": "2026-12-01", "effective_to": "2026-12-31",
            "replaces_system_payroll": "1", "is_active": "1", "notes": "调薪",
        })
        self.assertEqual(response.status_code, 302)
        row = self._row()
        self.assertEqual(Decimal(str(row["amount"])), Decimal("520"))
        self.assertEqual(row["effective_to"], "2026-12-31")
        self.assertEqual(row["notes"], "调薪")
        self.assertTrue(any(entry[0] == "update" for entry in self.logs))

    def test_edit_rejects_overlapping_active_agreement(self):
        self.conn.execute(
            "insert into employee_salary_agreements(employee_id,amount,currency,effective_from,"
            "effective_to,replaces_system_payroll,notes,is_active,created_by,created_at,updated_at)"
            " values(42,300,'USD','2027-01-01',null,0,'',1,2,'x','x')"
        )
        self.conn.commit()
        self.client.post("/employee-payments/salary-agreements/1/edit", data={
            "amount": "460", "effective_from": "2026-12-01", "effective_to": "2027-01-15",
            "replaces_system_payroll": "1", "is_active": "1", "notes": "",
        })
        self.assertEqual(self._row()["effective_to"], "2026-12-12")

    def test_delete_is_blocked_when_agreement_already_generated_a_payment(self):
        self.conn.execute(
            "insert into employee_payment_orders(payment_number,source_type,source_id)"
            " values('SL-2612-0017','offline_salary',1)"
        )
        self.conn.commit()
        self.client.post("/employee-payments/salary-agreements/1/delete")
        self.assertIsNotNone(self._row())

    def test_delete_removes_unreferenced_agreement(self):
        self.client.post("/employee-payments/salary-agreements/1/delete")
        self.assertIsNone(self._row())
        self.assertTrue(any(entry[0] == "delete" for entry in self.logs))


if __name__ == "__main__":
    unittest.main()
