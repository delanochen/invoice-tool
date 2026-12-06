"""The test database guard refuses production and accepts a local disposable URL."""
import os
import unittest
from unittest import mock

import tests_pg


class DisposableDatabaseGuardTests(unittest.TestCase):
    def test_local_and_ci_urls_are_accepted(self):
        tests_pg.guard_test_url("postgresql://app:secret@127.0.0.1:5432/invoice_local")
        tests_pg.guard_test_url("postgresql://app:secret@localhost/invoice_ci")
        tests_pg.guard_test_url("postgresql://app:secret@postgres:5432/invoice_ci")
        with mock.patch.dict(os.environ, {"DATABASE_URL": "", "INVOICE_TEST_DATABASE_URL": ""}, clear=False):
            tests_pg.assert_disposable_database("invoice_local")
            tests_pg.assert_disposable_database("invoice_ci")

    def test_production_database_name_is_refused(self):
        for name in ("invoice_production", "Invoice_Production", "invoice_production_copy"):
            with self.assertRaises(tests_pg.TestDatabaseConfigError):
                tests_pg.guard_test_url(f"postgresql://app:secret@127.0.0.1:5432/{name}")
            with self.assertRaises(tests_pg.TestDatabaseConfigError):
                tests_pg.assert_disposable_database(name)

    def test_production_host_is_refused_for_any_database_name(self):
        for url in (
            "postgresql://app:secret@192.168.7.202:5432/invoice_local",
            "postgresql://app:secret@192.168.7.202/invoice_production",
        ):
            with self.assertRaises(tests_pg.TestDatabaseConfigError):
                tests_pg.guard_test_url(url)
        with mock.patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://app:secret@192.168.7.202/invoice_local",
            "INVOICE_TEST_DATABASE_URL": "",
        }):
            with self.assertRaises(tests_pg.TestDatabaseConfigError):
                tests_pg.assert_disposable_database("invoice_local")

    def test_missing_url_does_not_open_a_remote_connection(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            os.environ.pop("INVOICE_TEST_DATABASE_URL", None)
            with self.assertRaises(tests_pg.TestDatabaseConfigError) as caught:
                tests_pg.database_url()
        message = str(caught.exception)
        self.assertIn("INVOICE_TEST_DATABASE_URL", message)
        self.assertNotIn("secret", message)

    def test_configured_local_url_is_returned_without_embedding_it_in_errors(self):
        url = "postgresql://app:secret@127.0.0.1:5432/invoice_local"
        with mock.patch.dict(os.environ, {"INVOICE_TEST_DATABASE_URL": url}):
            self.assertEqual(tests_pg.database_url(), url)
            with self.assertRaises(tests_pg.TestDatabaseConfigError) as caught:
                tests_pg.guard_test_url("postgresql://app:secret@127.0.0.1/invoice_production")
        self.assertNotIn("secret", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
