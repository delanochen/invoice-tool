"""Lyft 收据图片生成工具契约与计算回归。

不依赖数据库的部分直接运行；需要一次性 PostgreSQL 的 HTTP/权限冒烟测试在
INVOICE_TEST_DATABASE_URL 存在时自动启用（禁止连接生产库）。
"""
import io
import os
import random
import unittest
from pathlib import Path

from PIL import Image

from lyft_receipt_tool import (
    AVATAR_DIR,
    FONT_DIR,
    WIDTH,
    HEIGHT,
    build_receipt_data,
    estimate_standard_fare,
    normalize_ride_time,
    parse_ride_date,
    render_receipt_png,
    wait_time_fee,
)

REPO = Path(__file__).resolve().parent


def read(*parts):
    return REPO.joinpath(*parts).read_text(encoding="utf-8")


class LyftReceiptCalculationTest(unittest.TestCase):
    def test_date_and_time_input_formats(self):
        self.assertEqual(parse_ride_date("2026-12-22"), "12/22/26")
        self.assertEqual(len(parse_ride_date("").split("/")), 3)
        self.assertEqual(normalize_ride_time("7:53 PM"), "7:53 PM")
        self.assertEqual(normalize_ride_time("19:53"), "7:53 PM")
        self.assertEqual(normalize_ride_time("12:05 AM"), "12:05 AM")

    def test_wait_fee_matches_lyft_rate(self):
        self.assertEqual(wait_time_fee(2, 24), 1.02)
        self.assertAlmostEqual(wait_time_fee(5, 0), 2.12, places=2)

    def test_standard_fare_anchor_around_40_usd(self):
        rng = random.Random(7)
        fares = [estimate_standard_fare(26.6, 48, w, 0, rng) for w in (3, 5, 7)]
        for fare in fares:
            self.assertGreater(fare, 39.0)
            self.assertLess(fare, 42.0)
        # 等待更久，车费略增
        self.assertGreater(fares[-1], fares[0])

    def test_random_ranges_and_amount_identities(self):
        for seed in range(30):
            rng = random.Random(seed)
            data = build_receipt_data(
                {
                    "status_time": "9:32",
                    "ride_date": "2026-12-22",
                    "ride_time": "7:53 PM",
                    "miles": "26.6",
                    "minutes": "48",
                },
                rng=rng,
            )
            self.assertEqual(data["status_time"], "9:32")
            self.assertEqual(data["ride_date"], "12/22/26")
            self.assertEqual(data["ride_time"], "7:53 PM")
            self.assertTrue(5 <= data["battery"] <= 99)
            self.assertTrue(3 <= data["wait_minutes"] <= 7)
            self.assertTrue(0 <= data["wait_seconds"] <= 59)
            self.assertTrue(-3.0 <= data["promo"] <= 0.0)
            self.assertTrue(0.0 <= data["lyft_cash"] <= 0.45)
            self.assertEqual(len(data["visa_last4"]), 4)
            self.assertTrue(data["visa_last4"].isdigit())
            self.assertEqual(
                data["visa_amount"],
                round(data["standard_fare"] + data["wait_fee"] + data["promo"], 2),
            )
            self.assertEqual(
                data["total_charge"],
                round(data["visa_amount"] + data["lyft_cash"], 2),
            )
            self.assertTrue(data["avatar"] and Path(data["avatar"]).is_file())

    def test_render_returns_expected_png(self):
        rng = random.Random(20261224)
        data = build_receipt_data(
            {
                "status_time": "9:32",
                "ride_date": "2026-12-22",
                "ride_time": "7:53 PM",
                "miles": "26.6",
                "minutes": "48",
            },
            rng=rng,
        )
        png = render_receipt_png(data)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        with Image.open(io.BytesIO(png)) as im:
            self.assertEqual(im.size, (WIDTH, HEIGHT))
            self.assertEqual(im.mode, "RGB")

    def test_bundled_assets_exist(self):
        self.assertTrue((FONT_DIR / "Vera.ttf").is_file())
        self.assertTrue((FONT_DIR / "VeraBd.ttf").is_file())
        self.assertGreaterEqual(len(list(AVATAR_DIR.glob("*.jpg"))), 8)


class LyftReceiptWiringTest(unittest.TestCase):
    def test_menu_permission_key_and_default_roles(self):
        from invoice_tool.authorization.action_catalog import make_menu_permission_groups

        groups = make_menu_permission_groups(ROLE_OPTIONS={
            "admin": "管理员", "manager": "经理", "finance": "财务",
            "employee": "员工", "external_manager": "外部管理员", "external_employee": "外部员工",
        })
        utility = next(g for g in groups if g["label"] == "实用工具")
        keys = [item["key"] for item in utility["items"]]
        self.assertIn("lyft_receipt", keys)
        item = next(i for i in utility["items"] if i["key"] == "lyft_receipt")
        self.assertEqual(item["roles"], {"admin", "manager", "finance"})
        all_keys = [i["key"] for g in groups for i in g["items"]]
        self.assertEqual(all_keys.count("lyft_receipt"), 1)

    def test_app_registers_routes_and_sidebar_link(self):
        app_source = read("app.py")
        self.assertIn("from lyft_receipt_tool import register_lyft_receipt_routes", app_source)
        self.assertIn("register_lyft_receipt_routes(app, globals())", app_source)
        base = read("templates", "base.html")
        self.assertIn('nav_link("lyft_receipt_page", "Lyft 收据图片"', base)
        self.assertIn('"lyft_receipt_page"', base)
        self.assertIn('has_menu_permission("lyft_receipt")', base)
        self.assertTrue((REPO / "templates" / "lyft_receipt.html").is_file())
        self.assertIn('"Lyft 收据图片"', read("static", "ui-i18n.js"))

    @unittest.skipUnless(
        os.environ.get("INVOICE_TEST_DATABASE_URL"),
        "requires local disposable PostgreSQL (INVOICE_TEST_DATABASE_URL)",
    )
    def test_http_page_and_generate_with_local_postgres(self):
        import importlib.util
        import shutil
        import sys
        import tempfile

        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp = Path(tmp_dir)
            shutil.copyfile(REPO / "app.py", tmp / "app.py")
            sys.path.insert(0, str(tmp))
            try:
                spec = importlib.util.spec_from_file_location(
                    "invoice_tool_lyft_http_test", tmp / "app.py"
                )
                module = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(module)
                module.app.config.update(TESTING=True, SECRET_KEY="test-secret")
                module.app.template_folder = str(REPO / "templates")
                module.app.static_folder = str(REPO / "static")
                with module.app.app_context():
                    module.init_db()
                    admin_id = module.db().execute(
                        "select id from users where role = 'admin' order by id limit 1"
                    ).fetchone()["id"]
                client = module.app.test_client()
                with client.session_transaction() as sess:
                    sess["user_id"] = admin_id
                page = client.get("/lyft-receipt")
                self.assertEqual(page.status_code, 200)
                self.assertIn("/lyft-receipt/generate", page.get_data(as_text=True))
                resp = client.post(
                    "/lyft-receipt/generate",
                    data={
                        "status_time": "9:32", "ride_date": "2026-12-22",
                        "ride_time": "7:53 PM", "miles": "26.6", "minutes": "48",
                    },
                )
                self.assertEqual(resp.status_code, 200)
                self.assertIn("image/png", resp.headers["Content-Type"])
                self.assertTrue(resp.get_data().startswith(b"\x89PNG"))
            finally:
                sys.path.remove(str(tmp))


if __name__ == "__main__":
    unittest.main()
