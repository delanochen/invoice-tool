-- 0332: standalone (non-work-order) employee expenses.
-- 非工单报销：expenses.service_order_id 允许为空，空值 = 公司级费用，不归属任何工单。
-- 只放开约束 + 加部分索引 + 完成标记；不改任何已有数据的含义，也不删除任何列。
BEGIN;
SET LOCAL lock_timeout = '5s';

-- 1) 工单归属从必填改为可选。存量行全部非空，语义不变。
ALTER TABLE public.expenses
    ALTER COLUMN service_order_id DROP NOT NULL;

-- 2) 非工单报销是列表页的少数派，用部分索引避免给整表扫描加负担。
CREATE INDEX IF NOT EXISTS expenses_standalone_idx
    ON public.expenses (expense_date, id) WHERE service_order_id IS NULL;

-- 3) 完成标记（与 0330 / 0331 同一风格；仅供人工核对）
INSERT INTO public.settings(key, value) VALUES ('postgresql_0332_standalone_expense', 'complete')
ON CONFLICT (key) DO NOTHING;

COMMIT;