-- 已取消 / 已驳回的付款单不再占用 source_key，作废后可以按同一员工、同一周期重新生成工资。
-- 仍有效的工资单（draft 至 paid、payment_failed 等）继续唯一。
-- 状态取自 employee_payment_orders_status_check：cancelled、rejected。
--
-- 飞机出行可另记落地后租车时长和里程。飞行本身的 travel_hours / driving_miles 仍为 0。
--
-- 由 scripts/debian-auto-deploy.sh 对 invoice_test / invoice_production 执行。幂等，可在应用运行时执行。
-- 不改写已有行。已取消 / 已驳回行之间重复的 source_key 不进入新索引，因此不会挡住建索引。
--
-- 顺序是有意的：先建部分唯一索引，成功后再删除旧的全量唯一约束。
-- 仍有效的行在旧约束删除前就已被新索引保护。若这些行里已经有重复 source_key，
-- 建索引失败并整段回滚，旧约束保持原样。
BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE UNIQUE INDEX IF NOT EXISTS employee_payment_orders_source_key_active_idx
    ON public.employee_payment_orders USING btree (source_key)
    WHERE ((source_key IS NOT NULL) AND (status <> ALL (ARRAY['cancelled'::text, 'rejected'::text])));

ALTER TABLE public.employee_payment_orders
    DROP CONSTRAINT IF EXISTS employee_payment_orders_source_key_key;

ALTER TABLE public.service_report_workers
    ADD COLUMN IF NOT EXISTS flight_rental_hours double precision,
    ADD COLUMN IF NOT EXISTS flight_rental_miles double precision;

COMMIT;
