"""Expense funding-source domain rules (pure functions, no Flask / no DB).

资金来源口径（决策 D1–D14，见 docs/app-architecture.md）：
- ``employee`` 员工垫付：审核通过后生成员工付款单（只含这些行）。
- ``company_card`` 公司信用卡：不生成员工付款单，计入工单成本并打卡标记。
- ``company_direct`` 公司直付：不生成员工付款单，只做成本归集 + 凭证。

所有金额计算只看明细行，不看表头默认值（决策 D2）。
"""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


FUNDING_EMPLOYEE = "employee"
FUNDING_COMPANY_CARD = "company_card"
FUNDING_COMPANY_DIRECT = "company_direct"
FUNDING_SOURCES = (FUNDING_EMPLOYEE, FUNDING_COMPANY_CARD, FUNDING_COMPANY_DIRECT)
FUNDING_LABELS = {
    FUNDING_EMPLOYEE: "员工垫付",
    FUNDING_COMPANY_CARD: "公司信用卡",
    FUNDING_COMPANY_DIRECT: "公司直付",
}
PAYOUT_NOT_REQUIRED = "not_required"  # 展示标签：无需付款（公司已付）

# 税务凭证规则：住宿任意金额都要凭证；其他费用单行 ≥ $75 必须有凭证。
# 仅用于提示/告警，绝不传给 payroll.tax.classify_expense_item（决策 D12）。
RECEIPT_REQUIRED_THRESHOLD = Decimal("75.00")

_CENTS = Decimal("0.01")


def _money(value):
    """float/str → Decimal 两位小数；解析失败按 0 处理（金额合法性由表单层把关）。"""
    try:
        return Decimal(str(value)).quantize(_CENTS, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0.00")


def normalize_funding(value, default=FUNDING_EMPLOYEE):
    """空值 → default；未知值 → ValueError（不静默回退，避免漏掉篡改）。"""
    if value is None:
        return default
    text = str(value).strip()
    if not text:
        return default
    if text not in FUNDING_SOURCES:
        raise ValueError("付款方式不合法，请重新选择。")
    return text


def _field(item, name):
    """兼容 dict 与 psycopg Row（Row 不支持 .get）。"""
    if item is None:
        return None
    try:
        return item.get(name)
    except AttributeError:
        return item[name]


def split_amounts(items):
    """items: [{amount, funding_source}] → Decimal 分项。

    返回 {"employee", "company_card", "company_direct", "company", "total"}，
    每行先按 0.01 精度量化再相加；funding_source 为空按 employee。
    """
    split = {
        FUNDING_EMPLOYEE: Decimal("0.00"),
        FUNDING_COMPANY_CARD: Decimal("0.00"),
        FUNDING_COMPANY_DIRECT: Decimal("0.00"),
    }
    for item in items:
        source = str(_field(item, "funding_source") or FUNDING_EMPLOYEE).strip()
        if source not in FUNDING_SOURCES:
            source = FUNDING_EMPLOYEE
        split[source] += _money(_field(item, "amount") or 0)
    split["company"] = split[FUNDING_COMPANY_CARD] + split[FUNDING_COMPANY_DIRECT]
    split["total"] = split["company"] + split[FUNDING_EMPLOYEE]
    return split


def validate_line(*, funding_source, corporate_card, external_payee,
                  fuel_vehicle_type, beneficiary_id, actor_role,
                  actor_can_override_holder):
    """行级资金来源校验（违反抛 ValueError，文案中文）。

    corporate_card: 已查出的卡行（含 is_active / holder_user_id）或 None。
    actor_can_override_holder: admin/manager/finance 代提交时可跳过持有人检查（决策 D6）。
    """
    source = normalize_funding(funding_source)
    payee = (external_payee or "").strip()
    if fuel_vehicle_type == "personal" and source != FUNDING_EMPLOYEE:
        raise ValueError("个人车油费只能由员工垫付，不能用公司卡或公司直付。")
    if source == FUNDING_EMPLOYEE:
        if corporate_card is not None:
            raise ValueError("员工垫付的明细行不能关联公司卡。")
        if payee:
            raise ValueError("员工垫付的明细行不能填写付款对象。")
        return
    if source == FUNDING_COMPANY_CARD:
        if corporate_card is None:
            raise ValueError("公司信用卡支付的明细行必须选择一张公司卡。")
        if not corporate_card["is_active"]:
            raise ValueError("所选公司卡已停用，请重新选择。")
        if (
            not actor_can_override_holder
            and corporate_card["holder_user_id"] != beneficiary_id
        ):
            raise ValueError("公司卡持有人与报销归属员工不一致，请选择本人持有的卡。")
        return
    # company_direct
    if corporate_card is not None:
        raise ValueError("公司直付的明细行不能关联公司卡。")
    if not payee:
        raise ValueError("公司直付的明细行必须填写付款对象。")


def validate_line_source_rules(source, *, fuel_vehicle_type=None):
    """个人车油费只能员工垫付（决策 D8）；公司卡/直付行必须满足对应前置条件。

    供前端一致性提示与后端前置校验共用。
    """
    if fuel_vehicle_type == "personal" and source != FUNDING_EMPLOYEE:
        raise ValueError("个人车油费只能由员工垫付，不能用公司卡或公司直付。")


def receipt_required(*, is_lodging, amount, currency="USD"):
    """住宿：任意金额 > 0 都要凭证；其他：amount >= 75.00。

    非美元币种按名义金额比较（UI 另行提示"非美元，请人工判断"）。
    """
    value = _money(amount)
    if value <= 0:
        return False
    if is_lodging:
        return True
    return value >= RECEIPT_REQUIRED_THRESHOLD
