"""Financial statements derived only from posted accounting entries."""

from decimal import Decimal

from .chart import statement_section


ZERO = Decimal("0")


def _signed(row):
    """Section amount. Contra accounts reduce the section they belong to."""
    amount = row["balance"]
    return -amount if row.get("is_contra") else amount


def _with_activity(rows):
    return [row for row in rows if row["debit"] != 0 or row["credit"] != 0]


class FinancialReportService:
    def __init__(self, connection):
        self.connection = connection

    def account_balances(self, *, date_from=None, date_to=None):
        conditions = ["v.status in ('posted','reversed')"]
        params = []
        if date_from:
            conditions.append("v.accounting_date>=?")
            params.append(str(date_from))
        if date_to:
            conditions.append("v.accounting_date<=?")
            params.append(str(date_to))
        rows = self.connection.execute(
            "select a.id,a.account_code,a.account_name,a.account_type,a.normal_balance,"
            "a.is_contra,"
            "coalesce(sum(case when v.id is not null then e.debit else 0 end),0) debit,"
            "coalesce(sum(case when v.id is not null then e.credit else 0 end),0) credit "
            "from accounts a left join voucher_entries e on e.account_id=a.id "
            "left join vouchers v on v.id=e.voucher_id and " + " and ".join(conditions) +
            " where a.is_active=true group by a.id order by a.account_code", params,
        ).fetchall()
        result = []
        for row in rows:
            debit = Decimal(str(row["debit"]))
            credit = Decimal(str(row["credit"]))
            normal_balance = debit - credit if row["normal_balance"] == "debit" else credit - debit
            item = {
                "id": row["id"], "account_code": row["account_code"],
                "account_name": row["account_name"], "account_type": row["account_type"],
                "normal_balance": row["normal_balance"], "debit": debit,
                "credit": credit, "balance": normal_balance,
                "is_contra": bool(row["is_contra"]),
                "section": statement_section(row["account_code"], row["account_type"]),
            }
            item["signed_balance"] = _signed(item)
            result.append(item)
        return result

    def income_statement(self, *, date_from=None, date_to=None):
        balances = self.account_balances(date_from=date_from, date_to=date_to)
        revenues = _with_activity([
            row for row in balances if row["section"] == "revenue"
        ])
        direct_costs = _with_activity([
            row for row in balances if row["section"] == "cogs"
        ])
        operating_expenses = _with_activity([
            row for row in balances if row["section"] == "operating"
        ])
        # Totals use every active account, including zero rows, so a filtered
        # display cannot drop a balance.
        revenue_total = sum(
            (_signed(row) for row in balances if row["section"] == "revenue"), ZERO
        )
        direct_cost_total = sum(
            (_signed(row) for row in balances if row["section"] == "cogs"), ZERO
        )
        operating_total = sum(
            (_signed(row) for row in balances if row["section"] == "operating"), ZERO
        )
        expense_total = direct_cost_total + operating_total
        gross_profit = revenue_total - direct_cost_total
        net_income = gross_profit - operating_total
        return {
            "revenues": revenues,
            "direct_costs": direct_costs,
            "operating_expenses": operating_expenses,
            # Kept so existing callers that read a single expense list still work.
            "expenses": direct_costs + operating_expenses,
            "revenue_total": revenue_total,
            "direct_cost_total": direct_cost_total,
            "gross_profit": gross_profit,
            "operating_total": operating_total,
            "expense_total": expense_total,
            "net_income": net_income,
        }

    def balance_sheet(self, *, as_of=None):
        balances = self.account_balances(date_to=as_of)
        assets = _with_activity([row for row in balances if row["section"] == "asset"])
        liabilities = _with_activity([
            row for row in balances if row["section"] == "liability"
        ])
        equity = _with_activity([row for row in balances if row["section"] == "equity"])
        current_earnings = (
            sum((_signed(row) for row in balances if row["section"] == "revenue"), ZERO)
            - sum((_signed(row) for row in balances if row["section"] in {"cogs", "operating"}), ZERO)
        )
        asset_total = sum((_signed(row) for row in balances if row["section"] == "asset"), ZERO)
        liability_total = sum(
            (_signed(row) for row in balances if row["section"] == "liability"), ZERO
        )
        equity_account_total = sum(
            (_signed(row) for row in balances if row["section"] == "equity"), ZERO
        )
        equity_total = equity_account_total + current_earnings
        right_total = liability_total + equity_total
        return {
            "assets": assets,
            "liabilities": liabilities,
            "equity": equity,
            "asset_total": asset_total,
            "liability_total": liability_total,
            "equity_account_total": equity_account_total,
            "current_earnings": current_earnings,
            "equity_total": equity_total,
            "right_total": right_total,
            "difference": asset_total - right_total,
            "balanced": asset_total == right_total,
        }
