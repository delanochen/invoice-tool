"""工单状态口径：completed = 款清 = 完成；closed 只是异常关闭。

用户口径（2026-12-25 最终确认）：
- completed：结算通过且发票全部收齐，客户的钱已经到账 → 才是「完成」，计入完成数；
- settling：结算中/待收款（含结算已提交但未通过、已通过但款未收齐）；
- closed：异常关闭，必须有关闭原因，只能从 not_started/open 手动进入；
- open / not_started：不变。
"""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]

ORDER_SCREENS = (
    "templates/service_order_detail.html",
    "templates/service_orders.html",
    "templates/service_order_query.html",
    "templates/contract_detail.html",
    "templates/invoices.html",
    "templates/reports.html",
)


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


class BuyerWorkOrderCompletionKpiTests(unittest.TestCase):
    def setUp(self):
        self.source = read("invoice_tool/service_orders/calendar_map_services.py")

    def test_only_paid_in_full_orders_count_as_completed(self):
        self.assertIn(
            "case when status = 'completed' then 1 else 0 end) as work_order_completed",
            self.source,
            msg="完成数应只统计 completed（款清）",
        )

    def test_closed_is_never_counted_as_completed(self):
        for stale in (
            "status = 'closed' and manual_close_reason is null",
            "status in ('completed', 'closed')",
            "case when status = 'closed' then 1 else 0 end) as work_order_completed",
        ):
            self.assertNotIn(stale, self.source, msg=f"异常关闭不能算完成：{stale}")

    def test_buyer_card_completion_still_compares_against_the_total(self):
        self.assertIn(
            'buyer["work_order_total"] == buyer["work_order_completed"]', self.source
        )


class AbnormalClosureVisualTests(unittest.TestCase):
    """异常关闭要和真正完工在视觉上分开，不能沿用完成态的绿色。"""

    def setUp(self):
        self.css = read("static/styles.css")

    def test_css_defines_an_abnormal_close_style(self):
        self.assertIn(".status.closed-manual", self.css)
        self.assertIn("tr.closed-manual", self.css)

    def test_order_screens_style_closed_as_abnormal(self):
        for relative in ORDER_SCREENS:
            html = read(relative)
            self.assertIn("closed-manual", html, msg=relative)
            self.assertIn("异常关闭", html, msg=relative)

    def test_closed_chip_does_not_need_a_reason_to_render(self):
        # 现在 closed 只表示异常关闭，所有 closed 都必须走 closed-manual 芯片
        for relative in ORDER_SCREENS:
            html = read(relative)
            self.assertNotIn('order.status == "closed" and order.manual_close_reason', html, msg=relative)
            self.assertNotIn("order.status == 'closed' and order.manual_close_reason", html, msg=relative)
            self.assertNotIn('service_order_status == "closed" and', html, msg=relative)

    def test_no_green_branch_left_for_closed(self):
        for relative in ORDER_SCREENS:
            html = read(relative)
            self.assertNotIn('status completed">异常关闭', html, msg=relative)
            self.assertNotIn("已结算待收款", html, msg=relative)
            self.assertNotIn("临时", html, msg=f"{relative} 仍有旧的「临时关闭」措辞")


class StatusLabelAndAliasTests(unittest.TestCase):
    def setUp(self):
        self.dictionary = read("static/ui-i18n.js")

    def test_abnormal_close_label_is_translated(self):
        self.assertEqual(
            self.dictionary.count('"异常关闭"'), 4, msg="四种界面语言都要有「异常关闭」"
        )

    def test_completed_keeps_the_plain_completed_label(self):
        self.assertEqual(
            self.dictionary.count('"已完成"'), 4, msg="四种界面语言都要有「已完成」"
        )

    def test_settled_awaiting_payment_label_is_gone(self):
        self.assertNotIn("已结算待收款", self.dictionary, msg="completed 已回到「已完成」，旧文案要清掉")
        for relative in ORDER_SCREENS:
            self.assertNotIn("已结算待收款", read(relative), msg=relative)

    def test_ai_status_aliases_follow_the_new_semantics(self):
        helpers = read("invoice_tool/ai_assistant/query_helpers.py")
        service_orders_block = helpers.split('"expenses"')[0]
        self.assertIn('"已完成": "completed"', service_orders_block)
        self.assertNotIn("已结算待收款", service_orders_block)
        self.assertIn('"异常关闭": "closed"', service_orders_block)

    def test_profitability_treats_completed_as_client_confirmed(self):
        source = read("profitability.py")
        self.assertIn('if order_status == "completed":\n        return "client_confirmed"', source)
        self.assertNotIn('if order_status == "closed":\n        return "client_confirmed"', source)

    def test_invoice_queries_still_expose_the_close_reason(self):
        queries = read("invoice_tool/query_pages/invoices.py")
        self.assertEqual(
            queries.count("as service_order_manual_close_reason"),
            2,
            msg="发票/报表两条查询都要带出关闭原因",
        )


if __name__ == "__main__":
    unittest.main()
