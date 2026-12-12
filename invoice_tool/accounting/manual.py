"""Manual journal vouchers.

Drafts live in ``vouchers`` until they are posted. Posting records the same
audit event as the posting kernel, then flips the existing draft to posted so
the voucher number does not change. Reversal follows the invoice convention:
a new posted voucher with the sides swapped, and the original marked reversed.
Reports keep both, so the net effect is zero and the audit trail stays intact.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
import json

from .posting import (
    ClosedPeriod,
    EventKey,
    EventResult,
    PostingError,
    PostingLine,
    PostingService,
    UnbalancedVoucher,
    _money,
)


MANUAL_VOUCHER_TYPE = "manual.journal"
BANK_VOUCHER_TYPE = "bank.classified"
REVERSIBLE_TYPES = frozenset({MANUAL_VOUCHER_TYPE, BANK_VOUCHER_TYPE})


class ManualJournalError(PostingError):
    code = "manual_journal_error"


@dataclass(frozen=True)
class JournalLine:
    account_code: str = ""
    account_id: int | None = None
    debit: object = 0
    credit: object = 0
    memo: str = ""


def list_postable_accounts(connection):
    """Enabled accounts that can receive a journal line.

    This chart has no header/parent accounts. Every active account is a
    postable leaf.
    """
    return connection.execute(
        "select id,account_code,account_name,account_type,normal_balance,is_contra "
        "from accounts where is_active=true order by account_code"
    ).fetchall()


def lines_from_form(form):
    account_ids = form.getlist("account_id")
    memos = form.getlist("line_memo")
    debits = form.getlist("debit")
    credits = form.getlist("credit")
    count = max(len(account_ids), len(memos), len(debits), len(credits), 0)
    lines = []
    for index in range(count):
        account_text = account_ids[index].strip() if index < len(account_ids) else ""
        memo = memos[index].strip() if index < len(memos) else ""
        debit = debits[index].strip() if index < len(debits) else ""
        credit = credits[index].strip() if index < len(credits) else ""
        if not any((account_text, memo, debit, credit)):
            continue
        account_id = None
        if account_text:
            try:
                account_id = int(account_text)
            except ValueError as error:
                raise ManualJournalError("会计科目无效。") from error
        lines.append(JournalLine(
            account_id=account_id, debit=debit or 0, credit=credit or 0, memo=memo,
        ))
    return lines


class ManualJournalService:
    def __init__(self, connection):
        self.connection = connection
        self.posting = PostingService(connection)

    def create_draft(
        self, *, accounting_date, description, lines, actor_id,
        currency="USD", voucher_type=MANUAL_VOUCHER_TYPE, business_date=None,
        source_line_type="manual", source_line_id=None, source_snapshot=None,
        require_description=True,
    ):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        if voucher_type not in REVERSIBLE_TYPES:
            raise ManualJournalError("不支持的手工凭证类型。")
        self._require_ready()
        accounting_date = self._date(accounting_date)
        business_date = self._date(business_date or accounting_date)
        currency = self._currency(currency)
        description = self._description(description, required=require_description)
        prepared = self._prepare_lines(
            lines, source_line_type=source_line_type, source_line_id=source_line_id,
        )
        self._require_open_period(accounting_date)
        self.connection.execute("BEGIN IMMEDIATE")
        voucher_number = self.posting._next_voucher_number(accounting_date)
        cursor = self.connection.execute(
            "insert into vouchers(voucher_number,voucher_type,status,business_date,"
            "accounting_date,currency,description,source_snapshot,reason_code,created_by) "
            "values(?,?,'draft',?,?,?,?,?::jsonb,'',?)",
            (voucher_number, voucher_type, business_date, accounting_date, currency,
             description, json.dumps(source_snapshot or {"origin": voucher_type},
                                     ensure_ascii=False, sort_keys=True, default=str),
             actor_id),
        )
        voucher_id = int(cursor.lastrowid)
        self._replace_entries(voucher_id, prepared, currency)
        return voucher_id

    def update_draft(
        self, voucher_id, *, accounting_date, description, lines, actor_id,
        currency="USD",
    ):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        self._require_ready()
        accounting_date = self._date(accounting_date)
        currency = self._currency(currency)
        description = self._description(description, required=True)
        prepared = self._prepare_lines(lines, source_line_type="manual")
        self._require_open_period(accounting_date)
        self.connection.execute("BEGIN IMMEDIATE")
        voucher = self._lock_voucher(voucher_id)
        if voucher["voucher_type"] != MANUAL_VOUCHER_TYPE or voucher["status"] != "draft":
            raise ManualJournalError("只有手工凭证草稿可以修改。")
        self.connection.execute(
            "update vouchers set business_date=?,accounting_date=?,currency=?,"
            "description=? where id=? and status='draft'",
            (accounting_date, accounting_date, currency, description, voucher_id),
        )
        self.connection.execute(
            "delete from voucher_entries where voucher_id=?", (voucher_id,),
        )
        self._replace_entries(voucher_id, prepared, currency)
        return voucher_id

    def discard_draft(self, voucher_id, *, actor_id):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        self.connection.execute("BEGIN IMMEDIATE")
        voucher = self._lock_voucher(voucher_id)
        if voucher["voucher_type"] != MANUAL_VOUCHER_TYPE or voucher["status"] != "draft":
            raise ManualJournalError("只有手工凭证草稿可以作废。")
        self.connection.execute(
            "delete from voucher_entries where voucher_id=?", (voucher_id,),
        )
        self.connection.execute(
            "delete from vouchers where id=? and status='draft'", (voucher_id,),
        )

    def post(
        self, voucher_id, *, actor_id, source_type="manual_journal", source_id=None,
        source_version=1, event_type="manual.posted", business_anchor_type=None,
        business_anchor_id=None, reason_code="manual_posted", source_snapshot=None,
    ):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        self._require_ready()
        self.connection.execute("BEGIN IMMEDIATE")
        self.connection.execute(
            "select pg_advisory_xact_lock(hashtextextended(?,0))",
            (f"manual-journal:{voucher_id}",),
        )
        voucher = self._lock_voucher(voucher_id)
        if voucher["voucher_type"] not in REVERSIBLE_TYPES:
            raise ManualJournalError("只有手工凭证可以过账。")
        if voucher["status"] == "posted":
            existing = self.connection.execute(
                "select id,voucher_id,payload_hash from posting_events "
                "where voucher_id=? and event_type=? order by id desc limit 1",
                (voucher_id, event_type),
            ).fetchone()
            if not existing:
                raise ManualJournalError("凭证已过账，但缺少过账事件。")
            return EventResult(int(existing["id"]), voucher_id, existing["payload_hash"], False)
        if voucher["status"] != "draft":
            raise ManualJournalError("只有草稿凭证可以过账。")
        prepared = self._lines_from_voucher(voucher_id)
        self._require_balanced(prepared)
        self._require_open_period(voucher["accounting_date"])
        posting_lines = tuple(
            PostingLine(
                item["account_code"], debit=item["debit"], credit=item["credit"],
                memo=item["memo"], source_line_type=item["source_line_type"],
                source_line_id=item["source_line_id"],
            )
            for item in prepared
        )
        normalized = PostingService.normalize_lines(posting_lines)
        anchor_type = business_anchor_type or source_type
        anchor_id = business_anchor_id if business_anchor_id is not None else (
            source_id if source_id is not None else voucher_id
        )
        event_source_id = source_id if source_id is not None else voucher_id
        snapshot = source_snapshot or {
            "voucher_id": voucher_id,
            "voucher_number": voucher["voucher_number"],
            "voucher_type": voucher["voucher_type"],
            "description": voucher["description"],
        }
        key = EventKey(source_type, int(event_source_id), int(source_version), event_type)
        digest = PostingService.payload_hash(
            key=key, business_date=voucher["business_date"],
            accounting_date=voucher["accounting_date"], currency=voucher["currency"],
            lines=normalized, settlements=[], snapshot=snapshot,
        )
        existing = self.posting.preflight_event(key, digest)
        if existing:
            return existing
        self.connection.execute(
            "insert into voucher_source_links(voucher_id,source_type,source_id,source_version) "
            "values(?,?,?,?)",
            (voucher_id, source_type, int(event_source_id), int(source_version)),
        )
        event_cursor = self.connection.execute(
            "insert into posting_events(source_type,source_id,related_source_id,source_version,"
            "event_type,occurrence_no,requires_gl,payload_hash,business_anchor_type,"
            "business_anchor_id,voucher_id,created_by) "
            "values(?,?,0,?,?,1,true,?,?,?,?,?)",
            (source_type, int(event_source_id), int(source_version), event_type, digest,
             anchor_type, int(anchor_id), voucher_id, actor_id),
        )
        self.connection.execute(
            "update vouchers set status='posted',posted_by=?,posted_at=CURRENT_TIMESTAMP::text "
            "where id=? and status='draft'",
            (actor_id, voucher_id),
        )
        self.connection.execute(
            "insert into posting_audit(posting_event_id,voucher_id,action,old_value,new_value,"
            "reason_code,actor_id) values(?,?,'posted',?::jsonb,?::jsonb,?,?)",
            (int(event_cursor.lastrowid), voucher_id,
             json.dumps({"status": "draft"}), json.dumps({"status": "posted"}),
             reason_code, actor_id),
        )
        return EventResult(int(event_cursor.lastrowid), voucher_id, digest, True)

    def reverse(self, voucher_id, *, accounting_date, reason_code, actor_id):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        reason_code = str(reason_code or "").strip()
        if not reason_code:
            raise ManualJournalError("请填写冲销原因。")
        accounting_date = self._date(accounting_date)
        self._require_ready()
        self._require_open_period(accounting_date)
        self.connection.execute("BEGIN IMMEDIATE")
        self.connection.execute(
            "select pg_advisory_xact_lock(hashtextextended(?,0))",
            (f"manual-journal-reverse:{voucher_id}",),
        )
        voucher = self._lock_voucher(voucher_id)
        if voucher["voucher_type"] not in REVERSIBLE_TYPES:
            raise ManualJournalError("只有手工凭证和银行流水凭证可以冲销。")
        if voucher["status"] == "reversed":
            existing = self.connection.execute(
                "select id from vouchers where reversal_of=? order by id desc limit 1",
                (voucher_id,),
            ).fetchone()
            if not existing:
                raise ManualJournalError("凭证已冲销，但缺少冲销凭证。")
            return EventResult(0, int(existing["id"]), "", False)
        if voucher["status"] != "posted":
            raise ManualJournalError("只有已过账的凭证可以冲销。")
        original_lines = self.connection.execute(
            "select a.account_code,e.debit,e.credit,e.memo,e.source_line_type,e.source_line_id "
            "from voucher_entries e join accounts a on a.id=e.account_id "
            "where e.voucher_id=? order by e.line_no",
            (voucher_id,),
        ).fetchall()
        if len(original_lines) < 2:
            raise ManualJournalError("凭证分录不完整，不能冲销。")
        reversing_lines = tuple(
            PostingLine(
                row["account_code"], debit=row["credit"], credit=row["debit"],
                memo=("冲销 " + row["memo"]).strip(),
                source_line_type=row["source_line_type"],
                source_line_id=row["source_line_id"],
            )
            for row in original_lines
        )
        event_type = voucher["voucher_type"] + ".reversed"
        result = self.posting.post_event(
            key=EventKey("manual_journal_reversal", voucher_id, 1, event_type),
            business_anchor_type="voucher", business_anchor_id=voucher_id,
            business_date=voucher["business_date"], accounting_date=accounting_date,
            lines=reversing_lines,
            description=f"冲销 {voucher['voucher_number']} {reason_code}",
            source_snapshot={
                "original_voucher_id": voucher_id,
                "original_voucher_number": voucher["voucher_number"],
                "original_type": voucher["voucher_type"],
                "reason_code": reason_code,
            },
            actor_id=actor_id, reversal_of=voucher_id, reason_code=reason_code,
        )
        if voucher["status"] == "posted":
            self.posting.mark_reversed(
                voucher_id, actor_id=actor_id, reason_code=reason_code,
            )
        if voucher["voucher_type"] == BANK_VOUCHER_TYPE:
            self.connection.execute(
                "update bank_transactions set matched_voucher_id=null,matched_by=null,"
                "matched_at=null,sync_status='imported' "
                "where matched_voucher_id=? and matched_payment_order_id is null "
                "and matched_batch_id is null",
                (voucher_id,),
            )
        return result

    def _require_ready(self):
        if not self.posting.require_posting_ready():
            from .posting import AccountingDisabled
            raise AccountingDisabled("accounting base is disabled")

    def _lock_voucher(self, voucher_id):
        voucher = self.connection.execute(
            "select * from vouchers where id=? for update", (voucher_id,),
        ).fetchone()
        if not voucher:
            raise ManualJournalError("凭证不存在。")
        return voucher

    def _replace_entries(self, voucher_id, prepared, currency):
        for line_no, item in enumerate(prepared, 1):
            self.connection.execute(
                "insert into voucher_entries(voucher_id,line_no,account_id,debit,credit,"
                "currency,source_line_type,source_line_id,memo) values(?,?,?,?,?,?,?,?,?)",
                (voucher_id, line_no, item["account_id"],
                 format(item["debit"], ".2f"), format(item["credit"], ".2f"), currency,
                 item["source_line_type"], item["source_line_id"], item["memo"]),
            )

    def _lines_from_voucher(self, voucher_id):
        rows = self.connection.execute(
            "select e.account_id,a.account_code,a.is_active,e.debit,e.credit,e.memo,"
            "e.source_line_type,e.source_line_id "
            "from voucher_entries e join accounts a on a.id=e.account_id "
            "where e.voucher_id=? order by e.line_no",
            (voucher_id,),
        ).fetchall()
        prepared = []
        for row in rows:
            if not row["is_active"]:
                raise ManualJournalError(f"科目 {row['account_code']} 已停用，不能过账。")
            prepared.append({
                "account_id": int(row["account_id"]),
                "account_code": row["account_code"],
                "debit": Decimal(str(row["debit"])),
                "credit": Decimal(str(row["credit"])),
                "memo": row["memo"] or "",
                "source_line_type": row["source_line_type"] or "",
                "source_line_id": row["source_line_id"],
            })
        self._require_balanced(prepared)
        return prepared

    def _prepare_lines(self, lines, *, source_line_type, source_line_id=None):
        prepared = []
        for item in lines:
            account = self._account(item)
            try:
                debit = _money(self._value(item, "debit"))
                credit = _money(self._value(item, "credit"))
            except ValueError as error:
                message = str(error)
                if "negative" in message:
                    raise ManualJournalError("金额不能为负数。") from error
                raise ManualJournalError("金额无效。") from error
            if debit > 0 and credit > 0:
                raise ManualJournalError("同一行不能同时填写借方和贷方。")
            if debit == 0 and credit == 0:
                raise ManualJournalError("每一行只能填写借方或贷方中的一个金额。")
            memo = str(self._value(item, "memo") or "").strip()
            if len(memo) > 200:
                raise ManualJournalError("行摘要不能超过 200 个字符。")
            prepared.append({
                "account_id": int(account["id"]),
                "account_code": account["account_code"],
                "debit": debit,
                "credit": credit,
                "memo": memo,
                "source_line_type": source_line_type or "",
                "source_line_id": source_line_id,
            })
        self._require_balanced(prepared)
        try:
            PostingService.normalize_lines(tuple(
                PostingLine(item["account_code"], debit=item["debit"], credit=item["credit"],
                            memo=item["memo"])
                for item in prepared
            ))
        except (UnbalancedVoucher, ValueError) as error:
            raise ManualJournalError("分录不平衡，或行金额不合法。") from error
        return prepared

    def _require_balanced(self, prepared):
        if len(prepared) < 2:
            raise ManualJournalError("至少需要两行分录。")
        debit_total = sum((item["debit"] for item in prepared), Decimal("0"))
        credit_total = sum((item["credit"] for item in prepared), Decimal("0"))
        if debit_total != credit_total:
            raise ManualJournalError("借方合计必须等于贷方合计。")
        if debit_total <= 0:
            raise ManualJournalError("借贷合计必须大于零。")

    @staticmethod
    def _value(item, name):
        if isinstance(item, dict):
            return item.get(name)
        return getattr(item, name, None)

    def _account(self, item):
        account_id = self._value(item, "account_id")
        account_code = str(self._value(item, "account_code") or "").strip()
        if account_id:
            row = self.connection.execute(
                "select id,account_code,is_active from accounts where id=?",
                (int(account_id),),
            ).fetchone()
        elif account_code:
            row = self.connection.execute(
                "select id,account_code,is_active from accounts where account_code=?",
                (account_code,),
            ).fetchone()
        else:
            row = None
        if not row or not row["is_active"]:
            raise ManualJournalError("会计科目不存在或已停用。")
        return row

    def _require_open_period(self, accounting_date):
        try:
            self.posting._require_open_period(accounting_date)
        except ClosedPeriod as error:
            raise ManualJournalError("会计日期不在开放的会计期间内。") from error

    @staticmethod
    def _date(value):
        if isinstance(value, date):
            return value.isoformat()
        try:
            return date.fromisoformat(str(value or "")[:10]).isoformat()
        except ValueError as error:
            raise ManualJournalError("凭证日期无效。") from error

    @staticmethod
    def _currency(value):
        currency = str(value or "USD").strip().upper() or "USD"
        if currency != "USD":
            raise ManualJournalError("目前只支持 USD。")
        return currency

    @staticmethod
    def _description(value, *, required):
        description = str(value or "").strip()
        if required and not description:
            raise ManualJournalError("请填写凭证摘要。")
        if len(description) > 500:
            raise ManualJournalError("凭证摘要不能超过 500 个字符。")
        return description
