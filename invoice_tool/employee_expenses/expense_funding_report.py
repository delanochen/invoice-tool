"""Expense funding-source report (read-only; admin/finance/manager).

只读 expense_items / expenses，不碰 employee_payment_orders（避免与工资口径
混淆）。工单成本合计 = 员工垫付 + 公司卡 + 公司直付；利润报表（profitability）
已含全部费用，本报表不再重复扣减。
"""
import csv
import io
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from datetime import date, timedelta

from flask import Response, abort, flash, g, redirect, render_template, request, url_for

from invoice_tool.employee_expenses import funding

RECEIPT_OVERDUE_DAYS = 60


def _money(value):
    try:
        return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


def register_expense_funding_report_routes(app, *, db, is_internal_user,
                                           is_lodging_project_name, login_required,
                                           log_action, now):
    def _report_rows():
        rows = db().execute(
            """
            select expenses.id as expense_id, expenses.expense_number, expenses.status,
                   expenses.expense_date,
                   expenses.reviewed_at, expenses.currency,
                   coalesce(expense_items.funding_source, 'employee') as funding_source,
                   expense_items.amount, expense_items.line_key,
                   coalesce(projects.name, expense_items.project) as category_name,
                   expense_items.external_payee, expense_items.corporate_card_id,
                   cards.nickname as card_nickname, cards.last4 as card_last4,
                   beneficiaries.name as beneficiary_name,
                   service_orders.order_number,
                   (attachments.id is not null) as has_receipt
            from expenses
            join expense_items on expense_items.expense_id = expenses.id
            left join service_orders on service_orders.id = expenses.service_order_id
            left join users as beneficiaries on beneficiaries.id = coalesce(expenses.beneficiary_id, expenses.created_by)
            left join projects on projects.id = expense_items.project_id
            left join corporate_cards as cards on cards.id = expense_items.corporate_card_id
            left join expense_attachments as attachments
              on attachments.expense_id = expenses.id
             and attachments.expense_item_key = expense_items.line_key
            where expenses.status = 'approved'
            order by expenses.expense_date desc, expenses.id desc, expense_items.sort_order
            """
        ).fetchall()
        return rows

    def _summarize(rows):
        totals = {
            "cost_total": Decimal("0"),
            "employee_payable": Decimal("0"),
            "company_card": Decimal("0"),
            "company_direct": Decimal("0"),
            "receipt_missing_count": 0,
            "receipt_missing_amount": Decimal("0"),
        }
        enriched = []
        for row in rows:
            amount = _money(row["amount"])
            receipt_missing = not row["has_receipt"] and funding.receipt_required(
                is_lodging=is_lodging_project_name(row["category_name"]),
                amount=amount,
            )
            item = dict(row)
            item["amount_decimal"] = amount
            item["receipt_missing"] = receipt_missing
            item["receipt_overdue"] = False
            if receipt_missing and row["funding_source"] != "employee" and row["reviewed_at"]:
                try:
                    reviewed = date.fromisoformat(str(row["reviewed_at"])[:10])
                    if date.today() - reviewed > timedelta(days=RECEIPT_OVERDUE_DAYS):
                        item["receipt_overdue"] = True
                except ValueError:
                    pass
            totals["cost_total"] += amount
            if row["funding_source"] == "employee":
                totals["employee_payable"] += amount
            elif row["funding_source"] == "company_card":
                totals["company_card"] += amount
            else:
                totals["company_direct"] += amount
            if receipt_missing:
                totals["receipt_missing_count"] += 1
                totals["receipt_missing_amount"] += amount
            enriched.append(item)
        return enriched, totals

    @login_required
    def expense_funding_report():
        if not is_internal_user():
            abort(403)
        month = request.args.get("month", "").strip()
        beneficiary_name = request.args.get("beneficiary_name", "").strip()
        funding_source = request.args.get("funding_source", "").strip()
        rows = _report_rows()
        if month:
            rows = [row for row in rows if str(row["expense_date"] or "")[:7] == month]
        if beneficiary_name:
            rows = [row for row in rows if row["beneficiary_name"] == beneficiary_name]
        if funding_source in funding.FUNDING_SOURCES:
            rows = [row for row in rows if row["funding_source"] == funding_source]
        items, totals = _summarize(rows)
        overdue_items = [item for item in items if item["receipt_overdue"]]
        months = sorted({str(row["expense_date"] or "")[:7] for row in rows} - {""}, reverse=True)
        names = sorted({row["beneficiary_name"] for row in rows if row["beneficiary_name"]})
        return render_template(
            "expense_funding_report.html",
            items=items,
            totals=totals,
            months=months,
            beneficiary_names=names,
            month=month,
            beneficiary_name=beneficiary_name,
            funding_source=funding_source,
            funding_labels=funding.FUNDING_LABELS,
            overdue_items=overdue_items,
            overdue_days=RECEIPT_OVERDUE_DAYS,
        )

    @login_required
    def expense_funding_report_csv():
        if not is_internal_user():
            abort(403)
        month = request.args.get("month", "").strip()
        beneficiary_name = request.args.get("beneficiary_name", "").strip()
        funding_source = request.args.get("funding_source", "").strip()
        rows = _report_rows()
        if month:
            rows = [row for row in rows if str(row["expense_date"] or "")[:7] == month]
        if beneficiary_name:
            rows = [row for row in rows if row["beneficiary_name"] == beneficiary_name]
        if funding_source in funding.FUNDING_SOURCES:
            rows = [row for row in rows if row["funding_source"] == funding_source]
        items, totals = _summarize(rows)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow(["费用月份", "费用日期", "报销单号", "工单", "归属员工", "费用类别",
                         "付款方式", "公司卡", "付款对象", "金额", "缺凭证", "凭证逾期"])
        for item in items:
            writer.writerow([
                str(item["expense_date"] or "")[:7],
                item["expense_date"],
                item["expense_number"],
                item["order_number"],
                item["beneficiary_name"],
                item["category_name"],
                funding.FUNDING_LABELS.get(item["funding_source"], item["funding_source"]),
                f"{item['card_nickname']} ••{item['card_last4']}" if item["card_nickname"] else "",
                item["external_payee"] or "",
                f"{item['amount_decimal']:.2f}",
                "是" if item["receipt_missing"] else "",
                "是" if item["receipt_overdue"] else "",
            ])
        writer.writerow([])
        writer.writerow(["工单成本合计", f"{totals['cost_total']:.2f}"])
        writer.writerow(["员工垫付", f"{totals['employee_payable']:.2f}"])
        writer.writerow(["公司信用卡", f"{totals['company_card']:.2f}"])
        writer.writerow(["公司直付", f"{totals['company_direct']:.2f}"])
        filename = "expense-funding-report.csv"
        log_action("export", "expense_funding_report", 0, filename,
                   f"月份：{month or '全部'}；员工：{beneficiary_name or '全部'}")
        db().commit()
        response = Response(buffer.getvalue(), mimetype="text/csv; charset=utf-8")
        response.headers["Content-Disposition"] = f"attachment; filename={filename}"
        # 带 BOM 让 Excel 正确识别 UTF-8 中文。
        return Response(
            b"\xef\xbb\xbf" + response.get_data(),
            mimetype="text/csv; charset=utf-8",
            headers={"Content-Disposition": f"attachment; filename={filename}"},
        )

    app.add_url_rule('/reports/expense-funding', endpoint='expense_funding_report', view_func=expense_funding_report, methods=['GET'])
    app.add_url_rule('/reports/expense-funding.csv', endpoint='expense_funding_report_csv', view_func=expense_funding_report_csv, methods=['GET'])
    return {'expense_funding_report': expense_funding_report, 'expense_funding_report_csv': expense_funding_report_csv}
