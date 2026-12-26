"""买方地图/客户查询的「工单完成数」口径：只有款清才算完成。"""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class BuyerWorkOrderCompletionKpiTests(unittest.TestCase):
    def setUp(self):
        self.source = (
            ROOT / "invoice_tool/service_orders/calendar_map_services.py"
        ).read_text(encoding="utf-8")

    def test_only_paid_in_full_closures_count_as_completed(self):
        # 完成 = 结算通过 + 发票全部收齐（closed）且不是手动关闭。
        # 已结算未收齐（completed）和临时/异常关闭（manual_close_reason 非空）都不算。
        self.assertIn("status = 'closed' and manual_close_reason is null", self.source)
        self.assertNotIn("status in ('completed', 'closed')", self.source)

    def test_completion_count_never_falls_back_to_plain_closed(self):
        self.assertNotIn(
            "case when status = 'closed' then 1 else 0 end) as work_order_completed",
            self.source,
            msg="完成数又退回只按 status = 'closed' 统计（异常关闭会被算成完成）",
        )

    def test_buyer_card_completion_still_compares_against_the_total(self):
        self.assertIn(
            'buyer["work_order_total"] == buyer["work_order_completed"]', self.source
        )


class ManualClosureVisualDistinctionTests(unittest.TestCase):
    """异常关闭（关闭但未款清）要和真正完工在视觉上分开，不能沿用完成态的绿色。"""

    def setUp(self):
        self.css = (ROOT / "static/styles.css").read_text(encoding="utf-8")

    def test_css_defines_a_manual_close_style(self):
        self.assertIn(".status.closed-manual", self.css)
        self.assertIn("tr.closed-manual", self.css)

    def test_order_screens_use_the_manual_close_style(self):
        for relative in (
            "templates/service_order_detail.html",
            "templates/service_orders.html",
            "templates/service_order_query.html",
            "templates/contract_detail.html",
            "templates/invoices.html",
            "templates/reports.html",
        ):
            html = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("closed-manual", html, msg=relative)
            self.assertIn("manual_close_reason", html, msg=relative)
            self.assertIn("异常关闭", html, msg=relative)

    def test_manual_close_label_is_translated(self):
        dictionary = (ROOT / "static/ui-i18n.js").read_text(encoding="utf-8")
        self.assertEqual(dictionary.count('"异常关闭"'), 4, msg="四种界面语言都要有「异常关闭」")

    def test_settled_but_unpaid_is_labelled_separately_from_completed(self):
        # 完成=款清（closed）；结算通过但款未收齐（completed）叫「已结算待收款」，避免与完成混淆。
        dictionary = (ROOT / "static/ui-i18n.js").read_text(encoding="utf-8")
        self.assertEqual(dictionary.count('"已结算待收款"'), 4, msg="四种界面语言都要有「已结算待收款」")
        for relative in (
            "templates/service_order_detail.html",
            "templates/service_orders.html",
            "templates/service_order_query.html",
            "templates/contract_detail.html",
            "templates/invoices.html",
            "templates/reports.html",
        ):
            html = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn("已结算待收款", html, msg=relative)

    def test_invoice_queries_expose_the_close_reason(self):
        queries = (ROOT / "invoice_tool/query_pages/invoices.py").read_text(encoding="utf-8")
        self.assertEqual(
            queries.count("as service_order_manual_close_reason"), 2, msg="发票/报表两条查询都要带出关闭原因"
        )


if __name__ == "__main__":
    unittest.main()
