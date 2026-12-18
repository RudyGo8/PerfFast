# P9 智析与智数：绩效分析与数据智能

> 分支：`feature`；基线 `03636f6`（P8 已完成）。
> 本阶段只做只读分析与辅助建议：**不修改正式绩效评分、不创建/修改数据需求、不执行审批、不执行任意 SQL**。
> 未提交、未推送、未合并 main、未部署；未新增数据库表/迁移。

## 0. 结论

| 子项                           | 结果                                                                                                         |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------ |
| P9.0 审计                      | 复用汇总/评价/需求/数据质量既有服务；确认开发库评价数据仍为空、红黑榜无正式算法                              |
| P9.1 智析                      | 统一分析上下文 + 概览/趋势/贡献/风险 RulePack `performance-analysis/v1` + 8 段式报告                         |
| P9.2 智数                      | 需求草稿建议、六维质量诊断、证据覆盖、自然语言受控查询、统计口径问答                                         |
| P9.3 多智能体                  | 智析 6 工具 / 智数 10 工具，新增 `performance-analysis`、`data-governance` Skill，统一 Supervisor 调度       |
| P9.4 前端                      | 工作台、绩效汇总、季度监控、战略管理、数据需求、数据质量接入统一 AI 抽屉；报告可导出 Markdown                |
| 性能（SQLite 40 部门/80 指标） | 概览 P95 43.8ms、趋势 27.0ms、贡献 23.4ms、风险 99.6ms、覆盖 33.3ms、质量 54.9ms、报告 104.4ms（未命中缓存） |
| 测试                           | P9 专项 33、相关后端 89（3 skipped）、AI 全量 203（30 skipped）、前端 Vitest 113（26 文件）                  |

## 1. P9.0 现状审计与差距矩阵

审计对象：`perf/dashboard`、`performance`、`review`、`demand`、`data_center`、`strategy`、
`ai_tools`、`evaluation_ai`、`ai/harness`、`ai/skills`，前端工作台/绩效汇总/季度监控/数据需求/数据中心，
以及 P5.1—P8 文档。

### 1.1 能力矩阵

| 能力               | 基线状态                                                         | P9 处理                                                |
| ------------------ | ---------------------------------------------------------------- | ------------------------------------------------------ |
| 绩效汇总与统计口径 | `SummaryService` 按规则计算，`PerformanceService` 校验/冻结/历史 | **复用**；分析只消费已生效状态，不重新算分             |
| 评价结果契约       | `contract-evaluation/v1`（自评/初审/最终/述职）                  | **唯一评价事实入口**，不直接读评价表                   |
| 数据证据契约       | `data-collection-evidence/v1` + P8 三级匹配                      | **复用**匹配与质量规则；新增跨部门覆盖视图             |
| 数据中心质量规则   | 11 条只读巡检 + 持久化问题单                                     | **复用规则函数**，在分析中内存执行，不写问题单         |
| 战略季度监控       | `StrategyService.dashboard` 统计/风险/趋势                       | **复用**，与绩效周期分开展示                           |
| 数据需求           | 列表/进度/证据/逾期派生规则                                      | **复用**；新增草稿建议与相似需求候选                   |
| 智析工具           | 只有 `perf_query_strategy`                                       | 新增 5 个确定性分析工具 + Skill                        |
| 智数工具           | 组织/用户/周期/待办                                              | 新增 5 个数据治理工具 + Skill                          |
| 红黑榜/底限型指标  | 仅属性标签与人工字段，无算法                                     | **不计算**，RulePack 输出 `unassessed`                 |
| 图表/报告          | 页面有分布卡片，无统一报告契约                                   | 新增报告契约：确定性 sections/charts/tables + Artifact |

### 1.2 数据限制与风险

| 检查项            | 结论                                              | 处理                                                                     |
| ----------------- | ------------------------------------------------- | ------------------------------------------------------------------------ |
| 开发库评价数据    | `biz_self_eval` / `biz_score_review` 仍为空       | 用隔离 SQLite 合成数据验证计算；真实库只做只读结构与服务验证             |
| 统计口径          | 汇总规则可配置，拉平/加速/封顶/PBC 无正式文档公式 | 分析只展示已算结果；规则未配置时明确 `rule_missing`                      |
| 指标方向          | 指标库无「正向/逆向」字段                         | 数值比较只作事实陈述，界面与风险规则标注「未含指标方向」                 |
| 历史周期          | 指标改名/组织调整/缺失                            | 按稳定 UUID/名称对齐并输出可比性检查；缺失不补 0                         |
| 报告缓存          | 无通用报告表                                      | 进程内 TTL 缓存，键绑定身份/权限/范围/周期/数据版本/规则版本；结果确定性 |
| P7/P8 异步 worker | 真实 worker 端到端仍未跑通                        | P9 报告默认同步；未新增异步任务                                          |

## 2. 架构

```mermaid
flowchart TB
  U[用户/页面/全局助手] --> S[智汇 Supervisor]
  S --> A[智析 Agent]
  S --> D[智数 Agent]
  A -->|指标口径/版本| I[智标]
  A -->|合约目标/权重| C[智约]
  A -->|正式评价结果| E[智评]
  D -->|指标定义/取数源| I
  D -->|评价证据缺口| E
  D -->|制度原文| K[智识/RAG]
  A --> T1[概览/趋势/贡献/风险/报告]
  D --> T2[质量/覆盖/需求建议/受控查询/口径]
  T1 --> SV[AnalyticsAiService]
  T2 --> DV[DataAiService]
  SV --> SUM[SummaryService / biz_perf_summary]
  SV --> EV[ReviewService / contract-evaluation/v1]
  DV --> DM[DataDemandService / data-collection-evidence/v1]
  DV --> QR[data_center.quality_rules]
  SV/DV --> ART[Evidence / Artifact / SSE]
  S -. 独立 RunContext / 权限交集 / 共享预算 / Checkpoint / Trace .- A
  S -. 同上 .- D
```

- 所有工具 `side_effect=read`，工具内零模型调用；
- 分析结果由服务端确定性构建 Evidence facts 与 Artifact；
- 跨域问题由 Supervisor 委派，不在智析/智数内复制其他 Agent 逻辑。

## 3. 统一分析上下文与统计口径

`perf/analytics_ai/context.py` 一次加载：周期、授权范围汇总行、评价结果、指标元数据、
数据需求、合约指标、字段权限与规则版本。

| 口径     | 规则                                                                                         |
| -------- | -------------------------------------------------------------------------------------------- |
| 已生效   | `calculating / coo_reviewed / ceo_reviewed / calibrated / archived`，参与均值/分布/趋势/贡献 |
| 待评价   | `pending_evaluation`，只计缺口，不参与统计                                                   |
| 草稿     | 汇总 `rule_missing` + 自评 `draft/rejected`，只计缺口                                        |
| 缺失     | `not_evaluated`，不按 0 分处理                                                               |
| 组织趋势 | 当期已生效部门综合得分的算术平均（部门等权），界面明示                                       |
| 最终得分 | 1.0~1.15 系数，与 0-100 综合分**分开统计**，不混用                                           |
| 字段权限 | `compositeScore/finalScore/ranking` 任一隐藏时只输出流程与缺口，不输出分数                   |
| 数据范围 | `resolve_scope_dept_ids` + `SummaryService` 角色校验；部门/组织筛选不能越权                  |
| 版本     | `data_version = sha256(周期 + 汇总行 + 评价更新时间 + 规则更新时间)[:16]`                    |

## 4. 智析能力

### 4.1 概览（P9.1 §3.2）

- 状态计数、综合/最终得分统计（均值/中位/极值）、PBC 与得分分布、组织类型分布；
- 指标达成：复用 P8 `parse_measure`，目标/实际均为单一数值且单位一致才计算达成率；
  目标为 0、多值、区间、单位冲突一律 `uncomparable`，缺失实际值不补 0；
- 评价进度：自评已提交 / 得分评审完成 / 汇总生效；
- 数据缺口：待评价、缺失、自评草稿、无证据指标、缺实际值、不可比、无合约指标、战略未关联；
- 战略完成情况：`StrategyService.dashboard` 的填报/完成/风险/未填报统计，注明战略周期。

### 4.2 趋势与对比（P9.1 §3.3）

- 按结束日期取最近 4 个考核周期（排除测试周期），只展示已生效结果；
- 环比：当前 vs 上一已生效周期；同比：相同 `H1/H2/Qn` 后缀的上一年；
- 增长率只在两侧都有值且基期 > 0 时计算；基期为负只给绝对变化，基期为 0 标不可比；
- 可比性检查：周期长度、状态混用、指标版本（稳定 UUID/名称新增/移除/改名）、部门覆盖；
- 部门对比：自评加权、初审加权、最终分、自评→最终差异、组内排名。

### 4.3 贡献与差异（P9.1 §3.4）

| 模式            | 公式                                                   | 适用                                   |
| --------------- | ------------------------------------------------------ | -------------------------------------- |
| `self_vs_final` | `(最终单项分 − 自评单项分) × 权重 ÷ 100`               | 单部门，可逐项加总等于加权差异         |
| `benchmark`     | `(本部门单项分 − 同指标各部门均分) × 本部门权重 ÷ 100` | 组织/部门对比，无基准项不计入          |
| `weight_change` | `最终单项分 × (本期权重 − 上期权重) ÷ 100`             | 同部门跨周期，指标按稳定 UUID/名称对齐 |

- 每行标注 `classification=decomposition` 或 `uncomparable`；
- 输出方法、分母、基准与来源；`hypotheses` 默认为空，LLM 提出的原因只能作为待核查假设；
- 不做因果推断，不把相关性写成经营结论。

### 4.4 风险 RulePack `performance-analysis/v1`

| 规则                                              | 状态       | 参数来源                                     |
| ------------------------------------------------- | ---------- | -------------------------------------------- |
| `perf-result-present`                             | PASS/FAIL  | 业务                                         |
| `perf-status-missing` / `perf-status-pending`     | WARN       | 业务                                         |
| `perf-rule-config`                                | WARN       | 业务                                         |
| `perf-anomaly:<code>`                             | WARN/FAIL  | 业务（复用 `PerformanceService.validation`） |
| `perf-target-miss`                                | WARN       | 业务（数值事实，方向未建模）                 |
| `perf-achievement-unassessed`                     | UNASSESSED | 无                                           |
| `perf-score-decline`                              | WARN/INFO  | **辅助参数**（默认 2 分）                    |
| `perf-trend-uncomparable`                         | WARN       | 业务                                         |
| `perf-progress-lag`                               | WARN       | 业务（周期结束日期）                         |
| `perf-evidence-gap`                               | WARN       | 业务                                         |
| `perf-data-quality`                               | FAIL/WARN  | 业务                                         |
| `perf-self-review-diff`                           | WARN       | **辅助参数**（默认 5 分）                    |
| `perf-strategy-unlinked`                          | WARN       | 业务                                         |
| `perf-special-attribute` / `perf-rank-unassessed` | UNASSESSED | 业务                                         |

`blocking` 恒为 `False`：分析不改变评分、不阻断审批；未确认阈值只作提示并标注辅助参数。

### 4.5 报告

固定 8 段：核心结论、绩效概览、战略完成情况、关键数据及趋势、部门与指标差异、
重点风险及数据缺口、待核查事项、改进建议、数据来源及统计口径（战略段仅在存在时出现）。

- 图表/表格全部由确定性数据构建：得分分布、PBC 分布、趋势折线、部门对比、贡献分解；
- 支持 `dept/org/quarter/risk/management` 五种类型；
- 可选 `semantic=true` 只润色「核心结论」文字，输入仅含确定性事实，失败保留确定性报告；
- 缓存：`sha256(用户 + 身份 + 权限 + 部门范围 + 组织类型 + 周期 + 报告类型 + data_version + 规则版本)`，
  TTL 300s、进程内最多 64 条；`refresh=true` 绕过；换身份/权限/数据变化不会命中；
- 前端可预览并导出 Markdown，不重复建设报告设计器。

## 5. 智数能力

### 5.1 数据需求草稿建议（P9.2 §4.1）

- 以「合约指标（优先）/ 自评手工指标」为指标全集，找出无已确认数据证据的指标；
- 草稿内容模板只陈述需要的数据，不编造完成值与原因；
- 承接部门只从指标库 `source_dept_id`（取数源）解析，查不到则 `requires_manual_selection=true`，
  不猜测部门或人员；
- 相似需求：同指标稳定关联或字符二元组 Jaccard ≥ 0.6，只作候选；
- 提醒：逾期、3 天内到期、待承接；
- 检查：缺承接部门/负责人/截止时间/来源/指标关联、同一指标重复关联；
- **不写库**：保存与提交仍走原数据需求流程。

### 5.2 数据质量诊断（P9.2 §4.2）

复用 P8 `quality_for_item`（12 条证据质量规则）与数据中心 `QUALITY_RULES`（11 条巡检规则），
在内存中执行、不写问题单，按六维聚合：

| 维度     | 覆盖规则（节选）                                                                      |
| -------- | ------------------------------------------------------------------------------------- |
| 完整性   | 实际值缺失、证据缺失、单位缺失、指标必填、合约无指标、飞书人数缺失                    |
| 唯一性   | 证据重复、指标重名                                                                    |
| 一致性   | 证据冲突、单位冲突、周期冲突、指标版本、指标引用、已校准无评审、演示数据/测试部门泄漏 |
| 时效性   | 证据未完成/逾期、数据需求逾期、数据源过旧、汇总无快照                                 |
| 有效性   | 异常值范围、统计口径（无业务阈值时 `unassessed`）                                     |
| 可追溯性 | 无来源/附件/链接/填报说明                                                             |

没有可执行规则的维度标 `unassessed`，不判为通过；不自动清洗、删除或修改正式数据。

### 5.3 证据覆盖（P9.2 §4.3）

- 指标全集：当前周期合约指标 + 已自评手工指标，按部门；
- 匹配：稳定 UUID → 名称快照 → 需求正文命中（候选）；
- 状态：已确认（需求 `completed` 且未逾期）、待确认、无证据；
- 输出指标行、部门覆盖、重复关联、逾期需求计数；
- 候选关联不自动成为正式证据，不用于正式绩效计算。

### 5.4 自然语言受控查询（P9.2 §4.4）

```mermaid
flowchart LR
  Q[自然语言问题] --> P[关键词/句式 → 查询计划]
  P --> W{主题白名单?}
  W -- 否 --> U[unsupported + 示例问法]
  W -- 是 --> R[服务层权限与数据范围校验]
  R --> T[调用现有 Service/分析服务]
  T --> C[SQL/Decimal 确定性计算]
  C --> E[Evidence facts + Artifact table]
  E --> N[确定性中文解释]
```

- 计划字段：主题、周期、部门、关键词、条数上限（≤200）；不生成 SQL；
- 主题：部门绩效、未达标指标、未完成评价、逾期需求、缺证据指标、部门趋势、贡献分解、指标口径；
- 越权：主题所需权限不足返回 `forbidden`，不执行查询；
- 不执行 INSERT/UPDATE/DELETE/DDL、不查系统表、不做全表无界扫描；
- 简单问题走快速路径，复杂跨域问题由 Supervisor 规划。

### 5.5 统计口径问答（P9.2 §4.5）

- 检索真实指标库（名称/编号/定义），输出定义、取数源、版本、状态与当期评分权重；
- 制度原文依赖知识库 RAG（智识），未入库时明确说明，不虚构公司制度；
- 不建设 P10 长期记忆。

## 6. Agent / Skill / Tool / Artifact 注册

| Agent            | 工具                                                                                   | Skill                                             |
| ---------------- | -------------------------------------------------------------------------------------- | ------------------------------------------------- |
| 智析 `analytics` | `perf_analytics_overview/trend/contribution/risks/report` + `perf_query_strategy`      | `strategy-analysis`、`performance-analysis`       |
| 智数 `data`      | `perf_data_quality/coverage/demand_suggest/query/definition` + 原组织/周期/待办 5 工具 | `data-query`、`todo-assistant`、`data-governance` |

| 工具                          | 权限                             | 副作用 | Artifact                             |
| ----------------------------- | -------------------------------- | ------ | ------------------------------------ |
| `perf_analytics_overview`     | `module_perf:review:query`       | read   | metric_cards + bar_chart + checklist |
| `perf_analytics_trend`        | 同上                             | read   | line_chart                           |
| `perf_analytics_contribution` | 同上                             | read   | table                                |
| `perf_analytics_risks`        | 同上                             | read   | checklist                            |
| `perf_analytics_report`       | 同上                             | read   | brief + chart + table                |
| `perf_data_quality`           | `module_perf:data_quality:query` | read   | table + checklist                    |
| `perf_data_coverage`          | 同上                             | read   | table                                |
| `perf_data_demand_suggest`    | `module_perf:demand:query`       | read   | table + checklist                    |
| `perf_data_query`             | 任一业务查询权限 + 主题级校验    | read   | table                                |
| `perf_data_definition`        | `module_perf:index:query`        | read   | brief                                |

- 工具归属互斥；同一工具不能属于两个 Agent；
- 所有工具经统一事实提取器进入 Evidence，Artifact 由服务端构建；
- 简单问题不强制多 Agent；跨域问题由 Supervisor 委派，权限取交集、共享预算、深度限制、
  Checkpoint 与 SSE 协议保持 P5.2/P5.3 基线。

## 7. 前端接入

| 页面     | 入口                                            | 能力                           |
| -------- | ----------------------------------------------- | ------------------------------ |
| 工作台   | 右下角「AI 分析」（`module_perf:review:query`） | 概览、趋势、贡献、风险、报告   |
| 绩效汇总 | 工具栏「AI 分析」                               | 同上，周期随页面选择           |
| 季度监控 | 抬头「AI 分析」                                 | 概览/趋势/风险（考核周期口径） |
| 战略管理 | 筛选区「AI 分析」                               | 战略完成情况与绩效关联         |
| 数据需求 | 表格工具栏「AI 数据诊断」                       | 质量、覆盖、需求草稿建议       |
| 数据质量 | 抬头「AI 数据诊断」                             | 六维质量、证据覆盖、需求建议   |
| 全局助手 | 智析/智数 Agent                                 | 自然语言查询与跨域分析         |

- 统一抽屉组件 `insight-ai-drawer.vue`，默认收起、打开才请求，不阻塞首屏；
- 复用 ElDrawer/ElTabs/ElTable/ElCard/ElProgress，深浅主题变量；无新增图表库；
- 报告可复制为 Markdown（`reportToMarkdown`，表格单元格转义 `|`）；
- AI 建议与正式数据分开展示：面板只读、标注规则版本/数据快照/辅助参数；
- i18n 中英同步 `module_perf.insightAi.*`；
- 页面按钮只做可用性提示，权限以服务端为准。

## 8. 测试与性能

### 8.1 后端

| 用例                                                                                                 | 结果                   |
| ---------------------------------------------------------------------------------------------------- | ---------------------- |
| `test_analytics_ai_metrics.py`（零分母/负基期/缺失/单位/贡献/波动/RulePack）                         | 8 passed               |
| `test_analytics_ai_service.py`（SQLite 真实 ORM：概览/趋势/贡献/风险/报告/质量/覆盖/需求/查询/口径） | 15 passed              |
| `test_ai_analytics_tools.py`（注册/只读/权限/Agent 归属/Artifact）                                   | 8 passed               |
| `test_analytics_ai_performance.py`（40 部门/80 指标，P95 与 SQL 次数、缓存身份隔离）                 | 2 passed               |
| `test_analytics_ai_real_pg.py`（真实 PostgreSQL 只读：状态分层/趋势不补 0/风险/缓存/智数/权限）      | 7 passed               |
| 相关回归（review/performance/dashboard/data_center/demand + P9）                                     | 89 passed, 3 skipped   |
| AI 全量回归（P1–P9）                                                                                 | 203 passed, 30 skipped |

真实 PostgreSQL 只读验证：见 §8.3；真实 PG 评价数据仍为空，未执行写入型合成事务。

### 8.2 性能（SQLite 临时库，40 部门 / 80 指标）

| 操作               | P50    | P95         | SQL 次数              |
| ------------------ | ------ | ----------- | --------------------- |
| 概览               | 40.6ms | **43.8ms**  | **23**                |
| 趋势               | 25.8ms | **27.0ms**  | 固定（按周期批量）    |
| 贡献               | 22.1ms | **23.4ms**  | 固定                  |
| 风险               | 93.2ms | **99.6ms**  | 固定 + 质量规则 11 条 |
| 证据覆盖           | 31.5ms | **33.3ms**  | **15**                |
| 质量诊断           | 52.1ms | **54.9ms**  | 固定                  |
| 报告（未命中缓存） | 98.7ms | **104.4ms** | 复用上述结果          |

- 均 ≤300ms；零模型调用；SQL 次数不随指标数线性增长；
- 报告命中缓存时约 25ms；
- SSE 首事件沿用 P5.2 基线（7–10ms），P9 未改运行时；
- 真实 PostgreSQL 与真实模型时延/Token 未做联合验收。

### 8.3 真实 PostgreSQL 只读验证

新增 `tests/test_analytics_ai_real_pg.py`（`AI_INTEGRATION_PG=1 ENVIRONMENT=dev`），
用真实账号 + 登录服务口径计算的权限跑全部入口，**7 passed，无跳过、无写入**：

| 用例          | 结论                                                                                                                       |
| ------------- | -------------------------------------------------------------------------------------------------------------------------- |
| 概览状态分层  | `total` 等于库内汇总行数；四类状态互斥求和相等；无生效行时均值/极值为 null，不补 0                                         |
| 趋势与报告    | 未评价周期分数为 null、增长率为 null；报告与趋势 `data_version` 一致；图表 series 长度与 categories 对齐                   |
| 风险 RulePack | `blocking` 全为 False，规则版本一致，`summary` 求和等于规则条数；无生效结果时 `perf-result-present` 为 fail                |
| 报告缓存      | 同身份第二次 `hit`、`refresh` 后 `miss`；换成另一个真实运营身份为 `miss`（键含用户与权限）                                 |
| 智数入口      | 六维质量、覆盖恒等式（已确认+待确认+无证据=指标数）、需求草稿责任部门来自真实取数源或要求人工选择、受控查询 ok/unsupported |
| 统计口径      | 选中指标与开发库指标库首条一致，定义缺失时给 `policy_note` 不虚构制度                                                      |
| 权限          | 部门负责人身份被服务层拒绝（"无权限查看绩效分析"），非前端隐藏                                                             |

对比口径：开发库 26H2 汇总行状态均为 `not_evaluated`，`biz_self_eval` / `biz_score_review` 为空，
因此真实验证覆盖的是**空态正确性与一致性**；带分数的均值/趋势/贡献/报告数值由
`test_analytics_ai_service.py` 的合成数据按公式逐项断言（见 §8.1），两者互补，未用 SQLite 结果冒充实库性能。

未做：真实库内合成评价数据的写入型验证（需 `AI_INTEGRATION_PG_WRITE=1` 授权），列入 §11。

### 8.4 前端

| 项                            | 结果                                                                                                                                                                                                  |
| ----------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Vitest                        | **113 passed（26 文件）**，新增 `insight-ai.spec.ts` 3 项                                                                                                                                             |
| TypeScript                    | 本次新增/修改文件通过；`vue-tsc --noEmit` 无本次相关错误（并行开发的 `pending-sign` 改动不计入）                                                                                                      |
| ESLint / Prettier / Stylelint | 本次文件全部通过                                                                                                                                                                                      |
| Vite 构建                     | `pnpm vite build --mode development` 成功                                                                                                                                                             |
| Playwright                    | 新增 `playwright/p9-insight-ai.spec.ts`：operations 角色 **3 passed / 1 skipped**（概览数字与接口逐项一致、趋势不补 0、风险规则状态逐条一致、报告来源段、六维质量与覆盖恒等式、深浅主题与无横向溢出） |

## 9. 前端 / 后端文件清单

**后端新增**

- `app/modules/perf/analytics_ai/{__init__,schema,context,metrics,rules,report,query,governance,service,controller}.py`
- `app/modules/perf/ai_tools/analytics.py`
- `app/modules/ai/skills/{performance-analysis,data-governance}/SKILL.md`
- 测试：`tests/analytics_ai_support.py`、`test_analytics_ai_{metrics,service,performance,real_pg}.py`、`test_ai_analytics_tools.py`

**后端修改**

- `app/api/v1/routers.py`（注册 `AnalyticsAiRouter`、`DataAiRouter`）
- `app/config/setting.py`（P9 趋势周期、行数、缓存、阈值配置）
- `app/modules/perf/ai_tools/{tools,agents}.py`（注册工具与智析/智数能力）

**前端新增**

- `src/api/module_perf/analytics-ai.ts`
- `src/views/module_perf/components/insight-ai-drawer.vue`
- `src/views/module_perf/components/insight-ai.ts`
- `src/views/module_perf/components/__tests__/insight-ai.spec.ts`
- `playwright/p9-insight-ai.spec.ts`（真实浏览器验收）

**前端修改**

- `views/module_perf/{dashboard/index.vue,review/summary/index.vue,strategy/tracking/index.vue,strategy/management/index.vue,data_center/quality/index.vue,demand/index.vue}`
- `locales/langs/{zh,en}.json`

**数据库**：无新增表/迁移；报告缓存为进程内 TTL，不落库。

## 10. 已知风险与业务验收条件

| 风险/未完成                  | 影响                                       | 处理                                                      |
| ---------------------------- | ------------------------------------------ | --------------------------------------------------------- |
| 开发库无评价数据             | 无法用真实数据验收计算与页面               | SQLite 合成数据 + 真实库只读；需业务授权后补真实数据验收  |
| 指标方向未建模               | 数值达成率可能误判成本/逆向指标            | 界面、规则、Skill 均标注「未含指标方向」，要求人工确认    |
| 未确认阈值                   | 下降/自评差异提示可能过严或过松            | 可配置 + `parameter_source=auxiliary`，不参与正式判定     |
| 报告缓存为进程内             | 多副本不共享缓存                           | 结果确定性；键含身份/范围/数据版本，不会串数据            |
| 真实模型未验收               | 语义润色质量/时延/Token 未知               | 默认关闭；关闭路径与失败降级已测                          |
| P7/P8 异步 worker 未端到端   | 批量任务限制仍在                           | P9 未新增异步任务                                         |
| Playwright 仅覆盖 operations | 非汇总角色的服务端拒绝用例已写但本轮未执行 | 用 `--project=department` 补跑；接口 403 由后端单测已覆盖 |
| 真实库合成评价数据           | 真实 PG 只验证空态与一致性                 | 需 `AI_INTEGRATION_PG_WRITE=1` 授权后补                   |
| 红黑榜/底限型指标            | 无正式算法                                 | 不计算、不排名、不否决；输出未评估清单                    |

**业务验收条件**：确认指标方向与达成口径；确认下降/自评差异阈值是否可作正式提示；
确认红黑榜/底限型规则；确认数据质量六维中「未评估」维度的口径；授权真实评价数据与真实模型联合验收。

## 11. P10 生产级综合验收遗留清单

1. 真实 PostgreSQL + 真实评价数据的完整分析验收（概览/趋势/贡献/报告逐数字回溯）。
2. 真实模型语义润色与 Token/时延验收；提示词注入与跨身份隔离测试。
3. P7/P8/P9 异步任务 worker 端到端（排队/取消/重试/恢复）。
4. Playwright 关键页面 + 深浅主题 + 跨部门权限隔离验收。
5. 报告导出格式（Excel/PDF）与业务确认的报告模板。
6. 企业级记忆（P10.1）与跨会话口径确认。
7. 红黑榜、底限型指标、指标方向、异常值阈值的业务规则落地。
8. 报告缓存的跨副本方案（如引入持久缓存表）与失效策略评审。
