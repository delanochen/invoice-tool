"""Apply cancelled-slip payroll keys and flight rental columns (idempotent).

A database that already has both flight-rental columns and the partial unique
index (old UNIQUE(source_key) constraint gone) is left untouched. Re-running
the deploy chain after 0326 therefore does not take the migration lock.
"""
import argparse
import sys
from pathlib import Path

from upgrade_postgresql_0324 import ALLOWED_DATABASES, run


MIGRATION = Path(__file__).resolve().parents[1] / "migrations/postgresql/0326-payroll-cancelled-source-and-flight-rental.sql"
READY_SQL = (
    "select case when "
    "(select count(*) from information_schema.columns "
    "where table_schema='public' and table_name='service_report_workers' "
    "and column_name in ('flight_rental_hours','flight_rental_miles')) = 2 "
    "and exists (select 1 from pg_indexes where schemaname='public' "
    "and indexname='employee_payment_orders_source_key_active_idx' "
    "and indexdef ilike '%cancelled%' and indexdef ilike '%rejected%') "
    "and not exists (select 1 from pg_constraint "
    "where conname='employee_payment_orders_source_key_key' "
    "and conrelid = to_regclass('public.employee_payment_orders')) "
    "then 1 else 0 end"
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=sorted(ALLOWED_DATABASES), required=True)
    parser.add_argument("--container", default="invoice-tool-postgres")
    args = parser.parse_args()
    identity = run(args.container, args.database, sql="select current_database()")
    if identity.returncode or identity.stdout.strip() != args.database:
        print("database identity verification failed", file=sys.stderr)
        return 1
    ready = run(args.container, args.database, sql=READY_SQL)
    if ready.returncode:
        print(ready.stderr.strip(), file=sys.stderr)
        return 1
    if ready.stdout.strip() == "1":
        print('{"status":"already_upgraded","migration":"0326"}')
        return 0
    result = run(args.container, args.database, input_text=MIGRATION.read_text(encoding="utf-8"))
    if result.returncode:
        print(result.stderr.strip(), file=sys.stderr)
    return result.returncode


if __name__ == "__main__":
    raise SystemExit(main())
