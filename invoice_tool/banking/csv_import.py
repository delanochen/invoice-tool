"""Bank-transaction CSV readers.

Two layouts are accepted, and a file may start with Chase preamble lines
before the header:

1. Structured template (existing, still the downloadable template):
   transaction_date, posted_date, direction, amount, description,
   reference_number, external_transaction_id
   Chinese headings 交易日期 / 过账日期 / 方向 / 金额 / 说明 / 摘要 / 参考号 / 外部交易ID
   are accepted. direction is debit|credit|支出|收入|借|贷. amount is positive.

2. Chase checking / savings activity export:
   Details, Posting Date, Description, Amount, Type, Balance, Check or Slip #
   A negative Amount is money out (debit); a positive Amount is money in (credit).
   Details of DEBIT, CHECK, or DSLIP forces debit; CREDIT forces credit.
   Balance is ignored.

3. Chase credit-card activity export:
   Transaction Date, Post Date, Description, Category, Type, Amount, Memo
   The same sign rule applies: negative Amount is a charge (debit),
   positive Amount is a payment or refund (credit). Memo is appended to
   the description when it is not already contained there.
"""

import csv
import io
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


_HEADER_ALIASES = {
    "transaction_date": (
        "transaction_date", "transaction date", "交易日期", "date", "日期",
    ),
    "posted_date": (
        "posted_date", "posting date", "post date", "过账日期", "入账日期",
    ),
    "direction": ("direction", "方向", "details"),
    "amount": ("amount", "金额"),
    "description": ("description", "说明", "摘要", "desc"),
    "reference_number": (
        "reference_number", "参考号", "check or slip #", "check or slip",
    ),
    "external_transaction_id": (
        "external_transaction_id", "外部交易id", "外部交易 id",
    ),
    "memo": ("memo", "备注"),
    "type": ("type", "类型"),
}

_DEBIT_WORDS = {"debit", "debits", "支出", "借", "dr", "check", "dslip"}
_CREDIT_WORDS = {"credit", "credits", "收入", "贷", "cr"}
_DATE_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y")


def _norm(value):
    return re.sub(r"\s+", " ", str(value or "").strip().lower())


def _index_row(row):
    indexed = {}
    for key, value in row.items():
        if key is None:
            continue
        indexed.setdefault(_norm(key), value)
    return indexed


def _pick(indexed, *aliases):
    for alias in aliases:
        value = indexed.get(_norm(alias))
        if value is not None and str(value).strip() != "":
            return str(value).strip()
    return ""


def _parse_date(value, field):
    text = str(value or "").strip()
    if not text:
        return ""
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"{field}无法识别：{text}。请使用 YYYY-MM-DD 或 MM/DD/YYYY。")


def _parse_amount(value):
    text = str(value or "").strip()
    if not text:
        raise ValueError("流水金额不能为空。")
    negative = False
    if text.startswith("(") and text.endswith(")"):
        negative = True
        text = text[1:-1]
    text = text.replace("$", "").replace(",", "").strip()
    if text.startswith("+"):
        text = text[1:]
    try:
        amount = Decimal(text)
    except (InvalidOperation, ValueError):
        raise ValueError(f"流水金额格式不正确：{value}。")
    if negative:
        amount = -amount
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _direction_word(value):
    token = _norm(value)
    if token in _DEBIT_WORDS:
        return "debit"
    if token in _CREDIT_WORDS:
        return "credit"
    return ""


def normalize_bank_transaction_row(row):
    """Return a structured transaction dict, or None for a blank row."""
    if not row:
        return None
    indexed = _index_row(row)
    if not any(str(value or "").strip() for value in indexed.values()):
        return None
    amount_text = _pick(indexed, *_HEADER_ALIASES["amount"])
    transaction_date = _parse_date(
        _pick(indexed, *_HEADER_ALIASES["transaction_date"]), "交易日期"
    )
    # Checking exports only have Posting Date. Credit-card exports have both,
    # and Transaction Date is listed first in the alias table so it wins.
    posted_raw = _pick(indexed, *_HEADER_ALIASES["posted_date"])
    posted_date = _parse_date(posted_raw, "过账日期") if posted_raw else ""
    if not transaction_date:
        transaction_date = posted_date
    if not amount_text and not transaction_date:
        return None
    if not transaction_date:
        raise ValueError("CSV 行缺少交易日期。")
    amount = _parse_amount(amount_text)
    if amount == 0:
        raise ValueError("流水金额不能为零。")
    raw_direction = _pick(indexed, "direction", "方向")
    explicit = _direction_word(raw_direction) if raw_direction else ""
    if raw_direction and not explicit:
        raise ValueError("收支方向必须为 debit 或 credit。")
    details = _direction_word(_pick(indexed, "details"))
    if explicit:
        if amount <= 0:
            raise ValueError("流水金额必须大于零。")
        direction = explicit
    elif details:
        direction = details
        amount = abs(amount)
    elif amount < 0:
        direction = "debit"
        amount = abs(amount)
    else:
        direction = "credit"
    description = _pick(indexed, *_HEADER_ALIASES["description"])
    memo = _pick(indexed, *_HEADER_ALIASES["memo"])
    if memo and memo not in description:
        description = f"{description} {memo}".strip()
    return {
        "transaction_date": transaction_date,
        "posted_date": posted_date or None,
        "direction": direction,
        "amount": amount,
        "description": description,
        "reference_number": _pick(indexed, *_HEADER_ALIASES["reference_number"]),
        "external_transaction_id": _pick(indexed, *_HEADER_ALIASES["external_transaction_id"]),
    }


def _is_header(cells):
    norms = {_norm(cell) for cell in cells if cell}
    has_amount = bool(norms & {"amount", "金额"})
    has_date = bool(norms & {
        "transaction_date", "transaction date", "交易日期", "posting date",
        "post date", "date", "日期",
    })
    return has_amount and has_date


def parse_bank_transaction_csv(text):
    """Parse structured or Chase CSV text into normalized transaction dicts."""
    if text is None:
        raise ValueError("CSV 文件缺少表头。")
    if isinstance(text, bytes):
        text = text.decode("utf-8-sig")
    text = text.lstrip("\ufeff")
    lines = text.splitlines()
    parsed = list(csv.reader(lines))
    header_index = None
    for index, cells in enumerate(parsed):
        if _is_header(cells):
            header_index = index
            break
    if header_index is None:
        raise ValueError(
            "CSV 未找到支持的表头。请使用系统模板（transaction_date, posted_date, "
            "direction, amount, description, reference_number, external_transaction_id）"
            "或 Chase 导出（Posting Date/Amount，或 Transaction Date/Post Date/Amount）。"
        )
    body = "\n".join(lines[header_index:])
    reader = csv.DictReader(io.StringIO(body))
    rows = []
    for offset, row in enumerate(reader, start=2):
        try:
            item = normalize_bank_transaction_row(row)
        except ValueError as error:
            raise ValueError(f"第 {header_index + offset} 行：{error}") from error
        if item is not None:
            rows.append(item)
    if not rows:
        raise ValueError("CSV 文件没有可导入的数据。")
    return rows


STRUCTURED_TEMPLATE = (
    "transaction_date,posted_date,direction,amount,description,"
    "reference_number,external_transaction_id\r\n"
)
