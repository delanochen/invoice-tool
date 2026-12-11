"""Expanded US GAAP chart, statements, account maintenance, and bank CSV import."""
import unittest
from datetime import date
from decimal import Decimal
from io import BytesIO
from pathlib import Path

import app as app_module
import tests_pg
from database import PostgreSQLConnection
from invoice_tool.accounting import (
    EventKey,
    FinancialReportService,
    OpeningBalanceService,
    PostingLine,
    PostingService,
)
from invoice_tool.accounting.chart import (
    ORIGINAL_ACCOUNT_CODES,
    STANDARD_ACCOUNTS,
    ChartAccountError,
    create_account,
    ensure_standard_accounts,
    list_accounts,
    statement_section,
    update_account,
)
from invoice_tool.banking.csv_import import parse_bank_transaction_csv


ROOT = Path(__file__).resolve().parents[1]
ZERO = Decimal("0")


class ChartClassificationTest(unittest.TestCase):
    def test_sections_and_original_codes_stay_put(self):
        self.assertEqual(statement_section("4000", "revenue"), "revenue")
        self.assertEqual(statement_section("4100", "revenue"), "revenue")
        self.assertEqual(statement_section("5010", "expense"), "cogs")
        self.assertEqual(statement_section("5000", "expense"), "operating")
        self.assertEqual(statement_section("5100", "expense"), "operating")
        self.assertEqual(statement_section("6010", "expense"), "operating")
        self.assertEqual(statement_section("1590", "asset"), "asset")
        self.assertEqual(statement_section("3200", "equity"), "equity")
        codes = [account.code for account in STANDARD_ACCOUNTS]
        self.assertEqual(len(codes), len(set(codes)))
        self.assertTrue(set(ORIGINAL_ACCOUNT_CODES).isdisjoint(codes))
        contra = {account.code: account for account in STANDARD_ACCOUNTS}
        self.assertTrue(contra["1590"].is_contra)
        self.assertEqual(contra["1590"].normal_balance, "credit")
        self.assertTrue(contra["3200"].is_contra)
        self.assertEqual(contra["3200"].normal_balance, "debit")

    def test_migration_is_additive_and_lists_every_new_account(self):
        sql = (ROOT / "migrations/postgresql/0333-gaap-chart-of-accounts.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("ADD COLUMN IF NOT EXISTS is_contra", sql)
        self.assertIn("ON CONFLICT (account_code) DO NOTHING", sql)
        self.assertIn("last_four = '2909'", sql)
        self.assertIn("last_four = '0519'", sql)
        self.assertNotIn("DELETE FROM", sql.upper())
        self.assertNotIn("TRUNCATE", sql.upper())
        for code in ORIGINAL_ACCOUNT_CODES:
            self.assertNotIn(f"('{code}'", sql)
        for account in STANDARD_ACCOUNTS:
            self.assertIn(f"('{account.code}'", sql)
            escaped = account.name.replace("'", "''")
            self.assertIn(escaped, sql)
        deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0333.py", deploy)


class ChartAndStatementTest(unittest.TestCase):
    def setUp(self):
        self.db = PostgreSQLConnection()
        self.db.execute(
            "insert into settings(key,value) values('accounting_base_enabled','1') "
            "on conflict(key) do update set value='1'"
        )
        self.db.execute(
            "insert into accounts(account_code,account_name,account_type,normal_balance) "
            "values('1000','Bank','asset','debit')"
        )
        self.db.execute(
            "insert into accounting_periods(period_start,period_end,status) "
            "values('2026-10-01','2026-10-31','open')"
        )
        ensure_standard_accounts(self.db)
        self.assertEqual(ensure_standard_accounts(self.db), 0)
        present = {
            row["account_code"]
            for row in self.db.execute("select account_code from accounts").fetchall()
        }
        self.assertTrue({account.code for account in STANDARD_ACCOUNTS} <= present)
        bank = self.db.execute(
            "select account_name from accounts where account_code='1000'"
        ).fetchone()
        self.assertEqual(bank["account_name"], "Bank")
        self.actor_id = self.db.execute(
            "insert into users(name,email,password_hash,role,created_at) "
            "values('GAAP Tester','gaap-chart@example.invalid','x','admin',"
            "CURRENT_TIMESTAMP::text)"
        ).lastrowid
        self.posting = PostingService(self.db)
        self._post(1, "2026-10-02", ("1010", "1000", "debit"), ("3100", "1000", "credit"))
        self._post(2, "2026-10-03", ("3200", "100", "debit"), ("1010", "100", "credit"))
        self._post(3, "2026-10-04", ("1010", "500", "debit"), ("4100", "500", "credit"))
        self._post(4, "2026-10-05", ("5010", "200", "debit"), ("1010", "200", "credit"))
        self._post(5, "2026-10-06", ("6010", "80", "debit"), ("1010", "80", "credit"))
        self._post(6, "2026-10-07", ("6950", "50", "debit"), ("1590", "50", "credit"))
        self.reports = FinancialReportService(self.db)

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _post(self, source_id, day, left, right):
        def line(spec):
            code, amount, side = spec
            if side == "debit":
                return PostingLine(code, debit=amount)
            return PostingLine(code, credit=amount)
        self.posting.post_event(
            key=EventKey("gaap_chart", source_id, 1, "gaap.recorded"),
            business_anchor_type="gaap_chart", business_anchor_id=source_id,
            business_date=date.fromisoformat(day), accounting_date=date.fromisoformat(day),
            lines=(line(left), line(right)), actor_id=self.actor_id,
        )

    def test_income_statement_gross_profit_and_net_income(self):
        report = self.reports.income_statement(date_from="2026-10-01", date_to="2026-10-31")
        self.assertEqual(report["revenue_total"], Decimal("500"))
        self.assertEqual(report["direct_cost_total"], Decimal("200"))
        self.assertEqual(report["gross_profit"], Decimal("300"))
        self.assertEqual(report["operating_total"], Decimal("130"))
        self.assertEqual(report["expense_total"], Decimal("330"))
        self.assertEqual(report["net_income"], Decimal("170"))
        self.assertEqual([row["account_code"] for row in report["direct_costs"]], ["5010"])
        self.assertEqual(
            [row["account_code"] for row in report["operating_expenses"]],
            ["6010", "6950"],
        )

    def test_balance_sheet_contra_accounts_and_draw(self):
        report = self.reports.balance_sheet(as_of="2026-10-31")
        assets = {row["account_code"]: row["signed_balance"] for row in report["assets"]}
        equity = {row["account_code"]: row["signed_balance"] for row in report["equity"]}
        self.assertEqual(assets["1010"], Decimal("1120"))
        self.assertEqual(assets["1590"], Decimal("-50"))
        self.assertEqual(equity["3100"], Decimal("1000"))
        self.assertEqual(equity["3200"], Decimal("-100"))
        self.assertEqual(report["asset_total"], Decimal("1070"))
        self.assertEqual(report["liability_total"], ZERO)
        self.assertEqual(report["current_earnings"], Decimal("170"))
        self.assertEqual(report["equity_total"], Decimal("1070"))
        self.assertEqual(report["difference"], ZERO)
        self.assertTrue(report["balanced"])

    def test_opening_balance_accepts_contra_and_new_accounts(self):
        self.db.execute(
            "insert into accounts(account_code,account_name,account_type,normal_balance) "
            "values('3000','Opening Balance Equity','equity','credit')"
        )
        service = OpeningBalanceService(self.db)
        cutover_id = service.create_cutover("2026-10-01", actor_id=self.actor_id)
        equipment = self.db.execute(
            "select id from accounts where account_code='1500'"
        ).fetchone()["id"]
        accumulated = self.db.execute(
            "select id from accounts where account_code='1590'"
        ).fetchone()["id"]
        service.add_line(
            cutover_id, origin_type="asset", origin_id=1500, account_id=equipment,
            amount="1000.00", reason_code="post_cutover_new",
        )
        service.add_line(
            cutover_id, origin_type="asset", origin_id=1590, account_id=accumulated,
            amount="200.00", reason_code="post_cutover_new",
        )
        service.post(cutover_id, actor_id=self.actor_id)
        report = self.reports.balance_sheet(as_of="2026-10-01")
        assets = {row["account_code"]: row["signed_balance"] for row in report["assets"]}
        self.assertEqual(assets["1500"], Decimal("1000"))
        self.assertEqual(assets["1590"], Decimal("-200"))
        self.assertTrue(report["balanced"])

    def test_custom_account_crud_preserves_system_accounts(self):
        created = create_account(
            self.db, code="1890", name="Job Deposits（项目押金）",
            account_type="asset", normal_balance="debit",
        )
        self.assertTrue(created)
        with self.assertRaises(ChartAccountError):
            create_account(
                self.db, code="1891", name="Bad contra",
                account_type="asset", normal_balance="credit", is_contra=False,
            )
        with self.assertRaises(ChartAccountError):
            create_account(
                self.db, code="1000", name="Duplicate bank",
                account_type="asset", normal_balance="debit",
            )
        bank_id = self.db.execute(
            "select id from accounts where account_code='1000'"
        ).fetchone()["id"]
        update_account(
            self.db, bank_id, code="1000", name="Operating Bank（经营银行）",
            account_type="expense", normal_balance="credit", is_contra=True, is_active=False,
        )
        bank = self.db.execute("select * from accounts where id=?", (bank_id,)).fetchone()
        self.assertEqual(bank["account_name"], "Operating Bank（经营银行）")
        self.assertEqual(bank["account_type"], "asset")
        self.assertEqual(bank["account_code"], "1000")
        self.assertTrue(bank["is_active"])
        update_account(
            self.db, created, code="1890", name="Job Deposits（已改名）",
            account_type="asset", normal_balance="debit", is_active=False,
        )
        renamed = self.db.execute(
            "select account_name,is_active from accounts where id=?", (created,)
        ).fetchone()
        self.assertEqual(renamed["account_name"], "Job Deposits（已改名）")
        self.assertFalse(renamed["is_active"])
        self.db.execute("update accounts set is_active=true where id=?", (created,))
        self.posting.post_event(
            key=EventKey("gaap_chart", 90, 1, "gaap.custom"),
            business_anchor_type="gaap_chart", business_anchor_id=90,
            business_date=date(2026, 10, 8), accounting_date=date(2026, 10, 8),
            lines=(
                PostingLine("1890", debit="15"),
                PostingLine("1010", credit="15"),
            ),
            actor_id=self.actor_id,
        )
        update_account(
            self.db, created, code="1899", name="Job Deposits（过账后）",
            account_type="expense", normal_balance="debit", is_active=True,
        )
        locked = self.db.execute(
            "select account_code,account_type,account_name from accounts where id=?",
            (created,),
        ).fetchone()
        self.assertEqual(locked["account_code"], "1890")
        self.assertEqual(locked["account_type"], "asset")
        self.assertEqual(locked["account_name"], "Job Deposits（过账后）")
        listed = {row["account_code"]: row for row in list_accounts(self.db)}
        self.assertIn("1010", listed)
        self.assertTrue(listed["1000"]["protected"])
        self.assertFalse(listed["1890"]["protected"])
        self.assertTrue(listed["1890"]["has_history"])


class ChartUiAndBankImportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY="gaap-chart-ui")
        with cls.app.app_context():
            connection = app_module.db()
            connection.execute(
                "insert into settings(key,value) values('accounting_base_enabled','1') "
                "on conflict(key) do update set value='1'"
            )
            connection.execute(
                "insert into accounting_periods(period_start,period_end,status) "
                "values('2026-10-01','2026-10-31','open')"
            )
            cls.admin_id = connection.execute(
                "insert into users(name,email,password_hash,role,created_at) "
                "values('GAAP Admin','gaap-admin@example.invalid','x','admin',"
                "CURRENT_TIMESTAMP::text)"
            ).lastrowid
            cls.employee_id = connection.execute(
                "insert into users(name,email,password_hash,role,created_at) "
                "values('GAAP Employee','gaap-employee@example.invalid','x','employee',"
                "CURRENT_TIMESTAMP::text)"
            ).lastrowid
            cls.bank_id = connection.execute(
                "insert into bank_accounts(account_name,bank_name,account_type,currency,"
                "last_four,opening_balance,is_active,created_by,created_at,updated_at) "
                "values('Chase-check','Chase','checking','USD','2909',0,1,?,"
                "CURRENT_TIMESTAMP::text,CURRENT_TIMESTAMP::text)",
                (cls.admin_id,),
            ).lastrowid
            connection.commit()

    def login(self, user_id):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = user_id
        return client

    def test_chart_page_creates_and_lists_standard_accounts(self):
        client = self.login(self.admin_id)
        page = client.get("/finance/accounting/accounts")
        self.assertEqual(page.status_code, 200)
        html = page.get_data(as_text=True)
        self.assertIn("会计科目", html)
        self.assertIn("1010", html)
        self.assertIn("3200", html)
        self.assertIn("业主提款", html)
        created = client.post("/finance/accounting/accounts", data={
            "action": "create",
            "account_code": "1890",
            "account_name": "Job Deposits（项目押金）",
            "account_type": "asset",
            "normal_balance": "debit",
            "is_active": "1",
        }, follow_redirects=True)
        self.assertEqual(created.status_code, 200)
        self.assertIn("1890", created.get_data(as_text=True))
        employee = self.login(self.employee_id)
        denied = employee.get("/finance/accounting/accounts")
        self.assertEqual(denied.status_code, 403)

    def test_statements_render_new_sections(self):
        client = self.login(self.admin_id)
        income = client.get("/finance/accounting/income-statement")
        self.assertEqual(income.status_code, 200)
        income_html = income.get_data(as_text=True)
        self.assertIn("毛利", income_html)
        self.assertIn("直接成本", income_html)
        self.assertIn("营业费用", income_html)
        self.assertIn("净利润", income_html)
        balance = client.get("/finance/accounting/balance-sheet")
        self.assertEqual(balance.status_code, 200)
        self.assertIn("资产负债平衡", balance.get_data(as_text=True))
        trial = client.get("/finance/accounting/trial-balance")
        self.assertEqual(trial.status_code, 200)
        trial_html = trial.get_data(as_text=True)
        self.assertIn("借贷平衡", trial_html)
        self.assertIn("报表分类", trial_html)

    def test_bank_account_last_four_can_be_corrected(self):
        client = self.login(self.admin_id)
        page = client.get("/finance/bank-accounts")
        self.assertEqual(page.status_code, 200)
        self.assertIn("2909", page.get_data(as_text=True))
        rejected = client.post("/finance/bank-accounts", data={
            "action": "update",
            "account_id": self.bank_id,
            "account_name": "Chase-check",
            "bank_name": "Chase",
            "account_type": "checking",
            "last_four": "519",
            "currency": "USD",
            "is_active": "1",
        }, follow_redirects=True)
        self.assertIn("4 位数字", rejected.get_data(as_text=True))
        updated = client.post("/finance/bank-accounts", data={
            "action": "update",
            "account_id": self.bank_id,
            "account_name": "Chase-check",
            "bank_name": "Chase",
            "account_type": "checking",
            "last_four": "0519",
            "currency": "USD",
            "external_account_id": "chase-0519",
            "is_active": "1",
        }, follow_redirects=True)
        html = updated.get_data(as_text=True)
        self.assertIn("0519", html)
        self.assertNotIn(">2909<", html)
        with self.app.app_context():
            row = app_module.db().execute(
                "select last_four,opening_balance,external_account_id from bank_accounts where id=?",
                (self.bank_id,),
            ).fetchone()
            self.assertEqual(row["last_four"], "0519")
            self.assertEqual(Decimal(str(row["opening_balance"])), ZERO)
            self.assertEqual(row["external_account_id"], "chase-0519")

    def test_chase_and_structured_csv_import(self):
        rows = parse_bank_transaction_csv(
            "Chase Business Checking\n"
            "Account Number,XXXX0519\n"
            "\n"
            "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
            "DEBIT,01/15/2026,\"ACH VENDOR\",-123.45,ACH_DEBIT,1000.00,1001\n"
            "CREDIT,01/16/2026,\"CUSTOMER PAYMENT\",500.00,ACH_CREDIT,1500.00,\n"
        )
        self.assertEqual(rows[0]["transaction_date"], "2026-01-15")
        self.assertEqual(rows[0]["direction"], "debit")
        self.assertEqual(rows[0]["amount"], Decimal("123.45"))
        self.assertEqual(rows[0]["reference_number"], "1001")
        self.assertEqual(rows[1]["direction"], "credit")
        self.assertEqual(rows[1]["amount"], Decimal("500.00"))
        card = parse_bank_transaction_csv(
            "Transaction Date,Post Date,Description,Category,Type,Amount,Memo\n"
            "01/02/2026,01/03/2026,AMAZON,Shopping,Sale,-42.15,office\n"
        )
        self.assertEqual(card[0]["transaction_date"], "2026-01-02")
        self.assertEqual(card[0]["posted_date"], "2026-01-03")
        self.assertEqual(card[0]["direction"], "debit")
        self.assertEqual(card[0]["amount"], Decimal("42.15"))
        self.assertIn("office", card[0]["description"])
        structured = parse_bank_transaction_csv(
            "transaction_date,posted_date,direction,amount,description,reference_number,external_transaction_id\n"
            "2026-03-01,2026-03-02,debit,15.50,Bank fee,REF-1,ext-1\n"
        )
        self.assertEqual(structured[0]["direction"], "debit")
        self.assertEqual(structured[0]["amount"], Decimal("15.50"))
        self.assertEqual(structured[0]["external_transaction_id"], "ext-1")
        chinese = parse_bank_transaction_csv(
            "交易日期,过账日期,方向,金额,说明,参考号,外部交易ID\n"
            "2026-03-04,2026-03-04,收入,80.00,客户回款,R2,ext-2\n"
        )
        self.assertEqual(chinese[0]["direction"], "credit")
        self.assertEqual(chinese[0]["amount"], Decimal("80.00"))
        client = self.login(self.admin_id)
        payload = (
            "Details,Posting Date,Description,Amount,Type,Balance,Check or Slip #\n"
            "DEBIT,02/01/2026,VENDOR,-20.00,ACH_DEBIT,980.00,\n"
        ).encode()
        imported = client.post(
            "/finance/bank-transactions",
            data={
                "bank_account_id": str(self.bank_id),
                "csv_file": (BytesIO(payload), "chase.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(imported.status_code, 200)
        self.assertIn("VENDOR", imported.get_data(as_text=True))
        self.assertIn("transaction_date, posted_date, direction, amount", imported.get_data(as_text=True))
        again = client.post(
            "/finance/bank-transactions",
            data={
                "bank_account_id": str(self.bank_id),
                "csv_file": (BytesIO(payload), "chase.csv"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(again.status_code, 200)
        with self.app.app_context():
            count = app_module.db().execute(
                "select count(*) from bank_transactions where bank_account_id=? and description='VENDOR'",
                (self.bank_id,),
            ).fetchone()[0]
            self.assertEqual(count, 1)


class MigrationIdempotenceTest(unittest.TestCase):
    def test_migration_can_run_twice(self):
        sql = (ROOT / "migrations/postgresql/0333-gaap-chart-of-accounts.sql").read_text(
            encoding="utf-8"
        )
        conn = tests_pg.connection()
        try:
            conn.execute(
                "insert into bank_accounts(account_name,bank_name,account_type,currency,"
                "last_four,opening_balance,is_active,created_at,updated_at) "
                "values('Chase-check','Chase','checking','USD','2909',0,1,"
                "CURRENT_TIMESTAMP::text,CURRENT_TIMESTAMP::text)"
            )
            conn.execute(sql)
            conn.execute(sql)
            row = conn.execute(
                "select last_four from bank_accounts where account_name='Chase-check'"
            ).fetchone()
            self.assertEqual(row[0], "0519")
            conn.execute(
                "update bank_accounts set last_four='1111' where account_name='Chase-check'"
            )
            conn.execute(sql)
            kept = conn.execute(
                "select last_four from bank_accounts where account_name='Chase-check'"
            ).fetchone()
            self.assertEqual(kept[0], "1111")
            code = conn.execute(
                "select account_code,is_contra,normal_balance from accounts where account_code='1590'"
            ).fetchone()
            self.assertEqual(code[0], "1590")
            self.assertTrue(code[1])
            self.assertEqual(code[2], "credit")
            original = conn.execute(
                "select count(*) from accounts where account_code='1000'"
            ).fetchone()
            # 1000 is not seeded by this migration; it stays absent unless already present.
            self.assertEqual(original[0], 0)
        finally:
            conn.execute("delete from bank_accounts where account_name='Chase-check'")
            conn.execute(
                "delete from accounts where account_code = any(%s)",
                ([account.code for account in STANDARD_ACCOUNTS],),
            )
            conn.close()


if __name__ == "__main__":
    unittest.main()
