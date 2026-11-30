"""作废工资单可重新生成，以及飞机落地后租车计入租车驾驶工资。"""
import importlib.util
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from flask import Flask, request

from employee_finance import (
    PAYROLL_OVERLAP_IGNORED_STATUSES,
    _active_payment_id_for_source_key,
    _insert_payment,
    payroll_generate_flash,
)
from invoice_tool.payroll.calculations import aggregate_payroll_rows, payroll_component_rows
from invoice_tool.presentation.value_helpers import to_float as _to_float
from invoice_tool.service_reports.forms import report_worker_rows_from_form
from rate_engine import flight_post_landing_rental_rate_type
from trip_policy import normalize_trip_type

ROOT = Path(__file__).resolve().parents[1]


def to_float(value, default=0):
    return _to_float(value, default)


class PayrollGenerateFlashTest(unittest.TestCase):
    def test_unbilled_period_is_not_a_pay_difference_warning(self):
        message, category = payroll_generate_flash(2, 0, [
            {"status": "unbilled"},
            {"status": "rounding"},
        ])
        self.assertEqual(category, "success")
        self.assertNotIn("工资差额", message)
        self.assertIn("已生成 2 张付款单", message)

    def test_zero_created_because_active_slips_exist_is_explicit(self):
        message, category = payroll_generate_flash(0, 3, [{"status": "unbilled"}])
        self.assertEqual(category, "warning")
        self.assertIn("未生成新付款单", message)
        self.assertIn("3 张有效工资付款单", message)
        self.assertNotIn("工资差额", message)
        self.assertIn("已取消或已驳回", message)

    def test_active_slip_skip_still_reports_a_real_difference(self):
        message, category = payroll_generate_flash(0, 1, [{"status": "supplement"}])
        self.assertEqual(category, "warning")
        self.assertIn("未生成新付款单", message)
        self.assertIn("工资差额", message)

    def test_real_difference_after_new_slips_keeps_the_existing_warning(self):
        message, category = payroll_generate_flash(1, 0, [{"status": "negative_review"}])
        self.assertEqual(category, "warning")
        self.assertIn("已生成 1 张付款单", message)
        self.assertIn("工资差额", message)


class ActiveSourceKeyTest(unittest.TestCase):
    def _api(self, row):
        seen = {}

        class Result:
            def fetchone(self):
                return row

        class DB:
            def execute(self, sql, params=()):
                seen["sql"] = sql
                seen["params"] = params
                return Result()

        return {"db": lambda: DB()}, seen

    def test_lookup_ignores_cancelled_and_rejected(self):
        api, seen = self._api(None)
        self.assertIsNone(_active_payment_id_for_source_key(api, "payroll:system_payroll:7:2026-08-03"))
        self.assertIn("status not in", seen["sql"])
        self.assertEqual(seen["params"][0], "payroll:system_payroll:7:2026-08-03")
        self.assertEqual(set(seen["params"][1:]), set(PAYROLL_OVERLAP_IGNORED_STATUSES))
        self.assertEqual(set(PAYROLL_OVERLAP_IGNORED_STATUSES), {"cancelled", "rejected"})

    def test_active_slip_still_skips_insert(self):
        api, seen = self._api({"id": 44})
        payment_id, inserted = _insert_payment(
            api, employee_id=7, payment_type="salary", gross_amount=100,
            source_type="system_payroll",
            source_key="payroll:system_payroll:7:2026-08-03",
        )
        self.assertEqual((payment_id, inserted), (44, False))
        self.assertIn("cancelled", seen["params"])
        self.assertIn("rejected", seen["params"])


class FlightRentalPayrollTest(unittest.TestCase):
    def entry(self, **overrides):
        row = dict(
            worker_id=1, worker_name="Pilot", grade_name="Field",
            car_allowance_method="mileage", base_salary=0, meal_daily_amount=12,
            car_mileage_rate=0.5, rental_driving_hourly_rate=15, standard_hourly_rate=20,
            transport_hourly_rate=10, overtime_hourly_rate=30, holiday_hourly_rate=40,
            attendance_date="2026-08-03", service_order_id=4, order_number="SO-1",
            client_name="Site", report_id=9, worker_travel_mode="flight",
            worker_driving_miles=80, worker_travel_hours=6,
            worker_public_transport_hours=5, public_transport_hours=5,
            flight_rental_hours=2, flight_rental_miles=35,
            standard_hours=8, transport_hours=11, overtime_hours=0, holiday_hours=0,
        )
        row.update(overrides)
        return row

    def pay(self, entries, method_rates=None):
        calls = []

        def resolver(_worker_id, _work_date, rate_type):
            calls.append(rate_type)
            if method_rates and rate_type in method_rates:
                return method_rates[rate_type]
            if rate_type == "rental_drive_hours":
                return 18
            if rate_type == "mileage":
                return 0.7
            if rate_type == "regular_hours":
                return 20
            return 0

        rows, totals = aggregate_payroll_rows(
            entries, [], {"report_writing_fee": 0}, date(2026, 8, 3), rate_resolver=resolver,
        )
        return rows, totals, calls

    def test_post_landing_rental_uses_rental_rate_and_not_driving_pay(self):
        self.assertEqual(flight_post_landing_rental_rate_type(), "rental_drive_hours")
        rows, totals, calls = self.pay([self.entry()])
        row = rows[0]
        self.assertEqual(row["rental_driving_hours"], 2)
        self.assertEqual(row["rental_driving_miles"], 35)
        self.assertEqual(row["rental_driving_allowance"], 36)
        self.assertEqual(row["transport_pay"], 36)
        self.assertEqual(row["self_drive_allowance"], 0)
        self.assertEqual(row["following_allowance"], 0)
        self.assertEqual(row["driving_miles"], 0)
        self.assertEqual(row["following_travel_hours"], 0)
        self.assertEqual(row["meal_allowance"], 12)
        self.assertEqual(row["attendance_days"], 1)
        self.assertEqual(row["standard_pay"], 160)
        self.assertEqual(totals["total_pay"], 208)
        self.assertIn("rental_drive_hours", calls)
        self.assertNotIn("mileage", calls)
        components = payroll_component_rows(
            [self.entry()], [], {"report_writing_fee": 0}, date(2026, 8, 3),
            lambda *_args: 18 if _args[2] == "rental_drive_hours" else (20 if _args[2] == "regular_hours" else 0),
        )
        rental = next(item for item in components if item["component_code"] == "rental_driving_allowance")
        meal = next(item for item in components if item["component_code"] == "meal_allowance")
        self.assertEqual(rental["quantity"], 2)
        self.assertEqual(rental["amount"], 36)
        self.assertEqual(meal["amount"], 12)

    def test_flight_without_rental_and_rental_mode_stay_on_their_own_fields(self):
        plain, _, calls = self.pay([self.entry(
            flight_rental_hours=0, flight_rental_miles=0, worker_travel_hours=4,
        )])
        self.assertEqual(plain[0]["rental_driving_allowance"], 0)
        self.assertEqual(plain[0]["transport_pay"], 0)
        self.assertEqual(plain[0]["meal_allowance"], 12)
        self.assertNotIn("mileage", calls)

        rental_day = self.entry(
            worker_travel_mode="rental_drive", worker_travel_hours=3, worker_driving_miles=40,
            flight_rental_hours=9, flight_rental_miles=99,
        )
        rows, _, _calls = self.pay([rental_day])
        self.assertEqual(rows[0]["rental_driving_hours"], 3)
        self.assertEqual(rows[0]["rental_driving_miles"], 40)
        self.assertEqual(rows[0]["rental_driving_allowance"], 54)

    def test_no_car_allowance_records_rental_quantities_but_pays_zero(self):
        rows, _, calls = self.pay([self.entry(car_allowance_method="none")])
        self.assertEqual(rows[0]["rental_driving_hours"], 2)
        self.assertEqual(rows[0]["rental_driving_miles"], 35)
        self.assertEqual(rows[0]["rental_driving_allowance"], 0)
        self.assertEqual(rows[0]["meal_allowance"], 12)
        self.assertNotIn("rental_drive_hours", calls)

    def test_missing_columns_do_not_invent_rental_pay(self):
        row = self.entry()
        del row["flight_rental_hours"]
        del row["flight_rental_miles"]
        rows, _, _calls = self.pay([row])
        self.assertEqual(rows[0]["rental_driving_allowance"], 0)
        self.assertEqual(rows[0]["meal_allowance"], 12)


class FlightRentalFormTest(unittest.TestCase):
    def rows(self, **overrides):
        data = {
            "worker_user_id": ["7"],
            "worker_travel_mode": ["flight"],
            "worker_driving_miles": ["40"],
            "worker_travel_hours": ["3"],
            "worker_public_transport_hours": ["5"],
            "worker_work_description": ["到达后租车"],
            "worker_origin": ["Airport"],
            "worker_trip_type": ["one_way"],
            "worker_zero_mileage_confirmed": ["0"],
            "worker_flight_rental_hours": ["1.5"],
            "worker_flight_rental_miles": ["22"],
        }
        data.update(overrides)
        app = Flask(__name__)
        with app.test_request_context(method="POST", data=data):
            return report_worker_rows_from_form(
                REPORT_TRAVEL_MODES={"self_drive", "flight", "following", "rental_drive"},
                normalize_trip_type=normalize_trip_type,
                request=request,
                to_float=to_float,
            )

    def test_flight_keeps_rental_fields_and_drops_flight_driving(self):
        row = self.rows()[0]
        self.assertEqual(row["driving_miles"], 0)
        self.assertEqual(row["travel_hours"], 0)
        self.assertEqual(row["public_transport_hours"], 5)
        self.assertEqual(row["flight_rental_hours"], 1.5)
        self.assertEqual(row["flight_rental_miles"], 22)

    def test_other_modes_drop_flight_rental_fields(self):
        row = self.rows(
            worker_travel_mode=["rental_drive"],
            worker_public_transport_hours=[""],
            worker_flight_rental_hours=["4"],
            worker_flight_rental_miles=["10"],
        )[0]
        self.assertEqual(row["driving_miles"], 40)
        self.assertEqual(row["travel_hours"], 3)
        self.assertEqual(row["flight_rental_hours"], 0)
        self.assertEqual(row["flight_rental_miles"], 0)

    def test_negative_flight_rental_is_rejected(self):
        with self.assertRaises(ValueError):
            self.rows(worker_flight_rental_hours=["-1"])

    def test_web_form_and_generate_dialog_expose_the_fields(self):
        form = (ROOT / "templates/service_report_form.html").read_text(encoding="utf-8")
        script = (ROOT / "static/service-report.js").read_text(encoding="utf-8")
        view = (ROOT / "templates/service_report_view.html").read_text(encoding="utf-8")
        payments = (ROOT / "templates/employee_payments.html").read_text(encoding="utf-8")
        self.assertEqual(form.count('name="worker_flight_rental_hours"'), 2)
        self.assertEqual(form.count('name="worker_flight_rental_miles"'), 2)
        self.assertIn("flightRentalHours.readOnly = !isFlight", script)
        self.assertIn("落地后租车", view)
        self.assertIn('id="payrollPeriodStart"', payments)
        self.assertIn("已取消或已驳回的工资单可以重新生成", payments)


class PayrollSchemaContractTest(unittest.TestCase):
    def test_migration_and_snapshot_use_partial_unique_source_key(self):
        migration = (ROOT / "migrations/postgresql/0326-payroll-cancelled-source-and-flight-rental.sql").read_text(encoding="utf-8")
        schema = (ROOT / "tests/schema_postgresql.sql").read_text(encoding="utf-8")
        code = "\n".join(
            line for line in migration.splitlines() if not line.lstrip().startswith("--")
        )
        create_at = code.index(
            "CREATE UNIQUE INDEX IF NOT EXISTS employee_payment_orders_source_key_active_idx"
        )
        drop_at = code.index(
            "DROP CONSTRAINT IF EXISTS employee_payment_orders_source_key_key"
        )
        # Build the partial index first. Cancelled/rejected duplicates stay out of
        # it, so they do not have to be rewritten; active-key uniqueness is in
        # place before the old full unique constraint is removed.
        self.assertLess(create_at, drop_at)
        index_sql = code[create_at:code.index(";", create_at)]
        self.assertIn("IF NOT EXISTS", index_sql)
        self.assertIn("source_key IS NOT NULL", index_sql)
        self.assertIn("'cancelled'", index_sql)
        self.assertIn("'rejected'", index_sql)
        self.assertIn("ADD COLUMN IF NOT EXISTS flight_rental_hours", code)
        self.assertIn("ADD COLUMN IF NOT EXISTS flight_rental_miles", code)
        self.assertNotIn("DELETE ", code.upper())
        self.assertNotIn("TRUNCATE", code.upper())
        self.assertNotIn("UPDATE ", code.upper())
        self.assertNotIn("employee_payment_orders_source_key_key", schema)
        self.assertIn("employee_payment_orders_source_key_active_idx", schema)
        self.assertIn("flight_rental_hours double precision", schema)
        for name in ("cancelled", "rejected"):
            self.assertIn(name, schema[schema.index("employee_payment_orders_source_key_active_idx"):
                                        schema.index("employee_payment_orders_source_key_active_idx") + 400])

    def test_payroll_queries_select_flight_rental_columns(self):
        services = (ROOT / "invoice_tool/payroll/services.py").read_text(encoding="utf-8")
        labor = (ROOT / "invoice_tool/report_exports/labor.py").read_text(encoding="utf-8")
        for source in (services, labor):
            self.assertIn("service_report_workers.flight_rental_hours", source)
            self.assertIn("service_report_workers.flight_rental_miles", source)

    def test_upgrade_script_checks_database_identity_before_sql(self):
        import sys
        sys.path.insert(0, str(ROOT / "scripts"))
        module_path = ROOT / "scripts/upgrade_postgresql_0326.py"
        spec = importlib.util.spec_from_file_location("upgrade_postgresql_0326", module_path)
        upgrade = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(upgrade)
        identity = type("R", (), {"returncode": 0, "stdout": "other\n", "stderr": ""})()
        with patch.object(upgrade, "run", return_value=identity) as run:
            with patch("sys.argv", ["upgrade", "--database", "invoice_test"]):
                self.assertEqual(upgrade.main(), 1)
            run.assert_called_once()
            self.assertEqual(run.call_args.kwargs.get("sql"), "select current_database()")


if __name__ == "__main__":
    unittest.main()
