"""工单结算依据与合同/报价单链接的同步规则。

编辑保存时：
- 已有工单结算（customer_reimbursements）的工单保持原依据，不自动改。
- 只挂报价单、没有合同、且还没有工单结算 → quotation。
- 去掉报价单，且当前依据是 quotation、还没有工单结算 → contract_actual。
- 合同和报价单同时存在时保持当前依据。新建工单仍按原逻辑：选了报价单就写成
  quotation，即使同时选了合同；编辑不再套用这条“报价优先”。
"""

BASIS_QUOTATION = "quotation"
BASIS_CONTRACT = "contract_actual"

BASIS_LABELS = {
    BASIS_QUOTATION: "按报价结算",
    BASIS_CONTRACT: "合同费率＋实际日报/报销",
}


def synced_settlement_basis(current_basis, *, contract_id, quotation_id, has_settlements):
    """编辑保存时要写回的结算依据。已有工单结算则原样返回。"""
    current = current_basis or BASIS_CONTRACT
    if has_settlements:
        return current
    if quotation_id and not contract_id:
        return BASIS_QUOTATION
    if not quotation_id and current == BASIS_QUOTATION:
        return BASIS_CONTRACT
    return current


def settlement_basis_inconsistent(settlement_basis, contract_id, quotation_id):
    """依据与当前合同/报价单链接对不上。两者都有或都没有合同时，合同费率不算不一致。"""
    if settlement_basis == BASIS_QUOTATION:
        return not quotation_id
    return bool(quotation_id) and not contract_id


def settlement_basis_warning(settlement_basis, contract_id, quotation_id, has_settlements):
    """已有工单结算且依据与链接不一致时的提示；否则返回 None。"""
    if not has_settlements or not settlement_basis_inconsistent(
        settlement_basis, contract_id, quotation_id
    ):
        return None
    if settlement_basis == BASIS_QUOTATION:
        return (
            "该工单已有工单结算，结算依据与关联单据不一致："
            "结算依据是按报价结算，但没有关联报价单。保存工单不会自动更改结算依据。"
        )
    return (
        "该工单已有工单结算，结算依据与关联单据不一致："
        "已挂报价单但没有合同，结算依据仍是合同费率。保存工单不会自动改为按报价结算。"
    )


def settlement_basis_label(settlement_basis):
    return BASIS_LABELS.get(settlement_basis or BASIS_CONTRACT, settlement_basis or BASIS_CONTRACT)
