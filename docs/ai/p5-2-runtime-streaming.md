# P5.2 Agent Runtime 工程化与流式交互优化

> 基线：`feature`，P5.1 审计与契约（`p5-1-audit.md`、`p5-1-architecture.md`）。
> 范围：只实施 P5.2；未建设多智能体（P5.3）、未改业务规则与审批流。
> 运行时仍是 LangGraph + 自研 Harness，未引入任何新依赖。

## 1. 缺陷修复清单

| # | 缺陷 | 修复方式 | 位置 |
| --- | --- | --- | --- |
| 1 | 快路径不校验必需工具覆盖，可能少查 | `plan_from_tools` 接收 `required_tools`，遗漏即抛错并退回完整规划 | `harness/planning.py`、`harness/runtime.py` |
| 2 | 快路径忽略意图参数，实体越界不会被发现 | 按工具 `args_schema` 过滤意图参数写入步骤，再走 `validate_plan` 的实体/冻结校验 | `harness/planning.py` |
| 3 | Skills 部分授权时 `load` 抛异常，整轮合法查询失败 | `for_tools(tools, allowed)` 只选「声明工具全部获准」的 Skill；显式 `load` 仍严格报错 | `harness/skills.py` |
| 4 | 数值核验用字符串包含，`10` 会被 `100` 判为可信 | 改为按边界抽取数值 + `Decimal` 归一化后比较集合 | `harness/runtime.py` |
| 5 | 空检索结果被判 `missing_data`，整轮 `outcome=failed` | `classify_payload` 区分：`empty/not_found` = 合法空结果；`unavailable` = 暂时性失败；`error` 按类型归类 | `harness/runtime.py` |
| 6 | 空结果时用户看到的是通用「证据不足」，而不是「没查到」 | 综合阶段追加确定性说明「本次查询已成功执行，但没有命中任何记录：X」 | `harness/runtime.py` |
| 7 | 真实模型基准脚本不可用（临时库缺配置表） | 建配置表 + 每次重建临时库，避免旧结构复用 | `scripts/bench_agent.py` |
| 8 | 寒暄/能力询问要付两次模型调用 | 新增确定性意图规则（问候、致谢、能力询问），意图 0 次模型调用 | `agent/rules.py` |

## 2. 执行与并发治理

| 项 | 实现 |
| --- | --- |
| 数据库级会话互斥 | `ai_agent_session.lock_token / lock_expires_at`；`AgentSessionLock` 用单条条件 `UPDATE` 原子抢占，独立短事务，不持有长连接；进程崩溃按 TTL（默认 600s）自动释放 |
| 交互式与后台任务共用同一把锁 | `AgentChatService.chat/stream` 与 `agent/worker.run_agent_task` 都先抢锁；抢不到分别返回 409 / 忙碌帧 / 任务失败待重试 |
| 嵌入调用纳入预算与超时 | `RAG_EMBEDDING_TIMEOUT_SECONDS`（默认 20s）+ 每批 `budget.consume("models")` 与租约续期；不再有绕过任务的 60s 外部等待 |
| 取消与资源释放 | 流式生产者在客户端断开时取消；锁释放走 `release_safely`，释放失败按 TTL 兜底；面板与队列均在 `finally` 收尾 |
| 不长期占用业务连接 | 流式路径每段落库用短事务；模型配置装载已移到 `accepted` 之后，首事件不再受配置查询影响 |

## 3. SSE 协议 v2

新增事件（全部可被旧客户端忽略）：

| type | 字段 | 时机 |
| --- | --- | --- |
| `accepted` | `session_id` | 会话校验与加锁通过后，**任何模型配置读取与模型调用之前** |
| `stage` | `stage`、`status`、`progress/plan_mode/verification_status/grounding` | intent/plan/execute/verify/synthesize 各阶段起止 |
| `artifact` | `artifact` | 结构化产物就绪，先于正文下发 |

保留事件：`intent`、`skills`、`plan`、`step`、`tool`、`agent`、`evidence`、`content`、`content_replace`、`error`、`done`、心跳 `ping`。

语义修正（禁止模拟智能体）：

- `agent` 事件只代表**真实执行主体**。本阶段没有专业子智能体，因此只有 `agent="manager"` 的起止事件；
- 计划与步骤中的归属字段由 `agent` 改为 `domain`（工具所属业务域），只用于展示，不代表已启动智能体；
- 前端 `agent` 事件不再并入步骤列表冒充专业智能体执行。

背压：队列满时先丢弃最旧的过程事件并保留最新阶段状态，正文分片不受影响。

## 4. Artifact 契约

`backend/app/modules/ai/harness/artifact.py`：

- 7 种类型：`metric_cards`、`table`、`line_chart`、`bar_chart`、`checklist`、`brief`、`evidence_list`；
- 载荷为严格模型（`extra="forbid"`、禁止 NaN/Inf、列 key 唯一、系列长度与分类一致、`total_count ≥ rows`）；
- 统一结构：`artifact_id / type / title / status / data / evidence_ids / version`；
- `build_from_evidence(book)` 只采纳 `verified` / `partial` 事实，生成指标卡、明细表、趋势/对比图与证据清单；
- `build_checklist`、`build_brief` 供 P7.3/P7.4 使用，本阶段只提供契约与单测。

前端 `AgentArtifacts.vue` 只做渲染与坐标装配，不做任何业务计算；`AgentResultRenderer` 在有后端产物时不再从 evidence 反推卡片，避免重复展示。

## 5. 性能对比

首个有效事件（真实模型 `glm-5.3`，脚本化链路 + 合成工具数据）：

| 用例 | P5.1 | P5.2 | 说明 |
| --- | --- | --- | --- |
| simple_org | 3 510ms | **7ms** | `accepted` 前移，配置装载后置 |
| general | 1 446ms | **8ms** | 寒暄/能力询问走规则，意图 0 次模型调用 |
| complex_parallel | 15 020ms | **7ms** | 之前 15s 内只有心跳 |
| knowledge | 6 276ms | **8ms** | — |

模型调用次数（脚本化模型基准）：

| 用例 | P5.1 | P5.2 |
| --- | --- | --- |
| general | 2 | **1** |
| 其余用例 | 1–3 | 不变 |

核心业务工具 P95（真实 PostgreSQL，dev 库，每个工具 7 次，只读）：

| 工具 | P50 | P95 |
| --- | --- | --- |
| perf_query_periods | 5ms | 6ms |
| perf_query_org | 8ms | 8ms |
| perf_query_users | 12ms | 13ms |
| perf_query_indexes | 8ms | 11ms |
| perf_query_contracts | 15ms | 16ms |
| perf_query_strategy | 20ms | 25ms |
| perf_query_reviews | 14ms | 15ms |
| perf_query_summary | 11ms | 12ms |
| perf_query_inbox | 10ms | 15ms |

最差 P95 = **25ms**，目标 300ms。流式与落库一致性在全部基准用例中保持 `true`。

## 6. 测试结果

```text
# 后端（SQLite 单测）
tests/test_ai_harness_planned.py   41 passed
tests/test_ai_agent_runtime.py     11 passed
tests/test_ai_session_lock.py       3 passed
tests/test_ai_artifact.py           7 passed
tests/test_ai_harness.py           25 passed
tests/test_ai_harness_worker.py + test_perf_ai_tools + test_ai_rag + test_ai_config + test_perf_index_ai
                                   40 passed

# 前端
pnpm ts:check                     通过
vitest（agent.store / result-renderer / agent-sse） 13 passed
eslint / prettier（改动文件）      通过
```

覆盖点：快路径必需工具与实体回退、Skills 部分授权、数值边界误判、空结果语义、产物类型校验、会话锁互斥/过期接管/错误令牌、`accepted` 首帧、阶段顺序、产物事件与落库。

## 7. 数据库变更

- 新增迁移 `20261221_ai_session_lock`：`ai_agent_session` 增加 `lock_token`、`lock_expires_at`（可空）。
- 已在 dev PostgreSQL（`perf_fast`）执行 `upgrade`，迁移前核对过库版本正好是本迁移的父节点；
  真实库验证：抢占成功、第二次阻塞、释放后可再抢、过期可接管、释放后字段归零，验证行已清理。

## 8. 未完成与风险

| 项 | 说明 |
| --- | --- |
| 模型单次调用仍慢 | 实测单次结构化调用 1.4–28s；`accepted` 与阶段事件只能改善感知，不能缩短真实耗时 |
| 澄清路径等待长 | 澄清文案依赖意图模型返回，慢模型下仍会出现长时间无正文（有心跳与阶段事件） |
| 子智能体未实现 | 本阶段 `agent` 事件只有 manager；专业分工在 P5.3 |
| `checklist`/`brief` 未接线 | 契约与构建器已就绪，等 P7 业务规则 |
| 持久任务锁竞争 | 任务与交互式对话抢同一把锁，冲突时任务直接失败待重试，未做排队 |
| 无 PostgreSQL 多进程实测 | 锁语义已在单进程 + 真实库验证；多 Worker 并发压测留待 P10.2 |

## 9. 验收结论

- 任务 1–5 全部落地，无新增第三方依赖，未改业务规则、审批流与权限体系。
- 关键指标：首事件 7–8ms（目标 ≤500ms）、简单问答 1 次模型调用（目标 0–1）、工具 P95 25ms（目标 ≤300ms）、流式落库一致性 100%。
- 代码已通过后端单测、前端类型检查与单测、改动文件 lint；迁移已在 dev PostgreSQL 实际执行并验证。
- 未提交、未推送，等待审核。
