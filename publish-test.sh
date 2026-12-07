#!/usr/bin/env bash
# PerfFast test release: verify -> build -> seal -> transfer -> optional activate.
{
set -euo pipefail
shopt -s inherit_errexit
umask 022

log() { printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*" >&2; }
fail() { log "ERROR: $*"; exit 1; }
step() (
    set -euo pipefail
    local_label=$1; shift
    started=$SECONDS
    log "开始：$local_label"
    trap 'rc=$?; log "结束：$local_label (rc=$rc, $((SECONDS-started))s)"' EXIT
    "$@"
)
pair() (
    set -euo pipefail
    "$1" & a=$!
    "$2" & b=$!
    trap 'wait "$a" "$b" 2>/dev/null || true' EXIT
    rc=0
    wait "$a" || rc=$?
    wait "$b" || rc=$?
    trap - EXIT
    exit "$rc"
)

(( $# <= 1 )) || fail '参数错误，见 --help'
case ${1:-} in
    --help|-h)
        cat <<'HELP'
用法：./publish-test.sh [--deploy]（默认仅上传）
PERFFAST_RELEASE_TEST_SCOPE=full|core（默认 full）
PERFFAST_RELEASE_TEST_TIMEOUT=900（秒，后端 pytest）
PERFFAST_RELEASE_PARALLEL_BUILD=1|0（默认 1）
PERFFAST_INDEX_V5_FILE：覆盖 V5 Excel 路径
PERFFAST_SSH_HOST / PERFFAST_SSH_KEY / PERFFAST_REMOTE_BASE：部署连接配置
HELP
        exit 0 ;;
    --deploy) deploy=1 ;;
    '') deploy=0 ;;
    *) fail '参数错误，见 --help' ;;
esac
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
scope=${PERFFAST_RELEASE_TEST_SCOPE:-full}
seconds=${PERFFAST_RELEASE_TEST_TIMEOUT:-$([[ $scope == core ]] && echo 180 || echo 900)}
parallel=${PERFFAST_RELEASE_PARALLEL_BUILD:-1}
host=${PERFFAST_SSH_HOST:-ecs-user@172.16.36.41}
key=${PERFFAST_SSH_KEY:-$HOME/.ssh/sopfast_t41}
base=${PERFFAST_REMOTE_BASE:-/opt/perffast}
[[ $scope == core || $scope == full ]] || fail '测试范围只接受 core/full'
[[ $seconds =~ ^[1-9][0-9]*$ ]] || fail '测试超时须为正整数'
[[ $parallel == 0 || $parallel == 1 ]] || fail '并行构建只接受 0/1'
[[ $host =~ ^[a-zA-Z0-9][a-zA-Z0-9_.@-]*$ ]] || fail 'SSH 主机格式错误'
[[ $base =~ ^/[a-zA-Z0-9_/-]+$ && $base != / && $base != *//* && $base != */ ]] || fail '远端目录格式错误'
for tool in git uv pnpm node docker ssh rsync flock timeout tar gzip sha256sum realpath cmp; do
    command -v "$tool" >/dev/null || fail "缺少工具：$tool"
done
[[ -f $key ]] || fail "缺少 SSH 私钥：$key"
mkdir -p .release
[[ ! -L .release && ! -L .release/.publish.lock ]] || fail '本地发布路径异常'
exec 9>>.release/.publish.lock
flock -n 9 || fail '已有本地发布任务运行'
revision=$(git rev-parse HEAD)
assert_source() {
    [[ $(git branch --show-current) == main && $(git rev-parse HEAD) == "$revision" && -z $(git status --porcelain) ]] || fail '必须使用干净且未变化的 main'
}
assert_source
step '同步远端 main 引用' git fetch origin main --quiet
[[ $revision == "$(git rev-parse refs/remotes/origin/main)" ]] || fail '本地 main 与 origin/main 不一致'
version=$(git show "$revision:VERSION")
version=${version#"${version%%[![:space:]]*}"}
version=${version%"${version##*[![:space:]]}"}
[[ -n $version && $version != *$'\n'* && $version != *$'\r'* ]] || fail 'VERSION 须为单行版本号'

index=${PERFFAST_INDEX_V5_FILE:-docs/business/经营合约指标库 v5.xlsx}
[[ -f $index && -f frontend/web/.env.production ]] || fail '缺少 V5 Excel 或 frontend/web/.env.production'
index=$(realpath -- "$index")
# 仅保存聚合指纹，不把环境变量内容写进 MANIFEST。
input_fingerprint() (
    set -euo pipefail
    {
        printf 'commit=%s\n' "$revision"
        printf 'index='; sha256sum < "$index"
        for f in .env .env.local .env.production .env.production.local; do
            if [[ -f frontend/web/$f ]]; then
                printf '%s=' "$f"; sha256sum < "frontend/web/$f"
            else
                printf '%s=absent\n' "$f"
            fi
        done
        while IFS= read -r name; do
            case $name in VITE_*|NODE_ENV|NODE_OPTIONS|BROWSERSLIST_ENV|BROWSERSLIST)
                printf '%s=%s\0' "$name" "${!name}" ;;
            esac
        done < <(compgen -e | LC_ALL=C sort)
        printf 'uv=%s\npnpm=%s\nnode=%s\n' "$(uv --version)" "$(pnpm --version)" "$(node --version)"
    } | sha256sum | cut -d ' ' -f 1
)
inputs=$(input_fingerprint)
assert_inputs() {
    assert_source
    local current
    current=$(input_fingerprint) || fail '读取构建输入失败'
    [[ $current == "$inputs" ]] || fail '构建输入已变化，请重新执行'
}

verify_backend() (
    while IFS= read -r var; do
        case $var in DATABASE_*|REDIS_*|AI_INTEGRATION_PG) unset "$var" ;; esac
    done < <(compgen -e)
    export ENVIRONMENT=dev DEBUG=false LOGGER_LEVEL=WARNING
    cd backend
    runner=(uv run --locked --group dev --extra sqlite)
    step 'Alembic 迁移链' env DATABASE_TYPE=sqlite timeout 30s "${runner[@]}" bash ../docker/activate.sh --check-migrations
    step '激活脚本测试' timeout 30s "${runner[@]}" python -m unittest discover -s ../docker/tests -p test_activate.py
    tests=()
    if [[ $scope == core ]]; then
        tests=(tests/test_main.py tests/test_ai_harness.py tests/test_ai_rag.py tests/test_review_calc.py tests/test_index_v5_migration.py tests/test_menu_icon_reconciliation.py tests/test_menu_org_move.py)
    fi
    step '后端测试' timeout "$seconds" \
    "${runner[@]}" python -u -m pytest \
    -v --tb=short --durations=10 \
    -o faulthandler_timeout=60 \
    "${tests[@]}"
    step '后端 lint' "${runner[@]}" python -m ruff check --no-fix --select E9,F821,F822,F823 app tests main.py scripts
)
verify_frontend() (
    step '锁定前端依赖' pnpm --dir frontend/web install --frozen-lockfile --prefer-offline
    step '前端测试' pnpm --dir frontend/web test
)
log "发布 v$version ($revision)，测试范围：$scope"
[[ $scope != core ]] || log '注意：core 沿用原专项清单，不代表完整审批流测试。'
pair verify_backend verify_frontend
assert_inputs

files=(docker-compose.yaml nginx.test.conf web.tar.gz backend-image.tar.gz MANIFEST activate.sh)
release=.release/$revision
tmp=''
cleanup() { [[ -z $tmp ]] || rm -rf -- "$tmp"; }
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

if [[ ! -e $release && ! -L $release ]]; then
    tmp=$(mktemp -d ".release/.build-$revision.XXXXXX")
    snapshot=backend/sql/index_v5.release.json
    mkdir -p "$tmp/private/backend/sql"
    # 使用 Excel 的独立副本，避免导入过程中外部文件被替换。
    cp -- "$index" "$tmp/index.xlsx"
    [[ $(sha256sum < "$tmp/index.xlsx") == "$(sha256sum < "$index")" ]] || fail 'Excel 快照不一致'
    assert_inputs
    build_backend() (
        step '提取 V5 指标定稿' bash -c 'cd backend && DEBUG=false uv run --locked --extra sqlite python -m scripts.import_index_v5 --file "../$1/index.xlsx" --export-json "../$1/private/$2"' _ "$tmp" "$snapshot"
        git archive --format=tar -o "$tmp/context.tar" "$revision"
        tar -rf "$tmp/context.tar" -C "$tmp/private" "$snapshot"
        step '构建后端镜像' docker build --network=host -f docker/backend/Dockerfile -t "perffast-backend:$revision" - < "$tmp/context.tar"
        step '导出后端镜像' bash -o pipefail -c 'umask 077; docker save "$1" | gzip -1 > "$2"' _ "perffast-backend:$revision" "$tmp/backend-image.tar.gz"
        rm -rf -- "$tmp/context.tar" "$tmp/private" "$tmp/index.xlsx"
    )
    build_web() (
        step '构建 Web' pnpm --dir frontend/web build
        step '打包 Web' tar -czf "$tmp/web.tar.gz" -C frontend/web/dist .
    )
    if [[ $parallel == 1 ]]; then pair build_backend build_web; else build_backend; build_web; fi
    assert_inputs
    # 直接取提交中的部署文件，不混入工作区内容。
    git show "$revision:docker/docker-compose.yaml" > "$tmp/docker-compose.yaml"
    git show "$revision:docker/nginx/nginx.test.conf" > "$tmp/nginx.test.conf"
    git show "$revision:docker/activate.sh" > "$tmp/activate.sh"
    printf 'commit=%s\nversion=%s\nimage=perffast-backend:%s\nbuilt_at=%s\ninputs=%s\n' "$revision" "$version" "$revision" "$(date '+%Y-%m-%dT%H:%M:%S%z')" "$inputs" > "$tmp/MANIFEST"
    ( cd "$tmp"; sha256sum "${files[@]}" > SHA256SUMS )
    assert_inputs
    mv -T -- "$tmp" "$release"
    tmp=''
else
    log "复用本地发布包：$revision"
fi
[[ -d $release && ! -L $release ]] || fail '发布目录异常'
for f in "${files[@]}" SHA256SUMS; do
    [[ -f $release/$f && ! -L $release/$f ]] || fail "发布包缺少普通文件：$f"
done
grep -Fxq "commit=$revision" "$release/MANIFEST" || fail 'MANIFEST 提交不一致'
grep -Fxq "inputs=$inputs" "$release/MANIFEST" || fail '缓存输入不一致或旧格式；禁止覆盖同提交制品，请通过新提交发布'
( cd "$release"; sha256sum "${files[@]}" | cmp -s - SHA256SUMS ) || fail '本地制品校验失败'
digest=$(sha256sum < "$release/SHA256SUMS"); digest=${digest%% *}

ssh_opts=(-i "$key" -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=3)
ssh_remote=(ssh "${ssh_opts[@]}" "$host")
# rsync 自己解析 -e 字符串，双单引号表示路径中的一个单引号。
transport="ssh -i '${key//\'/\'\'}' -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=10 -o ServerAliveInterval=30 -o ServerAliveCountMax=3"
remote_state() {
    "${ssh_remote[@]}" bash -s -- "$base" "$revision" "$digest" "$1" "${files[@]}" <<'REMOTE'
set -euo pipefail
umask 022
base=$1; revision=$2; digest=$3; action=$4; shift 4
files=("$@")
incoming=$base/incoming
staged=$incoming/.upload-$revision-$digest
accepted=$incoming/$revision
lock=$base/.publish-$revision.lock
[[ $(realpath -m -- "$base") == "$base" ]] || exit 1
mkdir -p -- "$incoming" "$base/releases"
[[ ! -L $incoming && ! -L $base/releases && ! -L $lock ]] || exit 1
exec 8>>"$lock"; flock 8
verify() (
    cd -- "$1" || exit 1
    for f in "${files[@]}" SHA256SUMS; do [[ -f $f && ! -L $f ]] || exit 1; done
    printf '%s  SHA256SUMS\n' "$digest" | sha256sum --check --status || exit 1
    sha256sum --strict --check --status SHA256SUMS
)
if [[ -e $accepted || -L $accepted ]]; then
    [[ -d $accepted && ! -L $accepted ]] && verify "$accepted" || { echo '同提交远端制品冲突或损坏' >&2; exit 1; }
elif [[ $action == prepare ]]; then
    mkdir -p -- "$staged"
    [[ -d $staged && ! -L $staged ]] || exit 1
    echo UPLOAD; exit 0
else
    [[ -d $staged && ! -L $staged ]] && verify "$staged" || { echo '远端制品校验失败' >&2; exit 1; }
    mv -T -- "$staged" "$accepted"
fi
# 待激活标记：自动清理不得删除已验收、尚未激活的包。
# 只在最终验收或复用已验收包时创建；与 prune 共用提交锁。
[[ ! -L $accepted/.pending ]] || exit 1
: > "$accepted/.pending"
# 固定入口仅分派，不携带版本部署逻辑；原子替换旧公共脚本。
temp=$(mktemp "$base/.activate.XXXXXX")
trap 'rm -f -- "$temp"' EXIT
cat > "$temp" <<'DISPATCH'
#!/usr/bin/env bash
set -euo pipefail
base=${PERFFAST_REMOTE_BASE:-/opt/perffast}
export PERFFAST_REMOTE_BASE="$base"
(( $# == 1 )) || { echo '用法: activate.sh <commit>|list|prune' >&2; exit 2; }
case $1 in
    list)
        for dir in incoming releases; do echo "== $dir =="; ls -1 "$base/$dir"; done
        echo '== current =='; readlink -f "$base/current" || true
        echo '== ACTIVATIONS =='; if [[ -f $base/releases/ACTIVATIONS ]]; then cat "$base/releases/ACTIVATIONS"; fi
        ;;
    prune)
        current=$(readlink -f "$base/current")
        tag=${current##*/}
        [[ $tag =~ ^[0-9a-f]{40}$ && $current == "$base/releases/$tag" && -f $current/activate.sh && ! -L $current/activate.sh ]] || { echo '当前版本尚未安装新激活协议，请先激活新版' >&2; exit 1; }
        exec bash "$current/activate.sh" prune ;;
    *)
        [[ $1 =~ ^[0-9a-f]{40}$ ]] || exit 2
        script="$base/incoming/$1/activate.sh"
        [[ -f $script && ! -L $script ]] || { echo '缺少版本激活脚本' >&2; exit 1; }
        exec bash "$script" "$1" ;;
esac
DISPATCH
chmod 755 "$temp"
if [[ ! -f $base/activate.sh || -L $base/activate.sh ]] || ! cmp -s "$temp" "$base/activate.sh"; then
    mv -Tf -- "$temp" "$base/activate.sh"
fi
# 同摘要的并发上传可能留下 staging，仅在已验收后清理。
if [[ -d $staged && ! -L $staged ]]; then rm -rf -- "$staged"; fi
echo READY
REMOTE
}
state=$(step '检查远端制品' remote_state prepare)
case $state in
    UPLOAD)
        sources=(); for f in "${files[@]}" SHA256SUMS; do sources+=("$release/$f"); done
        step '上传制品' rsync -a --partial --delay-updates --info=progress2 --stats --human-readable \
            -e "$transport" --rsync-path="flock '$base/.publish-$revision.lock' rsync" \
            "${sources[@]}" "$host:$base/incoming/.upload-$revision-$digest/"
        state=$(step '远端校验与接收' remote_state accept)
        [[ $state == READY ]] || fail '服务器未确认制品' ;;
    READY) log '远端制品已校验，跳过上传' ;;
    *) fail "未知远端状态：$state" ;;
esac
activation="PERFFAST_REMOTE_BASE='$base' bash '$base/incoming/$revision/activate.sh' '$revision'"
if [[ $deploy == 1 ]]; then
    step "激活 $revision" "${ssh_remote[@]}" "$activation"
else
    log "仅上传完成，服务器手动激活命令："
    printf '%s\n' "$activation"
fi
}
