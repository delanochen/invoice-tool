"""Legacy-compatible dashboard_metrics helpers; explicit runtime dependencies."""

from invoice_tool.invoices.order_links import current_invoice_clause


def get_metrics(*, client_filter_clause, db, has_action_permission, invoice_totals, is_external_user):
    access_clause, access_params = client_filter_clause("invoices")
    current = current_invoice_clause(db())
    rows = db().execute(
        f"select id, currency, paid_at, payment_amount from invoices where {current} and {access_clause}",
        access_params,
    ).fetchall()
    completed = paid = unpaid = invoice_count = 0
    for row in rows:
        total = invoice_totals(row["id"])["total"]
        invoice_count += 1
        completed += total
        if row["paid_at"]:
            paid += float(row["payment_amount"] or total)
        else:
            unpaid += total
    expense_rows = db().execute(
        """
        select status, amount
        from expenses
        where status in ('approved', 'submitted', 'returned')
        """
    ).fetchall()
    pending_reimbursement = db().execute(
        """
        select coalesce(sum(coalesce(employee_amount, amount)), 0) as total
        from expenses
        where status = 'approved' and payout_status = 'pending'
        """
    ).fetchone()["total"]
    reimbursed_expenses = db().execute(
        """
        select coalesce(sum(coalesce(employee_amount, amount)), 0) as total
        from expenses
        where status = 'approved' and payout_status = 'paid'
        """
    ).fetchone()["total"]
    # 公司卡待还估算：本月已审核的公司卡行合计（Phase 2 起改用卡账单口径）。
    company_card_month = db().execute(
        """
        select coalesce(sum(expense_items.amount), 0) as total
        from expense_items
        join expenses on expenses.id = expense_items.expense_id
        where expenses.status = 'approved'
          and coalesce(expense_items.funding_source, 'employee') = 'company_card'
          and substr(expenses.expense_date, 1, 7) = to_char(CURRENT_DATE, 'YYYY-MM')
        """
    ).fetchone()["total"]
    pending_expenses = sum(float(row["amount"] or 0) for row in expense_rows if row["status"] != "approved")
    unpaid_payroll = 0
    if has_action_permission("payroll_report", "view"):
        unpaid_payroll = db().execute(
            """
            select coalesce(sum(net_amount), 0) as total
            from employee_payment_orders
            where payment_type = 'salary'
              and status in ('pending_review', 'approved', 'pending_payment', 'payment_failed')
            """
        ).fetchone()["total"]
    if is_external_user():
        pending_reimbursement = 0
        reimbursed_expenses = 0
        pending_expenses = 0
    return {
        "invoice_count": invoice_count,
        "completed": completed,
        "paid": paid,
        "unpaid": unpaid,
        "total": completed,
        "pending_reimbursement": float(pending_reimbursement or 0),
        "reimbursed_expenses": float(reimbursed_expenses or 0),
        "pending_expenses": pending_expenses,
        "company_card_month": float(company_card_month or 0),
        "unpaid_payroll": float(unpaid_payroll or 0),
    }
