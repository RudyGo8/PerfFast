# P5.3 多智能体与 Skills 建设

> 基线：`main`（含已合并的 P5.2 提交 `3968e58`）。
> 范围：只实施 P5.3；未建设 P5.4–P10，未改业务规则、审批流与权限体系。
> 运行时仍是 LangGraph + 自研 Harness，未引入任何新依赖。

## 1. 交付概览

| 需求 | 实现 | 位置 |
| --- | --- | --- |
| 声明式 AgentRegistry / AgentSpec | 已实现，工具归属唯一来源 | `harness/agents.py` |
| SubTask / SubAgentResult | 严格 Pydantic 契约，结果由服务端写入 | 同上 |
| Dispatcher | `dispatch_plan`：按归属拆子任务并推导跨智能体依赖 | 同上 |
| 7 个智能体 | 智汇（manager）+ 6 个专业智能体，均有真实工具 | `perf/ai_tools/agents.py`、`ai/agent/tools.py` |
| 真实委派 | 步骤在专业智能体独立上下文中执行 | `harness/runtime.py` |
| Skills 升级 | 归属、场景、版本、预算、Trace | `harness/skills.py`、`skills/*/SKILL.md` |
| 流式与可观测 | 新增 `subtask` 事件，`agent` 事件带真实结果 | `runtime.py`、前端 3 个文件 |

## 2. 阶段一：注册与调度

`AgentSpec` 只声明可被代码执行的部分：职责、工具集合、Skills 归属、权限要求、启用状态。

| 标识 | 名称 | 职责 | 工具 | Skills | 权限要求 |
| --- | --- | --- | --- | --- | --- |
| `manager` | 智汇 | 意图理解、任务规划、调度、汇总 | 未归属工具 | — | — |
| `knowledge` | 智识 | 制度与文档原文检索 | `search_knowledge` | `knowledge-query` | `module_ai:rag:query` |
| `index` | 智标 | 指标检索与详情 | `perf_query_indexes`、`perf_index_detail` | `index-management` | `module_perf:index:query` |
| `contract` | 智约 | 经营合约查询 | `perf_query_contracts`、`perf_contract_detail` | `contract-analysis` | `module_perf:contract:query` |
| `evaluation` | 智评 | 自评指标与汇总得分解释 | `perf_query_reviews`、`perf_query_summary` | `performance-review` | `module_perf:review:query` |
| `analytics` | 智析 | 战略与绩效分析 | `perf_query_strategy` | `strategy-analysis` | `module_perf:strategy:query` |
| `data` | 智数 | 组织/用户/周期/待办数据查询 | 4 个查询工具 | `data-query` | 由各工具声明（跨多资源） |

**与需求描述的差异（明确说明，避免伪造能力）**：

- **不设独立系统提示词**：专业智能体执行的是确定性步骤（工具调用 + 证据提取），
  不额外调用模型；业务口径由 Skill 正文表达。若为每个 Agent 配提示词而不使用，就是死字段。
- **委派深度是全局约束**：`AI_HARNESS_MAX_DEPTH=1` 在 `RunContext.child` 处强制，
  子智能体不能派生下一层。未做「每 Agent 一个深度」的装饰性字段。
- **未落地的能力如实标注**：智标的指标推荐/治理、智约的编制与审核分析当前没有业务工具，
  只写在 `description` 里，不注册空壳工具，也不会被调度。

## 3. 阶段二：真实协同

三种任务形态（`dispatch_plan` 与执行器共同决定）：

| 形态 | 判定 | 执行 |
| --- | --- | --- |
| 简单任务 | 单步计划 | Manager 直接调用工具，**0 个子任务、0 个额外模型调用** |
| 复杂单域 | 多步且同一智能体 | 该智能体在自己的上下文里执行全部步骤 |
| 复杂跨域 | 多步且跨智能体 | 每个智能体一个子任务；步骤交替时拆成串行子任务 |

真实边界（不是标签）：

- **独立上下文**：每个智能体一份 `RunContext.child`，`allowed_tools = 父任务 ∩ 该 Agent 声明的工具`，
  网关在执行时按 `current_run` 复核，越界直接 `PermissionError`；
- **共享资源**：子上下文复用同一个 `Budget` 对象、同一个 `Principal`、同一份 `resolved_scope`（冻结范围）；
- **证据合并**：每个智能体先写自己的 `EvidenceBook`，再 `absorb` 进本轮总册，证据可按 `agent` 回溯；
- **失败隔离**：某智能体步骤失败只把该子任务标记为 `failed/partial`，其他子任务与最终回答不受影响；
  权限与预算异常仍然整轮中止（不能降级成「部分结果」）；
- **防循环**：委派深度闸门 + 步骤 DAG（依赖只指向更早步骤）+ 子智能体路径上没有派发器；
- **会话锁**：Harness 层完全不碰 `AgentSessionLock`，子智能体天然复用父任务的锁（有源码级测试守护）。

**协作边界**：子智能体不产出正文，只产出证据与结构化结果；主对话正文只由 Manager 汇总一次，
因此不存在「子智能体中间正文污染主对话」。

## 4. 阶段三：Skills

`SKILL.md` 元数据新增 `agents`（归属）与 `scenarios`（适用场景），保留 `version` 与 `tools`（依赖）。

- 加载规则：只加载「归属本轮参与的智能体 + 声明工具全部获准 + 与本域步骤相交」的 Skill；
- 上下文预算：`AI_HARNESS_SKILL_MAX_CHARS`（默认 4000 字符），超出即停止注入，不截断正文；
- 技能不授予工具权限：`load` 与 `select` 都先校验声明工具 ⊆ 获准集合；
- Trace：`trace.skills` 记录 `{name, version, agent}`，SSE `skills` 事件同时携带 `names` 与 `items`。

新增 `data-query`（智数）补齐组织/用户/周期/待办口径，业务方法不再只存在于提示词里。

## 5. 阶段四：流式与可观测

| 事件 | 字段 | 时机 |
| --- | --- | --- |
| `subtask` | `tasks[]`：`task_id/agent/title/step_ids/dependencies` | 计划下发后、执行前 |
| `agent` | `agent/title/status`；完成时附 `task_id/duration_ms/evidence_count/tools/error` | 专业智能体真实开始/结束时 |

`step`、`tool` 事件新增 `agent` 字段（稳定标识），`domain` 保留为展示名（智标、智约…）。
Manager 的 `agent` 事件不带 `task_id`，前端据此区分「汇总者」与「真实子任务」。

前端：`AgentTrace` 增加「分工」区（标题、状态、步数、耗时、依赖）与「技能」区（名称 + 版本）；
运行中标签优先显示正在执行的子智能体；`agent.store` 按 `task_id` 回填状态，不新增步骤行。

## 6. 阶段五：性能与安全验收

首个有效事件（真实模型 `glm-5.3`）：

| 用例 | P5.2 | P5.3 |
| --- | --- | --- |
| simple_org | 7ms | **10ms** |
| general | 8ms | **8ms** |
| complex_parallel | 7ms | **8ms** |

模型调用次数（脚本化模型基准，8 轮）：

| 用例 | 调用 | 子任务 | 说明 |
| --- | --- | --- | --- |
| simple_org / simple_contract / multi_turn | 1 | 0 | 单步直调，保持快速路径 |
| general / clarify | 1 | 0 | 规则快路径 |
| complex_parallel | 3 | 3（智约/智标/智评） | 意图 + 规划 + 汇总，与 P5.2 相同 |

核心工具 P95（真实 dev PostgreSQL，每工具 7 次，真实周期与实体 ID）：

| 工具 | P50 | P95 |
| --- | --- | --- |
| perf_query_periods | 4ms | 135ms |
| perf_query_org | 5ms | 16ms |
| perf_query_users | 9ms | 18ms |
| perf_query_indexes | 6ms | 12ms |
| perf_index_detail | 5ms | 10ms |
| perf_query_contracts | 7ms | 12ms |
| perf_contract_detail | 9ms | 19ms |
| perf_query_strategy | 16ms | 28ms |
| perf_query_reviews | 9ms | 17ms |
| perf_query_summary | 6ms | 10ms |
| perf_query_inbox | 8ms | 17ms |

最差 P95 = **135ms**（`perf_query_periods` 的 P50 仅 4ms，135ms 是首次调用的连接预热离群值），目标 300ms。

多 Agent 对比（同问题「26H2 合约数量、指标数量、绩效汇总得分」，脚本化模型，一次运行一个模式）：

| 维度 | `--agents single`（等价 P5.2） | `--agents team`（P5.3） |
| --- | --- | --- |
| 模型调用 | 3 | 3 |
| Token | 5 336 | 5 336 |
| 总耗时 | 36ms | 34ms |
| 正文事件 / 字符 | 47 / 278 | 47 / 278 |
| 执行主体 | manager | manager + 智约 + 智标 + 智评 |
| 子任务结果 | 无 | 3 个 completed，各 1 条证据 |
| 证据核验 / 落库一致 | verified / true | verified / true |

结论：多智能体没有引入额外模型调用、Token 或时延；收益是执行边界、失败隔离与可追溯的分工。

安全项：

- 权限/部门/周期：工具仍复用业务 Service 的权限与数据范围；子智能体额外收窄到自身工具集；
- 预算：父子共享同一 `Budget`，无绕过路径；`agent` 级 `required_permissions` 不满足时其工具直接不进本轮可用集合；
- 并发/取消：并行步骤共用 `asyncio.gather`，取消时统一 cancel；子任务失败不污染相邻子任务；
- Checkpoint：拆解结果只存在 `trace.tasks`（可序列化），恢复时按 `task_id` 重建；
- 一致性：SSE 正文与落库结果在全部基准用例中 `stream_equals_persisted=true`。

## 7. 测试结果

```text
# 后端（SQLite 单测）
tests/test_ai_harness.py            26 passed
tests/test_ai_harness_planned.py    40 passed
tests/test_ai_multi_agent.py        14 passed   ← 本次新增
tests/test_ai_artifact.py            7 passed
tests/test_ai_agent_runtime.py      11 passed
tests/test_ai_harness_worker.py      2 passed
perf 工具 / RAG / 配置 / 会话锁      32 passed
合计                               132 passed

# 后端（真实 PostgreSQL，AI_INTEGRATION_PG=1）
tests/test_ai_integration.py         7 passed

# 前端
pnpm ts:check                        通过
vitest                              20 files / 99 tests 通过
eslint / prettier（改动文件）        通过
```

新增测试覆盖：注册表重复归属、权限门、任务拆解与跨域依赖、交替步骤拆成串行子任务、
真实委派事件与 Trace、单步快路径不委派、子智能体失败隔离、上下文工具交集与预算共享、
递归委派拒绝、Harness 不加锁、Skills 按归属与预算加载、前端分工渲染。

## 8. 修改文件

新增：`harness/agents.py`、`perf/ai_tools/agents.py`、`skills/data-query/SKILL.md`、
`tests/test_ai_multi_agent.py`、`frontend/.../agent-trace.spec.ts`。

修改：`harness/{runtime,contracts,skills,evidence,__init__}.py`、`harness/tools/registry.py`、
`agent/tools.py`、`perf/ai_tools/{tools,__init__}.py`、5 个 `SKILL.md`、`config/setting.py`、
`scripts/bench_agent.py`、`tests/test_ai_harness_planned.py`、
`frontend/.../{agent.ts,agent.store.ts,AgentTrace.vue,agent.store.spec.ts}`。

`ToolSpec.agent_role`（仅用于展示的业务域中文名）被移除：归属改由 `AgentSpec.tools` 单一来源声明，
避免同一件事两个真相。

## 9. 架构（与源码一致）

```mermaid
flowchart TD
    U[用户提问 / SSE] --> S[AgentChatService<br/>会话锁 + accepted 事件]
    S --> R[AgentRunner<br/>RunContext: Principal + Budget + 冻结范围]
    R --> G[LangGraph 有界计划工作流]

    G --> P[plan_node]
    P --> I[IntentRouter<br/>规则快路径 / 结构化模型]
    P --> PL[计划: plan_from_tools 或 propose_plan<br/>+ validate_plan]
    PL --> D[dispatch_plan<br/>AgentRegistry.owner_of → SubTask]
    D --> SK[SkillCatalog.select<br/>按归属 + 授权 + 预算]

    D --> E[execute_node<br/>步骤 DAG 调度]
    E --> M[manager 上下文<br/>未归属工具]
    E --> A1[智标 index 上下文]
    E --> A2[智约 contract 上下文]
    E --> A3[智评 evaluation 上下文]
    E --> A4[智析 / 智数 / 智识 上下文]

    A1 --> TW[ToolGateway<br/>白名单 → 权限 → 冻结参数 → 预算 → 超时]
    A2 --> TW
    A3 --> TW
    A4 --> TW
    M --> TW

    TW --> EB1[每智能体 EvidenceBook]
    EB1 --> EB[absorb → 本轮总册]
    EB --> V[verify_node 证据核验]
    V -->|transient| RP[repair_node 有界修复]
    RP --> E
    V --> SY[synthesize_node<br/>Artifact 构建 + 正文]
    SY --> OUT[SSE: subtask/agent/step/tool/evidence/artifact/content/done<br/>Trace: agents/skills/tasks/budget]
```

## 10. 未完成与风险

| 项 | 说明 |
| --- | --- |
| 子智能体不调用模型 | 有意为之（避免无意义模型调用）；若后续需要「专业 Agent 自行组织局部结论」，需按需开启并计入预算 |
| 真实模型偶发失败 | 本轮真实基准中出现 1 次结构化返回失败（整轮 `处理失败`），属模型侧不稳定，已有兜底重试与错误收敛 |
| 子任务粒度 | 按「同一智能体连续步骤」切分；跨域交替较多时会产生多个串行子任务，展示更细但不会并行加速 |
| 失败重试策略 | 子任务失败后不再单独重试该智能体，仍按整轮有界修复（只读、幂等、暂时性失败）处理 |
| 多 Worker 压测 | 会话锁与预算语义已在单进程 + 真实库验证；多 Worker 并发压测留待 P10.2 |

## 11. 验收结论

- 阶段一至五全部落地，均为实际代码；未引入新依赖，未改业务规则、审批流与权限体系。
- 简单任务保持 0–1 次模型调用且不产生子任务；跨域任务真实委派并可并行/串行协作。
- 首个有效事件 8–10ms（目标 ≤500ms）；核心工具最差 P95 135ms（目标 ≤300ms）；
  SSE 与落库一致；权限、部门、周期、会话上下文严格隔离；预算父子共享。
- 后端 132 项单测 + 7 项真实 PostgreSQL 集成测试、前端 99 项单测与类型检查全部通过。
- 代码未提交、未推送，等待审核。
