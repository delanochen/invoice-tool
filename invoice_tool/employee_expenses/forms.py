"""Legacy-compatible employee-expense forms; explicit dependencies only."""
from invoice_tool.employee_expenses import funding

def expense_defaults(expense=None, *, app_today, expense_beneficiary_id, g, next_expense_number):
    if expense:
        return dict(expense) | {"beneficiary_id": expense_beneficiary_id(expense)}
    return {
        "beneficiary_id": g.user["id"],
        "expense_number": next_expense_number(),
        "project_id": None,
        "project": "",
        "expense_date": app_today().isoformat(),
        "amount": "",
        "currency": "USD",
        "description": "",
        "business_purpose": "",
        "status": "draft",
    }


def expense_items(expense_id, *, db):
    return db().execute(
        """
        select expense_items.*, projects.is_active,
               cards.nickname as card_nickname, cards.last4 as card_last4
        from expense_items
        left join projects on projects.id = expense_items.project_id
        left join corporate_cards as cards on cards.id = expense_items.corporate_card_id
        where expense_items.expense_id = ?
        order by expense_items.sort_order, expense_items.id
        """,
        (expense_id,),
    ).fetchall()


def expense_items_from_form(expense_id=None, *, db, is_fuel_project_name, re, request, secrets, to_float):
    project_ids = request.form.getlist("project_id")
    line_keys = request.form.getlist("item_line_key")
    amounts = request.form.getlist("item_amount")
    descriptions = request.form.getlist("item_description")
    fuel_vehicle_types = request.form.getlist("fuel_vehicle_type")
    funding_sources = request.form.getlist("item_funding_source")
    card_ids = request.form.getlist("item_card_id")
    external_payees = request.form.getlist("item_external_payee")
    # 兼容旧客户端/旧缓存页面：完全没有资金来源字段时全部按员工垫付
    # （等同改造前行为）；有字段但与行数不一致则说明页面模板错位，直接报错
    # 防止把卡错配到别的行。
    legacy_form = "item_funding_source" not in request.form
    if not legacy_form and len({len(funding_sources), len(card_ids), len(external_payees), len(project_ids)}) != 1:
        raise ValueError("明细行数据不完整，请刷新页面重试。")
    default_funding = funding.normalize_funding(request.form.get("default_funding_source"))
    rows = []
    seen_line_keys = set()
    for index, project_id in enumerate(project_ids):
        if not project_id:
            continue
        project = db().execute(
            """
            select * from projects
            where id = ? and project_type = 'expense'
              and (is_active = 1 or id in (
                  select project_id from expense_items where expense_id = ?
              ))
            """,
            (project_id, expense_id or 0),
        ).fetchone()
        if not project:
            raise ValueError("选择的员工报销项目不存在或已停用，请重新选择。")
        amount = to_float(amounts[index] if index < len(amounts) else 0)
        if amount <= 0:
            raise ValueError("每个员工报销项目的金额必须大于 0。")
        fuel_vehicle_type = ""
        if is_fuel_project_name(project["name"]):
            fuel_vehicle_type = (
                fuel_vehicle_types[index].strip()
                if index < len(fuel_vehicle_types)
                else ""
            )
            if fuel_vehicle_type not in {"personal", "rental"}:
                raise ValueError("油费报销必须选择个人／自有车辆或租赁车辆。")
        description = descriptions[index].strip() if index < len(descriptions) else ""
        line_key = line_keys[index].strip() if index < len(line_keys) else ""
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", line_key) or line_key in seen_line_keys:
            line_key = f"line-{secrets.token_urlsafe(12)}"
        seen_line_keys.add(line_key)
        if legacy_form:
            funding_source = funding.FUNDING_EMPLOYEE
            corporate_card_id = None
            external_payee = ""
        else:
            # 空值行取表头默认付款方式；卡号/付款对象原样带出交给校验。
            funding_source = funding.normalize_funding(
                funding_sources[index] if index < len(funding_sources) else "",
                default=default_funding,
            )
            raw_card = card_ids[index].strip() if index < len(card_ids) else ""
            corporate_card_id = int(raw_card) if raw_card.isdigit() else None
            external_payee = (
                external_payees[index].strip() if index < len(external_payees) else ""
            )
        rows.append(
            {
                "line_key": line_key,
                "project": project,
                "amount": amount,
                "description": description,
                "fuel_vehicle_type": fuel_vehicle_type or None,
                "funding_source": funding_source,
                "corporate_card_id": corporate_card_id,
                "external_payee": external_payee,
                "sort_order": len(rows),
            }
        )
    if not rows:
        raise ValueError("请至少添加一个员工报销项目。")
    return rows


def validate_expense_items_funding(item_rows, *, db, beneficiary_id,
                                   actor_can_override_holder=False):
    """行级资金来源校验：卡对象从 DB 实查，规则见 funding.validate_line。"""
    for item in item_rows:
        corporate_card = None
        if item.get("corporate_card_id"):
            corporate_card = db().execute(
                "select id, nickname, holder_user_id, is_active from corporate_cards where id = ?",
                (item["corporate_card_id"],),
            ).fetchone()
            if corporate_card is None:
                raise ValueError("所选公司卡不存在，请重新选择。")
        funding.validate_line(
            funding_source=item.get("funding_source"),
            corporate_card=corporate_card,
            external_payee=item.get("external_payee"),
            fuel_vehicle_type=item.get("fuel_vehicle_type"),
            beneficiary_id=beneficiary_id,
            actor_role=None,
            actor_can_override_holder=actor_can_override_holder,
        )
    return item_rows


def save_expense_items(expense_id, item_rows, *, db, expense_attachment_path, get_expense_attachments, os):
    retained_keys = {item["line_key"] for item in item_rows}
    existing_items = db().execute(
        "select * from expense_items where expense_id = ? order by id",
        (expense_id,),
    ).fetchall()
    existing_by_key = {item["line_key"]: item for item in existing_items}
    removed_items = [item for item in existing_items if item["line_key"] not in retained_keys]

    # Settlement links point at expense_items.id.  Replacing every row during an
    # edit breaks those links (and PostgreSQL correctly rejects the delete).
    # Keep retained rows in place; a linked row may not be removed from the form.
    for item in removed_items:
        linked = db().execute(
            "select 1 from customer_reimbursement_expense_links where expense_item_id = ? limit 1",
            (item["id"],),
        ).fetchone()
        if linked:
            raise ValueError(
                f"报销项目“{item['project']}”已被客户结算引用，不能删除；请保留该项目后再提交。"
            )

    existing_attachments = get_expense_attachments(expense_id)
    for attachment in existing_attachments:
        attachment_key = (attachment["expense_item_key"] or "").strip()
        if attachment_key and attachment_key not in retained_keys:
            try:
                os.remove(expense_attachment_path(attachment))
            except FileNotFoundError:
                pass
            db().execute("delete from expense_attachments where id = ?", (attachment["id"],))
    for item in removed_items:
        db().execute("delete from expense_items where id = ?", (item["id"],))
    for item in item_rows:
        project = item["project"]
        existing = existing_by_key.get(item["line_key"])
        values = (
            project["id"],
            project["name"],
            item["amount"],
            item["description"],
            item["fuel_vehicle_type"],
            item["sort_order"],
            item.get("funding_source") or funding.FUNDING_EMPLOYEE,
            item.get("corporate_card_id"),
            item.get("external_payee") or "",
        )
        if existing:
            db().execute(
                """
                update expense_items
                set project_id = ?, project = ?, amount = ?, description = ?,
                    fuel_vehicle_type = ?, sort_order = ?,
                    funding_source = ?, corporate_card_id = ?, external_payee = ?
                where id = ?
                """,
                values + (existing["id"],),
            )
        else:
            db().execute(
                """
                insert into expense_items (
                    expense_id, line_key, project_id, project, amount, description,
                    fuel_vehicle_type, sort_order,
                    funding_source, corporate_card_id, external_payee
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (expense_id, item["line_key"]) + values,
            )
