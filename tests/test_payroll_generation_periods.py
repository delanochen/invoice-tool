"""生成工资付款单：只提供 14 天发薪周期，并拒绝网格外的开始日期。"""
import unittest
from datetime import date, timedelta
from unittest.mock import patch

from invoice_tool.payroll.calculations import (
    payroll_generation_period_options,
    payroll_period_dates,
    payroll_period_grid_error,
)
from invoice_tool.payroll.services import build_payroll_services

CYCLE = date(2026, 7, 6)


def _current(today, cycle=CYCLE):
    services = build_payroll_services({
        "get_setting": lambda key, default="": cycle.isoformat() if key == "payroll_cycle_start" else default,
    })
    return services["current_payroll_period_start"](today)


def _options(today, ranges=(), cycle=CYCLE):
    current = _current(today, cycle)
    return payroll_generation_period_options(cycle, current, today, ranges)


class PayrollGenerationPeriodOptionsTest(unittest.TestCase):
    def test_window_is_six_ended_plus_current_plus_next(self):
        today = date(2026, 11, 30)
        options = _options(today)
        self.assertEqual(
            [date(2026, 8, 31) + timedelta(days=14 * index) for index in range(8)],
            [option["start"] for option in options],
        )
        self.assertEqual([5, 6, 7, 8, 9, 10, 11, 12], [option["number"] for option in options])
        current = options[-2]
        upcoming = options[-1]
        self.assertEqual(date(2026, 11, 23), current["start"])
        self.assertFalse(current["ended"])
        self.assertEqual(date(2026, 12, 7), upcoming["start"])
        self.assertEqual(
            "第11期 11/23–12/06 · 12/20发薪",
            current["label"],
        )
        self.assertEqual(
            "第12期 2026/12/07–2026/12/20 · 2027/01/03发薪",
            upcoming["label"],
        )
        period_end, pay_date = payroll_period_dates(current["start"])
        self.assertEqual(period_end, current["end"])
        self.assertEqual(pay_date, current["pay_date"])

    def test_year_crossing_period_shows_year_on_each_date(self):
        options = _options(date(2027, 1, 10))
        period = next(option for option in options if option["number"] == 13)
        self.assertEqual(
            "第13期 2026/12/21–2027/01/03 · 2027/01/17发薪",
            period["label"],
        )

    def test_default_is_latest_ended_period_without_active_slips(self):
        today = date(2026, 11, 30)
        ranges = [
            (date(2026, 11, 9), date(2026, 11, 22)),
            (date(2026, 10, 12), date(2026, 10, 25)),
            (date(2026, 10, 12), date(2026, 10, 25)),
        ]
        options = _options(today, ranges)
        selected = [option for option in options if option["selected"]]
        self.assertEqual([date(2026, 10, 26)], [option["start"] for option in selected])
        period_eight = next(option for option in options if option["number"] == 8)
        self.assertEqual(2, period_eight["slip_count"])
        self.assertEqual(
            "第8期 10/12–10/25 · 11/08发薪（已有2张付款单）",
            period_eight["text"],
        )
        self.assertIn("该周期已有2张付款单", period_eight["warning"])
        self.assertNotIn("重叠", period_eight["warning"])
        marked = _options(today, ranges + [(date(2026, 10, 11), date(2026, 10, 24))])
        overlapped = next(option for option in marked if option["number"] == 8)
        self.assertIn("已有付款单 10/11–10/24 与第8期重叠，生成时会被拒绝。", overlapped["warning"])
        self.assertIn("该周期已有2张付款单", overlapped["warning"])
        period_seven = next(option for option in marked if option["number"] == 7)
        self.assertIn("10/11–10/24 与第7期重叠", period_seven["warning"])
        self.assertEqual(0, period_seven["slip_count"])
        self.assertNotIn("已有", period_seven["text"])

    def test_default_falls_back_to_latest_ended_when_every_ended_period_has_slips(self):
        today = date(2026, 8, 3)
        ranges = [
            (date(2026, 7, 6), date(2026, 7, 19)),
            (date(2026, 7, 20), date(2026, 8, 2)),
        ]
        options = _options(today, ranges)
        self.assertEqual(
            [date(2026, 7, 6), date(2026, 7, 20), date(2026, 8, 3), date(2026, 8, 17)],
            [option["start"] for option in options],
        )
        self.assertEqual(date(2026, 7, 20), next(option["start"] for option in options if option["selected"]))

    def test_default_is_current_period_before_any_period_has_ended(self):
        today = date(2026, 7, 10)
        options = _options(today)
        self.assertEqual([date(2026, 7, 6), date(2026, 7, 20)], [option["start"] for option in options])
        self.assertTrue(options[0]["selected"])
        self.assertFalse(options[0]["ended"])

    def test_off_grid_period_is_rejected_with_neighboring_grid_dates(self):
        self.assertIsNone(payroll_period_grid_error(CYCLE, date(2026, 10, 12)))
        self.assertIsNone(payroll_period_grid_error(CYCLE, CYCLE))
        message = payroll_period_grid_error(CYCLE, date(2026, 10, 11))
        self.assertIn("2026-10-11 不在发薪周期上", message)
        self.assertIn("2026-09-28", message)
        self.assertIn("2026-10-12", message)
        early = payroll_period_grid_error(CYCLE, date(2026, 7, 5))
        self.assertIn("早于发薪周期起点 2026-07-06", early)


class PayrollGenerationPeriodRouteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import app as app_module
        cls.module = app_module
        cls.module.app.config.update(TESTING=True, SECRET_KEY="payroll-period-secret")

    def setUp(self):
        with self.module.app.app_context():
            db = self.module.db()
            db.execute("delete from employee_payment_components where payment_order_id in "
                       "(select id from employee_payment_orders where source_key like 'period-grid:%')")
            db.execute("delete from employee_payment_orders where source_key like 'period-grid:%'")
            self.admin_id = db.execute(
                "insert into users (name,email,password_hash,role,is_active,created_at)"
                " values ('Period Admin','payroll-period-admin@test.invalid','unused','admin',1,?)",
                (self.module.now(),),
            ).lastrowid
            previous = db.execute(
                "select value from settings where key='payroll_cycle_start'"
            ).fetchone()
            self.previous_cycle = previous["value"] if previous else None
            self.module.set_setting("payroll_cycle_start", "2026-07-06")
            db.commit()
        self.http = self.module.app.test_client()
        with self.http.session_transaction() as session:
            session["user_id"] = self.admin_id

    def tearDown(self):
        with self.module.app.app_context():
            db = self.module.db()
            db.execute("delete from employee_payment_orders where source_key like 'period-grid:%'")
            db.execute("delete from users where email='payroll-period-admin@test.invalid'")
            if self.previous_cycle is None:
                db.execute("delete from settings where key='payroll_cycle_start'")
            else:
                self.module.set_setting("payroll_cycle_start", self.previous_cycle)
            db.commit()

    def _slip(self, source_number, status="draft", suffix="a", payment_type="salary", source_type="system_payroll"):
        with self.module.app.app_context():
            db = self.module.db()
            db.execute(
                "insert into employee_payment_orders (payment_number,employee_id,payment_type,status,"
                "currency,gross_amount,advance_offset,other_adjustment,net_amount,description,"
                "source_type,source_number,source_key,created_by,created_at,updated_at) "
                "values (?,?,?,?,'USD',100,0,0,100,'seed',?,?,?,?,?,?)",
                (f"SL-GRID-{suffix}", self.admin_id, payment_type, status, source_type,
                 source_number, f"period-grid:{suffix}", self.admin_id,
                 self.module.now(), self.module.now()),
            )
            db.commit()

    def test_dialog_lists_periods_marks_slips_and_selects_latest_open_ended_period(self):
        self._slip("2026-11-09~2026-11-22", suffix="p10")
        self._slip("2026-10-12~2026-10-25", suffix="p8a")
        self._slip("2026-10-12~2026-10-25", suffix="p8b")
        self._slip("2026-10-26~2026-11-08", status="cancelled", suffix="p9-cancelled")
        self._slip("2026-10-26~2026-11-08", status="rejected", suffix="p9-rejected")
        self._slip("2026-10-11~2026-10-24", suffix="off-grid")
        self._slip("2026-10-12~2026-10-25", suffix="expense", payment_type="expense", source_type="expense")
        frozen = date(2026, 11, 30)

        class FrozenDate(date):
            @classmethod
            def today(cls):
                return frozen

        with patch("employee_finance.date", FrozenDate):
            response = self.http.get("/employee-payments")
        self.assertEqual(200, response.status_code)
        page = response.get_data(as_text=True)
        dialog = page.split('id="payrollGenerate"', 1)[1].split("</dialog>", 1)[0]
        self.assertIn('<select name="period_start"', dialog)
        self.assertNotIn('type="date"', dialog)
        self.assertNotIn("disabled", dialog)
        self.assertIn(
            '<option value="2026-10-26" selected data-warning="">第9期 10/26–11/08 · 11/22发薪</option>',
            dialog,
        )
        self.assertIn("第8期 10/12–10/25 · 11/08发薪（已有2张付款单）", dialog)
        self.assertIn("已有付款单 10/11–10/24 与第8期重叠，生成时会被拒绝。", dialog)
        self.assertIn("已有付款单 10/11–10/24 与第7期重叠，生成时会被拒绝。", dialog)
        self.assertIn("第12期 2026/12/07–2026/12/20 · 2027/01/03发薪", dialog)
        self.assertEqual(8, dialog.count("<option "))

    def test_generate_rejects_off_grid_and_pre_cycle_dates(self):
        with self.module.app.app_context():
            before = self.module.db().execute(
                "select count(*) c from employee_payment_orders"
            ).fetchone()["c"]
        response = self.http.post(
            "/employee-payments/generate-payroll",
            data={"period_start": "2026-10-11"},
            follow_redirects=True,
        )
        self.assertEqual(200, response.status_code)
        page = response.get_data(as_text=True)
        self.assertIn("2026-10-11 不在发薪周期上", page)
        self.assertIn("2026-10-12", page)
        self.assertIn("2026-09-28", page)
        early = self.http.post(
            "/employee-payments/generate-payroll",
            data={"period_start": "2026-07-05"},
            follow_redirects=True,
        )
        self.assertIn("早于发薪周期起点 2026-07-06", early.get_data(as_text=True))
        blank = self.http.post(
            "/employee-payments/generate-payroll",
            data={"period_start": "not-a-date"},
            follow_redirects=True,
        )
        self.assertIn("请选择有效的工资周期", blank.get_data(as_text=True))
        with self.module.app.app_context():
            after_rejects = self.module.db().execute(
                "select count(*) c from employee_payment_orders"
            ).fetchone()["c"]
        self.assertEqual(before, after_rejects)
        on_grid = self.http.post(
            "/employee-payments/generate-payroll",
            data={"period_start": "2026-10-12"},
            follow_redirects=True,
        )
        self.assertEqual(200, on_grid.status_code)
        self.assertNotIn("不在发薪周期上", on_grid.get_data(as_text=True))
        self.assertNotIn("早于发薪周期起点", on_grid.get_data(as_text=True))
