# P5.1 差异矩阵：PerfFast × SopFast × 目标架构

> 对照基线：SopFast `feature` 分支（VERSION 3.5.0），逐文件读取；PerfFast 见 `p5-1-audit.md`。
> 只写读到的代码；SopFast 侧未覆盖到的能力标「未确认」，不推测。

## 1. 运行时能力矩阵

| 能力 | PerfFast | SopFast | 目标 | 判断 |
| --- | --- | --- | --- | --- |
| 意图识别 | 规则快路径 + 结构化模型 + 实体回查原文（`harness/intent.py`） | 3 条正则快路径 + 约 150 行正则后处理 + 模型（`agent/intent.py:143-226,273-323`） | 保持 PerfFast，补问候/导航规则 | **PerfFast 更干净**，SopFast 后处理层过重 |
| 计划与依赖 | DAG + bindings + 冻结范围（`harness/planning.py`） | 同构，另有 `Step.delegate`（`planning.py:27`） | 增加 agent 归属 | 增量 |
| 并行执行 | `AI_HARNESS_TOOL_MAX_CONCURRENCY`（默认 4），`asyncio.gather` | `SOP_AGENT_MAX_PARALLEL_STEPS`（默认 3） | 保持 | 平手 |
| 有界修复 | `repair_node` + `step_repairable`（`runtime.py:640`） | 有（P1 迁移来源） | 保持 | 平手 |
| 证据册 | 事实/来源域/批次/时点/版本冲突（`evidence.py`） | 610 行同类实现 | 保持，扩展数据证据 | PerfFast 契约更简洁 |
| **子智能体委派** | **无**：`agent_role` 仅展示（`tools/registry.py:51`） | 有：`delegate()` + 4 个硬编码角色（`harness/subagents.py:14-73`） | 自建 AgentRegistry + dispatch | **必须补**，但按 `AgentSpec` 声明式重写 |
| Skills | 与 SopFast **几乎同构**（`skills.py`） | 同构，6 个 Skill | 增加 `agents` 归属 | 不构成差距 |
| **结构化卡片** | **无**：前端从 evidence 反推（`AgentResultRenderer.vue`） | 有：`Presentation{schema_version, components[metric/chart/table/text]}`（`presentation.py:28-98`） | 借鉴并扩展为 Artifact | **必须补**，SopFast 的严格校验值得照搬 |
| 确定性回答编排 | 仅 `simple_answer`（1–2 条证据，`runtime.py:319`） | `compose_answer` + `render_answer`（`answer_composer.py:333-496`） | 先做 Artifact，再按需扩展 | 分期，先不照搬（与业务词表深度耦合） |
| 受限语言编排 + 逐句核验 | `numbers_grounded`（数值级） | `GroundedAnswer` + `validate_statement`（逐句，`grounded_language.py`） | P5.2 先做到数值级，逐句核验延后 | 成本高、收益待测 |
| SSE 心跳 | **有** `ping`（`runner.py:242`） | **无** | 保持 | PerfFast 领先 |
| SSE 背压合并 | 队列 100，无合并（`runner.py:206-210`） | 满队列只保留最新进度帧（`runner.py:176-190`） | 借鉴合并策略 | 低成本改进 |
| 末帧与 trace | `done` 事件承载 trace | 独立 `trace` 帧，固定帧序 | 合并进 `done` 即可 | 不需要改 |
| **会话并发** | 进程内集合（`service.py:33`） | PG advisory lock + `dialogue_revision` 乐观并发（`conversation_service.py:44-104`） | P5.2 补数据库级会话锁 | **必须补** |
| **审批闭环** | 框架有 `validate_approval`，**无审批 API、无 UI** | 完整：interrupt → waiting_approval → `POST /approval` → resume | P5.2/P7 补 API | 按现有框架补，不照搬代码 |
| MCP | 可动态登记注入（`gateway.py:171-183`） | **死代码**：注册表无 `source="mcp"` 项，鉴权路径恒为空（`gateway.py:104-117`） | 保持 PerfFast | PerfFast 领先 |
| 工具网关字段 | `scope_keys/entity_keys/result_scope_keys/output_schema/evidence_domains` | 少 3 个声明字段 | 保持 PerfFast | PerfFast 领先 |
| 持久任务队列 | 同构（P1 迁移来源） | 同构 + `/tasks/{id}/approval` | 保持 | 平手 |

## 2. 业务能力矩阵（P6–P10）

| 需求 | 已有可复用实现 | 缺口 |
| --- | --- | --- |
| P6.1 指标检索与查重 | `IndexAdvisorService.recommend/duplicates`（`perf/index_ai/service.py:154,580`）；`exact_duplicates`（`library_service.py:680`，确定性） | 提交前必现相似指标；向量增量；嵌入异常降级 |
| P6.2 指标生成与质检 | `generate_draft`（`service.py:763`）、`check`（`:411`） | 逐字段采纳/撤销契约 |
| P6.3 健康度诊断 | **无** | 全部：规则、评分、建议、引用检查、异步面板 |
| P7.1 编制顾问 | `recommend`（部门/战略/历史维度）；`DeptProfileModel`（`org/model.py:21`，仅属性表）；`signed_snapshot`（`contract_service.py:509`） | 推荐理由与证据；真实「部门画像」 |
| P7.2 文档解析 | **无** | 全部：解析、异步任务、进度、来源定位 |
| P7.3 提交前审查 | **无** | 规则引擎、版本绑定、失效 |
| P7.4 EMT/运营简报 | **无** | 全部 |
| P8.1 数据证据 | **`data-collection-evidence/v1` 已存在**（`demand_schema.py:350`、`demand_service.py:285`） | 补单位/周期/口径/版本/匹配方式；冲突检查 |
| P8.2 智能自评 | `list_self_eval` / `save_self_eval`（`review/service.py:746,976`） | 草稿生成、差异预览、逐项采纳 |
| P8.3 智能初审与核算 | 全部计分 Decimal 确定性（`review/service.py`）；`contract-evaluation/v1`（`:1125`） | AI 建议层；**红黑榜/底线指标无任何算法** |
| P9.1 汇总分析 | `SummaryService.recalculate`（`:2675`）、`PerformanceService.validation`（15 种异常码，`:442`）、`detail/history` | 分布/同比环比/贡献度；报告编排与导出 |
| P9.2 数据智能 | `demand.progress/evidence`、`data_center.status/scan/quality_*` | 需求草稿、关联建议、提醒、异常检测、口径问答 |
| P10.1 组织记忆 | **不存在**（全仓无 `org_memory`/`组织记忆`） | 全部 |
| P10.2 收口 | 现有 pytest/Playwright、`extra.trace` | Phoenix/OTel 旁路、覆盖矩阵、隔离测试 |

## 3. 可直接复用的业务契约（AI 接入优先顺序）

| 优先级 | 契约 | 位置 | 接入方式 |
| --- | --- | --- | --- |
| 1 | `contract-evaluation/v1` | `review/service.py:1125` | 新只读工具 `perf_evaluation_result` |
| 1 | `data-collection-evidence/v1` | `demand_service.py:285` | 新只读工具 `perf_data_evidence` |
| 1 | 汇总异常校验（15 种码） | `performance/service.py:442` | 新只读工具 `perf_summary_validation` |
| 1 | 签约快照 / 目标矩阵 | `contract_service.py:509,462` | 新只读工具 `perf_signed_snapshot`、`perf_contract_targets` |
| 2 | 数据中心状态与质量 | `data_center/service.py:185,383,415` | 只读工具（全局无部门范围，需在工具层加限定） |
| 2 | 待办计数 | `inbox/service.py:116,129` | 补计数工具 |
| 3 | 汇总重算 / 校准 / 核定 | `review/service.py:2675,2979,3064` | **写工具**：必须声明幂等键 + 审批 |
| 4 | 红黑榜 / 底线指标 | **不存在** | 先定规则，再实现 |

## 4. 必须自建的缺口（按阶段）

| 阶段 | 自建项 | 复用基础 |
| --- | --- | --- |
| P5.2 | 受理/阶段事件、Artifact 契约、数据库级会话锁、SSE 背压合并 | 现有 runner/runtime |
| P5.3 | Agent Registry、dispatch、子智能体事件隔离 | `RunContext.child()`、`run_planned_agent` |
| P5.4 | 导航动作（路由表校验）、待办排序与摘要 | `inbox`、前端路由 |
| P6.3 | 健康度规则与治理建议 | `exact_duplicates`、`library_service.page` |
| P7.2 | 解析 worker（Docling） | `TaskStore` |
| P7.3 | RulePack 引擎 | 无 |
| P7.4 | 简报生成与缓存 | `data_center` 快照 |
| P8.2/P8.3 | 自评草稿、初审建议层 | `contract-evaluation/v1` |
| P9 | 统计分析（SQL/Python）+ 报告 | `SummaryService`、`PerformanceService` |
| P10 | Memory Service、OTel 旁路 | `VectorStore` 的租户隔离思路 |

## 5. 不得照搬的 SopFast 缺陷

| 缺陷 | 位置 | 本方案规避方式 |
| --- | --- | --- |
| 角色字典硬编码，`report` 角色永不产出 | `harness/subagents.py:18` vs `planning.py:622-630` | `AgentSpec` 声明式 + 启动时校验「每个 agent 至少有一个工具可达」 |
| MCP 在鉴权路径恒为空（死代码） | `tools/gateway.py:104-117` | PerfFast 现有可注入实现，不动 |
| 每请求重建 `SkillCatalog` 并重读磁盘 | `runtime.py:237` | PerfFast 已进程内缓存（`runtime.py:293-301`） |
| 进度帧整帧下发、审计包膨胀 | `presentation.py:287-292` | Artifact 只带 `evidence_ids`，不下发原始 payload |
| `trace` 帧在 `[DONE]` 前才发，断流即丢失 | `runner.py:505-512` | trace 仍在 `done`，并新增阶段事件让前端有过程可看 |
| `validate_approval` 缺键抛 `KeyError` | `approval.py:31` | PerfFast 现有实现同样直接取键，**P5.2 一并加固** |
| 状态语义三处独立计算后被覆盖 | `runtime.py:569-579` + `presentation.py:451` | 单一 `verification_status` 来源 |
| 三张会话/任务表均无租户隔离 | `db_chat_*.py`、`db_agent_task.py` | 沿用 PerfFast `owner_id` + 业务身份；Memory 额外按 scope 隔离 |

## 6. 结论

1. **执行框架层 PerfFast 已不落后**：MCP、工具契约字段、SSE 心跳三处反超 SopFast；意图与证据实现更干净。
2. **真正的差距集中在三块**：子智能体分工、结构化产物（卡片/简报）、会话并发与审批闭环。
3. **业务侧差距不是「不够智能」，而是「规则未定义」**：红黑榜/底线指标没有算法，健康度规则未定，
   文档解析完全空白。这些必须先定规则再写代码，不能靠模型补。
4. 因此 P5.2 先补「协议与并发」，P5.3 补「分工」，业务规则类缺口统一走「可配置 + 待确认」。
