BEGIN;
SET LOCAL lock_timeout = '5s';
ALTER TABLE public.manufacturers
    ADD COLUMN IF NOT EXISTS report_template_name text,
    ADD COLUMN IF NOT EXISTS report_template_content bytea;
COMMIT;
