"""买方地图/客户查询的「工单完成数」口径：关闭不等于完成。"""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]


class BuyerWorkOrderCompletionKpiTests(unittest.TestCase):
    def setUp(self):
        self.source = (
            ROOT / "invoice_tool/service_orders/calendar_map_services.py"
        ).read_text(encoding="utf-8")

    def test_temporary_closure_is_not_counted_as_completed(self):
        # 临时关闭的工单（manual_close_reason 非空）没有干完活，不能计入完成数。
        self.assertIn("manual_close_reason is null", self.source)
        self.assertIn("status in ('completed', 'closed')", self.source)
        self.assertNotIn(
            "case when status = 'closed' then 1 else 0 end) as work_order_completed",
            self.source,
            msg="完成数又退回只按 status = 'closed' 统计",
        )

    def test_buyer_card_completion_still_compares_against_the_total(self):
        self.assertIn(
            'buyer["work_order_total"] == buyer["work_order_completed"]', self.source
        )


if __name__ == "__main__":
    unittest.main()
