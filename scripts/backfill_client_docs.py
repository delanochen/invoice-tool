"""Copy existing contract attachments into 客户往来文档.

Non-destructive and idempotent: original contract files and download URLs stay
unchanged. Re-running skips attachments already linked by
source_contract_attachment_id.

The 客户往来文档 page also runs this backfill on open, so a separate CLI run is
optional after the 0335 schema migration.

Usage:
    python3 scripts/backfill_client_docs.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def main():
    os.environ.setdefault(
        "REQUIRE_DATA_DIRECTORY_IDENTITY",
        os.environ.get("REQUIRE_DATA_DIRECTORY_IDENTITY", "0"),
    )
    import app as app_module

    with app_module.app.app_context():
        result = app_module._client_docs_service.backfill_contract_attachments()
        app_module.db().commit()
    print(result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
