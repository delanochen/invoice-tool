import json

from invoice_tool.commercial_billing import (
    canonical_commercial_rate_key,
    driving_rate_missing,
    driving_transport_amount,
    normalize_driving_mode,
    normalize_settlement_mode,
)
from invoice_tool.customer_reimbursements.item_forms import customer_reimbursement_items_from_form
from invoice_tool.customer_reimbursements.quotation_rows import build_quotation_settlement_rows
from invoice_tool.customer_reimbursements.rates import assert_contract_rates_covered
from invoice_tool.customer_reimbursements.support_helpers import _parse_quotation_revision_snapshot


class FakeForm:
    def __init__(self, values):
        self.values = values

    def getlist(self, name):
        return list(self.values.get(name, []))


class FakeRequest:
    def __init__(self, values):
        self.form = FakeForm(values)


def _calculate(row, sort_order):
    row = dict(row)
    row["sort_order"] = sort_order
    row["labor_total"] = (
        row["standard_hours"] * row["standard_rate"]
        + row["transport_hours"] * row["transport_rate"]
        + row["public_transport_hours"] * row["public_transport_rate"]
        + row["overtime_hours"] * row["overtime_rate"]
        + row["holiday_hours"] * row["holiday_rate"]
    )
    row["mileage_total"] = row["miles"] * row["mileage_rate"]
    row["total"] = row["labor_total"] + row["mileage_total"]
    return row


def _form_values():
    return {
        "worker_name": ["Ethan"],
        "project_date": ["2026-10-06"],
        "standard_hours": ["8"],
        "transport_hours": ["0"],
        "public_transport_hours": ["0"],
        "overtime_hours": ["0"],
        "holiday_hours": ["0"],
        "lodging": ["0"],
        "airfare": ["0"],
        "baggage": ["0"],
        "rental_car": ["0"],
        "fuel": ["0"],
        "parking": ["0"],
        "taxi": ["0"],
        "miles": ["123"],
        "other": ["0"],
        "source_report_id": ["10"],
        "source_worker_user_id": ["20"],
    }


def test_quotation_form_preserves_snapshot_rates_and_skips_contract_guard():
    guard_calls = []
    resolve_calls = []
    existing = [{
        "source_report_id": 10,
        "source_worker_user_id": 20,
        "worker_name": "Ethan",
        "project_date": "2026-10-06",
        "standard_rate": 0,
        "transport_rate": 0,
        "public_transport_rate": 0,
        "overtime_rate": 0,
        "holiday_rate": 0,
        "mileage_rate": 0,
    }]
    rows = customer_reimbursement_items_from_form(
        1,
        assert_contract_rates_covered=lambda *_: guard_calls.append(True),
        calculate_customer_reimbursement_item=_calculate,
        existing_items=existing,
        money_float=lambda value: float(value or 0),
        request=FakeRequest(_form_values()),
        resolve_contract_rates=lambda *_: (resolve_calls.append(True) or ({}, [])),
        settlement_basis="quotation",
        to_float=lambda value: float(value or 0),
        validate_fuel_reimbursement_allowed=lambda *_: None,
    )
    assert guard_calls == []
    assert resolve_calls == []
    assert rows[0]["miles"] == 123
    assert rows[0]["mileage_rate"] == 0
    assert rows[0]["mileage_total"] == 0


def test_contract_form_still_requires_contract_rates():
    guard_calls = []
    resolve_calls = []
    rates = {
        "standard_rate": 10,
        "transport_rate": 0,
        "public_transport_rate": 0,
        "overtime_rate": 0,
        "holiday_rate": 0,
        "mileage_rate": 1,
    }
    customer_reimbursement_items_from_form(
        1,
        assert_contract_rates_covered=lambda *_: guard_calls.append(True),
        calculate_customer_reimbursement_item=_calculate,
        money_float=lambda value: float(value or 0),
        request=FakeRequest(_form_values()),
        resolve_contract_rates=lambda *_: (resolve_calls.append(True) or (rates, [])),
        settlement_basis="contract",
        to_float=lambda value: float(value or 0),
        validate_fuel_reimbursement_allowed=lambda *_: None,
    )
    assert guard_calls == [True]
    assert resolve_calls == [True]


class _OrderConnection:
    def __init__(self, order):
        self.order = order

    def execute(self, _sql, _params=()):
        return self

    def fetchone(self):
        return self.order


def _missing_mileage_rates(**kwargs):
    try:
        assert_contract_rates_covered(
            1,
            [{"project_date": "2026-10-06", "miles": 10}],
            CUSTOMER_REIMBURSEMENT_RATE_FIELDS=[("mileage_rate", "mileage", "里程费")],
            resolve_contract_rates=lambda *_: ({"mileage_rate": 0}, ["里程费"]),
            used_customer_rate_fields=lambda _row: ["mileage_rate"],
            **kwargs,
        )
    except ValueError as exc:
        return str(exc)
    raise AssertionError("expected ValueError")


def test_missing_rate_error_hints_when_quotation_order_uses_contract_basis():
    message = _missing_mileage_rates(db=lambda: _OrderConnection({
        "quotation_id": 9,
        "contract_id": None,
        "settlement_basis": "contract_actual",
    }))
    assert "里程费（2026-10-06）" in message
    assert "该工单已挂报价单，但结算依据是合同费率；请将结算依据改为按报价结算。" in message


def test_missing_rate_error_skips_quotation_hint_when_contract_exists():
    message = _missing_mileage_rates(db=lambda: _OrderConnection({
        "quotation_id": 9,
        "contract_id": 4,
        "settlement_basis": "contract_actual",
    }))
    assert "客户费率未配置" in message
    assert "该工单已挂报价单" not in message


def test_missing_rate_error_format_has_no_none_or_tuple():
    rows = [{"project_date": "2026-10-06", "miles": 10}]
    try:
        assert_contract_rates_covered(
            1,
            rows,
            CUSTOMER_REIMBURSEMENT_RATE_FIELDS=[("mileage_rate", "mileage", "里程费")],
            resolve_contract_rates=lambda *_: ({"mileage_rate": 0}, ["里程费"]),
            used_customer_rate_fields=lambda _row: ["mileage_rate"],
        )
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected ValueError")
    assert "里程费（2026-10-06）" in message
    assert "None" not in message
    assert "('2026-10-06', '里程费')" not in message


class _Rows:
    def __init__(self, rows):
        self.rows = rows

    def fetchall(self):
        return self.rows


class _Conn:
    def execute(self, sql, _params=()):
        if "service_report_workers" in sql:
            return _Rows([{
                "worker_user_id": 8,
                "name": "Ethan",
                "driving_miles": 12,
                "travel_mode": "self_drive",
                "travel_hours": 1,
                "worker_public_transport_hours": 0,
            }])
        return _Rows([{"id": 5, "mileage_billing_method": "per_person"}])


def _production_revision(schedule, **extra):
    """生产快照：rate_schedule 先 dumps 成字符串，再随整份快照 dumps 一次。"""
    snapshot = {
        "driving_billing_mode": "mileage_only",
        "settlement_mode": "actual",
        "layout": "hourly",
        "pricing_type": "estimated",
        "gross_total": "110",
        "discount_amount": "0",
        "rate_schedule": json.dumps(schedule, ensure_ascii=False),
        "pricing_lines": json.dumps([{"key": "regular_hours", "rate": "110"}]),
        "travel_expenses": json.dumps([{"key": "airfare", "method": "actual_cost"}]),
    }
    snapshot.update(extra)
    return {"snapshot_json": json.dumps(snapshot, ensure_ascii=False), "total": "110"}


def _build_rows(revision, parse=_parse_quotation_revision_snapshot):
    return build_quotation_settlement_rows(
        {"id": 1},
        revision,
        _parse_quotation_revision_snapshot=parse,
        calculate_customer_reimbursement_item=lambda row, _order: row,
        canonical_commercial_rate_key=canonical_commercial_rate_key,
        db=lambda: _Conn(),
        driving_rate_missing=driving_rate_missing,
        driving_transport_amount=driving_transport_amount,
        money_decimal=lambda value: value,
        money_float=lambda value: float(value),
        normalize_driving_mode=normalize_driving_mode,
        normalize_settlement_mode=normalize_settlement_mode,
        report_actual_date=lambda _report: "2026-11-01",
        split_report_labor_hours=lambda _report, _count: {
            "standard_hours": 8,
            "travel_hours": 0,
            "public_transport_hours": 0,
            "overtime_hours": 0,
            "holiday_hours": 0,
        },
        to_float=lambda value: float(value or 0),
    )


def test_double_encoded_snapshot_resolves_regular_and_mileage_rates():
    schedule = [
        {"key": "regular_hours", "label": "Regular Labor", "unit": "Per Hour", "rate": "110"},
        {"key": "mileage", "label": "Mileage", "unit": "Per Mile", "rate": "1"},
    ]
    revision = _production_revision(schedule)
    parsed = _parse_quotation_revision_snapshot(revision)
    assert isinstance(parsed["rate_schedule"], list)
    assert parsed["rate_schedule"][0]["rate"] == "110"
    assert isinstance(parsed["pricing_lines"], list)
    assert isinstance(parsed["travel_expenses"], list)
    # 即使外层解析没有再拆字符串，结算行生成也要再解一层。
    raw_parse = lambda item: json.loads(item["snapshot_json"])
    rows = _build_rows(revision, parse=raw_parse)
    assert rows[0]["standard_rate"] == 110.0
    assert rows[0]["mileage_rate"] == 1.0
    assert _build_rows(revision)[0]["mileage_rate"] == 1.0


def test_explicit_zero_rate_is_configured():
    revision = _production_revision([
        {"key": "regular_hours", "rate": "110"},
        {"key": "mileage", "rate": "0"},
    ])
    rows = _build_rows(revision)
    assert rows[0]["mileage_rate"] == 0.0
    assert rows[0]["standard_rate"] == 110.0


def test_empty_quotation_schedule_blocks_settlement():
    revision = _production_revision([])
    try:
        _build_rows(revision)
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected ValueError")
    assert "没有可用的费率表" in message


def test_fixed_price_quote_without_schedule_still_builds_rows():
    revision = _production_revision([], settlement_mode="fixed", pricing_type="fixed")
    rows = _build_rows(revision)
    assert rows[0]["standard_rate"] == 0.0
    assert rows[0]["mileage_rate"] == 0.0


def test_missing_mileage_key_is_not_treated_as_zero():
    revision = _production_revision([{"key": "regular_hours", "rate": "110"}])
    try:
        _build_rows(revision)
    except ValueError as exc:
        message = str(exc)
    else:
        raise AssertionError("expected ValueError")
    assert "自驾里程单价" in message
