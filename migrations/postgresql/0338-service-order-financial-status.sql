BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.service_orders
    ADD COLUMN IF NOT EXISTS manual_close_reason text,
    ADD COLUMN IF NOT EXISTS status_before_manual_close text;

CREATE OR REPLACE FUNCTION public.refresh_service_order_financial_status(target_id bigint)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
    current_status text;
    manual_reason text;
    next_status text;
    has_approved boolean;
    has_submitted boolean;
    invoice_count bigint;
    unpaid_count bigint;
BEGIN
    SELECT status, manual_close_reason INTO current_status, manual_reason
    FROM public.service_orders WHERE id = target_id FOR UPDATE;
    IF NOT FOUND OR manual_reason IS NOT NULL THEN
        RETURN;
    END IF;

    SELECT
        count(*) FILTER (WHERE status = 'approved') > 0,
        count(*) FILTER (WHERE status = 'submitted') > 0
    INTO has_approved, has_submitted
    FROM public.customer_reimbursements WHERE service_order_id = target_id;

    IF has_approved THEN
        SELECT count(*), count(*) FILTER (WHERE nullif(trim(i.paid_at), '') IS NULL OR i.status <> 'completed')
        INTO invoice_count, unpaid_count
        FROM public.invoices i
        WHERE i.status <> 'void' AND (
            EXISTS (SELECT 1 FROM public.invoice_orders l WHERE l.invoice_id = i.id
                    AND l.service_order_id = target_id AND l.released_at IS NULL)
            OR (i.service_order_id = target_id AND NOT EXISTS
                (SELECT 1 FROM public.invoice_orders l WHERE l.invoice_id = i.id))
        );
        next_status := CASE WHEN invoice_count > 0 AND unpaid_count = 0
                            THEN 'completed' ELSE 'settling' END;
    ELSIF current_status = 'completed' THEN
        -- 款清完成是终态：没有结算记录和发票时也不回退。
        RETURN;
    ELSIF has_submitted THEN
        next_status := 'settling';
    ELSIF current_status = 'settling' THEN
        next_status := 'open';
    ELSE
        RETURN;
    END IF;

    UPDATE public.service_orders SET status = next_status
    WHERE id = target_id AND status IS DISTINCT FROM next_status;
END;
$$;

CREATE OR REPLACE FUNCTION public.refresh_service_order_from_link()
RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    old_order_id bigint;
    new_order_id bigint;
    target_id bigint;
    old_invoice_id bigint;
    new_invoice_id bigint;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        old_order_id := OLD.service_order_id;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        new_order_id := NEW.service_order_id;
    END IF;
    IF TG_TABLE_NAME = 'invoices' THEN
        IF TG_OP <> 'INSERT' THEN old_invoice_id := OLD.id; END IF;
        IF TG_OP <> 'DELETE' THEN new_invoice_id := NEW.id; END IF;
    ELSIF TG_TABLE_NAME = 'invoice_orders' THEN
        IF TG_OP <> 'INSERT' THEN old_invoice_id := OLD.invoice_id; END IF;
        IF TG_OP <> 'DELETE' THEN new_invoice_id := NEW.invoice_id; END IF;
    END IF;
    FOR target_id IN
        SELECT id FROM (
            SELECT old_order_id AS id
            UNION SELECT new_order_id
            UNION SELECT service_order_id FROM public.invoice_orders WHERE invoice_id IN (old_invoice_id, new_invoice_id)
            UNION SELECT service_order_id FROM public.invoices WHERE id IN (old_invoice_id, new_invoice_id)
        ) AS affected WHERE id IS NOT NULL ORDER BY id
    LOOP
        PERFORM public.refresh_service_order_financial_status(target_id);
    END LOOP;
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS service_order_status_from_settlement ON public.customer_reimbursements;
CREATE TRIGGER service_order_status_from_settlement
AFTER INSERT OR UPDATE OF status, service_order_id OR DELETE ON public.customer_reimbursements
FOR EACH ROW EXECUTE FUNCTION public.refresh_service_order_from_link();

DROP TRIGGER IF EXISTS service_order_status_from_invoice ON public.invoices;
CREATE TRIGGER service_order_status_from_invoice
AFTER INSERT OR UPDATE OF status, paid_at, service_order_id OR DELETE ON public.invoices
FOR EACH ROW EXECUTE FUNCTION public.refresh_service_order_from_link();

DROP TRIGGER IF EXISTS service_order_status_from_invoice_link ON public.invoice_orders;
CREATE TRIGGER service_order_status_from_invoice_link
AFTER INSERT OR UPDATE OF released_at, service_order_id, invoice_id OR DELETE ON public.invoice_orders
FOR EACH ROW EXECUTE FUNCTION public.refresh_service_order_from_link();

CREATE OR REPLACE FUNCTION public.refresh_service_order_after_reopen()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM public.refresh_service_order_financial_status(NEW.id);
    RETURN NULL;
END;
$$;

DROP TRIGGER IF EXISTS service_order_status_after_reopen ON public.service_orders;
CREATE TRIGGER service_order_status_after_reopen
AFTER UPDATE OF status_before_manual_close ON public.service_orders
FOR EACH ROW WHEN (OLD.status_before_manual_close IS NOT NULL AND NEW.status_before_manual_close IS NULL)
EXECUTE FUNCTION public.refresh_service_order_after_reopen();

-- 按新口径回填：有结算记录或历史关闭的工单重新计算（款清 → completed，款未收齐 → settling）。
SELECT public.refresh_service_order_financial_status(id)
FROM public.service_orders
WHERE EXISTS (SELECT 1 FROM public.customer_reimbursements r
              WHERE r.service_order_id = service_orders.id AND r.status IN ('approved', 'submitted'))
   OR (service_orders.status = 'closed' AND service_orders.manual_close_reason IS NULL)
ORDER BY id;

-- 没留下结算证据的历史关闭单：既然 closed 现在的含义是「异常关闭」，
-- 就把它们标记成异常关闭并保留可重新打开的状态，避免变成打不开的死数据。
UPDATE public.service_orders
SET manual_close_reason = '历史关闭（迁移前关闭，未记录原因）',
    status_before_manual_close = coalesce(status_before_manual_close, 'open')
WHERE status = 'closed' AND manual_close_reason IS NULL;

COMMIT;
