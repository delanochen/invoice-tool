"""工单日历改造契约：报工过滤、participant、翻月透传与入口文案。

这些用例只依赖纯函数与源码文本，不需要数据库；数据库级角色可见范围由
``test_calendar_map_module_contract.py`` 在一次性 PostgreSQL 上覆盖。
"""
import unittest
from datetime import date, timedelta
from pathlib import Path

from invoice_tool.service_orders import calendar_map_services as services


REPO_DIR = Path(__file__).resolve().parent


class FakeConnection:
    def __init__(self, rows=None):
        self.sql = None
        self.params = None
        self._rows = rows or []

    def execute(self, sql, params=None):
        self.sql = sql
        self.params = list(params or [])
        return self

    def fetchall(self):
        return self._rows


def access_filters(calls):
    def factory(alias="service_orders"):
        calls.append(alias)
        return ["service_orders.client_id = ?"], [7]

    return factory


class CalendarScopeSqlTest(unittest.TestCase):
    def rows_for(self, scope):
        connection = FakeConnection()
        calls = []
        services.service_order_calendar_rows(
            date(2026, 12, 1),
            date(2026, 12, 31),
            db=lambda: connection,
            service_order_access_filters=access_filters(calls),
            scope=scope,
        )
        return connection, calls

    def test_employee_roles_use_own_report_days_without_assignment_table(self):
        for role in ("employee", "external_employee"):
            connection, calls = self.rows_for({"role": role, "user_id": 5})
            self.assertEqual(calls, [])
            self.assertIn("report_workers", connection.sql)
            self.assertIn("rw.user_id = ?", connection.sql)
            self.assertNotIn("user_service_orders", connection.sql)
            self.assertNotIn("service_orders.client_id = ?", connection.sql)
            self.assertNotIn("service_orders.has_report = 1", connection.sql)
            self.assertEqual(connection.params[-1], 5)

    def test_manager_admin_finance_see_all_orders(self):
        for role in ("manager", "admin", "finance"):
            connection, calls = self.rows_for({"role": role, "user_id": 5})
            self.assertEqual(calls, ["service_orders"])
            self.assertNotIn("rw.user_id = ?", connection.sql)
            self.assertNotIn("service_orders.has_report = 1", connection.sql)

    def test_external_manager_is_limited_to_client_report_days(self):
        connection, _ = self.rows_for({"role": "external_manager", "user_id": 5})
        self.assertIn("service_orders.client_id = ?", connection.sql)
        self.assertIn("service_orders.has_report = 1", connection.sql)
        self.assertIn(7, connection.params)

    def test_participant_adds_server_side_report_worker_filter(self):
        connection, _ = self.rows_for({"role": "manager", "user_id": 5, "participant": 9})
        self.assertIn("rw.user_id = ?", connection.sql)
        self.assertEqual(connection.params[-1], 9)

    def test_absent_participant_adds_no_filter(self):
        connection, _ = self.rows_for({"role": "manager", "user_id": 5, "participant": None})
        self.assertNotIn("rw.user_id = ?", connection.sql)

    def test_without_scope_keeps_previous_behaviour(self):
        connection, calls = self.rows_for(None)
        self.assertEqual(calls, ["service_orders"])
        self.assertNotIn("rw.user_id = ?", connection.sql)


class CalendarGridAndParticipantsTest(unittest.TestCase):
    def test_grid_covers_full_weeks(self):
        start, end = services.service_order_calendar_grid(2026, 12, date=date, timedelta=timedelta)
        self.assertEqual(start, date(2026, 11, 30))
        self.assertEqual(end, date(2027, 1, 3))
        self.assertEqual(start.weekday(), 0)
        self.assertEqual(end.weekday(), 6)

    def test_participants_derive_from_report_workers_and_exclude_admins(self):
        connection = FakeConnection()
        services.service_order_calendar_participants(2026, 12, db=lambda: connection, date=date, timedelta=timedelta)
        self.assertIn("service_report_workers", connection.sql)
        self.assertIn("not in ('admin', 'external_manager', 'external')", connection.sql)
        self.assertNotIn("user_service_orders", connection.sql)
        self.assertEqual(connection.params, ["2026-01-01", "2026-12-31"])

    def test_participants_window_is_twelve_months_up_to_the_visible_month(self):
        # 锚定可见月份而不是当前月份，翻月时名单与选中值都保持稳定。
        cases = {
            (2026, 1): ["2025-02-01", "2026-01-31"],
            (2026, 2): ["2025-03-01", "2026-02-28"],
            (2026, 12): ["2026-01-01", "2026-12-31"],
            (2027, 1): ["2026-02-01", "2027-01-31"],
        }
        for (year, month), expected in cases.items():
            connection = FakeConnection()
            services.service_order_calendar_participants(year, month, db=lambda: connection, date=date, timedelta=timedelta)
            self.assertEqual(connection.params, expected, f"{year}-{month}")


def parsed_iso_date(value):
    if not value:
        return None
    return date.fromisoformat(str(value)[:10])


def calendar_row(order_id, calendar_date, status="open"):
    return {
        "id": order_id,
        "order_number": f"SO{order_id:04d}",
        "client_order_number": f"CLIENT-{order_id}",
        "customer_name": "Customer",
        "client_name": f"Site {order_id}",
        "buyer_owner": "Owner",
        "status": status,
        "invoice_count": 0,
        "paid_invoice_count": 0,
        "work_order_type_name": "Service",
        "start_date": calendar_date,
        "calendar_date": calendar_date,
        "has_report": 1,
    }


class CalendarWeeksEventsTest(unittest.TestCase):
    def build_weeks(self, rows, status_labels=None):
        return services.service_order_calendar_weeks(
            2026,
            12,
            STATUS_LABELS=status_labels or {},
            assign_service_order_calendar_lanes=services.assign_service_order_calendar_lanes,
            app_today=lambda: date(2026, 12, 6),
            client_order_number_warning=lambda customer, number: "" if number else "missing",
            date=date,
            parsed_iso_date=parsed_iso_date,
            service_order_calendar_rows=lambda start, end, scope=None: rows,
            timedelta=timedelta,
            url_for=lambda endpoint, **kwargs: f"/{endpoint}/{kwargs.get('order_id', '')}",
        )

    def test_events_carry_status_label_and_day_position(self):
        rows = [calendar_row(1, "2026-12-03"), calendar_row(1, "2026-12-05")]
        weeks = self.build_weeks(rows, status_labels={"open": "进行中"})
        events = [event for week in weeks for day in week for event in day["events"]]
        self.assertEqual(sorted((event["day_index"], event["total_days"]) for event in events), [(1, 2), (2, 2)])
        self.assertTrue(all(event["status_label"] == "进行中" for event in events))
        self.assertTrue(all(event["detail_url"] == "/service_order_detail/1" for event in events))

    def test_status_labels_reuse_the_shared_catalog_without_a_local_copy(self):
        # 不再自带一份中文状态表：标签只来自注入的 STATUS_LABELS。
        self.assertFalse(hasattr(services, "SERVICE_ORDER_STATUS_TEXT"))
        catalog = {"not_started": "未开始", "open": "进行中", "settling": "结算中", "closed": "已关闭"}
        rows = [
            calendar_row(1, "2026-12-01", "not_started"),
            calendar_row(2, "2026-12-02", "open"),
            calendar_row(3, "2026-12-03", "settling"),
            calendar_row(4, "2026-12-04", "closed"),
        ]
        weeks = self.build_weeks(rows, status_labels=catalog)
        labels = {event["order_id"]: event["status_label"] for week in weeks for day in week for event in day["events"]}
        self.assertEqual(labels, {1: "未开始", 2: "进行中", 3: "结算中", 4: "已关闭"})
        for event in (event for week in weeks for day in week for event in day["events"]):
            self.assertNotIn("status_text", event)


class CalendarTemplateContractTest(unittest.TestCase):
    def setUp(self):
        self.page = (REPO_DIR / "templates" / "service_order_calendar.html").read_text(encoding="utf-8")
        self.month = (REPO_DIR / "templates" / "_service_order_calendar_month.html").read_text(encoding="utf-8")

    def test_month_links_forward_participant(self):
        self.assertIn("participant_suffix", self.page)
        self.assertIn("&participant=", self.page)
        self.assertIn("?participant=", self.page)

    def test_participant_filter_is_server_rendered_and_optional(self):
        self.assertIn("show_participant_filter", self.page)
        self.assertIn('name="participant"', self.page)
        self.assertIn("全部人员", self.page)

    def test_month_without_reports_for_the_selected_person_shows_empty_state(self):
        self.assertIn("participant_empty", self.month)
        self.assertIn("本月该人员没有报工记录", self.month)
        self.assertIn("data-calendar-empty", self.month)

    def test_route_keeps_the_selection_and_flags_the_empty_month(self):
        source = (REPO_DIR / "invoice_tool" / "service_orders" / "calendar_map_routes.py").read_text(encoding="utf-8")
        self.assertIn('"participant_empty"', source)
        self.assertIn("event_total", source)

    def test_status_chip_reuses_status_label(self):
        self.assertIn("event.status_label", self.month)
        self.assertNotIn("status_text", self.month)

    def test_compact_dots_are_limited_to_three_with_overflow(self):
        self.assertIn("day.events[:3]", self.month)
        self.assertIn("calendar-dot-more", self.month)
        self.assertIn("day.events|length - 3", self.month)

    def test_expanded_detail_is_inserted_below_the_grid(self):
        self.assertIn('id="calendarDayDetail"', self.page)
        self.assertIn("calendar-day-detail-body", self.page)
        self.assertIn("data-calendar-collapse", self.page)

    def test_infinite_scroll_uses_fragment_endpoint_and_participant(self):
        script = (REPO_DIR / "static" / "work-calendar.js").read_text(encoding="utf-8")
        self.assertIn("IntersectionObserver", script)
        self.assertIn("/service-orders/calendar/month", script)
        self.assertIn("params.set(\"participant\", participant)", script)
        self.assertIn("localStorage", script)


class FieldWorkEntryContractTest(unittest.TestCase):
    def test_profile_entry_is_permission_gated_and_role_specific(self):
        html = (REPO_DIR / "templates" / "field_work.html").read_text(encoding="utf-8")
        self.assertIn("has_action_permission('service_order_calendar', 'view')", html)
        self.assertIn("url_for('service_order_calendar')", html)
        self.assertIn("我的工作日历", html)
        self.assertIn("工作日历", html)


if __name__ == "__main__":
    unittest.main()
