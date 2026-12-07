#!/usr/bin/env bash
# 整体解析后再执行，运行期间编辑脚本不会改变本轮后续命令。
{
set -euo pipefail
umask 022

log() { printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$1"; }
fail() { printf '[ERROR] %s\n' "$1" >&2; exit 1; }

# 步骤进度（与 SopFast 的 release-steps.sh 同形）：开始、完成/失败各打一行，带耗时。
release_step() (
    label="$1"
    shift
    started=$SECONDS
    printf '[发布] 开始：%s\n' "$label" >&2
    trap 'status=$?; printf "[发布] %s：%s，耗时 %ss\n" "$([[ $status == 0 ]] && echo 完成 || echo 失败)" "$label" "$((SECONDS - started))" >&2' EXIT
    "$@"
)

# 并行跑两个互不依赖的步骤；任一失败也要等另一方收尾后再返回失败。
release_pair() (
    "$1" &
    first_pid=$!
    "$2" &
    second_pid=$!
    trap 'wait "$first_pid" "$second_pid" 2>/dev/null || true' EXIT
    status=0
    wait "$first_pid" || status=$?
    wait "$second_pid" || status=$?
    exit "$status"
)

if (( $# > 1 )); then
    echo '不接受额外参数，见 --help' >&2
    exit 2
fi
case ${1:-} in
    --help|-h)
        echo '用法：./publish-test.sh [--deploy]（默认仅上传；--deploy 上传后激活）'
        echo 'PERFFAST_RELEASE_TEST_SCOPE=core|full（默认 core）'
        echo 'PERFFAST_INDEX_V5_FILE 可覆盖构建时使用的 V5 Excel 路径'
        echo 'PERFFAST_SSH_HOST、PERFFAST_SSH_KEY、PERFFAST_REMOTE_BASE 可覆盖部署连接配置'
        exit 0 ;;
    --deploy) mode=deploy ;;
    "") mode=upload ;;
    *) echo '不接受该参数，见 --help' >&2; exit 2 ;;
esac

cd "$(dirname "${BASH_SOURCE[0]}")"
test_scope="${PERFFAST_RELEASE_TEST_SCOPE:-core}"
[[ "$test_scope" == core || "$test_scope" == full ]] || fail 'PERFFAST_RELEASE_TEST_SCOPE 只接受 core 或 full'
host="${PERFFAST_SSH_HOST:-ecs-user@172.16.36.41}"
key="${PERFFAST_SSH_KEY:-$HOME/.ssh/sopfast_t41}"
remote_base="${PERFFAST_REMOTE_BASE:-/opt/perffast}"
[[ "$host" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.@-]*$ ]] || fail 'SSH 主机须为别名或 user@host'
[[ "$remote_base" =~ ^/[a-zA-Z0-9_/-]+$ && "$remote_base" != / && "$remote_base" != *//* && "$remote_base" != */ ]] \
    || fail '远端目录须为独立绝对路径，且不含尾部斜杠'
for tool in git uv pnpm docker ssh rsync flock timeout tar gzip sha256sum; do
    command -v "$tool" >/dev/null || fail "缺少工具：$tool"
done
[[ -f "$key" ]] || fail "缺少 SSH 私钥：$key"
[[ "$(git branch --show-current)" == main ]] || fail '请先切换到 main'
[[ -z "$(git status --porcelain)" ]] || fail '工作区存在未提交文件或修改'
git fetch origin main --quiet
revision="$(git rev-parse HEAD)"
[[ "$revision" == "$(git rev-parse refs/remotes/origin/main)" ]] || fail '本地 main 与 origin/main 不一致'
version="$(git show "$revision:VERSION")"
version="${version#"${version%%[![:space:]]*}"}"
version="${version%"${version##*[![:space:]]}"}"
[[ -n "$version" && "$version" != *$'\n'* && "$version" != *$'\r'* ]] || fail 'VERSION 须包含单行版本号'

mkdir -p .release
exec 9>.release/.publish.lock
flock -n 9 || fail '已有本地发布任务正在运行'

assert_source() {
    [[ "$(git branch --show-current)" == main && "$(git rev-parse HEAD)" == "$revision" && -z "$(git status --porcelain)" ]] \
        || fail '发布期间源码或分支已变化，请重新执行'
}

# 后端与前端测试互不依赖，并行跑；cd 与 unset 放在子 shell 内，不污染主流程。
verify_backend() (
    # conftest 使用临时 SQLite 和模拟 Redis，清除调用环境的连接覆盖。
    while IFS= read -r variable; do
        case "$variable" in DATABASE_*|REDIS_*|AI_INTEGRATION_PG) unset "$variable" ;; esac
    done < <(compgen -e)
    export ENVIRONMENT=dev DEBUG=false LOGGER_LEVEL=WARNING
    cd backend
    release_step 'Alembic 迁移链检查' env DATABASE_TYPE=sqlite timeout 30s \
        uv run --group dev --extra sqlite bash ../docker/activate.sh --check-migrations
    release_step '激活脚本测试' timeout 30s uv run --group dev --extra sqlite \
        python -m unittest discover -s ../docker/tests -p test_activate.py
    tests=()
    if [[ "$test_scope" == core ]]; then
        tests=(
            tests/test_main.py tests/test_ai_harness.py tests/test_ai_rag.py
            tests/test_review_calc.py tests/test_index_v5_migration.py
            tests/test_menu_icon_reconciliation.py tests/test_menu_org_move.py
        )
    fi
    release_step 后端测试 timeout 180s uv run --group dev --extra sqlite python -m pytest -q --tb=short "${tests[@]}"
    # 仓库仍有存量格式告警，发布检查阻止语法和未定义名称错误。
    release_step 后端lint uv run --group dev --extra sqlite python -m ruff check --no-fix --select E9,F821,F822,F823 app tests main.py scripts
)

verify_frontend() (
    release_step 前端测试 pnpm --dir frontend/web test
)

log "检查提交 $revision（v$version），测试范围 $test_scope"
release_pair verify_backend verify_frontend
assert_source

files=(docker-compose.yaml nginx.test.conf web.tar.gz backend-image.tar.gz MANIFEST activate.sh)
release=".release/$revision"
temporary=
cleanup() {
    if [[ -n "$temporary" ]]; then rm -rf -- "$temporary"; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ ! -e "$release" && ! -L "$release" ]]; then
    [[ -f frontend/web/.env.production ]] || fail '缺少 frontend/web/.env.production'
    temporary="$(mktemp -d ".release/.build-$revision.XXXXXX")"
    index_source="${PERFFAST_INDEX_V5_FILE:-docs/business/经营合约指标库 v5.xlsx}"
    [[ -f "$index_source" ]] || fail '缺少 V5 指标库 Excel，请设置 PERFFAST_INDEX_V5_FILE'
    index_source="$(realpath "$index_source")"
    index_snapshot=backend/sql/index_v5.release.json
    private_context="$temporary/private"
    mkdir -p "$private_context/backend/sql"
    export_index_snapshot() (
        cd backend
        DEBUG=false uv run --frozen --extra sqlite python -m scripts.import_index_v5 \
            --file "$index_source" --export-json "../$private_context/$index_snapshot"
    )
    release_step '提取 V5 指标定稿' export_index_snapshot
    release_step '构建 Web' pnpm --dir frontend/web build
    assert_source

    # 提交源码与经过校验的 V5 导入数据组成镜像上下文。
    # --network=host：本机 BuildKit 构建容器直连外网会断流（实测 200kB/s 后超时），走宿主网络才正常。
    build_backend() {
        local context="$temporary/backend-context.tar"
        git archive --format=tar -o "$context" "$revision"
        tar -rf "$context" -C "$private_context" "$index_snapshot"
        docker build --network=host -f docker/backend/Dockerfile -t "perffast-backend:$revision" - < "$context"
        rm -f -- "$context"
    }
    release_step '构建后端镜像' build_backend
    rm -rf -- "$private_context"
    pack_release() {
        cp docker/docker-compose.yaml docker/nginx/nginx.test.conf docker/activate.sh "$temporary/"
        tar -czf "$temporary/web.tar.gz" -C frontend/web/dist .
        ( umask 077; docker save "perffast-backend:$revision" | gzip -1 > "$temporary/backend-image.tar.gz" )
    }
    release_step '打包发布物' pack_release
    printf 'commit=%s\nversion=%s\nimage=perffast-backend:%s\nbuilt_at=%s\n' \
        "$revision" "$version" "$revision" "$(date '+%Y-%m-%dT%H:%M:%S%z')" > "$temporary/MANIFEST"
    ( cd "$temporary" && sha256sum "${files[@]}" > SHA256SUMS )
    assert_source
    mv -T -- "$temporary" "$release"
    temporary=
else
    log "复用本地发布包 $revision"
fi
[[ -d "$release" && ! -L "$release" ]] || fail '发布目录异常'
for file in "${files[@]}" SHA256SUMS; do
    [[ -f "$release/$file" && ! -L "$release/$file" ]] || fail "发布包缺少普通文件 $file"
done
grep -Fxq "commit=$revision" "$release/MANIFEST" || fail 'MANIFEST 与提交不一致'
( cd "$release" && sha256sum "${files[@]}" | cmp -s - SHA256SUMS ) || fail '本地发布包校验失败'
digest="$(sha256sum "$release/SHA256SUMS")"
digest="${digest%% *}"

ssh_options=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10)
ssh_remote=(ssh "${ssh_options[@]}" "$host")
# rsync 的 -e 接收命令字符串，按其规则为密钥路径加引号。
ssh_transport="ssh -i '${key//\'/\'\'}' -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10"
remote_state() {
    "${ssh_remote[@]}" bash -s -- "$remote_base" "$revision" "$digest" "$1" <<'REMOTE'
set -euo pipefail
base=$1
revision=$2
digest=$3
action=$4
incoming="$base/incoming"
staged="$incoming/.upload-$revision-$digest"
accepted="$incoming/$revision"
mkdir -p -- "$incoming" "$base/releases"
[[ "$(realpath "$base")" == "$base" && ! -L "$incoming" && ! -L "$base/releases" && ! -L "$base/.publish-$revision.lock" ]] \
    || { echo '远端发布路径异常' >&2; exit 1; }
exec 8>>"$base/.publish-$revision.lock"
flock 8
verify() (
    cd "$1"
    for file in docker-compose.yaml nginx.test.conf web.tar.gz backend-image.tar.gz MANIFEST activate.sh SHA256SUMS; do
        [[ -f "$file" && ! -L "$file" ]] || exit 1
    done
    printf '%s  SHA256SUMS\n' "$digest" | sha256sum --check --status
    sha256sum --strict --check --quiet SHA256SUMS
)
if [[ -e "$accepted" || -L "$accepted" ]]; then
    [[ -d "$accepted" && ! -L "$accepted" ]] && verify "$accepted" \
        || { echo '远端已有同提交的不同产物，停止覆盖' >&2; exit 1; }
elif [[ "$action" == prepare ]]; then
    mkdir -p -- "$staged"
    [[ -d "$staged" && ! -L "$staged" ]] || exit 1
    echo UPLOAD
    exit 0
else
    [[ -d "$staged" && ! -L "$staged" ]] && verify "$staged" \
        || { echo '远端上传文件校验失败' >&2; exit 1; }
    mv -T -- "$staged" "$accepted"
fi

if [[ "$action" == accept ]]; then
    script="$(mktemp "$base/.activate.XXXXXX")"
    trap 'rm -f -- "$script"' EXIT
    install -m 755 "$accepted/activate.sh" "$script"
    mv -Tf -- "$script" "$base/activate.sh"
fi
echo READY
REMOTE
}

state="$(release_step '检查服务器发布包' remote_state prepare)"
if [[ "$state" == UPLOAD ]]; then
    sources=()
    for file in "${files[@]}" SHA256SUMS; do sources+=("$release/$file"); done
    release_step '上传发布包' rsync -az --partial --delay-updates --info=progress2 --stats --human-readable \
        -e "$ssh_transport" \
        --rsync-path="flock '$remote_base/.publish-$revision.lock' rsync" \
        "${sources[@]}" "$host:$remote_base/incoming/.upload-$revision-$digest/"
elif [[ "$state" != READY ]]; then
    fail "远端返回未知状态：$state"
fi
[[ "$(release_step '服务器校验发布包' remote_state accept)" == READY ]] || fail '服务器未确认发布包'
log "服务器已校验并接收 $revision"

if [[ "$mode" == deploy ]]; then
    release_step "激活 $revision" \
        "${ssh_remote[@]}" "PERFFAST_REMOTE_BASE='$remote_base' '$remote_base/activate.sh' '$revision'"
else
    log "仅上传完成。激活命令：PERFFAST_REMOTE_BASE='$remote_base' '$remote_base/activate.sh' '$revision'"
fi
}
