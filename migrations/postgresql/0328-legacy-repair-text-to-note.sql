-- 0.1.590: fold legacy repair fault / work-content / result into photo notes.
-- The repair form is retired; these legacy texts move onto the photo note so
-- history stays readable in the ledger. Idempotent: a fixed marker in note
-- means the block was already merged, so re-running does not duplicate it.
-- Existing watermark images and stored tags are NOT redrawn or rewritten.
BEGIN;

DO $$
DECLARE
    r RECORD;
    note_block text;
    fault_text text;
    work_text text;
    result_text text;
BEGIN
    FOR r IN
        SELECT rep.id,
               rep.order_id,
               NULLIF(btrim(rep.fault), '')        AS fault,
               NULLIF(btrim(rep.work_content), '') AS work_content,
               NULLIF(btrim(rep.result), '')       AS result
        FROM field_repairs rep
        WHERE NULLIF(btrim(rep.fault), '')        IS NOT NULL
           OR NULLIF(btrim(rep.work_content), '') IS NOT NULL
           OR NULLIF(btrim(rep.result), '')       IS NOT NULL
    LOOP
        fault_text   := CASE WHEN r.fault        IS NOT NULL THEN '故障：' || r.fault        END;
        work_text    := CASE WHEN r.work_content IS NOT NULL THEN '工作内容：' || r.work_content END;
        result_text  := CASE WHEN r.result       IS NOT NULL THEN '处理结果：' || r.result       END;
        note_block   := '【历史维修记录】' || E'\n' ||
                        concat_ws(E'\n', fault_text, work_text, result_text);
        IF note_block IS NULL THEN CONTINUE; END IF;

        UPDATE field_photos p
           SET note = CASE
               WHEN btrim(coalesce(p.note, '')) = '' THEN note_block
               ELSE p.note || E'\n' || note_block
             END
         WHERE p.equipment_session = r.id
           AND p.order_id = r.order_id
           AND coalesce(p.note, '') NOT LIKE '%【历史维修记录】%';
    END LOOP;
END $$;

COMMIT;
