"""Apply the service-order manual close / financial status migration (idempotent)."""
import argparse
import sys
from pathlib import Path

from upgrade_postgresql_0324 import ALLOWED_DATABASES, run


MIGRATION = Path(__file__).resolve().parents[1] / "migrations/postgresql/0338-service-order-financial-status.sql"

TRIGGERS = (
    "service_order_status_from_settlement",
    "service_order_status_from_invoice",
    "service_order_status_from_invoice_link",
    "service_order_status_after_reopen",
)


def verification_sql():
    names = ",".join("'%s'" % name for name in TRIGGERS)
    return """
        select
          (select count(*) from information_schema.columns
           where table_schema = 'public' and table_name = 'service_orders'
             and column_name in ('manual_close_reason', 'status_before_manual_close')),
          (select count(*) from pg_proc p join pg_namespace n on n.oid = p.pronamespace
           where n.nspname = 'public'
             and p.proname in ('refresh_service_order_financial_status',
                               'refresh_service_order_from_link',
                               'refresh_service_order_after_reopen')),
          (select count(*) from pg_trigger t join pg_class c on c.oid = t.tgrelid
           join pg_namespace n on n.oid = c.relnamespace
           where n.nspname = 'public' and not t.tgisinternal and t.tgname in (%s))
    """ % names


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=sorted(ALLOWED_DATABASES), required=True)
    parser.add_argument("--container", default="invoice-tool-postgres")
    args = parser.parse_args()
    identity = run(args.container, args.database, sql="select current_database()")
    if identity.returncode or identity.stdout.strip() != args.database:
        print("database identity verification failed", file=sys.stderr)
        return 1
    result = run(args.container, args.database, input_text=MIGRATION.read_text(encoding="utf-8"))
    if result.returncode:
        print(result.stderr.strip(), file=sys.stderr)
        return result.returncode
    verification = run(args.container, args.database, sql=verification_sql())
    if verification.returncode:
        print(verification.stderr.strip(), file=sys.stderr)
        return verification.returncode
    parts = verification.stdout.strip().split("|")
    expected = ["2", "3", str(len(TRIGGERS))]
    if parts != expected:
        print(
            "service-order financial status migration verification failed: %s"
            % verification.stdout.strip(),
            file=sys.stderr,
        )
        return 1
    print('{"status":"verified","migration":"0338","columns":2,"functions":3,"triggers":%d}' % len(TRIGGERS))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
