"""Manual journal vouchers, bank-transaction classification, and empty cutovers."""

import unittest
from datetime import date
from decimal import Decimal
from pathlib import Path

import tests_pg
from database import PostgreSQLConnection
from invoice_tool.accounting import (
    AccountingPeriodService,
    BankClassificationService,
    FinancialReportService,
    JournalLine,
    ManualJournalError,
    ManualJournalService,
    OpeningBalanceService,
)


ROOT = Path(__file__).resolve().parent


def _apply_migration():
    tests_pg.activate()
    sql = (ROOT / "migrations/postgresql/0334-manual-journal-bank-voucher.sql").read_text(
        encoding="utf-8"
    )
    conn = tests_pg.connection()
    try:
        conn.execute(sql)
        conn.execute(sql)
    finally:
        conn.close()


_apply_migration()


class ManualJournalServiceTest(unittest.TestCase):
    def setUp(self):
        self.db = PostgreSQLConnection()
        self.db.execute(
            "insert into settings(key,value) values('accounting_base_enabled','1') "
            "on conflict(key) do update set value='1'"
        )
        self.db.executemany(
            "insert into accounts(account_code,account_name,account_type,normal_balance,is_contra) "
            "values(?,?,?,?,?)",
            (
                ("1010", "Chase Checking", "asset", "debit", False),
                ("1020", "Chase Savings", "asset", "debit", False),
                ("3100", "Owner Contribution", "equity", "credit", False),
                ("3200", "Owner Draw", "equity", "debit", True),
                ("6100", "Professional Fees", "expense", "debit", False),
            ),
        )
        self.db.execute(
            "insert into accounting_periods(period_start,period_end,status) "
            "values('2026-10-01','2026-10-31','open')"
        )
        self.actor_id = self.db.execute(
            "insert into users(name,email,password_hash,role,created_at) "
            "values('Manual Journal','manual-journal@example.invalid','x','admin',"
            "CURRENT_TIMESTAMP::text)"
        ).lastrowid
        self.service = ManualJournalService(self.db)
        self.periods = AccountingPeriodService(self.db)
        self.reports = FinancialReportService(self.db)

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def line(self, code, **kwargs):
        return JournalLine(account_code=code, **kwargs)

    def draft(self, **overrides):
        values = {
            "accounting_date": date(2026, 10, 8),
            "description": "Owner contribution",
            "lines": (
                self.line("1010", debit="1000.00", memo="Chase"),
                self.line("3100", credit="1000.00", memo="Capital"),
            ),
            "actor_id": self.actor_id,
        }
        values.update(overrides)
        return self.service.create_draft(**values)

    def balance(self, code):
        rows = {row["account_code"]: row for row in self.reports.account_balances()}
        return rows[code]["balance"]

    def test_draft_is_excluded_until_post_then_hits_statements(self):
        voucher_id = self.draft()
        status = self.db.execute(
            "select status,voucher_type from vouchers where id=?", (voucher_id,)
        ).fetchone()
        self.assertEqual(tuple(status), ("draft", "manual.journal"))
        self.assertEqual(self.balance("1010"), Decimal("0"))
        self.service.post(voucher_id, actor_id=self.actor_id)
        self.assertEqual(self.balance("1010"), Decimal("1000.00"))
        self.assertEqual(self.balance("3100"), Decimal("1000.00"))
        income = self.reports.income_statement()
        self.assertEqual(income["net_income"], Decimal("0"))
        sheet = self.reports.balance_sheet()
        self.assertTrue(sheet["balanced"])
        self.assertEqual(sheet["asset_total"], Decimal("1000.00"))
        self.assertEqual(sheet["equity_total"], Decimal("1000.00"))
        ledger = self.db.execute(
            "select v.voucher_number from voucher_entries e "
            "join vouchers v on v.id=e.voucher_id join accounts a on a.id=e.account_id "
            "where a.account_code='1010' and v.status in ('posted','reversed')"
        ).fetchall()
        self.assertEqual(len(ledger), 1)

    def test_edit_draft_replaces_lines(self):
        voucher_id = self.draft()
        self.service.update_draft(
            voucher_id, accounting_date=date(2026, 10, 9),
            description="Corrected contribution",
            lines=(
                self.line("1010", debit="800.00"),
                self.line("3100", credit="800.00"),
            ),
            actor_id=self.actor_id,
        )
        self.service.post(voucher_id, actor_id=self.actor_id)
        self.assertEqual(self.balance("1010"), Decimal("800.00"))
        description = self.db.execute(
            "select description,accounting_date from vouchers where id=?", (voucher_id,)
        ).fetchone()
        self.assertEqual(description["description"], "Corrected contribution")
        self.assertEqual(str(description["accounting_date"])[:10], "2026-10-09")

    def test_rejects_unbalanced_single_negative_and_both_sides(self):
        with self.assertRaisesRegex(ManualJournalError, "至少需要两行"):
            self.draft(lines=(self.line("1010", debit="10.00"),))
        with self.assertRaisesRegex(ManualJournalError, "借方合计必须等于贷方合计"):
            self.draft(lines=(
                self.line("1010", debit="10.00"),
                self.line("3100", credit="9.00"),
            ))
        with self.assertRaisesRegex(ManualJournalError, "不能为负数"):
            self.draft(lines=(
                self.line("1010", debit="-5"),
                self.line("3100", credit="-5"),
            ))
        with self.assertRaisesRegex(ManualJournalError, "不能同时填写借方和贷方"):
            self.draft(lines=(
                self.line("1010", debit="5", credit="5"),
                self.line("3100", credit="5"),
            ))
        self.assertEqual(self.db.execute("select count(*) from vouchers").fetchone()[0], 0)

    def test_closed_period_and_inactive_account_are_rejected(self):
        period_id = self.periods.create_month("2026-11-01", actor_id=self.actor_id)
        self.periods.close(period_id, actor_id=self.actor_id)
        with self.assertRaisesRegex(ManualJournalError, "开放的会计期间"):
            self.draft(accounting_date=date(2026, 11, 2))
        self.db.execute("update accounts set is_active=false where account_code='6100'")
        with self.assertRaisesRegex(ManualJournalError, "不存在或已停用"):
            self.draft(lines=(
                self.line("6100", debit="15.00"),
                self.line("1010", credit="15.00"),
            ))

    def test_posted_manual_voucher_cannot_be_edited_and_reversal_nets_to_zero(self):
        voucher_id = self.draft(lines=(
            self.line("6100", debit="40.00", memo="Legal"),
            self.line("1010", credit="40.00", memo="Chase"),
        ), description="Legal fee accrual")
        self.service.post(voucher_id, actor_id=self.actor_id)
        self.assertEqual(self.reports.income_statement()["net_income"], Decimal("-40.00"))
        with self.assertRaisesRegex(ManualJournalError, "只有手工凭证草稿可以修改"):
            self.service.update_draft(
                voucher_id, accounting_date=date(2026, 10, 8), description="nope",
                lines=(
                    self.line("6100", debit="1.00"),
                    self.line("1010", credit="1.00"),
                ),
                actor_id=self.actor_id,
            )
        first = self.service.reverse(
            voucher_id, accounting_date=date(2026, 10, 20),
            reason_code="entered twice", actor_id=self.actor_id,
        )
        second = self.service.reverse(
            voucher_id, accounting_date=date(2026, 10, 20),
            reason_code="entered twice", actor_id=self.actor_id,
        )
        self.assertEqual(second.voucher_id, first.voucher_id)
        original = self.db.execute(
            "select status from vouchers where id=?", (voucher_id,)
        ).fetchone()
        self.assertEqual(original["status"], "reversed")
        self.assertEqual(self.balance("6100"), Decimal("0"))
        self.assertEqual(self.balance("1010"), Decimal("0"))
        self.assertEqual(self.reports.income_statement()["net_income"], Decimal("0"))
        self.assertTrue(self.reports.balance_sheet()["balanced"])
        self.assertEqual(
            self.db.execute(
                "select count(*) from vouchers where reversal_of=?", (voucher_id,)
            ).fetchone()[0],
            1,
        )

    def test_discard_removes_only_a_draft(self):
        voucher_id = self.draft()
        self.service.discard_draft(voucher_id, actor_id=self.actor_id)
        self.assertEqual(self.db.execute("select count(*) from vouchers").fetchone()[0], 0)
        posted = self.draft()
        self.service.post(posted, actor_id=self.actor_id)
        with self.assertRaisesRegex(ManualJournalError, "只有手工凭证草稿可以作废"):
            self.service.discard_draft(posted, actor_id=self.actor_id)


class BankClassificationTest(unittest.TestCase):
    def setUp(self):
        self.db = PostgreSQLConnection()
        self.db.execute(
            "insert into settings(key,value) values('accounting_base_enabled','1') "
            "on conflict(key) do update set value='1'"
        )
        self.db.executemany(
            "insert into accounts(account_code,account_name,account_type,normal_balance,is_contra) "
            "values(?,?,?,?,?)",
            (
                ("1010", "Chase Checking", "asset", "debit", False),
                ("1020", "Chase Savings", "asset", "debit", False),
                ("3100", "Owner Contribution", "equity", "credit", False),
                ("3200", "Owner Draw", "equity", "debit", True),
                ("6100", "Professional Fees", "expense", "debit", False),
            ),
        )
        self.db.execute(
            "insert into accounting_periods(period_start,period_end,status) "
            "values('2026-10-01','2026-10-31','open')"
        )
        self.actor_id = self.db.execute(
            "insert into users(name,email,password_hash,role,created_at) "
            "values('Bank Classifier','bank-classify@example.invalid','x','finance',"
            "CURRENT_TIMESTAMP::text)"
        ).lastrowid
        self.checking_gl = self._account("1010")
        self.savings_gl = self._account("1020")
        self.checking = self._bank("Chase-check", "0519", self.checking_gl)
        self.savings = self._bank("Chase-savings", "6057", None)
        self.service = BankClassificationService(self.db)
        self.reports = FinancialReportService(self.db)
        self.seq = 0

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def _account(self, code):
        return self.db.execute(
            "select id from accounts where account_code=?", (code,)
        ).fetchone()[0]

    def _bank(self, name, last_four, gl_account_id):
        return self.db.execute(
            "insert into bank_accounts(account_name,bank_name,account_type,currency,last_four,"
            "opening_balance,is_active,gl_account_id,created_at,updated_at) "
            "values(?, 'Chase', ?, 'USD', ?, 0, 1, ?, CURRENT_TIMESTAMP::text, CURRENT_TIMESTAMP::text)",
            (name, "checking" if "check" in name else "savings", last_four, gl_account_id),
        ).lastrowid

    def _tx(self, bank_id, direction, amount, description):
        self.seq += 1
        return self.db.execute(
            "insert into bank_transactions(bank_account_id,transaction_date,direction,amount,"
            "currency,description,reference_number,sync_source,sync_status,import_fingerprint,"
            "created_by,created_at) values(?,?,?,?, 'USD',?,'','manual','imported',?,?,"
            "CURRENT_TIMESTAMP::text)",
            (bank_id, "2026-10-12", direction, amount, description,
             f"fp-{self.seq}-{description}", self.actor_id),
        ).lastrowid

    def test_inflow_credits_contribution_and_marks_the_transaction_matched(self):
        tx_id = self._tx(self.checking, "credit", "2500.00", "Owner wire")
        preview = self.service.preview([tx_id])
        self.assertEqual(preview[0]["bank_gl_code"], "1010")
        self.assertEqual(preview[0]["bank_side"], "debit")
        self.assertEqual(preview[0]["offset_side"], "credit")
        result = self.service.classify(
            [tx_id], offset_account_id=self._account("3100"),
            memo="业主注资", actor_id=self.actor_id,
        )
        self.assertEqual(len(result), 1)
        tx = self.db.execute(
            "select matched_voucher_id,matched_payment_order_id,matched_batch_id,sync_status "
            "from bank_transactions where id=?", (tx_id,),
        ).fetchone()
        self.assertEqual(tx["matched_voucher_id"], result[0]["voucher_id"])
        self.assertIsNone(tx["matched_payment_order_id"])
        self.assertIsNone(tx["matched_batch_id"])
        self.assertEqual(tx["sync_status"], "matched")
        rows = self.db.execute(
            "select a.account_code,e.debit,e.credit from voucher_entries e "
            "join accounts a on a.id=e.account_id where e.voucher_id=? order by e.line_no",
            (result[0]["voucher_id"],),
        ).fetchall()
        self.assertEqual(
            [(row["account_code"], Decimal(str(row["debit"])), Decimal(str(row["credit"])))
             for row in rows],
            [("1010", Decimal("2500.00"), Decimal("0")),
             ("3100", Decimal("0"), Decimal("2500.00"))],
        )
        self.assertEqual(
            self.db.execute(
                "select count(*) from bank_transactions where matched_payment_order_id is null "
                "and matched_batch_id is null and matched_voucher_id is null and id=?",
                (tx_id,),
            ).fetchone()[0],
            0,
        )
        with self.assertRaisesRegex(ManualJournalError, "已匹配"):
            self.service.classify(
                [tx_id], offset_account_id=self._account("3100"),
                memo="again", actor_id=self.actor_id,
            )

    def test_outflow_and_savings_fallback_and_batch(self):
        draw = self._tx(self.savings, "debit", "75.00", "Owner draw")
        fee = self._tx(self.checking, "debit", "18.50", "Attorney")
        preview = self.service.preview([draw])
        self.assertEqual(preview[0]["bank_gl_code"], "1020")
        self.assertEqual(preview[0]["bank_side"], "credit")
        results = self.service.classify(
            [str(draw), draw, fee], offset_account_id=self._account("6100"),
            memo="", actor_id=self.actor_id,
        )
        self.assertEqual({item["transaction_id"] for item in results}, {draw, fee})
        balances = {
            row["account_code"]: row["balance"]
            for row in self.reports.account_balances()
            if row["account_code"] in {"1010", "1020", "6100"}
        }
        self.assertEqual(balances["6100"], Decimal("93.50"))
        self.assertEqual(balances["1020"], Decimal("-75.00"))
        self.assertEqual(balances["1010"], Decimal("-18.50"))
        self.assertEqual(self.reports.income_statement()["net_income"], Decimal("-93.50"))
        self.assertTrue(self.reports.balance_sheet()["balanced"])

    def test_payment_batch_match_is_not_reclassified(self):
        tx_id = self._tx(self.checking, "debit", "40.00", "Payroll")
        batch_id = self.db.execute(
            "insert into employee_payment_batches(batch_number,employee_id,bank_account_id,"
            "total_amount,payment_count,created_at,updated_at) "
            "values('PB-MJ-1',?,?,40,1,CURRENT_TIMESTAMP::text,CURRENT_TIMESTAMP::text)",
            (self.actor_id, self.checking),
        ).lastrowid
        self.db.execute(
            "update bank_transactions set matched_batch_id=?,sync_status='matched' where id=?",
            (batch_id, tx_id),
        )
        with self.assertRaisesRegex(ManualJournalError, "已匹配"):
            self.service.classify(
                [tx_id], offset_account_id=self._account("6100"),
                memo="should fail", actor_id=self.actor_id,
            )
        self.assertEqual(self.db.execute("select count(*) from vouchers").fetchone()[0], 0)

    def test_reversing_a_bank_voucher_unmatches_the_transaction(self):
        tx_id = self._tx(self.checking, "credit", "500.00", "Capital")
        result = self.service.classify(
            [tx_id], offset_account_id=self._account("3100"),
            memo="注资", actor_id=self.actor_id,
        )
        ManualJournalService(self.db).reverse(
            result[0]["voucher_id"], accounting_date=date(2026, 10, 21),
            reason_code="wrong account", actor_id=self.actor_id,
        )
        tx = self.db.execute(
            "select matched_voucher_id,sync_status from bank_transactions where id=?",
            (tx_id,),
        ).fetchone()
        self.assertIsNone(tx["matched_voucher_id"])
        self.assertEqual(tx["sync_status"], "imported")
        balances = {row["account_code"]: row["balance"] for row in self.reports.account_balances()}
        self.assertEqual(balances["1010"], Decimal("0"))
        self.assertEqual(balances["3100"], Decimal("0"))
        again = self.service.classify(
            [tx_id], offset_account_id=self._account("3200"),
            memo="改记提款方向不对，这里测再分类", actor_id=self.actor_id,
        )
        self.assertNotEqual(again[0]["voucher_id"], result[0]["voucher_id"])

    def test_offset_cannot_be_the_bank_account_itself(self):
        tx_id = self._tx(self.checking, "credit", "10.00", "Loop")
        with self.assertRaisesRegex(ManualJournalError, "不能与银行账户的总账科目相同"):
            self.service.classify(
                [tx_id], offset_account_id=self.checking_gl,
                memo="loop", actor_id=self.actor_id,
            )


class EmptyOpeningCutoverTest(unittest.TestCase):
    def setUp(self):
        self.db = PostgreSQLConnection()
        self.actor_id = self.db.execute(
            "insert into users(name,email,password_hash,role,created_at) "
            "values('Cutover Cleaner','cutover-empty@example.invalid','x','admin',"
            "CURRENT_TIMESTAMP::text)"
        ).lastrowid
        self.periods = AccountingPeriodService(self.db)
        self.openings = OpeningBalanceService(self.db)

    def tearDown(self):
        self.db.rollback()
        self.db.close()

    def test_empty_draft_can_be_discarded_and_does_not_block_close(self):
        period_id = self.periods.create_month("2026-05-01", actor_id=self.actor_id)
        cutover_id = self.openings.create_cutover("2026-05-26", actor_id=self.actor_id)
        check = self.periods.close_check(period_id)
        self.assertEqual(check.draft_openings, 0)
        self.assertTrue(check.ready)
        self.openings.discard_empty(cutover_id)
        self.assertEqual(
            self.db.execute("select count(*) from accounting_opening_cutover").fetchone()[0],
            0,
        )

    def test_draft_with_a_line_cannot_be_discarded(self):
        self.db.execute(
            "insert into accounts(account_code,account_name,account_type,normal_balance) "
            "values('1010','Bank','asset','debit')"
        )
        self.db.execute(
            "insert into settings(key,value) values('accounting_base_enabled','1') "
            "on conflict(key) do update set value='1'"
        )
        cutover_id = self.openings.create_cutover("2026-05-26", actor_id=self.actor_id)
        account_id = self.db.execute(
            "select id from accounts where account_code='1010'"
        ).fetchone()[0]
        self.openings.add_line(
            cutover_id, origin_type="bank_account", origin_id=1,
            account_id=account_id, amount="1.00", reason_code="post_cutover_new",
        )
        with self.assertRaisesRegex(Exception, "empty draft"):
            self.openings.discard_empty(cutover_id)


class ManualJournalDeployTest(unittest.TestCase):
    def test_migration_is_wired_into_debian_deploy(self):
        deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0334.py", deploy)
        sql = (ROOT / "migrations/postgresql/0334-manual-journal-bank-voucher.sql").read_text(
            encoding="utf-8"
        )
        self.assertIn("ADD COLUMN IF NOT EXISTS gl_account_id", sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS matched_voucher_id", sql)
        self.assertIn("0519", sql)
        self.assertIn("6057", sql)


class ManualJournalUiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.app_module = app_module
        cls.app = app_module.app
        cls.app.config.update(TESTING=True, SECRET_KEY="manual-journal-ui")
        with cls.app.app_context():
            connection = app_module.db()
            connection.execute(
                "insert into settings(key,value) values('accounting_base_enabled','1') "
                "on conflict(key) do update set value='1'"
            )
            connection.executemany(
                "insert into accounts(account_code,account_name,account_type,normal_balance) "
                "values(?,?,?,?) on conflict(account_code) do nothing",
                (
                    ("1010", "Chase Checking", "asset", "debit"),
                    ("3100", "Owner Contribution", "equity", "credit"),
                    ("6100", "Professional Fees", "expense", "debit"),
                ),
            )
            if not connection.execute(
                "select id from accounting_periods where period_start='2026-08-01'"
            ).fetchone():
                connection.execute(
                    "insert into accounting_periods(period_start,period_end,status) "
                    "values('2026-08-01','2026-08-31','open')"
                )
            cls.admin_id = connection.execute(
                "insert into users(name,email,password_hash,role,created_at) "
                "values('Voucher Admin','manual-ui-admin@example.invalid','x','admin',"
                "CURRENT_TIMESTAMP::text)"
            ).lastrowid
            cls.employee_id = connection.execute(
                "insert into users(name,email,password_hash,role,created_at) "
                "values('Voucher Employee','manual-ui-employee@example.invalid','x','employee',"
                "CURRENT_TIMESTAMP::text)"
            ).lastrowid
            cls.checking_account_id = connection.execute(
                "select id from accounts where account_code='1010'"
            ).fetchone()[0]
            cls.expense_id = connection.execute(
                "select id from accounts where account_code='6100'"
            ).fetchone()[0]
            cls.offset_id = connection.execute(
                "select id from accounts where account_code='3100'"
            ).fetchone()[0]
            checking = cls.checking_account_id
            cls.bank_id = connection.execute(
                "insert into bank_accounts(account_name,bank_name,account_type,currency,"
                "last_four,opening_balance,is_active,gl_account_id,created_at,updated_at) "
                "values('Manual-UI-check','Chase','checking','USD','0519',0,1,?,"
                "CURRENT_TIMESTAMP::text,CURRENT_TIMESTAMP::text)",
                (checking,),
            ).lastrowid
            cls.tx_id = connection.execute(
                "insert into bank_transactions(bank_account_id,transaction_date,direction,amount,"
                "currency,description,reference_number,sync_source,sync_status,import_fingerprint,"
                "created_by,created_at) values(?, '2026-08-15','credit',1500,'USD','UI capital','',"
                "'manual','imported','ui-manual-fp',?,CURRENT_TIMESTAMP::text)",
                (cls.bank_id, cls.admin_id),
            ).lastrowid
            connection.commit()

    def login(self, user_id):
        client = self.app.test_client()
        with client.session_transaction() as session:
            session["user_id"] = user_id
        return client

    def test_employee_cannot_open_the_manual_voucher_form(self):
        response = self.login(self.employee_id).get("/finance/accounting/vouchers/new")
        self.assertEqual(response.status_code, 403)

    def test_admin_creates_posts_and_classifies_from_the_pages(self):
        client = self.login(self.admin_id)
        listing = client.get("/finance/accounting/vouchers")
        self.assertEqual(listing.status_code, 200)
        self.assertIn("新建手工凭证", listing.get_data(as_text=True))
        form = client.get("/finance/accounting/vouchers/new")
        self.assertIn("至少两行分录", form.get_data(as_text=True))
        rejected = client.post("/finance/accounting/vouchers/new", data={
            "action": "save",
            "voucher_date": "2026-08-16",
            "currency": "USD",
            "description": "Unbalanced",
            "account_id": [str(self.offset_id), str(self.offset_id)],
            "line_memo": ["a", "b"],
            "debit": ["10", ""],
            "credit": ["", "3"],
        })
        self.assertEqual(rejected.status_code, 200)
        self.assertIn("借方合计必须等于贷方合计", rejected.get_data(as_text=True))
        created = client.post("/finance/accounting/vouchers/new", data={
            "action": "post",
            "voucher_date": "2026-08-16",
            "currency": "USD",
            "description": "UI manual accrual",
            "account_id": [str(self.expense_id), str(self.checking_account_id)],
            "line_memo": ["fee", "bank"],
            "debit": ["25.00", ""],
            "credit": ["", "25.00"],
        }, follow_redirects=True)
        html = created.get_data(as_text=True)
        self.assertEqual(created.status_code, 200)
        self.assertIn("UI manual accrual", html)
        self.assertIn("已过账", html)
        trial = client.get("/finance/accounting/trial-balance")
        self.assertIn("6100", trial.get_data(as_text=True))
        bank_page = client.get("/finance/bank-transactions")
        self.assertIn("生成凭证", bank_page.get_data(as_text=True))
        self.assertIn("UI capital", bank_page.get_data(as_text=True))
        classify = client.get(f"/finance/bank-transactions/classify?ids={self.tx_id}")
        self.assertEqual(classify.status_code, 200)
        self.assertIn("对方科目", classify.get_data(as_text=True))
        posted = client.post("/finance/bank-transactions/classify", data={
            "ids": str(self.tx_id),
            "offset_account_id": str(self.offset_id),
            "memo": "UI owner capital",
        }, follow_redirects=True)
        self.assertEqual(posted.status_code, 200)
        self.assertIn("UI owner capital", posted.get_data(as_text=True))
        with self.app.app_context():
            matched = self.app_module.db().execute(
                "select matched_voucher_id,matched_payment_order_id from bank_transactions where id=?",
                (self.tx_id,),
            ).fetchone()
        self.assertIsNotNone(matched["matched_voucher_id"])
        self.assertIsNone(matched["matched_payment_order_id"])
        openings = client.get("/finance/accounting/opening-balances")
        self.assertEqual(openings.status_code, 200)
        reconciliation = client.get("/finance/reconciliation")
        self.assertEqual(reconciliation.status_code, 200)
        self.assertIn("快捷生成凭证", reconciliation.get_data(as_text=True))
        accounts = client.get("/finance/bank-accounts")
        self.assertEqual(accounts.status_code, 200)
        self.assertIn("总账科目", accounts.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
