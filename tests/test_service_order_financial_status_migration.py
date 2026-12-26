from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ServiceOrderFinancialStatusMigrationTests(unittest.TestCase):
    def setUp(self):
        self.deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.migration = (
            ROOT / "migrations/postgresql/0338-service-order-financial-status.sql"
        ).read_text(encoding="utf-8")
        self.runner = (ROOT / "scripts/upgrade_postgresql_0338.py").read_text(encoding="utf-8")

    def test_migration_is_run_by_production_deploy(self):
        self.assertIn("upgrade_postgresql_0338.py", self.deploy)
        self.assertIn("0338-service-order-financial-status.sql", self.runner)

    def test_migration_adds_manual_close_columns(self):
        for column in ("manual_close_reason", "status_before_manual_close"):
            self.assertIn(column, self.migration)

    def test_migration_recomputes_status_from_settlement_and_invoices(self):
        for trigger in (
            "service_order_status_from_settlement",
            "service_order_status_from_invoice",
            "service_order_status_from_invoice_link",
            "service_order_status_after_reopen",
        ):
            self.assertIn(trigger, self.migration)
        self.assertIn("refresh_service_order_financial_status", self.runner)

    def test_migration_is_idempotent(self):
        self.assertIn("ADD COLUMN IF NOT EXISTS", self.migration)
        self.assertIn("CREATE OR REPLACE FUNCTION", self.migration)
        self.assertIn("DROP TRIGGER IF EXISTS", self.migration)

    def test_local_test_schema_applies_the_migration(self):
        tests_pg = (ROOT / "tests_pg.py").read_text(encoding="utf-8")
        self.assertIn("0338-service-order-financial-status.sql", tests_pg)

    def test_completed_means_invoices_fully_paid(self):
        # 款清（发票全部收齐）才置 completed，款未收齐留在 settling。
        self.assertIn(
            "next_status := CASE WHEN invoice_count > 0 AND unpaid_count = 0\n"
            "                            THEN 'completed' ELSE 'settling' END;",
            self.migration,
        )

    def test_completed_is_terminal_without_settlement_evidence(self):
        self.assertIn("ELSIF current_status = 'completed' THEN", self.migration)
        self.assertIn("-- 款清完成是终态：没有结算记录和发票时也不回退。", self.migration)

    def test_legacy_closed_orders_are_marked_as_abnormal(self):
        self.assertIn("status = 'closed' AND manual_close_reason IS NULL", self.migration)
        self.assertIn("'历史关闭（迁移前关闭，未记录原因）'", self.migration)
        self.assertIn("status_before_manual_close = coalesce(status_before_manual_close, 'open')", self.migration)


if __name__ == "__main__":
    unittest.main()
