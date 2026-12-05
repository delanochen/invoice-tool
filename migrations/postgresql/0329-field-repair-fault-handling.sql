-- 0.1.623: capture the whole "fault and handling" sentence at closeout.
-- The daily work log prints one sentence per device. Staff used to enter the
-- fault at initial state and the handling at closeout, which produced a joined
-- sentence. This column stores the single sentence typed at closeout so the
-- log can print it verbatim. Historical rows keep the old fault + work_content
-- concatenation; only a non-empty fault_handling takes precedence.
BEGIN;

ALTER TABLE field_repairs
    ADD COLUMN IF NOT EXISTS fault_handling text NOT NULL DEFAULT '';

COMMIT;
