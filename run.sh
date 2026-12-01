#!/usr/bin/env bash
# PerfFast 一键启动（在 WSL / Linux 里执行）
#   ./run.sh        本地开发: docker 基础设施(PostgreSQL/Redis) + 后端 + 前端
#   ./run.sh docker 完整 docker compose 全栈（后端镜像 + Nginx）
# Ctrl+C 一并停止前后端; ./stop.sh 停止全部
cd "$(dirname "$0")" || exit 1

# Dev 基础设施 Compose 入口（数据落 docker/volumes/dev/）
DEV_COMPOSE=(docker compose -p perf-fast-dev --project-directory docker -f docker/compose.dev.yaml)

# ── docker compose 全栈模式 ──
if [ "${1:-}" = "docker" ]; then
    cd docker || exit 1
    [ -f .env ] || { cp .env.example .env; echo "已生成 docker/.env，请填写密码后重新执行"; exit 1; }
    docker compose up -d --build
    exit
fi

echo "============================================"
echo "  PerfFast 一键启动 (dev)"
echo "============================================"

# ── 0. 首次运行生成开发配置 ──
[ -f .env ] || cp .env.example .env
[ -f backend/env/.env.dev ] || {
    cp backend/env/.env.example backend/env/.env.dev
    sed -i "s|^DATABASE_TYPE = .*|DATABASE_TYPE = postgres|; s|^DATABASE_HOST = .*|DATABASE_HOST = 127.0.0.1|; s|^DATABASE_PORT = .*|DATABASE_PORT = 5436|; s|^DATABASE_USER = .*|DATABASE_USER = postgres|; s|^DATABASE_PASSWORD = .*|DATABASE_PASSWORD = 123456|; s|^REDIS_PORT = .*|REDIS_PORT = 6382|; s|^REDIS_PASSWORD = .*|REDIS_PASSWORD = ''|; s|^SECRET_KEY = .*|SECRET_KEY = $(openssl rand -hex 32)|" backend/env/.env.dev
    echo "已生成 backend/env/.env.dev（PostgreSQL 5436/123456，Redis 6382 无密码，对齐 docker/compose.dev.yaml）"
}
[ -f frontend/web/.env ] || cp frontend/web/.env.example frontend/web/.env
[ -f frontend/web/.env.development ] || cp frontend/web/.env.development.example frontend/web/.env.development

command -v curl >/dev/null || { echo "缺少 curl，无法检查后端是否就绪"; exit 1; }

echo "[1/3] 启动基础设施 (PostgreSQL:5436 / Redis:6382)..."
"${DEV_COMPOSE[@]}" up -d || exit 1

echo "等待 PostgreSQL 就绪（首次初始化约 30s）..."
POSTGRES_READY=0
for _ in $(seq 1 120); do
    if [ "$("${DEV_COMPOSE[@]}" ps postgres --format '{{.Health}}' 2>/dev/null)" = healthy ]; then
        POSTGRES_READY=1
        break
    fi
    sleep 1
done
[ "$POSTGRES_READY" -eq 1 ] || { echo "PostgreSQL 就绪超时，停止启动"; exit 1; }

echo "[2/3] 启动后端 (端口8001, dev 自动热重载)..."
(cd backend && uv sync --extra postgres --quiet) || exit 1
uv run --directory backend main.py run --env=dev &
BACK_PID=$!
FRONT_PID=""
trap 'kill "$BACK_PID" ${FRONT_PID:+"$FRONT_PID"} 2>/dev/null || true' EXIT

# Vite 会自动打开浏览器；必须等后端完成 lifespan 初始化，避免已有登录态
# 立即请求用户信息失败，导致路由守卫跳转到 /500。
echo "等待后端就绪（最多 120s）..."
BACKEND_READY=0
BACKEND_DEADLINE=$((SECONDS + 120))
while [ "$SECONDS" -lt "$BACKEND_DEADLINE" ]; do
    if ! kill -0 "$BACK_PID" 2>/dev/null; then
        echo "后端进程已退出，请检查上方错误日志，停止启动前端"
        exit 1
    fi
    if curl --fail --silent --output /dev/null --connect-timeout 1 --max-time 1 http://127.0.0.1:8001/docs; then
        BACKEND_READY=1
        break
    fi
    sleep 1
done
[ "$BACKEND_READY" -eq 1 ] || { echo "后端就绪超时，请检查上方错误日志，停止启动前端"; exit 1; }

echo "[3/3] 启动前端 (Vite)..."
[ -d frontend/web/node_modules ] || (cd frontend/web && pnpm install) || exit 1
pnpm --dir frontend/web run dev &
FRONT_PID=$!

echo ""
echo "后端已就绪，前端启动中: 后端 http://127.0.0.1:8001/docs | 前端 http://127.0.0.1:5180"
echo "启用 Milvus 全家桶: ${DEV_COMPOSE[*]} --profile milvus up -d"
echo "Ctrl+C 停止前后端 | ./stop.sh 停止全部（含 docker 基础设施）"
wait
