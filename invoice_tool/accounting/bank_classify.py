"""Turn an unmatched bank transaction into a posted journal voucher.

Bank statement direction in this system matches the payment-reconciliation
screen: ``debit`` is money leaving the bank, ``credit`` is money coming in.

- Inflow: debit the bank GL account, credit the offset account.
- Outflow: debit the offset account, credit the bank GL account.

Chase checking 0519 maps to 1010 and Chase savings 6057 maps to 1020 when the
bank account has no explicit GL link. Payment-order and batch matches are left
untouched.
"""

import re

from .manual import (
    BANK_VOUCHER_TYPE,
    JournalLine,
    ManualJournalError,
    ManualJournalService,
)


def _compact(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def fallback_bank_gl_code(bank_account):
    """Return 1010/1020 for the known Chase accounts, otherwise None."""
    last_four = str(bank_account["last_four"] or "").strip()
    name = _compact(bank_account["account_name"])
    if last_four == "0519" or name in {"chasecheck", "chasechecking"}:
        return "1010"
    if last_four == "6057" or name in {"chasesavings", "chasesaving"}:
        return "1020"
    return None


class BankClassificationService:
    def __init__(self, connection):
        self.connection = connection
        self.journals = ManualJournalService(connection)

    def preview(self, transaction_ids, *, offset_account_id=None):
        rows = []
        offset = self._offset_account(offset_account_id) if offset_account_id else None
        for tx_id in self._ids(transaction_ids):
            tx, bank = self._load(tx_id, lock=False)
            bank_gl = self._bank_gl(bank)
            direction = self._direction(tx)
            amount = tx["amount"]
            bank_side, offset_side = self._sides(direction)
            rows.append({
                "id": int(tx["id"]),
                "transaction_date": str(tx["transaction_date"])[:10],
                "description": tx["description"] or "",
                "direction": direction,
                "direction_label": "收入" if direction == "credit" else "支出",
                "amount": amount,
                "bank_account_name": bank["account_name"],
                "bank_gl_code": bank_gl["account_code"],
                "bank_gl_name": bank_gl["account_name"],
                "bank_gl_id": int(bank_gl["id"]),
                "bank_side": bank_side,
                "offset_side": offset_side,
                "offset_account_id": int(offset["id"]) if offset else None,
                "matched": self._match_state(tx) != "open",
            })
        return rows

    def classify(self, transaction_ids, *, offset_account_id, memo, actor_id):
        if not actor_id:
            raise ManualJournalError("需要操作人。")
        ids = self._ids(transaction_ids)
        if not ids:
            raise ManualJournalError("请选择至少一笔未匹配的银行流水。")
        offset = self._offset_account(offset_account_id)
        shared_memo = str(memo or "").strip()
        if len(shared_memo) > 200:
            raise ManualJournalError("摘要不能超过 200 个字符。")
        self.connection.execute("BEGIN IMMEDIATE")
        results = []
        for tx_id in ids:
            self.connection.execute(
                "select pg_advisory_xact_lock(hashtextextended(?,0))",
                (f"bank-classify:{tx_id}",),
            )
            tx, bank = self._load(tx_id, lock=True)
            if self._match_state(tx) != "open":
                raise ManualJournalError(
                    f"银行流水 #{tx_id} 已匹配付款单、付款批次或凭证，不能再次生成凭证。"
                )
            if str(tx["currency"] or "USD") != "USD" or str(bank["currency"] or "USD") != "USD":
                raise ManualJournalError("目前只支持 USD 银行流水。")
            bank_gl = self._bank_gl(bank)
            if int(bank_gl["id"]) == int(offset["id"]):
                raise ManualJournalError("对方科目不能与银行账户的总账科目相同。")
            direction = self._direction(tx)
            amount = tx["amount"]
            if amount is None or float(amount) <= 0:
                raise ManualJournalError("流水金额必须大于零。")
            bank_side, offset_side = self._sides(direction)
            line_memo = shared_memo or (tx["description"] or "").strip() or f"银行流水 #{tx_id}"
            description = line_memo
            accounting_date = str(tx["transaction_date"])[:10]
            bank_line = JournalLine(
                account_id=int(bank_gl["id"]),
                debit=amount if bank_side == "debit" else 0,
                credit=amount if bank_side == "credit" else 0,
                memo=line_memo,
            )
            offset_line = JournalLine(
                account_id=int(offset["id"]),
                debit=amount if offset_side == "debit" else 0,
                credit=amount if offset_side == "credit" else 0,
                memo=line_memo,
            )
            version = int(self.connection.execute(
                "select count(*) from posting_events where source_type='bank_transaction' "
                "and source_id=? and event_type='bank.classified'",
                (tx_id,),
            ).fetchone()[0]) + 1
            snapshot = {
                "bank_transaction_id": tx_id,
                "bank_account_id": int(tx["bank_account_id"]),
                "bank_gl_code": bank_gl["account_code"],
                "offset_account_code": offset["account_code"],
                "direction": direction,
                "amount": str(amount),
            }
            voucher_id = self.journals.create_draft(
                accounting_date=accounting_date,
                business_date=accounting_date,
                description=description,
                lines=(bank_line, offset_line),
                actor_id=actor_id,
                voucher_type=BANK_VOUCHER_TYPE,
                source_line_type="bank_transaction",
                source_line_id=tx_id,
                source_snapshot=snapshot,
                require_description=True,
            )
            posted = self.journals.post(
                voucher_id, actor_id=actor_id,
                source_type="bank_transaction", source_id=tx_id,
                source_version=version, event_type="bank.classified",
                business_anchor_type="bank_transaction", business_anchor_id=tx_id,
                reason_code="bank_classified", source_snapshot=snapshot,
            )
            updated = self.connection.execute(
                "update bank_transactions set matched_voucher_id=?,matched_by=?,"
                "matched_at=CURRENT_TIMESTAMP::text,sync_status='matched' "
                "where id=? and matched_payment_order_id is null and matched_batch_id is null "
                "and matched_voucher_id is null",
                (posted.voucher_id, actor_id, tx_id),
            )
            if updated.rowcount != 1:
                raise ManualJournalError(f"银行流水 #{tx_id} 在生成凭证时已被其他操作匹配。")
            results.append({
                "transaction_id": tx_id,
                "voucher_id": posted.voucher_id,
                "event_id": posted.event_id,
            })
        return results

    def _ids(self, transaction_ids):
        cleaned = []
        seen = set()
        for raw in transaction_ids or ():
            text = str(raw or "").strip()
            if not text:
                continue
            try:
                tx_id = int(text)
            except ValueError as error:
                raise ManualJournalError("银行流水编号无效。") from error
            if tx_id <= 0 or tx_id in seen:
                continue
            seen.add(tx_id)
            cleaned.append(tx_id)
        return sorted(cleaned)

    def _load(self, tx_id, *, lock):
        sql = "select * from bank_transactions where id=?"
        if lock:
            sql += " for update"
        tx = self.connection.execute(sql, (tx_id,)).fetchone()
        if not tx:
            raise ManualJournalError(f"银行流水 #{tx_id} 不存在。")
        bank = self.connection.execute(
            "select * from bank_accounts where id=?", (tx["bank_account_id"],),
        ).fetchone()
        if not bank:
            raise ManualJournalError(f"银行流水 #{tx_id} 的银行账户不存在。")
        return tx, bank

    def _bank_gl(self, bank):
        if bank["gl_account_id"]:
            row = self.connection.execute(
                "select id,account_code,account_name,is_active from accounts where id=?",
                (bank["gl_account_id"],),
            ).fetchone()
            if not row or not row["is_active"]:
                raise ManualJournalError(
                    f"银行账户「{bank['account_name']}」关联的总账科目已停用。"
                )
            return row
        code = fallback_bank_gl_code(bank)
        if not code:
            raise ManualJournalError(
                f"银行账户「{bank['account_name']}」还没有关联总账科目。"
                "请先在银行账户中指定，或使用尾号 0519 / 6057 的 Chase 账户。"
            )
        row = self.connection.execute(
            "select id,account_code,account_name,is_active from accounts where account_code=?",
            (code,),
        ).fetchone()
        if not row or not row["is_active"]:
            raise ManualJournalError(f"总账科目 {code} 不存在或已停用。")
        return row

    def _offset_account(self, account_id):
        try:
            account_id = int(account_id)
        except (TypeError, ValueError) as error:
            raise ManualJournalError("请选择对方科目。") from error
        row = self.connection.execute(
            "select id,account_code,account_name,is_active from accounts where id=?",
            (account_id,),
        ).fetchone()
        if not row or not row["is_active"]:
            raise ManualJournalError("对方科目不存在或已停用。")
        return row

    @staticmethod
    def _direction(tx):
        direction = str(tx["direction"] or "").strip().lower()
        if direction not in {"debit", "credit"}:
            raise ManualJournalError("银行流水方向无效。")
        return direction

    @staticmethod
    def _sides(direction):
        if direction == "credit":
            return "debit", "credit"
        return "credit", "debit"

    @staticmethod
    def _match_state(tx):
        if tx["matched_payment_order_id"] or tx["matched_batch_id"] or tx["matched_voucher_id"]:
            return "matched"
        return "open"
