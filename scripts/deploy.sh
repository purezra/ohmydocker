#!/usr/bin/env bash
# ============================================
# 傻猪服务器 Docker 服务部署脚本
# 用法: bash deploy.sh
# ============================================
set -euo pipefail

# --- 路径定义 ---
REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

ROOT_ENV_FILE="${REPO_DIR}/.env"
FETCH_API_ENV_FILE="${REPO_DIR}/containers/fetch-mail-movies/.env"
FETCH_BOT_ENV_FILE="${REPO_DIR}/containers/fetch-mail-movies/.env.bot"
FEISHU_ENV_FILE="${REPO_DIR}/containers/feishu-token/.env"
SOCIAL_DIGEST_ENV_FILE="${REPO_DIR}/containers/social-digest/.env"
RSSHUB_ENV_FILE="${REPO_DIR}/containers/rsshub/.env"
N8N_ENV_FILE="${REPO_DIR}/containers/n8n/.env"

# --- 工具函数 ---
die() {
    echo "ERROR: $*" >&2
    exit 1
}

log() {
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"
}

read_env_value() {
    local env_file="$1"; local key="$2"; local default="${3:-}"
    local value
    value="$(grep -v '^#' "$env_file" 2>/dev/null | grep "^${key}=" | head -1 | cut -d '=' -f2- | tr -d '"' | tr -d "'" | xargs)"
    echo "${value:-$default}"
}

upsert_env_value() {
    local env_file="$1"; local key="$2"; local value="$3"
    if grep -q "^${key}=" "$env_file" 2>/dev/null; then
        sed -i "s|^${key}=.*|${key}=${value}|" "$env_file"
    else
        echo "${key}=${value}" >> "$env_file"
    fi
}

has_n8n_state() {
    local dir="$1"
    [[ -d "$dir" && -d "${dir}/n8n_data" ]] || [[ -f "${dir}/database.sqlite" ]] || [[ -f "${dir}/config" ]]
}

extract_n8n_encryption_key() {
    local config_dir="$1"; local optional="${2:-false}"
    local config_file="${config_dir}/config"
    local key_file="${config_dir}/.n8n_configuration"
    local key=""

    if [[ -f "$key_file" ]]; then
        key="$(grep -v '^#' "$key_file" 2>/dev/null | grep '"key"' | head -1 | sed 's/.*"key"\s*:\s*"//' | sed 's/".*//')"
    elif [[ -f "$config_file" ]]; then
        key="$(grep -v '^#' "$config_file" 2>/dev/null | grep 'N8N_ENCRYPTION_KEY' | head -1 | cut -d '=' -f2- | xargs)"
    fi

    if [[ -z "$key" && "$optional" == "true" ]]; then
        return 1
    fi
    echo "$key"
    [[ -n "$key" ]]
}

backup_dir() {
    local src="$1"; local dest="$2"
    log "Backing up ${src} -> ${dest}"
    mkdir -p "$(dirname "$dest")"
    rsync -a --delete "$src/" "$dest/"
}

stop_existing_n8n_container() {
    log "Stopping any existing n8n container..."
    docker compose -f "${REPO_DIR}/docker-compose.yml" stop n8n 2>/dev/null || \
    docker compose -f "${REPO_DIR}/docker-compose.yml" rm -f n8n 2>/dev/null || \
    docker stop n8n 2>/dev/null || \
    docker rm -f n8n 2>/dev/null || true
    log "Existing n8n container stopped"
}

# --- 主逻辑 ---
main() {
    log "========== 傻猪服务器部署开始 =========="
    log "Repo directory: ${REPO_DIR}"

    # 1. 检查所有 env 文件是否存在
    log "检查所有 env 文件..."
    [[ -f "$FETCH_API_ENV_FILE" ]] || die "Missing ${FETCH_API_ENV_FILE}; fetch-mail-movies API cannot start"
    [[ -f "$FETCH_BOT_ENV_FILE" ]] || die "Missing ${FETCH_BOT_ENV_FILE}; Telegram bot cannot start"
    [[ -f "$FEISHU_ENV_FILE" ]] || die "Missing ${FEISHU_ENV_FILE}; feishu-token cannot start"
    [[ -f "$SOCIAL_DIGEST_ENV_FILE" ]] || die "Missing ${SOCIAL_DIGEST_ENV_FILE}; social-digest cannot start"
    [[ -f "$RSSHUB_ENV_FILE" ]] || die "Missing ${RSSHUB_ENV_FILE}; rsshub cannot start"
    log "所有 env 文件检查通过 ✓"

    # 2. 读取 DOCKER_HOME（从根目录 .env）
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

    # 3. 停止旧 n8n 容器
    stop_existing_n8n_container

    # 4. 创建备份目录
    mkdir -p "$backup_root"
    mkdir -p "$target_n8n_dir"

    # 5. 备份源目录（如果有）
    if [[ -n "$source_n8n_dir" ]]; then
        log "Backing up source n8n data to ${backup_root}/source"
        backup_dir "$source_n8n_dir" "${backup_root}/source"
    fi

    # 6. 备份目标目录（如果有且不同于源）
    if has_n8n_state "$target_n8n_dir" && [[ "$source_n8n_dir" != "$target_n8n_dir" ]]; then
        log "Backing up existing target n8n data to ${backup_root}/target-before-sync"
        backup_dir "$target_n8n_dir" "${backup_root}/target-before-sync"
    fi

    # 7. 迁移 n8n 数据
    if [[ -n "$source_n8n_dir" && "$source_n8n_dir" != "$target_n8n_dir" ]]; then
        log "Migrating n8n data into ${target_n8n_dir}"
        rsync -a "$source_n8n_dir"/ "$target_n8n_dir/"
    else
        log "Skipping file migration because target path already contains the active n8n data"
    fi

    # 8. 提取 n8n encryption key
    local migrated_key=""
    migrated_key="$(extract_n8n_encryption_key "${target_n8n_dir}/config" true)"
    if [[ -n "$migrated_key" ]]; then
        cp "$N8N_ENV_FILE" "${backup_root}/containers-n8n.env.backup"
        upsert_env_value "$N8N_ENV_FILE" "N8N_ENCRYPTION_KEY" "$migrated_key"
        log "Synchronized N8N_ENCRYPTION_KEY from migrated n8n config"
    else
        log "No encryption key found in migrated n8n config; keeping existing N8N_ENCRYPTION_KEY"
    fi

    # 9. 修改 ownership
    if [[ "$(id -u)" -eq 0 ]]; then
        chown -R 1000:1000 "$target_n8n_dir"
        log "Updated ownership for ${target_n8n_dir} to 1000:1000"
    elif [[ "$(id -u)" -eq 1000 ]]; then
        log "Current user is uid 1000; skipping chown"
    else
        log "Current user is not root/1000; skipped chown. Make sure ${target_n8n_dir} is writable by uid 1000"
    fi

    # 10. 启动全部服务
    log "Starting all services with docker compose..."
    cd "$REPO_DIR"
    docker compose up -d --build

    # 11. 显示服务状态
    log "Current service status:"
    docker compose ps

    log "========== 部署完成 =========="
    log "n8n backup directory: ${backup_root}"
    log "Telegram command mode: tg-bot is the command entry for fetch-mail-movies"
}

main "$@"
