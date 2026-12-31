"""Run without PostgreSQL: python -m unittest discover -s tests -p test_unified_pwa_isolated.py."""
import unittest
from flask import Flask, jsonify
from pathlib import Path
from invoice_tool.mobile_distribution.pwa_routes import build_pwa_manifest, register_pwa_manifest_routes, register_service_worker_routes

ROOT = Path(__file__).resolve().parents[1]

class UnifiedPwaTests(unittest.TestCase):
    def test_real_manifest_and_root_worker_routes(self):
        app = Flask(__name__, static_folder=str(ROOT / "static"))
        register_pwa_manifest_routes(app, _cb_resolve_jsonify=lambda: jsonify)
        register_service_worker_routes(app, _cb_resolve_app=lambda: app)
        app.add_url_rule("/field/manifest.webmanifest", view_func=lambda: build_pwa_manifest(jsonify))
        with app.test_client() as client:
            main = client.get("/manifest.webmanifest")
            self.assertEqual(main.mimetype, "application/manifest+json")
            self.assertEqual(main.headers["Cache-Control"], "no-cache")
            data = main.get_json()
            self.assertEqual((data["id"], data["scope"], data["start_url"], data["display"]), ("/", "/", "/field/", "standalone"))
            self.assertEqual(data, client.get("/field/manifest.webmanifest").get_json())
            for icon in data["icons"]:
                response = client.get(icon["src"])
                self.assertEqual(response.status_code, 200)
                response.close()
            worker = client.get("/sw.js")
            self.assertEqual(worker.headers["Service-Worker-Allowed"], "/")
            self.assertEqual(worker.headers["Cache-Control"], "no-cache")
            self.assertNotIn("event.respondWith(", worker.get_data(as_text=True))
            worker.close()
    def test_templates_and_field_legacy_route_use_canonical_manifest(self):
        for file in ("base.html","field_work.html","mobile_clock_in.html"):
            text = (ROOT / "templates" / file).read_text(encoding="utf-8")
            self.assertIn("url_for('app_manifest')", text)
            self.assertIn("url_for('app_service_worker')", text)
        source = (ROOT / "field_work.py").read_text(encoding="utf-8")
        self.assertIn("return build_pwa_manifest(jsonify)", source)
        worker = (ROOT / "static/field-sw.js").read_text(encoding="utf-8")
        self.assertIn("credentials:'omit'", worker)
        self.assertIn("event.request.method !== 'GET'", worker)
        self.assertIn("url.pathname.startsWith('/api/')", worker)

if __name__ == "__main__":
    unittest.main()
