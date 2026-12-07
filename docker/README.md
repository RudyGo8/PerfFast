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
/opt/perffast/activate.sh <提交号>   # 预检数据库版本和标准业务流程后激活
/opt/perffast/activate.sh list       # 查看发布包、当前版本与激活记录
/opt/perffast/activate.sh prune      # 只保留当前版及上一次不同的成功版本的产物
```

激活时装载镜像并解包 Web，检查首页有效，复用解包目录时核对磁盘文件与发布包。随后用候选镜像
只读预检目标库的 Alembic 升级路径、现有流程与待发布流程的审批人。预检失败时当前容器继续运行。
首次激活空库时，流程检查安排在后端建表和种子初始化之后。

预检通过后，停止旧容器并启动候选后端。后端健康后，在同一事务内补齐并校验标准流程，校验通过才提交。
随后启动 Nginx，核对健康状态和 HTTP 首页，最后更新 `current` 并记录激活。

候选失败后会先收集日志并停止候选容器。激活前后的库版本均等于旧镜像的 Alembic head 时，
脚本自动恢复上一版，确认健康后清理候选产物。库版本已变化、无法核实或旧服务未就绪时，候选产物保留，
`current` 继续指向上次成功激活的版本。Alembic 迁移在后端启动时提交，恢复容器不会还原已经提交的数据库变更。
人工恢复前先核对实际库版本和业务数据，再修复候选版本或按备份恢复。

激活成功后自动清理服务器上超出保留范围的产物，包括 `releases/` 解包目录、`incoming/` 完整发布包
（含 `backend-image.tar.gz`）及 Docker 中以完整提交号标记的 `perffast-backend` 镜像。
重复激活同一提交只占一个保留名额。`prune` 会清理已上传且未激活的发布包，执行前先核对数据库版本
是否与当前镜像一致。数据库状态无法核实或仍需恢复服务时，保留恢复产物。`ACTIVATIONS`、故障日志
和正在上传的暂存目录可继续用于排查和续传。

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
