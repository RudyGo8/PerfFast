# PerfFast 部署说明

> 项目总览、快速开始、演示账号见根目录 [README.md](../../README.md)；本文档只讲 Docker 部署。

## 项目结构

```
docker/
├── backend/Dockerfile       # 后端镜像（依赖安装 + 代码复制，配合根 .dockerignore）
├── nginx/
│   ├── nginx.conf           # 生产配置：域名 + HTTPS（service.perffast.com）
│   ├── nginx.test.conf      # Test 配置：HTTP 直出、内网 IP 访问
│   ├── ssl/                 # 证书目录（.gitignore 已排除）
│   └── web/                 # 前端构建产物，需存在 dist/
├── compose.dev.yaml         # 本地开发基础设施（PostgreSQL/Redis 容器，run.sh 调用）
├── docker-compose.yaml      # Test 部署编排：backend + nginx，数据库/Redis 用公司实例
├── .env.example             # 部署变量模板
└── .env.test                # 实际部署变量（含凭据，.gitignore 已排除）
```

## 部署模型

与 SopFast 一致：**服务器上只跑 backend 与 nginx 两个容器**，PostgreSQL 与 Redis 使用公司 T42 实例（`172.16.36.42`）。

- 业务数据在公司 PostgreSQL，本机磁盘只放上传文件与日志（`DATA_DIR`）
- 数据库要求 SSL，`.env.test` 中 `DATABASE_SSL=true`
- Redis 使用独立实例 6380 端口与 ACL 用户 `perffast-dev-redis`（只放开 ping/set/get/del/scan，`INFO`/`KEYS` 被拒绝且代码未使用）

## 部署准备

- Docker >= 20.10、Docker Compose v2
- 构建前端需要 Node.js >= 18 与 pnpm
- 服务器无需 Node、pgvector 扩展或本地数据库

### 环境配置

```bash
cp docker/.env.example docker/.env.test
chmod 600 docker/.env.test      # 含凭据，限制读取权限
```

主要配置项：

| 变量 | 必填 | 说明 |
|------|------|------|
| `DATA_DIR` | 是 | 上传文件与日志根目录，建议服务器绝对路径 |
| `DATABASE_HOST` / `DATABASE_PORT` | 是 | 公司 PostgreSQL 地址 |
| `DATABASE_USER` / `DATABASE_PASSWORD` / `DATABASE_NAME` | 是 | 业务库账号 |
| `DATABASE_SSL` | 是 | 公司库 pg_hba 要求 SSL，填 `true` |
| `REDIS_HOST` / `REDIS_PORT` | 是 | 公司 Redis 地址（PerfFast 为 6380） |
| `REDIS_USER` / `REDIS_PASSWORD` / `REDIS_DB_NAME` | 是 | Redis ACL 用户与库号 |
| `SECRET_KEY` | 是 | `openssl rand -hex 32` 生成，更换后登录态失效 |
| `ALLOWED_HOSTS` | 是 | TrustedHostMiddleware 白名单，JSON 数组；内网测试可 `["*"]` |
| `HTTP_PORT` | 否 | 对外端口，默认 `5181` |
| `BACKEND_PORT` | 否 | 后端回环端口，默认 `8001` |
| `NGINX_CONFIG_FILE` | 否 | 默认 `./nginx/nginx.test.conf`；上域名后改回 `./nginx/nginx.conf` |
| `WEB_DIST_DIR` | 否 | 前端产物目录，默认 `./nginx/web`（其下需有 `dist/`） |

## 部署方式

### 方式一：部署脚本（推荐）

```bash
./deploy.sh
```

脚本流程：加载环境变量 → 创建数据目录 → **检查数据库/Redis 连通性** → 校验代码与前段产物 → 构建镜像 → 重建容器 → 等待后端健康（含 DB/Redis 探活）→ 验证 → 清理构建缓存。代码需提前上传到服务器，脚本不会拉取代码。

| 命令 | 说明 |
|------|------|
| `./deploy.sh` | 完整部署 |
| `./deploy.sh start` / `stop` / `restart` | 启停与重启 |
| `./deploy.sh logs` | 查看日志 |
| `./deploy.sh verify` | 验证状态 |
| `./deploy.sh clean` | 清理构建缓存 |

环境文件路径可用 `PERFFAST_ENV_FILE` 覆盖，默认 `docker/.env.test`。

### 方式二：手动操作

```bash
cd docker
docker compose --env-file .env.test up -d
docker compose --env-file .env.test ps
docker compose --env-file .env.test logs -f backend
docker compose --env-file .env.test down
```

## 访问信息

| 服务 | 地址 |
|------|------|
| Web 前端 | `http://<服务器IP>:5181/` |
| API | `http://<服务器IP>:5181/api/v1/...` |
| 后端（仅回环） | `http://127.0.0.1:8001` |

> Test 环境用 `nginx.test.conf`：HTTP 直出，且由 nginx 设置 `X-Forwarded-Proto: https` 以满足后端 prod 环境的 HTTPS 跳转中间件。接入域名与证书后改用 `nginx.conf`，该头应改回 `$scheme`。

## 容器资源限制

| 服务 | CPU 限制 | 内存限制 | 内存预留 |
|------|----------|----------|----------|
| Backend | 1 核 | 1 GB | 256 MB |
| Nginx | 0.5 核 | 256 MB | 64 MB |

## 日志管理

```bash
./deploy.sh logs
cd docker && docker compose --env-file .env.test logs -f backend
```

每个容器最多保留 3 个日志文件、单个 10MB，可在 `docker-compose.yaml` 的 `logging` 中调整。

## 前端构建

部署脚本不构建前端。发布前在构建机执行：

```bash
cd frontend/web
pnpm install
pnpm build
mkdir -p ../../docker/nginx/web/dist
rsync -a --delete dist/ ../../docker/nginx/web/dist/
```

然后把 `docker/nginx/web/dist` 一并上传到服务器。`nginx.test.conf` 把前端挂在根路径，构建时 `VITE_BASE_URL` 用默认的 `/` 即可。

## 常见问题

| 问题 | 解决方案 |
|------|----------|
| 环境文件不存在 | `cp docker/.env.example docker/.env.test` 后填写凭据 |
| 数据库连接失败 | 确认 `DATABASE_SSL=true`、账号可连；`pg_hba` 需放行服务器 IP |
| Redis 命令被拒绝 | ACL 用户只授权了部分命令，检查公司 Redis ACL |
| 后端健康检查失败 | `./deploy.sh logs`；健康检查同时校验 DB 与 Redis |
| 前端 404 | `docker/nginx/web/dist` 不存在或未上传 |
| 端口冲突 | 修改 `.env.test` 中的 `HTTP_PORT` |

## 安全建议

1. `.env.test` 含明文凭据，权限设为 600，禁止入库
2. 数据库与 Redis 端口不对外暴露，仅通过内网访问
3. 接入正式域名时使用 CA 证书，不要自签名
4. `SECRET_KEY` 与公司库密码定期轮换
