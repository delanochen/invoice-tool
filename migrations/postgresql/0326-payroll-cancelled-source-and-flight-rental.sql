-- 已取消 / 已驳回的付款单不再占用 source_key，作废后可以按同一员工、同一周期重新生成工资。
-- 仍有效的工资单（draft 至 paid、payment_failed 等）继续唯一。
-- 状态取自 employee_payment_orders_status_check：cancelled、rejected。
--
-- 飞机出行可另记落地后租车时长和里程。飞行本身的 travel_hours / driving_miles 仍为 0。
--
-- 只授权在 invoice_test 上先行应用；生产库按部署流程单独授权后执行。
-- 幂等、可在应用运行时执行。
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.employee_payment_orders
    DROP CONSTRAINT IF EXISTS employee_payment_orders_source_key_key;

CREATE UNIQUE INDEX IF NOT EXISTS employee_payment_orders_source_key_active_idx
    ON public.employee_payment_orders USING btree (source_key)
    WHERE ((source_key IS NOT NULL) AND (status <> ALL (ARRAY['cancelled'::text, 'rejected'::text])));

ALTER TABLE public.service_report_workers
    ADD COLUMN IF NOT EXISTS flight_rental_hours double precision,
    ADD COLUMN IF NOT EXISTS flight_rental_miles double precision;

COMMIT;
