"""Business dates follow America/Chicago even when the process clock is UTC.

2026-12-01 02:00 UTC is still 2026-11-30 20:00 in Chicago. Form defaults and
document-number months must stay on that business date.
"""
import os
import secrets
import time
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from invoice_tool.app_settings.timezone import app_today


EVENING = datetime(2026, 12, 1, 2, 0, tzinfo=timezone.utc)
DAYTIME = datetime(2026, 12, 1, 18, 0, tzinfo=timezone.utc)


def _frozen(moment):
    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return moment.replace(tzinfo=None)
            return moment.astimezone(tz)

    return Frozen


ROOT = Path(__file__).resolve().parents[1]


class AppTodayHelperTest(unittest.TestCase):
    def setUp(self):
        self._previous_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()

    def tearDown(self):
        if self._previous_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._previous_tz
        time.tzset()

    def test_evening_and_daytime_use_chicago_and_invalid_zone_falls_back(self):
        chicago = ZoneInfo("America/Chicago")
        for moment, expected in ((EVENING, date(2026, 11, 30)), (DAYTIME, date(2026, 12, 1))):
            frozen = _frozen(moment)
            self.assertEqual(
                expected,
                app_today(app_timezone=lambda: chicago, datetime=frozen, ZoneInfo=ZoneInfo),
            )

            def broken():
                raise RuntimeError("missing zone")

            self.assertEqual(
                expected,
                app_today(app_timezone=broken, datetime=frozen, ZoneInfo=ZoneInfo),
            )
            self.assertEqual(expected, app_today(datetime=frozen, ZoneInfo=ZoneInfo))

    def test_ai_draft_dialog_does_not_default_from_utc_iso(self):
        source = (ROOT / "static" / "ai-daily-report-drafts.js").read_text(encoding="utf-8")
        self.assertNotIn("toISOString().slice(0, 10)", source)
        self.assertIn("dataset.businessToday", source)


class BusinessTodayFormsTest(unittest.TestCase):
    def setUp(self):
        self._previous_tz = os.environ.get("TZ")
        os.environ["TZ"] = "UTC"
        time.tzset()
        from flask import template_rendered
        from test_expense_on_behalf import ExpenseOnBehalfTest

        self.template_rendered = template_rendered

        self.fixture = ExpenseOnBehalfTest()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()
        self.module = self.fixture.app
        self.http = self.fixture.http
        with self.module.app.app_context():
            db = self.module.db()
            self.module.set_setting("app_timezone", "America/Chicago")
            db.execute(
                "insert into clients (client_number, name, short_name, created_at) values (?,?,?,?)",
                ("CL-TODAY", "Today Client", "Today", self.module.now()),
            )
            db.execute(
                "insert into projects (name, project_type, is_active, created_at) values (?,?,1,?)",
                ("Labor", "invoice", self.module.now()),
            )
            db.commit()
        self._save_source_report()

    def tearDown(self):
        if self._previous_tz is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = self._previous_tz
        time.tzset()

    def _save_source_report(self):
        data = dict(
            save_token=secrets.token_urlsafe(24),
            report_date="2026-09-01",
            actual_work_date="2026-09-01",
            arrival_time_hour="08",
            arrival_time_minute="00",
            departure_time_hour="16",
            departure_time_minute="00",
            has_customer_report="no",
            worker_user_id=str(self.fixture.people["Submitter"]),
            worker_travel_mode="self_drive",
            worker_driving_miles="12",
            worker_travel_hours="1",
            worker_public_transport_hours="0",
            worker_work_description="Original worker task",
            service_description="Original service",
            cabinet_number="CAB-1",
            departure_address="Hotel",
            site_address="Site address",
            mileage_billing_method="per_person",
        )
        response = self.http.post(f"/service-orders/{self.fixture.order}/reports/new", data=data)
        self.assertEqual(response.status_code, 302, response.location)
        with self.module.app.app_context():
            row = self.module.db().execute("select id from service_reports order by id desc").fetchone()
        self.source_report_id = row["id"]

    def _rendered(self, url, key):
        found = []

        def capture(sender, template, context, **kwargs):
            if key in context:
                found.append(context)

        self.template_rendered.connect(capture, self.module.app)
        try:
            response = self.http.get(url)
        finally:
            self.template_rendered.disconnect(capture, self.module.app)
        self.assertEqual(response.status_code, 200, getattr(response, "location", response.status_code))
        self.assertTrue(found, url)
        return found[-1]

    def _assert_defaults(self, expected, prefix):
        from unittest.mock import patch

        with patch.object(self.module, "datetime", _frozen(
            EVENING if expected == date(2026, 11, 30) else DAYTIME
        )):
            self.fixture.login("Submitter")
            report_url = f"/service-orders/{self.fixture.order}/reports/new"
            created = self._rendered(report_url, "report")
            self.assertEqual(created["report"]["report_date"], expected.isoformat())
            self.assertEqual(created["report"]["actual_work_date"], expected.isoformat())
            copied = self._rendered(f"{report_url}?copy_from={self.source_report_id}", "report")
            self.assertEqual(copied["report"]["report_date"], expected.isoformat())
            self.assertEqual(copied["report"]["actual_work_date"], expected.isoformat())
            self.assertEqual(copied["report"]["cabinet_number"], "CAB-1")
            expense = self._rendered(f"/service-orders/{self.fixture.order}/expenses/new", "expense")
            self.assertEqual(expense["expense"]["expense_date"], expected.isoformat())
            self.assertTrue(expense["expense"]["expense_number"].startswith(f"EX{prefix}"))

            self.fixture.login("Manager")
            invoice = self._rendered("/invoices/new", "defaults")
            self.assertEqual(invoice["defaults"]["issue_date"], expected.isoformat())
            self.assertEqual(
                invoice["defaults"]["due_date"],
                (expected + timedelta(days=30)).isoformat(),
            )
            self.assertTrue(invoice["defaults"]["invoice_number"].startswith(f"IN-{prefix}-"))
            quote = self._rendered("/quotations/new?layout=hourly", "defaults")
            self.assertEqual(quote["defaults"]["quotation_date"], expected.isoformat())
            self.assertEqual(
                quote["defaults"]["valid_until"],
                (expected + timedelta(days=30)).isoformat(),
            )
            self.assertTrue(quote["defaults"]["quotation_number"].startswith(f"QT{prefix}"))

            with self.module.app.app_context():
                self.assertTrue(self.module.next_service_order_number().startswith(f"SO{prefix}"))
                self.assertTrue(self.module.next_contract_number().startswith(f"CT{expected:%y}"))

    def test_evening_chicago_stays_on_previous_calendar_day(self):
        self._assert_defaults(date(2026, 11, 30), "2611")

    def test_daytime_chicago_matches_that_calendar_day(self):
        self._assert_defaults(date(2026, 12, 1), "2612")
