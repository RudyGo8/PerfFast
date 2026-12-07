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

发布按提交号打包，服务器只负责激活，不构建、不留源码。

### 发布（构建机）

```bash
./publish-test.sh            # 构建 Web 与镜像，上传到 incoming/<提交号>/
./publish-test.sh --deploy   # 上传后立即激活
```

脚本要求工作区干净，且 `main` 与 `origin/main` 一致。发布前离线校验 Alembic 迁移链
只有一个可解析的 head，运行激活脚本测试，并默认运行核心后端测试、
后端语法和未定义名称检查，以及全部前端测试。设置 `PERFFAST_RELEASE_TEST_SCOPE=full`
可运行全部后端测试。发布机需要包含目标主机已核验的 SSH 主机密钥。

通过检查后，脚本构建 Web 和后端镜像。同一提交可复用通过校验的本地产物。上传使用
rsync 保留断点，服务器校验通过后才将产物移入 `incoming/<提交号>/`。
发布包包括 Compose、Nginx 配置、Web 与镜像归档、激活脚本和校验清单。
同一提交如果已有不同内容的发布包，脚本会报错。

首次构建某提交的内部发布包时，构建机需要业务 V5 定稿 Excel。默认读取
`docs/business/经营合约指标库 v5.xlsx`，可用 `PERFFAST_INDEX_V5_FILE` 指定路径。
镜像只包含校验过的 39 条导入数据。激活后的后端启动会执行 Alembic 数据迁移，存量库中
名单外的旧指标会被逻辑删除，全新库随种子初始化。回退镜像不会恢复升级前的指标定义。

### 激活与回退（服务器）

```bash
/opt/perffast/activate.sh <提交号>   # 预检数据库版本后激活
/opt/perffast/activate.sh list       # 查看发布包、当前版本与激活记录
/opt/perffast/activate.sh prune      # 只保留最近 2 个成功激活的版本
```

激活时装载镜像并解包 Web，检查首页有效，复用解包目录时核对磁盘文件与发布包。随后用候选镜像
只读核对目标库的 Alembic 版本和升级路径。现有库版本
缺失、未知或无法读取时，当前容器继续运行。预检成功后停止旧容器，先启动候选后端并等待健康检查
通过（含数据库和 Redis），再启动 Nginx。Nginx 健康且 HTTP 返回的首页与已验证的 Web 产物一致
后，更新 `current` 并记录激活。空库只允许首次激活时初始化。已有运行版本且目标库为空时，
检查数据库配置。

候选启动失败会停止候选容器。只有新旧镜像期望同一 Alembic head，且激活前后的库版本均为该
head，脚本才自动恢复旧服务。如果有待执行迁移或库版本无法核实，`current` 仍指向上次成功
激活的版本，服务需要人工恢复。Alembic 逐条提交迁移，失败后数据库可能已应用部分迁移。先核对
数据库状态，再修复候选版本或按备份恢复后重新激活旧版本；重新激活旧镜像也会经历相同预检。

### 服务器目录

```
/opt/perffast/
├── env.test                  # 运行配置与密钥（不随发布包覆盖）
├── incoming/<提交号>/         # 待激活的发布包
├── releases/<提交号>/         # 已解包的版本：compose、nginx、web/、MANIFEST
├── releases/ACTIVATIONS      # 激活记录（时间 + 提交号）
├── current -> releases/<提交号>
└── data/test/                # 上传文件与日志
```

### 手工构建（应急）

`deploy.sh` 保留为源码目录下的应急操作（构建 + 启停 + 日志），正式发布请用上面的流程。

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
