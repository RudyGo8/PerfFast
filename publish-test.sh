#!/usr/bin/env bash
# ============================================================
# PerfFast Test 发布：构建 Web 与后端镜像 → 打包 → 上传 →（可选）激活
#
# 用法:
#   ./publish-test.sh            构建并上传到 /opt/perffast/incoming/<提交号>/
#   ./publish-test.sh --deploy   上传后立即激活
#
# 环境变量:
#   PERFFAST_SSH_HOST     默认 ecs-user@172.16.36.41
#   PERFFAST_SSH_KEY      默认 ~/.ssh/sopfast_t41
#   PERFFAST_REMOTE_BASE  默认 /opt/perffast
#
# 发布包内容（不含源码、不含凭据、不含业务数据）:
#   docker-compose.yaml  nginx.test.conf  backend-image.tar.gz  web.tar.gz
#   MANIFEST  SHA256SUMS
# ============================================================
set -euo pipefail
umask 022

case ${1:-} in
    --help|-h)
        echo "用法: $0 [--deploy]"
        echo "  默认只构建上传；--deploy 上传后立即在服务器激活"
        exit 0 ;;
    --deploy) mode=deploy ;;
    "") mode=upload ;;
    *) echo "不接受位置参数，见 --help" >&2; exit 2 ;;
esac

cd "$(dirname "$0")"

HOST="${PERFFAST_SSH_HOST:-ecs-user@172.16.36.41}"
KEY="${PERFFAST_SSH_KEY:-$HOME/.ssh/sopfast_t41}"
REMOTE_BASE="${PERFFAST_REMOTE_BASE:-/opt/perffast}"
SSH_OPTS=(-i "$KEY" -o BatchMode=yes -o ConnectTimeout=10)
SSH=(ssh "${SSH_OPTS[@]}" "$HOST")
RSYNC=(rsync -az --delete -e "ssh ${SSH_OPTS[*]}")

log()  { printf '\033[0;34m[%s] %s\033[0m\n' "$(date '+%H:%M:%S')" "$1"; }
fail() { printf '\033[0;31m[ERROR] %s\033[0m\n' "$1" >&2; exit 1; }

# ==================== 1. 前置校验 ====================
for tool in git docker pnpm rsync sha256sum; do
    command -v "$tool" >/dev/null || fail "缺少工具: $tool"
done
[[ -f "$KEY" ]] || fail "缺少 SSH 私钥: $KEY"
[[ "$(git branch --show-current)" == main ]] || fail "请在 main 分支发布"
[[ -z "$(git status --porcelain --untracked-files=no)" ]] || fail "工作区存在未提交修改"
git fetch origin main --quiet
REVISION="$(git rev-parse HEAD)"
if [[ "${PERFFAST_ALLOW_UNPUSHED:-0}" != 1 ]]; then
    [[ "$REVISION" == "$(git rev-parse origin/main)" ]] || fail "本地 main 与 origin/main 不一致（本地联调可设 PERFFAST_ALLOW_UNPUSHED=1）"
fi
VERSION="$(cat VERSION)"
log "待发布提交 $REVISION（v$VERSION）"

# ==================== 2. 构建 ====================
log "构建 Web ..."
[[ -f frontend/web/.env.production ]] \
    || fail "缺少 frontend/web/.env.production（cp frontend/web/.env.production.example frontend/web/.env.production）"
( cd frontend/web && pnpm build >/tmp/perffast_web_build.log 2>&1 ) \
    || { tail -20 /tmp/perffast_web_build.log >&2; fail "Web 构建失败"; }

log "构建后端镜像 ..."
docker build -f docker/backend/Dockerfile -t "perffast-backend:$REVISION" . \
    || fail "镜像构建失败"

# ==================== 3. 打包 ====================
STAGE=".release/$REVISION"
rm -rf "$STAGE"; mkdir -p "$STAGE"
cp docker/docker-compose.yaml "$STAGE/docker-compose.yaml"
cp docker/nginx/nginx.test.conf "$STAGE/nginx.test.conf"
tar -czf "$STAGE/web.tar.gz" -C frontend/web/dist .
docker save "perffast-backend:$REVISION" | gzip -1 > "$STAGE/backend-image.tar.gz"

cat > "$STAGE/MANIFEST" <<EOF
commit=$REVISION
version=$VERSION
image=perffast-backend:$REVISION
built_at=$(date '+%Y-%m-%dT%H:%M:%S%z')
EOF
( cd "$STAGE" && sha256sum docker-compose.yaml nginx.test.conf web.tar.gz backend-image.tar.gz > SHA256SUMS )
log "发布包已生成：$(du -sh "$STAGE" | cut -f1)"

# ==================== 4. 上传 ====================
"${SSH[@]}" "mkdir -p '$REMOTE_BASE/incoming/$REVISION' '$REMOTE_BASE/releases'"
"${RSYNC[@]}" "$STAGE/" "$HOST:$REMOTE_BASE/incoming/$REVISION/"
"${RSYNC[@]}" docker/activate.sh "$HOST:$REMOTE_BASE/activate.sh"
"${SSH[@]}" "chmod +x '$REMOTE_BASE/activate.sh'"
log "已上传到 $HOST:$REMOTE_BASE/incoming/$REVISION"

# ==================== 5. 激活（可选） ====================
if [[ "$mode" == deploy ]]; then
    log "开始激活 ..."
    "${SSH[@]}" "'$REMOTE_BASE/activate.sh' '$REVISION'"
else
    log "仅上传。激活：ssh $HOST '$REMOTE_BASE/activate.sh $REVISION'"
fi
