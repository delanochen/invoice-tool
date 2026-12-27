"""Preview and download of the manufacturer report template stored with the record."""
import importlib.util
import shutil
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from openpyxl import Workbook


REPO_DIR = Path(__file__).resolve().parent


def build_template():
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Repair DR"
    sheet["A1"] = "Repair Report"
    sheet["A2"] = "SO2612002 - NextEra_Roadrunner"
    sheet["B5"] = "第一行\n第二行"
    sheet["C6"] = 12
    sheet.merge_cells("A1:H1")
    sheet.merge_cells("A2:H2")
    sheet.merge_cells("A8:H9")
    output = BytesIO()
    workbook.save(output)
    return output.getvalue()


class ManufacturerTemplateFileTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        module_path = Path(cls.temp_dir.name) / "app.py"
        shutil.copyfile(REPO_DIR / "app.py", module_path)
        spec = importlib.util.spec_from_file_location("invoice_tool_manufacturer_template_test_app", module_path)
        cls.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.module)
        cls.module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
        cls.module.app.template_folder = str(REPO_DIR / "templates")
        cls.module.app.static_folder = str(REPO_DIR / "static")
        cls.template_bytes = build_template()

    @classmethod
    def tearDownClass(cls):
        cls.temp_dir.cleanup()

    def setUp(self):
        with self.module.app.app_context():
            connection = self.module.db()
            connection.execute("delete from manufacturers")
            connection.execute("delete from users")
            self.user_id = connection.execute(
                """insert into users (name, email, password_hash, role, created_at)
                   values ('Admin', 'admin@example.com', 'unused', 'admin', '2026-12-26T12:00:00')"""
            ).lastrowid
            self.with_template_id = connection.execute(
                """insert into manufacturers (manufacturer_number, name, report_template_name,
                                             report_template_content, created_at)
                   values ('MFG00005', '宁德时代', 'CATL-repair-report-template.xlsx', ?, '2026-12-26T12:00:00')""",
                (self.template_bytes,),
            ).lastrowid
            self.without_template_id = connection.execute(
                "insert into manufacturers (manufacturer_number, name, created_at) values ('MFG00006', '无模板', '2026-12-26T12:00:00')"
            ).lastrowid
            connection.commit()
        self.http = self.module.app.test_client()
        with self.http.session_transaction() as session:
            session["user_id"] = self.user_id

    def test_download_returns_stored_xlsx_with_filename(self):
        response = self.http.get(f"/manufacturers/{self.with_template_id}/report-template")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["Content-Type"].startswith(
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"))
        disposition = response.headers["Content-Disposition"]
        self.assertIn("attachment;", disposition)
        self.assertIn("filename*=UTF-8''CATL-repair-report-template.xlsx", disposition)
        self.assertEqual(response.data, self.template_bytes)

    def test_preview_renders_merged_layout_and_links(self):
        response = self.http.get(f"/manufacturers/{self.with_template_id}/report-template/preview")
        html = response.get_data(as_text=True)
        self.assertEqual(response.status_code, 200)
        self.assertIn("colspan=\"8\"", html)
        self.assertIn("rowspan=\"2\"", html)
        self.assertIn("第一行\n第二行", html)
        self.assertIn(f'/manufacturers/{self.with_template_id}/report-template', html)

    def test_missing_template_and_missing_record_return_404(self):
        self.assertEqual(self.http.get(
            f"/manufacturers/{self.without_template_id}/report-template").status_code, 404)
        self.assertEqual(self.http.get(
            f"/manufacturers/{self.without_template_id}/report-template/preview").status_code, 404)
        self.assertEqual(self.http.get("/manufacturers/999999/report-template").status_code, 404)

    def test_grid_requires_a_valid_workbook(self):
        from invoice_tool.service_reports.manufacturer_templates import report_template_grid
        with self.assertRaises(ValueError):
            report_template_grid(b"not an xlsx")


if __name__ == "__main__":
    unittest.main()
