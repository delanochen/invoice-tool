from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class ManufacturerWarrantyMigrationTests(unittest.TestCase):
    def test_migration_is_run_by_production_deploy(self):
        deploy = (ROOT / "scripts/debian-auto-deploy.sh").read_text(encoding="utf-8")
        self.assertIn("upgrade_postgresql_0337.py", deploy)
        migration = (ROOT / "migrations/postgresql/0337-manufacturer-warranty-info.sql").read_text(encoding="utf-8")
        for column in ("warranty_years", "warranty_info", "notes"):
            self.assertIn(column, migration)


if __name__ == "__main__":
    unittest.main()
