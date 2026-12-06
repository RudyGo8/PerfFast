# AI 底座迁移 P1：通用 Agent Harness 能力补齐

> 基线：PerfFast `fabc617`；参考：SopFast `feature@da5fd07`。
> 范围：仅 P1（意图识别、任务规划、执行编排、证据验证、失败修复、Tool Gateway）。
> P2–P4 未实施。

## 1. 目标与边界

P1 只做「通用执行框架」：把 SopFast 中与 S&OP 业务无关的机制迁移到
`backend/app/modules/ai/harness/`，业务差异全部通过注册与声明接入。

- 不引入 Agno，不恢复已下线的聊天栈。
- 不新增公共中间层，复用现有 `contracts` / `middleware` / `tasks` / `worker` / `approval` / `checkpoint` / `tools`。
- 不修改绩效业务模块（`app/modules/perf/*`），不改 ORM，不新增迁移。
- 业务模块不 import Harness 之外的新依赖；Harness 不 import 任何业务模块（有测试守护）。

## 2. 架构差异

| 维度 | PerfFast `fabc617` | SopFast `da5fd07` | P1 落地后 |
| --- | --- | --- | --- |
| 意图识别 | 无 | `agent/intent.py`：`QueryIntent` + 规则快路径 + LLM 结构化分类 + SPU 回查 | `harness/intent.py`：`IntentDecision` + `IntentRule` + `IntentRouter`；实体回查与编码恢复通用化 |
| 任务规划 | 无（只有线性步骤清单） | `harness/planning.py`：`Plan/Step`、依赖校验、参数冻结、模型提案 | `harness/planning.py`：同构契约；业务字段改由 `ToolSpec.scope_keys/entity_keys` 声明 |
| 执行编排 | `plan → execute → verify → synthesize` 线性执行 | `runtime.py`：DAG 批次调度、绑定、SSE 事件、证据册复用 | 新增 `build_planned_workflow` / `run_planned_agent`：DAG + 绑定 + 事件，保留原简单工作流 |
| 证据验证 | 仅检查「有工具结果但无证据」 | `harness/evidence.py`：事实提取、来源/批次/时点、版本冲突、知识引用 | `harness/evidence.py`：通用 `EvidenceBook`；业务指标路径改由 `register_evidence_extractor` 注册 |
| 失败修复 | 无 | `runtime.repair_node` + `repairable()`：暂时性失败限次重试 | 新增 `repair_node` + `step_repairable`；按 `StepError` 分类与工具只读/幂等属性判定 |
| Tool Gateway | 白名单/权限/冻结/审批/超时 | 额外做返回范围复核、集中 `authorized_tool_names` | 现有网关增加 `result_scope_keys` 返回校验与 `authorized_names()`；读写工具准入规则统一 |

## 3. 迁移清单

### 3.1 新增文件

| 文件 | 内容 |
| --- | --- |
| `backend/app/modules/ai/harness/intent.py` | `IntentDecision`、`IntentRule`、`IntentRouter`、`clarification_message`；规则优先、模型兜底、实体/缺项校验 |
| `backend/app/modules/ai/harness/planning.py` | `Step`、`Plan`、`ResultBinding`、`validate_plan`、`propose_plan`；依赖、授权、实体、冻结参数、绑定与必需覆盖校验 |
| `backend/app/modules/ai/harness/evidence.py` | `Fact`、`Claim`、`Evidence`、`EvidenceBook`、`register_evidence_extractor`；来源/版本核验、结论核验、知识引用 |
| `backend/tests/test_ai_harness_planned.py` | P1 增量测试（23 例） |
| `docs/ai/harness-migration-p1.md` | 本文档 |

### 3.2 修改文件

| 文件 | 变更 |
| --- | --- |
| `harness/runtime.py` | 新增 `PlannedState`、`evidence_expired`、`step_repairable`、`execution_outcome`、`build_planned_workflow`、`run_planned_agent`；原 `run_agent` 行为不变 |
| `harness/contracts.py` | `RunContext` 增加 `evidence_book` 单轮缓存 |
| `harness/tools/registry.py` | `ToolSpec` 增加 `entity_keys`、`result_scope_keys`；新增 `authorized_names()`；`register_tool` 透传新字段 |
| `harness/tools/gateway.py` | 返回结果按 `result_scope_keys` 复核，越界结果替换为错误；新增 `registry` 只读属性 |
| `harness/__init__.py` | 导出 P1 公共 API |
| `app/config/setting.py` | 新增 `AI_HARNESS_EVIDENCE_TTL_SECONDS`、`AI_HARNESS_REPAIR_MAX_ATTEMPTS` |
| `backend/env/.env.example` | 补充上述配置项注释 |

### 3.3 复用而非重建

- 身份、预算、上下文、审批、Checkpoint、任务队列、MCP 适配全部沿用现有实现。
- 模型调用继续走 `middleware.budgeted_call`，Token 预留/结算与上下文预算不另建一套。
- 工具执行继续走 `ToolGateway`，新能力只增加声明式字段与返回复核。
- 简单工作流 `run_agent` 与持久任务 `worker` 未改动语义，避免影响既有调用方。

## 4. 解耦方式

| SopFast 业务耦合 | P1 通用机制 |
| --- | --- |
| `QueryIntent` 固定枚举 SPU/渠道/预测目标 | `IntentDecision` 基础字段 + 业务可继承；`IntentRule` 注册业务快路径 |
| SPU 必须出现在用户原文 | 实体统一回查原文/历史/上下文；可选 `entity_pattern` 从本轮恢复编码 |
| `Step.arguments` 中的 SPU 校验 | `ToolSpec.entity_keys` 声明对象参数，计划不得超出意图已确认对象 |
| `freeze_arguments` 按工具类型硬编码字段 | `ToolSpec.scope_keys` 声明冻结参数，冲突即拒绝 |
| `result_matches_scope` 按业务域逐工具判断 | `ToolSpec.result_scope_keys` 声明返回范围，网关统一复核 |
| 证据提取按 SPU/指标路径递归 | `register_evidence_extractor(tool_name)` 返回 `Fact`；未登记工具不产生证据 |
| 版本字段固定为 run_id/analysis_id 等 | `EvidenceBook(version_fields=...)` 可配置；冲突按对象+截止日+分组核验 |
| 规划提示词写死 SOP 业务规则 | `propose_plan(prompt=...)` 可覆盖；默认只约束依赖、授权与冻结条件 |

## 5. 公共 API 摘要

```python
from app.modules.ai.harness import (
    IntentRouter, IntentDecision, IntentRule, clarification_message,
    Plan, Step, ResultBinding, validate_plan, propose_plan,
    Fact, Claim, EvidenceBook, register_evidence_extractor,
    build_planned_workflow, run_planned_agent,
)

router = IntentRouter().add_rule("greeting", matcher, decider)
plan = await propose_plan(model, question=q, registry=registry,
                          allowed_tools=allowed, scope=scope)
result = await run_planned_agent(
    q, model=model, gateway=gateway, intent_router=router,
    plan_provider=None, scope=scope,
)
# result: answer / plan / evidence / verification / outcome / repair_count / trace / budget
```

工作流形状：`plan → execute（DAG 批次）→ verify → repair（限次）→ synthesize`；
`verify` 判定 `completed / partial / failed / repair`，只有 `transient` 失败且工具只读幂等时进入修复。

## 6. 测试结果

执行时间：2026-12-06。

```text
# AI 模块单元测试（SQLite，默认模式）
tests/test_ai_harness.py            26 passed
tests/test_ai_harness_planned.py    25 passed
tests/test_ai_config.py + test_ai_config_api.py + test_ai_rag.py  21 passed
合计：72 passed in 252.49s

# AI 集成测试（真实 PostgreSQL，隔离克隆库 perf_ai_verify，跑完已删除）
AI_INTEGRATION_PG=1 DATABASE_NAME=perf_ai_verify pytest tests/test_ai_integration.py -q
2 passed in 1.03s

# Lint（仅改动文件）
ruff check --no-fix <P1 改动文件>  → All checks passed
```

覆盖点：

- 意图：规则快路径、模型分类、猜测实体丢弃、原文编码恢复、缺项澄清。
- 规划：未授权工具、乱序依赖、冻结范围冲突、实体越界、伪造执行状态、绑定参数写死、必需工具遗漏。
- 证据：事实提取与核验、数值不符、来源缺失、版本冲突、知识引用缺文件名/原文。
- 网关：返回范围不符作废、读写工具准入。
- 编排：依赖顺序执行、绑定取值、`transient` 失败一次修复后完成、澄清与通用问答不调用工具。
- 解耦：Harness 源码不包含 `app.modules.perf` / `app.modules.sop` / `app.modules.ai.chat` 引用。

## 7. 未纳入 P1（P2–P4 待办）

1. **P2 会话与任务接入**：`dialogue_state` 澄清态持久化、`worker` 改用计划工作流、任务 API 输出计划/证据/修复轨迹。
2. **P3 知识与展示**：RAG 运行时接入证据册、`grounded_language` 逐句绑定、`presentation`/`answer_composer` 通用化、技能与子 Agent 委派。
3. **P4 业务适配**：绩效/S&OP 业务工具与证据提取器落地；届时只注册，不修改 Harness 内核。
4. 计划工作流暂不支持 `interrupt` 审批节点；有副作用工具仍由网关拒绝（需审批记录），接入方式随 P2 任务恢复一起设计。

## 8. 风险与约束

- `Plan` 的 `max_length` 在导入时读取 `AI_HARNESS_MAX_STEPS`，运行期修改配置不会改变已编译的模型约束；调整上限需重启。
- 计划工作流默认不做跨轮缓存：每轮执行重建证据册；恢复任务的证据 TTL 由 `AI_HARNESS_EVIDENCE_TTL_SECONDS` 控制。
- `result_scope_keys` 只在工具返回 `ok/partial/empty` 且带 `scope` 时生效；未声明的工具不受影响。
