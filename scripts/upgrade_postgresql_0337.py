"""Apply the manufacturer warranty information migration (idempotent)."""
import argparse
import sys
from pathlib import Path

from upgrade_postgresql_0324 import ALLOWED_DATABASES, run


MIGRATION = Path(__file__).resolve().parents[1] / "migrations/postgresql/0337-manufacturer-warranty-info.sql"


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
    verification = run(args.container, args.database, sql="""
        select
          (select count(*) from information_schema.columns
           where table_schema = 'public' and table_name = 'manufacturers'
             and column_name in ('warranty_years', 'warranty_info', 'notes')),
          count(*) filter (where warranty_years = 5 and
            (name ilike '%宁德时代%' or name ilike '%阳光%' or name ilike '%比亚迪%'
             or name_en ilike '%CATL%' or name_en ilike '%Sungrow%' or name_en ilike '%BYD%')),
          count(*) filter (where warranty_info = 'Qiu Huaming' and
            (name ilike '%宁德时代%' or name_en ilike '%CATL%'))
        from public.manufacturers
    """)
    if verification.returncode:
        print(verification.stderr.strip(), file=sys.stderr)
        return verification.returncode
    parts = verification.stdout.strip().split('|')
    if len(parts) != 3 or parts[0] != '3':
        print(f"manufacturer migration verification failed: {verification.stdout.strip()}", file=sys.stderr)
        return 1
    print(f'{{"status":"verified","migration":"0337","columns":{parts[0]},"five_year_manufacturers":{parts[1]},"catl_warranty_info":{parts[2]}}}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
