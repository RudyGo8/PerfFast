# PerfFast 全系统性能审计（2026-12-06）

> 范围：本地开发环境（WSL2 + Docker dev PostgreSQL/Redis + Vite 5180 + 后端 8001）。
> 方式：Playwright 直连 Chromium 逐页采样 + curl 直连后端取 P95 + PostgreSQL 语句日志。
> 原则：只读页面与只读 GET，不改业务数据；不删除测试、不跨身份复用缓存。

## 1. 结论摘要

对 12 个重点页面做了同口径优化前后对比（冷启动 + 二次进入 + 菜单切换 + 分页/抽屉）：

| 指标 | 优化前 | 优化后 | 变化 |
| --- | ---: | ---: | ---: |
| 12 页 API 请求总数（冷启动） | 89 | 70 | **-21.3%** |
| 重复 GET 请求 | 18 | 0 | **-100%** |
| 接口总耗时（同口径累加） | 3391 ms | 2167 ms | **-36.1%** |
| 冷启动墙钟时间合计 | 18806 ms | 16253 ms | **-13.6%** |

已确认并修复 10 类问题，其中：

- 跨部门互评、绩效汇总等 6 个评价页存在「初始化触发两次加载」；
- `system/notice/available` 在**每次整页加载**都会发两次（头部铃铛 + 通知面板各自请求）；
- 战略地图首屏「仪表盘 → 完整树」串行两次请求；
- 数据中心状态接口按数据域逐条查最新快照（N+1）；
- 开发后端因未装 `watchfiles`，uvicorn 退化为 `StatReload`，**每 0.25s 递归扫描整个 backend（含 .venv）并把一个 CPU 核跑满**；
- 全局缺少并发 GET 去重，重复请求只能靠各页面自觉避免。

> 第二轮（P0 正确性、P1 渲染、P2 地图、P3 生产构建、P4 鉴权开销）见 **第 11 节**；第二轮新增可操作时间与 network idle 的 P50/P95 双指标。

## 2. 测试环境与测量口径

| 项 | 值 |
| --- | --- |
| 前端 | `http://127.0.0.1:5180`（Vite dev，非生产构建） |
| 后端 | `http://127.0.0.1:8001`（uvicorn dev，`DEBUG=True` → reload） |
| 数据库 | dev PostgreSQL 18（容器 `perf-fast-dev-postgres`，库 `perf_fast`，37 MB） |
| Redis | dev Redis 7（容器 `perf-fast-dev-redis`，6382） |
| 浏览器 | Playwright Chromium 1255（WSL 无 Edge；Playwright MCP 浏览器被其他会话占用，改用同版本 Chromium 直连） |
| 主机 | WSL2 Ubuntu 24.04，24 vCPU / 7 GB 内存 |
| 登录态 | `super`（超级管理员），只读页面探针不点击删除/提交 |

测量项：

- 冷启动：新标签页打开目标路由，直到网络空闲（连续 500 ms 无请求）+ 2 帧渲染；
- 二次进入 / 菜单切换：切到其他页面再切回，观察 KeepAlive 与重复加载；
- API 数量、重复 URL、响应体积、单请求耗时（CDP `Network.loadingFinished`，含 TTFB）；
- 主线程长任务（`PerformanceObserver("longtask")`）、DOM 节点数、JS 堆；
- 接口 P95：curl 直连 8001，每接口 9 次取中位数，排除 Node `fetch` 连接复用的额外 30–40 ms；
- SQL：临时 `log_min_duration_statement=0`，按请求时间窗归集，采完立即 RESET。

工具脚本（可复用，输出目录 Git 忽略）：

- `frontend/web/playwright/perf-probe.mjs`：页面探针；
- `frontend/web/playwright/perf-pages.json`：页面清单；
- `frontend/web/playwright/perf-auth.mjs`：一次性令牌 → storageState；
- `frontend/web/playwright/perf-endpoints.mjs`：重点接口 P95。

已知噪声：

- Vite dev 的模块按需编译会影响冷启动墙钟（改动源码后的第一次测量偏高）；优化后取后端重启、无异常的一轮 `after-final`；
- T42（172.16.36.42）当前 8001/5180 均返回 502，无法做环境对比；网络本身正常（ICMP 平均 0.68 ms），说明是目标服务未就绪而不是链路问题；
- 优化前测量期间，开发后端 reload 扫描进程占满一个 CPU 核（见 4.10）；优化后已重启修复并复测。

## 3. 优化前基线

| 页面 | 冷启动 | API 数 | 重复 | API 总耗时 | 长任务(总) | DOM | JS 堆 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 工作台 | 1167 ms | 6 | 1 | 245 ms | 268 ms | 836 | 40 MB |
| 战略仪表盘 | 1587 ms | 6 | 1 | 250 ms | 485 ms | 1602 | 48 MB |
| 战略地图 | 1800 ms | 7 | 1 | 298 ms | 416 ms | 1429 | 51 MB |
| 指标管理 | 1466 ms | 6 | 1 | 208 ms | 289 ms | 961 | 38 MB |
| 目标制定 | 1470 ms | 8 | 1 | 269 ms | 269 ms | 1107 | 43 MB |
| 跨部门互评 | 1639 ms | 12 | 4 | 478 ms | 671 ms | 4002 | 78 MB |
| 绩效汇总 | 2076 ms | 13 | 4 | 543 ms | 569 ms | 4296 | 61 MB |
| 数据同步 | 1477 ms | 6 | 1 | 240 ms | 345 ms | 1130 | 36 MB |
| 数据质量 | 1498 ms | 7 | 1 | 274 ms | 450 ms | 1801 | 45 MB |
| 数据快照 | 1608 ms | 6 | 1 | 208 ms | 424 ms | 1370 | 48 MB |
| 数据源 | 1464 ms | 6 | 1 | 184 ms | 421 ms | 1384 | 48 MB |
| 流程设计器 | 1554 ms | 6 | 1 | 194 ms | 348 ms | 1281 | 43 MB |

基线中每个页面必带的全局请求：

```text
GET /api/v1/system/user/current/info      13.6 KB (gzip) / 154 KB (解压)
GET /api/v1/perf/user/identity/options     0.5 KB
GET /api/v1/system/notice/available        0.4 KB  ×2
GET /api/v1/static/image/avatar.png
```

优化后（后端重启、释放 reload CPU 后的同一轮稳定测量）：

| 页面 | 冷启动 | API 数 | 重复 | API 总耗时 | 长任务(总) | DOM |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 工作台 | 1156 ms | 5 | 0 | 185 ms | 247 ms | 836 |
| 战略仪表盘 | 1455 ms | 5 | 0 | 150 ms | 436 ms | 1602 |
| 战略地图 | 1338 ms | 5 | 0 | 154 ms | 406 ms | 1432 |
| 指标管理 | 1237 ms | 5 | 0 | 140 ms | 278 ms | 961 |
| 目标制定 | 1241 ms | 7 | 0 | 190 ms | 253 ms | 1107 |
| 跨部门互评 | 1757 ms | 8 | 0 | 225 ms | 655 ms | 4002 |
| 绩效汇总 | 1447 ms | 9 | 0 | 273 ms | 425 ms | 4296 |
| 数据同步 | 1237 ms | 5 | 0 | 140 ms | 282 ms | 1130 |
| 数据质量 | 1355 ms | 6 | 0 | 297 ms | 399 ms | 1804 |
| 数据快照 | 1355 ms | 5 | 0 | 149 ms | 344 ms | 1373 |
| 数据源 | 1335 ms | 5 | 0 | 125 ms | 336 ms | 1384 |
| 流程设计器 | 1340 ms | 5 | 0 | 139 ms | 322 ms | 1281 |

> 冷启动墙钟含 Vite dev 按需编译，单页波动 ±200 ms；跨部门互评本轮墙钟 1757 ms 高于基线 1639 ms，但 API 耗时从 478 ms 降到 225 ms，属于模块编译噪声。数据质量 API 耗时 274 → 297 ms 为单轮噪声，查询数与重复请求均下降。

## 4. 根因与修复（按收益排序）

### 4.1 六个评价页初始化重复加载（P1）

**源码**

- `frontend/web/src/views/module_perf/review/cross/index.vue:460`
- `.../review/summary/index.vue:1787`
- `.../review/self/index.vue`、`initial/index.vue`、`score/index.vue`、`presentation/index.vue` 同模式

**根因**：`onMounted` 先 `periodCode.value = defaultPeriodCode()`，这一步触发了已注册的 `watch(periodCode, …)` 加载；随后 `onMounted` 又显式 `await loadAll()`。同一批接口在首屏被请求两次（跨部门互评 3 个接口 ×2，汇总页 list/stats/validate ×2）。

**修改**

- 增加 `initialized` 守卫，并用 `await nextTick()` 让初始化赋值触发的 watcher 先跑完（此时守卫仍关闭），再打开守卫、执行一次性加载；
- 跨部门互评按数据依赖拆分：模板（不随周期/关键词变化）只取一次；部门列表随周期 + 关键词；提交记录随周期。搜索只重拉部门，不再连带模板与提交记录；
- 绩效汇总把 `performance/validate` 从 `loadAll` 中剥离，仅周期变化时刷新，组织/状态/PBC 过滤不再触发校验。

**效果（跨部门互评）**：API 12 → 8，重复 4 → 0，API 耗时 478 → 225 ms。
**效果（绩效汇总）**：API 13 → 9，重复 4 → 0，API 耗时 543 → 273 ms，冷启动 2076 → 1447 ms。
**同类页面**：自评 / 初评 / 得分评审 / 述职评审一并修复，修复后 API 6–7 个、重复 0（每页少 1 次业务加载，即 list/明细接口从 2 次降为 1 次）。

### 4.2 通知接口全局双请求（P2）

**源码**

- `frontend/web/src/store/modules/notice.store.ts:47`
- `frontend/web/src/layouts/fa-notification/index.vue:92`

**根因**：头部 `fa-header-bar` 挂载时调用 `noticeStore.getNotice()`；通知面板自己又直接 `NoticeAPI.listNoticeAvailable()`，且每次展开都重新请求。store 也没有并发单飞，两个调用方同时进入会各发一次。

**修改**

- `getNotice` 增加 in-flight 单飞（`pending` Promise），并发调用复用同一请求；
- 通知面板改为读 store 的 `noticeList`，展开时调用 `getNotice()`（已加载则直接命中），已读操作走 `noticeStore.markAsRead`。

**效果**：12 个页面重复请求从 1–4 个统一降为 0；每次整页加载少 1 个请求。

### 4.3 工作台切换页面清空数据 + 每次重载（P1）

**源码**：`frontend/web/src/views/module_perf/dashboard/index.vue:56`

**根因**：`load()` 开头 `data.value = undefined`，模板先渲染骨架屏，导致每次切回工作台都闪一下并重新请求；`onActivated` 无条件重载。

**修改**：已有数据时保留内容静默刷新（`loading = !data`）；增加 60 s 新鲜度窗口，切回不复用过期数据但也不做无意义刷新；失败时只有无数据才展示错误态。

**效果**：二次进入/菜单切换 API 1 → 0（60 s 内），API 总耗时 245 → 185 ms，无骨架闪屏；主动刷新仍强制请求。

### 4.4 战略地图首屏串行两次请求（P1）

**源码**

- 前端 `frontend/web/src/views/module_perf/strategy/map/index.vue:1052`
- 后端 `backend/app/modules/perf/strategy/strategy_service.py:312`
- 路由 `backend/app/modules/perf/strategy/strategy_controller.py:84`

**根因**：地图页先请求 `/strategy/dashboard?include_options=true`（只为拿默认周期与选项，却执行了主题/一级策略/趋势等约 8 条查询），拿到 period/quarter 后再请求 `/strategy/tree?level=full`。两次往返串行，首屏被第二跳拖慢。

**修改**：新增 `GET /perf/strategy/map`，一次返回 `{period, quarter, options, tree}`；服务端复用同一套 `_dashboard_period` / `tree` / `_dashboard_options` 逻辑，不再重复解析周期。前端 `loadDashboard` 改用 `getMap`，并把原 `reloadTree` 的展开/聚焦逻辑抽成 `applyTree` 复用。

**效果**：地图页 API 7 → 5（含全局去重），接口从 21.8 ms + 37.5 ms 串行 ≈ 59 ms 降为单次 39 ms（-34%），API 总耗时 298 → 154 ms，冷启动 1800 → 1338 ms。

### 4.5 Vue Flow 选中即重建全部节点（P1）

**源码**

- `frontend/web/src/views/module_perf/strategy/map/index.vue:635`
- `frontend/web/src/views/module_perf/strategy/map/components/strategy-map-node.vue:94`

**根因**：`flowNodes` 把 `dimmed/chain/matched/active` 合并进每个节点的 `data`，而这些值随选中/筛选变化，导致每次点击都新建整张图的节点对象与数组，Vue Flow 需要对所有节点重新 diff；非选中节点还带 `zIndex` 变化。

**修改**：节点对象只随树与布局变化；交互态通过节点插槽 props（`active/dimmed/chain/matched`）传给节点组件；选中层级改由 CSS `:has(.map-node.is-active)` 处理，不再写进节点 `zIndex`。

**效果**：战略地图长任务 416 → 406 ms，API 总耗时 298 → 154 ms；选中/搜索高亮不再触发全图节点重建（节点对象引用保持稳定）。

### 4.6 数据中心状态接口 N+1（P1/P2）

**源码**：`backend/app/modules/perf/data_center/service.py:104`、`:156`、`:196`

**根因**：`status()` 对 4 个数据域各执行一次「最新快照」查询；`ensure_builtin_sources()` 每次状态查询都跑两条 SELECT（内置源 + 主来源），即使什么都不缺。

**修改**

- 新增 `_latest_snapshots()`：用 `row_number() over (partition by domain order by captured_at desc, id desc)` 一次取回各域最新快照，PostgreSQL/MySQL 均兼容；
- `ensure_builtin_sources()` 合并为一条 SELECT，再判断是否需要补内置源。

**效果**：状态接口 SQL 查询从 7 条降为 3 条（内置源 1 + 最新快照 1 + 未关闭质量问题 1）；接口中位数 19.7 → 17.3 ms。执行计划实测 0.34 ms（当前仅 6 行快照，Seq Scan 合理；数据量上来后再评估 `(domain, captured_at desc, id desc)` 复合索引）。

### 4.7 全局 GET 并发去重（P2）

**源码**：`frontend/web/src/utils/http/index.ts:195`

**修改**：在 axios 实例适配器层对「同一方法 + URL + 序列化参数」的进行中 GET 做单飞复用；带 `signal` 的请求（`useTable` 取消）与非 JSON 响应（下载）不参与，避免一方取消吞掉另一方结果。只去重进行中的请求，不做结果缓存。

**效果**：即使页面再次出现两个组件同时请求同一资源，也只打一次后端；本轮 12 页重复请求 18 → 0。

### 4.8 目标制定首屏等待战略承接（P1）

**源码**：`frontend/web/src/views/module_perf/contract/target/index.vue:1077`

**根因**：`loadSheet()` 里 `await mergeStrategyTargets()`，合约表要等第二支「战略指标」请求返回才结束 loading。

**修改**：合约表渲染后异步补齐战略承接指标，不再阻塞首屏；权限判定仍以 sheet 返回的 `can_edit/can_submit` 为准。

**效果**：目标制定接口总数 8 → 7（notice 去重），API 总耗时 269 → 190 ms，冷启动 1470 → 1241 ms，首屏不再被第二支请求串行拖住。

### 4.9 汇总列表逐行取字段权限（P2，代码简化）

**源码**：`backend/app/modules/perf/review/service.py:2466`

**根因/澄清**：`_summary_out` 原本每行 `await effective_field_permissions(...)`。该函数已在 `db.info` 做了请求级缓存，所以**并非数据库 N+1**；但每行一次 await/字典拼装仍是无效开销，且让调用方误以为需要逐行查库。

**修改**：`page()` 每页取一次字段权限并传入，`_summary_out` 改为同步纯函数；`calibrate` 与 `detail` 调用方同样显式传入。行为与字段脱敏规则不变。

### 4.10 开发后端 100% CPU（P2，需重启生效）

**源码**：`backend/main.py:44`

**根因**：`uvicorn.run(reload=settings.DEBUG)` 在未安装 `watchfiles` 时退化为 `StatReload`，每 0.25 s 对 `reload_dirs` 递归 `rglob("*.py")`。默认目录是整个 backend（含 `.venv` 上万文件），实测两个后端 supervisor 进程（8001 与 8016）各占 **100% CPU**、单线程 `R` 状态。

**修改**：`reload_dirs` 限定为 `backend/app`，只扫描业务代码；`main.py`/`env` 改动需手动重启（可接受）。

**效果（2026-12-06 15:10 重启后实测）**：supervisor 进程 CPU 从 **100%（500/500 ticks）降到约 5%（26/500 ticks）**，释放近一个 CPU 核；8016 端口的 14 小时遗留后端已停止。新后端以 `nohup` 方式运行在 8001，日志 `/tmp/perffast-backend.log`。

## 5. 重点接口优化前后（curl 直连 8001，中位数）

| 接口 | 优化前 | 优化后 | 响应体积 |
| --- | ---: | ---: | ---: |
| `/system/notice/available` | 14.4 ms | 14.4 ms（每页 2 → 1 次） | 0.1 KB |
| `/perf/strategy/dashboard` | 21.8 ms | —（地图不再调用） | 5.4 KB |
| `/perf/strategy/tree` | 37.5 ms | 33.5 ms | 222 KB |
| `/perf/strategy/map`（新） | — | 39.3 ms（替代上面两跳串行） | 253 KB |
| `/perf/contract/options` | 18.3 ms | 18.3 ms | 1.6 KB |
| `/perf/review/cross-review/dept` | 18.5 ms | 18.5 ms（每页 2 → 1 次） | 1.3 KB |
| `/perf/summary/list` | 23.3 ms | 24.7 ms | 26 KB |
| `/perf/summary/stats` | 21.0 ms | 21.0 ms（每页 2 → 1 次） | 0.5 KB |
| `/perf/performance/validate` | 21.0 ms | 21.0 ms（每页 2 → 1 次） | — |
| `/perf/data-center/status` | 19.7 ms | 17.3 ms | 1.7 KB |

> 说明：单接口耗时基本稳定，收益主要来自「少发请求、少串行」，而不是单条 SQL 变快。

## 6. SQL 与执行计划

- 认证依赖：每个已登录请求固定约 5 条 SQL（用户 + 角色 + 角色菜单 selectinload、当前周期、角色码），SQL 总耗时 < 1.5 ms；接口 14–39 ms 主要是 Python/序列化与响应体积，不是数据库慢。
- 战略树：一次 `level=full` 为 6 条查询（战略、一级策略、季度跟踪、二级策略、承接部门、绑定指标），已全部批量，无逐节点 N+1。
- 数据中心最新快照：窗口函数计划 `Nested Loop + WindowAgg + Seq Scan`，实测 0.34 ms / 14 buffers；当前 6 行数据不需要新索引。
- 汇总/校验：合约、评价、归档部门均已批量 Map；`effective_field_permissions` 请求级缓存生效，无逐行查库。
- 慢 SQL：本轮未发现 >5 ms 的业务 SQL；最长语句 4.3 ms（日志窗口内）。

**每页 SQL 数**：认证依赖对每个已登录请求固定执行约 5 条 SQL（用户 / 角色 / 角色菜单 / 当前周期 / 角色码），接口自身再叠加业务查询。因此页面 SQL 总量 ≈ `接口数 × 5 + 业务查询`。本轮 SQL 条数的直接下降集中在数据中心状态接口（7 → 3）；其余页面的收益来自请求数减少（89 → 70）与串行链路消除，而不是单条查询变快。

## 7. 回归结果

| 检查 | 结果 |
| --- | --- |
| 后端 ruff（改动文件） | 通过 |
| 前端 `vue-tsc --noEmit` | 通过 |
| 前端 ESLint（改动文件） | 通过 |
| 前端 vitest：`utils/http`、`strategy/map/graph` | 10 passed |
| 后端 pytest：`test_data_center_unit.py` | 2 passed |
| 后端 pytest：`test_data_center_api.py` | 3 passed |
| 后端 pytest：`test_strategy_dashboard.py` | 2 passed |
| 后端 pytest：`test_review_calc.py`、`test_summary_evaluation.py`、`test_performance_summary.py` | 34 passed |
| 浏览器探针（12 页，优化后） | 0 控制台错误 |

**未执行**：

- 全量 Playwright E2E（532 例）——按本轮策略仅在发布前执行；
- 针对性 E2E 需 `head/ops` 登录态，本机只有 `super` 令牌且 dev 验证码开启，未强行改写角色登录态；
- T42 环境对比——目标机 8001/5180 当前均为 502。

## 8. 未实施项与原因

| 项 | 原因 |
| --- | --- |
| 基础选项跨页面缓存（review/contract options） | 需要按「用户 + 业务身份 + 周期」失效；当前无统一身份版本号，贸然缓存会在切换身份后读到旧权限选项 |
| 认证结果跨请求缓存 | 代码明确要求每请求校验用户状态与实时权限（`dependencies.py:173`）；需先引入角色/菜单变更版本号，否则会延迟权限回收 |
| 新增数据库索引 | 现有执行计划均为毫秒级、数据量小；按实际计划暂不需要 |
| 战略树下发裁剪 | 222 KB（gzip 后更小）主要是一次性首屏数据，裁剪需改契约，收益低于风险 |
| 生产构建对比 | 本轮按验收约定跑 dev；生产包应另做一次 `vite build` 后的 Lighthouse/探针对比 |

## 9. 后续建议（按优先级）

1. ~~重启 dev 后端使 `reload_dirs` 生效，并停掉 8016 的遗留进程~~ **已完成（2026-12-06 15:10）**；另有 24 小时前的 725933 等无监听端口的旧 supervisor 仍占约 7% CPU，可按需清理；
2. 发布前跑一次全量 E2E（`pnpm test:e2e`）与生产构建探针；
3. 若后续要缓存基础选项/认证结果，先加「权限版本号」（角色/菜单/用户变更时自增），再按 `用户 + 身份 + 版本` 缓存；
4. 数据快照超过 10 万行后复查 `biz_data_snapshot(domain, captured_at desc, id desc)` 复合索引；
5. T42 恢复后按同一 `perf-probe.mjs` 跑一轮，区分网络/数据库/前端差异。

## 10. 复现命令

```bash
# 目标页面性能（需 playwright/.auth/<role>.json）
cd frontend/web
node playwright/perf-probe.mjs --role=super --tag=before

# 重点接口 P95
node playwright/perf-endpoints.mjs super 12

# 相关单测
npx vitest run src/utils/http/index.spec.ts src/views/module_perf/strategy/map/__tests__/graph.spec.ts
cd ../../backend
.venv/bin/python -m pytest tests/test_data_center_unit.py tests/test_data_center_api.py tests/test_strategy_dashboard.py -q
```

## 11. 第二轮优化（基于 commit 040d19b）

第二轮只触碰第一轮遗留的正确性风险与重点页面的渲染/构建开销，不重复第一轮的请求去重与链路合并。测量仍用同一个 `perf-probe.mjs`，新增 `--repeat=N` 与「可操作时间 / network idle」双指标：

- **可操作时间（interactive）**：加载遮罩消失且表格/画布/空态出现时的 `performance.now()`；
- **network idle**：页面加载后连续 500 ms 无新请求（原 `wallMs`）；
- 每个页面采样 5 次，取最近秩 P50 / P95；基线为第一轮结束时的 `after-final-super.json`（commit 040d19b）。

### 11.1 P0：正确性修复

| # | 问题 | 修复 | 位置 |
| --- | --- | --- | --- |
| 1 | GET 并发去重没有身份维度，换账号/换令牌后可能复用旧会话的在途请求 | 去重键加入访问令牌指纹（djb2，不保存令牌原文）；绩效身份切换本身会整页 reload，在途表随之清空 | `frontend/web/src/utils/http/index.ts:204` |
| 2 | 工作台 60s 缓存不会因别处的写操作失效 | 新增进程内数据修订号：任何成功写请求 +1；工作台加载时记录修订号，激活时发现变化即强制刷新 | `frontend/web/src/utils/data-revision.ts`、`views/module_perf/dashboard/index.vue:53` |
| 3 | 战略承接指标异步补齐与保存/提交、快速切部门存在竞争 | 增加 `mergeSeq` + `mergePromise`：旧响应不得落到新表；保存/提交先等待在途补齐，权重校验基于完整行集 | `views/module_perf/contract/target/index.vue:794`、`:1097` |
| 4 | 快速切换周期/筛选时，旧响应可能覆盖新数据 | 互评、汇总、自评、初评、得分、述职全部加请求序号，只应用最新一轮响应；得分页列表与详情分别加序号 | 6 个评价页 `loadData/fetchList/loadAll` |

### 11.2 P1：DOM 与主线程

| 页面 | DOM（前→后） | 长任务合计（前→后） | 可操作 P50/P95 | network idle P50/P95 |
| --- | ---: | ---: | ---: | ---: |
| 跨部门互评 | 4002 → **1693（-58%）** | 655 → **311 ms（-53%）** | 530 / 531 ms | 1260 / 1263 ms（前 1757） |
| 绩效汇总 | 4296 → 4288 | 425 → 398 ms（-6%） | 539 / 552 ms | 1390 / 1478 ms |
| 战略仪表盘 | 1602 → 1602 | 436 → **382 ms（-12%）** | 642 / 659 ms | 1277 / 1295 ms |
| 战略地图 | 1432 → 1425 | 406 → **377 ms（-7%）** | 1413 / 1456 ms | 1446 / 1489 ms |
| 工作台 | 836 → 836 | 247 → 240 ms | 601 / 641 ms | 1130 / 2523 ms |
| 目标制定 | 1107 → 1099 | 253 → 247 ms | 559 / 561 ms | 1294 / 2704 ms |

- **互评 4 张表 → 1 张**：原模板在每个 `ElTabPane` 里各挂一张完整 `FaTable`，4 个面板同时挂载（136 行、840 个单元格）。改为仅渲染当前 Tab，切换 Tab 实测 1 张表、行数按类型正确过滤（34/11/3/1）。
- **战略仪表盘**：`FaECharts` 改为进入视口才初始化（`rootMargin: 0`），首屏外图表不再参与首屏渲染；首屏内 2 张图仍即时渲染。长任务 436 → 382 ms（-12%），剩余开销主要是 Element Plus 表格与原生布局，不是图表 JS。
- **绩效汇总**：34 行 × 33 列 = 1122 个 `td` 是宽表 UI 的 DOM 下限；4 个 `.el-drawer` 均为空壳（各 9 个节点）。未改表格列、分页或交互，因此本轮不做进一步裁剪。
- **重复组件挂载**：互评的 4 份表格是唯一确认的重复挂载；汇总/仪表盘无重复业务组件。地图节点点击实测无长任务（16 条连线），未发现连线更新的主线程瓶颈。

### 11.3 P2：战略地图

- **年度切换**：未缓存季度时改为一次 `GET /perf/strategy/map`（原来先仪表盘再串行取树）；已缓存季度仍只发一次 `tree`。切换前在途树请求用 `treeSeq` 作废。
- **抽屉布局**：去掉 `querySelectorAll(".vue-flow__node-map")` + 逐节点 `getBoundingClientRect`，改用固定节点尺寸、`positions` 与当前视口计算屏幕坐标，避免强制同步布局。
- **连线更新**：实测选中节点后长任务为空，未对边对象做额外重构，避免为微小收益引入复杂度。
- **非必要加载**：地图首屏仍需要 options（年度/部门筛选来源）与完整树；部门选项只在编辑二级策略时加载。

### 11.4 P3：生产构建

`pnpm build:prod`（terser，27 s）产物：

| 项 | 结果 |
| --- | --- |
| 首屏静态 JS | 约 2.20 MB → **2.04 MB**（原始），gzip 约 528 → **495 KB** |
| 首屏 modulepreload | 30 个；移除 `highlight` 161 KB（34 KB gzip） |
| 入口 / vue-vendor | 980 KB / 599 KB（gzip 259 / 137 KB） |
| 首屏 CSS | 225 KB（单文件） |
| 字体 | 无 webfont 请求，使用 `Inter / Glow Sans SC / PingFang SC / Noto Sans CJK` 系统字体栈 |
| 大型功能块 | echarts 1.71 MB、exceljs 1.45 MB、wangeditor 954 KB、codemirror 683 KB、vue-flow 520 KB，均按路由/功能懒加载，未进入首屏 preload |
| 图标 | 已有 `build/iconSubset.ts` 按源码与菜单种子生成子集；完整 `ri/line-md` 集合仅运行时按需加载 |

**已修复**：全局 `v-highlight` 指令原先在入口静态导入 highlight.js 核心 + 10 种语言（161 KB），但项目当前没有页面使用该指令。改为指令首次处理代码块时动态 `import()`，首屏不再预加载，功能保持不变。

**未改动（需产品确认）**：`public/` 下 `dashboard.png`（1.1 MB）、`gencode.png`（1.0 MB）等展示图未压缩；它们不在首屏关键路径，但建议后续转 WebP/压缩。入口 980 KB 主要是应用壳与 Element Plus 首屏组件，进一步拆分需调整按组件分包策略，风险高于本轮收益。

### 11.5 P4：鉴权开销

- **身份有效性校验**：认证链路原先每请求调用 `IdentityService.list()` 构建完整身份列表（管理员身份 2–4 条查询）。新增 `is_active()` 只校验当前身份：管理员身份 0 次查询，角色身份 1 次，部门身份再加 1 次；口径与 `list().stale` 一致（含 kind/duty 匹配）。
- **数据权限范围**：`AuthSchema` 新增 `data_scopes`，认证时用本次请求已加载的角色直接计算；`Permission` 不再为每个数据权限查询重复查角色表。角色仍来自本次请求的数据库读取，权限实时性不变。
- 未做跨请求认证缓存（会延迟权限回收）。

接口中位数（curl 直连 8001，9 次）：

| 接口 | 第一轮后 | 第二轮后 |
| --- | ---: | ---: |
| `/system/notice/available` | 14.4 ms | **12.8 ms** |
| `/perf/user/identity/options` | 14.4 ms | **13.3 ms** |
| `/perf/data-center/status` | 17.3 ms | **15.6 ms** |
| `/system/user/current/info` | 39.0 ms | 38.1 ms（154 KB 响应体主导） |

### 11.6 回归结果

| 检查 | 结果 |
| --- | --- |
| 后端 ruff（改动文件） | 通过 |
| 前端 vue-tsc / ESLint（改动文件） | 通过 |
| 前端 vitest：http、map graph、FaUserMenu | 12 passed |
| 后端 pytest：`test_effective_permission`、`test_finance_hrbp_write_scope` | 18 passed |
| 后端 pytest：`test_identity_api` | 8 passed |
| 浏览器检查：互评 Tab 切换、地图选中/抽屉、通知面板、6 个重点页 5 次采样 | 0 控制台错误 |
| 竞态验证：互评先输入 `zzz`（人为延迟 900ms）再输入 `中心` | 最终展示 18 行「中心」结果，慢响应未覆盖新结果 |

说明：`tests/test_user_authorization.py::test_system_and_business_grants_survive_each_other_and_account_disable` 失败，原因是测试仍匹配旧提示语「组织架构人员映射」，实际提示在 commit 2580b77 已改为「周期责任角色（dept_head）只能通过考核组织人员映射维护」；与第二轮改动无关，未修改测试。

### 11.7 未覆盖项

- **年度切换**：dev 库只有 `2026年度` 一个周期，无法做真实切换测量；改动已通过类型检查与代码审查。
- **战略承接合并**：当前 dev 库所有部门 26H2 均无合约目标（sheet 为空），无法做保存/切换部门的运行时验证。
- **工作台缓存失效**：没有安全的业务写入口可用于触发修订号；逻辑为纯前端信号，未做破坏性写入验证。
- **全量 E2E / 生产预览**：按本轮策略未执行，发布前补跑。生产构建已完成产物分析，但未启动 preview 做真实网络测量。
