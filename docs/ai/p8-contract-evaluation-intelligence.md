# P8 经营合约智能评价与审核（智评）

> 分支：`feature`；开始基线 `4916c10`（P7 已完成）。
> 本阶段只做辅助：**不自动保存自评、不自动修改评分、不提交/审批/复核/会签、不改变现有评分口径**。
> 未提交、未推送、未部署；未新增数据库迁移。

## 0. 结论

| 子项 | 结果 |
| --- | --- |
| P8.0 审计与遗留风险 | 修复迁移零漂移守卫、评分结果混合时区、初审流程校验顺序与驳回重提；记录真实库评价数据为空 |
| P8.1 数据证据 | 复用 `data-collection-evidence/v1`，新增 P8 只读派生视图：稳定 ID/名称/正文三级匹配、周期/部门/状态冲突、12 条质量规则 |
| P8.2 智能自评 | 确定性事实草稿（目标/实际/达成率/差异/证据/缺失），逐项采纳与撤销只改前端本地表单；批量复用 TaskStore |
| P8.3 智能初审 | `contract-evaluation-review/v1` 19 条规则 + 评分复算 + 差异分析 + 版本绑定简报；只复用现有计算链 |
| P8.4 智评 Agent | 新增 6 个只读工具与 `evaluation-governance` Skill；Agent 共 8 工具，跨域由 Supervisor 委派 |
| 前端 | 自评页 AI 面板、初审页 RulePack 审查、校准页审核简报；深浅主题截图与 E2E |
| 性能 | SQLite 临时库 50 项指标：上下文 P95 **37.8ms**、证据 **35.7ms**、审查 **38.1ms**、差异 **44.1ms**、简报 **46.9ms**；简报 SQL 固定 **20 条** |
| 测试 | P8 专项 **59 passed**；P8+评价/迁移 **102 passed**；扩展 AI 回归 **224 passed**；真实 PG 只读 AI 回归 **15 passed**；前端 **110 passed（25 文件）**；E2E P8 **2 passed**（P7+P8 共 4） |

## 1. P8.0 现状审计与差距矩阵

审计对象：`review/`（自评、初审、得分评审、述职、汇总）、`demand/`（数据合集证据）、`contract/`、
`contract_ai/`、`ai_tools/`、`ai/harness/`、`ai/skills/`、前端 `views/module_perf/review/`、
`sql/sys_menu.json`、P5.1/P6/P7 文档。

### 1.1 能力矩阵

| 能力 | 基线状态 | 本阶段处理 |
| --- | --- | --- |
| 经营合约自评/初审/得分评审/述职 | 已实现：自评草稿、提交、运营初审、EMT/COO 校准、驳回重提 | **复用**，未改评分公式与审批按钮 |
| 评价角色与数据范围 | `resolve_scope_dept_ids`、自评写角色、评审部门范围、字段权限 | **复用**；P8 全部经 `ReviewService` 读取 |
| 评分计算链 | `calculate_normalized_total` / `calculate_no_team_total` / `quantize` / `trimmed_average` / `score_to_grade` | **直接调用**，不另写评分算法 |
| `data-collection-evidence/v1` | 数据需求、支撑指标、状态、附件、链接、来源 | **复用并派生**，不改 P7 契约字段；P8 增加匹配与质量视图 |
| `contract-evaluation/v1` | 自评/初审/校准/述职统一只读契约 | **唯一评价事实入口**，P8 不直接读评价表 |
| 自评行证据 | 按指标 UUID/名称挂证据、字段裁剪 | **复用**；P8 增加匹配状态与来源定位 |
| 红黑榜/底限型指标 | 仅枚举属性（`INDEX_ATTRIBUTES`）与人工加减分字段 | **不计算**，RulePack 输出 `unassessed` 与业务确认清单 |
| 智能初审/差异/简报 | 无 | 新增 RulePack、评分复算、差异与版本缓存简报 |
| 智评 Agent | 仅 `perf_query_reviews` / `perf_query_summary` | 新增 6 个只读工具 + 1 个 Skill |
| 批量任务 | P6/P7 已有 TaskStore/worker | **复用**；新增 `evaluation_self_batch` / `evaluation_ai_brief` |
| 前端 | 评价页无 AI | 自评/初审/校准三页接入，面板默认收起 |

### 1.2 真实库与遗留风险

| 检查项 | 结论 | 处理 |
| --- | --- | --- |
| 开发库评价数据 | `biz_self_eval`、`biz_score_review` 均为 **0 行** | 无法采集真实评价数据规模；改用隔离 SQLite 50 项 + 真实 PG 只读回归 |
| 迁移零漂移守卫 | `biz_contract_tracking.plan_content/actual_progress` 的 SQLite 空串默认值反射与 metadata 不一致 | 模型改为 `server_default=text("''")`；`test_migrations` **2 passed** |
| Alembic 链 | 唯一 head `20261208_revoke_editor_review` | P8 **不新增表/迁移**，复用 P7 `biz_contract_ai_report` |
| `evaluation_result` 时间 | SQLite/MySQL 可能返回 naive，业务写入 aware，`max()` 混用报错 | 新增 `_latest_time` 归一后取最大 |
| 初审流程校验顺序 | 原实现先推进流程再校验评分，校验失败会留下无打分在途实例 | 改为**先校验后推进** |
| 驳回重提 | `submit_self_eval` 每次都 `start` 新实例，撞唯一约束 | 改为 `ensure_review_instance`：在途复用、驳回开新一轮、首次新建 |
| P6/P7 异步任务 | P7 文档解析/简报 worker 仍未在开发库端到端跑通 | P8 执行器有单测；真实 worker 端到端列入未验证 |
| P7 文档解析超时 | `asyncio.to_thread` 超时只释放调用方，Python 线程不可强杀 | 记录为资源风险；worker 并发 3 有界，同步解析无独立信号量 |
| 既有 skipped | 真实 PG 用例按环境变量跳过；PDF 依赖未安装时跳过缺失分支 | 测试表已列明；不虚构端到端 |

## 2. P8.1 数据证据与质量校验

### 2.1 匹配优先级与输出

P8 不复制数据合集 SQL：自评行证据由 `ReviewService.list_self_eval` 调用
`DataDemandService.evidence(period_code, dept_id)` 后按字段权限裁剪，再挂到指标行。
P8 只在该结果上做派生匹配：

1. **稳定指标 UUID**：`supporting_indexes[].index_uuid == 自评行.index_library_uuid`；
2. **名称快照**：`supporting_indexes[].index_name == 自评行.index_name`；
3. **需求正文命中**：`index_name in demand_content`，仅 `pending` 候选，不自动成为正式证据；
4. 同时校验周期（`period_id`/`period_code`）、部门（应用部门/承接部门/关系）、状态（`completed` 且未逾期）。

输出 `confirmed / pending / conflict / none`，并带 `match_method`（`stable_id` / `name_snapshot` /
`content_overlap` / `none`）、`match_basis`、`locator=biz_data_demand#id`、`data_version`（提交时间）。

```mermaid
flowchart LR
  M[评价指标行] --> U{指标 UUID 命中?}
  U -- 是 --> P{周期/部门/状态}
  U -- 否 --> N{名称快照命中?}
  N -- 是 --> P
  N -- 否 --> C{需求正文命中?}
  C -- 是 --> PEND[待人工确认候选]
  C -- 否 --> NONE[无匹配证据]
  P -- 全部满足 --> CONF[已确认]
  P -- 状态未完成 --> PEND
  P -- 周期/部门不一致 --> CONF2[冲突]
  CONF --> Q[确定性质量规则]
  PEND --> Q
  CONF2 --> Q
  NONE --> Q
  Q --> H[人工核对/补充]
```

### 2.2 确定性质量规则（12 条）

| 编码 | 结果 | 依据 |
| --- | --- | --- |
| `data-actual-missing` | WARN | 实际完成值为空；不以 0 代替 |
| `data-evidence-missing` | WARN | 无匹配证据 |
| `data-evidence-conflict` | FAIL（非阻断） | 周期/部门与评价不一致 |
| `data-evidence-pending` | WARN | 状态未完成/逾期/仅正文候选 |
| `data-evidence-duplicate` | WARN | 同一需求重复挂接 |
| `data-unit-conflict` | WARN | 目标/实际单位不一致 |
| `data-unit-missing` | WARN | 目标有单位、实际未标单位 |
| `data-source-untraceable` | WARN | 无来源/附件/链接/填报说明 |
| `data-index-version` | WARN | 证据指标名称与当前评价名称不一致 |
| `data-period-conflict` | FAIL（非阻断） | 证据周期与评价周期不一致 |
| `data-scope-unassessed` | UNASSESSED | 契约未提供结构化统计口径 |
| `data-range-unassessed` | UNASSESSED | 无经业务确认的异常值阈值 |

**边界**：未取得业务阈值不自动判异常；语义/正文命中只产候选；异常值不自动修正。

## 3. P8.2 智能自评与批量辅助

### 3.1 上下文

`POST /perf/evaluation/ai/context` 返回：

- 作用域：周期/部门/合约版本/自评状态/得分评审阶段/可编辑与可提交（服务端解析）；
- 指标行：目标、实际、权重、赋分上限、自评档位、初审/评审分、证据数、已确认证据数、数据版本；
- 数值解析：目标/实际原文、单值、单位、是否可解析、原因；
- 摘要：指标数、权重合计、自评/初审/最终分、缺实际值/缺说明/证据覆盖；
- 明确缺失：红黑榜属性、无证据、无合约、契约版本不一致。

### 3.2 确定性草稿

`POST /perf/evaluation/ai/self-draft`（批量 `/self-draft/batch`）逐项生成：

- 实际完成值、目标值、达成率（实际/目标×100，仅单一数值且单位一致）、差值；
- 证据引用（demand_id）与证据状态；
- 建议说明模板：只陈述真实事实，明确“未包含未经证实的原因分析”；
- 缺失项：实际值/目标值/证据；
- 未达成时只给“待核查”计划提示，不编造原因。

LLM 仅在 `semantic=true` 时对文字做一次润色，输入仍是上述确定性事实；失败保留确定性草稿并提示。
默认 `false`，工具内恒为 `false`，无隐藏 Token。

### 3.3 采纳与撤销

```mermaid
flowchart LR
  A[AI 面板] --> B[确定性草稿/可选润色]
  B --> C{用户逐项确认}
  C -- 否 --> B
  C -- 是 --> D[父页面保存字段快照]
  D --> E[写入本地表单草稿]
  E --> F[用户继续编辑]
  F --> G[原保存/提交接口]
  F --> H[撤销采纳: 恢复快照]
  G --> I[服务端字段权限+业务校验]
  H --> E
```

- 后端**没有采纳接口**，只返回建议；采纳/撤销在前端 `evaluation-ai.ts` 完成；
- 只覆盖 `completion_description` / `next_quarter_plan`；实际值、档位、评分不改；
- 用户已有内容不自动覆盖，必须点击“采纳说明/采纳计划”；撤销恢复到采纳前快照；
- 批量任务只生成建议，仍不写正式评价；超过 50 项或显式 `async=true` 走 TaskStore，worker 并发沿用 `AI_AGENT_WORKER_CONCURRENCY=3`。

## 4. P8.3 智能初审、核算与差异

### 4.1 评分口径锁定

P8 不新增评分算法，全部调用 `review/service.py` 现有函数：

| 口径 | 现有实现 | P8 使用 |
| --- | --- | --- |
| 指标加权 | `calculate_normalized_total`：`Σ(score×weight)/Σweight` | 复算初审/最终分 |
| 不含团队指标 | `calculate_no_team_total`：剔除团队类后同比还原 | 结果契约展示 |
| 最终分 | `total_score + EMT/团队/AI/CEO 调整` | 差异核对 |
| 精度 | `quantize` 0.01 / 系数 0.0001，`ROUND_HALF_UP` | 一致 |
| 自评档位 | `progress_grade_score` 7 档 | 只展示，不改 |
| 述职去极值 | `trimmed_average` | 未改 |

人工核算样本（测试）：

- 初审：`(80×40 + 90×30 + 100×30) / 100 = 89.00`；
- 自评：`(100×40 + 65×30 + 100×30) / 100 = 89.50`；
- 复算：`calculate_normalized_total` 与存储值一致；差异 0.50 只展示，不改分。

**边界**：现有系统没有“目标值/实际值→自动算分”的公式，自评是人工档位、初审是人工单项分；
P8 没有为正向/逆向/零目标/负值等场景新造评分规则，只对已有手工样本做 Decimal 复算与边界测试。

### 4.2 RulePack `contract-evaluation-review/v1`（19 条）

| 规则 | 结果 | 阻断 | 依据 |
| --- | --- | --- | --- |
| `eval-present` | PASS/FAIL | 否 | 评价结果可读取 |
| `eval-items` | PASS/FAIL | 否 | 至少 1 项指标 |
| `eval-self-status` | PASS/WARN | 否 | 自评已提交/通过 |
| `eval-completion` | PASS/FAIL | **是** | 完成情况说明非空（现有提交校验） |
| `eval-actual` | PASS/WARN | 否 | 实际完成值完整 |
| `eval-weight-total` | PASS/WARN | 否 | 权重合计 100 |
| `eval-weight-range` | PASS/WARN | 否 | 权重 0–100 |
| `eval-initial-score` | PASS/FAIL/UNASSESSED | **是** | 全部指标有初审分（现有初审校验） |
| `eval-cap` | PASS/FAIL/UNASSESSED | **是** | 最终单项分不超赋分上限（现有初审校验） |
| `eval-score-range` | PASS/FAIL/UNASSESSED | 否 | 评分 0–150 |
| `eval-adjust-reason` | PASS/FAIL | **是** | 逐项校正非 0 必须有原因（现有得分校正校验） |
| `eval-score-reconcile` | PASS/FAIL/UNASSESSED | 否 | 复算值与存储值一致 |
| `eval-evidence` | PASS/WARN | 否 | 每项有数据证据 |
| `eval-evidence-quality` | PASS/WARN/FAIL | 否 | 汇总数据质量规则 |
| `eval-special-attribute` | PASS/UNASSESSED | 否 | 红黑榜/底限型指标无正式算法 |
| `eval-index-state` | PASS/WARN | 否 | 指标库存在且启用 |
| `eval-unit` | PASS/WARN | 否 | 目标/实际单位一致 |
| `eval-description-value` | PASS/WARN | 否 | 说明中的单一百分比不冲突 |
| `eval-score-diff` | PASS（信息） | 否 | 自评与初审加权差异 |

- 每条含编号、版本、场景、对象、状态、事实、位置、建议；
- **只有现有提交/初审/校正会拒绝的条件才 `blocking=true`**；AI 不能凭规则结果自动审批；
- 语义审查默认关闭；开启时只输出建议，不修改规则结果。

### 4.3 差异分析与审核简报

`POST /perf/evaluation/ai/diff`：

- 每项：自评分、初审分、逐项校正、最终分、自评→初审、初审→最终、公式、调整依据、证据引用；
- 汇总：自评/初审/最终加权、系统复算值、四类调整、人工 vs 系统差异；
- 历史：同部门更早周期（最多尝试 3 个）按指标名称对比新增/移除/变更，无历史时明确原因；
- 所有数值由现有计算链/Decimal 完成，LLM 不参与。

`POST /perf/evaluation/ai/brief`：

| 区块 | 内容 |
| --- | --- |
| 基本信息 | 部门、周期、自评/得分评审状态、合约版本、更新时间 |
| 结构/得分 | 指标数、类型分布、权重合计、自评/初审/最终分 |
| 证据 | 已确认/待确认/冲突/无证据 |
| 差异 | 自评→初审→最终、人工 vs 系统、历史对比 |
| 规则 | RulePack 版本、汇总、阻断、提示 |
| 风险/重点核查 | 非 PASS 规则、证据缺口、评分差异、特殊属性 |
| AI 风险分析 | 可选，默认关闭；只组织语言 |

- 缓存复用 P7 `biz_contract_ai_report`（kind=`eval_review`/`eval_brief`），内容哈希覆盖
  评价结果、自评行、证据、指标属性、有效身份、字段权限等级、RulePack 版本；同哈希复用，任一变化失效；
- 评价未关联合约时不写缓存，并提示；
- 异步仅当 `async=true` + `semantic=true` + AI/worker/Postgres 可用；确定性简报同步返回。

## 5. P8.4 智评 Agent 集成

```mermaid
flowchart TB
  U[用户] --> S[智汇 Supervisor]
  S --> E[智评 Agent]
  E -->|指标口径/版本| I[智标]
  E -->|目标/权重/合约版本| C[智约]
  E -->|数据来源/质量| D[智数]
  E --> T1[perf_evaluation_context]
  E --> T2[perf_evaluation_evidence]
  E --> T3[perf_evaluation_self_draft]
  E --> T4[perf_evaluation_review]
  E --> T5[perf_evaluation_diff]
  E --> T6[perf_evaluation_brief]
  T1/T2/T3/T4/T5/T6 --> SV[EvaluationAiService]
  SV --> RS[ReviewService\ncontract-evaluation/v1]
  SV --> DS[DataDemandService\ndata-collection-evidence/v1]
  SV --> IDX[IndexLibrary\n属性/状态]
  SV --> ART[Evidence / Artifact / SSE]
  S -. 独立 RunContext / 权限交集 / 共享预算 / Checkpoint / Trace .- E
```

### 5.1 工具与 Artifact

| 工具 | 输入 | 输出 | 权限 | 副作用 | Artifact |
| --- | --- | --- | --- | --- | --- |
| `perf_evaluation_context` | 周期/部门 | 上下文+指标+摘要 | `module_perf:review:query` | 只读 | table |
| `perf_evaluation_evidence` | 周期/部门 | 匹配+质量 | 同上 | 只读 | table+checklist |
| `perf_evaluation_self_draft` | 周期/部门/指标 | 确定性草稿 | 同上 | 只读 | table |
| `perf_evaluation_review` | 周期/部门 | RulePack | 同上 | 只读（不写缓存） | checklist+table |
| `perf_evaluation_diff` | 周期/部门 | 评分差异 | 同上 | 只读 | table |
| `perf_evaluation_brief` | 周期/部门 | 审核简报 | 同上 | 只读（不写缓存） | brief |
| `perf_query_reviews` / `perf_query_summary` | 原参数 | 原结果 | 同上 | 只读 | 原有 |

- 智评 Agent：8 个工具，2 个 Skill（`performance-review` v1.0.0、`evaluation-governance` v1.0.0）；
- `evaluation-governance` 只声明 P8 新工具，不授予权限；
- 工具内零模型调用；语义审查/润色只在页面接口显式开关；
- 事实经统一提取器进入 Evidence，Artifact 由服务端确定性构建；
- 跨域问题由 Supervisor 委派，不复制智标/智约/智数逻辑；简单任务走确定性快速路径。

## 6. 前端接入

| 页面 | 能力 | 交互 |
| --- | --- | --- |
| 完成情况录入（自评） | 「AI 自评助手」抽屉 | 批量/单项生成、证据匹配、采纳说明/计划、撤销；保存/提交仍走原按钮 |
| 经营合约初审 | 「评价规则审查」 | PASS/WARN/FAIL、阻断、事实/建议、语义建议；不提供审批动作 |
| 经营合约校准 | 「AI 审核简报」 | 按需生成、刷新、得分/证据/差异/重点核查；不改评分按钮 |
| 全局助手 | 智评 Agent | 自然语言调用上下文/证据/草稿/审查/差异/简报 |

- 复用 `ElDrawer`、`ElDialog`、`ElTable`、`FaDialog`、主题变量；面板默认收起；
- AI 值与正式值分开展示：建议区标注“来源/证据状态/未评估”，正式表格不变；
- 采纳只写本地 `completion_description`/`next_quarter_plan`，可撤销；不自动保存/提交；
- 权限以服务端为准；前端 `v-hasPerm` 只做可用性提示；
- i18n 中英同步新增 `module_perf.evaluationAi.*`；
- 截图：`docs/ai/screenshots/p8/01-self-eval-adopted.png`、`02-self-eval-dark.png`、
  `03-initial-review-dark.png`。

## 7. 性能

开发库无评价数据，无法采集真实 PG 数据规模。本阶段用**隔离 SQLite 临时库、50 项指标**执行真实服务代码，
每项 8 次（含 2 次预热），`tests/test_evaluation_ai_performance.py`：

| 操作 | P50 | P95 | SQL 次数 |
| --- | --- | --- | --- |
| 上下文 | 36.5ms | **37.8ms** | 固定 |
| 证据匹配+质量 | 34.7ms | **35.7ms** | 固定 |
| RulePack 审查 | 36.8ms | **38.1ms** | 固定 |
| 评分差异 | 41.8ms | **44.1ms** | 固定 |
| 审核简报 | 45.7ms | **46.9ms** | **20 条**（50 项仍固定，无 N+1） |

均 ≤300ms；零模型调用。SSE 首事件沿用 P5.2 基线（7–10ms），P8 未改运行时。
真实 PostgreSQL 评价数据性能、真实模型时延与 Token 未验证（见 §10）。

## 8. 评分口径与规则版本

- RulePack 版本：`contract-evaluation-review/v1`；
- 数据质量版本同 RulePack；
- 评分公式版本：沿用 `review/service.py` 现有实现，无独立新版本号；任何评分口径变化必须走原业务变更；
- 评级/档位/去极值/舍入未改；
- 复算与存储不一致时 `eval-score-reconcile=FAIL`（非阻断），要求人工核对；
- 缓存绑定：`content_hash = sha256(评价结果+自评行+证据+指标属性+有效身份+字段权限+规则版本)`。

## 9. 红黑榜/底限型指标待业务确认

当前系统只有：

- 指标库 `attribute` 枚举：`底限型指标` / `权重指标` / `红黑榜`；
- 自评/汇总中的人工加减分与说明字段。

**没有**一票否决、扣分、排名或榜单算法。本阶段：

- 不实现、不猜测、不让 LLM 生成正式评分/排名/否决；
- RulePack 对存在特殊属性的指标输出 `eval-special-attribute=UNASSESSED`，列明缺口；
- 保留现有人工填写与审批机制。

需业务确认：判定条件、阈值、扣分/加分方式、是否一票否决、适用范围、排名口径、数据来源与责任人。

## 10. 测试结果

| 项 | 结果 |
| --- | --- |
| P8 专项（证据/规则/草稿/服务/任务/工具/流程/性能） | **59 passed** |
| P8 + 评价口径 + 迁移守卫 | **102 passed** |
| 扩展 AI 回归（Harness/多智能体/P6/P7/评价/P8） | **224 passed** |
| 真实 PostgreSQL 只读 AI 回归（P5.5/P6/P7） | **15 passed** |
| P8 真实 PG 合成事务测试 | **未执行**：需显式授权 `AI_INTEGRATION_PG_WRITE=1`（会写入合成评价数据，事务回滚） |
| 前端 Vitest | **110 passed（25 文件）** |
| 前端 TS / ESLint / Prettier / Stylelint | P8 文件全部通过；全量 `ts:check` 通过 |
| Playwright P8 | **2 passed**（自评采纳/撤销+深色、初审规则审查+深色） |
| Playwright P7+P8 | **4 passed** |

覆盖：证据稳定 ID/名称/正文候选、周期/部门冲突、单位/来源/重复/未评估；草稿缺失不编造、零目标/单位不一致；
规则阻断边界（说明缺失/初审分缺失/超上限/校正无原因）、评分复算、特殊属性未评估；缓存命中/失效/身份隔离；
批量任务映射/权限拒绝/入队；工具只读/Agent 归属/Artifact；前端采纳/撤销；深浅主题页面交互。

**未验证**：真实 PG 评价数据与性能、真实模型语义审查/润色、P8 异步 worker 端到端、P7 文档解析线程超时后的资源释放。

## 11. 文件清单

**后端新增**

- `app/modules/perf/evaluation_ai/{__init__,schema,evidence,rules,draft,service,task,controller}.py`
- `app/modules/perf/ai_tools/evaluation.py`
- `app/modules/ai/skills/evaluation-governance/SKILL.md`
- 测试：`tests/test_evaluation_ai_{evidence,rules,draft,service,task,flow,performance}.py`、
  `tests/test_ai_evaluation_tools.py`、`tests/test_ai_p8_integration.py`、`tests/review_workflow_support.py`

**后端修改**

- `app/config/setting.py`（评价 AI 批量/超时配置）
- `app/api/v1/routers.py`（注册 `EvaluationAiRouter`）
- `app/__init__.py`（登记评价任务执行器）
- `app/modules/perf/ai_tools/{tools,agents}.py`（注册工具与智评能力）
- `app/modules/perf/review/service.py`（混合时区、初审校验顺序、驳回重提）
- `app/modules/perf/review/workflow.py`（驳回后同一实例开新一轮）
- `app/modules/perf/contract/model.py`（SQLite 空串默认值对齐，无迁移）
- 评价测试夹具：`test_review_self_eval_p72.py`、`test_review_p73_p75.py`、`test_review_stable_id.py`

**数据库**

- **无新增表/迁移**；复用 `biz_contract_ai_report`（kind=`eval_review`/`eval_brief`）。
- 迁移 head 仍为 `20261208_revoke_editor_review`。

**前端新增**

- `src/api/module_perf/evaluation-ai.ts`
- `src/views/module_perf/review/evaluation-ai.ts`
- `src/views/module_perf/review/components/{evaluation-ai-panel,evaluation-review-dialog,evaluation-brief}.vue`
- `src/views/module_perf/review/__tests__/evaluation-ai.spec.ts`
- `playwright/evaluation-ai.spec.ts`

**前端修改**

- `views/module_perf/review/{self,initial,score}/index.vue`
- `locales/langs/{zh,en}.json`

## 12. 已知风险与未完成

| 风险/未完成 | 影响 | 处理 |
| --- | --- | --- |
| 真实库无评价数据 | 无法采集真实 PG 性能与页面真实数据验收 | 隔离 SQLite 50 项性能 + 真实 PG 只读 AI 回归；真实评价数据需业务库授权后补测 |
| 真实 PG 合成事务测试未执行 | 数据证据/评分复算在 PG 方言的差异未覆盖 | 测试已写好并显式门禁；授权后执行 |
| 真实模型未验收 | 语义审查/润色质量、时延、Token 未知 | 默认关闭；关闭路径与失败降级已测；需模型与数据联合授权 |
| 异步 worker 未端到端 | 批量/简报真实排队/取消/重试未跑通 | 执行器/映射/权限有单测；与 P7 同一限制 |
| 文档解析线程超时 | 超时后底层线程可能继续运行 | 记录；worker 并发有界；同步解析无独立信号量 |
| 红黑榜/底限型指标 | 无正式计算规则 | 不计算、不排名、不否决；输出待确认清单 |
| 统计口径/异常值 | 证据契约无结构化字段 | 一律 `unassessed`，不按 PASS/异常处理 |
| 历史对比按名称 | 指标改名视为新增/移除 | 文案标注；稳定 ID 对齐待后续 |
| 前端 E2E 使用固定 AI 响应 | 只验证交互，不验证真实模型内容 | 页面外壳与登录态走真实环境；模型链路另行验收 |
| 数据合集页未单独嵌入质量面板 | 数据匹配/质量入口在自评证据抽屉与智评工具 | 页面能力已覆盖核心场景；独立面板待页面确认后再加 |
| 全局助手 P8 工具未跑真实模型 | 工具注册与只读声明已测 | 真实对话端到端待模型授权 |
| `test_workflow_runtime::test_duplicate_identity_skips_approval_node` | 运行时通用用例仍失败（未涉及 P8 文件） | 记录；不阻塞 P8，待运行时负责人处理 |

**业务验收条件**：确认红黑榜/底限型指标规则；确认数据证据统计口径/单位/异常值阈值；确认 RulePack
`blocking` 是否与审批硬门禁一致；确认 AI 自评/审核意见的使用边界与留痕要求；授权真实评价数据与模型联合验收。
