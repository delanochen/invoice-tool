-- 0334: link bank accounts to a GL account and bank transactions to a journal voucher.
-- Additive only. Payment-order and batch matching columns are unchanged.
-- Empty matched_voucher_id stays null so existing unmatched queries can add one predicate.
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.bank_accounts
    ADD COLUMN IF NOT EXISTS gl_account_id bigint;

ALTER TABLE public.bank_transactions
    ADD COLUMN IF NOT EXISTS matched_voucher_id bigint;

DO $do$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'bank_accounts_gl_account_id_fkey'
    ) THEN
        ALTER TABLE public.bank_accounts
            ADD CONSTRAINT bank_accounts_gl_account_id_fkey
            FOREIGN KEY (gl_account_id) REFERENCES public.accounts(id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'bank_transactions_matched_voucher_id_fkey'
    ) THEN
        ALTER TABLE public.bank_transactions
            ADD CONSTRAINT bank_transactions_matched_voucher_id_fkey
            FOREIGN KEY (matched_voucher_id) REFERENCES public.vouchers(id);
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'bank_transactions_matched_voucher_id_key'
    ) THEN
        ALTER TABLE public.bank_transactions
            ADD CONSTRAINT bank_transactions_matched_voucher_id_key UNIQUE (matched_voucher_id);
    END IF;
END $do$;

-- Known Chase accounts. A GL link already chosen in the UI is left alone.
UPDATE public.bank_accounts AS bank
SET gl_account_id = account.id,
    updated_at = CURRENT_TIMESTAMP::text
FROM public.accounts AS account
WHERE bank.gl_account_id IS NULL
  AND account.account_code = '1010'
  AND account.is_active = true
  AND (
      bank.last_four = '0519'
      OR lower(replace(replace(bank.account_name, '-', ''), ' ', '')) IN ('chasecheck', 'chasechecking')
  );

UPDATE public.bank_accounts AS bank
SET gl_account_id = account.id,
    updated_at = CURRENT_TIMESTAMP::text
FROM public.accounts AS account
WHERE bank.gl_account_id IS NULL
  AND account.account_code = '1020'
  AND account.is_active = true
  AND (
      bank.last_four = '6057'
      OR lower(replace(replace(bank.account_name, '-', ''), ' ', '')) IN ('chasesavings', 'chasesaving')
  );

INSERT INTO public.settings(key, value)
VALUES ('postgresql_0334_manual_journal_bank_voucher', 'complete')
ON CONFLICT (key) DO UPDATE SET value = excluded.value;

COMMIT;
