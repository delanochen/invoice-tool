"""Expense approval endpoint."""
import secrets
from flask import abort, g, flash, redirect, render_template, request, url_for, jsonify, send_file


def register_expense_approval_routes(app, *,
    db,
    ensure_expense_payment_order,
    expense_beneficiary_id,
    latest_customer_reimbursement,
    log_action,
    login_required,
    money,
    notify_expense_participants,
    notify_role,
    now,
    require_expense,
    update_customer_reimbursement_totals,
):
    @login_required
    def approve_expense(expense_id):
        expense, order = require_expense(expense_id)
        if expense["status"] != "submitted":
            flash("只有待经理审核的报销可以通过。", "error")
            return redirect(url_for("expense_detail", expense_id=expense_id))
        db().execute(
            """
            update expenses
            set status = 'approved', return_reason = null, reviewed_by = ?, reviewed_at = ?,
                payout_status = 'pending', reimbursed_by = null, reimbursed_at = null, updated_at = ?
            where id = ?
            """,
            (g.user["id"], now(), now(), expense_id),
        )
        reimbursement = latest_customer_reimbursement(order["id"]) if order is not None else None
        if reimbursement and reimbursement["status"] in {"draft", "returned"}:
            update_customer_reimbursement_totals(reimbursement["id"])
        workspace_label = f"工单 {order['order_number']}" if order is not None else "非工单费用"
        message_link = url_for("expense_detail", expense_id=expense_id)
        message_body = (
            f"{g.user['name']}已审核通过报销 {expense['expense_number']}，"
            f"{workspace_label}，金额 {money(expense['amount'], expense['currency'])}。"
        )
        notify_expense_participants(expense, "报销已审核通过", message_body, message_link)
        notify_role(
            ["admin"],
            "报销已审核通过",
            message_body,
            message_link,
            exclude_user_ids={expense["created_by"], expense_beneficiary_id(expense), g.user["id"]},
        )
        log_action("approve", "expense", expense_id, expense["expense_number"], f"{workspace_label}")
        # Approval now creates the accounts-payable document while preserving the
        # expense's existing review and profitability semantics.
        # Phase 3A：组件快照硬校验失败（明细合计 != gross 等）时整体回滚，
        # 报销单保持 submitted，不让没有快照的 ER 落库。
        try:
            payment_id = ensure_expense_payment_order(expense_id)
        except ValueError as error:
            db().rollback()
            flash(f"报销已通过，但员工付款单生成失败，已整体回滚：{error}", "error")
            return redirect(url_for("expense_detail", expense_id=expense_id))
        except Exception as error:
            # 生成付款单失败（如依赖注入缺键、数据库约束等）时同样整体回滚，
            # 保持报销单为 submitted，不让没有付款单的 approved 落库。
            app.logger.exception("生成报销 %s 的员工付款单失败", expense_id)
            db().rollback()
            flash("报销已通过，但员工付款单生成失败，已整体回滚，请联系管理员查看日志。", "error")
            return redirect(url_for("expense_detail", expense_id=expense_id))
        db().commit()
        # 0.1.627：按资金来源分流给出不同文案（ensure_expense_payment_order
        # 已在同一事务里写入 employee_amount / company_amount / payout_status）。
        updated = db().execute(
            "select payout_status, coalesce(employee_amount, amount) as employee_amount,"
            " coalesce(company_amount, 0) as company_amount from expenses where id = ?",
            (expense_id,),
        ).fetchone()
        if payment_id:
            if updated and updated["company_amount"] > 0:
                flash(
                    "报销已审核通过，员工付款单已生成"
                    f"（仅含员工垫付部分 {money(updated['employee_amount'], expense['currency'])}；"
                    f"公司已付部分 {money(updated['company_amount'], expense['currency'])} 不在付款单内）。",
                    "success",
                )
            else:
                flash("报销已审核通过，员工付款单已自动生成。", "success")
        elif updated and updated["payout_status"] == "not_required":
            flash("报销已审核通过：全部由公司支付，无需生成员工付款单。", "success")
        else:
            flash("报销已审核通过。", "success")
        return redirect(url_for("expense_detail", expense_id=expense_id))


    app.add_url_rule('/expenses/<int:expense_id>/approve', endpoint='approve_expense', view_func=approve_expense, methods=['POST'])
    return {'approve_expense': approve_expense}
