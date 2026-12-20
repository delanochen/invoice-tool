"""Contracts for the mobile workspace Back / title / Menu header."""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class WorkspaceMobileNavContractTest(unittest.TestCase):
    def setUp(self):
        self.html = (ROOT / "templates" / "workspace.html").read_text(encoding="utf-8")
        self.css = (ROOT / "static" / "workspace.css").read_text(encoding="utf-8")
        self.js = (ROOT / "static" / "workspace.js").read_text(encoding="utf-8")
        self.topnav_js = (ROOT / "static" / "erp-topnav.js").read_text(encoding="utf-8")
        self.topnav_css = (ROOT / "static" / "erp-topnav.css").read_text(encoding="utf-8")

    def test_workspace_keeps_desktop_tabs_and_adds_mobile_header(self):
        self.assertIn('id="workspaceTabs"', self.html)
        self.assertIn('id="workspaceMobileNav"', self.html)
        self.assertIn('id="workspaceMobileBack"', self.html)
        self.assertIn('id="workspaceMobileTitle"', self.html)
        self.assertIn('id="workspaceMobileMenu"', self.html)
        self.assertIn("返回", self.html)
        self.assertIn("菜单", self.html)
        self.assertIn('id="workspaceRefresh"', self.html)
        self.assertIn('id="workspaceCloseOthers"', self.html)
        self.assertIn('id="workspaceMobileRefresh"', self.html)
        self.assertIn('id="topbar-account"', (ROOT / "templates" / "base.html").read_text(encoding="utf-8"))

    def test_mobile_header_is_phone_only_and_desktop_tabs_remain(self):
        self.assertIn(".workspace-mobile-nav,", self.css)
        self.assertIn(".workspace-mobile-drawer-tools { display: none; }", self.css)
        self.assertIn("@media (max-width: 760px)", self.css)
        self.assertIn(".workspace-toolbar { display: none; }", self.css)
        self.assertIn("@media (max-width: 760px)", self.topnav_css)
        desktop_toolbar = self.css.split("@media (max-width: 760px)")[0]
        self.assertNotIn(".workspace-toolbar { display: none; }", desktop_toolbar)

    def test_mobile_header_clears_ios_safe_area_and_keeps_touch_targets(self):
        mobile = self.css.split("@media (max-width: 760px)", 1)[1]
        self.assertIn("env(safe-area-inset-top)", mobile)
        self.assertIn("min-height: 44px", mobile)
        self.assertIn("height: 44px", mobile)

    def test_back_title_and_menu_behavior_are_wired(self):
        self.assertIn("function goBack()", self.js)
        self.assertIn("function syncMobileChrome()", self.js)
        self.assertIn("recordVisit(tab)", self.js)
        self.assertIn("restoreVisit(previous)", self.js)
        self.assertNotIn("frameHistory.back()", self.js)
        self.assertIn("workspaceMobileBack", self.js)
        self.assertIn("querySelectorAll('.mobile-menu-toggle')", self.topnav_js)
        self.assertIn("workspace-menu-open", self.topnav_js)
        self.assertIn("--workspace-nav-bottom", self.css)
        self.assertIn("syncMobileOverlayOffset", self.js)

    def test_mobile_header_does_not_restyle_erp_action_buttons(self):
        self.assertNotIn("erp-btn", self.html)
        self.assertNotIn(".erp-btn", self.css)


if __name__ == "__main__":
    unittest.main()
