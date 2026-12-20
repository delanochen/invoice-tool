"""Regression contracts for the mobile ERP scrolling model."""

from pathlib import Path
import unittest


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class TestErpMobileScrollContract(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = (PROJECT_ROOT / "static" / "erp-ui.css").read_text(encoding="utf-8")
        cls.script = (PROJECT_ROOT / "static" / "erp-report.js").read_text(encoding="utf-8")
        cls.grid = (PROJECT_ROOT / "static" / "system-grid.js").read_text(encoding="utf-8")

    def test_desktop_erp_shell_keeps_data_inside_the_viewport(self):
        self.assertIn(".erp-app:not(.erp-app--flow)", self.css)
        self.assertIn("grid-template-rows: auto minmax(0, 1fr) auto auto", self.css)
        self.assertIn(".erp-body > .erp-panel.active > .table-scroll", self.css)
        self.assertIn("overflow: auto", self.css)

    def test_mobile_erp_tables_use_document_scroll_instead_of_a_crushed_shell(self):
        self.assertIn(".erp-app:not(.erp-app--flow):not(.permission-app)", self.css)
        self.assertIn("min-height: min(52dvh, 420px)", self.css)
        self.assertIn("overflow-x: auto", self.css)
        self.assertIn("mobileFlowPage", self.script)
        self.assertIn("permission-app", self.script)
        self.assertIn("const mobileFlow = window.matchMedia('(max-width: 1024px)').matches", self.grid)

    def test_flow_pages_remain_an_explicit_document_scroll_exception(self):
        self.assertIn(".erp-app--flow,", self.css)
        self.assertIn("height: auto", self.css)
        self.assertIn("overflow: visible", self.css)
        self.assertIn(".erp-app:not(.erp-app--flow)", self.css)

    def test_viewport_fitting_uses_visual_viewport_without_touch_suppression(self):
        self.assertIn("window.visualViewport", self.script)
        self.assertIn("visualViewport?.height", self.script)
        self.assertIn("visualViewport?.addEventListener('resize'", self.script)
        self.assertIn("visualViewport?.addEventListener('scroll'", self.script)
        self.assertNotIn("addEventListener('touchmove'", self.script)
        self.assertNotIn('addEventListener("touchmove"', self.script)
        self.assertNotIn("touch-action: none", self.css)

    def test_mobile_filters_start_collapsed_when_a_toggle_exists(self):
        self.assertIn('[data-erp-action="toggle-filter"]', self.script)
        self.assertIn("form.classList.add('collapsed')", self.script)


if __name__ == "__main__":
    unittest.main()
