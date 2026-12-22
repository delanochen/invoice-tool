"""Legacy-compatible invoice helpers with explicit runtime dependencies."""

def invoice_items_from_form(*, db, request, to_float):
    rows = []
    descriptions = request.form.getlist("item_description")
    projects = request.form.getlist("project_id")
    amounts = request.form.getlist("amount")
    if len(projects) != len(amounts):
        raise ValueError("发票明细不完整，请检查每一行项目和金额。")
    pairs = list(zip(projects, amounts))
    for index, (project_id, amount) in enumerate(pairs):
        if not project_id:
            raise ValueError(f"第 {index + 1} 行：请选择发票项目。")
        project = db().execute(
            "select * from projects where id = ? and project_type = 'invoice' and is_active = 1",
            (project_id,),
        ).fetchone()
        if not project:
            raise ValueError("选择的项目不存在或已停用，请重新选择项目。")
        description = descriptions[index].strip() if index < len(descriptions) else ""
        rows.append((project, to_float(amount), description or project["name"]))
    if not rows:
        raise ValueError("请至少选择一个项目明细。")
    # 行是 (项目, 金额, 说明)。金额在第二项；不能按两元组拆，否则保存发票会报 too many values to unpack。
    # 只有 0 行时仍报「必须大于 0」，和原来只填 0 的保存失败提示保持一致。
    if any(row[1] == 0 for row in rows) and any(row[1] != 0 for row in rows):
        raise ValueError("发票明细金额不能为 0。")
    if sum(row[1] for row in rows) <= 0:
        raise ValueError("发票金额必须大于 0。")
    return rows


def line_tax_rate(project, amount):
    """Negative deduction lines are stored at 0% tax. Positive lines keep the project rate."""
    if float(amount) < 0:
        return 0
    return project["tax_rate"]


def posted_client_id(*, request):
    try:
        return int(request.form.get("client_id"))
    except (TypeError, ValueError):
        raise ValueError("请选择客户。")


def posted_service_order_id(require_start_date=False, required=False, *, request, require_service_order):
    value = request.form.get("service_order_id")
    if not value:
        if required:
            raise ValueError("请选择关联工单。")
        return None
    try:
        order_id = int(value)
    except (TypeError, ValueError):
        raise ValueError("请选择有效工单。")
    order = require_service_order(order_id)
    if require_start_date and not order["start_date"]:
        raise ValueError("所选工单还没有开始日期，请先编辑工单并维护开始日期。")
    return order_id


def invoice_retry_values(form, defaults):
    """Redisplay posted values after failed validation; never use them as trusted saved data."""
    fields = ("invoice_number", "client_id", "service_order_id", "issue_date", "due_date",
              "currency", "notes", "customer_reimbursement_id", "customer_reimbursement_ids")
    values = {**defaults, **{field: form.get(field) for field in fields if field in form}}
    projects, amounts, taxes, descriptions = (
        form.getlist(field) for field in ("project_id", "amount", "item_tax_rate", "item_description")
    )
    def at(items, index, fallback=""):
        return items[index] if index < len(items) else fallback
    rows = [
        {"project_id": at(projects, index), "amount": at(amounts, index),
         "tax_rate": at(taxes, index, "0"), "description": at(descriptions, index)}
        for index in range(max(map(len, (projects, amounts, taxes, descriptions)), default=0))
    ]
    return values, rows
