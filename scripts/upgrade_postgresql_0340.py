"""Apply and verify the talent pool tables."""
import argparse
from pathlib import Path

from upgrade_postgresql_0324 import ALLOWED_DATABASES, run


TABLES = (
    "talent_people",
    "talent_tags",
    "talent_person_tags",
    "talent_outreach_campaigns",
    "talent_outreach_logs",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", choices=sorted(ALLOWED_DATABASES), required=True)
    parser.add_argument("--container", default="invoice-tool-postgres")
    args = parser.parse_args()
    identity = run(args.container, args.database, sql="select current_database()")
    if identity.returncode or identity.stdout.strip() != args.database:
        print("database identity verification failed")
        return 1
    migration = Path(__file__).resolve().parents[1] / "migrations/postgresql/0340-talent-pool.sql"
    result = run(args.container, args.database, input_text=migration.read_text(encoding="utf-8"))
    if result.returncode:
        print(result.stderr.strip())
        return result.returncode
    verified = run(
        args.container,
        args.database,
        sql="""
        select count(*) from information_schema.tables
        where table_schema = 'public' and table_name in (
            'talent_people', 'talent_tags', 'talent_person_tags',
            'talent_outreach_campaigns', 'talent_outreach_logs'
        )
        """,
    )
    if verified.returncode or verified.stdout.strip() != "5":
        print("talent pool tables could not be verified")
        return 1
    print('{"status":"verified","migration":"0340","tables":5}')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
