# 与 SopFast 同构：base / dependencies / backend 三段，依赖层与运行层分离。
# 基础镜像按摘要固定，升级时显式更新摘要并验证（当前与 SopFast 同一摘要）。
FROM python:3.12-slim@sha256:e695ab189fa2d082b1c61c69a6b888a5adeca61ceeccad107b1ed2a125721a9e AS base
LABEL maintainer="948080782@qq.com"
ENV TZ=Asia/Shanghai
WORKDIR /home

# 依赖层：只放清单文件，代码改动不会触发重装。
# wheel 缓存挂在构建缓存里，不进镜像，重建时直接复用；UV_HTTP_TIMEOUT 应对镜像源抖动。
FROM base AS dependencies
COPY ./backend/pyproject.toml ./backend/uv.lock ./backend/README.md ./
RUN --mount=type=cache,id=perffast-uv,target=/root/.cache/uv,sharing=locked \
    pip install --no-cache-dir --timeout 60 --retries 10 uv==0.12.10 \
        -i https://pypi.tuna.tsinghua.edu.cn/simple \
        --extra-index-url https://mirrors.aliyun.com/pypi/simple/ \
    && UV_HTTP_TIMEOUT=300 UV_LINK_MODE=copy \
       uv sync --frozen --no-dev --no-install-project --extra all-db

# 运行层：venv 单独成层，仅依赖变化时重建
FROM base AS backend
# 依赖层与运行层工作目录都是 /home，venv 内的绝对路径可直接复用
COPY --link --from=dependencies /home/.venv/ /home/.venv/
ENV PATH="/home/.venv/bin:${PATH}"

# 业务代码只复制 backend/，但版本号唯一来源在仓库根 VERSION；
# 容器内 BASE_DIR=/home，path_conf.VERSION_FILE 解析为 /VERSION
COPY ./VERSION /VERSION

# 复制应用代码（backend/.venv、logs、缓存等不随构建上下文进入）
COPY ./backend/ .

EXPOSE 8001

CMD ["python", "main.py", "run", "--env=prod"]
