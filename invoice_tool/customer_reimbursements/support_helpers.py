"""Legacy-compatible settlement_support helpers; explicit runtime dependencies."""

# 报价单表单把这些字段先 json.dumps 成字符串，再整份快照 dumps 一次。
# 生产修订里 rate_schedule / pricing_lines / travel_expenses 因此是字符串，不是数组。
_EMBEDDED_JSON_FIELDS = ("rate_schedule", "pricing_lines", "travel_expenses", "project_lines")


def _decode_embedded_json(value):
    """把嵌在快照里的 JSON 字符串再解析一层（与报价页 _rate_map_from_json 相同）。"""
    import json as _json
    current = value
    for _ in range(2):
        if not isinstance(current, str):
            break
        text = current.strip()
        if not text:
            return []
        try:
            current = _json.loads(text)
        except (ValueError, TypeError):
            break
    return current


def _parse_quotation_revision_snapshot(quotation_revision):
    import json as _json
    if not quotation_revision:
        return {}
    raw = quotation_revision["snapshot_json"]
    if isinstance(raw, dict):
        data = dict(raw)
    else:
        try:
            data = _json.loads(raw or "{}")
        except (ValueError, TypeError):
            return {}
        if not isinstance(data, dict):
            return {}
    for key in _EMBEDDED_JSON_FIELDS:
        if isinstance(data.get(key), str):
            data[key] = _decode_embedded_json(data[key])
    return data


def excessive_following_mileage_rows(order_id, threshold=500, *, db):
    return db().execute(
        """
        select service_reports.id as report_id, service_reports.report_date,
               users.name as worker_name, service_report_workers.driving_miles
        from service_report_workers
        join service_reports on service_reports.id = service_report_workers.report_id
        join users on users.id = service_report_workers.user_id
        where service_reports.service_order_id = ?
          and service_report_workers.travel_mode = 'following'
          and service_report_workers.driving_miles > ?
        order by service_reports.report_date, users.name
        """,
        (order_id, threshold),
    ).fetchall()


def _fallback_row_for_worker(candidates_by_worker, worker_key, *, _reimbursement_date_key):
    """报销精确（人名+日期）匹配落空时回落到同一员工的已有明细行，避免
    『同人异日拆行』导致同一来源被计入两次（翻倍根因②）。
    - 该员工只有一行 → 直接复用
    - 多行 → 取 project_date 最近的一行（'YYYY-MM-DD' 字符串比较有效）
    - 该员工无任何行 → 返回 None（由调用方新建行）
    """
    rows = candidates_by_worker.get(worker_key)
    if not rows:
        return None
    if len(rows) == 1:
        return rows[0]
    return max(rows, key=lambda r: _reimbursement_date_key(r.get("project_date")))


LEGACY_ACTIVE_INVOICE_SQL = """
        select *
        from invoices
        where service_order_id = ? and status != 'void'
        order by issue_date desc, id desc
        limit 1
        """


def service_order_active_invoice(order_id, *, db):
    """工单当前的有效发票。

    一张发票可以覆盖多个工单（invoice_orders 关系表），因此先用关系表拿到覆盖该工单的
    发票 id，再取其中最新的一张；关系表缺失或该工单尚未回填时回退旧列，老数据照常可查。
    """
    if not order_id:
        return None
    has_links = False
    invoice_ids = []
    try:
        from invoice_tool.invoices.order_links import service_order_link_state
        state = service_order_link_state(order_id, db=db)
        has_links = state['has_rows']
        invoice_ids = state['active_invoice_ids']
    except Exception:
        has_links = False
        invoice_ids = []
    if has_links:
        # 关系表已覆盖该工单：只认关系表。全部释放表示工单开票资格已被收回，不能回退旧列。
        if not invoice_ids:
            return None
        row = db().execute(
            "select * from invoices where id in (%s) and status != 'void'"
            " order by issue_date desc, id desc limit 1" % ", ".join("?" for _ in invoice_ids),
            tuple(invoice_ids),
        ).fetchone()
        return row
    return db().execute(LEGACY_ACTIVE_INVOICE_SQL, (order_id,)).fetchone()


def remove_customer_reimbursement_pdf(reimbursement, *, customer_reimbursement_file_path, os):
    path = customer_reimbursement_file_path(reimbursement)
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
