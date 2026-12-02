# PerfFast 企业级组织绩效管理系统重构迁移方案

> 状态：**已按人工确认调整，进入实施阶段**。FastStack 作为通用技术基座整体保留，不做模块清理与大规模重构；仅核查运行配置后直接进入业务模块迁移。
> 事实来源优先级：**源码 > 数据库导出 > 项目文档**。文档与源码冲突处以源码为准，冲突点单列于 §13。
> 证据标注：每条结论附 `文件:行号`；`【推断】` 为合理推断需复核，`【待确认】` 为需业务方决策。

---

## 0. 结论摘要与执行准则

### 0.1 一句话结论

原系统是**功能完整、业务规则扎实、但工程实现粗糙**的飞书妙搭应用；FastStack 是**基础设施完备、业务层空白**的企业级脚手架。迁移的本质是**把妙搭的 19k 行业务逻辑落进 FastStack 既有框架约束里**，而不是拼接代码，更不是再造一个基座。

平台耦合面比预想的小得多——妙搭真正提供的只有**登录身份注入**和**数据库连接**两件事，其余 19k 行业务代码是可迁移的资产。

### 0.2 执行准则（本次调整后的基线）

| # | 准则 | 对手册的约束 |
| --- | --- | --- |
| G1 | **完整保留** FastStack 现有架构、公共组件、UI/UX、基础设施与通用功能 | 不改布局体系、不换组件库、不重构 `core/`、不动 `system` 模块 |
| G2 | **不删除**暂时未使用的公共模块 | `sop`/`ops`/`task`/`generator`/`monitor` 全部原样保留，避免破坏依赖 |
| G3 | 仅核查五类运行配置：项目标识、Git 仓库、数据库配置、环境变量、独立运行能力 | 配置核查范围见 §5 |
| G4 | 优先复用、按需扩展，禁止重复建设 | 新增表一律 `biz_` / `ai_` 前缀，不复用改造 `sys_*` 语义 |
| G5 | 妙搭源码为业务事实来源，完整迁移有效业务逻辑、计算规则、审批流程、权限规则 | §2/§6/§7/§9 为迁移契约 |
| G6 | **未经业务确认，不得改变原有绩效计算口径** | §9.4 所有公式**逐字复刻**，包括已知缺陷；差异点记录待确认，不擅自"修正" |
| G7 | Fan-out Agents 并行执行独立任务，主 Agent 统一架构约束、接口契约、DB 模型与验收 | §11.5 协作约定 |
| G8 | 模块化单体，轻量化、性能、稳定性优先，避免过度设计 | 不引入工作流引擎/消息队列/微服务；审批流用 4 张表自建 |
| G9 | 配置核查完成后直接进入业务模块迁移 | 不再设"方案评审"卡点，§11 即执行顺序 |

### 0.3 待业务确认事项（不阻塞开发）

以下问题**按原系统实现原样复刻**，仅记录差异，待业务方后续确认后再决定是否调整：

| # | 事项 | 复刻口径 | 影响面 |
| --- | --- | --- | --- |
| Q1 | 周期格式 `26H1` 与 `2026年下半年` 并存 | 业务表用 `26H1`；`current_period` 迁入 `sys_param` 原值保留 | 全系统周期字段 |
| Q2 | 述职综合分三维度等权 `1/3`（代码注释自认"简化"） | **等权 1/3**，权重抽为常量不硬编码 | 最终排名 |
| Q3 | PBC 小样本组无 C 档（代码与注释矛盾） | **按代码 `Math.max(1,…)` 实现**，注释同步为实际口径 | 分档结果 |
| Q4 | 是否多租户 | 单租户，不引入 `tenant_id` | 数据模型 |
| Q5 | 飞书集成范围 | 通讯录同步 + 身份绑定 + 文档解析 | 对接工作量 |
| Q6 | `perf_summary` 计算链为反推 | 按反推链实现，字段与旧表一一对应 | 汇总重算 |
| Q7 | `strategy_level2.dept_name` 33 条不匹配部门 | 保留脏文本为展示快照，`dept_id` 允许 NULL | 战略与组织关联 |
| Q8 | `index_library.depts` 6 条"等N个部门" | 保留原文标记，M:N 只解析可确定的 155 条 | 指标适用范围 |
| Q9 | 移动端是否一期上线 | 冻结，不进一期 | 范围与工期 |

---

## 1. 审计范围、方法与证据标准

### 1.1 范围

| 对象 | 路径 | 规模 | 权限 |
| --- | --- | --- | --- |
| 妙搭系统（业务事实来源） | `/home/ubuntu/projects/work/code` | 服务端 83 文件 / 19,057 行；前端 238 文件 / 45,252 行；29 张表 | 只读 |
| FastStack（技术架构参考） | `/home/ubuntu/projects/study/FastStack` | 后端 24,000+ 行；前端 86 个组件 | 只读 |
| PerfFast（唯一可改目标） | `/home/ubuntu/projects/work/PerfFast` | 与 FastStack 逐字节相同 | 本阶段只读 |

### 1.2 方法

1. **静态源码审计**：逐模块读 controller/service/crud，提取接口、状态机、公式。
2. **数据库导出复核**：妙搭导出包含 `manifest.json`（29 表行数）、`columns.json`（480 字段元数据）、`indexes.json`、`constraints.json`、`data/*.jsonl`（约 1.2k 行），用于验证 schema 与索引真实性，并反推表间关系。
3. **交叉验证**：对关键 P0 结论（数据权限、迁移机制、菜单节点数）做独立复核，见 §13.4。
4. **差异记录**：原项目自带 `docs/` 三份报告与源码不一致处，单列于 §13.3。

### 1.3 未覆盖与边界

- 妙搭导出包的 **RLS 策略定义未包含在导出内**，租户/部门隔离逻辑需从应用层代码推断（§7.1）。
- 无法连接妙搭线上库，**数据完整性以导出时点为准**。
- 未执行任何服务启动、迁移、构建。
- **深度不均**：接口面（128 个）为全量机械抽取，合约状态机、评审计算、PBC 分档、权限矩阵为逐行精读；`summary`/`data-collection`/`index-change-approval` 三个模块的 service 内部规则尚未逐函数通读，其业务流程依据接口语义与数据结构推断，标 `【推断】`。这些模块进入 P5 开发前需补一次专项精读。

---

## 2. 原妙搭系统业务功能清单

### 2.1 规模基线

| 维度 | 数量 | 证据 |
| --- | --- | --- |
| 服务端模块 | 18 | `server/modules/` |
| REST 接口 | **128** | `@Get/@Post/@Put/@Patch/@Delete` 计数 |
| 前端路由 | 30（另 2 个页面目录未挂路由） | `client/src/app.tsx:37-72` |
| 页面权限位 | 27 | `shared/api.interface.ts:601` |
| 业务表 | 29 | `manifest.json` |
| 角色 | 8 | `shared/api.interface.ts:1` |

接口分布：`contracts` 23、`summary` 18、`review` 14、`user-management` 12、`ai-assistant` 10、`index-library` 8、`org` 7、`pending-index-library` 6、`feishu` 6、`data-collection` 6、`index-change-approval` 4、`editor-auth` 4、`auth` 4、`strategy-tracking` 2、`audit`/`aily-assistant`/`view`/`hello` 各 1。

### 2.2 角色与职责

| role_code | 业务含义 | 典型数据范围 |
| --- | --- | --- |
| `dept_head` | 部门负责人（被考核人） | 本部门 |
| `editor` | 编制人（被授权代录） | 本部门 + 被授权部门 |
| `emt` | EMT 分管领导 | 通过 `contracts.emt_open_id` 关联的下属部门 |
| `coo` / `ceo` | 高管 | 全部 |
| `president_office_ops` | 总裁办运营（流程推动方） | 全部 |
| `system_admin` | 系统管理员 | 全部（需**主动切换**管理员身份） |
| `data_provider` | 数据提供方 | 本人承接的数据需求 |

`system_admin` 出现在 27 个页面中约 20 个的 `visibleRoles` 里，其余 7 个（`strategy-dashboard`/`strategy-map`/`index-library`/`index-management`/`index-change-approval`/`cross-review` 等）不含它，但仍可通过 `isAdminMode` 放行——`getDataScope` 在管理员模式下直接返回 `all`（`permission.service.ts:132`）。这一"按页面白名单 + 隐式超管"双轨制是原系统权限最容易误判的地方，重构时应收敛为显式声明。

### 2.3 主流程一：经营合约（核心链路，4 级审批 + 双方签约）

```
draft ──submit──> pending_review ──review审批──> pending_emt
  ^                                                    │
  │                                              emt审批
  │                                                    v
rejected <──任一节点驳回── (pending_emt/coo/ceo) ──> pending_coo
  │                                                    │
  └──── resubmit（submitCount++）                      coo审批
                                                       v
                                                  pending_ceo
                                                       │
                                                   ceo审批
                                                       v
                                                  ceo_approved
                                                       │
                              sign/a + sign/b ──> sign_status
```

- **审批链**：`pending_review`（总裁办运营初审）→ `pending_emt` → `pending_coo` → `pending_ceo`，逐级串行，任一级可驳回。
- **状态枚举**（`contracts.dto.ts:24-36`）：`draft` / `submitted` / `pending_review` / `review_approved` / `pending_emt` / `emt_approved` / `pending_coo` / `coo_approved` / `pending_ceo` / `ceo_approved` / `rejected`。
  > **代码异味**：`submitted`、`review_approved`、`emt_approved`、`coo_approved` 四个值在枚举中声明，但**全项目无任何赋值点**（已 grep 验证），`approveTransition` 从 `pending_review` 直接跳到 `pending_emt`（`contracts.service.ts:1003-1008`）。迁移时只保留实际使用的 7 个状态。
- **签约**：独立于审批的 `sign_status`（`unsigned` → `sign_initiated` → `party_b_signed` → `both_signed`），甲方（`sign/a`）与乙方（`sign/b`）分别签署。
- **合约目标**：真实数据在 `contracts.targets_detail` JSONB（每份 6 项），`targets` 关系表已断链（§7.4）。
- **周期硬编码**：`CreateContractDto` 的 `period` 限死 `['26H1','26H2']`（`contracts.dto.ts:52`），**跨年度必须改代码**。数据库 CHECK 却允许到 `27H2`。重构后周期必须表驱动（`biz_period`）。

### 2.4 主流程二：指标库与指标变更

| 环节 | 能力 | 接口 |
| --- | --- | --- |
| 指标库 | 增删改查、分类/类型字典、AI 推荐 | `index-library` 8 个接口 |
| 候选池 | 待入库指标提交 | `pending-index-library` 6 个接口 |
| 变更审批 | 指标修改走 `pending_ops` 状态审批 | `index-change-approval` 4 个接口 |

指标库是**扁平结构**（无父子层级，无权重字段），层级只体现在 `index_type`（3 类）与 `category`（19 类）两个交叉维度。权重属于"部门选用指标"时才产生的属性（在合约目标上）。161 条指标是**种子批量导入**（创建时间全部落在 1.3 秒内，`creator_*` 全空）。

### 2.5 主流程三：考核评审（自评 → 初审 → 得分评审 → 述职 → 汇总）

| 阶段 | 接口 | 状态/动作 |
| --- | --- | --- |
| 指标自评 | `POST self-evaluations/save`、`/submit`、`/launch-review` | `draft` → `submitted` |
| 初审 | `POST initial-review/approve`、`/reject` | 通过后创建 `score_reviews` 记录 |
| 得分评审 | `GET/PATCH score-reviews/:id`、`POST /approve`、`/reject` | 按 `stage`（emt/coo）分别落 `emt_score`/`coo_score` |
| 述职评分 | `POST presentation-scores/save` | 按评委打分去极值 |
| 绩效汇总 | `GET perf-summary/list`、`/stats`、`POST /recalculate`、`/archive`、`PATCH /:id/calibrate` | 生成 `perf_summary` |
| 考核排期 | `assessment-schedule/list`、`/stats`、`/reorder`、`PATCH tasks/:id/status` | 13 条任务的时间轴 |
| 交叉评审 | `summary/cross-review/*` | 模板 + 提交 |
| 战略看板 | `summary/strategy-map/*` | 树 + 统计 |

计算口径见 §9.4，汇总数据结构见 §7.7。

### 2.6 组织与治理

| 模块 | 能力 | 接口数 |
| --- | --- | --- |
| `org` | 业务部门 CRUD、同步刷新、人员搜索 | 7 |
| `user-management` | 用户 CRUD、角色分配、字段权限对象、初始化默认值 | 12 |
| `editor-auth` | 编制人授权（部门 × 人 × 模块） | 4 |
| `audit` | 审计日志查询 | 1 |
| `auth` | 当前身份、身份切换、用户搜索 | 4 |

**身份切换**是原系统的一个设计特点：用户登录后默认普通身份，多部门负责人可切换部门；**系统管理员必须主动切换为管理员身份**才具备超管权限（防误操作），接口 `POST /api/auth/switch-identity`。重构建议改为 Redis 会话保存 `active_role`/`active_dept` 并校验属于可切换集合（§9.2）。

### 2.7 AI 能力

| 能力 | 实现 | 判定 |
| --- | --- | --- |
| AI 助手对话（会话、消息、文件、画像） | `ai-assistant`，10 接口 + `capabilities/*.json` | 保留 |
| 飞书文档解析 | `POST ai-assistant/feishu-doc` | 保留 |
| 指标智能建议 | `POST index-library/ai-suggestions` + `index_suggestion_generator` | 保留 |
| 图像 OCR / 联网搜索 / 后台更新 | `capabilities/*.json` 定义 | 按需 |
| Aily 工作流代理 | `aily-assistant`，1 接口 | **弃用**（输出恒为 `{}`） |

### 2.8 飞书集成

通讯录组织树同步（280 部门）、人员搜索、open_id 身份、文档解析。详见 §8.5。

### 2.9 排期与周期

`schedule` 表 13 行，按 `period`（`26H1`）+ `phase`（一、目标制定…）+ `task_name` + 起止日期 + 责任角色组织，是一条**甘特式考核日历**。第 5 阶段（述职与评审）13 条任务全部 `not_started`，对应 `presentation_scores` 空表——**述职评分功能未上线**。

> 周期格式冲突见 §7.5：`schedule.period='26H1'` vs `system_config.current_period='2026年下半年'`。

---

## 3. 原系统架构与技术依赖分析

### 3.1 技术栈（实测）

| 层 | 技术 | 证据 |
| --- | --- | --- |
| 运行时 | 飞书 aPaaS（妙搭）fullstack 模板 | `package.json` name=`fullstack-nestjs-template` |
| 服务端 | NestJS 10 + Express 5 | `@nestjs/common ^10.4.20` |
| ORM | Drizzle ORM 0.44.6 + postgres.js | `server/database/schema.ts` |
| 数据库 | PostgreSQL 17.5，schema `workspace_aadk3cuqgculw` | `docs/project-handover.md:62` |
| 前端 | React 19 + Vite 8 + TypeScript 5.9 | `package.json` |
| UI | shadcn/ui（Radix 全量）+ Tailwind 4 | `components.json` |
| 图表 | ECharts 6 + Recharts 2 | `package.json` |
| 表单 | react-hook-form + zod 4 | `package.json` |
| 请求 | TanStack Query 5 | `package.json` |
| 飞书 | `@larksuiteoapi/node-sdk` | `package.json` |

**关键特征：全部状态字段为 `varchar`，无一个 PostgreSQL enum。**

```
grep -c pgEnum server/database/schema.ts  → 0
```

状态机（`draft`/`submitted`/`pending_emt`/`pending_ops`/`calibrated`/`calibrating`/`approved`/`rejected`/`archived`…）**完全由应用层 if/else 保证**，数据库无约束。这是迁移时必须补强的地方（§9.3）。

### 3.2 妙搭平台耦合点（可替换性评估）

**共 128 处 `@lark-apaas/*` 引用，但抽象层极薄。**

| 耦合项 | 实现位置 | 提供的能力 | 替换成本 |
| --- | --- | --- | --- |
| 身份注入 | `req.userContext`（`userId` / `userName` / `userNameI18n`） | 网关解析登录态塞进请求 | **低**：FastStack 已有 JWT，替换为取 `auth.user` |
| 数据库句柄 | `DRIZZLE_DATABASE` 注入 `PostgresJsDatabase` | 连接池 | **低**：换 SQLAlchemy Session |
| 前端 identity | `@lark-apaas/client-toolkit`（90 处） | `useUserInfo` 等 | **低**：换 FastStack `useAuth` |
| 附件存储 | 平台对象存储 | 文件上传下载 | **中**：换 FastStack `UploadUtil` |
| Aily 工作流 | `aily-assistant.service.ts` | 外部 AI 工作流 | **高**：强平台绑定，建议弃用 |
| 审计字段 | 平台自动注入 `_created_at`/`_created_by` 等 | 行级审计 | **低**：FastStack `UserMixin`/`ModelMixin` 已有等价物 |

**核心结论**：妙搭只提供了「登录身份」和「数据库连接」两件事。`server/common/utils/identity.service.ts:33` 是全系统唯一真正依赖平台身份的函数，替换面收敛在这一个点。

### 3.3 原系统缺陷与风险（按严重度）

| 级别 | 缺陷 | 位置 | 迁移处置 |
| --- | --- | --- | --- |
| **P0** | 飞书应用 `app_secret` 明文硬编码 | `server/modules/aily-assistant/aily-assistant.service.ts:11` | **不迁移**；若仓库曾外泄需轮换凭证 |
| **P0** | 身份可被请求头伪造：`x-test-identity-role` / `x-simulated-open-id` 直接切换角色与身份，仅以「是否带 testRole 头」为开关 | `server/common/utils/identity.service.ts:76-108` | 迁移后**彻底移除**该机制，改由 RBAC 正规授权 |
| P1 | 加权分分母写死 100，权重合计 ≠100 时静默失真 | `server/modules/review/review.service.ts:296-305` | 重写为归一化，并加权重校验 |
| P1 | 同一加权公式两份实现，基数不同（`selfScore` vs `baseScore+adjustScore`） | `review.service.ts:834-844` vs `:296` | 合并为单一实现 |
| P1 | 述职综合分等权 1/3 系代码注释自认的「简化」 | `review.service.ts:1670-1671` | 配置化（Q2） |
| P1 | PBC 分档 `Math.max(1, …)` 使小样本组恒无 C，与注释矛盾 | `server/common/utils/pbc-grade.ts:37-39` | 明确口径后修正 |
| P2 | `system_config` 存 CEO/COO 的 `open_id` 单点身份 | `data/system_config.jsonl` | 改为角色驱动，不绑人 |
| P2 | 周期格式两套并存 | `schedule.period='26H1'` vs `system_config.current_period='2026年下半年'` | 统一（Q1） |
| P2 | 全部状态无数据库约束 | `schema.ts` 全表 | 新增 CHECK 约束或 enum |

> 说明：原项目自带 `docs/` 已自行记录部分缺陷（AGENTS.md 过时、Aily 输出为空、硬编码凭证），但**未记录** P0 身份伪造、加权分分母、PBC 小样本三处。

---

## 4. FastStack 公共能力复用清单

### 4.1 判定矩阵

| 能力 | 判定 | 复用方式 |
| --- | --- | --- |
| `base_crud` 分页/条件DSL/软删/审计字段 | **直接复用** | 业务 crud 继承后约 15 行即可 |
| `AuthPermission` 鉴权链（JWT + Redis session + 菜单权限） | **直接复用** | 每接口 `Security(AuthPermission([...]))` |
| `exceptions` 业务码→HTTP 唯一映射 | **直接复用** | 直接抛业务异常 |
| `middlewares` + trace id | **直接复用** | — |
| `OperationLogRoute` 自动脱敏落库 | **直接复用** | 路由级 `route_class` |
| `redis_crud`（含带 token 的分布式锁） | **直接复用** | 并发控制 |
| `sse_manager`（进程内 + Redis pub/sub 跨 worker） | **复用**，需补 `stop_sse_relays()` 调用 | AI 流式 |
| `ap_scheduler`（Redis 单实例锁 + builtin 白名单） | **复用** | 定时算分 |
| `ExcelUtil` 导出 / `UploadUtil` | 导出**复用**；上传需扩白名单 | §9.6 |
| `system` 模块（19 张表：用户/部门/角色/菜单/字典/参数/日志/通知/岗位/工单/版本） | **核心复用** | 组织底座 |
| `common/file` | 直接复用 | 附件 |
| `ai/rag` | **复用**，需修 `tenant_id` 来源 | 知识库 |
| `ai/harness` | **扩展**（缺 HTTP 入口与 worker） | 可选 |
| 数据权限 `core/permission.py` | **保持不动**；在 `perf/` 层新增业务数据范围解析器 | §9.2 |
| 审批流 | **新建** `perf/approval`（4 张表，轻量自建） | §9.3 |
| `task/cronjob` | 复用（作定时算分载体） | — |
| `task/storage` / `ops` / `sop` / `generator` / `monitor` | **原样保留，不删除** | G2 |

### 4.2 前端复用

| 能力 | 判定 |
| --- | --- |
| `useTable` + `FaTable` + `FaForm` + `FaDialog` + `FaSearchBar` 五件套 | **直接复用**，已构成"列表页标准化" |
| 9 个核心 hooks（`useTable`/`useTableColumns`/`useTableSelection`/`useCrudForm`/`useCrudDialog`/`useAuth`/`useTableHeight`/`useImportExport`/`useChart`） | 直接复用 |
| 约 22 个核心 `Fa*` 组件 | 直接复用 |
| 动态路由（`sys_menu` 驱动） | **直接复用**，新增页面无需改路由文件 |
| `FaWangEditor` 富文本 / `FaFileUpload` 附件 | 已覆盖 |
| 指标打分矩阵 / 审批流可视化 / 组织人员选择器 / 看板钻取 / 批量编辑 / PDF 导出 | **缺失，需新建**（§10.3） |

**架构优点**：`src/components` 公共层不依赖任何示例模块 API，业务页面可以独立沉淀，不需要触碰公共层。

**观察项（一期不改）**：`router/route-loader.ts:24` 用 `import.meta.glob(..., { eager: true })` 将全部页面打进主包，无路由级代码分割。当前页面数下不构成问题；若业务页面超过 40 个再评估，改动属基座级调整，需单独确认。

---

## 5. 初始化异常修复与运行配置核查

> 原则：**不改架构、不删模块**。本节只记录目录结构修复与五类运行配置的核查结果，全部已执行完毕。

### 5.1 目录嵌套异常与修复（已完成）

**现象**：项目被初始化了两次。`init-project.sh` 执行后目标目录已存在，导致脚本把"改名后的正确工程"生成到了 `/home/ubuntu/projects/work/PerfFast/perf-fast/`，而外层 `/home/ubuntu/projects/work/PerfFast/` 仍是**未改名的 FastStack 副本**。两套内容并存，真相源不明。

**根因**：`init-project.sh` 要求目标目录不存在（`[ -e "$DEST" ] && exit 1`），但实际执行时绕过了该判断，产物落进了源目录内部。

**影响**：外层未改名（容器名/库名/端口与基座完全相同）；内层虽是正确产物，却带独立空 `.git` 且被外层 `.git` 当作未跟踪目录。

**修复步骤**：

| 步 | 操作 | 结果 |
| --- | --- | --- |
| 1 | 全量备份外层（排除 `node_modules`/`.venv`/缓存/`dist`） | `/home/ubuntu/projects/work/.perffast-backup-20261129-210246`（104MB，含 `.git` 与嵌套目录 1153 个文件） |
| 2 | 以内层为基准覆盖外层 6 个差异文件 | `deploy.sh`、`pnpm-lock.yaml`（外层误删，已恢复）、`backend/env/.env.example`、`frontend/web/.env.{development,production}.example`、`frontend/web/package.json` |
| 3 | 校验覆盖后内外层无差异 | 除生成文件与 `docs/plans` 外 `diff -rq` 无输出 |
| 4 | 文件数比对确认备份完整后删除嵌套目录 | 原 1153 = 备份 1153 |
| 5 | 重建独立 Git 仓库 | `git init -b main`，**0 remote**，保留 `core.hooksPath=.husky/_`，0 提交（工作区待首次提交） |

**保留的已有成果**：外层 `docs/plans/perffast-migration-plan.md`（本方案）、外层已生成的 `backend/env/.env.dev`、`frontend/web/.env`、`frontend/web/.env.development`、`.venv` 与 `node_modules` 全部原地保留，未重装依赖。

**关于 Git 历史**：外层原有 15 个提交经 `rev-list` 比对与 `study/FastStack` **完全一致，无独有提交**；因此重建仓库不丢失任何 PerfFast 独有的历史。原 `.git` 完整保存在上述备份中，FastStack 侧也保留同一份历史。

### 5.2 配置隔离结果（实测）

| 项 | 修复前 | 修复后 |
| --- | --- | --- |
| compose 项目名 | `faststack-dev`（与基座冲突） | `perf-fast-dev` |
| 容器名 | `faststack-dev-*` | `perf-fast-dev-{postgres,redis,mysql,etcd,minio,milvus,attu}` |
| 网络 | `faststack-network` | `perf-fast-network` |
| 生产镜像/容器 | `faststack-*` | `perf-fast-*` |
| 数据库名 | `faststack` | `perf_fast` |
| PostgreSQL 端口 | 5434（被基座占用） | **5436** |
| Redis 端口 | 6380（被基座占用） | **6382** |
| Git remote | `RudyGo8/FastStack.git` | **无**（本地独立仓库，分支 `main`） |
| 后端 CLI | `faststack_cli` | `perffast_cli` |
| 日志文件 | `faststack.log` | `perffast.log` |
| 调度锁键 | `faststack:scheduler:lock` | `perffast:scheduler:lock` |
| SSE 频道 | `faststack:sse:` | `perffast:sse:` |
| API 标题 | ` FastStack 🎉 ` | ` PerfFast 🎉 ` |
| 前端 `systemInfo.name` / `VITE_APP_TITLE` | FastStack | PerfFast |
| nginx `server_name` | `service.faststack.com` | `service.perffast.com`（**上线前须替换为真实域名**） |
| 根包名 | `faststack` | `perf-fast` |

同时把 `frontend/app` 移动端的标题、分享文案、i18n 词条一并改为 PerfFast。

**保留不动**：`frontend/web/package.json` 中上游 `repository`/`author`/`homepage`（Gitee FastStack）属 MIT 署名，改名会造成错误归属；`backend/app/utils/crypto_util.py:23` 的 HKDF info 参与密钥派生，保持不动。`SECRET_KEY` 开发占位值改为 `perffast-dev-*` 前缀，避免与基座同值时 token 可互换。

生产侧 `docker/docker-compose.yaml` 同步改了容器名与库名默认值，**编排结构未动**。

### 5.3 独立运行验证（实测）

| 验证项 | 结果 |
| --- | --- |
| 容器 | `perf-fast-dev-postgres`(5436)、`perf-fast-dev-redis`(6382) 均 healthy；基座 5434/6380、SopFast 5433/6381、妙搭 5435 **未受影响** |
| 数据库 | 新库 `perf_fast` 自动创建，`pgvector` 扩展 0.8.7 就绪 |
| 建表 | 48 张表创建成功，含 `sys_user`/`sys_menu`/`sys_role`/`sys_dept`/`ai_vector_chunk` |
| 种子数据 | `sys_user`=3、`sys_menu`=162、`sys_role`=3 |
| 后端 | 启动成功，253 个接口，`/api/v1/monitor/health/check` 返回 200 且 `db_status=1`、`redis_status=1` |
| 应用标识 | 健康检查返回 `"name":" PerfFast 🎉 "`、`version=0.1.0` |
| 前端 | Vite 7.3.3 启动于 5180，首页 HTTP 200，`<title>PerfFast</title>` |

### 5.4 修复过程中发现的基座缺陷

**pgvector 引导缺陷（P1，已修复）**

`VECTOR_STORE_ENABLE=False` 时 `initialize.py:62-75` 会跳过扩展创建，但 `core/database.py` 的 `create_tables()` 仍对 `MappedBase.metadata` 执行全量 `create_all`，其中包含 `ai_vector_*` 三张表 → **全新数据库 + 默认配置无法启动**，报 `type "vector" does not exist`。

基座自身不受影响只是因为它的 `faststack` 库历史上已装过 `vector` 扩展，属"幸存者偏差"。

2026-11-30 代码修复：`ai_vector_*` 三张表的 `__table_args__` 声明 `info={"requires_extension": "vector"}`，由 `app/core/base_model.py:is_active_table` 统一裁决——`VECTOR_STORE_ENABLE=False` 时 `create_tables()` 不建这三张表，alembic autogenerate 的 `include_name`/`include_object` 两侧也同步排除（既不生成 `create_table`，也不会把存量向量表误判为多余而 `DROP`）。`.env.dev` 保持 `VECTOR_STORE_ENABLE=False` 即可启动；需要 RAG 时再置 `True`（dev compose 已用 pgvector 镜像），启动会自动建扩展与向量表，开关关闭后存量向量表保留不动。

**其他**：`deploy.sh` 曾被误删（已从内层基准恢复）；`npm run dev` 启动时提示 `@iconify/iconify` 无法解析（基座既有告警，不影响启动）。

### 5.5 未处置事项

| 事项 | 为什么不处置 |
| --- | --- |
| 162 个菜单节点中的示例模块（`/task` 37、`/generator` 11、`/monitor` 8、`/swagger` 2） | **按 G2 全部保留**。绩效菜单以**新增**方式追加，不改动既有节点 |
| `sop`/`ops`/`task/storage`/`generator` 四个后端模块 | **按 G2 全部保留**，不删 |
| 上游 ICP 备案号、`sys_version` 上游发布记录 | 属数据清理，不阻塞迁移，延后处理 |
| `frontend/web/package.json` 上游仓库地址与作者 | MIT 署名，改名会造成错误归属 |
| `SKILL.md` 的 skill 名称 `faststack-dev` | 是工具链标识符，改名可能影响 skill 解析，留待确认 |
| `backend/tests/test_ai_rag.py:52-53` 样例文本 "FastStack 使用 PostgreSQL" | 嵌入测试用的例句，无业务含义 |
| 备份目录 `.perffast-backup-20261129-210246` | **保留**，待人工验证后再决定删除 |

### 5.6 核查结论

目录嵌套与初始化异常已修复：项目根目录为 `/home/ubuntu/projects/work/PerfFast`，无嵌套 `perf-fast`，Git 仓库独立且无任何远程，运行配置与其他三个项目（FastStack / SopFast / 妙搭）在容器名、网络、库名、端口上全部隔离，**已实测可独立启动前后端**。

遗留一项基座级缺陷（pgvector 引导）未修复，已记录处置方式。可进入业务模块迁移阶段。

---

## 6. 新旧业务模块映射表

### 6.1 后端模块映射

| 原模块（NestJS） | 接口 | 目标位置（`app/modules/`） | 处置 | 说明 |
| --- | --- | --- | --- | --- |
| `auth` | 4 | `system/auth`（复用）+ `perf/org` | 拆分 | 登录态走 FastStack JWT；身份切换另建 |
| `org` | 7 | `perf/org` | 重写 | 部门 CRUD + 飞书同步 |
| `user-management` | 12 | `system/user`、`system/role`（复用）+ `perf/org`（字段权限） | 拆分 | 用户/角色走系统模块，字段权限是业务能力 |
| `editor-auth` | 4 | `perf/org` | 合并 | 与部门授权同域 |
| `index-library` | 8 | `perf/index` | 重写 | 含 AI 建议 |
| `pending-index-library` | 6 | `perf/index` | **合并** | 候选池 = `status='pending'` |
| `index-change-approval` | 4 | `perf/index` + `perf/approval` | 整合 | 变更审批走统一审批引擎 |
| `contracts` | 23 | `perf/contract` | 重写 | 4 级审批 + 双方签约 |
| `review` | 14 | `perf/review` | 重写 | 自评/初审/得分评审/述职 |
| `summary` | 18 | `perf/summary`、`perf/strategy`、`perf/dashboard` | 拆分 | 汇总、排期、战略看板、交叉评审、首页待办混在一个模块里，需按域拆开 |
| `data-collection` | 6 | `perf/demand` | 重写 | 数据需求填报 |
| `strategy-tracking` | 2 | `perf/strategy` | 合并 | 与 `summary/strategy-map` 同域 |
| `audit` | 1 | `perf/audit` | 重写 | 业务级审计，非 HTTP 日志 |
| `feishu` | 6 | `system/feishu`（新建） | 重写 | 通讯录同步 + 人员搜索 |
| `ai-assistant` | 10 | `ai/chat`（复用扩展） | 迁移 | 会话/消息/文件/画像 |
| `aily-assistant` | 1 | — | **弃用** | 输出恒空 + 强平台绑定 |
| `hello` / `view` | 2 | — | **删除** | 平台模板 |

**新增公共能力**：`perf/approval`（审批引擎，原系统没有独立模块，审批逻辑散落在 `contracts`/`index-change-approval` 的 service 里）。

### 6.2 前端页面映射（30 路由）

| 原路由 | 目标分组 | 新页面路径 | 复用度 |
| --- | --- | --- | --- |
| `/dashboard` | 工作台 | `module_perf/dashboard` | 重做 |
| `/strategy-map`、`/strategy-dashboard`、`strategy-support`(未挂路由) | 战略管理 | `module_perf/strategy/{map,dashboard,board}` | 中 |
| `/index-library`、`/index-management`、`/index-change-approval`、`/pending-index-library` | 指标管理 | `module_perf/index/*` | 高（标准列表页） |
| `/contract-target`、`/contract-approval`、`/contract-summary`、`/my-contract`、`/pending-sign`、`/contracts/:id` | 绩效合约 | `module_perf/contract/*` | 中（含矩阵编辑） |
| `/self-evaluation`、`/initial-review`、`/score-review`、`/presentation-score` | 考核评分 | `module_perf/review/*` | 中（含打分矩阵） |
| `/perf-summary`、`/assessment-schedule` | 汇总与分析 | `module_perf/summary/*` | 中 |
| `/cross-review` | 交叉评审 | `module_perf/review/cross` | 中 |
| `/data-collection` | 数据采集 | `module_perf/demand` | 高 |
| `/quarterly-tracking` | 战略跟踪 | `module_perf/strategy/tracking` | 高 |
| `/org-management`、`/editor-auth`、`/user-role-mgmt`、`/field-permission` | 系统管理 | `module_system/*` + `module_perf/org/*` | 高（直接复用系统页） |
| `/audit-center` | 治理 | `module_perf/audit` | 高 |

**接入规则**（沿用 FastStack）：`src/api/module_perf/<x>/` 与后端模块一一对应；页面 `defineOptions({name})` 必须与 `sys_menu.route_name` 一致，否则 KeepAlive 失效；**不需要改前端路由文件**，只加分菜单记录。

### 6.3 目标后端目录

```
app/modules/
├── system/          （复用，19 张 sys_* 表）
├── perf/
│   ├── org/         biz_dept_profile, biz_feishu_dept, biz_user_role_dept
│   │                biz_editor_auth, biz_field_permission
│   ├── strategy/    biz_strategy, biz_strategy_l1, biz_strategy_l2, biz_strategy_l1_tracking
│   ├── index/       biz_index_library, biz_index_library_dept, biz_index_change
│   ├── contract/    biz_contract, biz_contract_target, biz_contract_approval
│   ├── review/      biz_self_eval, biz_score_review, biz_cross_review, biz_presentation_score
│   ├── summary/     biz_perf_summary, biz_schedule, biz_period, biz_quarterly_tracking
│   ├── demand/      biz_data_demand
│   ├── audit/       biz_audit_log
│   └── approval/    biz_approval_instance/node/task/log（新建公共能力）
└── ai/
    ├── chat/        ai_chat_conversation, ai_chat_file, ai_dept_profile（复用扩展）
    └── rag/         ai_vector_*（复用）
```

每个功能目录仍只放五类文件：`controller.py` / `service.py` / `crud.py` / `model.py` / `schema.py`；路由只在 `app/api/v1/routers.py` 的 `DOMAIN_CONTROLLERS` 注册。

---

## 7. 新旧数据库表及字段映射

### 7.1 源库实况

| 指标 | 数值 | 证据 |
| --- | --- | --- |
| 表 / 字段 / 行数 | 29 / 480 / 1192 | `columns.json`、`manifest.json` |
| 外键 | **2 个**，都在 `user_departments` | `constraints.json` |
| UNIQUE / CHECK | 4 / 1 | 同上 |
| 无 FK 的表 | **28 张** | 完整性 100% 靠应用层 |

**结论**：这是一套"关系约束近乎为零"的库。迁移到 SQLAlchemy 时必须补 FK，否则新系统的数据一致性不会比旧系统更好。

### 7.1.1 RLS 对导出完整性的影响（结论：**未造成数据缺失**）

源库 29 张表虽全部 `row_security_active=true`，但：

| 核查项 | 结果 |
| --- | --- |
| 迁移仓库内 `CREATE POLICY` | **0 条** |
| 平台角色权限 | 拥有 `arwdDxtm` 全权 |
| 项目自述 | 「数据库层 PUBLIC 全通」 |
| 导出数据内部自洽性 | 46 个用户全部有角色；30 个 active 部门对应 30 条 `perf_summary`（0 缺 0 多）；`feishu_departments` 280 = 19+57+138+66（层级自洽） |

**判定：导出为全量，可作迁移基准。**

原系统的"部门隔离"**完全在应用层**实现（`PermissionService.getAccessibleDeptIds` → 各 service 拼 `dept_id in (...)`），数据库不承担隔离职责。这正是新系统必须把隔离逻辑重写进服务层、且不能依赖数据库兜底的原因（§9.2）。

### 7.2 身份与组织：三套数据如何收口

| 数据集 | 行数 | 实际角色 | 处置 |
| --- | --- | --- | --- |
| `users` | 46 | **人员主数据**（name + open_id） | → `sys_user`，`uuid` 存旧 uuid 作迁移键 |
| `users.dept_id` | 31 有值 | **主部门（唯一）** | → `sys_user.dept_id`（uuid→int 映射） |
| `user_departments` | 36 | **冗余**：31 条 primary 与 `users.dept_id` 逐条一致，额外 5 条全属同一测试管理员 | **废弃** |
| `user_roles` | 114 | **权限主体** `(open_id, role, dept)` 三元组 | 拆：61 条去重 `(user,role)` → `sys_user_roles`；91 条带部门 → `biz_user_role_dept` |
| `org_departments` | 32 | **考核部门**（负责人/甲方/BP/体系），扁平无 parent | 拆：树/编码/状态 → `sys_dept`；业务属性 → `biz_dept_profile` |
| `feishu_departments` | 280 | **全公司组织树镜像**，与 org 无任何 DB 关联，名称匹配仅 23/32 | 独立 `biz_feishu_dept`，**不并入 `sys_dept`** |

**关键判断：`feishu_departments`(280) 与 `org_departments`(32) 不能合并。**

- 只留 feishu：业务属性（甲方/BP/体系/类型）无处承载，且所有部门下拉会混入 250 个非考核部门。
- 只留 org：失去组织树与层级页面。
- **两表并存**：`sys_dept` 只放 32 个考核部门；`biz_feishu_dept` 放 280 行只读镜像（带 parent/path/level）；`biz_dept_profile.feishu_dept_id` 单向关联，23 条可匹配，其余允许 NULL 人工补。
- `sys_dept.parent_id` 推导：按 `feishu_dept_id` 沿 feishu parent 链上溯到最近的考核部门作为父节点，匹配不到挂虚拟根"迈金科技"。

`field_permissions.target_value` 已经是 8 个 `role_code`，与 `sys_role.code` **无需转换**，迁移成本极低。

### 7.3 表级映射总表

| # | 原表 | 行数 | 新表 / 处置 | 类型 | 要点 |
| --- | --- | --- | --- | --- | --- |
| 1 | `users` | 46 | `sys_user` | 映射 | `username`=open_id；password 写不可用哈希；排除测试账号 |
| 2 | `user_roles` | 114 | `sys_user_roles` + `biz_user_role_dept` | 拆表 | FastStack 角色无 dept 维度 |
| 3 | `user_departments` | 36 | — | **废弃** | 无新增信息 |
| 4 | `org_departments` | 32 | `sys_dept` + `biz_dept_profile` | 拆表 | parent 由 feishu 推导 |
| 5 | `feishu_departments` | 280 | `biz_feishu_dept` | 保留 | 只读镜像 + 自引用 FK |
| 6 | `field_permissions` | 180 | `biz_field_permission` | 保留 | `field_code` 是旧前端字段名，需按新模型重映射 |
| 7 | `editor_authorizations` | 1 | `biz_editor_auth` | 拆表 | 数组规范化为 `(dept,user,module)`，1→2 行 |
| 8 | `system_config` | 3 | `sys_param`（部分） | 合表 | 见 §7.5 |
| 9 | `audit_logs` | 57 | `biz_audit_log` | 新建 | `sys_operation_log` 是请求日志，承载不了 before/after/模拟身份 |
| 10-13 | `strategies` / `strategy_level1` / `strategy_level1_tracking` / `strategy_level2` | 10/35/25/112 | `biz_strategy*` 四表 | 保留 | L2 的 `dept_id` 100% 空，`dept_name` 为脏文本 |
| 14 | `index_library` | 161 | `biz_index_library` + `biz_index_library_dept` | 拆表 | `depts` 顿号文本 → M:N，155 条可精确解析，6 条截断为"等N个部门"保留原文 |
| 15 | `pending_index_library` | 0 | — | **废弃** | 语义可由 `status='pending'` + 变更单表达 |
| 16 | `index_change_approvals` | 2 | `biz_index_change` | 保留 | before/after 继续 JSONB |
| 17 | `contracts` | 2 | `biz_contract` + `biz_contract_target` + `biz_contract_approval` | 拆表 | **`targets_detail` 是活数据** |
| 18 | `targets` | 2 | — | **废弃** | 两行均为孤儿 |
| 19 | `quarterly_tracking` | 0 | `biz_quarterly_tracking` | 建空表 | 功能未上线 |
| 20-23 | `self_evaluations` / `cross_reviews` / `score_reviews` / `presentation_scores` | 2/2/1/0 | `biz_self_eval` 等 | 保留 | 调整记录建议扁平化 |
| 24 | `data_demands` | 12 | `biz_data_demand` | 保留 | 三个 JSONB 全空 |
| 25 | `schedule` | 13 | `biz_schedule` | 保留 | date 无时区 |
| 26 | `perf_summary` | 30 | `biz_perf_summary` | 保留 | 0-100 分与 1.0-1.15 系数不能共用精度 |
| 27-29 | `ai_conversations` / `ai_conversation_files` / `ai_dept_profile` | 27/6/1 | `ai_chat_conversation` / `ai_chat_file` / `ai_dept_profile` | 改名前移 | 归 `app/modules/ai/chat/` |

**合计**：新建业务表约 **28 张**，复用 `sys_user`/`sys_dept`/`sys_role`/`sys_user_roles`/`sys_param`。

### 7.4 三处已断链（迁移脚本必读）

| # | 断链 | 事实 | 处置 |
| --- | --- | --- | --- |
| 1 | **`contracts` ↔ `targets`** | `targets` 两行 `contract_id` 均指向不存在的 `6509b812…`；真实目标在 `contracts.targets_detail` JSONB（各 6 项） | **从 JSONB 解析重建 `biz_contract_target`，不读 `targets` 表** |
| 2 | `index_library` ↔ `targets`/`index_change_approvals` | `index_id` 100% 为空，全部改用 `index_name` 文本冗余 | 迁移后补 FK，文本做名称匹配回填 |
| 3 | `strategy_level2` ↔ `org_departments` | `dept_id` 100% 空；`dept_name` 是脏文本（45 distinct / 33 不匹配 / 含换行附注），无索引 | `dept_id` 改 nullable FK；`dept_name` 降级为展示快照，不参与查询 |

已亲验 #1：`contracts` 两条 id 与 `targets.contract_id` 完全不交集。

### 7.5 `system_config` 与周期口径

`system_config` 3 条：`current_period='2026年下半年'`、`ceo_open_id`、`coo_open_id`。

- `current_period` 与业务周期 `26H1` **格式冲突**，且 `contracts` 的 CHECK 只允许 `26H1/26H2/27H1/27H2`。建议删除该参数，改建 `biz_period(period_code, name, start_date, end_date, is_current)`。
- `ceo_open_id`/`coo_open_id` 是"人"不是"配置"，人员变动必漏改。改为按 `sys_role` 的 ceo/coo 成员查询。
- `config_type` 与 FastStack `sys_param.config_type`（boolean 内置标志）语义冲突，统一 `config_type=false`。

### 7.6 类型与精度

| 类型 | 列数 | SQLAlchemy 2 写法 | 注意 |
| --- | --- | --- | --- |
| `uuid` | 60 | `Mapped[uuid.UUID]` + `Uuid` | 新表用 int 主键 + `uuid` 列存旧值作迁移键 |
| `jsonb` | 20 | `Mapped[dict]` + `JSONB` | 见下 |
| `numeric` | 25 | `Mapped[Decimal]` + `Numeric(p,s)` | **禁止 float 累加得分** |
| `timestamptz` | — | `DateTime(timezone=True)` | `schedule` 的 date 无时区 |

需继续保留 JSONB 的：`index_change_approvals.before/after`、`cross_reviews.dimension_scores`、`data_demands` 三个空 JSONB。
建议规范化的：`contracts.targets_detail`（→ `biz_contract_target`）、`score_reviews.indicator_details`（→ item 表）、`presentation_scores.judge_scores`（→ 评委子表）、`perf_summary.adjustment_records`（→ 4 组 value/reason）。

### 7.7 `perf_summary` 汇总口径

- **粒度**：`(period, dept_id)` 一行，30 行 = 26H1 全部 30 个 active 部门，0 缺失 0 多余，应补 `UNIQUE(period, dept_id)`。
- **两套尺度并存**：0-100 分（`contract_final`/`goal`/`team`/`ai`/`comprehensive`）与系数（`performance_leveling` 1.0~1.03、`coo_capped` 1.0~1.15）。
- **计算链**（由字段名 + `adjustment_records` 反推，`【推断】`，需业务确认）：
  `comprehensive_score` → `performance_leveling` 系数 → `accelerated_score` → `+emt/team/ai_adjust` → `coo_capped_score` → `+ceo_adjust` → `final_score` → 按排名比例分档 `pbc_grade` + `rank`。
- **数据性质**：30 行时间戳完全相同、四个输入分各只有一种取值 → 一次性批量生成，**不是真实逐部门评审结果**。迁移只作快照保留，`rank`/`pbc_grade` 由服务层重算。

### 7.8 迁移排除项（测试/演示数据）

`验收助手`（`open_id=1861259123509369`，非 `ou_` 前缀）、部门 `测试部门-API验证` 与 `E2E测试部门`、`contracts`/`targets`/`self_evaluations`/`score_reviews`/`cross_reviews`/`index_change_approvals` 中含"自动化测试提交""E2E测试提交"的行、`audit_logs` 28 条 `switch_test_identity`、`perf_summary` 中 `specialNote='测试校准E2E'` 的行。

**这些数据不进生产库。** 迁移脚本需提供 `--include-demo` 开关仅用于测试库。

### 7.9 ETL 脚本要求

| 项 | 要求 |
| --- | --- |
| 幂等 | 以 `ModelMixin.uuid` 作业务键 upsert，可重复执行 |
| 顺序 | dept → user → role → user_role_dept → feishu_dept → 权限 → 战略 → 指标 → 合约 → 评审 → 汇总 → 其他 |
| 约束 | 先建表导数，最后统一 `ALTER TABLE ADD CONSTRAINT`，并先做孤儿清洗 |
| 校验 | 逐表行数比对；`biz_contract_target`=12（2×6）、`perf_summary`=30、`sys_user`=45、`sys_dept`=32 |
| 隔离 | 源备份、测试库、生产库三向隔离；备份与 `.env` 不入 Git |
| 归档 | 一次性迁移记录归 `docs/history/` |

---

## 8. 妙搭平台依赖替换方案

### 8.1 身份与登录（替换 `req.userContext`）

| 项 | 妙搭 | PerfFast |
| --- | --- | --- |
| 登录态 | 平台网关注入，`resolveOperator()` 用**姓名 ilike 匹配**兜底 | FastStack JWT + Redis session |
| 主键 | `open_id`（业务）/ `userId`（Aily）**两套并存易混** | `sys_user.id` 单一主键，`open_id` 降级为 `feishu_open_id` 普通列 |
| 角色 | `user_roles` 表，单用户多角色带 `dept_id` | `sys_user_roles` + `sys_role`；`dept_id` 维度保留在业务表 |

妙搭的身份解析相当脆弱：`identity.service.ts:46-56` 用显示名 `ilike` 匹配用户，重名即错配；`failover` 落到 `userId` 当 `open_id` 用。**迁移后不保留此逻辑**，改为登录即绑定，`feishu_open_id` 唯一索引。

### 8.2 数据库（替换 `DRIZZLE_DATABASE`）

Drizzle → SQLAlchemy 2 的映射是机械转换，注意四类特殊类型：`uuid`、`jsonb`、`numeric`、`timestamp with time zone`。妙搭的审计字段（`_created_at`/`_created_by`/`_updated_at`/`_updated_by`）由平台注入，FastStack 的 `ModelMixin`/`UserMixin` 提供等价物，迁移时映射为 `created_at`/`created_id` 等标准列。

### 8.3 前端 toolkit（替换 90 处 `@lark-apaas/client-toolkit`）

主要是 `useUserInfo` 一类身份 hook 与平台 UI 包装。FastStack 的 `useAuth()` 与 `Fa*` 组件可直接承接。

### 8.4 附件存储

妙搭 `ai_conversation_files` 与业务附件走平台对象存储。迁移后统一走 FastStack `UploadUtil` + `common/file`，**需扩白名单**：当前仅图片 + xls/xlsx、10MB（`setting.py:229-239`），绩效场景必须支持 `docx`/`pdf`，建议按 `upload_type` 分档限额。

### 8.5 飞书集成保留范围

| 能力 | 处置 | 理由 |
| --- | --- | --- |
| 通讯录同步（`feishu_departments` 280 行） | **保留** | 组织数据源，映射进 `sys_dept` |
| 身份认证（open_id） | **保留**，降级为账号绑定属性 | 飞书扫码登录仍是刚需 |
| 消息推送 / 待办提醒 | **保留** | 绩效催办强需求 |
| 附件 | 替换为自建存储 | 解耦 |
| **Aily 工作流代理** | **弃用** | 输出恒为 `{}`（结束节点未配出参），且绑死平台 |
| Agno / 自建 LLM 对话 | 用 FastStack `ai/chat` 承接 | — |

---

## 9. 目标架构设计

### 9.1 后端分层与模块

严格沿用项目规范：`app/modules/<模块>/<功能>/{controller,service,crud,model,schema}.py`，路由只在 `app/api/v1/routers.py` 的 `DOMAIN_CONTROLLERS` 注册。

（模块清单见 §6）

### 9.2 权限与数据范围设计（核心改造）

**复用妙搭的业务语义，重写 FastStack 的实现。**

妙搭的权威定义在 `shared/api.interface.ts:601`（27 个页面权限位）与 `:648`（完整矩阵）：8 个角色 `dept_head` / `editor` / `emt` / `coo` / `ceo` / `president_office_ops` / `system_admin` / `data_provider`，11 种 `DataScopeType`。

FastStack 现有实现的三个硬伤（必须重写）：

1. `core/permission.py:57-64` 按**创建人所在部门**过滤，而非**数据归属部门**。绩效场景里"这张合约属于哪个部门"与"谁创建了它"是两件事，当前实现直接错配。
2. `sys_role_depts` 表在 `role/service.py:165` 被**硬编码传入空数组** `dept_ids=[]`，该表永久为空，自定义数据权限从未生效。
3. `sys_role.data_scope` 取值域在三处不一致：`permission.py:16-18`（1-3）、`role/schema.py:25-30`（1-5）、`validator.py:340-346`。

**设计**：每张业务表显式声明 `org_field`（数据归属部门列，如 `contracts.dept_id`），`Permission` 按该列过滤；数据范围类型扩展为妙搭的 11 种；扩展人（`editor`）授权走独立表。

### 9.3 审批流引擎（必须自建）

**现状**：FastStack 无审批引擎。`task/storage/workflow` 是文件传输 DAG（`source/target/transfer_mode`），不含审批人/会签/转办；`ai/harness/approval.py` 只是 agent 单步工具审批。

**设计原则**：轻量，4-5 张表，不引第三方引擎（符合"不引入无必要中间件"）。

| 表 | 职责 |
| --- | --- |
| `biz_approval_instance` | 流程实例：业务类型、业务 ID、当前节点、状态 |
| `biz_approval_node` | 节点定义：顺序、审批角色/审批人、会签方式 |
| `biz_approval_task` | 待办任务：实例、节点、指派人、处理结果、意见、时间 |
| `biz_approval_log` | 全过程流水（含驳回、撤回、转办） |

并发与幂等：审批动作以 `(instance_id, node_id, operator_id)` 做幂等键，配合 `version` 列乐观锁，防止重复审批与并发覆盖。

### 9.4 绩效计算引擎

**准则 G6：逐字复刻原口径，不擅自"修正"。** 下表所有公式按妙搭源码原样实现，已知缺陷同步保留并记录，待业务确认后再统一调整（见 §0.3）。

| 口径 | 公式（复刻原样） | 来源 | 已知缺陷 |
| --- | --- | --- | --- |
| 指标加权分 | `Σ(score × weight) / 100`，权重合计为 0 时返回 0 | `review.service.ts:296-305` | 分母写死 100，权重合计≠100 时失真；`totalWeight` 只用于零值判断 |
| 得分评审最终分 | `加权基准分 + emtAdjust + teamAdjust + aiAdjust + ceoAdjust` | `review.service.ts:1280-1281` | — |
| 述职去极值 | 评委数 ≤2 取算术平均；≥3 去掉一个最高一个最低后平均 | `review.service.ts:283-294` | 3 人评委时只剩中位数 |
| 述职综合分 | `(目标去极值 + 团队去极值 + AI去极值) / 3` | `review.service.ts:1671` | 等权为代码注释自认的"简化" |
| PBC 分档 | 按 `deptType` 分组降序；`aCount=max(1,ceil(n*0.1))`、`bPlus=max(1,floor(n*0.55)-a)`、`b=max(1,floor(n*0.95)-a-bPlus)`、其余 C | `pbc-grade.ts:25-60` | 小样本组恒无 C，与注释矛盾 |
| 进度等级分 | `not_started:0 / planning:15 / mid_execution:40 / steady_progress:65 / final_stage:85 / completed:100 / exceeded:110` | `review.service.ts:62-70` | — |

实现要求：

1. **单一实现**：加权分在妙搭有两份（`review.service.ts:296` 与 `:834-844`），复刻时合并为一个函数，但**行为与主实现 `:296` 一致**，不采用 `:834-844` 的变体基数。
2. **精度**：全链路 `Decimal`，落库 `numeric`，禁止 float 累加得分。妙搭用 `String(number)` / `toFixed(2)`，复刻输出格式但内部用 Decimal。
3. **常量可调**：`/100`、`1/3`、`0.1/0.55/0.95` 全部抽为模块常量（不散落硬编码），业务确认后只改常量不改结构。
4. **差异留痕**：凡复刻了已知缺陷的地方，代码注释标注 `# 复刻原口径，待业务确认（见方案 §0.3 Qx）`。

### 9.5 AI 接入

- 保留：指标智能建议（`index-library/ai-suggestion.service.ts`）、飞书文档解析、知识库问答。
- 能力落点：FastStack `ai/rag`（向量检索）+ `ai/chat`（对话）。`ai/harness` 当前**完全未接线**（`routers.py:68` 只注册 Chat/Rag，包外零引用），一期不启用，避免两套 AI 栈并存。
- 安全：`rag/controller.py:40,51,59,70` 的 `tenant_id` 取自请求体，持查询权限者可跨租户读取，需改为服务端注入。

### 9.6 非功能设计

| 维度 | 措施 |
| --- | --- |
| 性能 | 业务表按 `(dept_id, period)` 建复合索引；避免 N+1（`base_crud` 预加载）；前端改路由级代码分割 |
| 稳定性 | 统一事务边界；状态流转加乐观锁；定时算分用 `ap_scheduler` + 分片 |
| 安全 | 全接口 `Security(AuthPermission([...]))`；移除测试身份头；关键表变更留痕（FastStack 只有请求级操作日志，需补行级变更历史） |
| 迁移 | Alembic 基线迁移必须先落地（§13.1 风险 R6） |

---

## 10. 核心页面 UI/UX 重构方案

### 10.1 设计立场

**沿用 FastStack 的布局与交互骨架，只移植妙搭的品牌色与信息层级，不复制其页面结构与控件样式。**

理由：FastStack 的 `useTable + FaTable + FaForm + FaDialog + FaSearchBar` 已完成"列表页标准化"，配置类页面（指标库、周期、部门、角色）可直接套用，约 70% 的页面无需新组件。而妙搭是 React + shadcn 体系，页面结构大量依赖 Radix 组合，逐页照搬会同时增加工作量与维护面。

### 10.2 主题令牌（移植品牌色）

| Token | 值 | 用途 |
| --- | --- | --- |
| `--primary` | `#2E5763` | 性能蓝，主按钮/链接/选中态 |
| `--accent` | `#DF603B` | 能量橙，强调与选中竖条 |
| `--success` | `#A7E0C6` | 成功态 |
| `--bg` | `#F3F3F3` | 页面背景 |
| `--card` | `#FCFCFC` | 卡片 |
| `--text` | `#212121` | 主文字 |
| `--text-secondary` | `#666666` | 次要文字 |
| `--border` | `#E5E5E5` | 边框 |

实现方式：令牌写进 `src/styles/` 的 CSS 变量层并覆盖 Element Plus `--el-color-primary` 等变量，**不逐页写死颜色**。需同时提供暗色模式的一套映射（FastStack 已有暗色机制）。

**信息密度调整**：表格行高 40px（现为 EP 默认），表头 `#F8F8F8`，每页条数默认由 10 提到 20（FastStack `useTable` 默认 10 对管理后台偏少）。字体：页面标题 20px/600，卡片标题 16px/500，正文 14px。

### 10.3 必须新建的 6 个能力（优先级排序）

| # | 能力 | 方案 | 估算 |
| --- | --- | --- | --- |
| 1 | **组织架构树选择器** | 把 view 私有的 `FaDeptTree` 上提为公共组件，与 `FaUserTableSelect` 组合成 `FaOrgUserSelect`（左树右人，支持 `deptId`/`userIds` 两种 v-model） | ~200 行 |
| 2 | **指标打分矩阵** | 新建 `FaScoreMatrix.vue`：ElTable + 动态列 + 单元格 `ElInputNumber` + 行/列合计。批量保存用**脏单元格集合**，不整表提交 | ~300 行 |
| 3 | **审批流可视化** | `FaApprovalSteps.vue`（ElSteps + 状态映射 + 审批人头像）+ `FaApprovalTimeline.vue`（ElTimeline + 意见气泡），后者可基于零引用的 `FaTimelineListCard` 升级 | ~270 行 |
| 4 | **层级表格**（战略→目标→指标） | **不改 `FaTable` 核心**。三层语义不同时用 `expand` 列 + 嵌套子表；同构时用 `tree-props` | 复用 |
| 5 | **看板钻取** | 新增薄 hook `useChartDrilldown`（在 `useChart` 上补 `chart.on('click')` 登记与下钻约定），不改 `useChart` 主体 | ~80 行 |
| 6 | **PDF 导出 / 打印** | 绩效确认单、评分表建议**后端渲染**（中文排版稳定），前端只补 `@media print` 样式与 `printArea` 工具 | 低 |

已覆盖无需新建：富文本 `FaWangEditor`、附件 `FaFileUpload`（多附件需把 `string` 扩为 `string[]`，约 30 行）。

### 10.4 关键页面改造要点

| 页面 | 改造要点 |
| --- | --- |
| 工作台 | 删掉登录统计、操作统计两块纯运营数据；4 张卡改为「待我评分 / 我的目标 / 团队完成率 / 考核进度」；数据源从 `monitor/dashboard` 换为 `perf/dashboard` |
| 合约目标制定 | 主体是**指标矩阵**，不是普通表单：行=指标，列=目标值/权重/赋分上限/单项得分/加权得分，需 `FaScoreMatrix` + 字段级权限控制单元格可编辑性 |
| 得分评审 | 左列表右详情：详情含指标明细表 + 四类调整（EMT/团队/AI/CEO）输入 + 实时重算最终分 |
| 绩效汇总 | 汇总表 + PBC 分档展示 + 排名；`recalculate`/`calibrate`/`archive` 三个动作需权限按钮 |
| 考核排期 | 时间轴/甘特视图，按 phase 分组，支持拖拽排序（对应 `reorder` 接口） |
| 合约详情 | 审批时间轴 + 目标明细 + 签约状态，一屏内完成"看进度 + 看内容" |

### 10.5 移动端

`frontend/app` 是 uni-app + wot-ui + alova 的**独立包**，27 个 vue / 约 9.7k 行，与 web 零耦合。

**结论：保留但冻结**。绩效自评与审批是移动端高频刚需，但一期不做；不引入 monorepo 共享层（EP 与 wot-ui 体系不同，统一收益低于成本）。前置项：品牌名 `FastStack`（`pages.config.ts:6`）需改；uni-app 3.4.38 与 web 3.5.34 的版本差需确认。

### 10.6 前端性能

`src/router/route-loader.ts:24` 用 `import.meta.glob(..., { eager: true })` 把**全部页面打进主包**，无路由级代码分割。业务页面扩到 40+ 后首屏体积会显著膨胀，应在页面数翻倍前改为非 eager + 异步组件解析。

另：`useTable` 不支持服务端排序/筛选，页面上的 `sortable: true` 只是 Element Plus 当前页本地排序。绩效场景按分数排序需走服务端，需确认 `useTable` 的参数透传是否够用。

---

## 11. 分阶段迁移计划

### 11.1 阶段划分与依赖

| 阶段 | 内容 | 依赖 | 出口标准 |
| --- | --- | --- | --- |
| **P0 配置核查与独立化** | 按 §5 改 C1-C4：compose 项目名/容器名/网络/库名/端口、git origin、11 处品牌标识。**不删任何模块、不改架构** | 无 | PerfFast 能独立启动，数据不再写入基座库；前端登录可用 |
| **P0.5 迁移基座** | Alembic 基线迁移；`perf/` 模块骨架（`__init__` 占位 + 路由注册点）；`biz_` 前缀约定；统一数据范围解析器接口 | P0 | 空库能 `upgrade head`；新增一个空模块不报错 |
| **P1 组织与权限** | `biz_dept_profile`、`biz_feishu_dept`、`biz_user_role_dept`、`biz_editor_auth`、`biz_field_permission`；数据范围解析器；组织/用户角色/字段权限/编辑授权 4 页 | P0.5 | §12.2 权限用例全过 |
| **P2 指标与战略** | `biz_strategy*` 四表；`biz_index_library` + M:N；`biz_index_change`；指标库/指标管理/变更审批/战略地图/看板/跟踪 6 页 | P1 | 161 条指标迁入，字典对齐 |
| **P3 审批引擎 + 合约** | `perf/approval` 四表；`biz_contract` + `biz_contract_target`（从 JSONB 重建）+ `biz_contract_approval`；合约 6 页 | P1、P2 | 4 级审批串行跑通，驳回/重提/签约可用 |
| **P4 考核评审** | `biz_self_eval`/`biz_score_review`/`biz_cross_review`/`biz_presentation_score`；打分矩阵 + 审批可视化组件；4 页 | P3 | 计算口径与旧系统逐值一致 |
| **P5 汇总与分析** | `biz_perf_summary` + `biz_period` + `biz_schedule`；汇总/排名/PBC 分档 | P4 | 30 行汇总重算与快照一致 |
| **P6 工作台 + 数据采集 + AI** | 新增绩效工作台（**不动**现有首页）；`biz_data_demand`；`ai/chat` 迁移与指标 AI 建议 | P2、P5 | AI 建议可用 |

> 与上一版的差别：删除了"删模块/清菜单"的 P0 内容（按 G2）；新增 P0.5 迁移基座（Alembic 基线是硬前置）；首页不再改造而是**新增绩效工作台**，避免破坏现有 `dashboard`。

### 11.2 关键路径与并行度

```
P0 ──> P0.5 ──> P1 ──> P2 ──┬──> P3 ──> P4 ──> P5 ──> P6
                            │
                            └──> P6（AI 建议部分可提前）
```

**硬依赖**：P1 的数据范围解析器是所有列表页前置；`perf/approval` 必须早于 P4，否则评审阶段流转写两遍。

### 11.3 主 Agent 统一约束的内容

Fan-out 之前由主 Agent 固定，子任务不得改动：

1. **模块边界**：`app/modules/perf/<功能>/` 五文件结构；路由只在 `routers.py` 的 `DOMAIN_CONTROLLERS` 注册
2. **接口契约**：路径前缀 `/perf/<域>`、权限标识三段式 `module_perf:<资源>:<操作>`、统一 `ResponseSchema`
3. **数据库模型**：表名 `biz_` 前缀、字段命名、FK、索引、`numeric` 精度
4. **权限契约**：数据范围解析器接口签名、字段权限裁剪入口
5. **前端约定**：`module_perf` 下页面与 API 目录、`defineOptions({name})` 与 `route_name` 对齐

### 11.4 每阶段必做的三件事

1. 功能测试（对照旧系统同一操作的结果）
2. 权限测试（8 角色 × 该阶段页面，逐格验证数据范围）
3. 回归测试（前一阶段用例全量重跑）

### 11.5 数据迁移的时点

全量 ETL 放在 **P5 末期执行一次**：数据量小（1192 行）、旧库已冻结写入、逐阶段导入会让 id 映射反复变动。P1-P4 用构造数据开发，P5 末期一次性切换并双跑校验。

---

## 12. 验收标准

### 12.1 功能验收

| # | 用例 | 判定 |
| --- | --- | --- |
| F1 | 部门负责人提交合约 → 总裁办初审 → EMT → COO → CEO 全通过 | 状态依次为 pending_review/pending_emt/pending_coo/pending_ceo/ceo_approved，每步写入审批流水 |
| F2 | 任一节点驳回后重新提交 | 状态回 pending_review，`submitCount` 递增，历史审批记录保留 |
| F3 | 甲乙双方分别签约 | `sign_status` 依次 unsigned → sign_initiated → party_b_signed → both_signed |
| F4 | 自评 → 初审通过 → 得分评审 → 述职 → 汇总 | 各阶段数据正确衔接，`score_reviews` 由初审创建 |
| F5 | 汇总重算 | `recalculate` 结果与迁移快照逐值一致（允许配置化差异需记录） |
| F6 | 指标变更审批 | 提交 → 审批 → 库中指标生效 |
| F7 | 数据采集填报 | 提供方可填报自己承接的需求，他人不可见 |

### 12.2 权限验收（重点）

| # | 用例 | 判定 |
| --- | --- | --- |
| A1 | 8 个角色分别登录，逐页访问 27 个页面 | 可见性与 `PAGE_PERMISSION_CONFIG` 完全一致 |
| A2 | 部门负责人查看合约列表 | 只见本部门，**按数据归属部门过滤，非创建人部门** |
| A3 | EMT 查看下属部门 | 只见 `contracts.emt_id` 关联的部门 |
| A4 | 编制人（editor） | 本部门 + 被授权部门（按 module） |
| A5 | 字段权限：hidden/read/edit 三级 | 服务端裁剪出参，**不能只靠前端隐藏** |
| A6 | 越权直连接口 | 返回 403，不泄露数据存在性 |
| A7 | 系统管理员 | 需显式切换身份才获超管权限 |

### 12.3 性能验收

| 项 | 标准 |
| --- | --- |
| 列表接口 P95 | < 300ms（单表 1 万行量级） |
| 汇总重算 | 30 部门 < 2s；300 部门 < 20s 或转异步任务 |
| 首屏 | 路由级代码分割后主包 < 1MB(gz) |
| 查询 | 无 N+1（用 SQL 计数断言）；`(dept_id, period)` 命中索引 |

### 12.4 数据一致性验收

| 项 | 标准 |
| --- | --- |
| 行数 | `sys_user`=45（排除测试账号）、`sys_dept`=32、`biz_contract_target`=12、`biz_perf_summary`=30 |
| 外键 | 28 张表补齐 FK，孤儿记录为 0 |
| 精度 | 得分全链路 `Decimal`，与旧系统差异 ≤ 0.01 |
| 幂等 | ETL 脚本重复执行结果不变 |
| 隔离 | 测试/演示数据不进入生产库 |

---

## 13. 技术风险与解决方案

### 13.1 风险清单

| # | 风险 | 等级 | 影响 | 方案 |
| --- | --- | --- | --- | --- |
| R1 | FastStack 数据权限按创建人部门过滤，与绩效按数据归属部门根本错配 | **P0** | 所有列表页越权或漏数据 | P1 重写解析器（§9.2），逐页验收 |
| R2 | 无审批引擎，考核与合约 4 级审批要自建 | **P0** | P3 阻塞 P4 | `perf/approval` 四表，P3 前置 |
| R3 | `contracts.targets_detail` 是活数据、`targets` 表断链 | **P0** | 照搬关系表会丢全部合约目标 | 从 JSONB 重建（§7.4） |
| R4 | `sys_role_depts` 永久为空、`data_scope` 取值域三处不一致 | P1 | 自定义数据权限从未生效 | 弃用该机制，走业务解析器 |
| R5 | 无乐观锁，多人并发打分/审批覆盖写 | P1 | 数据错误且不可追溯 | 加 `version` 列 + 幂等键 |
| R6 | **Alembic 迁移历史为空**（`versions/` 只有空 `__init__.py`）；dev 首启会自动 autogenerate，且含 `DROP` 的迁移会被删除并中止 | P1 | 无法改列名/删列；团队协作与生产升级不可控 | **动工第一件事：对空库生成并提交基线迁移** |
| R7 | 测试身份请求头可伪造角色 | P0（旧系统） | 越权 | 迁移后不实现该机制 |
| R8 | 周期硬编码 `IsIn(['26H1','26H2'])` | P1 | 跨年度需改代码 | `biz_period` 表驱动 |
| R9 | 加权分分母写死 100 | P1 | 权重合计≠100 时分数失真 | 归一化 + 权重校验 |
| R10 | 仓库嵌套 42MB `perf-fast/` + git remote 指向基座 | ~~P1~~ **已解决** | 提交推错仓库、真相源混乱 | §5.1 已修复：嵌套目录删除、Git 重建为无远程独立仓库 |
| R16 | **pgvector 引导缺陷**：`VECTOR_STORE_ENABLE=False` 时跳过建扩展但仍 `create_all` 向量表，全新库无法启动 | ~~P1~~ **已解决** | 任何新环境初始化失败 | `is_active_table` 在 `create_all` 与 autogenerate 两侧排除未启用扩展表；新环境无需手工建扩展 |
| R11 | `feishu_departments`(280) 与 `org_departments`(32) 仅 23 条名称匹配 | P2 | 组织树挂错父节点 | 两表并存 + 人工补 9 条 |
| R12 | `index_library.depts` 6 条截断为"等N个部门" | P2 | 指标适用部门无法 100% 还原 | 保留原文标记待人工确认 |
| R13 | RAG `tenant_id` 取自请求体 | P1 | 跨租户读取 | 服务端注入 |
| R14 | 前端全量 eager 打包 | P3（观察） | 首屏随页面数线性增长 | 一期不改；页面超 40 个再评估（§4.2） |
| R15 | `crypto_util.py` HKDF info 改动导致历史密文不可解 | P3 | 数据兼容 | 有存量密文则保留旧 info |

### 13.2 需要立即处置的三件事

1. **R6 基线迁移**：`app/alembic/versions/` 为空意味着整个项目没有迁移历史。实测启动日志已确认："空库：已按模型创建全表结构（仓库暂无迁移历史，跳过 stamp）"。在写下第一张绩效表之前，必须先对一个空库生成基线 revision 并提交，否则后续每次 schema 变更都依赖开发者本机 dev 自动生成。
2. ~~R10 仓库卫生~~ **已完成**：嵌套目录已删除、Git 已重建为无远程独立仓库、配置已隔离（§5）。
3. **R7/R13 安全**：测试身份头机制不迁移；RAG 租户来源改服务端。

### 13.3 文档与源码不一致（原文记录）

| 文档表述 | 实际 | 出处 |
| --- | --- | --- |
| 「数据库 27 张表」 | 29 张 | `docs/project-handover.md:62` vs `manifest.json` |
| 「AGENTS.md 描述 18 个路由、14 张表、大量骨架占位」 | 30 路由、29 表 | `docs/project-handover.md:397-406` |
| 「每组至少保证有 1 个 A 和 1 个 C（当组内人数 >= 4 时）」 | `Math.max(1, …)` 使小样本组恒无 C | `pbc-grade.ts:23` vs `:37-39` |
| `contracts` 周期 CHECK 允许 `26H1~27H2` | DTO 校验只允许 `26H1/26H2` | 导出 `constraints.json` vs `contracts.dto.ts:58` |
| `sys_role_depts`「仅 data_scope=5 使用」 | 硬编码传空数组，从未生效 | `role/service.py:165` |
| 交接文档称「29 条路由」 | `app.tsx` 30 条（含 `pending-index-library` 未列入表格） | `docs/project-handover.md:244` vs `app.tsx:44` |

### 13.4 本方案的独立复核记录

以下 P0/关键结论已由本方案作者独立验证，非仅采信子审计报告：
`contracts`↔`targets` 断链、`permission.py` 创建人部门过滤、`sys_role_depts` 空数组、Alembic `versions/` 为空、`sys_menu.json` 162 节点统计、`route-loader.ts` eager 打包、`aily-assistant` 硬编码凭证、合约状态机全链路。

初始化修复部分（§5）的执行证据：备份 104MB 且嵌套目录 1153 个文件数比对一致；覆盖后 `diff -rq` 无差异；重建仓库 `remote` 数为 0；后端启动日志出现 `pgvector 扩展就绪（版本 0.8.7）` 与 `Application startup complete`；健康检查 `db_status=1`/`redis_status=1`；前端 `<title>PerfFast</title>`；四个项目的容器在 5433/5434/5435/5436 与 6380/6381/6382 上互不重叠。

---

## 14. 待确认问题

| # | 问题 | 提出方 | 影响 |
| --- | --- | --- | --- |
| Q1 | 考核周期统一为 `YYYY-H1/H2` 还是保留 `26H1` | 数据库审计 | 全系统周期字段 |
| Q2 | 述职三维度是否等权（当前 1/3 系代码自认"简化"） | 服务端审计 | 最终排名 |
| Q3 | PBC 小样本组的 C 档规则 | 服务端审计 | 分档结果 |
| Q4 | 是否多租户 | 架构 | 数据模型 |
| Q5 | 飞书集成保留范围 | 架构 | 对接工作量 |
| Q6 | `perf_summary` 计算链（`comprehensive→leveling→accelerated→coo_capped→final`）为**反推**，需业务确认 | 数据库审计 | 汇总重算正确性 |
| Q7 | `strategy_level2.dept_name` 33 条不匹配部门，如何归属 | 数据库审计 | 战略与组织关联 |
| Q8 | `index_library.depts` 6 条"等N个部门"是否需要人工补全 | 数据库审计 | 指标适用范围 |
| Q9 | 移动端是否一期上线 | 产品 | 范围与工期 |


## 15. 统一系统管理与周期人员映射

- 原生系统管理负责账号、系统角色和基础部门。绩效身份仍通过业务授权接口维护。两类授权独立保存，冻结账号保留关系，重新启用须重新登录。
- 菜单同步匹配现有路由与权限，保留数字 ID 和旧路由。仅在当前账号已有等价入口时隐藏重复项。高风险运维菜单默认停用。
- 周期人员映射保存原始八字段和经确认的周期责任授权。部门负责人、分管 EMT、签约甲方及人力 BP 分属独立角色。工号与已核验飞书身份存于现有账号，源表姓名本身不能作为授权凭证。
- 差异确认只同步所选周期中由映射表管理的记录。手工授权、账号登录名、现有菜单和审批权限、历史合约责任人继续使用各自的数据源。
