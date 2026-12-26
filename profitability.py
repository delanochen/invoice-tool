from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from flask import abort, render_template, request

from invoice_tool.invoices import order_links as _invoice_order_links
from rate_engine import CONTRACT_RATE_LABELS, contract_rate, employee_rate
# 住宿人晚的估算与结算前审核页共用同一套口径（settlement_review 不反向 import
# 本模块，无循环依赖）。
from settlement_review import default_person_nights


# 客户按实际成本全额补偿的报销类别（实报实销 / 代垫）：收入=成本，利润为 0。
# 这些类别即使尚未被勾选进工单结算单，也按成本确认收入 —— 客户结算单只是事后
#  paperwork，把它当成「有没有收入」的开关会把代垫项目显示成亏损，与人工收入
#  「按合同费率预估」的口径也不一致。
# 注意 "fuel" 经 customer_reimbursement_expense_field() 过滤后只可能是租赁车辆
#  加油费（个人／自驾的 fuel_vehicle_type 返回 None，走 _is_personal_fuel 分支）。
#
# 住宿费**不**在这个集合里：它是「实报实销但有上限」——客户只按 人晚 × 每晚上限
# 补偿，超出部分是真实亏损，所以无论有没有进结算单都要按上限折算（见
# _lodging_cap_ratios），不能一律做成利润 0。
#
# v0.1.342（2026-09-30 用户拍板）：机票费 / 租车费 / 行李费与停车费同口径 ——
# 客户按实际成本全额补偿，收入 = 成本，利润 0。以前这三类落到 else 分支
# （not_client_billed，收入恒为 0），于是「我们垫了钱、客户事后照付」的差旅
# 全被显示成等额亏损，把人工赚的钱盖成负数（SO2609005 就是这样亏了 1701）。
# 差旅类项目本质都是代垫：员工出差先垫付，客户按票实报实销。
PASS_THROUGH_EXPENSE_FIELDS = {
    "fuel",        # 租赁车辆加油费（个人／自驾油费走 _is_personal_fuel，收入恒 0）
    "parking",     # 停车费
    "taxi",        # 打车费
    "airfare",     # 机票费
    "rental_car",  # 租车费用
    "baggage",     # 托运行李费
}

# v0.1.360：补贴类成本。这两类在工资里真实发放（employee_payment_components 的
# meal_allowance / report_writing_fee），但以前利润表一行都不计 —— 利润被高估。
# 它们不是合同费率项目（工单结算单没有对应行，客户不承担），因此收入恒为 0，
# 只能挂在「补贴」分类下做纯成本行。
SUBSIDY_ITEM_LABELS = {
    "meal_allowance": "餐补",
    "report_writing_fee": "复杂日报补贴",
}


def _money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _money_float(value):
    return float(_money(value))


def _parse_day(value):
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _default_date_range(today):
    start = today.replace(day=1)
    next_month = (start.replace(day=28) + timedelta(days=4)).replace(day=1)
    end = next_month - timedelta(days=1)
    return start.isoformat(), end.isoformat()


def _requested_range(today):
    default_start, default_end = _default_date_range(today)
    start = request.args.get("start_date", default_start).strip() or default_start
    end = request.args.get("end_date", default_end).strip() or default_end
    if not _parse_day(start):
        start = default_start
    if not _parse_day(end):
        end = default_end
    if end < start:
        start, end = end, start
    return start, end


def _labor_components(api, report, worker, worker_count):
    work_date = api["report_actual_date"](report)
    work_hours = float(api["report_duration_hours"](report, worker_count) or 0)
    parsed = _parse_day(work_date)
    if parsed and api["is_us_weekend_or_holiday"](parsed):
        regular = 0.0
        overtime = 0.0
        holiday = work_hours
    else:
        regular = min(work_hours, 8.0)
        overtime = max(work_hours - 8.0, 0.0)
        holiday = 0.0

    mode = worker["travel_mode"] or "legacy"
    travel_hours = 0.0 if mode in {"self_drive", "legacy"} else float(worker["travel_hours"] or 0)
    public_hours = float(worker["public_transport_hours"] or 0)
    if mode == "rental_drive":
        billing_miles = 0.0
    elif report["mileage_billing_method"] == "per_vehicle":
        billing_miles = float(worker["driving_miles"] or 0) if mode in {"self_drive", "legacy"} else 0.0
    else:
        billing_miles = float(worker["driving_miles"] or 0) if mode in {"self_drive", "following", "legacy"} else 0.0

    return [
        ("regular_hours", regular, "hour"),
        ("overtime_hours", overtime, "hour"),
        ("holiday_hours", holiday, "hour"),
        ("travel_hours", travel_hours, "hour"),
        ("public_transport_hours", public_hours, "hour"),
        ("mileage", billing_miles, "mile"),
    ]


def _employee_cost_rate_type(item_type, worker):
    if item_type == "travel_hours" and (worker["travel_mode"] or "legacy") == "rental_drive":
        return "rental_drive_hours"
    return item_type


def _subsidy_line(report, worker, work_date, item_type, quantity, unit, rate):
    """一条补贴成本行：客户不承担，收入恒 0，利润 = -成本。"""
    amount = _money(quantity) * _money(rate)
    return {
        "work_date": work_date,
        "service_order_id": report["service_order_id"],
        "order_number": report["order_number"],
        "client_name": report["client_name"],
        "employee_id": worker["user_id"],
        "employee_name": worker["worker_name"],
        "category": "allowance",
        "item_type": item_type,
        "item_label": SUBSIDY_ITEM_LABELS.get(item_type, item_type),
        "quantity": float(quantity),
        "unit": unit,
        "client_rate": 0.0,
        "employee_rate": float(rate),
        "revenue": 0.0,
        "cost": float(amount),
        "profit": -float(amount),
        "client_rate_source": "not_client_billed",
        "employee_rate_source": "employee_grade_subsidy",
        "contract_rate_version_id": None,
        "employee_rate_version_id": None,
        "source_type": "service_report",
        "source_id": report["id"],
        "source_line_id": worker["id"],
        "allocation_method": "direct",
        "status": _line_status(report["order_status"], report["has_settlement"], report["has_invoice"]),
        "incomplete": False,
    }


def _append_subsidy_lines(lines, report, worker, work_date, writing_fee, seen_meal_days):
    """餐补 / 复杂日报补贴（v0.1.360）。

    口径与工资引擎（invoice_tool/payroll/calculations.aggregate_payroll_rows）对齐：
      - 餐补 = 出勤天数 × employee_grades.meal_daily_amount，同一员工同一工作日
        只算一份（一个人一天可能有多张日报，必须去重）；
      - 复杂日报补贴 = 该员工担任 report_writer_id 的日报份数 × 设置里的
        payroll_report_writing_fee。

    注意：随行补贴**不在这里** —— 它已经作为 travel_hours 的成本计入（travel_mode
    = following 的交通工时 × travel_hours 费率），再补一次就是重复计成本。
    """
    meal_rate = _money(worker["meal_daily_amount"])
    if meal_rate > 0:
        key = (worker["user_id"], work_date)
        if key not in seen_meal_days:
            seen_meal_days.add(key)
            lines.append(_subsidy_line(report, worker, work_date, "meal_allowance", 1.0, "day", meal_rate))
    fee = _money(writing_fee)
    if fee > 0 and report["report_writer_id"] and worker["user_id"] == report["report_writer_id"]:
        lines.append(_subsidy_line(report, worker, work_date, "report_writing_fee", 1.0, "report", fee))


def _line_status(order_status, has_settlement, has_invoice):
    """按工单维度判定利润行状态（业务规则，2026-12-25 用户确认）：
    - 工单已完成（completed = 结算通过且发票全部收齐，客户的钱已到账）→ 客户已确认
    - 工单进行中/结算中但已生成工单结算单或发票 → 结算中（金额尚未获甲方确认，可能删除重开）
    - 工单未生成工单结算单/发票 → 预计
    - 异常关闭（closed）的工单不算完成，按有无结算单/发票落在后两档
    """
    if order_status == "completed":
        return "client_confirmed"
    if has_settlement or has_invoice:
        return "settlement_in_progress"
    return "estimated"


def _labor_lines(api, start_date, end_date, order_id=None, employee_id=None):
    clauses = ["date(coalesce(service_reports.actual_work_date, service_reports.report_date)) between ? and ?"]
    params = [start_date, end_date]
    if order_id:
        clauses.append("service_reports.service_order_id = ?")
        params.append(order_id)
    invoice_cond = _invoice_order_links.invoice_order_sql(api["db"](), 'inv', 'service_orders.id')
    reports = api["db"]().execute(
        f"""
        select service_reports.*, service_orders.order_number, service_orders.client_name,
               service_orders.contract_id,
               service_orders.status as order_status,
               exists(select 1 from customer_reimbursements cr
                      where cr.service_order_id = service_orders.id) as has_settlement,
               exists(select 1 from invoices inv
                      where {invoice_cond} and inv.status != 'void') as has_invoice
        from service_reports
        join service_orders on service_orders.id = service_reports.service_order_id
        where {' and '.join(clauses)}
        order by coalesce(service_reports.actual_work_date, service_reports.report_date), service_reports.id
        """,
        params,
    ).fetchall()
    subsidy_settings = api.get("payroll_subsidy_settings")
    writing_fee = 0.0
    if subsidy_settings:
        writing_fee = float((subsidy_settings() or {}).get("report_writing_fee") or 0)
    seen_meal_days = set()
    lines = []
    for report in reports:
        workers = api["db"]().execute(
            """
            select service_report_workers.*, users.name as worker_name,
                   coalesce(employee_grades.meal_daily_amount, 0) as meal_daily_amount
            from service_report_workers
            join users on users.id = service_report_workers.user_id
            left join employee_grades on employee_grades.id = users.employee_grade_id
            where service_report_workers.report_id = ?
            order by users.name, users.id
            """,
            (report["id"],),
        ).fetchall()
        worker_count = max(len(workers), 1)
        work_date = api["report_actual_date"](report)
        for worker in workers:
            # 按人员筛选时只跳过行生成；worker_count 仍取全组人数，
            # 保证选中员工的工时分摊与不筛选时完全一致。
            if employee_id and worker["user_id"] != employee_id:
                continue
            fixed_agreement = api["db"]().execute(
                """
                select * from service_order_employee_settlements
                where service_order_id=? and employee_id=?
                  and settlement_mode='fixed' and status in ('confirmed','paid')
                """,
                (report["service_order_id"], worker["user_id"]),
            ).fetchone()
            # 一口价员工的日报数量继续存在，但不能再形成按小时、里程或补贴成本。
            # 固定成本在下方按「工单+员工」只生成一次。
            if fixed_agreement:
                continue
            for item_type, quantity, unit in _labor_components(api, report, worker, worker_count):
                if quantity <= 0:
                    continue
                client = contract_rate(
                    api["db"](), report["service_order_id"], work_date, item_type,
                    lodging_fallback=api["lodging_reimbursement_limit"](),
                )
                employee_type = _employee_cost_rate_type(item_type, worker)
                employee = employee_rate(api["db"](), worker["user_id"], work_date, employee_type)
                revenue = _money(quantity) * _money(client["rate"])
                cost = _money(quantity) * _money(employee["rate"])
                # v0.1.341：「缺费率」只表示**没维护**（查不到生效版本、也查不到
                # 等级静态值 —— 静态列为 NULL），不表示「费率是 0」。
                # 费率被明确维护成 0 是合法口径（例：W1 外籍员工不拿交通补贴，
                # 费率版本里 travel_hours/mileage 都填的 0），以前靠 rate <= 0 猜
                # 缺费率，会把这类行全标成缺费率并弹红条。客户侧同理：合同版本里
                # 填 0（含住宿上限 0 = 不限制）也算已维护。
                missing = (
                    client["source"] == "missing"
                    or employee["source"].startswith("missing")
                )
                lines.append({
                    "work_date": work_date,
                    "service_order_id": report["service_order_id"],
                    "order_number": report["order_number"],
                    "client_name": report["client_name"],
                    "employee_id": worker["user_id"],
                    "employee_name": worker["worker_name"],
                    "category": "labor" if item_type in {"regular_hours", "overtime_hours", "holiday_hours"} else "allowance",
                    "item_type": item_type,
                    "item_label": CONTRACT_RATE_LABELS.get(item_type, item_type),
                    "quantity": float(quantity),
                    "unit": unit,
                    "client_rate": float(client["rate"]),
                    "employee_rate": float(employee["rate"]),
                    "revenue": float(revenue),
                    "cost": float(cost),
                    "profit": float(revenue - cost),
                    "client_rate_source": client["source"],
                    "employee_rate_source": employee["source"],
                    "contract_rate_version_id": client["version_id"],
                    "employee_rate_version_id": employee["version_id"],
                    "source_type": "service_report",
                    "source_id": report["id"],
                    "source_line_id": worker["id"],
                    "allocation_method": "direct",
                    "status": _line_status(report["order_status"], report["has_settlement"], report["has_invoice"]),
                    "incomplete": missing,
                })
            # 补贴类成本（餐补 / 复杂日报补贴）与上面 6 类工时无关，独立成行。
            _append_subsidy_lines(lines, report, worker, work_date, writing_fee, seen_meal_days)
    fixed_clauses = [
        "s.settlement_mode='fixed'", "s.status in ('confirmed','paid')",
        "s.settlement_date between ? and ?",
    ]
    fixed_params = [start_date, end_date]
    if order_id:
        fixed_clauses.append("s.service_order_id=?")
        fixed_params.append(order_id)
    if employee_id:
        fixed_clauses.append("s.employee_id=?")
        fixed_params.append(employee_id)
    fixed_invoice_cond = _invoice_order_links.invoice_order_sql(api["db"](), 'inv', 'so.id')
    fixed_rows = api["db"]().execute(
        f"""
        select s.*, u.name as employee_name, so.order_number, so.client_name,
               so.status as order_status,
               exists(select 1 from customer_reimbursements cr where cr.service_order_id=so.id) as has_settlement,
               exists(select 1 from invoices inv where {fixed_invoice_cond} and inv.status!='void') as has_invoice
        from service_order_employee_settlements s
        join users u on u.id=s.employee_id
        join service_orders so on so.id=s.service_order_id
        where {' and '.join(fixed_clauses)}
        order by s.settlement_date, so.order_number, u.name
        """,
        fixed_params,
    ).fetchall()
    for fixed in fixed_rows:
        cost = _money(fixed["fixed_amount"])
        lines.append({
            "work_date": fixed["settlement_date"], "service_order_id": fixed["service_order_id"],
            "order_number": fixed["order_number"], "client_name": fixed["client_name"],
            "employee_id": fixed["employee_id"], "employee_name": fixed["employee_name"],
            "category": "labor", "item_type": "fixed_project_compensation",
            "item_label": "项目固定报酬（全包）", "quantity": 1.0, "unit": "project",
            "client_rate": 0.0, "employee_rate": float(cost), "revenue": 0.0,
            "cost": float(cost), "profit": -float(cost),
            "client_rate_source": "not_client_billed", "employee_rate_source": "project_fixed_price",
            "contract_rate_version_id": None, "employee_rate_version_id": None,
            "source_type": "employee_fixed_settlement", "source_id": fixed["id"],
            "source_line_id": fixed["id"], "allocation_method": "direct",
            "status": _line_status(fixed["order_status"], fixed["has_settlement"], fixed["has_invoice"]),
            "incomplete": False,
        })
    return lines


def _work_hour_weights_for_orders(api, order_ids):
    """Return full-work-order labor-hour weights for expense allocation.

    The report date filter must not change how a whole-work-order expense is
    allocated.  For example, a personal-fuel claim covering an August/September
    job is first distributed across *all* actual work dates on that order; only
    after that do we apply the requested profitability date range.
    """
    order_ids = sorted({int(value) for value in order_ids if value})
    weights = defaultdict(lambda: defaultdict(Decimal))
    if not order_ids:
        return weights
    placeholders = ",".join("?" for _ in order_ids)
    reports = api["db"]().execute(
        f"""
        select service_reports.*
        from service_reports
        where service_reports.service_order_id in ({placeholders})
        order by service_reports.service_order_id,
                 coalesce(service_reports.actual_work_date, service_reports.report_date),
                 service_reports.id
        """,
        order_ids,
    ).fetchall()
    for report in reports:
        workers = api["db"]().execute(
            """
            select service_report_workers.user_id
            from service_report_workers
            where service_report_workers.report_id = ?
            order by service_report_workers.user_id
            """,
            (report["id"],),
        ).fetchall()
        if not workers:
            continue
        work_date = api["report_actual_date"](report)
        work_hours = Decimal(str(api["report_duration_hours"](report, len(workers)) or 0))
        if work_hours <= 0:
            continue
        for worker in workers:
            weights[(report["service_order_id"], worker["user_id"])][work_date] += work_hours
    return weights


def _lodging_ratios(api):
    ratios = {}
    reimbursements = api["db"]().execute(
        """
        select id, lodging_person_nights, lodging_cap_rate_snapshot
        from customer_reimbursements
        where id in (select distinct customer_reimbursement_id from customer_reimbursement_expense_links)
        """
    ).fetchall()
    for reimbursement in reimbursements:
        rows = api["db"]().execute(
            """
            select coalesce(customer_reimbursement_expense_links.settled_amount,
                            customer_reimbursement_expense_links.amount_snapshot) as amount_snapshot,
                   coalesce(projects.name, expense_items.project) as project_name,
                   expense_items.fuel_vehicle_type
            from customer_reimbursement_expense_links
            join expense_items on expense_items.id = customer_reimbursement_expense_links.expense_item_id
            left join projects on projects.id = expense_items.project_id
            where customer_reimbursement_expense_links.customer_reimbursement_id = ?
            """,
            (reimbursement["id"],),
        ).fetchall()
        lodging_total = Decimal("0")
        for row in rows:
            if api["customer_reimbursement_expense_field"](row["project_name"], row["fuel_vehicle_type"]) == "lodging":
                lodging_total += _money(row["amount_snapshot"])
        cap = _money(reimbursement["lodging_person_nights"]) * _money(reimbursement["lodging_cap_rate_snapshot"])
        ratios[reimbursement["id"]] = Decimal("1") if lodging_total <= 0 or cap <= 0 else min(Decimal("1"), cap / lodging_total)
    return ratios


def _order_lodging_totals(api, order_ids):
    """每个工单「已核准住宿费」合计。

    上限是整单一起算的（人晚 × 每晚上限对的是工单，不是单条报销），所以这里
    按工单汇总全部已核准住宿费，不受利润表当前的人员筛选影响。
    """
    totals = {}
    if not order_ids:
        return totals
    placeholders = ", ".join("?" * len(order_ids))
    rows = api["db"]().execute(
        f"""
        select expenses.service_order_id as service_order_id,
               expense_items.amount as amount,
               coalesce(projects.name, expense_items.project) as project_name,
               expense_items.fuel_vehicle_type as fuel_vehicle_type
        from expenses
        join expense_items on expense_items.expense_id = expenses.id
        left join projects on projects.id = expense_items.project_id
        where expenses.status = 'approved'
          and expenses.service_order_id in ({placeholders})
        """,
        tuple(order_ids),
    ).fetchall()
    for row in rows:
        if api["customer_reimbursement_expense_field"](row["project_name"], row["fuel_vehicle_type"]) == "lodging":
            key = row["service_order_id"]
            totals[key] = totals.get(key, Decimal("0")) + _money(row["amount"])
    return totals


def _lodging_cap_ratios(api, rows):
    """住宿费的「上限折算比例」（每工单一个）：min(1, 上限 / 住宿合计)。

    上限 = 人晚 × 每晚上限：
      - 人晚优先用工单结算单里存下来的数字（结算前审核页可手改，是人工确认过的）；
        没有结算单时用 settlement_review.default_person_nights() 的同款估算。
      - 每晚上限走 contract_rate('lodging_cap')，合同版本查不到时回落到全局设置
        的「住宿实报实销上限」。
    两者任一为 0（即没配上限）就按全额代垫处理 —— 那时确实没有可测量的亏损。
    """
    ratios = {}
    if not rows:
        return ratios
    field = api["customer_reimbursement_expense_field"]
    order_ids = sorted(
        {row["service_order_id"] for row in rows if field(row["project_name"], row["fuel_vehicle_type"]) == "lodging"}
    )
    if not order_ids:
        return ratios
    db = api["db"]()
    placeholders = ", ".join("?" * len(order_ids))
    totals = _order_lodging_totals(api, order_ids)
    orders = {
        row["id"]: row
        for row in db.execute(
            f"select id, start_date from service_orders where id in ({placeholders})",
            tuple(order_ids),
        ).fetchall()
    }
    settlements = {}
    for row in db.execute(
        f"""
        select service_order_id, lodging_person_nights, lodging_cap_rate_snapshot
        from customer_reimbursements
        where service_order_id in ({placeholders})
        order by is_current desc, created_at desc, id desc
        """,
        tuple(order_ids),
    ).fetchall():
        # 只认填了人晚的结算单：同一工单可能有多张草稿，空的那张没有参考价值。
        # 当前有效版本优先（is_current desc），修订草稿不能抢位。
        if _money(row["lodging_person_nights"]) > 0 and _money(row["lodging_cap_rate_snapshot"]) > 0:
            settlements.setdefault(row["service_order_id"], row)
    for order_id in order_ids:
        total = totals.get(order_id, Decimal("0"))
        if total <= 0:
            ratios[order_id] = Decimal("1")
            continue
        settlement = settlements.get(order_id)
        nights = _money(settlement["lodging_person_nights"]) if settlement else Decimal("0")
        rate = _money(settlement["lodging_cap_rate_snapshot"]) if settlement else Decimal("0")
        if nights <= 0:
            nights = Decimal(default_person_nights(db, order_id))
        if rate <= 0:
            order = orders.get(order_id)
            # 注意：数据库 Row 不支持 .get()（PG 与自定义 Row 都是），只能取列。
            raw_start = order["start_date"] if order else None
            work_date = str(raw_start or api["app_today"]().isoformat())[:10]
            rate = _money(
                contract_rate(
                    db,
                    order_id,
                    work_date,
                    "lodging_cap",
                    lodging_fallback=api["lodging_reimbursement_limit"](),
                )["rate"]
            )
        cap = nights * rate
        ratios[order_id] = Decimal("1") if cap <= 0 else min(Decimal("1"), cap / total)
    return ratios


def _selected_expense_map(api):
    ratios = _lodging_ratios(api)
    result = {}
    rows = api["db"]().execute(
        """
        select links.expense_item_id,
               coalesce(links.settled_amount, links.amount_snapshot) as amount_snapshot,
               (links.settled_amount is not null) as settled_is_explicit,
               links.customer_reimbursement_id,
               coalesce(projects.name, expense_items.project) as project_name,
               expense_items.fuel_vehicle_type
        from customer_reimbursement_expense_links links
        join customer_reimbursements cr on cr.id = links.customer_reimbursement_id
        join expense_items on expense_items.id = links.expense_item_id
        left join projects on projects.id = expense_items.project_id
        where cr.is_current or not exists (
            select 1 from customer_reimbursements current_row
            where current_row.service_order_id = cr.service_order_id
              and current_row.is_current
        )
        order by cr.created_at desc, cr.id desc
        """
    ).fetchall()
    for row in rows:
        if row["expense_item_id"] in result:
            continue
        amount = _money(row["amount_snapshot"])
        field = api["customer_reimbursement_expense_field"](row["project_name"], row["fuel_vehicle_type"])
        # 住宿：显式填写的结算金额视为「已按上限处理过的最终值」，不能再乘一次
        # 上限比例（否则 8,000 会被二次扣减）。只有仍跟随全额快照的行才折算。
        if field == "lodging" and not row["settled_is_explicit"]:
            amount *= ratios.get(row["customer_reimbursement_id"], Decimal("1"))
        result[row["expense_item_id"]] = {
            "amount": amount,
            "field": field,
        }
    return result


def _is_personal_fuel(api, row):
    if row["fuel_vehicle_type"] == "personal":
        return True
    name = str(row["project_name"] or "").strip()
    return api["normalized_project_name"](name) == "个人自驾油费"


def _client_rejected_expense_ids(api):
    """客户明确拒付、且完全没进结算的报销明细。

    这类明细在结算单上被「标记无需计入」，因此不出现在 expense_links 里。
    若仍按 PASS_THROUGH「未进结算也按成本确认收入」处理，公司实际收不回来的
    钱会显示成利润 0 —— 亏损被抹掉。这里把它们挑出来，收入按 0 计。
    只认每个工单「当前有效版本」的标记（没有当前版本时回退最新一张），
    避免历史草稿 / 修订草稿互相污染。"""
    rows = api["db"]().execute(
        """
        select ig.expense_item_id
        from customer_reimbursement_expense_ignores ig
        join customer_reimbursements cr on cr.id = ig.customer_reimbursement_id
        where cr.id = (
            select effective.id from customer_reimbursements effective
            where effective.service_order_id = cr.service_order_id
            order by effective.is_current desc, effective.created_at desc, effective.id desc
            limit 1
        )
        """
    ).fetchall()
    return {row["expense_item_id"] for row in rows}


def _expense_lines(api, start_date, end_date, order_id=None, employee_id=None):
    # Pull all approved expenses for the selected orders, then date-filter after
    # allocation so order-level personal fuel can be distributed across work days.
    clauses = ["expenses.status = 'approved'"]
    params = []
    if order_id:
        clauses.append("expenses.service_order_id = ?")
        params.append(order_id)
    if employee_id:
        clauses.append("coalesce(expenses.beneficiary_id, expenses.created_by) = ?")
        params.append(employee_id)
    expense_invoice_cond = _invoice_order_links.invoice_order_sql(api["db"](), 'inv', 'service_orders.id')
    rows = api["db"]().execute(
        f"""
        select expense_items.id as expense_item_id, expense_items.amount,
               expense_items.description, expense_items.fuel_vehicle_type,
               coalesce(projects.name, expense_items.project) as project_name,
               expenses.id as expense_id, expenses.expense_date,
               expenses.service_order_id,
               coalesce(expenses.beneficiary_id, expenses.created_by) as employee_id,
               users.name as employee_name,
               service_orders.order_number, service_orders.client_name,
               service_orders.status as order_status,
               exists(select 1 from customer_reimbursements cr
                      where cr.service_order_id = service_orders.id) as has_settlement,
               exists(select 1 from invoices inv
                      where {expense_invoice_cond} and inv.status != 'void') as has_invoice
        from expenses
        join expense_items on expense_items.expense_id = expenses.id
        join service_orders on service_orders.id = expenses.service_order_id
        left join projects on projects.id = expense_items.project_id
        left join users on users.id = coalesce(expenses.beneficiary_id, expenses.created_by)
        where {' and '.join(clauses)}
        order by expenses.expense_date, expenses.id, expense_items.sort_order, expense_items.id
        """,
        params,
    ).fetchall()
    selected = _selected_expense_map(api)
    client_rejected = _client_rejected_expense_ids(api)
    lodging_ratios = _lodging_cap_ratios(api, rows)
    weights = _work_hour_weights_for_orders(api, {row["service_order_id"] for row in rows})
    lines = []

    def append_line(row, work_date, cost, revenue, allocation_method, client_rate_source):
        if work_date < start_date or work_date > end_date:
            return
        revenue = _money(revenue)
        cost = _money(cost)
        lines.append({
            "work_date": work_date,
            "service_order_id": row["service_order_id"],
            "order_number": row["order_number"],
            "client_name": row["client_name"],
            "employee_id": row["employee_id"],
            "employee_name": row["employee_name"] or "-",
            "category": "expense",
            "item_type": api["customer_reimbursement_expense_field"](row["project_name"], row["fuel_vehicle_type"]) or "company_only",
            "item_label": row["project_name"],
            "quantity": 1.0,
            "unit": "expense",
            "client_rate": float(revenue),
            "employee_rate": float(cost),
            "revenue": float(revenue),
            "cost": float(cost),
            "profit": float(revenue - cost),
            "client_rate_source": client_rate_source,
            "employee_rate_source": "actual_approved_expense",
            "contract_rate_version_id": None,
            "employee_rate_version_id": None,
            "source_type": "expense_item",
            "source_id": row["expense_id"],
            "source_line_id": row["expense_item_id"],
            "allocation_method": allocation_method,
            "status": _line_status(row["order_status"], row["has_settlement"], row["has_invoice"]),
            "incomplete": False,
        })

    for row in rows:
        cost = _money(row["amount"])
        selection = selected.get(row["expense_item_id"])
        field = api["customer_reimbursement_expense_field"](row["project_name"], row["fuel_vehicle_type"])
        if selection:
            revenue = selection["amount"]
            source = "selected_settlement_expense"
        elif row["expense_item_id"] in client_rejected:
            # 客户明确不认（结算单上标记无需计入）：没有收入，成本全额进亏损。
            revenue = Decimal("0")
            source = "client_rejected"
        elif field == "lodging":
            # 住宿费实报实销但有上限：无论有没有进结算单，都按 人晚 × 每晚上限
            # 折算收入，超出上限的部分是真亏损（不能一律做成利润 0）。没配上限时
            # 比例是 1，等价于全额代垫。
            ratio = lodging_ratios.get(row["service_order_id"], Decimal("1"))
            revenue = cost * ratio
            source = "lodging_cap" if ratio < 1 else "pass_through_at_cost"
        elif field in PASS_THROUGH_EXPENSE_FIELDS:
            # 实报实销（代垫）项目：客户按实际成本全额补偿，未进入结算单也按成本
            # 确认收入，利润为 0。
            revenue = cost
            source = "pass_through_at_cost"
        else:
            revenue = Decimal("0")
            source = "not_client_billed"
        if _is_personal_fuel(api, row):
            # Customer never receives personal/self-drive fuel as a pass-through
            # under the current business rule. Allocate an order-level fuel claim
            # by the employee's work hours so daily/monthly profit is not distorted.
            revenue = Decimal("0")
            source = "not_client_billed"
            day_weights = weights.get((row["service_order_id"], row["employee_id"]), {})
            total_weight = sum(day_weights.values(), Decimal("0"))
            if day_weights and total_weight > 0:
                allocated = Decimal("0")
                weighted_days = sorted(day_weights.items())
                for index, (work_date, weight) in enumerate(weighted_days):
                    if index == len(weighted_days) - 1:
                        share = cost - allocated
                    else:
                        share = (cost * weight / total_weight).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                        allocated += share
                    append_line(row, work_date, share, 0, "by_work_hours", source)
                continue
        append_line(row, str(row["expense_date"] or "")[:10], cost, revenue, "direct", source)
    return lines


def build_profit_lines(api, start_date, end_date, order_id=None, employee_id=None):
    labor = _labor_lines(api, start_date, end_date, order_id, employee_id)
    expenses = _expense_lines(api, start_date, end_date, order_id, employee_id)
    return labor + expenses


def _group_lines(lines, mode):
    grouped = {}
    for line in lines:
        if mode == "month":
            key = line["work_date"][:7]
            label = key
        elif mode == "order":
            key = str(line["service_order_id"])
            label = f"{line['order_number']} · {line['client_name']}"
        else:
            key = line["work_date"]
            label = key
        bucket = grouped.setdefault(key, {
            "key": key,
            "label": label,
            "revenue": Decimal("0"),
            "cost": Decimal("0"),
            "profit": Decimal("0"),
            "incomplete": 0,
            "line_count": 0,
        })
        bucket["revenue"] += _money(line["revenue"])
        bucket["cost"] += _money(line["cost"])
        bucket["profit"] += _money(line["profit"])
        bucket["incomplete"] += 1 if line["incomplete"] else 0
        bucket["line_count"] += 1
    output = []
    for bucket in grouped.values():
        revenue = bucket["revenue"]
        bucket["margin"] = float((bucket["profit"] / revenue * 100) if revenue else 0)
        for field in ("revenue", "cost", "profit"):
            bucket[field] = float(bucket[field])
        output.append(bucket)
    return sorted(output, key=lambda row: row["key"], reverse=True)


def _summary(lines):
    revenue = sum((_money(line["revenue"]) for line in lines), Decimal("0"))
    cost = sum((_money(line["cost"]) for line in lines), Decimal("0"))
    profit = revenue - cost
    by_category = {}
    for category in ("labor", "allowance", "expense"):
        category_lines = [line for line in lines if line["category"] == category]
        cat_revenue = sum((_money(line["revenue"]) for line in category_lines), Decimal("0"))
        cat_cost = sum((_money(line["cost"]) for line in category_lines), Decimal("0"))
        by_category[category] = {
            "revenue": float(cat_revenue),
            "cost": float(cat_cost),
            "profit": float(cat_revenue - cat_cost),
        }
    return {
        "revenue": float(revenue),
        "cost": float(cost),
        "profit": float(profit),
        "margin": float((profit / revenue * 100) if revenue else 0),
        "incomplete": sum(1 for line in lines if line["incomplete"]),
        "by_category": by_category,
    }


def register_profitability_routes(app, api):
    @app.get("/reports/profitability")
    @api["login_required"]
    def profitability_report():
        if not api["has_menu_permission"]("profitability") or not api["has_action_permission"]("profitability", "view"):
            abort(403)
        start_date, end_date = _requested_range(api["app_today"]())
        order_id_text = request.args.get("service_order_id", "").strip()
        order_id = int(order_id_text) if order_id_text.isdigit() else None
        employee_id_text = request.args.get("employee_id", "").strip()
        employee_id = int(employee_id_text) if employee_id_text.isdigit() else None
        mode = request.args.get("group_by", "day")
        if mode not in {"day", "month", "order"}:
            mode = "day"
        lines = build_profit_lines(api, start_date, end_date, order_id, employee_id)
        rows = _group_lines(lines, mode)
        orders = api["db"]().execute(
            "select id, order_number, client_name from service_orders order by order_number desc"
        ).fetchall()
        employees = api["db"]().execute(
            "select id, name from users order by name, id"
        ).fetchall()
        return render_template(
            "profitability.html",
            lines=lines,
            rows=rows,
            summary=_summary(lines),
            start_date=start_date,
            end_date=end_date,
            selected_order_id=order_id,
            selected_employee_id=employee_id,
            group_by=mode,
            orders=orders,
            employees=employees,
        )
