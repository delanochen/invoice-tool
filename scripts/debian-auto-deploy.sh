#!/bin/sh
set -eu

APP_DIR="${INVOICE_TOOL_DIR:-/opt/invoice-tool}"
STATE_DIR="${INVOICE_TOOL_STATE_DIR:-/srv/invoice-tool}"
BACKUP_DIR="${INVOICE_TOOL_BACKUP_DIR:-$STATE_DIR/backups}"
LOCK_DIR="/run/invoice-tool-auto-deploy.lock"
HEALTH_URL="${INVOICE_TOOL_HEALTH_URL:-http://127.0.0.1:8088/}"

log() { printf '%s %s\n' "$(date -Is)" "$*"; }
cleanup() { rmdir "$LOCK_DIR" 2>/dev/null || true; }
# Absolute path to this script, resolved before any cd, so the post-checkout
# restart always re-executes the freshly pulled copy.
deploy_script_path() {
  resolved="$(readlink -f -- "$0" 2>/dev/null)" || resolved=""
  [ -n "$resolved" ] || resolved="$0"
  printf '%s\n' "$resolved"
}
env_value() {
  key="$1"
  if [ -f "$APP_DIR/.env" ]; then
    sed -n "s/^[[:space:]]*\(export[[:space:]]\+\)\?${key}[[:space:]]*=[[:space:]]*//p" "$APP_DIR/.env" |
      tail -n 1 | sed -e 's/[[:space:]]*#.*$//' -e 's/^"\(.*\)"$/\1/' -e "s/^'\(.*\)'$/\1/"
  fi
}
effective_data_dir() {
  if [ -n "${DATA_HOST_DIR:-}" ]; then
    printf '%s\n' "$DATA_HOST_DIR"
    return
  fi
  value="$(env_value DATA_HOST_DIR)"
  if [ -n "$value" ]; then
    printf '%s\n' "$value"
  else
    compose_value="$(sed -n 's/.*${DATA_HOST_DIR:-\([^}]*\)}:.*/\1/p' "$APP_DIR/docker-compose.yml" 2>/dev/null | head -n 1)"
    if [ -n "$compose_value" ]; then
      printf '%s\n' "$compose_value"
    else
      printf '%s\n' '/srv/invoice-tool/data'
    fi
  fi
}
configure_database_backend() {
  backend="${INVOICE_DATABASE_BACKEND:-$(env_value INVOICE_DATABASE_BACKEND)}"
  backend="${backend:-postgresql}"
  [ "$backend" = "postgresql" ] || { log "error: PostgreSQL is the only supported production backend"; return 1; }
  if ! docker exec invoice-tool python -c 'import os,sys; sys.exit(0 if os.environ.get("DATABASE_URL", "").startswith(("postgresql://", "postgres://")) else 1)'; then
    log "error: running application is not configured for PostgreSQL"
    return 1
  fi
  PG_DATABASE="${POSTGRES_DATABASE:-$(env_value POSTGRES_DATABASE)}"
  [ -n "$PG_DATABASE" ] || { log "error: PostgreSQL database name is required"; return 1; }
  [ -f "$APP_DIR/deploy/docker-compose.postgresql.yml" ] || return 1
  python3 "$APP_DIR/scripts/check_postgresql_runtime.py" --database "$PG_DATABASE" || return 1
}
compose() {
  docker compose -f "$APP_DIR/docker-compose.yml" -f "$APP_DIR/deploy/docker-compose.postgresql.yml" "$@"
}
normalize_path() {
  path="$1"
  [ -n "$path" ] || return 1
  case "$path" in
    /*) ;;
    *) path="$APP_DIR/$path" ;;
  esac
  [ -e "$path" ] || return 1
  normalized="$(readlink -f -- "$path" 2>/dev/null)" || return 1
  [ -n "$normalized" ] || return 1
  printf '%s\n' "$normalized"
}
running_data_source() {
  mounts="$1"
  match="$(printf '%s\n' "$mounts" | awk -F '\t' '
    $1 == "/app/data" {
      count++
      if (count == 1) {
        print $2 "\t" $3
      }
    }
    END {
      if (count != 1) {
        exit 1
      }
    }')" || return 1
  mount_type="$(printf '%s\n' "$match" | awk -F '\t' '{print $1}')"
  source="$(printf '%s\n' "$match" | cut -f 2-)"
  [ "$mount_type" = "bind" ] || return 1
  [ -n "$source" ] || return 1
  printf '%s\n' "$source"
}
prepare_database_for_deploy() {
  effective_dir="$(effective_data_dir)"
  expected_dir="$(normalize_path "$effective_dir")" || {
    log "error: effective DATA_HOST_DIR cannot be normalized: ${effective_dir:-missing}"
    return 1
  }
  allowed_dir="$(normalize_path "$STATE_DIR/data")" || {
    log "error: Debian data directory cannot be normalized: $STATE_DIR/data"
    return 1
  }
  if [ "$expected_dir" != "$allowed_dir" ]; then
    log "error: DATA_HOST_DIR is outside the Debian data directory: $expected_dir != $allowed_dir"
    return 1
  fi
  if [ "$(docker inspect invoice-tool --format '{{.State.Running}}' 2>/dev/null || true)" != "true" ]; then
    log "error: invoice-tool container is missing or not running"
    return 1
  fi
  mounts="$(docker inspect invoice-tool \
    --format '{{range .Mounts}}{{printf "%s\t%s\t%s\n" .Destination .Type .Source}}{{end}}' \
    2>/dev/null)" || {
    log "error: unable to inspect the running invoice-tool container"
    return 1
  }
  actual_dir="$(running_data_source "$mounts")" || {
    log "error: running invoice-tool container has no unique bind mount at /app/data"
    return 1
  }
  actual_dir="$(normalize_path "$actual_dir")" || {
    log "error: actual /app/data source cannot be normalized"
    return 1
  }
  if [ "$actual_dir" != "$expected_dir" ] || [ "$actual_dir" != "$allowed_dir" ]; then
    log "error: actual /app/data source mismatch: $actual_dir"
    return 1
  fi
  return 0
}
backup_database() {
  stamp="$1"
  python3 "$APP_DIR/scripts/backup_postgresql.py" --container invoice-tool-postgres \
    --database "$PG_DATABASE" --output "$BACKUP_DIR/invoices-$stamp.dump"
}
upgrade_postgresql_schema() {
  # Additive, idempotent schema upgrade for PostgreSQL. Runs on EVERY deploy
  # attempt (before the "already current" shortcut) so a code release that
  # needs new schema objects is never deployed ahead of its schema: the very
  # next timer run after the upgrade lands applies it, even if that run has
  # nothing new to pull. Failure aborts the deploy; the database keeps the
  # verified 0252 baseline (psql runs in a single transaction).
  python3 "$APP_DIR/scripts/upgrade_postgresql.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0281.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0282.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0283.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0284.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0285.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0286.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0287.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0288.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0289.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0290.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0291.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0292.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0293.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0294.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0295.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0296.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0297.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0298.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0299.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0300.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0301.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0302.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0303.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0304.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0305.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0306.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0307.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0308.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0309.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0310.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0311.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0312.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0313.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0316.py" --database "$PG_DATABASE" || return 1
  # invoice_test only, not invoked here: scripts/upgrade_postgresql_0318.py
  # invoice_test only, not invoked here: scripts/upgrade_postgresql_0319.py
  python3 "$APP_DIR/scripts/upgrade_postgresql_0320.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0321.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0322.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0323.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0324.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0325.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0326.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0327.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0328.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0329.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0330.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0331.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0332.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0333.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0334.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0335.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0337.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0338.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0339.py" --database "$PG_DATABASE" || return 1
  python3 "$APP_DIR/scripts/upgrade_postgresql_0340.py" --database "$PG_DATABASE" || return 1
  template="$(effective_data_dir)/report-templates/chiller_service_report.xlsx"
  if [ ! -r "$template" ] || ! python3 -m zipfile -t "$template" >/dev/null; then
    log "private chiller report template is missing, unreadable or invalid"
    return 1
  fi
  python3 "$APP_DIR/scripts/upgrade_postgresql_0336.py" --database "$PG_DATABASE" || return 1
}
build_current_version() {
  APP_VERSION="$(tr -d '\r\n' < VERSION)"
  if ! printf '%s' "$APP_VERSION" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then
    log "invalid release VERSION: $APP_VERSION"
    return 1
  fi
  export APP_VERSION
  # 只更新应用服务：cloudflared 一旦被重建，隧道要重新握手（几秒内公网 502/503），
  # 且会丢掉测试网络挂接。用 --no-deps 把隧道容器排除在发版之外。
  compose up -d --build --no-deps invoice-tool photo-worker
}
# Dangling images only, plus build cache older than 72h.
# Do not pass --all. Never prune volumes or run system prune.
prune_docker_artifacts() {
  docker image prune -f || log "WARN docker image prune failed"
  docker builder prune -f --filter until=72h || log "WARN docker builder prune failed"
}
disk_preflight() {
  DISK_ACTION=ok
  report="$(python3 "$APP_DIR/scripts/disk_preflight.py" || true)"
  parsed="$(printf '%s\n' "$report" | sed -n 's/^action=//p' | tail -n 1)"
  case "$parsed" in
    ok|prune|skip) DISK_ACTION="$parsed" ;;
    *)
      log "WARN disk preflight returned no action; continuing"
      DISK_ACTION=ok
      ;;
  esac
}
export_offsite_settings() {
  if [ -z "${OFFSITE_RCLONE_REMOTE:-}" ]; then
    OFFSITE_RCLONE_REMOTE="$(env_value OFFSITE_RCLONE_REMOTE)"
  fi
  if [ -z "${OFFSITE_FOLDER:-}" ]; then
    OFFSITE_FOLDER="$(env_value OFFSITE_FOLDER)"
  fi
  if [ -z "${OFFSITE_RETENTION_DAYS:-}" ]; then
    OFFSITE_RETENTION_DAYS="$(env_value OFFSITE_RETENTION_DAYS)"
  fi
  : "${OFFSITE_RCLONE_REMOTE:=gdrive-backup}"
  : "${OFFSITE_FOLDER:=Prasinos-DB-Backups}"
  : "${OFFSITE_RETENTION_DAYS:=365}"
  export OFFSITE_RCLONE_REMOTE OFFSITE_FOLDER OFFSITE_RETENTION_DAYS
}
retain_local_backups() {
  python3 "$APP_DIR/scripts/prune_local_backups.py" --backup-dir "$BACKUP_DIR" \
    || log "WARN local backup retention failed; deploy continues"
}
copy_offsite_backup() {
  export_offsite_settings
  python3 "$APP_DIR/scripts/offsite_backup_rclone.py" --backup-dir "$BACKUP_DIR" \
    || log "WARN offsite backup failed; deploy continues"
}
# Schema upgrade, build, health gate and rollback. Shared by the first pass and
# by the post-checkout restart so both paths behave identically.
deploy_and_verify() {
  if ! upgrade_postgresql_schema; then
    log "schema upgrade failed; restoring application checkout to $OLD_COMMIT"
    git reset --hard "$OLD_COMMIT"
    exit 1
  fi
  if build_current_version && wait_ok=0; then
    i=0
    while [ "$i" -lt 30 ]; do
      if curl -fsS --max-time 5 "$HEALTH_URL" >/dev/null; then
        if python3 "$APP_DIR/scripts/check_postgresql_runtime.py" --database "$PG_DATABASE"; then
          wait_ok=1; break
        fi
      fi
      i=$((i + 1)); sleep 2
    done
    [ "$wait_ok" -eq 1 ] && {
      prune_docker_artifacts
      log "deployment healthy"
      exit 0
    }
  fi
  log "deployment failed; rolling back to $OLD_COMMIT"
  git reset --hard "$OLD_COMMIT"
  build_current_version
  exit 1
}
trap cleanup EXIT INT TERM

if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  log "another deployment is already running"
  exit 0
fi

# Resolved before any cd so the post-checkout restart re-executes the pulled copy.
SCRIPT_PATH="$(deploy_script_path)"

# Restart path: git took the checkout to a new commit and replaced this script
# with a version that has extra schema steps. The backup is already taken by the
# previous pass, so resume straight at the upgrade/build gate.
if [ "${INVOICE_TOOL_DEPLOY_RESUMED:-0}" = "1" ]; then
  cd "$APP_DIR"
  OLD_COMMIT="${INVOICE_TOOL_DEPLOY_OLD_COMMIT:?resumed deploy requires INVOICE_TOOL_DEPLOY_OLD_COMMIT}"
  NEW_COMMIT="$(git rev-parse HEAD)"
  log "resumed deploy of $NEW_COMMIT with the updated script (previous $OLD_COMMIT)"
  configure_database_backend || exit 1
  deploy_and_verify
fi

cd "$APP_DIR"
mkdir -p "$BACKUP_DIR"
# Non-root free space on / and the Docker data directory. Below 5 GiB, prune
# dangling images and builder cache older than 72h. Below 1 GiB after that,
# skip backup, build, and deploy so the running app stays up.
disk_preflight
if [ "$DISK_ACTION" = "prune" ] || [ "$DISK_ACTION" = "skip" ]; then
  if [ "$DISK_ACTION" = "skip" ]; then
    log "ERROR DISK SPACE: free space is below 1 GiB; running safe docker prune before deciding whether deploy can continue (dangling images and builder cache older than 72h; volumes are not pruned)"
  else
    log "WARNING DISK SPACE: free space is below 5 GiB; running safe docker prune (dangling images and builder cache older than 72h; volumes are not pruned)"
  fi
  prune_docker_artifacts
  python3 "$APP_DIR/scripts/prune_local_backups.py" --backup-dir "$BACKUP_DIR" --force \
    || log "WARN local backup retention failed; deploy continues"
  if [ "$DISK_ACTION" = "skip" ]; then
    disk_preflight
    if [ "$DISK_ACTION" = "skip" ]; then
      log "ERROR DISK SPACE: free space is still below 1 GiB after safe prune; skipping backup, build, and deploy. The running application is left unchanged."
      exit 0
    fi
    log "disk space is back above 1 GiB after safe prune; continuing"
  fi
fi
configure_database_backend || exit 1
OLD_COMMIT="$(git rev-parse HEAD)"
# Stamp backups in America/Chicago so retention and the daily Drive copy
# read the same calendar day that the filename shows.
STAMP="$(TZ=America/Chicago date +%Y%m%d-%H%M%S)"
prepare_database_for_deploy || exit 1
mkdir -p "$BACKUP_DIR"
backup_database "$STAMP" || exit 1
retain_local_backups
copy_offsite_backup

git fetch --quiet origin main
NEW_COMMIT="$(git rev-parse origin/main)"
if [ "$OLD_COMMIT" = "$NEW_COMMIT" ]; then
  upgrade_postgresql_schema || exit 1
  log "already current: $OLD_COMMIT"
  exit 0
fi

log "deploying $NEW_COMMIT"
git reset --hard "$NEW_COMMIT"
# The reset above can replace this very script. A running shell keeps the
# function bodies it read at startup, so schema steps added by the new commit
# would be silently skipped (0.1.698 missed 0339 exactly this way, leaving
# manufacturers without the report template columns). Restart from the updated
# copy before upgrading; the lock and backup are already in place.
if [ -z "${INVOICE_TOOL_DEPLOY_NO_REEXEC:-}" ]; then
  log "restarting deploy script from the updated checkout"
  rmdir "$LOCK_DIR" 2>/dev/null || true
  INVOICE_TOOL_DEPLOY_RESUMED=1 INVOICE_TOOL_DEPLOY_OLD_COMMIT="$OLD_COMMIT" \
    exec /bin/sh "$SCRIPT_PATH" "$@"
fi
deploy_and_verify
