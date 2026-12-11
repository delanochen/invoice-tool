-- 0333: US GAAP / construction chart of accounts.
-- Additive only. Existing account codes are never renamed, retyped, or deleted.
-- Contra accounts (accumulated depreciation, owner's draw) need a normal balance
-- opposite their category, so the original same-side check is replaced.
BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE public.accounts
    ADD COLUMN IF NOT EXISTS is_contra boolean NOT NULL DEFAULT false;

DO $do$
DECLARE constraint_name text;
BEGIN
    FOR constraint_name IN
        SELECT con.conname
        FROM pg_constraint con
        JOIN pg_class rel ON rel.oid = con.conrelid
        JOIN pg_namespace nsp ON nsp.oid = rel.relnamespace
        WHERE nsp.nspname = 'public'
          AND rel.relname = 'accounts'
          AND con.contype = 'c'
          AND pg_get_constraintdef(con.oid) ILIKE '%account_type%'
          AND pg_get_constraintdef(con.oid) ILIKE '%normal_balance%'
    LOOP
        EXECUTE format('ALTER TABLE public.accounts DROP CONSTRAINT %I', constraint_name);
    END LOOP;
    ALTER TABLE public.accounts
        ADD CONSTRAINT accounts_normal_side_check CHECK (
            (NOT is_contra AND (
                (account_type IN ('asset', 'expense') AND normal_balance = 'debit')
                OR (account_type IN ('liability', 'equity', 'revenue') AND normal_balance = 'credit')
            ))
            OR (is_contra AND (
                (account_type IN ('asset', 'expense') AND normal_balance = 'credit')
                OR (account_type IN ('liability', 'equity', 'revenue') AND normal_balance = 'debit')
            ))
        );
END $do$;

INSERT INTO public.accounts (account_code, account_name, account_type, normal_balance, is_system, is_contra)
VALUES
    ('1010', 'Chase Business Checking（大通商业银行支票 0519）', 'asset', 'debit', true, false),
    ('1020', 'Chase Business Savings（大通商业银行储蓄 6057）', 'asset', 'debit', true, false),
    ('1150', 'Costs in Excess of Billings（未开票工程成本）', 'asset', 'debit', true, false),
    ('1300', 'Prepaid Expenses & Deposits（预付费用与押金）', 'asset', 'debit', true, false),
    ('1500', 'Tools, Equipment & Vehicles（工具、设备与车辆）', 'asset', 'debit', true, false),
    ('1590', 'Accumulated Depreciation（累计折旧）', 'asset', 'credit', true, true),
    ('2010', 'Accounts Payable（应付账款·供应商与分包商）', 'liability', 'credit', true, false),
    ('2020', 'Credit Card Payable（信用卡应付款）', 'liability', 'credit', true, false),
    ('2050', 'Payroll Tax & Withholding Liabilities（工资税与代扣负债）', 'liability', 'credit', true, false),
    ('2250', 'Billings in Excess of Costs（超额开票）', 'liability', 'credit', true, false),
    ('2500', 'Notes & Loans Payable（借款与应付票据）', 'liability', 'credit', true, false),
    ('3100', 'Owner''s Contribution（业主注资/垫付）', 'equity', 'credit', true, false),
    ('3200', 'Owner''s Draw（业主提款）', 'equity', 'debit', true, true),
    ('3300', 'Retained Earnings（留存收益）', 'equity', 'credit', true, false),
    ('4100', 'Equipment & Material Reimbursement Revenue（设备与材料报销收入）', 'revenue', 'credit', true, false),
    ('4900', 'Interest & Other Income（利息及其他收入）', 'revenue', 'credit', true, false),
    ('5010', 'Direct Subcontractor Labor（1099 分包人工）', 'expense', 'debit', true, false),
    ('5020', 'Direct W-2 Field Labor（一线员工工资）', 'expense', 'debit', true, false),
    ('5030', 'Direct Job Materials & Supplies（项目材料耗材）', 'expense', 'debit', true, false),
    ('5040', 'Equipment Rental & Jobsite Costs（设备租赁与现场费用）', 'expense', 'debit', true, false),
    ('5050', 'Jobsite Travel, Lodging & Per Diem（项目差旅住宿）', 'expense', 'debit', true, false),
    ('6010', 'Admin Salaries & Wages（管理人员工资）', 'expense', 'debit', true, false),
    ('6020', 'Payroll Taxes & Benefits（工资税与员工福利）', 'expense', 'debit', true, false),
    ('6100', 'Professional Fees（律师、会计师与设立费）', 'expense', 'debit', true, false),
    ('6200', 'Business Insurance & Bonding（商业保险与保函）', 'expense', 'debit', true, false),
    ('6300', 'Software, Cloud & Subscriptions（软件、云服务与订阅）', 'expense', 'debit', true, false),
    ('6400', 'Licenses, Permits & Regulatory Fees（执照、许可与规费）', 'expense', 'debit', true, false),
    ('6500', 'Office, Rent & Utilities（办公、租金与公用事业）', 'expense', 'debit', true, false),
    ('6600', 'Telephone & Internet（电话与网络）', 'expense', 'debit', true, false),
    ('6700', 'Vehicle Fuel, Repairs & Maintenance（车辆油费、维修与保养）', 'expense', 'debit', true, false),
    ('6800', 'Training & Certifications（培训与资质认证）', 'expense', 'debit', true, false),
    ('6900', 'Meals, Postage & Misc Operating Expense（餐费、邮寄与杂项营业费用）', 'expense', 'debit', true, false),
    ('6950', 'Depreciation Expense（折旧费用）', 'expense', 'debit', true, false)
ON CONFLICT (account_code) DO NOTHING;

-- Correct the known Chase checking mask only when it is still the old value.
-- Any other last-4, including one already edited in the UI, is left alone.
UPDATE public.bank_accounts
SET last_four = '0519',
    updated_at = CURRENT_TIMESTAMP::text
WHERE last_four = '2909'
  AND lower(account_name) IN ('chase-check', 'chase check', 'chase-checking');

INSERT INTO public.settings(key, value)
VALUES ('postgresql_0333_gaap_chart_of_accounts', 'complete')
ON CONFLICT (key) DO UPDATE SET value = excluded.value;

COMMIT;
