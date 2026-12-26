"""Work-order numbering and deletion dependencies; preserve legacy behavior."""
from invoice_tool.invoices import order_links as _invoice_order_links


def next_service_order_number(*, app_today, db, lock_number_allocation):
    lock_number_allocation(db())
    prefix = f"SO{app_today():%y%m}"
    rows = db().execute(
        """
        select order_number from service_orders
        where order_number like ?
        order by order_number
        """,
        (f"{prefix}%",),
    ).fetchall()
    used = set()
    for row in rows:
        suffix = row["order_number"][len(prefix):]
        if suffix.isdigit() and int(suffix) > 0:
            used.add(int(suffix))
    sequence = 1
    while sequence in used:
        sequence += 1
    return f"{prefix}{sequence:03d}"


def service_order_dependency_counts(order_id, *, db):
    invoice_cond = _invoice_order_links.invoice_order_sql(db(), 'invoices', '?')
    return {
        "reports": db().execute(
            "select count(*) as count from service_reports where service_order_id = ?",
            (order_id,),
        ).fetchone()["count"],
        "invoices": db().execute(
            "select count(*) as count from invoices where (%s) and status != 'void'" % invoice_cond,
            _invoice_order_links.invoice_order_params(invoice_cond, order_id),
        ).fetchone()["count"],
        "customer_reimbursements": db().execute(
            "select count(*) as count from customer_reimbursements where service_order_id = ?",
            (order_id,),
        ).fetchone()["count"],
        "expenses": db().execute(
            "select count(*) as count from expenses where service_order_id = ?",
            (order_id,),
        ).fetchone()["count"],
    }


def service_order_delete_blockers(order_id, *, service_order_dependency_counts):
    counts = service_order_dependency_counts(order_id)
    labels = {
        "reports": "工作日报",
        "invoices": "发票",
        "customer_reimbursements": "工单结算",
        "expenses": "员工报销",
    }
    return [labels[key] for key, count in counts.items() if count]

def manual_order_status(connection, order_id, requested, reason):
    """Validate a manual transition while holding the same row lock as financial updates."""
    lock = " for update" if getattr(connection, "dialect", "sqlite") == "postgresql" else ""
    current = connection.execute(
        "select status, manual_close_reason, status_before_manual_close from service_orders where id = ?" + lock,
        (order_id,),
    ).fetchone()
    status = current["status"]
    prior = current["status_before_manual_close"]
    saved_reason = current["manual_close_reason"]
    if not requested or requested == status:
        return status, saved_reason, prior
    if requested == "reopen" and status == "closed" and prior in {"not_started", "open"}:
        return prior, None, None
    if status not in {"not_started", "open"} or requested not in {"not_started", "open", "closed"}:
        raise ValueError("该状态由结算和发票核销自动更新，不能手动更改。")
    if requested != "closed":
        return requested, None, None
    if not reason:
        raise ValueError("请输入关闭原因。")
    invoice_condition = _invoice_order_links.invoice_order_sql(connection, "invoices", "?")
    has_invoice = connection.execute(
        f"select 1 from invoices where ({invoice_condition}) and status <> 'void' limit 1",
        _invoice_order_links.invoice_order_params(invoice_condition, order_id),
    ).fetchone()
    has_settlement = connection.execute(
        "select 1 from customer_reimbursements where service_order_id = ? and status in ('submitted', 'approved') limit 1",
        (order_id,),
    ).fetchone()
    if has_invoice or has_settlement:
        raise ValueError("已有有效发票或已提交的结算，不能手动关闭工单。")
    return "closed", reason, status
