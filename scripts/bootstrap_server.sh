#!/usr/bin/env bash
set -Eeuo pipefail

SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd -- "${SCRIPT_DIR}/.." && pwd)"
ROOT_ENV_FILE="${REPO_DIR}/.env"
ROOT_ENV_EXAMPLE="${REPO_DIR}/.env.example"
N8N_ENV_FILE="${REPO_DIR}/containers/n8n/.env"
N8N_ENV_EXAMPLE="${REPO_DIR}/containers/n8n/.env.example"
FETCH_API_ENV_FILE="${REPO_DIR}/containers/fetch-mail-movies/.env"
FETCH_BOT_ENV_FILE="${REPO_DIR}/containers/fetch-mail-movies/.env.bot"
FEISHU_ENV_FILE="${REPO_DIR}/containers/feishu-token/.env"
SOCIAL_DIGEST_ENV_FILE="${REPO_DIR}/containers/social-digest/.env"
RSSHUB_ENV_FILE="${REPO_DIR}/containers/rsshub/.env"

timestamp() {
  date +"%Y-%m-%d %H:%M:%S"
}

log() {
  printf '[%s] %s\n' "$(timestamp)" "$*"
}

die() {
  log "ERROR: $*"
  exit 1
}

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "Missing required command: $1"
}

read_env_value() {
  local file="$1"
  local key="$2"
  local fallback="${3:-}"

  if [[ -f "$file" ]]; then
    local line
    line="$(grep -E "^${key}=" "$file" | tail -n 1 || true)"
    if [[ -n "$line" ]]; then
      printf '%s\n' "${line#*=}"
      return
    fi
  fi

  printf '%s\n' "$fallback"
}

upsert_env_value() {
  local file="$1"
  local key="$2"
  local value="$3"
  local tmp

  tmp="$(mktemp)"
  if [[ -f "$file" ]]; then
    awk -v key="$key" -v value="$value" '
      BEGIN { updated = 0 }
      $0 ~ "^" key "=" {
        print key "=" value
        updated = 1
        next
      }
      { print }
      END {
        if (!updated) {
          print key "=" value
        }
      }
    ' "$file" >"$tmp"
  else
    printf '%s=%s\n' "$key" "$value" >"$tmp"
  fi
  mv "$tmp" "$file"
}

has_n8n_state() {
  local dir="$1"
  [[ -d "$dir" ]] || return 1
  [[ -f "${dir}/database.sqlite" || -f "${dir}/config" || -d "${dir}/binaryData" || -d "${dir}/nodes" ]]
}

extract_n8n_encryption_key() {
  local config_file="$1"
  [[ -f "$config_file" ]] || return 0
  sed -n 's/.*"encryptionKey"[[:space:]]*:[[:space:]]*"\([^"]*\)".*/\1/p' "$config_file" | head -n 1
}

backup_dir() {
  local source_dir="$1"
  local backup_dir="$2"
  [[ -d "$source_dir" ]] || return 0
  mkdir -p "$backup_dir"
  rsync -a "$source_dir"/ "$backup_dir"/
}

disable_active_telegram_trigger_workflows() {
  local database_file="$1"
  [[ -f "$database_file" ]] || return 0

  if command -v python3 >/dev/null 2>&1; then
    python3 - "$database_file" <<'PY'
import sqlite3
import sys

db_path = sys.argv[1]
conn = sqlite3.connect(db_path)
cur = conn.cursor()

tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
if "workflow_entity" not in tables:
    print("0")
    raise SystemExit(0)

count = cur.execute(
    "SELECT COUNT(*) FROM workflow_entity WHERE active = 1 AND nodes LIKE ?",
    ("%n8n-nodes-base.telegramTrigger%",),
).fetchone()[0]

if count:
    cur.execute(
        "UPDATE workflow_entity SET active = 0 WHERE active = 1 AND nodes LIKE ?",
        ("%n8n-nodes-base.telegramTrigger%",),
    )
    conn.commit()

print(count)
PY
    return 0
  fi

  log "python3 not found, skipping automatic disable of n8n Telegram Trigger workflows"
}

stop_existing_n8n_container() {
  local existing_container

  docker compose -f "${REPO_DIR}/docker-compose.yml" stop n8n >/dev/null 2>&1 || true

  existing_container="$(docker ps -aq -f name='^/n8n$' || true)"
  if [[ -n "$existing_container" ]]; then
    log "Stopping existing n8n container"
    docker stop n8n >/dev/null 2>&1 || true
    log "Removing existing n8n container so Compose can recreate it cleanly"
    docker rm -f n8n >/dev/null 2>&1 || true
  fi
}

main() {
  require_cmd docker
  require_cmd rsync

  if [[ ! -f "$ROOT_ENV_FILE" ]]; then
    [[ -f "$ROOT_ENV_EXAMPLE" ]] || die "Missing ${ROOT_ENV_FILE} and ${ROOT_ENV_EXAMPLE}"
    cp "$ROOT_ENV_EXAMPLE" "$ROOT_ENV_FILE"
    log "Created ${ROOT_ENV_FILE} from .env.example"
  fi

  if [[ ! -f "$N8N_ENV_FILE" ]]; then
    [[ -f "$N8N_ENV_EXAMPLE" ]] || die "Missing ${N8N_ENV_FILE} and ${N8N_ENV_EXAMPLE}"
    cp "$N8N_ENV_EXAMPLE" "$N8N_ENV_FILE"
    log "Created ${N8N_ENV_FILE} from .env.example"
  fi

  [[ -f "$FETCH_API_ENV_FILE" ]] || die "Missing ${FETCH_API_ENV_FILE}; fetch-mail-movies API cannot start"
  [[ -f "$FETCH_BOT_ENV_FILE" ]] || die "Missing ${FETCH_BOT_ENV_FILE}; Telegram bot cannot start"
  [[ -f "$FEISHU_ENV_FILE" ]] || die "Missing ${FEISHU_ENV_FILE}; feishu-token cannot start"
  [[ -f "$SOCIAL_DIGEST_ENV_FILE" ]] || die "Missing ${SOCIAL_DIGEST_ENV_FILE}; social-digest cannot start"
  [[ -f "$RSSHUB_ENV_FILE" ]] || die "Missing ${RSSHUB_ENV_FILE}; rsshub cannot start"

  local docker_home
  docker_home="$(read_env_value "$ROOT_ENV_FILE" "DOCKER_HOME" "/home/ubuntu/docker")"

  local target_n8n_dir="${docker_home}/volumes/n8n"
  local backup_root="${docker_home}/volumes/backups/n8n/$(date +%Y%m%d_%H%M%S)"
  local legacy_candidates=(
    "/home/ubuntu/n8n_data"
    "${docker_home}/volumes/n8n/n8n_data"
    "/home/ubuntu/n8n-docker/n8n_data"
  )

  local source_n8n_dir=""
  local candidate
  for candidate in "${legacy_candidates[@]}"; do
    if [[ "$candidate" != "$target_n8n_dir" ]] && has_n8n_state "$candidate"; then
      source_n8n_dir="$candidate"
      break
    fi
  done

  if [[ -z "$source_n8n_dir" ]] && has_n8n_state "$target_n8n_dir"; then
    source_n8n_dir="$target_n8n_dir"
  fi

  log "Repository directory: ${REPO_DIR}"
  log "DOCKER_HOME: ${docker_home}"
  log "Target n8n data directory: ${target_n8n_dir}"
  if [[ -n "$source_n8n_dir" ]]; then
    log "Detected source n8n data directory: ${source_n8n_dir}"
  else
    log "No legacy n8n data directory detected; will keep/use target directory as-is"
  fi

  stop_existing_n8n_container

  mkdir -p "$backup_root"
  mkdir -p "$target_n8n_dir"

  if [[ -n "$source_n8n_dir" ]]; then
    log "Backing up source n8n data to ${backup_root}/source"
    backup_dir "$source_n8n_dir" "${backup_root}/source"
  fi

  if has_n8n_state "$target_n8n_dir" && [[ "$source_n8n_dir" != "$target_n8n_dir" ]]; then
    log "Backing up existing target n8n data to ${backup_root}/target-before-sync"
    backup_dir "$target_n8n_dir" "${backup_root}/target-before-sync"
  fi

  if [[ -n "$source_n8n_dir" && "$source_n8n_dir" != "$target_n8n_dir" ]]; then
    log "Migrating n8n data into ${target_n8n_dir}"
    rsync -a "$source_n8n_dir"/ "$target_n8n_dir"/
  else
    log "Skipping file migration because target path already contains the active n8n data"
  fi

  local migrated_key=""
  migrated_key="$(extract_n8n_encryption_key "${target_n8n_dir}/config" || true)"
  if [[ -n "$migrated_key" ]]; then
    cp "$N8N_ENV_FILE" "${backup_root}/containers-n8n.env.backup"
    upsert_env_value "$N8N_ENV_FILE" "N8N_ENCRYPTION_KEY" "$migrated_key"
    log "Synchronized N8N_ENCRYPTION_KEY from migrated n8n config"
  else
    log "No encryption key found in migrated n8n config; keeping existing N8N_ENCRYPTION_KEY"
  fi

  local disabled_count="0"
  disabled_count="$(disable_active_telegram_trigger_workflows "${target_n8n_dir}/database.sqlite" || true)"
  if [[ "$disabled_count" != "0" ]]; then
    log "Disabled ${disabled_count} active n8n Telegram Trigger workflow(s) to avoid bot-token conflicts with tg-bot"
  else
    log "No active n8n Telegram Trigger workflows needed disabling"
  fi

  if [[ "$(id -u)" -eq 0 ]]; then
    chown -R 1000:1000 "$target_n8n_dir"
    log "Updated ownership for ${target_n8n_dir} to 1000:1000"
  elif [[ "$(id -u)" -eq 1000 ]]; then
    log "Current user is uid 1000; skipping chown"
  else
    log "Current user is not root/1000; skipped chown. Make sure ${target_n8n_dir} is writable by uid 1000"
  fi

  log "Starting all services with the root Compose file"
  docker compose -f "${REPO_DIR}/docker-compose.yml" up -d --build

  log "Current service status:"
  docker compose -f "${REPO_DIR}/docker-compose.yml" ps

  log "Bootstrap complete"
  log "n8n backup directory: ${backup_root}"
  log "Telegram command mode: tg-bot is active; n8n Telegram Trigger workflows have been disabled if they existed"
}

main "$@"
