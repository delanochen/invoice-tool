"""工时拆分与工资聚合的纯计算层。

这一层刻意不 import ``app`` / ``flask`` / ``db``，也就不会和根模块形成循环依赖。
凡是对外部世界的依赖都由 :mod:`services` 注入：

    duration_resolver(report, worker_count) -> float            工时时长
    holiday_resolver(day) -> bool                               是否周末 / 法定假日
    rate_resolver(worker_id, work_date, rate_type) -> float     按工作日取费率

金额口径说明（改动这里必须同步看 scripts/ 下的一次性回填工具）：
组件金额由「逐条工时 × 当日费率」累加得到，本层不做 round，除金额 / 工时
之类的展示口径 helper（``effective_display_rate``）外一律保留原始精度。
"""
from __future__ import annotations

from datetime import date, timedelta


def _row_float(row, key):
    """可选列缺失时按 0。sqlite Row / dict 都支持 keys()。"""
    try:
        keys = row.keys()
    except AttributeError:
        keys = ()
    if key not in keys:
        return 0.0
    return float(row[key] or 0)


def effective_display_rate(amount, quantity):
    """展示用实际费率：金额 ÷ 数量。数量为 0 时显示 0，而不是等级静态列。"""
    quantity = float(quantity or 0)
    return float(amount or 0) / quantity if quantity else 0.0


def split_report_labor_hours(
    report,
    worker_count=1,
    duration_resolver=None,
    holiday_resolver=None,
):
    """把一张日报的工时拆成 标准 / 加班 / 假日 + 交通工时。

    结算单 seeding（customer_reimbursement_seed_rows）与工资汇总都用它，
    所以它住在计算层，两个 resolver 由调用方注入。
    """
    if duration_resolver is None or holiday_resolver is None:
        raise TypeError("duration_resolver and holiday_resolver are required")
    work_hours = duration_resolver(report, worker_count)
    if "worker_public_transport_hours" in report.keys():
        worker_travel_hours = (
            report["worker_travel_hours"]
            if "worker_travel_hours" in report.keys() else None
        )
        if (
            "worker_travel_mode" in report.keys()
            and (report["worker_travel_mode"] or "legacy") in {"self_drive", "legacy"}
        ):
            worker_travel_hours = 0
        worker_public_hours = report["worker_public_transport_hours"]
        if worker_travel_hours is not None or worker_public_hours is not None:
            travel_hours = float(worker_travel_hours or 0)
            public_transport_hours = float(worker_public_hours or 0)
        else:
            travel_hours = float(report["travel_hours"] or 0) / max(worker_count, 1)
            public_transport_hours = float(report["public_transport_hours"] or 0) / max(worker_count, 1)
    else:
        travel_hours = float(report["travel_hours"] or 0) / max(worker_count, 1)
        public_transport_hours = float(report["public_transport_hours"] or 0) / max(worker_count, 1)
    transport_hours = travel_hours + public_transport_hours
    try:
        work_day = date.fromisoformat(report["actual_work_date"] or report["report_date"])
    except (TypeError, ValueError):
        work_day = None
    result = {
        "transport_hours": transport_hours,  # backwards-compatible payroll total
        "travel_hours": travel_hours,
        "public_transport_hours": public_transport_hours,
    }
    if work_day and holiday_resolver(work_day):
        result.update({"standard_hours": 0, "overtime_hours": 0, "holiday_hours": work_hours})
    else:
        result.update({
            "standard_hours": min(work_hours, 8),
            "overtime_hours": max(work_hours - 8, 0),
            "holiday_hours": 0,
        })
    return result


def _accumulate_buckets(entries, writer_rows, period_start, rate_resolver, detail):
    """aggregate_payroll_rows 与 payroll_component_rows 共用的累加主体。

    聚合键：detail=True 时按 (worker_id, attendance_date, service_order_id)，
    否则只按 worker_id。返回 bucket 字典（插入序 = 首条出现序）。
    """
    payroll = {}

    def ensure_worker(row):
        key = (row["worker_id"], row["attendance_date"], row["service_order_id"]) if detail else row["worker_id"]
        return payroll.setdefault(key, {
            **({"attendance_date": row["attendance_date"], "service_order_id": row["service_order_id"],
                "order_number": row["order_number"], "client_name": row["client_name"], "report_ids": set(),
                "attendance_bucket": False} if detail else {}),
            "worker_id": row["worker_id"], "worker_name": row["worker_name"],
            "grade_name": row["grade_name"] or "未指定",
            "base_salary": float(row["base_salary"] or 0),
            "meal_daily_amount": float(row["meal_daily_amount"] or 0),
            "car_allowance_method": (row["car_allowance_method"] or "mileage")
                if "car_allowance_method" in row.keys() else "mileage",
            "car_mileage_rate": float(row["car_mileage_rate"] or 0),
            "rental_driving_hourly_rate": float(
                row["rental_driving_hourly_rate"]
                if row["rental_driving_hourly_rate"] is not None else 15
            ),
            "standard_rate": float(row["standard_hourly_rate"] or 0),
            "transport_rate": float(row["transport_hourly_rate"] or 0),
            "overtime_rate": float(row["overtime_hourly_rate"] or 0),
            "holiday_rate": float(row["holiday_hourly_rate"] or 0),
            # 工资按「工作日当天的等级费率版本」逐条累加（无版本时回退等级静态列）；
            # 上面的 *_rate 只作展示/兜底，不再参与金额计算。
            "pay_standard": 0.0, "pay_overtime": 0.0, "pay_holiday": 0.0,
            "pay_self_drive": 0.0, "pay_following": 0.0, "pay_rental": 0.0,
            "standard_hours": 0, "transport_hours": 0, "overtime_hours": 0,
            "holiday_hours": 0, "attendance_dates": set(), "driving_miles": 0,
            "self_drive_travel_hours": 0, "following_travel_hours": 0,
            "rental_driving_hours": 0, "rental_driving_miles": 0,
            "report_writing_count": 0,
            "meal_rates": {},
        })

    rate_cache = {}

    def dated_rate(worker_id, work_date, rate_type):
        """按员工+工作日取费率（等级费率版本优先，缺失回退等级静态列），周期内缓存。"""
        key = (worker_id, work_date, rate_type)
        if key not in rate_cache:
            rate_cache[key] = rate_resolver(worker_id, work_date, rate_type)
        return rate_cache[key]

    for row in entries:
        worker = ensure_worker(row)
        if detail:
            worker["report_ids"].add(row["report_id"])
            worker["attendance_bucket"] = True
        work_date = row["attendance_date"] or period_start.isoformat()
        worker_id = row["worker_id"]
        for key in ("standard_hours", "transport_hours", "overtime_hours", "holiday_hours"):
            worker[key] += row[key]
        worker["pay_standard"] += row["standard_hours"] * dated_rate(worker_id, work_date, "regular_hours")
        worker["pay_overtime"] += row["overtime_hours"] * dated_rate(worker_id, work_date, "overtime_hours")
        worker["pay_holiday"] += row["holiday_hours"] * dated_rate(worker_id, work_date, "holiday_hours")
        if row["attendance_date"]:
            worker["attendance_dates"].add(row["attendance_date"])
            worker["meal_rates"][row["attendance_date"]] = float(row["meal_daily_amount"] or 0)
        travel_mode = row["worker_travel_mode"] or "legacy"
        car_allowance_enabled = (
            "car_allowance_method" not in row.keys()
            or row["car_allowance_method"] != "none"
        )
        if travel_mode in {"self_drive", "legacy"}:
            miles = float(row["worker_driving_miles"] or 0)
            worker["driving_miles"] += miles
            worker["self_drive_travel_hours"] += float(row["worker_travel_hours"] or 0)
            if car_allowance_enabled:
                worker["pay_self_drive"] += miles * dated_rate(worker_id, work_date, "mileage")
        if travel_mode == "following":
            hours_value = float(row["worker_travel_hours"] or 0)
            worker["following_travel_hours"] += hours_value
            if car_allowance_enabled:
                worker["pay_following"] += hours_value * dated_rate(worker_id, work_date, "travel_hours")
        if travel_mode == "rental_drive":
            hours_value = float(row["worker_travel_hours"] or 0)
            worker["rental_driving_hours"] += hours_value
            worker["rental_driving_miles"] += float(row["worker_driving_miles"] or 0)
            if car_allowance_enabled:
                # 与 rate_engine.flight_post_landing_rental_rate_type() 同一费率类型。
                worker["pay_rental"] += hours_value * dated_rate(worker_id, work_date, "rental_drive_hours")
        if travel_mode == "flight":
            # 飞行时长本身不按驾车计薪。落地后租车工时走租车驾驶费率，
            # 里程只计入租车里程（租车驾驶同样不按自驾里程单价发补贴）。
            rental_hours = _row_float(row, "flight_rental_hours")
            rental_miles = _row_float(row, "flight_rental_miles")
            worker["rental_driving_hours"] += rental_hours
            worker["rental_driving_miles"] += rental_miles
            if car_allowance_enabled:
                worker["pay_rental"] += rental_hours * dated_rate(
                    worker_id, work_date, "rental_drive_hours"
                )

    for row in writer_rows:
        if detail:
            worker = ensure_worker(row)
            worker["report_writing_count"] += int(row["report_writing_count"] or 0)
            worker["report_ids"].add(row["report_id"])
        else:
            ensure_worker(row)["report_writing_count"] += int(row["report_writing_count"] or 0)

    return payroll


def aggregate_payroll_rows(
    entries,
    writer_rows,
    subsidy_settings,
    period_start,
    detail=False,
    rate_resolver=None,
):
    """把逐条工时行聚合成工资行。

    这是 ``payroll_rows_for_range`` 的计算主体，抽到本层后既便于独立测试，
    也让后续「按 service_date 输出组件明细」的改造不必再碰 SQL。
    返回 ``(payroll_rows, totals)``。
    """
    if rate_resolver is None:
        raise TypeError("rate_resolver is required")
    payroll = _accumulate_buckets(entries, writer_rows, period_start, rate_resolver, detail)
    payroll_rows = []
    for worker in payroll.values():
        attendance_days = len(worker["attendance_dates"])
        # 金额来自逐条工时 × 当日费率版本（见上面的 pay_* 累加）
        standard_pay = worker["pay_standard"]
        overtime_pay = worker["pay_overtime"]
        holiday_pay = worker["pay_holiday"]
        self_drive_allowance = worker["pay_self_drive"]
        following_allowance = worker["pay_following"]
        rental_driving_allowance = worker["pay_rental"]
        worker["transport_hours"] = worker["following_travel_hours"] + worker["rental_driving_hours"]

        # 工资条的“单价”必须与本周期实际参与计算的等级费率一致，不能继续展示
        # employee_grades 静态列。一个周期可能跨越多个费率版本，因此汇总工资条
        # 显示金额 / 工时（或里程）的加权实际费率；无对应数量时显示 0，避免展示
        # 一个并未参与本期工资计算的旧静态费率。
        worker["standard_rate"] = effective_display_rate(standard_pay, worker["standard_hours"])
        worker["overtime_rate"] = effective_display_rate(overtime_pay, worker["overtime_hours"])
        worker["holiday_rate"] = effective_display_rate(holiday_pay, worker["holiday_hours"])
        worker["car_mileage_rate"] = effective_display_rate(
            self_drive_allowance, worker["driving_miles"]
        )
        worker["transport_rate"] = effective_display_rate(
            following_allowance, worker["following_travel_hours"]
        )
        worker["rental_driving_hourly_rate"] = effective_display_rate(
            rental_driving_allowance, worker["rental_driving_hours"]
        )

        transport_pay = following_allowance + rental_driving_allowance
        car_allowance = self_drive_allowance
        meal_allowance = sum(worker["meal_rates"].values())
        worker["meal_daily_amount"] = effective_display_rate(meal_allowance, attendance_days)
        report_writing_fee = worker["report_writing_count"] * subsidy_settings["report_writing_fee"]
        subsidy_total = car_allowance + meal_allowance + report_writing_fee
        total_pay = worker["base_salary"] + standard_pay + transport_pay + overtime_pay + holiday_pay + subsidy_total
        payroll_rows.append({**worker, "attendance_days": attendance_days, "standard_pay": standard_pay,
            "transport_pay": transport_pay, "overtime_pay": overtime_pay, "holiday_pay": holiday_pay,
            "self_drive_allowance": self_drive_allowance, "following_allowance": following_allowance,
            "rental_driving_allowance": rental_driving_allowance, "car_allowance": car_allowance,
            "meal_allowance": meal_allowance,
            "report_writing_fee": report_writing_fee, "subsidy_total": subsidy_total, "total_pay": total_pay})
    payroll_rows.sort(key=lambda row: row["worker_name"])
    if detail:
        payroll_rows.sort(key=lambda row: (row["worker_name"], row["attendance_date"], row["order_number"]))
        meal_days, base_rows = set(), {}
        for row in payroll_rows:
            base_rows.setdefault(row["worker_id"], row.copy())
            row["total_pay"] -= row["base_salary"]
            row["base_salary"] = 0
            key = (row["worker_id"], row["attendance_date"])
            if row["attendance_days"]:
                if key in meal_days:
                    for field in ("subsidy_total", "total_pay"):
                        row[field] -= row["meal_allowance"]
                    row["meal_allowance"] = 0
                meal_days.add(key)
        for original in base_rows.values():
            if not original["base_salary"]:
                continue
            base = {key: 0 if isinstance(value, (int, float)) else value for key, value in original.items()}
            base.update(worker_id=original["worker_id"], worker_name=original["worker_name"],
                base_salary=original["base_salary"], total_pay=original["base_salary"],
                attendance_date="", service_order_id=None, order_number="", client_name="", report_ids=set())
            payroll_rows.append(base)
    totals = {key: sum(row[key] for row in payroll_rows) for key in (
        "base_salary", "standard_pay", "transport_pay", "overtime_pay", "holiday_pay",
        "self_drive_allowance", "following_allowance", "rental_driving_allowance", "car_allowance",
        "meal_allowance", "report_writing_fee", "subsidy_total", "total_pay")}
    return payroll_rows, totals


# 税务组件明细：code -> (bucket 原始金额键, 数量字段, 单位)。
# 金额全部来自 _accumulate_buckets 的同一套 pay_* 累加器（与工资行同源，
# 禁止另算）；standard_pay 等展示名是 finalize 阶段才生成的，这里不能用。
COMPONENT_QTY_SPECS = (
    ("standard_pay", "pay_standard", "standard_hours", "hours"),
    ("overtime_pay", "pay_overtime", "overtime_hours", "hours"),
    ("holiday_pay", "pay_holiday", "holiday_hours", "hours"),
    ("following_allowance", "pay_following", "following_travel_hours", "hours"),
    ("rental_driving_allowance", "pay_rental", "rental_driving_hours", "hours"),
    ("self_drive_allowance", "pay_self_drive", "driving_miles", "miles"),
)


def payroll_component_rows(entries, writer_rows, subsidy_settings, period_start, rate_resolver):
    """输出按 (员工, service_date, 工单, 组件) 拆分的工资组件明细（原始精度）。

    供生成付款单时冻结 ``employee_payment_components`` 使用：
    与 ``aggregate_payroll_rows(detail=True)`` 共用同一累加器，因此
    ``sum(组件金额)`` 与工资行的 ``total_pay`` 同源同值（金额差异只可能
    来自落库时的分位量化，由调用方做 ROUND_HALF_UP 硬校验）。

    返回 dict 列表，字段：
        worker_id, component_code, amount, quantity, unit, unit_rate,
        service_date, work_order_id, order_number, report_ids,
        meal_daily_amount, base_salary
    金额为 0 的组件不输出；base_salary / meal_allowance 是周期性组件，
    分别落到 worker 首个 bucket 与每个出勤日的首个 bucket。
    """
    if rate_resolver is None:
        raise TypeError("rate_resolver is required")
    payroll = _accumulate_buckets(entries, writer_rows, period_start, rate_resolver, detail=True)
    writing_fee = float(subsidy_settings["report_writing_fee"] or 0)
    rows = []
    worker_base = {}
    meal_emitted = set()
    for bucket in payroll.values():
        service_date = bucket["attendance_date"] or None
        report_ids = bucket["report_ids"]
        worker_id = bucket["worker_id"]
        if worker_id not in worker_base:
            # 与周期级工资行一致，base 取该 worker 首个 bucket 的等级值。
            worker_base[worker_id] = float(bucket["base_salary"] or 0)
        for code, amount_key, qty_key, unit in COMPONENT_QTY_SPECS:
            amount = float(bucket[amount_key] or 0)
            if amount == 0:
                continue
            quantity = float(bucket[qty_key] or 0)
            rows.append({
                "worker_id": worker_id, "component_code": code, "amount": amount,
                "quantity": quantity, "unit": unit,
                "unit_rate": effective_display_rate(amount, quantity),
                "service_date": service_date, "work_order_id": bucket["service_order_id"],
                "order_number": bucket["order_number"], "report_ids": set(report_ids),
                "daily_report_id": next(iter(report_ids)) if len(report_ids) == 1 else None,
            })
        count = int(bucket["report_writing_count"] or 0)
        if count and writing_fee:
            amount = count * writing_fee
            rows.append({
                "worker_id": worker_id, "component_code": "report_writing_fee",
                "amount": amount, "quantity": float(count), "unit": "reports",
                "unit_rate": writing_fee,
                "service_date": service_date, "work_order_id": bucket["service_order_id"],
                "order_number": bucket["order_number"], "report_ids": set(report_ids),
                "daily_report_id": next(iter(report_ids)) if len(report_ids) == 1 else None,
            })
        meal_key = (worker_id, bucket["attendance_date"])
        meal_rate = float(bucket["meal_rates"].get(bucket["attendance_date"], 0))
        if (
            bucket["attendance_bucket"] and bucket["attendance_date"]
            and meal_key not in meal_emitted and meal_rate
        ):
            meal_emitted.add(meal_key)
            rows.append({
                "worker_id": worker_id, "component_code": "meal_allowance",
                "amount": meal_rate, "quantity": 1.0, "unit": "day",
                "unit_rate": meal_rate,
                "service_date": bucket["attendance_date"],
                "work_order_id": bucket["service_order_id"],
                "order_number": bucket["order_number"], "report_ids": set(report_ids),
                "daily_report_id": next(iter(report_ids)) if len(report_ids) == 1 else None,
            })
    for worker_id, base in worker_base.items():
        if base:
            rows.append({
                "worker_id": worker_id, "component_code": "base_salary",
                "amount": base, "quantity": 1.0, "unit": "period", "unit_rate": base,
                "service_date": None, "work_order_id": None, "order_number": "",
                "report_ids": set(), "daily_report_id": None,
            })
    return rows


def payroll_period_dates(period_start):
    period_end = period_start + timedelta(days=13)
    pay_date = period_end + timedelta(days=14)
    return period_end, pay_date


def _payroll_day_text(day, *, with_year):
    return day.strftime("%Y/%m/%d") if with_year else day.strftime("%m/%d")


def _payroll_span_text(start, end):
    with_year = start.year != end.year
    return (
        f"{_payroll_day_text(start, with_year=with_year)}"
        f"–{_payroll_day_text(end, with_year=with_year)}"
    )


def payroll_period_label(cycle_start, period_start, period_end, pay_date):
    """第N期 MM/DD–MM/DD · MM/DD发薪。跨年时三段日期都带年份。"""
    number = (period_start - cycle_start).days // 14 + 1
    with_year = len({period_start.year, period_end.year, pay_date.year}) > 1
    return (
        f"第{number}期 {_payroll_day_text(period_start, with_year=with_year)}"
        f"–{_payroll_day_text(period_end, with_year=with_year)}"
        f" · {_payroll_day_text(pay_date, with_year=with_year)}发薪"
    )


def payroll_period_warning(number, slip_count, overlaps):
    parts = []
    if slip_count:
        parts.append(
            f"该周期已有{slip_count}张付款单，相同员工和来源再次生成时会自动跳过。"
        )
    if overlaps:
        spans = "、".join(_payroll_span_text(start, end) for start, end in overlaps)
        parts.append(f"已有付款单 {spans} 与第{number}期重叠，生成时会被拒绝。")
    return "".join(parts)


def payroll_period_grid_error(cycle_start, period_start):
    """开始日不在 payroll_cycle_start 的 14 天节点上时，返回中文拒绝原因。"""
    if period_start >= cycle_start and (period_start - cycle_start).days % 14 == 0:
        return None
    if period_start < cycle_start:
        return (
            f"开始日期 {period_start.isoformat()} 早于发薪周期起点 {cycle_start.isoformat()}，"
            "不能生成工资付款单。请从列表中选择。"
        )
    elapsed = (period_start - cycle_start).days // 14
    previous_start = cycle_start + timedelta(days=elapsed * 14)
    next_start = previous_start + timedelta(days=14)
    return (
        f"开始日期 {period_start.isoformat()} 不在发薪周期上。"
        f"工资周期须从 {cycle_start.isoformat()} 起按 14 天对齐，"
        f"相邻周期开始日是 {previous_start.isoformat()} 和 {next_start.isoformat()}。"
        "请从列表中选择。"
    )


def payroll_generation_period_options(
    cycle_start, current_start, today, active_ranges, *, history=6, upcoming=1,
):
    """生成工资付款单的可选周期。

    current_start 必须是 current_payroll_period_start(today) 的结果。
    窗口是已经结束的最近 history 期、当前进行中的一期，以及接下来 upcoming 期。
    active_ranges 是未作废、未退回的工资付款单期间 (start, end)。
    默认选中最近一个已结束、且没有有效付款单的周期；若这些已结束周期都有付款单，
    则选最近的已结束周期。还没有任何周期结束时，选当前进行中的周期。
    """
    if current_start < cycle_start:
        current_start = cycle_start
    ranges = list(active_ranges)
    window_start = current_start - timedelta(days=14 * history)
    if window_start < cycle_start:
        window_start = cycle_start
    last_start = current_start + timedelta(days=14 * upcoming)
    options = []
    start = window_start
    while start <= last_start:
        end, pay_date = payroll_period_dates(start)
        number = (start - cycle_start).days // 14 + 1
        overlaps = []
        seen = set()
        slip_count = 0
        for existing_start, existing_end in ranges:
            if existing_start == start and existing_end == end:
                slip_count += 1
                continue
            if start <= existing_end and end >= existing_start:
                key = (existing_start, existing_end)
                if key not in seen:
                    seen.add(key)
                    overlaps.append(key)
        overlaps.sort()
        label = payroll_period_label(cycle_start, start, end, pay_date)
        warning = payroll_period_warning(number, slip_count, overlaps)
        suffix = f"（已有{slip_count}张付款单）" if slip_count else ""
        options.append({
            "start": start,
            "end": end,
            "pay_date": pay_date,
            "number": number,
            "label": label,
            "text": label + suffix,
            "slip_count": slip_count,
            "overlaps": overlaps,
            "warning": warning,
            "ended": end < today,
            "selected": False,
        })
        start += timedelta(days=14)
    selected = _default_payroll_generation_period(options, current_start)
    for option in options:
        option["selected"] = option["start"] == selected
    return options


def _default_payroll_generation_period(options, current_start):
    ended = [option for option in options if option["ended"]]
    for option in reversed(ended):
        if option["slip_count"] == 0:
            return option["start"]
    if ended:
        return ended[-1]["start"]
    for option in options:
        if option["start"] == current_start:
            return current_start
    return options[0]["start"] if options else None


def payroll_row_export(row):
    payload = {
        "员工": row["worker_name"],
        "员工等级": row["grade_name"],
        "基本工资": round(row["base_salary"], 2),
        "出勤天数": row["attendance_days"],
        "里程": round(row["driving_miles"], 1),
        "租车里程": round(row["rental_driving_miles"], 1),
        "标准工时": round(row["standard_hours"], 2),
        "标准工资": round(row["standard_pay"], 2),
        "随行时长": round(row["following_travel_hours"], 2),
        "租车驾驶时长": round(row["rental_driving_hours"], 2),
        "自驾车补": round(row["self_drive_allowance"], 2),
        "随行补贴": round(row["following_allowance"], 2),
        "租车驾驶补贴": round(row["rental_driving_allowance"], 2),
        "加班工时": round(row["overtime_hours"], 2),
        "加班工资": round(row["overtime_pay"], 2),
        "假期工时": round(row["holiday_hours"], 2),
        "假期工资": round(row["holiday_pay"], 2),
        "补贴": round(row["subsidy_total"], 2),
    }
    payload["合计工资"] = round(row["total_pay"], 2)
    return payload


def payroll_payslip_payload(row):
    lines = [
        {"label": "基本工资", "amount": round(row["base_salary"], 2)},
        {"label": "标准工资", "hours": round(row["standard_hours"], 2), "rate": round(row["standard_rate"], 2), "amount": round(row["standard_pay"], 2)},
        {"label": "加班工资", "hours": round(row["overtime_hours"], 2), "rate": round(row["overtime_rate"], 2), "amount": round(row["overtime_pay"], 2)},
        {"label": "假期工资", "hours": round(row["holiday_hours"], 2), "rate": round(row["holiday_rate"], 2), "amount": round(row["holiday_pay"], 2)},
    ]
    if row["self_drive_allowance"] > 0:
        lines.append({
            "label": "自驾车补",
            "miles": round(row["driving_miles"], 1),
            "hours": round(row["self_drive_travel_hours"], 2),
            "rate": round(row["car_mileage_rate"], 2),
            "amount": round(row["self_drive_allowance"], 2),
        })
    if row["following_allowance"] > 0:
        lines.append({"label": "随行补贴", "hours": round(row["following_travel_hours"], 2),
            "rate": round(row["transport_rate"], 2), "amount": round(row["following_allowance"], 2)})
    if row["rental_driving_allowance"] > 0:
        lines.append({"label": "租车驾驶补贴", "miles": round(row["rental_driving_miles"], 1),
            "hours": round(row["rental_driving_hours"], 2), "rate": round(row["rental_driving_hourly_rate"], 2),
            "amount": round(row["rental_driving_allowance"], 2)})
    if row["meal_allowance"] > 0:
        lines.append({"label": "餐补", "days": row["attendance_days"], "rate": round(row["meal_daily_amount"], 2), "amount": round(row["meal_allowance"], 2)})
    if row["report_writing_fee"] > 0:
        lines.append({"label": "报告撰写费", "count": row["report_writing_count"], "rate": round(row["report_writing_fee"] / row["report_writing_count"], 2), "amount": round(row["report_writing_fee"], 2)})
    return {
        "employee": row["worker_name"],
        "grade": row["grade_name"],
        "attendance_days": row["attendance_days"],
        "driving_miles": round(row["driving_miles"], 1),
        "rental_driving_miles": round(row["rental_driving_miles"], 1),
        "lines": lines,
        "total_pay": round(row["total_pay"], 2),
    }


def payroll_calendar_weeks(year, month, periods, today=None):
    if today is None:
        from invoice_tool.app_settings.timezone import app_today
        today = app_today()
    month_start = date(year, month, 1)
    month_end = (date(year + 1, 1, 1) if month == 12 else date(year, month + 1, 1)) - timedelta(days=1)
    pay_days = {}
    for period in periods:
        pay_days.setdefault(period["pay_date"], []).append(period)
    current = month_start - timedelta(days=month_start.weekday())
    weeks = []
    while current <= month_end or current.weekday() != 0:
        week = []
        for _ in range(7):
            day_periods = pay_days.get(current, [])
            week.append(
                {
                    "date": current,
                    "in_month": current.month == month,
                    "periods": day_periods,
                    "status": "paid" if any(period["status"] == "paid" for period in day_periods) else ("scheduled" if day_periods else ""),
                    "is_today": current == today,
                }
            )
            current += timedelta(days=1)
        weeks.append(week)
    return weeks
