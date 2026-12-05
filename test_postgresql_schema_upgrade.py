"""v0.1.275 hotfix regression tests: PostgreSQL additive schema upgrade.

Production PostgreSQL stayed on the frozen 0252-compat baseline while v0.1.274
added report schema objects for SQLite inside app.init_db()
(service_report_workers.origin_address / trip_type, service_report_mileage_evidence).
PostgreSQL mode never runs init_db DDL, so every page loading existing report
workers (编辑 / 复制日报, 保存, 里程佐证) failed with a missing-column 500.

Covered here:
1. scripts/upgrade_postgresql.py state machine: baseline -> apply, upgraded ->
   no-op, everything else refuses; version-marker gate; single-transaction
   apply through docker exec psql (stubbed, never real Docker).
2. migrations/postgresql/0274-report-workers-trip.sql contract: additive-only,
   idempotent statements, bookkeeping rows matching the reviewed manifest.
3. debian-auto-deploy.sh wiring: the upgrade runs from the target checkout
   after backup/fetch (so newly shipped migrations exist) and before build;
   a failed upgrade restores the prior application checkout.
"""
import importlib.util
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

PROJECT_ROOT = Path(__file__).parent
MIGRATION = PROJECT_ROOT / "migrations/postgresql/0274-report-workers-trip.sql"
DEPLOY_SCRIPT = PROJECT_ROOT / "scripts/debian-auto-deploy.sh"

_spec = importlib.util.spec_from_file_location(
    "upgrade_postgresql", PROJECT_ROOT / "scripts/upgrade_postgresql.py"
)
upgrade_postgresql = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(upgrade_postgresql)

BASELINE_STATE = {
    "version": "0252-compat-v2",
    "workers": [
        "id", "report_id", "user_id", "driving_miles", "travel_mode",
        "travel_hours", "public_transport_hours", "work_description",
    ],
    "evidence": [],
}
UPGRADED_STATE = {
    "version": "0252-compat-v2",
    "workers": BASELINE_STATE["workers"] + ["origin_address", "trip_type"],
    "evidence": upgrade_postgresql.EVIDENCE_COLUMNS,
}


class ClassifyStateTests(unittest.TestCase):
    def test_baseline_state_requires_upgrade(self):
        self.assertEqual(upgrade_postgresql.classify(BASELINE_STATE), "baseline")

    def test_upgraded_state_is_noop(self):
        self.assertEqual(upgrade_postgresql.classify(UPGRADED_STATE), "upgraded")

    def test_unexpected_states_refuse(self):
        missing_table = dict(BASELINE_STATE, workers=BASELINE_STATE["workers"][:5])
        extra_column = dict(
            UPGRADED_STATE, workers=UPGRADED_STATE["workers"] + ["surprise"]
        )
        self.assertIsNone(upgrade_postgresql.classify(missing_table))
        self.assertIsNone(upgrade_postgresql.classify(extra_column))
        self.assertIsNone(upgrade_postgresql.classify(dict(UPGRADED_STATE, evidence=[])))


class UpgradeRunnerFlowTests(unittest.TestCase):
    """Drive main() with a stubbed subprocess.run emulating docker exec psql."""

    def run_runner(self, state_sequence, stdin_capture):
        captured = {"state_calls": 0}

        def fake_run(command, stdin=None, capture_output=True, text=True, encoding=None):
            joined = " ".join(command)
            if "-i" in command:  # single-transaction apply, schema fed on stdin
                stdin_capture["sql"] = stdin.read().decode("utf-8")
                return mock.Mock(returncode=0, stdout="", stderr="")
            if "invoice_schema_version" in joined:
                return mock.Mock(
                    returncode=0, stdout=state_sequence[0]["version"] + "\n", stderr=""
                )
            if "employee_payment_orders_source_key_active_idx" in joined:
                # Column read increments state_calls first; this probe describes
                # the same catalog snapshot.
                index = min(max(captured["state_calls"] - 1, 0), len(state_sequence) - 1)
                payment = state_sequence[index].get("payment_source_key", "absent")
                return mock.Mock(returncode=0, stdout=payment + "\n", stderr="")
            captured["state_calls"] += 1
            state = state_sequence[min(captured["state_calls"] - 1, len(state_sequence) - 1)]
            rows = [
                f"service_report_workers|{name}" for name in state["workers"]
            ] + [f"service_report_mileage_evidence|{name}" for name in state["evidence"]]
            return mock.Mock(
                returncode=0, stdout="\n".join(rows) + ("\n" if rows else ""), stderr=""
            )

        with mock.patch.object(upgrade_postgresql.subprocess, "run", side_effect=fake_run):
            with mock.patch.object(
                sys, "argv", ["upgrade_postgresql.py", "--database", "invoice"]
            ):
                return upgrade_postgresql.main()

    def test_baseline_applies_migration_and_verifies(self):
        stdin_capture = {}
        exit_code = self.run_runner([BASELINE_STATE, UPGRADED_STATE], stdin_capture)
        self.assertEqual(exit_code, 0)
        sql = stdin_capture["sql"]
        self.assertIn("ALTER TABLE service_report_workers", sql)
        self.assertIn("CREATE TABLE IF NOT EXISTS service_report_mileage_evidence", sql)

    def test_already_upgraded_is_noop(self):
        stdin_capture = {}
        exit_code = self.run_runner([UPGRADED_STATE], stdin_capture)
        self.assertEqual(exit_code, 0)
        self.assertNotIn("sql", stdin_capture)

    def test_post_0326_shape_is_noop(self):
        stdin_capture = {}
        exit_code = self.run_runner([_post_0326_state()], stdin_capture)
        self.assertEqual(exit_code, 0)
        self.assertNotIn("sql", stdin_capture)

    def test_version_marker_gate(self):
        stdin_capture = {}
        exit_code = self.run_runner(
            [dict(BASELINE_STATE, version="unknown-marker")], stdin_capture
        )
        self.assertEqual(exit_code, 1)
        self.assertNotIn("sql", stdin_capture)

    def test_unexpected_shape_refuses(self):
        stdin_capture = {}
        exit_code = self.run_runner(
            [dict(BASELINE_STATE, workers=BASELINE_STATE["workers"][:5])], stdin_capture
        )
        self.assertEqual(exit_code, 1)
        self.assertNotIn("sql", stdin_capture)


class MigrationSqlContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sql = MIGRATION.read_text(encoding="utf-8")

    def test_additive_columns_are_idempotent(self):
        self.assertIn(
            "ADD COLUMN IF NOT EXISTS origin_address text NOT NULL DEFAULT ''",
            self.sql,
        )
        self.assertIn(
            "ADD COLUMN IF NOT EXISTS trip_type text NOT NULL DEFAULT 'round_trip'",
            self.sql,
        )

    def test_evidence_table_matches_app_definition(self):
        self.assertIn("CREATE TABLE IF NOT EXISTS service_report_mileage_evidence", self.sql)
        self.assertIn("UNIQUE (report_id, worker_user_id)", self.sql)
        self.assertIn(
            "REFERENCES service_reports(id) ON DELETE CASCADE", self.sql
        )
        self.assertIn(
            "CREATE INDEX IF NOT EXISTS idx_sr_mileage_evidence_report", self.sql
        )

    def test_no_destructive_statements(self):
        # Strip comment lines before the keyword sweep so documentation inside
        # the file (e.g. "ON UPDATE NO ACTION") cannot trip the check.
        code_only = "\n".join(
            line for line in self.sql.splitlines() if not line.lstrip().startswith("--")
        ).lower()
        for keyword in ("drop ", "truncate ", "delete from", "alter type", "update set"):
            self.assertNotIn(keyword, code_only)

    def test_bookkeeping_rows_present_and_idempotent(self):
        self.assertIn("ON CONFLICT (table_name, cid) DO NOTHING", self.sql)
        self.assertIn("('service_report_workers', 8, 'origin_address'", self.sql)
        self.assertIn("('service_report_workers', 9, 'trip_type'", self.sql)
        for cid in range(15):
            self.assertIn(f"('service_report_mileage_evidence', {cid},", self.sql)


class DeployWiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.script = DEPLOY_SCRIPT.read_text(encoding="utf-8")

    def test_upgrade_runs_after_backup_and_target_checkout_before_build(self):
        backup_at = self.script.index('backup_database "$STAMP" || exit 1')
        fetch_at = self.script.index("git fetch --quiet origin main")
        checkout_at = self.script.index('git reset --hard "$NEW_COMMIT"')
        upgrade_at = self.script.index("if ! upgrade_postgresql_schema")
        build_at = self.script.index("if build_current_version")
        self.assertLess(backup_at, upgrade_at)
        self.assertLess(fetch_at, checkout_at)
        self.assertLess(checkout_at, upgrade_at)
        self.assertLess(upgrade_at, build_at)

    def test_postgresql_is_the_only_production_backend(self):
        self.assertIn('PostgreSQL is the only supported production backend', self.script)

    def test_upgrade_failure_aborts_deploy(self):
        self.assertIn("schema upgrade failed; restoring application checkout", self.script)




class Migration0313IdempotencyContractTests(unittest.TestCase):
    """0313 修订版本迁移必须能对「对象已存在」的库重复执行。

    快照库（tests/schema_postgresql.sql 建库）有 DDL 无 settings 标记行，
    升级脚本 schema_ready 判 False 后会重跑整份 SQL：裸 ADD GENERATED 会撞
    "sequence already exists"，裸 DROP CONSTRAINT pkey 会撞
    DependentObjectsStillExist（外键依赖主键索引），两者都直接中止部署。
    2026-10-17 测试环境部署失败回滚后补此契约。
    """

    @classmethod
    def setUpClass(cls):
        cls.sql = (
            PROJECT_ROOT
            / "migrations"
            / "postgresql"
            / "0313-customer-reimbursement-revisions.sql"
        ).read_text(encoding="utf-8")
        cls.code = "\n".join(
            line for line in cls.sql.splitlines()
            if not line.lstrip().startswith("--")
        )

    def test_every_ddl_uses_if_not_exists(self):
        for statement in re.findall(
            r"CREATE (?:TABLE|UNIQUE INDEX|INDEX)[^;]*", self.code
        ):
            self.assertIn("IF NOT EXISTS", statement, statement[:80])
        for statement in re.findall(r"ADD COLUMN[^;]*", self.code):
            self.assertIn("IF NOT EXISTS", statement, statement[:80])

    def test_identity_and_constraints_live_inside_do_guards(self):
        do_blocks = re.findall(r"DO \$\$.*?\$\$;", self.code, re.S)
        # 标识列 1 个 + 约束 4 个（series pkey / series FK / 两个 customer_reimbursements FK）
        self.assertEqual(len(do_blocks), 5)
        guarded = "\n".join(do_blocks)
        self.assertIn("attidentity = ''", guarded)
        self.assertEqual(guarded.count("IF NOT EXISTS"), 4)
        outside = re.sub(r"DO \$\$.*?\$\$;", "", self.code, flags=re.S)
        for keyword in (
            "ADD CONSTRAINT",
            "ADD GENERATED",
            "DROP CONSTRAINT",
            "DROP SEQUENCE",
        ):
            self.assertNotIn(keyword, outside, keyword + " 必须包在 DO 守卫块内")

    def test_bookkeeping_marker_is_idempotent(self):
        self.assertIn(
            "INSERT INTO settings(key,value)", self.code
        )
        self.assertIn(
            "'postgresql_0313_customer_reimbursement_revisions','complete'",
            self.code,
        )
        self.assertIn("ON CONFLICT (key) DO UPDATE SET value=excluded.value", self.code)


class NumberedUpgradeScriptWiringTests(unittest.TestCase):
    """Every scripts/upgrade_postgresql_NNNN.py must be accounted for by production deploy.

    v0.1.581 added upgrade_postgresql_0326.py but left upgrade_postgresql_schema()
    ending at 0325, so production never applied the migration. Runners whose
    allow-list is exactly invoice_test are named in a comment and must not be
    executed: calling them with the production database aborts the deploy.
    """

    INVOKE_LINE = (
        'python3 "$APP_DIR/scripts/{name}" --database "$PG_DATABASE" || return 1'
    )
    TEST_ONLY_LINE = "# invoice_test only, not invoked here: scripts/{name}"

    @classmethod
    def setUpClass(cls):
        cls.script = DEPLOY_SCRIPT.read_text(encoding="utf-8")
        match = re.search(
            r"upgrade_postgresql_schema\(\) \{(?P<body>.*?)\n\}",
            cls.script,
            re.S,
        )
        if not match:
            raise AssertionError("upgrade_postgresql_schema() not found")
        cls.body = match.group("body")

    def test_every_numbered_runner_is_invoked_or_explicitly_test_only(self):
        production = []
        test_only = []
        for path in sorted((PROJECT_ROOT / "scripts").glob("upgrade_postgresql_*.py")):
            number = re.fullmatch(r"upgrade_postgresql_(\d{4})\.py", path.name)
            if not number:
                continue
            allowed = _explicit_database_allowlist(path.read_text(encoding="utf-8"))
            if allowed == {"invoice_test"}:
                test_only.append(path.name)
            else:
                production.append((int(number.group(1)), path.name))

        self.assertTrue(production)
        self.assertIn("upgrade_postgresql_0326.py", [name for _, name in production])
        invoke_line = re.compile(
            r'python3 "\$APP_DIR/scripts/upgrade_postgresql_\d{4}\.py"'
            r' --database "\$PG_DATABASE" \|\| return 1'
        )
        invoked = [
            line.strip()
            for line in self.body.splitlines()
            if invoke_line.fullmatch(line.strip())
        ]
        expected = [
            self.INVOKE_LINE.format(name=name)
            for _, name in sorted(production)
        ]
        self.assertEqual(invoked, expected)

        for name in test_only:
            self.assertIn(self.TEST_ONLY_LINE.format(name=name), self.body)
            self.assertNotIn(self.INVOKE_LINE.format(name=name), self.body)

        test_deploy = (PROJECT_ROOT / "scripts" / "debian-test-deploy.sh").read_text(
            encoding="utf-8"
        )
        self.assertIn(
            'for script in "$APP_DIR"/scripts/upgrade_postgresql_*.py',
            test_deploy,
        )


def _strip_sql_comments(text):
    return "\n".join(
        line for line in text.splitlines() if not line.lstrip().startswith("--")
    )


def _table_columns(schema_sql, table):
    match = re.search(
        rf"CREATE TABLE public\.{re.escape(table)} \((.*?)\n\);",
        schema_sql,
        re.S,
    )
    if not match:
        raise AssertionError("schema snapshot is missing " + table)
    columns = []
    for raw in match.group(1).splitlines():
        line = raw.strip().rstrip(",")
        if not line:
            continue
        name = line.split()[0].strip('"')
        if name.upper() in {"CONSTRAINT", "PRIMARY", "UNIQUE", "CHECK", "FOREIGN", "EXCLUDE"}:
            continue
        columns.append(name)
    return columns


def _payment_source_key_shape(schema_sql):
    has_index = "employee_payment_orders_source_key_active_idx" in schema_sql
    has_constraint = "employee_payment_orders_source_key_key" in schema_sql
    if has_index and not has_constraint:
        window = schema_sql[schema_sql.index("employee_payment_orders_source_key_active_idx"):]
        window = window[:500]
        if "cancelled" in window and "rejected" in window:
            return "partial_active"
    if has_constraint and not has_index:
        return "full_unique"
    if not has_constraint and not has_index:
        return "absent"
    return "unexpected"


def _schema_snapshot():
    return (PROJECT_ROOT / "tests" / "schema_postgresql.sql").read_text(encoding="utf-8")


def _post_0326_state():
    """Catalog shape of a database that has already applied 0326."""
    return {
        "version": "0252-compat-v2",
        "workers": list(upgrade_postgresql.LATEST_WORKER_COLUMNS),
        "evidence": list(upgrade_postgresql.EVIDENCE_COLUMNS),
        "payment_source_key": "partial_active",
    }


def _snapshot_state():
    schema = _schema_snapshot()
    return {
        "version": "0252-compat-v2",
        "workers": _table_columns(schema, "service_report_workers"),
        "evidence": _table_columns(schema, "service_report_mileage_evidence"),
        "payment_source_key": _payment_source_key_shape(schema),
    }


class Post0326SchemaAcceptanceTests(unittest.TestCase):
    """The deploy gate must accept a database upgraded through the latest migration.

    v0.1.582 applied 0326, which added flight_rental_hours / flight_rental_miles
    and replaced UNIQUE(source_key) with the partial index
    employee_payment_orders_source_key_active_idx. The next deploy then refused
    that live catalog as an unknown 0252 shape and rolled the checkout back.
    """

    def test_latest_snapshot_is_an_upgraded_shape(self):
        state = _snapshot_state()
        self.assertEqual(state["payment_source_key"], "partial_active")
        self.assertEqual(state["workers"], list(upgrade_postgresql.LATEST_WORKER_COLUMNS))
        self.assertIn("flight_rental_hours", state["workers"])
        self.assertIn("flight_rental_miles", state["workers"])
        self.assertIn(tuple(state["evidence"]), upgrade_postgresql.ACCEPTED_EVIDENCE_COLUMN_SETS)
        self.assertEqual(upgrade_postgresql.classify(state), "upgraded")

    def test_pre_0326_full_unique_constraint_stays_upgraded(self):
        state = dict(UPGRADED_STATE, payment_source_key="full_unique")
        self.assertEqual(upgrade_postgresql.classify(state), "upgraded")
        self.assertEqual(
            upgrade_postgresql.classify(dict(UPGRADED_STATE, payment_source_key="absent")),
            "upgraded",
        )

    def test_unknown_source_key_shape_refuses(self):
        state = dict(_post_0326_state(), payment_source_key="unexpected")
        self.assertIsNone(upgrade_postgresql.classify(state))
        both = dict(_post_0326_state(), payment_source_key="both")
        self.assertIsNone(upgrade_postgresql.classify(both))

    def test_migration_column_and_constraint_changes_are_known(self):
        """Every watched ADD COLUMN / source_key change is part of an accepted shape."""
        directory = PROJECT_ROOT / "migrations" / "postgresql"
        worker_columns = list(upgrade_postgresql.BASELINE_WORKER_COLUMNS)
        evidence_columns = list(upgrade_postgresql.EVIDENCE_COLUMNS)
        saw_partial_index = False
        saw_constraint_drop = False
        for path in sorted(directory.glob("*.sql")):
            if path.name.startswith("0252"):
                continue
            sql = _strip_sql_comments(path.read_text(encoding="utf-8"))
            worker_columns.extend(upgrade_postgresql.additive_columns(sql, "service_report_workers"))
            evidence_columns.extend(
                upgrade_postgresql.additive_columns(sql, "service_report_mileage_evidence")
            )
            if "employee_payment_orders_source_key_active_idx" in sql and "CREATE UNIQUE INDEX" in sql.upper():
                self.assertIn("cancelled", sql)
                self.assertIn("rejected", sql)
                saw_partial_index = True
            if "DROP CONSTRAINT" in sql.upper() and "employee_payment_orders_source_key_key" in sql:
                self.assertIn("IF EXISTS", sql.upper())
                saw_constraint_drop = True
        self.assertTrue(saw_partial_index)
        self.assertTrue(saw_constraint_drop)
        self.assertEqual(worker_columns, list(upgrade_postgresql.LATEST_WORKER_COLUMNS))
        self.assertEqual(worker_columns, _snapshot_state()["workers"])
        self.assertIn(tuple(evidence_columns), upgrade_postgresql.ACCEPTED_EVIDENCE_COLUMN_SETS)
        self.assertEqual(evidence_columns, _snapshot_state()["evidence"])
        self.assertIn("partial_active", upgrade_postgresql.KNOWN_PAYMENT_SOURCE_KEY_SHAPES)
        self.assertIn("full_unique", upgrade_postgresql.KNOWN_PAYMENT_SOURCE_KEY_SHAPES)
        probe = upgrade_postgresql.PAYMENT_SOURCE_KEY_SQL
        self.assertIn("employee_payment_orders_source_key_active_idx", probe)
        self.assertIn("employee_payment_orders_source_key_key", probe)
        self.assertIn("cancelled", probe)
        self.assertIn("rejected", probe)
        accepted = upgrade_postgresql.classify({
            "version": "0252-compat-v2",
            "workers": worker_columns,
            "evidence": evidence_columns,
            "payment_source_key": "partial_active",
        })
        self.assertEqual(accepted, "upgraded")


class UpgradeChainIdempotencyTests(unittest.TestCase):
    """Re-running the deploy chain on a database already at 0326 must pass."""

    def test_0326_runner_skips_ddl_when_already_applied(self):
        import importlib.util
        module_path = PROJECT_ROOT / "scripts" / "upgrade_postgresql_0326.py"
        spec = importlib.util.spec_from_file_location("upgrade_postgresql_0326_idem", module_path)
        upgrade = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        spec.loader.exec_module(upgrade)
        calls = []

        def fake_run(container, database, *, sql=None, input_text=None):
            calls.append({"sql": sql, "input_text": input_text})
            if sql and "current_database" in sql:
                return mock.Mock(returncode=0, stdout="invoice_production\n", stderr="")
            if sql and "flight_rental_hours" in sql:
                return mock.Mock(returncode=0, stdout="1\n", stderr="")
            return mock.Mock(returncode=1, stdout="", stderr="unexpected probe")

        with mock.patch.object(upgrade, "run", side_effect=fake_run):
            with mock.patch.object(sys, "argv", ["upgrade_postgresql_0326.py", "--database", "invoice_production"]):
                exit_code = upgrade.main()
        self.assertEqual(exit_code, 0)
        self.assertTrue(all(call["input_text"] is None for call in calls))
        self.assertIn("employee_payment_orders_source_key_active_idx", calls[1]["sql"])
        self.assertIn("employee_payment_orders_source_key_key", calls[1]["sql"])

    def test_0326_runner_applies_sql_when_shape_is_missing(self):
        import importlib.util
        module_path = PROJECT_ROOT / "scripts" / "upgrade_postgresql_0326.py"
        spec = importlib.util.spec_from_file_location("upgrade_postgresql_0326_apply", module_path)
        upgrade = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(PROJECT_ROOT / "scripts"))
        spec.loader.exec_module(upgrade)
        applied = {}

        def fake_run(container, database, *, sql=None, input_text=None):
            if sql and "current_database" in sql:
                return mock.Mock(returncode=0, stdout="invoice_test\n", stderr="")
            if sql and "flight_rental_hours" in sql:
                return mock.Mock(returncode=0, stdout="0\n", stderr="")
            applied["sql"] = input_text
            return mock.Mock(returncode=0, stdout="", stderr="")

        with mock.patch.object(upgrade, "run", side_effect=fake_run):
            with mock.patch.object(sys, "argv", ["upgrade_postgresql_0326.py", "--database", "invoice_test"]):
                exit_code = upgrade.main()
        self.assertEqual(exit_code, 0)
        self.assertIn("employee_payment_orders_source_key_active_idx", applied["sql"])
        self.assertIn("DROP CONSTRAINT IF EXISTS employee_payment_orders_source_key_key", applied["sql"])

    def test_numbered_runners_reapply_without_unguarded_ddl(self):
        script = (PROJECT_ROOT / "scripts" / "debian-auto-deploy.sh").read_text(encoding="utf-8")
        body = re.search(r"upgrade_postgresql_schema\(\) \{(?P<body>.*?)\n\}", script, re.S).group("body")
        names = re.findall(r"scripts/(upgrade_postgresql_\d{4}\.py)", body)
        self.assertIn("upgrade_postgresql_0326.py", names)
        for name in names:
            source = (PROJECT_ROOT / "scripts" / name).read_text(encoding="utf-8")
            if any(token in source for token in ("already_upgraded", "schema_ready", "def ready(")):
                continue
            migration = re.search(r"migrations/postgresql/([0-9]{4}-[^'\"\s]+\.sql)", source)
            self.assertIsNotNone(migration, name)
            sql = _strip_sql_comments(
                (PROJECT_ROOT / "migrations" / "postgresql" / migration.group(1)).read_text(encoding="utf-8")
            )
            outside = re.sub(r"DO \$\$.*?\$\$;", "", sql, flags=re.S)
            for statement in re.findall(r"(?:CREATE|ALTER)\b[^;]*;", outside, re.I | re.S):
                upper = statement.upper()
                if upper.startswith("CREATE") or "CREATE " in upper[:40]:
                    self.assertIn("IF NOT EXISTS", upper, name + ": " + statement[:80])
                if "ADD COLUMN" in upper:
                    self.assertIn("IF NOT EXISTS", upper, name + ": " + statement[:80])
                if "DROP CONSTRAINT" in upper:
                    self.assertIn("IF EXISTS", upper, name + ": " + statement[:80])
                if "ADD CONSTRAINT" in upper:
                    constraint = re.search(r"ADD CONSTRAINT\s+(\w+)", statement, re.I).group(1)
                    self.assertIn(
                        "DROP CONSTRAINT IF EXISTS " + constraint.upper(),
                        sql.upper(),
                        name + " adds " + constraint + " without a matching drop",
                    )


def _explicit_database_allowlist(source):
    """Databases named by ALLOWED_DATABASES or argparse choices, else None."""
    match = re.search(
        r"ALLOWED_DATABASES\s*=\s*(\{[^}]*\}|\([^)]*\))",
        source,
    )
    if not match:
        match = re.search(r"choices\s*=\s*(\[[^\]]*\])", source)
    if not match:
        return None
    return set(re.findall(r"['\"]([A-Za-z0-9_]+)['\"]", match.group(1)))


if __name__ == "__main__":
    unittest.main()
