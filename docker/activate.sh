#!/usr/bin/env bash
# ============================================================
# PerfFast Test 激活：把 incoming 里的发布包装载为运行版本
#
# 用法（服务器上执行）:
#   ./activate.sh <提交号>   预检数据库版本、启动候选版本、初始化标准业务流程后激活
#   ./activate.sh prune      清理旧成功版本，保留当前、上一成功、待激活及失败制品
#   ./activate.sh list       列出发布包与激活记录
# ============================================================
{
set -euo pipefail
shopt -s inherit_errexit
umask 022

# 同一段探针运行在构建环境和任一发布镜像中，旧镜像无需预装该脚本。
migration_probe() {
    cat <<'PY'
import asyncio
import os
import sys
import warnings

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import NullPool


class PreflightError(Exception):
    pass


async def database_revisions():
    from app.config.setting import settings

    if settings.DATABASE_TYPE != "postgres":
        raise PreflightError("Test 发布仅支持 PostgreSQL")
    engine = create_async_engine(settings.ASYNC_DB_URI, poolclass=NullPool, connect_args={"timeout": 10})

    def read_versions(connection):
        return (
            inspect(connection).get_table_names(),
            MigrationContext.configure(connection).get_current_heads(),
        )

    try:
        async with engine.begin() as connection:
            await connection.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY"))
            await connection.execute(text("SET LOCAL statement_timeout = '5s'"))
            return await connection.run_sync(read_versions)
    finally:
        await engine.dispose()


def main():
    database = sys.argv[1:] == ["--database"]
    if database:
        # 与镜像的启动命令 main.py run --env=prod 一致。
        os.environ["ENVIRONMENT"] = "prod"
    with warnings.catch_warnings():
        warnings.filterwarnings("error", module=r"alembic(?:\..*)?")
        script = ScriptDirectory.from_config(Config("alembic.ini"))
        heads = script.get_heads()
        if len(heads) != 1:
            raise PreflightError(f"迁移链须只有一个 head，实际为 {len(heads)} 个")
        head = heads[0]
        known = {revision.revision for revision in script.walk_revisions()}
    if not database:
        print(head)
        return

    async def read_snapshot():
        return await asyncio.wait_for(database_revisions(), timeout=25)

    tables, current = asyncio.run(read_snapshot())
    if not tables and not current:
        print(head, "-")
        return
    if "sys_menu" not in tables or not current:
        raise PreflightError("现有库结构或版本记录不完整，请核对 sys_menu 和 alembic_version")
    if set(current) - known:
        raise PreflightError("目标库含候选镜像无法识别的 Alembic revision，请核对迁移历史")

    # 使用 Alembic 的升级路径算法，能解析合法的分支合并以及多个库内 revision。
    list(script.iterate_revisions(head, current, implicit_base=True))
    print(head, ",".join(sorted(current)))


try:
    main()
except PreflightError as exc:
    sys.exit(f"Alembic 预检失败：{exc}")
except Exception as exc:
    # 配置异常和数据库异常的完整文本可能包含连接信息。
    sys.exit(f"Alembic 预检失败（{type(exc).__name__}），请核对迁移文件与数据库连接")
PY
}

if [[ $# == 1 && ${1:-} == --check-migrations ]]; then
    migration_probe | python -
    exit
fi

BASE="${PERFFAST_REMOTE_BASE:-/opt/perffast}"
ENV_FILE="$BASE/env.test"
PROJECT=perffast-test
resolve() { command -v "$1" >/dev/null || { echo "缺少工具: $1" >&2; exit 1; }; }
for tool in docker sha256sum tar diff readlink realpath flock timeout cmp; do resolve "$tool"; done

log()  { printf '\033[0;34m[%s] %s\033[0m\n' "$(date '+%H:%M:%S')" "$1"; }
fail() { printf '\033[0;31m[ERROR] %s\033[0m\n' "$1" >&2; exit 1; }

release_compose() (
    local rel="$1"
    shift
    cd "$rel" || return
    local -a docker_cmd=(docker)
    if [[ "$1" == run ]]; then docker_cmd=(timeout 35s docker); fi
    export BACKEND_IMAGE_TAG="$(basename "$rel")"
    export WEB_DIST_DIR="$rel/web"
    export NGINX_CONFIG_FILE="$rel/nginx.test.conf"
    export DATA_DIR="$BASE/data/test"
    export PERFFAST_ENV_FILE="$ENV_FILE"
    "${docker_cmd[@]}" compose --env-file "$ENV_FILE" -p "$PROJECT" "$@"
)

wait_healthy() {
    local service="$1" deadline=$((SECONDS + $2)) status
    while [ "$SECONDS" -lt "$deadline" ]; do
        status="$(docker inspect --format '{{.State.Status}} {{.State.Health.Status}}' "$PROJECT-$service")" || return 1
        case "$status" in
            'running healthy') return 0 ;;
            exited\ *|dead\ *|restarting\ *|*\ unhealthy) return 1 ;;
        esac
        sleep 2
    done
    return 1
}

start_backend() {
    release_compose "$1" up -d --force-recreate backend &&
        wait_healthy backend 120
}

start_web() {
    release_compose "$1" up -d --no-deps nginx &&
        wait_healthy nginx 45 || return 1
    if ! timeout 10s docker exec "$PROJECT-nginx" busybox wget -q -T 5 -O - http://127.0.0.1/ |
        cmp -s "$1/web/dist/index.html" -; then
        log 'Nginx 返回的首页与发布产物不一致或不可用'
        return 1
    fi
}

stop_candidate() {
    if ! release_compose "$RELEASE" down --remove-orphans; then
        # down 局部失败时强制移除仍可能服务的候选容器。
        local running
        docker rm -f "$PROJECT-nginx" "$PROJECT-backend" >/dev/null 2>&1 || true
        running="$(docker ps --format '{{.Names}}')" || return 1
        ! grep -Fxq -e "$PROJECT-nginx" -e "$PROJECT-backend" <<< "$running"
    fi
}

# 失败容器的日志先落到独立目录，便于删除 release 目录/镜像后继续排查。
collect_failure_logs() (
    umask 077
    local stamp file
    stamp="$(date '+%Y%m%d-%H%M%S')"
    file="$BASE/logs/failed-$REVISION-$stamp.log"
    mkdir -p "$BASE/logs" || return 0
    {
        printf 'revision=%s\nfailed_at=%s\n' "$REVISION" "$stamp"
        docker inspect --format 'backend={{.State.Status}} health={{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' \
            "$PROJECT-backend" 2>&1 || true
        printf '\n===== backend logs =====\n'
        docker logs "$PROJECT-backend" 2>&1 || true
        printf '\n===== nginx logs =====\n'
        docker logs "$PROJECT-nginx" 2>&1 || true
    } > "$file" || return 1
    log "失败日志已保存：$file"
)

previous_successful() {
    local history="$BASE/releases/ACTIVATIONS"
    if [[ -f "$history" ]]; then
        awk -v active="$1" 'length($2) == 40 && $2 ~ /^[0-9a-f]+$/ && $2 != active { previous = $2 }
                           END { if (previous != "") print previous }' "$history"
    fi
}

check_database() {
    migration_probe | release_compose "$1" run --rm --no-deps -T -e ENVIRONMENT=prod backend python - --database
}

check_workflows() {
    release_compose "$1" run --rm --no-deps -T -e ENVIRONMENT=prod backend python -m scripts.seed_workflows --dry-run --target-url ""
}

bootstrap_release() {
    log '初始化标准业务流程 ...'
    release_compose "$1" exec -T -e ENVIRONMENT=prod backend python -m scripts.seed_workflows --apply --target-url ""
}

restore_previous() {
    local snapshot previous_head current_db extra
    if "$seed_started"; then
        log '业务流程写入已开始，无法仅凭 Alembic head 确认数据兼容性；停止自动恢复'
        return 1
    fi
    if [[ -z "$PREVIOUS" || "$PREVIOUS" == "$RELEASE" ]]; then
        log '没有可自动恢复的上一版'
        return 1
    fi
    if ! snapshot="$(check_database "$PREVIOUS")"; then
        log '无法确认数据库与上一版兼容，停止自动恢复'
        return 1
    fi
    read -r previous_head current_db extra <<< "$snapshot"
    if [[ -z "$previous_head" || -n "$extra" || "$current_db" != "$previous_head" || "$current_db" != "$database" ]]; then
        log "数据库版本不满足自动恢复条件：激活前 $database，当前 ${current_db:-未知}，上一版 head ${previous_head:-未知}"
        return 1
    fi
    log "数据库仍处于上一版 head $previous_head，尝试恢复上一版服务 $PREVIOUS（不恢复业务数据）..."
    if ! start_backend "$PREVIOUS" || ! start_web "$PREVIOUS"; then
        log '上一版仍未就绪，请人工介入'
        return 1
    fi
}

prune() {
    local active="${1##*/}" previous tag dir history failed=0
    history="$BASE/releases/ACTIVATIONS"
    [[ ! -L "$BASE/incoming" && ! -L "$BASE/releases" && -s "$history" ]] || return 1
    previous="$(previous_successful "$active")" || return 1
    # 只清理明确成功激活过的旧版本；未知、失败、待激活版本保留。
    while IFS= read -r tag; do
        [[ "$tag" =~ ^[a-f0-9]{40}$ && "$tag" != "$active" && "$tag" != "$previous" ]] || continue
        if ! (
            [[ ! -L "$BASE/.publish-$tag.lock" ]] || exit 1
            exec 7>>"$BASE/.publish-$tag.lock"
            flock -n 7 || exit 1
            [[ ! -e "$BASE/incoming/$tag/.pending" && ! -L "$BASE/incoming/$tag/.pending" ]] || exit 0
            for dir in "$BASE/releases/$tag" "$BASE/incoming/$tag"; do
                [[ ! -L "$dir" ]] || exit 1
                if [[ -d "$dir" ]]; then rm -rf -- "$dir" || exit 1; log "已清理 $dir"; fi
            done
            if docker image inspect "perffast-backend:$tag" >/dev/null 2>&1; then
                docker image rm "perffast-backend:$tag" >/dev/null || exit 1
                log "已清理旧镜像 perffast-backend:$tag"
            fi
        ); then
            log "旧版本清理未完成或正在上传：$tag"; failed=1
        fi
    done < <(awk 'length($2)==40 && $2 ~ /^[0-9a-f]+$/ && !seen[$2]++ {print $2}' "$history")
    return "$failed"
}

(( $# == 1 )) || fail '用法: activate.sh <commit>|list|prune|--check-migrations'
[[ "$BASE" == /* && "$BASE" != / && "$(realpath -m -- "$BASE")" == "$BASE" && ! -L "$BASE/incoming" && ! -L "$BASE/releases" && ! -L "$BASE/.activate.lock" ]] || fail '部署路径异常'
case ${1:-} in
    list)
        echo "== incoming =="; ls -1 "$BASE/incoming" 2>/dev/null || true
        echo "== releases =="; ls -1 "$BASE/releases" 2>/dev/null || true
        echo "== current  =="; readlink -f "$BASE/current" 2>/dev/null || echo "(未激活)"
        echo "== 激活记录 =="; cat "$BASE/releases/ACTIVATIONS" 2>/dev/null || true
        exit 0 ;;
    ""|-h|--help)
        printf '用法: activate.sh <commit>|list|prune|--check-migrations\n'; exit 0 ;;
esac

[[ "${1:-}" == prune || "${1:-}" =~ ^[a-f0-9]{40}$ ]] || fail '请输入完整的 Git 提交号'
exec 9>>"$BASE/.activate.lock"
flock -n 9 || fail '已有版本激活或清理任务正在运行'
if [[ "$1" == prune ]]; then
    active="$(readlink -f "$BASE/current")" || fail '无法读取当前版本，跳过清理'
    tag="${active##*/}"
    [[ "$tag" =~ ^[a-f0-9]{40}$ && "$active" == "$BASE/releases/$tag" && -f "$active/docker-compose.yaml" ]] \
        || fail '当前发布目录异常，跳过清理'
    snapshot="$(check_database "$active")" || fail '无法验证当前版本的数据库状态，保留恢复产物'
    read -r head database extra <<< "$snapshot"
    [[ -n "$head" && "$database" == "$head" && -z "$extra" ]] || fail '数据库版本与当前镜像 head 不一致，保留恢复产物'
    prune "$active" || fail '发布产物清理未完成，请检查日志'
    exit 0
fi

REVISION="$1"
INCOMING="$BASE/incoming/$REVISION"
RELEASE="$BASE/releases/$REVISION"
PREVIOUS=
[[ ! -L "$BASE/.publish-$REVISION.lock" ]] || fail '提交锁路径异常'
exec 8>>"$BASE/.publish-$REVISION.lock"
flock -n 8 || fail '该版本正在上传或校验，请重试'
if [[ -L "$BASE/current" ]]; then
    PREVIOUS="$(readlink -f "$BASE/current")"
    previous_tag=${PREVIOUS##*/}
    [[ "$previous_tag" =~ ^[a-f0-9]{40}$ && "$PREVIOUS" == "$BASE/releases/$previous_tag" && -d "$PREVIOUS" && ! -L "$BASE/releases/$previous_tag" && -f "$PREVIOUS/docker-compose.yaml" ]] || fail '当前发布目录异常'
elif [[ -e "$BASE/current" ]]; then
    fail 'current 不是符号链接'
fi

[[ -d "$INCOMING" && ! -L "$INCOMING" ]] || fail "找不到发布包: $INCOMING"
[[ -f "$ENV_FILE" ]] || fail "缺少运行配置: $ENV_FILE"

# ==================== 1. 校验发布包 ====================
log "校验发布包 ..."
files=(docker-compose.yaml nginx.test.conf web.tar.gz backend-image.tar.gz MANIFEST activate.sh)
for file in "${files[@]}" SHA256SUMS; do
    [[ -f "$INCOMING/$file" && ! -L "$INCOMING/$file" ]] || fail "发布包缺少普通文件：$file"
done
( cd "$INCOMING" && sha256sum "${files[@]}" | cmp -s - SHA256SUMS ) || fail '发布包校验失败'
grep -Fxq "commit=$REVISION" "$INCOMING/MANIFEST" || fail 'MANIFEST 与提交号不一致'
grep -Fxq "image=perffast-backend:$REVISION" "$INCOMING/MANIFEST" || fail 'MANIFEST 与镜像不一致'
# 确保实际执行的激活代码就是该制品中的代码。
cmp -s -- "${BASH_SOURCE[0]}" "$INCOMING/activate.sh" || fail '必须执行版本专属 activate.sh'

# ==================== 2. 装载镜像与产物 ====================
log "装载镜像 ..."
docker load -i "$INCOMING/backend-image.tar.gz" >/dev/null
docker image inspect "perffast-backend:$REVISION" >/dev/null 2>&1 || fail "镜像未装载成功"

temporary=
link_dir=
candidate_pending=false
seed_started=false
committed=false
cleanup() {
    local rc=$?
    trap - EXIT
    trap '' INT TERM
    [[ -z "$temporary" ]] || rm -rf -- "$temporary" || true
    [[ -z "$link_dir" ]] || rm -rf -- "$link_dir" || true
    if "$candidate_pending" && ! "$committed"; then
        # current 原子切换已完成时（信号发生在标志更新前），不能再停止新服务。
        if [[ "$PREVIOUS" != "$RELEASE" && "$(readlink -f "$BASE/current" 2>/dev/null || true)" == "$RELEASE" ]]; then
            log '版本指针已切换，保留新服务；请检查激活记录'
        else
            collect_failure_logs || log '失败日志收集失败'
            if stop_candidate; then
                if restore_previous; then log '已恢复上一版服务（未回滚业务数据）';
                else log '无法安全恢复上一版；保留制品，请核对数据库及业务数据'; fi
            else
                log '候选容器停止失败，请立即人工检查'
            fi
        fi
    fi
    exit "$rc"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

temporary="$(mktemp -d "$BASE/releases/.unpack-$REVISION.XXXXXX")"
# Nginx 需要能够遍历挂载目录并读取 Web 文件。
chmod 755 "$temporary"
mkdir -p "$temporary/web/dist"
tar -xzf "$INCOMING/web.tar.gz" -C "$temporary/web/dist"
index="$temporary/web/dist/index.html"
[[ -f "$index" && ! -L "$index" && -s "$index" ]] || fail 'Web 发布包缺少有效首页'
release_files=(docker-compose.yaml nginx.test.conf MANIFEST SHA256SUMS activate.sh)
if [[ -e "$RELEASE" || -L "$RELEASE" ]]; then
    [[ -d "$RELEASE/web/dist" && ! -L "$RELEASE" && ! -L "$RELEASE/web" && ! -L "$RELEASE/web/dist" ]] \
        || fail '已解包版本目录异常'
    for file in "${release_files[@]}"; do
        if [[ "$file" == activate.sh && ! -e "$RELEASE/$file" && ! -L "$RELEASE/$file" ]]; then continue; fi
        [[ ! -L "$RELEASE/$file" ]] && cmp -s "$INCOMING/$file" "$RELEASE/$file" \
            || fail "已解包的 $file 与发布包不一致"
    done
    diff -qr --no-dereference -- "$temporary/web/dist" "$RELEASE/web/dist" \
        || fail '已解包 Web 文件与发布包不一致'
    if [[ ! -e "$RELEASE/activate.sh" ]]; then
        cp "$INCOMING/activate.sh" "$temporary/activate.sh"
        mv -T -- "$temporary/activate.sh" "$RELEASE/activate.sh"
    fi
else
    for file in "${release_files[@]}"; do cp "$INCOMING/$file" "$temporary/"; done
    mv -T -- "$temporary" "$RELEASE"
    temporary=
fi
mkdir -p "$BASE/data/test/uploads" "$BASE/data/test/logs"

# ==================== 3. 在停旧服务前执行只读预检 ====================
log "检查目标库 Alembic 版本 ..."
before="$(check_database "$RELEASE")" || fail '数据库预检未通过，当前服务保留'
read -r target database extra <<< "$before"
[[ -n "$target" && -n "$database" && -z "$extra" ]] || fail '数据库预检结果异常，当前服务保留'
[[ "$database" != - || -z "$PREVIOUS" ]] || fail '已有运行版本但目标库为空，请核对数据库配置，当前服务保留'
log "目标库版本 $database，候选镜像 head $target"
if [[ "$database" != - ]]; then
    log '只读预检标准业务流程 ...'
    check_workflows "$RELEASE" || fail '标准业务流程预检未通过，当前服务保留'
fi

# ==================== 4. 停旧起新 ====================
# 对相同版本且健康的服务直接返回；仍已验证制品及数据库。
if [[ "$PREVIOUS" == "$RELEASE" && "$database" == "$target" ]] &&
    wait_healthy backend 5 && wait_healthy nginx 5 &&
    timeout 10s docker exec "$PROJECT-nginx" busybox wget -q -T 5 -O - http://127.0.0.1/ | cmp -s "$RELEASE/web/dist/index.html" -; then
    # 未完成历史记录的中断发布不能伪装为幂等成功。
    if [[ -f "$BASE/releases/ACTIVATIONS" ]] && awk -v rev="$REVISION" 'END {exit ($2!=rev)}' "$BASE/releases/ACTIVATIONS"; then
        rm -f -- "$INCOMING/.pending"
        log "当前版本已健康运行：$REVISION"
        exit 0
    fi
fi
if [[ "$database" != "$target" ]]; then
    log '检测到数据库迁移；请确保已有可恢复的数据库备份。本脚本不会自动降级数据库。'
fi
# 从停旧服务开始，所有失败和 INT/TERM 共用恢复逻辑。
candidate_pending=true
if [[ -n "$PREVIOUS" ]]; then
    log '停止当前版本 ...'
    release_compose "$PREVIOUS" down --remove-orphans || fail '停止当前版本失败'
fi
log "启动 $REVISION ..."
start_backend "$RELEASE" || fail '后端启动失败'
seed_started=true
bootstrap_release "$RELEASE" || fail '标准业务流程初始化失败'
start_web "$RELEASE" || fail '前端启动或首页校验失败'
after="$(check_database "$RELEASE")" || fail '激活后数据库检查失败'
read -r after_head after_db extra <<< "$after"
[[ "$after_head" == "$target" && "$after_db" == "$target" && -z "$extra" ]] || fail '激活后数据库版本与候选 head 不一致'

# ==================== 5. 原子切换与记录 ====================
link_dir="$(mktemp -d "$BASE/.current.XXXXXX")"
ln -s -- "$RELEASE" "$link_dir/current"
mv -Tf -- "$link_dir/current" "$BASE/current"
committed=true
candidate_pending=false
# 指针已切换，记录失败时保留服务和制品，禁止自动清理。
printf '%s %s\n' "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$REVISION" >> "$BASE/releases/ACTIVATIONS" || fail '服务已切换，但激活记录写入失败，请人工核对'
rm -f -- "$INCOMING/.pending" || fail '服务已切换，但待激活标记清除失败'
log "已激活 $REVISION"
prune "$RELEASE" || log '发布产物清理未完成，可用 prune 重试'
HTTP_PORT="$(awk -F= '/^HTTP_PORT=/{gsub(/ /,"",$2); print $2}' "$ENV_FILE")"
log "完成。入口 http://$(hostname -I | awk '{print $1}'):${HTTP_PORT:-5181}"
}
