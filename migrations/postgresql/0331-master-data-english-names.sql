-- 0331: 基础数据名称英文列（客户/业主/厂家/站点/工单类型）。
-- Idempotent. 只加列，不改任何已有数据的含义；英文列默认为空，界面回退显示中文原名。
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.clients
    ADD COLUMN IF NOT EXISTS name_en text NOT NULL DEFAULT '';
ALTER TABLE public.owners
    ADD COLUMN IF NOT EXISTS name_en text NOT NULL DEFAULT '';
ALTER TABLE public.manufacturers
    ADD COLUMN IF NOT EXISTS name_en text NOT NULL DEFAULT '';
ALTER TABLE public.buyers
    ADD COLUMN IF NOT EXISTS name_en text NOT NULL DEFAULT '';
ALTER TABLE public.work_order_types
    ADD COLUMN IF NOT EXISTS name_en text NOT NULL DEFAULT '';

COMMIT;
