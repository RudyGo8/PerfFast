#!/usr/bin/env bash
# ============================================================
# PerfFast Test 激活：把 incoming 里的发布包装载为运行版本
#
# 用法（服务器上执行）:
#   ./activate.sh <提交号>   激活该提交号的发布包；失败时回滚到上一版
#   ./activate.sh prune      只保留最近 2 个成功激活的版本
#   ./activate.sh list       列出发布包与激活记录
# ============================================================
set -euo pipefail

BASE="${PERFFAST_REMOTE_BASE:-/opt/perffast}"
ENV_FILE="$BASE/env.test"
PROJECT=perffast-test
resolve() { command -v "$1" >/dev/null || { echo "缺少工具: $1" >&2; exit 1; }; }
for tool in docker sha256sum tar readlink flock; do resolve "$tool"; done

log()  { printf '\033[0;34m[%s] %s\033[0m\n' "$(date '+%H:%M:%S')" "$1"; }
fail() { printf '\033[0;31m[ERROR] %s\033[0m\n' "$1" >&2; exit 1; }

start_release() {  # $1=release 目录，前台起容器
    local rel="$1"
    export BACKEND_IMAGE_TAG="$(basename "$rel")"
    export WEB_DIST_DIR="$rel/web"
    export NGINX_CONFIG_FILE="$rel/nginx.test.conf"
    export DATA_DIR="$BASE/data/test"
    export PERFFAST_ENV_FILE="$ENV_FILE"
    ( cd "$rel" && docker compose --env-file "$ENV_FILE" -p "$PROJECT" up -d --force-recreate )
}

stop_stack() {
    if [ -f "$BASE/current/docker-compose.yaml" ]; then
        ( cd "$BASE/current" && docker compose --env-file "$ENV_FILE" -p "$PROJECT" down --remove-orphans ) || true
    fi
}

wait_healthy() {  # $1=超时秒数
    local deadline=$((SECONDS + $1))
    while [ "$SECONDS" -lt "$deadline" ]; do
        if docker ps --filter "name=${PROJECT}-backend" --format '{{.Status}}' | grep -q "(healthy)"; then
            return 0
        fi
        sleep 2
    done
    return 1
}

prune() {
    local keep
    keep=$(awk '{print $2}' "$BASE/releases/ACTIVATIONS" 2>/dev/null | tac | awk '!seen[$0]++' | head -2)
    [ -n "$keep" ] || { log "无激活记录，跳过清理"; return 0; }
    local d name
    for d in "$BASE"/releases/*/; do
        [ -d "$d" ] || continue
        name=$(basename "$d")
        echo "$keep" | grep -qx "$name" && continue
        rm -rf "$d"
        docker image rm "perffast-backend:$name" >/dev/null 2>&1 || true
        log "已清理旧版本 $name"
    done
}

case ${1:-} in
    list)
        echo "== incoming =="; ls -1 "$BASE/incoming" 2>/dev/null || true
        echo "== releases =="; ls -1 "$BASE/releases" 2>/dev/null || true
        echo "== current  =="; readlink -f "$BASE/current" 2>/dev/null || echo "(未激活)"
        echo "== 激活记录 =="; cat "$BASE/releases/ACTIVATIONS" 2>/dev/null || true
        exit 0 ;;
    ""|-h|--help)
        sed -n '2,10p' "$0"; exit 2 ;;
esac

[[ "${1:-}" == prune || "${1:-}" =~ ^[a-f0-9]{40}$ ]] || fail '请输入完整的 Git 提交号'
exec 9>>"$BASE/.activate.lock"
flock -n 9 || fail '已有版本激活或清理任务正在运行'
if [[ "$1" == prune ]]; then
    prune
    exit 0
fi

REVISION="$1"
INCOMING="$BASE/incoming/$REVISION"
RELEASE="$BASE/releases/$REVISION"
PREVIOUS="$(readlink -f "$BASE/current" 2>/dev/null || true)"

[[ -d "$INCOMING" ]] || fail "找不到发布包: $INCOMING"
[[ -f "$ENV_FILE" ]] || fail "缺少运行配置: $ENV_FILE"

# ==================== 1. 校验发布包 ====================
log "校验发布包 ..."
( cd "$INCOMING" && sha256sum -c SHA256SUMS --quiet ) || fail "发布包校验失败"
grep -q "^commit=$REVISION$" "$INCOMING/MANIFEST" || fail "MANIFEST 与提交号不一致"

# ==================== 2. 装载镜像与产物 ====================
log "装载镜像 ..."
docker load -i "$INCOMING/backend-image.tar.gz" >/dev/null
docker image inspect "perffast-backend:$REVISION" >/dev/null 2>&1 || fail "镜像未装载成功"

rm -rf "$RELEASE"; mkdir -p "$RELEASE/web/dist"
cp "$INCOMING"/{docker-compose.yaml,nginx.test.conf,MANIFEST,SHA256SUMS} "$RELEASE"/
# nginx.test.conf 的 root 指向 <挂载目录>/dist，故解包到 web/dist
tar -xzf "$INCOMING/web.tar.gz" -C "$RELEASE/web/dist"
mkdir -p "$BASE/data/test/uploads" "$BASE/data/test/logs"

# ==================== 3. 停旧起新 ====================
log "停止当前版本 ..."
stop_stack

log "启动 $REVISION ..."
start_release "$RELEASE" || true

if ! wait_healthy 120; then
    echo "----- 最近 40 行日志 -----" >&2
    docker logs "${PROJECT}-backend" 2>&1 | tail -40 >&2
    if [ -n "$PREVIOUS" ] && [ -d "$PREVIOUS" ]; then
        log "启动失败，回滚到 $PREVIOUS ..."
        start_release "$PREVIOUS" || true
        wait_healthy 120 && log "已回滚并恢复服务" || log "回滚后仍未就绪，请人工介入"
    fi
    fail "激活失败: $REVISION"
fi

# ==================== 4. 切换与记录 ====================
ln -sfn "$RELEASE" "$BASE/current"
mkdir -p "$BASE/releases"
echo "$(date '+%Y-%m-%dT%H:%M:%S%z') $REVISION" >> "$BASE/releases/ACTIVATIONS"
log "已激活 $REVISION"

prune
HTTP_PORT="$(awk -F= '/^HTTP_PORT=/{gsub(/ /,"",$2); print $2}' "$ENV_FILE")"
log "完成。入口 http://$(hostname -I | awk '{print $1}'):${HTTP_PORT:-5181}"
