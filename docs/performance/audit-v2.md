# PerfFast 全链路异步化与性能审计 V2（2026-12-07）

> 分支：`feature`。范围：`backend/app` 全量源码调用链 + `frontend/web` 全量页面/Store/Router/API + 运行环境配置。
> 原则：只读优先、真实测量、按阶段独立提交；不改变业务逻辑、权限、审批流程与数据一致性。
> 第一轮审计见 `docs/performance/audit.md`（请求去重、评价页重复加载、战略地图合并、数据中心 N+1 等），本文不重复。

## 1. 环境与口径

| 项 | 值 |
| --- | --- |
| 后端 | `http://127.0.0.1:8001`（uvicorn dev，DEBUG=True，reload_dirs=app） |
| 前端 | `http://127.0.0.1:5180`（Vite dev）；生产构建 `dist/` 用于静态体积分析 |
| 数据库 | dev PostgreSQL 18（容器 `perf-fast-dev-postgres`，库 `perf_fast`） |
| Redis | dev Redis 7（容器 `perf-fast-dev-redis`，6382） |
| 主机 | WSL2 Ubuntu 24.04，24 vCPU / 7 GB |
| 账号 | `super`（管理员身份），令牌从 600 权限文件读取，不落日志 |
| 并发工具 | `backend/scripts/perf_load.py`（只读 GET，P50/P95/P99、RPS、错误率） |
| 页面工具 | `frontend/web/playwright/perf-probe.mjs`（交互时间 / network idle / API 数 / 长任务） |

测量口径：

- 接口耗时：`curl` 直连后端或压测脚本，排除 Vite 代理噪声；
- 页面指标：`perf-probe.mjs` 冷启动 3 次取最近秩 P50/P95；
- SQL：SQLAlchemy `before/after_cursor_execute` 计数 + `EXPLAIN (ANALYZE, BUFFERS)`；
- AI：Embedding 单独计时，模型调用按实际耗时记录；dev 模型（glm-5.3）单次 40–70s，仅用于验证链路，不作为模型性能结论；
- 生产构建：`pnpm build:prod` 产物按 gzip 计算首屏静态体积。

## 2. 结论摘要

| 项 | 优化前 | 优化后 | 说明 |
| --- | ---: | ---: | --- |
| AI 接口等待 EMBEDDING/LLM 时持有的数据库连接 | 1 条（idle in transaction） | **0** | `pg_stat_activity` 实测，见 §3.1 |
| 指标语义目录同步（命中缓存） | 每次检索全量读目录 + 摘要 | **2–3 ms**（首轮 147 ms） | 增量同步 + 版本化 chunk + TTL，见 §6.2 |
| 指标目录变更时的重建量 | 全量删除 + 全量重嵌入 | **仅变更指标** | 按指标 digest 增量 |
| AI Worker 执行方式 | 串行，一次 1 个任务 | **有界并发 3 + 背压 + 取消** | 见 §6.1 |
| 工作台 SQL 数 | 19 | **18** | 待办上下文单请求复用，见 §5.2 |
| 首屏静态 JS（生产构建） | 2212 KB / gzip 529.5 KB | **2212 KB / 529.5 KB** | 重型依赖均已懒加载；EP 独立分块实验会使首屏翻倍，已回退（§7.1） |
| 20 并发工作台 | RPS 58.5 / P95 584 ms | RPS 50.9–57.7 / P95 570–616 ms | 单 worker 事件循环 CPU 饱和，本轮不以普通接口吞吐为目标 |
| 20 并发 `summary/list` | 未测 | RPS 79.5 / P95 328 ms | 新增基线 |

## 3. P0 同步阻塞审计

### 3.1 已修复：等待外部服务期间持有数据库连接

**问题链路**

```text
POST /perf/index/ai/{recommend|check|duplicates|draft}
  → db_getter（session.begin，占用连接）
  → IndexAdvisorService.*（部门/战略/历史/指标库查询）
  → embed_texts（DashScope，~250 ms/次）
  → budgeted_call → ChatOpenAI（dev 实测 40–70 s）
  → 期间连接一直处于 idle in transaction
```

影响：单请求最长占用连接 70 s；20 并发 AI 请求即可耗尽 `POOL_SIZE(20)+MAX_OVERFLOW(10)`，普通业务接口开始等待连接池。

**修复**

1. `app/core/database.py` 新增 `release_db_session`：只对 `db_getter` 创建的请求会话生效（`session.info["request_managed"]`），回滚只读事务并关闭会话，后续查询自动开新事务；调用方自持 `session.begin()` 的事务不受影响。
2. `db_getter` 从 `session.begin()` 上下文改为等价的 `try/yield/commit` 形式，允许会话在长耗时前释放后继续使用。
3. `get_current_user` 认证完成后立即归还连接（认证链路只读），SSE 长连接在模型生成期间不再占用连接池。
4. 指标 AI：`embed_texts`、`budgeted_call` 前调用 `release_db_session`；Agent 非流式对话在加载模型/历史/提示词后释放，写回结果时重新加载会话。
5. `embed_texts` 复用进程内 `httpx.AsyncClient` 连接池（应用关闭时释放）。

**实测证据**

- 指标 AI `check` 请求执行期间（模型等待 60 s+），`pg_stat_activity` 中 `idle in transaction = 0`；
- SSE `/ai/agent/chat/stream` 执行期间同样为 0；
- 语义检索不再占用请求连接：目录同步使用独立短会话。

### 3.2 已确认安全（无需改造）

| 位置 | 结论 |
| --- | --- |
| `app/modules/task/storage/core/*` | 所有对象存储/FTP/SFTP/本地磁盘同步 SDK 均经 `asyncio.to_thread` 包装 |
| `app/utils/excel_util.py` | openpyxl 解析/导出已 `to_thread` |
| `app/modules/perf/org_mapping/controller.py` | Excel 工作簿解析 `run_in_threadpool` |
| `app/modules/task/storage/browse/service.py` | ZIP 打包 `to_thread` |
| `app/modules/ops/ssh/service.py` | paramiko 批量执行 `to_thread` + Semaphore(4) |
| `app/utils/password_util.py` | PBKDF2 派生 `averify_password` 走 `to_thread` |
| `app/core/router_class.py` | 操作日志 `BackgroundTask` + 独立 async 会话 |
| `app/core/sse_manager.py` | 每连接有界队列 64，满即剔除慢消费者 |
| `app/modules/ai/harness/runtime.py` | 工具步骤 `asyncio.gather` + `AI_HARNESS_TOOL_MAX_CONCURRENCY` 有界并发，超时/取消齐全 |
| `app/modules/task/cronjob/node/handlers/system_log.py` | 同步 `Session` 仅供 APScheduler 线程池同步任务使用，不进入事件循环 |

### 3.3 全量阻塞扫描结果

扫描范围：`backend/app` 469 个 Python 文件、1805 个 `async def`，覆盖 Controller / Service / CRUD / Middleware / Dependency / Utils / Worker / Scheduler。

模式统计：`asyncio.to_thread` / `run_in_threadpool` 61 处；`httpx.AsyncClient` 8 处；`time.sleep` 2 处（SSH 终端轮询）；`requests.*` 0 处；`subprocess.*` 0 处（仅安全黑名单常量）；同步 `sqlalchemy.orm.Session` 5 处（APScheduler 线程池任务与迁移脚本，非事件循环路径）。

**A 类：请求路径明显阻塞（已修）**

| # | 位置 | 阻塞类型 | 调用链 | 处理 |
| --- | --- | --- | --- | --- |
| 1 | `app/modules/perf/index_ai/service.py`、`agent/runner.py` | 等待 LLM/Embedding 时持有数据库连接 | 控制器 → Service → `budgeted_call`/`embed_texts` | 外部调用前 `release_db_session`，见 §3.1 |
| 2 | `app/modules/ops/ssh/controller.py:200` | `TerminalManager.poll` 内部 `time.sleep` 最长 2 s | `GET /ops/ssh/terminal/{id}/poll` → 同步 poll | 改 `run_in_threadpool`，空闲终端不再阻塞事件循环 |

**B 类：低频/可接受（记录，不修改）**

| 位置 | 说明 |
| --- | --- |
| `app/modules/perf/data_center/service.py:520` 数据质量扫描 | 11 条规则串行，实测冷 251 ms / 热 25–34 ms；并发化后热路径更慢（§4.2） |
| `app/modules/perf/dashboard/dashboard_service.py` 18 条顺序查询 | 同会话禁止并发；独立会话在 20 并发时占十余连接，已通过去重优化 |
| `app/modules/perf/contract/contract_service.py:696` 历史合约版本补齐 | 管理端维护任务，非请求热路径 |
| `app/modules/task/cronjob/node/handlers/system_log.py` 同步 Session | APScheduler 线程池同步任务，刻意避开主事件循环 |
| `app/modules/ai/harness/tools/mcp.py` 配置读取 | 初始化时 `asyncio.to_thread`，且仅在 MCP 开启时执行 |
| `app/modules/generator/gencode/service.py:927` `batch_gen_code` | 管理员低频操作；ZIP 压缩与 Jinja2 渲染在事件循环内，单次几十 KB ~ 数十 ms，未达到迁移阈值 |

**C 类：已确认安全**

见 §3.2。

## 4. P1 串行转并行

### 4.1 已实施

| 位置 | 改造 | 效果 |
| --- | --- | --- |
| `app/modules/perf/inbox/service.py` | `_context()` 单请求记忆化，列表 + 计数复用身份/角色/运行时身份 | 工作台 SQL 19 → 18，去掉 2 次重复 `sys_user` 查询 |
| `app/modules/ai/harness/worker.py` | Worker 串行 → 有界并发 3（配置 `AI_AGENT_WORKER_CONCURRENCY`） | 任务吞吐提升，背压由槽位控制 |

### 4.2 评估后不并行（有测量证据）

| 位置 | 原因 |
| --- | --- |
| 数据质量扫描 11 条规则 | 实测冷 251 ms / 热 25–34 ms；按规则开独立会话并发后热路径反升至 31–34 ms（连接获取 + gather 开销），当前数据量下无收益，已回退 |
| 工作台 18 条查询 | 同一 `AsyncSession` 禁止并发；每查询独立会话会在 20 并发时占用十余条连接。已通过减少重复查询优化，不做并发化 |
| Harness 工具步骤 | 已并行（`gather` + 并发上限），无需重复改造 |

### 4.3 串行 await 结论

- 前端路由守卫：用户信息 → 菜单（菜单来自用户信息响应），属数据依赖，不能并行；
- 页面独立接口（如绩效汇总的 options/list/stats/validate）由浏览器并发发出，生产探针未发现串行瀑布；
- 后端同 `AsyncSession` 的顺序查询不允许并发；数据质量规则并发化实测无收益（§4.2）。

## 5. P2 数据库与 Redis

### 5.1 证据基线

- 当前 dev 数据量：`sys_operation_log` 3015 行、`sys_login_log` 1381、`biz_audit_log` 888、`biz_workflow_outbox` 544、`biz_index_library` 205、`ai_vector_chunk` 59；
- 未发现 >5 ms 的业务 SQL；工作台 18 条 SQL 合计 21 ms，单条 0.8–3.9 ms；
- `pg_stat_statements` 扩展在 dev 容器未预装（需改 `shared_preload_libraries` 并重启），本轮改用语句计数 + `EXPLAIN (ANALYZE, BUFFERS)`，不修改共享容器配置。

### 5.2 已实施

| 位置 | 问题 | 修复 |
| --- | --- | --- |
| `app/modules/perf/inbox/service.py` | 工作台同一请求内 `page()` 与 `count_approval_todo()` 各自重建身份上下文 | `_context()` 记忆化 |
| `app/modules/perf/index_ai/semantic.py` | 每次语义检索全量读取指标目录、变更时全量删除并重嵌入 | 按指标增量 + digest 版本化 chunk_id + 咨询锁 + TTL 缓存 |

### 5.3 Redis

- 认证固定开销：`USER_SESSION` get + 滑动续期时最多 2 次 expire；本地 Redis 单次 <1 ms，未构成瓶颈；
- `RequestLogMiddleware` 每请求 1 次 `mget`（3 个系统配置键），无法再合并；
- `monitor/cache/browser.py` 已使用 `pipeline(transaction=False)` 批量取 type/ttl；
- 连接池 `REDIS_POOL_SIZE=30`，压测期间无 Redis 超时；
- 未引入业务结果级 Redis 缓存：需要「用户 + 身份 + 权限版本」失效机制，当前无权限版本号，贸然缓存会延迟权限回收（与第一轮结论一致）。

### 5.4 索引结论

现有热点表索引充分（`biz_workflow_outbox(status, available_at)`、`biz_approval_node(instance_id, status)`、`ai_agent_message(session_id, id)` 等）；`EXPLAIN` 显示操作日志列表走 `Index Scan Backward + Filter`，1.5 ms/18 buffers。当前数据量下新增索引无收益，**本轮不新增索引**；规模化后复查项见 §10。

## 6. 后台任务与 AI 并发（P3）

### 6.1 Worker 有界并发

`app/modules/ai/harness/worker.py`：

- `run_worker_loop` 从「串行领取并执行」改为「按空闲槽位领取 + 独立任务」；
- 并发上限 `AI_AGENT_WORKER_CONCURRENCY`（默认 3），只有在 `inflight < limit` 时才 `pending(limit=capacity)`，形成天然背压，不会一次取空队列；
- 每个任务独立 `open_checkpointer()` 连接（psycopg 连接不可并发复用）；
- 关闭时给 5 s 完成窗口（`DRAIN_SECONDS`），超时或再次取消则立即 cancel 子任务并 `gather` 回收；取消异常保存后重新抛出，避免裸 `raise` 触发 `RuntimeError`；
- 租约/代次/fencing 与幂等键逻辑未改动，取消与抢占仍由 `TaskStore` 保证。

新增回归测试 `tests/test_ai_harness_worker.py`：7 个任务、并发 3，断言峰值并发 = 3、领取批量 ≤ 3、全部完成。

### 6.2 向量目录增量同步

`app/modules/perf/index_ai/semantic.py`：

- 每个指标一个文档，`chunk_id = perf-index:<id>@<digest16>`；同步时只重建新增/变更指标，删除下线指标；
- `pg_try_advisory_xact_lock` 防止多实例重复重建；
- 进程内 `asyncio.Lock` 串行 + 300 s TTL，新鲜期内直接命中（不再全量读取目录）；
- 同步使用独立短会话，不占用请求连接。

实测：目录未变时 `ensure_synced` 2–3 ms；首次（59 个指标全量版本化）147 ms；语义检索 271 ms（几乎全部为外部 Embedding，约 250 ms）。

### 6.3 SSE

- 流式响应每段落库使用独立短事务，生成期间不持有连接；
- 事件队列上限 100，客户端断开时 `finally` 取消生产者；
- 认证依赖在鉴权后立即归还连接（§3.1）。
- 未改动：SSE 断线重连由浏览器 EventSource 负责，本轮无证据需要自定义重连。

### 6.4 异步化与并发改造清单

| 改造 | 位置 | 类型 | 状态 |
| --- | --- | --- | --- |
| 请求会话可释放/可复用 | `app/core/database.py`、`core/dependencies.py` | 连接生命周期 | 已完成 |
| 鉴权后立即归还连接 | `core/dependencies.py` | 连接生命周期 | 已完成 |
| 指标 AI 等待模型前释放连接 | `perf/index_ai/service.py` | 连接生命周期 | 已完成 |
| Agent 非流式对话等待模型前释放连接 | `ai/agent/runner.py`、`service.py` | 连接生命周期 | 已完成 |
| Embedding HTTP 连接池复用 | `ai/rag/embedding.py` | 外部客户端 | 已完成 |
| 指标目录增量同步 + 咨询锁 + TTL | `perf/index_ai/semantic.py` | 数据/向量 | 已完成 |
| Worker 有界并发 + 背压 + 取消 | `ai/harness/worker.py` | 后台任务 | 已完成 |
| 待办身份上下文单请求复用 | `perf/inbox/service.py` | 重复查询 | 已完成 |
| SSH 终端长轮询移出事件循环 | `ops/ssh/controller.py` | 同步阻塞 | 已完成 |
| Nginx 上游长连接 + 静态强缓存 | `docker/nginx/*.conf` | 网络 | 已完成 |
| 数据质量规则并行化 | `perf/data_center/service.py` | 串行转并行 | **实验后回退**（无收益） |
| Element Plus 独立分块 | `frontend/web/vite.config.ts` | 构建 | **实验后回退**（首屏翻倍） |
| uvloop / httptools | 运行环境 | 运行时 | **实验后不引入**（无收益） |

## 7. 前端按需加载（P4）

### 7.1 生产构建分块（`pnpm build:prod`，约 25–28 s）

首屏（`dist/index.html` 的入口 + modulepreload + CSS）：**2212 KB / gzip 529.5 KB，31 个文件**。

| 文件 | 原始 | gzip |
| --- | ---: | ---: |
| `index.*.js`（应用壳 + 按需 Element Plus） | 962.0 KB | 253.1 KB |
| `vue-vendor.*.js`（Vue/Router/Pinia/i18n/vueuse） | 578.3 KB | 131.5 KB |
| `index.*.css` | 218.9 KB | 35.5 KB |
| `axios.*.js` | 93.1 KB | 24.2 KB |
| `@intlify.*.js` | 85.3 KB | 17.5 KB |

重型依赖均未进入首屏 preload，按路由/功能懒加载：`echarts 1674 KB`、`icons-line-md 1531 KB`、`exceljs 1411 KB`、`icons-ri 1017 KB`、`wangeditor 931 KB`、`codemirror 666 KB`、`vue-flow 508 KB`、`highlight 159 KB`。

**已尝试并回退**：把 `element-plus` 单独 manualChunk。实测首屏从 2212 KB / 529 KB 膨胀到 **4265 KB / 924 KB**——独立 chunk 会把懒加载页面用到的 EP 组件一并打进首屏。已在 `vite.config.ts` 注释说明，保持 EP 随入口按需引入。

### 7.2 路由与组件级懒加载

- 所有页面通过 `import.meta.glob("/src/views/**/*.vue")` 动态加载，目录路由不挂组件；`layouts/fa-page-content` 只有一层 KeepAlive。
- 工作台 `AdminWorkbench` / `BusinessPortal`、图表组件均 `defineAsyncComponent`；ECharts 进入视口再初始化（第一轮已做）。
- KeepAlive 按「已打开标签的组件名」精确 include，不设 `max`（注释明确：LRU 会与标签页生命周期冲突）；内存随打开标签数增长，属产品设计。

### 7.3 生产构建页面指标（`vite preview`，3 次）

| 页面 | interactive P50/P95 | network idle P50/P95 | API | 首屏资源 | DOM | 长任务 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 工作台 | 332 / 614 ms | 962 / 1249 ms | 5 | 17.7 KB | 983 | 111 ms |
| 战略仪表盘 | 453 / 464 ms | 978 / 999 ms | 5 | 39.7 KB | 1738 | 274 ms |
| 战略地图 | 1188 / 1237 ms | 1220 / 1270 ms | 5 | 221.2 KB | 1566 | 287 ms |
| 指标管理 | **373 / 388 ms** | 1009 / 1014 ms | 5 | 69.7 KB | 1117 | 173 ms |
| 经营合约目标 | 356 / 361 ms | 992 / 995 ms | 6 | 33.9 KB | 1484 | 158 ms |
| 绩效汇总 | 336 / 344 ms | 1174 / 1175 ms | 9 | 36.7 KB | 4422 | 263 ms |
| 数据质量 | 493 / 503 ms | 1123 / 1126 ms | 6 | 30.5 KB | 1927 | 216 ms |
| 统一待办 | 485 / 509 ms | 1111 / 1138 ms | 10 | 34.3 KB | 1811 | 223 ms |

> 测量修正：探针原 `waitReady` 只识别表格/画布/空态，指标申请页是卡片入口（`.entry-grid`），导致 interactive 被误记为 30 s 超时。已把 `.entry-grid` 纳入可操作判定，修正后为 373/388 ms。dev 下同一页面 30 s 是「等待判定失败」而非编译耗时。

### 7.4 请求与网络

- 首屏全局请求固定为 `current/info`（162 KB，gzip 约 14 KB）、`notice/available`、`identity/options`、头像；动态路由在守卫内只拉一次用户信息（菜单随用户信息返回），无额外菜单树请求。
- 12 页基线重复 GET 已为 0（第一轮全局单飞 + 页面修复）；本轮生产探针 8 页 `dup=0`，仅统一待办 `reentry=1`（切回时刷新一次计数）。
- `current/info` 中 `roles[].menus` 与顶层 `menus` 重复约 29 KB（权限码是顶层子集）。压缩后收益约 2–3 KB，且改动响应契约会影响移动端，本轮不做，列为可选项。
- 全局 GET 单飞按「令牌指纹 + URL + 参数」隔离，不做结果缓存；身份切换整页 reload，在途表与缓存自然清空。

## 8. 运行环境（P5）

| 项 | 现状 | 结论 |
| --- | --- | --- |
| Uvicorn | `WORKERS=1`，`DEBUG=True` 时仅扫 `backend/app` | 生产 `DEBUG=false`；单 worker 与进程内调度器/SSE/Worker 匹配 |
| uvloop / httptools | 未安装 | **已做对照实验**：同代码另起 8011 实例，`uvloop 0.23 + httptools 0.9` 后 20 并发工作台 54.9 RPS / P95 570 ms，对照 56.2 RPS / 582 ms，差异在噪声内；瓶颈是 SQLAlchemy/序列化 CPU 而非网络循环，结论为**不引入依赖**（实验后已卸载） |
| 连接池 | `POOL_SIZE=20`、`MAX_OVERFLOW=10`、`POOL_TIMEOUT=10` | 单 worker 30 连接上限，PG `max_connections=100` 有余量；**扩 worker 必须同步降 pool** |
| Docker | backend 1 CPU / 1 GB，nginx 0.5 CPU / 256 MB | 1 CPU 是吞吐上限；扩容前需压测确认 CPU 与内存 |
| Nginx | gzip level 6/min 256；`Connection: upgrade` 无条件发送导致 upstream keepalive 失效；静态资源无强缓存 | **已修**：`map $http_upgrade` 生成 Connection、生产新增 `upstream backend_upstream keepalive 32`、hash 资源 `Cache-Control: public, immutable` 一年、`index.html` no-cache；两份配置 `nginx -t` 通过 |
| 多进程影响 | 调度器有 Redis 锁；AI 任务 `TaskStore.claim` 原子；SSE Redis 广播 | 支持多 worker，但需先调小连接池 |

## 9. 基准与前后对比（P6）

### 9.1 接口基线（改前，直连 8001，1 用户）

| 接口 | 中位数 |
| --- | ---: |
| `/perf/dashboard` | 28.3 ms（P95 31.6） |
| `/perf/inbox/counts` | 28.6 ms（P95 43.1） |
| `/system/user/current/info` | 44 ms / 161.9 KB |
| `/perf/strategy/tree?level=full` | 38 ms / 222.4 KB |
| `/perf/summary/list` | 21 ms / 26.6 KB |

### 9.2 并发基线（改前）

| 接口 | 并发 | RPS | P50 | P95 | P99 | 错误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `/perf/dashboard` | 1 | 32.9 | 28.3 ms | 31.6 ms | 43.7 ms | 0 |
| `/perf/dashboard` | 5 | 64.3 | 72.2 ms | 83.2 ms | 335.3 ms | 0 |
| `/perf/dashboard` | 10 | 61.9 | 150.4 ms | 175.9 ms | 405.9 ms | 0 |
| `/perf/dashboard` | 20 | 58.5 | 294.3 ms | 584.5 ms | 595.9 ms | 0 |
| `/perf/inbox/counts` | 1 | 30.6 | 28.6 ms | 43.1 ms | 74.9 ms | 0 |
| `/perf/inbox/counts` | 20 | 48.3 | 352.5 ms | 626.3 ms | 634.1 ms | 0 |

结论：5 并发后吞吐稳定在 ~60 RPS，延迟随并发线性增长，瓶颈是单 worker 事件循环 CPU（SQLAlchemy/序列化），不是数据库连接池（错误 0、无池超时）。

### 9.3 并发复测（改后）

| 接口 | 并发 | RPS | P50 | P95 | P99 | 错误 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `/perf/dashboard` | 1 | 32.3 | 29.1 ms | 42.2 ms | 56.3 ms | 0 |
| `/perf/dashboard` | 10 | 60.6 | 147.7 ms | 358.6 ms | 364.7 ms | 0 |
| `/perf/dashboard` | 20 | 50.9–57.7 | 320–348 ms | 570–616 ms | 648–659 ms | 0 |
| `/perf/inbox/counts` | 1 | 29.7 | 32.7 ms | 37.9 ms | 53.6 ms | 0 |
| `/perf/inbox/counts` | 20 | 45.5 | 367.4 ms | 601.9 ms | 622.1 ms | 0 |
| `/perf/summary/list` | 1 | 41.7 | 23.0 ms | 29.1 ms | 50.9 ms | 0 |
| `/perf/summary/list` | 10 | 86.4 | 107.0 ms | 117.3 ms | 355.1 ms | 0 |

> 说明：本轮改造的主目标是「AI 等待期间不占连接」与「目录增量同步」，不是普通接口吞吐，因此普通接口 RPS 与改前基本持平（工作台 SQL 19 → 18）。压测期间后台仍有审计/构建进程，个别轮次出现 1 次 30 s 级尖刺（复测未复现），统计以复测稳定轮为准。

### 9.4 AI 与业务混合并发

同时发起 2 个指标 AI 质检请求（每个在等待模型 60 s+），再跑 20 并发工作台：

| 场景 | RPS | P50 | P95 | 错误 | `idle in transaction` |
| --- | ---: | ---: | ---: | ---: | ---: |
| 无 AI（§9.3） | 50.9–57.7 | 320–348 ms | 570–616 ms | 0 | 0 |
| 2 个 AI 等待中 | 52.9 | 344.5 ms | 619.5 ms | 0 | **0** |

结论：AI 请求在等待模型期间不持有数据库连接，业务接口吞吐与延迟在噪声范围内；数据库连接池未被长耗时 AI 占满，符合 P0 目标。

### 9.5 页面基线（改前，dev，3 次）

| 页面 | interactive P50/P95 | network idle P50/P95 | API | 重复 |
| --- | ---: | ---: | ---: | ---: |
| 工作台 | 510/515 ms | 1147/1152 ms | 5 | 0 |
| 战略仪表盘 | 631/699 ms | 1256/1323 ms | 5 | 0 |
| 战略地图 | 1364/1403 ms | 1396/1436 ms | 5 | 0 |
| 指标管理 | 30196/30197 ms | 32345/32352 ms | 5 | 0 |
| 经营合约目标 | 586/801 ms | 1326/3365 ms | 6 | 0 |
| 绩效汇总 | 565/825 ms | 1394/1758 ms | 9 | 0 |
| 数据质量 | 747/760 ms | 1379/1387 ms | 6 | 0 |
| 统一待办 | 712/786 ms | 1344/1424 ms | 10 | 0 |

> 指标管理 30 s 为 Vite dev 首次编译该页面的噪声，生产构建测量见 §7。

## 10. 未实施项与剩余风险

1. **认证跨请求缓存**：仍每请求校验用户状态与实时权限；引入权限版本号前不缓存，避免延迟权限回收。
2. **pg_stat_statements**：dev 容器未预装，本轮未修改共享容器；生产建议开启后按总耗时排序复查。
3. **索引**：当前数据量无证据支持新增索引；`biz_data_snapshot(domain, captured_at desc, id desc)`、日志表按时间过滤在 10 万行后复查。
4. **多 worker 扩容**：需同步降低 `POOL_SIZE`（当前 30 连接/worker），并在 1 CPU 限制下先做基准。
5. **AI 模型耗时**：dev `glm-5.3` 单次 40–70 s，属模型/网络环境，不是代码阻塞；TTFT 与 Token 结论需在稳定模型环境复测。
6. **Python 聚合未下推**：工作台/评价页的聚合对象是几十到几百行的小结果集（如 34 份合约），下推为 SQL 会增加查询复杂度且无测量收益；数据质量规则本身已是 SQL 判定。
7. **长耗时操作未迁入持久任务**：目录同步首次 147 ms、质量扫描热 25 ms、导入导出已在线程池；真正长耗时的是 LLM 调用，已由 Harness 持久任务承载，未重复建设任务平台。
8. **生产预览测量**：本轮已用 `pnpm build:prod` + `vite preview`（5181）完成页面指标；正式发布前仍建议在 nginx 同源环境复测一次。
