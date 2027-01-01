"""Static contract checks for the PP Field AI iOS project.

These tests do not compile Swift and must never contact production hosts.
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
IOS = ROOT / "ios"


class IOSAppContractTests(unittest.TestCase):
    def test_project_and_docs_exist(self):
        self.assertTrue((IOS / "PPFieldAI.xcodeproj" / "project.pbxproj").is_file())
        self.assertTrue((IOS / "project.yml").is_file())
        self.assertTrue((ROOT / "docs" / "ios-development-plan.md").is_file())
        self.assertTrue((ROOT / "docs" / "ios-api-reference.md").is_file())
        self.assertTrue((ROOT / "docs" / "ios-release-testflight.md").is_file())

    def test_native_capabilities_are_present(self):
        sources = "\n".join(path.read_text(encoding="utf-8") for path in (IOS / "PPFieldAI").rglob("*.swift"))
        for needle in (
            "AVCaptureSession",
            "BGTaskSchedulerPermittedIdentifiers",
            "URLSessionConfiguration.background",
            "VNRecognizeTextRequest",
            "CLLocationManager",
            "LAContext",
            "kSecClassGenericPassword",
            "WKWebView",
            "sqlite3_open",
        ):
            haystack = sources + (IOS / "PPFieldAI" / "Info.plist").read_text(encoding="utf-8")
            self.assertIn(needle, haystack, needle)

    def test_privacy_keys_and_no_hardcoded_secrets(self):
        plist = (IOS / "PPFieldAI" / "Info.plist").read_text(encoding="utf-8")
        for key in (
            "NSCameraUsageDescription",
            "NSPhotoLibraryUsageDescription",
            "NSPhotoLibraryAddUsageDescription",
            "NSLocationWhenInUseUsageDescription",
            "NSFaceIDUsageDescription",
        ):
            self.assertIn(key, plist)
        joined = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in IOS.rglob("*") if path.is_file() and path.suffix in {".swift", ".plist", ".md", ".yml", ".example"})
        self.assertNotIn("invoice_production", joined)
        self.assertNotIn("192.168.7.202", joined)
        self.assertIsNone(re.search(r"SECRET_KEY\s*=\s*['\"][^'\"]+['\"]", joined))
        self.assertNotRegex(joined, r'(?i)(api[_-]?key|db_password|secret_key)\s*[:=]\s*["\'][^"\']+["\']')

    def test_bridge_does_not_change_browser_default(self):
        bridge = (ROOT / "static" / "field-native-bridge.js").read_text(encoding="utf-8")
        work = (ROOT / "static" / "field-work.js").read_text(encoding="utf-8")
        html = (ROOT / "templates" / "field_work.html").read_text(encoding="utf-8")
        self.assertIn("ppNativeReply", bridge)
        self.assertIn("nativeApp()", work)
        self.assertIn("field-native-bridge.js", html)
        self.assertIn("getUserMedia", work)
        self.assertIn("indexedDB.open('prasinos-field-photos'", work)

    def test_trilingual_native_strings_and_build_number(self):
        en = (IOS / "PPFieldAI" / "Resources" / "en.lproj" / "Localizable.strings").read_text(encoding="utf-8")
        zh = (IOS / "PPFieldAI" / "Resources" / "zh-Hans.lproj" / "Localizable.strings").read_text(encoding="utf-8")
        es = (IOS / "PPFieldAI" / "Resources" / "es.lproj" / "Localizable.strings").read_text(encoding="utf-8")
        self.assertIn('"tab.orders" = "Jobs";', en)
        self.assertIn('"tab.orders" = "工单";', zh)
        self.assertIn('"tab.camera" = "Cámara";', es)
        self.assertIn('"tab.orders" = "Trabajos";', es)
        self.assertIn('"tab.ledger" = "Registros";', es)
        self.assertIn('"tab.ledger" = "Logs";', en)
        self.assertIn('"tab.ledger" = "日志";', zh)
        self.assertNotIn('"tab.ledger" = "台账";', zh)
        self.assertNotIn("工作日志", zh)
        self.assertIn('"tab.profile" = "Perfil";', es)
        self.assertIn('"settings.logout" = "Sign out";', en)
        self.assertIn('"camera.album" = "Album";', en)
        self.assertIn('"camera.capture" = "Capture";', en)
        self.assertIn('"settings.logout" = "退出登录";', zh)
        self.assertIn('"camera.album" = "相册";', zh)
        self.assertIn('"camera.capture" = "拍照";', zh)
        self.assertIn('"settings.logout" = "Cerrar sesión";', es)
        self.assertIn('"camera.album" = "Galería";', es)
        self.assertIn('"camera.capture" = "Tomar foto";', es)
        plist = (IOS / "PPFieldAI" / "Info.plist").read_text(encoding="utf-8")
        self.assertIn("<string>es</string>", plist)
        project = (IOS / "project.yml").read_text(encoding="utf-8")
        self.assertIn("CURRENT_PROJECT_VERSION: 17", project)
        html = (ROOT / "templates" / "field_work.html").read_text(encoding="utf-8")
        self.assertIn("我的报销", html)
        self.assertIn("我的工资", html)
        self.assertIn("我的信息", html)
        self.assertIn('data-self-service="expenses"', html)
        self.assertIn('data-self-service="pay"', html)
        self.assertIn('data-self-service="info"', html)
        self.assertNotIn("url_for('users')", html)
        tabs = (IOS / "PPFieldAI" / "UI" / "MainTabView.swift").read_text(encoding="utf-8")
        self.assertNotIn("LanguagePicker", tabs)
        self.assertNotIn(".id(model.languageRevision)", tabs)
        self.assertTrue((IOS / "PPFieldAI" / "App" / "L10n.swift").is_file())
        self.assertTrue((IOS / "PPFieldAI" / "Resources" / "field-i18n.js").is_file())
        self.assertTrue((IOS / "PPFieldAI" / "Resources" / "field-logo-128.png").is_file())
        self.assertTrue((ROOT / "static" / "field-logo-128.png").is_file())
        container = (IOS / "PPFieldAI" / "Web" / "WebContainer.swift").read_text(encoding="utf-8")
        self.assertIn("webViewWebContentProcessDidTerminate", container)
        self.assertIn("endLoading", container)
        self.assertIn("keepProfilePage", container)
        self.assertIn("MainActor.assumeIsolated", container)
        policy = (IOS / "PPFieldAI" / "Web" / "NavigationPolicy.swift").read_text(encoding="utf-8")
        self.assertIn("httpsUpgrade", policy)
        self.assertIn('path == "/language"', policy)
        self.assertIn("externalOpenURL", policy)
        self.assertIn("maps.apple.com", policy)
        self.assertIn("google.com", policy)
        self.assertIn("ppLanguage", container)
        self.assertIn("field-logo-128", container)
        self.assertIn("data-pp-official-logo", container)
        self.assertIn("paintOfficialLogo", container)
        self.assertIn("ppApplyFieldLanguage", (IOS / "PPFieldAI" / "Resources" / "native-enhance.js").read_text(encoding="utf-8"))
        self.assertIn("native-enhance", container)
        enhance = (IOS / "PPFieldAI" / "Resources" / "native-enhance.js").read_text(encoding="utf-8")
        self.assertIn("/reports/expenses", enhance)
        self.assertIn("/reports/payroll", enhance)
        self.assertNotIn("/workspace?source=field", enhance)
        self.assertIn("person_id=", enhance)
        self.assertIn("worker_id=", enhance)
        self.assertIn("period_start=", enhance)
        self.assertIn("/reports/payroll-details", enhance)
        self.assertIn("/employee-payments?employee_id=", enhance)
        self.assertIn("历史工资", enhance)
        self.assertIn("/edit", enhance)
        self.assertIn("开票概览", enhance)
        self.assertNotIn("'/users'", enhance)
        self.assertNotIn('"/users"', enhance)
        self.assertNotIn("data-workspace-route", enhance)
        self.assertIn("个人证书管理", enhance)
        self.assertIn("密码修改", enhance)
        self.assertIn("'address'", enhance)
        self.assertIn("'phone'", enhance)
        self.assertIn('name="address"', enhance)
        self.assertIn("data-pp-cert-delete", enhance)
        self.assertIn("'english_name'", enhance)
        self.assertIn("#userDetailsForm", enhance)
        self.assertIn("new FormData(form)", enhance)
        self.assertIn('enctype="multipart/form-data"', enhance)
        self.assertIn('name="client_id"', (ROOT / "templates" / "user_form.html").read_text(encoding="utf-8") + enhance)
        self.assertIn("country_code", enhance)
        self.assertIn("employee_grade_id", enhance)
        self.assertIn("default_language", enhance)
        self.assertIn("/api/v1/users/", enhance)
        self.assertIn("whatsapp", enhance)
        self.assertIn("data-attachment-row", enhance)
        self.assertIn("overviewPage", enhance)
        self.assertNotIn("indexOf('/workspace')", enhance)
        self.assertIn("pp-self-retry", enhance)
        self.assertIn("nav.back", (IOS / "PPFieldAI" / "UI" / "MainTabView.swift").read_text(encoding="utf-8") + (IOS / "PPFieldAI" / "Web" / "WebContainer.swift").read_text(encoding="utf-8"))
        self.assertIn("ppLanguage", enhance)
        self.assertIn("data-pp-official-logo", enhance)

    def test_internal_navigation_stays_in_app(self):
        policy = (IOS / "PPFieldAI" / "Web" / "NavigationPolicy.swift").read_text(encoding="utf-8")
        self.assertIn("baseURL?.host", policy)
        container = (IOS / "PPFieldAI" / "Web" / "WebContainer.swift").read_text(encoding="utf-8")
        self.assertIn("NavigationPolicy.isInternal", container)
        self.assertIn("staysInFieldApp", container)
        self.assertIn("isCompanyOverview", container)
        self.assertIn("/field/#ledger", (IOS / "PPFieldAI" / "App" / "AppModel.swift").read_text(encoding="utf-8"))
        self.assertIn("targetFrame == nil", container)
        self.assertIn("externalOpenURL", container)
        self.assertIn("createWebViewWith", container)


if __name__ == "__main__":
    unittest.main()
