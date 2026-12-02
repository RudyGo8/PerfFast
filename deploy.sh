#!/bin/bash
set -euo pipefail

# ==================== 配置 ====================
# 部署方式：本地开发完成后将项目目录上传至服务器（scp/FTP/面板均可），
# 再在服务器上执行本脚本完成构建与启动——脚本不再从 git 拉取代码。
# 数据库与 Redis 使用公司实例（见 env 文件），本脚本不启动数据库容器。
PROJECT_NAME="PerfFast"
WORK_DIR="$(cd "$(dirname "$0")" && pwd)"
DOCKER_DIR="${WORK_DIR}/docker"
ENV_FILE="${PERFFAST_ENV_FILE:-${DOCKER_DIR}/.env.test}"

COLOR_GREEN='\033[0;32m'; COLOR_BLUE='\033[0;34m'; COLOR_YELLOW='\033[0;33m'; COLOR_RED='\033[0;31m'; COLOR_RESET='\033[0m'

log() {
    local color; local level=${2:-INFO}
    case $level in
        INFO) color="${COLOR_BLUE}" ;; WARN) color="${COLOR_YELLOW}" ;;
        ERROR) color="${COLOR_RED}" ;; SUCCESS) color="${COLOR_GREEN}" ;;
        *) color="${COLOR_RESET}" ;;
    esac
    echo -e "${color}[$(date '+%Y-%m-%d %H:%M:%S')] [${level}] ${1}${COLOR_RESET}"
}

# ==================== 核心函数 ====================

load_env() {
    if [ -f "${ENV_FILE}" ]; then
        set -a; source "${ENV_FILE}"; set +a
    elif [ -f "${DOCKER_DIR}/.env.example" ]; then
        cp "${DOCKER_DIR}/.env.example" "${ENV_FILE}"
        set -a; source "${ENV_FILE}"; set +a
        log "已从 .env.example 生成 ${ENV_FILE}，请先填写数据库/Redis 地址与密码后重新执行" "WARN"
        exit 1
    else
        log "环境文件不存在: ${ENV_FILE}" "ERROR"; exit 1
    fi
    # 发布闸门（对齐 SopFast）：DEBUG=true 会让 uvicorn 启用热重载，文件监视器空转吃满 CPU
    [[ "${DEPLOY_ENV:-}" == prod && "${DEBUG:-}" == false ]] || {
        log "要求 DEPLOY_ENV=prod、DEBUG=false（当前 DEPLOY_ENV=${DEPLOY_ENV:-未设置}、DEBUG=${DEBUG:-未设置}）" "ERROR"
        exit 1
    }
    log "✅ 环境变量已加载" "SUCCESS"
}

# 所有 compose 调用统一带上环境文件，避免依赖 docker/.env 的隐式行为
dc() {
    ( cd "${DOCKER_DIR}" && docker compose --env-file "${ENV_FILE}" "$@" )
}

check_deps() {
    # 业务数据在公司数据库；本机只准备上传与日志目录
    local data_dir="${DATA_DIR:-/data/perffast-test}"
    for dir in "${data_dir}/uploads" "${data_dir}/logs"; do
        [ -d "$dir" ] || mkdir -p "$dir"
    done
    local missing=()
    for cmd in docker; do
        command -v $cmd &>/dev/null || missing+=($cmd)
    done
    if ! docker compose version &>/dev/null && ! docker-compose --version &>/dev/null; then
        missing+=("docker compose")
    fi
    if [ ${#missing[@]} -gt 0 ]; then
        log "缺少依赖: ${missing[*]}" "ERROR"; exit 1
    fi
    log "✅ 依赖检查通过" "SUCCESS"
}

# 外部依赖连通性预检：数据库/Redis 不可达时不必等到容器起不来才发现
check_external() {
    local ok=true
    for pair in "${DATABASE_HOST}:${DATABASE_PORT:-5432}" "${REDIS_HOST}:${REDIS_PORT:-6379}"; do
        local host="${pair%:*}" port="${pair##*:}"
        if [ -z "$host" ]; then
            log "❌ 未配置 ${pair%%:*} 地址" "ERROR"; ok=false; continue
        fi
        if timeout 5 bash -c "cat < /dev/null > /dev/tcp/${host}/${port}" 2>/dev/null; then
            log "✅ ${host}:${port} 可达" "SUCCESS"
        else
            log "❌ ${host}:${port} 不可达" "ERROR"; ok=false
        fi
    done
    $ok || { log "外部依赖检查未通过，终止部署" "ERROR"; exit 1; }
}

check_code() {
    # 代码由用户上传，这里仅校验关键文件齐全
    local missing=()
    [ -f "${WORK_DIR}/backend/main.py" ] || missing+=("backend/main.py")
    [ -f "${DOCKER_DIR}/backend/Dockerfile" ] || missing+=("docker/backend/Dockerfile")
    [ -d "${WORK_DIR}/docker/nginx/web/dist" ] || missing+=("docker/nginx/web/dist（前端构建产物）")
    if [ ${#missing[@]} -gt 0 ]; then
        log "代码不完整，缺少: ${missing[*]}（请重新上传后重试）" "ERROR"; exit 1
    fi
    log "✅ 代码完整性检查通过" "SUCCESS"
}

build_image() {
    export DOCKER_BUILDKIT=1
    # 运行用 compose 只声明镜像；构建参数在覆盖文件里
    ( cd "${DOCKER_DIR}" && docker compose --env-file "${ENV_FILE}" \
        -f docker-compose.yaml -f compose.build.yaml build backend ) \
        || { log "镜像构建失败" "ERROR"; exit 1; }
    log "✅ 镜像构建完成" "SUCCESS"
}

start_service() {
    dc up -d --force-recreate || { log "容器启动失败" "ERROR"; exit 1; }
    log "⏳ 等待后端就绪（含数据库与 Redis 探活）..."
    local ready=false
    for i in $(seq 1 60); do
        # 注意必须匹配 "(healthy)"：状态串 "unhealthy" 也包含 healthy 子串
        if dc ps backend --format '{{.Status}}' 2>/dev/null | grep -q "(healthy)"; then
            ready=true; break
        fi
        sleep 2
    done
    dc ps
    if [ "$ready" != true ]; then
        log "❌ 后端在 120 秒内未通过健康检查，请查看: ./deploy.sh logs" "ERROR"
        exit 1
    fi
    log "✅ 服务启动完成" "SUCCESS"
}

stop_service() {
    dc down 2>/dev/null || true
    log "✅ 服务已停止" "SUCCESS"
}

show_logs() {
    dc ps --format "table {{.Service}}\t{{.Name}}\t{{.Status}}\t{{.Ports}}"
    echo "--- 最近 50 行日志 ---"
    dc logs --tail=50 2>/dev/null
}

verify() {
    local ok=true
    for svc in backend nginx; do
        local st=$(dc ps "$svc" --format '{{.Status}}' 2>/dev/null || echo "not found")
        # 必须匹配 (healthy)：状态串 "unhealthy" 也包含 healthy
        if echo "$st" | grep -q "(healthy)"; then
            log "✅ $svc: $st" "SUCCESS"
        else
            log "❌ $svc: $st" "ERROR"; ok=false
        fi
    done
    $ok && log "✅ 所有服务正常" "SUCCESS" || log "⚠️ 部分服务异常" "WARN"
}

cleanup() {
    # 仅清理悬空镜像/网络/构建缓存；-a 会删掉服务器上其他项目的未使用镜像，慎用
    docker image prune -f >/dev/null 2>&1 || true
    docker builder prune -f >/dev/null 2>&1 || true
    log "✅ 构建缓存已清理" "SUCCESS"
}

# ==================== 主流程 ====================

full_deploy() {
    log "========== 🚀 开始完整部署 ==========" "INFO"
    log "时间: $(date '+%Y-%m-%d %H:%M:%S')"
    load_env
    check_deps
    check_external
    check_code
    build_image
    start_service
    verify
    show_logs
    cleanup
    log "========== 🎉 部署完成 ==========" "SUCCESS"
}

# ==================== 入口 ====================

trap 'stop_service; exit 130' INT TERM

case ${1:-} in
    start)   load_env; start_service ;;
    stop)    load_env; stop_service ;;
    restart) load_env; dc restart; dc ps ;;
    logs)    load_env; show_logs ;;
    verify)  load_env; verify ;;
    clean)   cleanup ;;
    help|-h|--help)
        echo "用法: $0 [命令]"
        echo "  无参数    完整部署（校验外部依赖→构建→启动→验证→清理；代码需先上传至服务器）"
        echo "  start     启动服务"
        echo "  stop      停止服务"
        echo "  restart   重启服务"
        echo "  logs      查看日志"
        echo "  verify    验证服务"
        echo "  clean     清理构建缓存"
        echo "环境文件: \$PERFFAST_ENV_FILE，默认 docker/.env.test"
        ;;
    *) full_deploy "$@" ;;
esac
