"""Legacy-compatible quotation_rows helpers; explicit runtime dependencies."""

def _rate_schedule_items(value):
    """费率表可能仍是 JSON 字符串（快照双层编码）。解析成 dict 列表，失败则为空。"""
    import json
    current = [] if value is None else value
    for _ in range(2):
        if isinstance(current, list):
            break
        if isinstance(current, str) and current.strip():
            try:
                current = json.loads(current)
                continue
            except (ValueError, TypeError):
                return []
        return []
    if not isinstance(current, list):
        return []
    return [item for item in current if isinstance(item, dict)]


def split_travel_hours_by_mode(mode, travel_hours, to_float):
    """按出行方式把交通工时归到报表的正确列。

    * 自驾 / 随行 / 历史：进「交通工时」列，按交通工时单价计费。
    * 飞机 / 租车：进「公共交通工时」列，不再占用交通工时。

    两种情况都不再折进里程费——里程费只算「里程 × 里程单价」，
    避免工时钱被藏在里程金额里看不出来。
    """
    hours = to_float(travel_hours)
    if mode in {"flight", "rental_drive"}:
        return 0.0, hours
    return hours, 0.0


def build_quotation_settlement_rows(order, quotation_revision, *, _parse_quotation_revision_snapshot, calculate_customer_reimbursement_item, canonical_commercial_rate_key, db, driving_rate_missing, driving_transport_amount, money_decimal, money_float, normalize_driving_mode, normalize_settlement_mode, report_actual_date, split_report_labor_hours, to_float):
    """按报价单修订快照生成结算行。

    费率、自驾交通计费方式、折扣、结算方式全部来自报价单修订快照（不可变），
    保证结算可追溯；后续修改报价不影响已生成结算。
    自驾计费：自驾里程单价取自费率表 mileage（Per Mile），自驾交通工时单价取自
    费率表 Travel Time（内部 key 为 travel_hours，Per Hour）。启用项目但对应费率未明确填写时阻止生成，
    避免漏收费；明确填 0 视为已配置。费率表为空，或要用的费率键缺失 / 空白，都不是已配置。
    """
    snapshot = _parse_quotation_revision_snapshot(quotation_revision)
    rate_items = _rate_schedule_items(snapshot.get("rate_schedule"))
    by_key = {
        canonical_commercial_rate_key(item.get("key")): item
        for item in rate_items
    }

    def qrate(key):
        """快照里明确写下的费率（含 0）。缺失或空白返回 None，不当作已配置的 0。"""
        item = by_key.get(key)
        if not isinstance(item, dict):
            return None
        rate = item.get("rate")
        if rate is None or str(rate).strip() == "":
            return None
        return money_float(rate)

    def applied_rate(key):
        rate = qrate(key)
        return 0.0 if rate is None else rate

    driving_mode = normalize_driving_mode(snapshot.get("driving_billing_mode"))
    settlement_mode = normalize_settlement_mode(snapshot.get("settlement_mode"))
    fixed_price = snapshot.get("layout") == "project" or settlement_mode == "fixed" or snapshot.get("pricing_type") == "fixed"
    gross_total = money_decimal(snapshot.get("gross_total") or quotation_revision["total"] or 0)
    discount_amount = money_decimal(snapshot.get("discount_amount") or 0)
    mileage_rate = qrate("mileage")                 # 自驾里程单价（Per Mile）；None 表示未配置
    driving_time_rate = qrate("travel_hours")       # 自驾交通工时单价（Per Hour）
    if not fixed_price:
        if not rate_items:
            raise ValueError(
                "报价单修订没有可用的费率表，无法按报价结算。请先在报价单费率表中填写费率后再保存工单结算。"
            )
        missing = driving_rate_missing(driving_mode, mileage_rate, driving_time_rate)
        if missing:
            raise ValueError(
                "报价单自驾计费费率未配置：" + "、".join(missing)
                + "。请先在报价单费率表中填写对应费率后再保存工单结算。"
            )
    standard_rate = applied_rate("regular_hours")
    overtime_rate = applied_rate("overtime_hours")
    holiday_rate = applied_rate("holiday_hours")
    transport_rate = applied_rate("travel_hours")
    public_rate = applied_rate("public_transport_hours")
    mileage_rate = applied_rate("mileage")
    driving_time_rate = applied_rate("travel_hours")

    order_id = order["id"]
    reports = db().execute(
        """
        select service_reports.*
        from service_reports
        where service_reports.service_order_id = ?
        order by service_reports.report_date asc, service_reports.id asc
        """,
        (order_id,),
    ).fetchall()
    rows = []
    for report in reports:
        workers = db().execute(
            """
            select users.id as worker_user_id, users.name, service_report_workers.driving_miles,
                   service_report_workers.travel_mode, service_report_workers.travel_hours,
                   service_report_workers.public_transport_hours as worker_public_transport_hours
            from service_report_workers
            join users on users.id = service_report_workers.user_id
            where service_report_workers.report_id = ?
            order by users.name
            """,
            (report["id"],),
        ).fetchall()
        if not workers:
            continue
        for worker in workers:
            mode = worker["travel_mode"] or "legacy"
            worker_report = dict(report)
            # 飞机 / 租车 → 公共交通工时；自驾 / 随行 / 历史 → 交通工时。
            transport_hours_from_mode, public_hours_from_mode = split_travel_hours_by_mode(
                mode, worker["travel_hours"], to_float
            )
            worker_report["worker_travel_hours"] = transport_hours_from_mode
            worker_report["worker_public_transport_hours"] = (
                to_float(worker["worker_public_transport_hours"]) + public_hours_from_mode
            )
            # 注入出行方式：拆分逻辑据此对自驾/历史清零交通工时，避免自驾工时再进
            # 交通工时费重复计收；随行工时保留。
            worker_report["worker_travel_mode"] = mode
            labor_hours = split_report_labor_hours(worker_report, len(workers))
            work_date = report_actual_date(report)

            is_driver = mode in {"self_drive", "legacy"}
            # 随行、飞机、租车不计里程。
            if mode in {"following", "flight", "rental_drive"}:
                billing_miles = 0
            elif report["mileage_billing_method"] == "per_vehicle":
                billing_miles = worker["driving_miles"] if is_driver else 0
            else:
                billing_miles = worker["driving_miles"] if is_driver else 0
            # 仅时长档不计里程。
            if driving_mode == "time_only":
                billing_miles = 0
            # 自驾工时：里程档不计工时；时长档 / 里程＋时长档计入，随自驾交通计费合并结算。
            driving_hours = to_float(worker["travel_hours"]) if is_driver else 0.0
            if driving_mode == "mileage_only":
                driving_hours = 0.0
            driving_amount = driving_transport_amount(
                driving_mode, billing_miles, driving_hours, mileage_rate, driving_time_rate
            )
            row = {
                "source_report_id": report["id"],
                "source_worker_user_id": worker["worker_user_id"],
                "worker_name": worker["name"],
                "project_date": work_date,
                "standard_hours": labor_hours["standard_hours"],
                "transport_hours": labor_hours["travel_hours"],
                "public_transport_hours": labor_hours["public_transport_hours"],
                "overtime_hours": labor_hours["overtime_hours"],
                "holiday_hours": labor_hours["holiday_hours"],
                "standard_rate": standard_rate,
                "transport_rate": transport_rate,
                "public_transport_rate": public_rate,
                "overtime_rate": overtime_rate,
                "holiday_rate": holiday_rate,
                "lodging": 0, "airfare": 0, "baggage": 0, "rental_car": 0, "fuel": 0,
                "parking": 0, "taxi": 0,
                "miles": billing_miles or 0,
                "mileage_rate": mileage_rate,
                "driving_amount": money_float(driving_amount),
                "other": 0,
            }
            rows.append(calculate_customer_reimbursement_item(row, len(rows)))
    return rows


def customer_reimbursement_seed_rows(order_id, *, build_quotation_settlement_rows, calculate_customer_reimbursement_item, db, report_actual_date, resolve_contract_rates, split_report_labor_hours, to_float):
    order = db().execute(
        "select id, settlement_basis, quotation_id from service_orders where id = ?",
        (order_id,),
    ).fetchone()
    if order and order["settlement_basis"] == "quotation":
        # 按报价单修订快照生成结算行（费率/自驾方式/折扣/结算方式取自不可变快照）
        if not order["quotation_id"]:
            raise ValueError("该工单设置为按报价结算，但没有关联报价单。")
        quotation_revision = db().execute(
            """
            select quotation_revisions.*
            from quotation_revisions
            join quotations on quotations.id = quotation_revisions.quotation_id
            where quotation_revisions.quotation_id = ?
              and quotation_revisions.revision_no = quotations.current_revision_no
            """,
            (order["quotation_id"],),
        ).fetchone()
        if not quotation_revision:
            raise ValueError("关联报价单还没有可用于结算的修订版本，请先保存报价单。")
        return build_quotation_settlement_rows(order, quotation_revision)
    reports = db().execute(
        """
        select service_reports.*
        from service_reports
        where service_reports.service_order_id = ?
        order by service_reports.report_date asc, service_reports.id asc
        """,
        (order_id,),
    ).fetchall()
    rows = []
    for report in reports:
        workers = db().execute(
            """
            select users.id as worker_user_id, users.name, service_report_workers.driving_miles,
                   service_report_workers.travel_mode, service_report_workers.travel_hours,
                   service_report_workers.public_transport_hours as worker_public_transport_hours
            from service_report_workers
            join users on users.id = service_report_workers.user_id
            where service_report_workers.report_id = ?
            order by users.name
            """,
            (report["id"],),
        ).fetchall()
        if not workers:
            continue
        for worker in workers:
            mode = worker["travel_mode"] or "legacy"
            worker_report = dict(report)
            transport_hours_from_mode, public_hours_from_mode = split_travel_hours_by_mode(
                mode, worker["travel_hours"], to_float
            )
            worker_report["worker_travel_hours"] = transport_hours_from_mode
            worker_report["worker_public_transport_hours"] = (
                to_float(worker["worker_public_transport_hours"]) + public_hours_from_mode
            )
            # 合同口径：自驾只按里程、随行按时长；注入出行方式后拆分逻辑对自驾/历史
            # 清零交通工时，避免自驾工时与里程费重复计收。
            worker_report["worker_travel_mode"] = mode
            labor_hours = split_report_labor_hours(worker_report, len(workers))
            work_date = report_actual_date(report)
            resolved_rates, _missing = resolve_contract_rates(order_id, work_date)
            standard_rate = resolved_rates["standard_rate"]
            travel_rate = resolved_rates["transport_rate"]
            public_rate = resolved_rates["public_transport_rate"]
            overtime_rate = resolved_rates["overtime_rate"]
            holiday_rate = resolved_rates["holiday_rate"]
            mileage_rate = resolved_rates["mileage_rate"]
            is_driver = mode in {"self_drive", "legacy"}
            # 随行、飞机、租车不计里程；合同自驾只走里程。
            if mode in {"following", "flight", "rental_drive"}:
                billing_miles = 0
            elif report["mileage_billing_method"] == "per_vehicle":
                billing_miles = worker["driving_miles"] if is_driver else 0
            else:
                billing_miles = worker["driving_miles"] if is_driver else 0
            row = {
                "source_report_id": report["id"],
                "source_worker_user_id": worker["worker_user_id"],
                "worker_name": worker["name"],
                "project_date": work_date,
                "standard_hours": labor_hours["standard_hours"],
                "transport_hours": labor_hours["travel_hours"],
                "public_transport_hours": labor_hours["public_transport_hours"],
                "overtime_hours": labor_hours["overtime_hours"],
                "holiday_hours": labor_hours["holiday_hours"],
                "standard_rate": standard_rate,
                "transport_rate": travel_rate,
                "public_transport_rate": public_rate,
                "overtime_rate": overtime_rate,
                "holiday_rate": holiday_rate,
                "lodging": 0,
                "airfare": 0,
                "baggage": 0,
                "rental_car": 0,
                "fuel": 0,
                "parking": 0,
                "taxi": 0,
                "miles": billing_miles or 0,
                "mileage_rate": mileage_rate,
                "other": 0,
            }
            rows.append(calculate_customer_reimbursement_item(row, len(rows)))
    return rows
