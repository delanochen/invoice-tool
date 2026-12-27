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

    def test_internal_navigation_stays_in_app(self):
        policy = (IOS / "PPFieldAI" / "Web" / "NavigationPolicy.swift").read_text(encoding="utf-8")
        self.assertIn("baseURL?.host", policy)
        container = (IOS / "PPFieldAI" / "Web" / "WebContainer.swift").read_text(encoding="utf-8")
        self.assertIn("NavigationPolicy.isInternal", container)
        self.assertIn("targetFrame == nil", container)


if __name__ == "__main__":
    unittest.main()
