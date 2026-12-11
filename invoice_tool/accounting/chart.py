"""US GAAP chart of accounts for a single-member construction LLC.

The original ten account codes stay exactly as they were seeded. New accounts
are inserted only when the code is absent, so a later deploy never renames or
reclassifies a live account.
"""

from dataclasses import dataclass


ORIGINAL_ACCOUNT_CODES = (
    "1000", "1100", "1200", "2000", "2100",
    "2200", "3000", "4000", "5000", "5100",
)

# Legacy catch-all expense and bank fees stay in operating expenses.
# They are not job costs; folding them into COGS would misstate gross margin.
LEGACY_OPERATING_EXPENSE_CODES = frozenset({"5000", "5100"})

ACCOUNT_TYPES = ("asset", "liability", "equity", "revenue", "expense")
NORMAL_BALANCES = ("debit", "credit")

TYPE_LABELS = {
    "asset": "资产",
    "liability": "负债",
    "equity": "权益",
    "revenue": "收入",
    "expense": "费用",
}

SECTION_LABELS = {
    "asset": "资产",
    "liability": "负债",
    "equity": "权益",
    "revenue": "收入",
    "cogs": "直接成本",
    "operating": "营业费用",
}

_NATURAL_BALANCE = {
    "asset": "debit",
    "expense": "debit",
    "liability": "credit",
    "equity": "credit",
    "revenue": "credit",
}


@dataclass(frozen=True)
class StandardAccount:
    code: str
    name: str
    account_type: str
    normal_balance: str
    is_contra: bool


# Bilingual names follow the existing Chinese UI, with the English GAAP title first.
STANDARD_ACCOUNTS = (
    StandardAccount("1010", "Chase Business Checking（大通商业银行支票 0519）", "asset", "debit", False),
    StandardAccount("1020", "Chase Business Savings（大通商业银行储蓄 6057）", "asset", "debit", False),
    StandardAccount("1150", "Costs in Excess of Billings（未开票工程成本）", "asset", "debit", False),
    StandardAccount("1300", "Prepaid Expenses & Deposits（预付费用与押金）", "asset", "debit", False),
    StandardAccount("1500", "Tools, Equipment & Vehicles（工具、设备与车辆）", "asset", "debit", False),
    StandardAccount("1590", "Accumulated Depreciation（累计折旧）", "asset", "credit", True),
    StandardAccount("2010", "Accounts Payable（应付账款·供应商与分包商）", "liability", "credit", False),
    StandardAccount("2020", "Credit Card Payable（信用卡应付款）", "liability", "credit", False),
    StandardAccount("2050", "Payroll Tax & Withholding Liabilities（工资税与代扣负债）", "liability", "credit", False),
    StandardAccount("2250", "Billings in Excess of Costs（超额开票）", "liability", "credit", False),
    StandardAccount("2500", "Notes & Loans Payable（借款与应付票据）", "liability", "credit", False),
    StandardAccount("3100", "Owner's Contribution（业主注资/垫付）", "equity", "credit", False),
    StandardAccount("3200", "Owner's Draw（业主提款）", "equity", "debit", True),
    StandardAccount("3300", "Retained Earnings（留存收益）", "equity", "credit", False),
    StandardAccount("4100", "Equipment & Material Reimbursement Revenue（设备与材料报销收入）", "revenue", "credit", False),
    StandardAccount("4900", "Interest & Other Income（利息及其他收入）", "revenue", "credit", False),
    StandardAccount("5010", "Direct Subcontractor Labor（1099 分包人工）", "expense", "debit", False),
    StandardAccount("5020", "Direct W-2 Field Labor（一线员工工资）", "expense", "debit", False),
    StandardAccount("5030", "Direct Job Materials & Supplies（项目材料耗材）", "expense", "debit", False),
    StandardAccount("5040", "Equipment Rental & Jobsite Costs（设备租赁与现场费用）", "expense", "debit", False),
    StandardAccount("5050", "Jobsite Travel, Lodging & Per Diem（项目差旅住宿）", "expense", "debit", False),
    StandardAccount("6010", "Admin Salaries & Wages（管理人员工资）", "expense", "debit", False),
    StandardAccount("6020", "Payroll Taxes & Benefits（工资税与员工福利）", "expense", "debit", False),
    StandardAccount("6100", "Professional Fees（律师、会计师与设立费）", "expense", "debit", False),
    StandardAccount("6200", "Business Insurance & Bonding（商业保险与保函）", "expense", "debit", False),
    StandardAccount("6300", "Software, Cloud & Subscriptions（软件、云服务与订阅）", "expense", "debit", False),
    StandardAccount("6400", "Licenses, Permits & Regulatory Fees（执照、许可与规费）", "expense", "debit", False),
    StandardAccount("6500", "Office, Rent & Utilities（办公、租金与公用事业）", "expense", "debit", False),
    StandardAccount("6600", "Telephone & Internet（电话与网络）", "expense", "debit", False),
    StandardAccount("6700", "Vehicle Fuel, Repairs & Maintenance（车辆油费、维修与保养）", "expense", "debit", False),
    StandardAccount("6800", "Training & Certifications（培训与资质认证）", "expense", "debit", False),
    StandardAccount("6900", "Meals, Postage & Misc Operating Expense（餐费、邮寄与杂项营业费用）", "expense", "debit", False),
    StandardAccount("6950", "Depreciation Expense（折旧费用）", "expense", "debit", False),
)


class ChartAccountError(ValueError):
    """A chart-of-accounts edit the user can correct."""


def expected_normal_balance(account_type, is_contra):
    natural = _NATURAL_BALANCE.get(account_type)
    if natural is None:
        raise ChartAccountError("科目类别无效。")
    if is_contra:
        return "credit" if natural == "debit" else "debit"
    return natural


def statement_section(account_code, account_type):
    """Map an account onto a financial-statement section."""
    code = str(account_code or "")
    if account_type == "revenue":
        return "revenue"
    if account_type == "expense":
        if code.startswith("5") and code not in LEGACY_OPERATING_EXPENSE_CODES:
            return "cogs"
        return "operating"
    if account_type in {"asset", "liability", "equity"}:
        return account_type
    return account_type or ""


def statement_section_label(account_code, account_type):
    return SECTION_LABELS.get(statement_section(account_code, account_type), account_type or "")


def ensure_standard_accounts(connection):
    """Insert any missing standard accounts. Existing codes are left untouched."""
    existing = {
        row["account_code"]
        for row in connection.execute("select account_code from accounts").fetchall()
    }
    missing = [account for account in STANDARD_ACCOUNTS if account.code not in existing]
    for account in missing:
        connection.execute(
            "insert into accounts(account_code,account_name,account_type,normal_balance,"
            "is_system,is_contra) values(?,?,?,?,true,?) "
            "on conflict(account_code) do nothing",
            (account.code, account.name, account.account_type,
             account.normal_balance, account.is_contra),
        )
    return len(missing)


def _clean_code(value):
    code = str(value or "").strip()
    if len(code) != 4 or not code.isdigit():
        raise ChartAccountError("科目代码必须是 4 位数字。")
    return code


def _clean_name(value):
    name = str(value or "").strip()
    if not name:
        raise ChartAccountError("科目名称不能为空。")
    if len(name) > 160:
        raise ChartAccountError("科目名称不能超过 160 个字符。")
    return name


def _clean_type(value):
    account_type = str(value or "").strip()
    if account_type not in ACCOUNT_TYPES:
        raise ChartAccountError("科目类别无效。")
    return account_type


def _flag(value):
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "on", "yes"}


def _validate_sides(account_type, normal_balance, is_contra):
    normal_balance = str(normal_balance or "").strip()
    if normal_balance not in NORMAL_BALANCES:
        raise ChartAccountError("正常余额必须是借方或贷方。")
    expected = expected_normal_balance(account_type, is_contra)
    if normal_balance != expected:
        side = "贷方" if expected == "credit" else "借方"
        kind = "备抵科目" if is_contra else TYPE_LABELS.get(account_type, account_type)
        raise ChartAccountError(f"{kind}的正常余额应为{side}。")
    return normal_balance


def _has_history(connection, account_id):
    posted = connection.execute(
        "select 1 from voucher_entries where account_id=? limit 1", (account_id,)
    ).fetchone()
    if posted:
        return True
    opening = connection.execute(
        "select 1 from accounting_opening_lines where account_id=? limit 1",
        (account_id,),
    ).fetchone()
    return opening is not None


def list_accounts(connection):
    rows = connection.execute(
        "select id,account_code,account_name,account_type,normal_balance,"
        "is_system,is_active,is_contra,"
        "(exists(select 1 from voucher_entries e where e.account_id=accounts.id) "
        "or exists(select 1 from accounting_opening_lines l where l.account_id=accounts.id)) "
        "as has_history from accounts order by account_code"
    ).fetchall()
    result = []
    for row in rows:
        protected = row["account_code"] in ORIGINAL_ACCOUNT_CODES
        is_system = bool(row["is_system"])
        has_history = bool(row["has_history"])
        result.append({
            "id": row["id"],
            "account_code": row["account_code"],
            "account_name": row["account_name"],
            "account_type": row["account_type"],
            "normal_balance": row["normal_balance"],
            "is_system": is_system,
            "is_active": bool(row["is_active"]),
            "is_contra": bool(row["is_contra"]),
            "protected": protected,
            "has_history": has_history,
            "structure_locked": protected or is_system or has_history,
            "active_locked": protected,
            "type_label": TYPE_LABELS.get(row["account_type"], row["account_type"]),
            "section_label": statement_section_label(row["account_code"], row["account_type"]),
        })
    return result


def create_account(connection, *, code, name, account_type, normal_balance,
                   is_contra=False, is_active=True):
    code = _clean_code(code)
    if code in ORIGINAL_ACCOUNT_CODES:
        raise ChartAccountError("该科目代码是系统科目，不能重复创建。")
    name = _clean_name(name)
    account_type = _clean_type(account_type)
    is_contra = _flag(is_contra)
    normal_balance = _validate_sides(account_type, normal_balance, is_contra)
    taken = connection.execute(
        "select id from accounts where account_code=?", (code,)
    ).fetchone()
    if taken:
        raise ChartAccountError("科目代码已存在。")
    cursor = connection.execute(
        "insert into accounts(account_code,account_name,account_type,normal_balance,"
        "is_system,is_active,is_contra) values(?,?,?,?,false,?,?)",
        (code, name, account_type, normal_balance, _flag(is_active), is_contra),
    )
    return int(cursor.lastrowid)


def update_account(connection, account_id, *, code, name, account_type,
                    normal_balance, is_contra=False, is_active=True):
    row = connection.execute(
        "select * from accounts where id=?", (account_id,)
    ).fetchone()
    if not row:
        raise ChartAccountError("科目不存在。")
    name = _clean_name(name)
    protected = row["account_code"] in ORIGINAL_ACCOUNT_CODES
    is_system = bool(row["is_system"])
    if protected:
        connection.execute(
            "update accounts set account_name=? where id=?", (name, account_id)
        )
        return
    is_active = _flag(is_active)
    if is_system or _has_history(connection, account_id):
        connection.execute(
            "update accounts set account_name=?,is_active=? where id=?",
            (name, is_active, account_id),
        )
        return
    code = _clean_code(code)
    if code in ORIGINAL_ACCOUNT_CODES:
        raise ChartAccountError("不能把自定义科目改成系统科目代码。")
    account_type = _clean_type(account_type)
    is_contra = _flag(is_contra)
    normal_balance = _validate_sides(account_type, normal_balance, is_contra)
    taken = connection.execute(
        "select id from accounts where account_code=? and id<>?", (code, account_id)
    ).fetchone()
    if taken:
        raise ChartAccountError("科目代码已存在。")
    connection.execute(
        "update accounts set account_code=?,account_name=?,account_type=?,"
        "normal_balance=?,is_contra=?,is_active=? where id=?",
        (code, name, account_type, normal_balance, is_contra, is_active, account_id),
    )
