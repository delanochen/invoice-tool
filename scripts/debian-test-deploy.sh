#!/bin/sh
set -eu

APP_DIR="${INVOICE_TEST_DIR:-/opt/invoice-tool-test}"
STATE_DIR="${INVOICE_TEST_STATE_DIR:-/srv/invoice-tool-test}"
BACKUP_DIR="$STATE_DIR/backups"
LOCK_DIR="/run/invoice-tool-test-deploy.lock"
HEALTH_URL="${INVOICE_TEST_HEALTH_URL:-http://127.0.0.1:8089/}"
BRANCH="${INVOICE_TEST_BRANCH:-staging}"
DATABASE="invoice_test"

log() { printf '%s %s\n' "$(date -Is)" "$*"; }
cleanup() { rmdir "$LOCK_DIR" 2>/dev/null || true; }
compose() {
  docker compose -p invoice-tool-test -f "$APP_DIR/deploy/docker-compose.test.yml" "$@"
}
upgrade_schema() {
  python3 "$APP_DIR/scripts/upgrade_postgresql.py" --database "$DATABASE"
  for script in "$APP_DIR"/scripts/upgrade_postgresql_*.py; do
    python3 "$script" --database "$DATABASE"
  done
}
verify_runtime() {
  docker exec invoice-tool-test python -c '
import os, psycopg
url = os.environ.get("DATABASE_URL", "")
if not url.rstrip("/").split("/")[-1].split("?", 1)[0] == "invoice_test":
    raise SystemExit("test deployment is not configured for invoice_test")
with psycopg.connect(url, connect_timeout=10) as connection:
    database, role = connection.execute("select current_database(), current_user").fetchone()
    if database != "invoice_test" or role != "invoice_test":
        raise SystemExit("test database identity mismatch")
print("test database identity passed")
'
}
build_current_version() {
  APP_VERSION="$(tr -d '\r\n' < "$APP_DIR/VERSION")-test"
  export APP_VERSION
  compose up -d --build
}
# Dangling images only, plus build cache older than 72h. Never prune volumes.
prune_docker_artifacts() {
  docker image prune -f || log "WARN docker image prune failed"
  docker builder prune -f --filter until=72h || log "WARN docker builder prune failed"
}
ensure_tunnel_network() {
  sh "$APP_DIR/scripts/ensure_test_tunnel_network.sh" || log "WARN test tunnel network ensure failed"
}

trap cleanup EXIT INT TERM
mkdir "$LOCK_DIR" 2>/dev/null || { log "another test deployment is running"; exit 0; }
cd "$APP_DIR"
[ -f "$STATE_DIR/app.env" ] || { log "missing $STATE_DIR/app.env"; exit 1; }
mkdir -p "$BACKUP_DIR" "$STATE_DIR/data" "$STATE_DIR/shared-photos"
# 在任何 git reset 之前先修好隧道网络挂接：本脚本随后会用 git reset --hard 改写自身，
# shell 按字节偏移续读脚本，reset 之后的分支不保证执行，所以这一步必须前置。
ensure_tunnel_network

OLD_COMMIT="$(git rev-parse HEAD)"
git fetch --quiet origin "$BRANCH"
NEW_COMMIT="$(git rev-parse "origin/$BRANCH")"
if [ "$OLD_COMMIT" = "$NEW_COMMIT" ] && [ "$(docker inspect invoice-tool-test --format '{{.State.Running}}' 2>/dev/null || true)" = "true" ]; then
  if curl -fsS --max-time 5 "$HEALTH_URL" >/dev/null && verify_runtime; then
    log "already current and healthy: $OLD_COMMIT"
    exit 0
  fi
  log "current test container is unhealthy; rebuilding $NEW_COMMIT"
fi

log "deploying test commit $NEW_COMMIT"
python3 "$APP_DIR/scripts/backup_postgresql.py" --container invoice-tool-postgres \
  --database "$DATABASE" --output "$BACKUP_DIR/invoice-test-$(date +%Y%m%d-%H%M%S).dump"
git reset --hard "$NEW_COMMIT"
if upgrade_schema && build_current_version; then
  ensure_tunnel_network
  i=0
  while [ "$i" -lt 30 ]; do
    if curl -fsS --max-time 5 "$HEALTH_URL" >/dev/null && verify_runtime; then
      prune_docker_artifacts
      log "test deployment healthy: $NEW_COMMIT"
      exit 0
    fi
    i=$((i + 1))
    sleep 2
  done
fi

log "test deployment failed; rolling code back to $OLD_COMMIT"
git reset --hard "$OLD_COMMIT"
build_current_version
exit 1
