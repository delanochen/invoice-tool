"""Corporate card catalog endpoints (admin/manager/finance writable).

卡的敏感信息只存 last4 + 发卡行 + 昵称（决策 D10）：
服务端强制 last4 为 4 位数字，绝不接受完整卡号，也不做 Luhn 校验以免
鼓励输入全卡号。
"""
import re
from flask import abort, flash, g, redirect, render_template, request, url_for


_LAST4_PATTERN = re.compile(r"^[0-9]{4}$")
_STATEMENT_DAY_MAX = 31


def register_corporate_card_routes(app, *, db, login_required, log_action, now, normalized_role):
    @login_required
    def corporate_cards():
        cards = db().execute(
            """
            select corporate_cards.*, users.name as holder_name, creators.name as created_by_name
            from corporate_cards
            join users on users.id = corporate_cards.holder_user_id
            left join users as creators on creators.id = corporate_cards.created_by
            order by corporate_cards.is_active desc, corporate_cards.nickname
            """
        ).fetchall()
        holders = db().execute(
            "select id, name from users where role in ('admin','manager','finance','employee') order by name"
        ).fetchall()
        return render_template(
            "corporate_cards.html",
            cards=cards,
            holders=holders,
        )

    def _parse_card_form():
        nickname = (request.form.get("nickname", "") or "").strip()
        issuer = (request.form.get("issuer", "") or "").strip()
        last4 = (request.form.get("last4", "") or "").strip()
        holder_raw = (request.form.get("holder_user_id", "") or "").strip()
        statement_day = (request.form.get("statement_day", "") or "").strip()
        due_day = (request.form.get("due_day", "") or "").strip()
        notes = (request.form.get("notes", "") or "").strip()
        if not nickname:
            raise ValueError("请填写卡片昵称。")
        if not _LAST4_PATTERN.fullmatch(last4):
            raise ValueError("末四位必须是 4 位数字；请勿输入完整卡号。")
        if not holder_raw.isdigit():
            raise ValueError("请选择持卡人。")
        statement_day_value = None
        due_day_value = None
        if statement_day:
            if not statement_day.isdigit() or not 1 <= int(statement_day) <= _STATEMENT_DAY_MAX:
                raise ValueError("账单日必须是 1-31 的数字。")
            statement_day_value = int(statement_day)
        if due_day:
            if not due_day.isdigit() or not 1 <= int(due_day) <= _STATEMENT_DAY_MAX:
                raise ValueError("还款日必须是 1-31 的数字。")
            due_day_value = int(due_day)
        return {
            "nickname": nickname,
            "issuer": issuer,
            "last4": last4,
            "holder_user_id": int(holder_raw),
            "statement_day": statement_day_value,
            "due_day": due_day_value,
            "notes": notes,
        }

    @login_required
    def create_corporate_card():
        if normalized_role() not in {"admin", "manager", "finance"}:
            abort(403)
        try:
            values = _parse_card_form()
            holder = db().execute(
                "select id from users where id = ?", (values["holder_user_id"],)
            ).fetchone()
            if not holder:
                raise ValueError("持卡人不存在。")
            conflict = db().execute(
                "select id from corporate_cards where lower(issuer) = lower(?) and last4 = ?",
                (values["issuer"], values["last4"]),
            ).fetchone()
            if conflict:
                raise ValueError("已存在同发卡行同末四位的公司卡，请核对后重试。")
            cursor = db().execute(
                """
                insert into corporate_cards
                (nickname, issuer, last4, holder_user_id, statement_day, due_day,
                 is_active, notes, created_by, created_at, updated_at)
                values (?, ?, ?, ?, ?, ?, true, ?, ?, ?, ?)
                """,
                (
                    values["nickname"], values["issuer"], values["last4"],
                    values["holder_user_id"], values["statement_day"], values["due_day"],
                    values["notes"], g.user["id"], now(), now(),
                ),
            )
            card_id = cursor.lastrowid
            log_action("create", "corporate_card", card_id, values["nickname"],
                       f"持卡人：{values['holder_user_id']}；发卡行：{values['issuer'] or '未填'}")
            db().commit()
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect(url_for("corporate_cards"))
        flash("公司卡已建档。", "success")
        return redirect(url_for("corporate_cards"))

    def _require_card(card_id):
        card = db().execute(
            "select * from corporate_cards where id = ?", (card_id,)
        ).fetchone()
        if not card:
            abort(404)
        return card

    @login_required
    def update_corporate_card(card_id):
        if normalized_role() not in {"admin", "manager", "finance"}:
            abort(403)
        card = _require_card(card_id)
        try:
            values = _parse_card_form()
            conflict = db().execute(
                "select id from corporate_cards where lower(issuer) = lower(?) and last4 = ? and id <> ?",
                (values["issuer"], values["last4"], card_id),
            ).fetchone()
            if conflict:
                raise ValueError("已存在同发卡行同末四位的公司卡，请核对后重试。")
            db().execute(
                """
                update corporate_cards
                set nickname = ?, issuer = ?, last4 = ?, holder_user_id = ?,
                    statement_day = ?, due_day = ?, notes = ?, updated_at = ?
                where id = ?
                """,
                (
                    values["nickname"], values["issuer"], values["last4"],
                    values["holder_user_id"], values["statement_day"], values["due_day"],
                    values["notes"], now(), card_id,
                ),
            )
            log_action("update", "corporate_card", card_id, values["nickname"],
                       "更新公司卡档案")
            db().commit()
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect(url_for("corporate_cards"))
        flash("公司卡已更新。", "success")
        return redirect(url_for("corporate_cards"))

    @login_required
    def toggle_corporate_card(card_id):
        if normalized_role() not in {"admin", "manager", "finance"}:
            abort(403)
        card = _require_card(card_id)
        # 停用不影响已有明细行的展示（只影响新行选卡）；不做物理删除，
        # 有明细引用时外键也会拒绝删除（决策见 §3.1 权限表）。
        target = request.form.get("is_active", "")
        if target not in {"0", "1"}:
            flash("参数不合法。", "error")
            return redirect(url_for("corporate_cards"))
        is_active = target == "1"
        db().execute(
            "update corporate_cards set is_active = ?, updated_at = ? where id = ?",
            (is_active, now(), card_id),
        )
        log_action("update", "corporate_card", card_id, card["nickname"],
                   "启用公司卡" if is_active else "停用公司卡")
        db().commit()
        flash("公司卡已启用。" if is_active else "公司卡已停用。", "success")
        return redirect(url_for("corporate_cards"))

    app.add_url_rule('/finance/corporate-cards', endpoint='corporate_cards', view_func=corporate_cards, methods=['GET'])
    app.add_url_rule('/finance/corporate-cards/new', endpoint='create_corporate_card', view_func=create_corporate_card, methods=['POST'])
    app.add_url_rule('/finance/corporate-cards/<int:card_id>/edit', endpoint='update_corporate_card', view_func=update_corporate_card, methods=['POST'])
    app.add_url_rule('/finance/corporate-cards/<int:card_id>/active', endpoint='toggle_corporate_card', view_func=toggle_corporate_card, methods=['POST'])
    return {
        'corporate_cards': corporate_cards,
        'create_corporate_card': create_corporate_card,
        'update_corporate_card': update_corporate_card,
        'toggle_corporate_card': toggle_corporate_card,
    }
