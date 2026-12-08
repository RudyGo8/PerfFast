# P5.1 现状审计：PerfFast AI 底座

> 基线：`feature` 分支，`VERSION=1.0.4`，含工作区未提交改动（Skills、菜单退休迁移、指标库页面）。
> 审计方式：逐文件阅读 + 运行既有基准脚本（`backend/scripts/bench_agent.py`）+ 依赖版本实测。
> 范围：只读审计，本阶段不改动任何业务链路。

## 1. 现有分层与规模

| 层 | 目录 | 文件数 | 行数 | 职责 |
| --- | --- | --- | --- | --- |
| 通用执行框架 | `backend/app/modules/ai/harness/` | 21 | 3 483 | 上下文/预算、意图、规划、执行、证据、审批、Checkpoint、任务队列、工具网关、Skills |
| 应用运行时 | `backend/app/modules/ai/agent/` | 10 | 1 364 | 会话与消息、Runner、SSE、持久任务 API、模型/Prompt 装载 |
| RAG | `backend/app/modules/ai/rag/` | 8 | 716 | 分块、嵌入、pgvector 混合检索、文档管理 |
| AI 配置 | `backend/app/modules/ai/config/` | 6 | 665 | 模型接入配置、Prompt 模板 |
| 绩效业务工具 | `backend/app/modules/perf/ai_tools/` | 4 | 730 | 11 个只读业务工具 + 事实提取器 |
| 指标 AI | `backend/app/modules/perf/index_ai/` | 5 | 1 508 | 指标推荐、草稿生成、语义查重、质量检查 |
| 前端交互 | `frontend/web/src/components/ai-agent/` + `api/module_ai/` + `store/modules/agent.store.ts` | 16 | 3 919 | 悬浮助手、对话内核、SSE 解析、过程/结果渲染 |

执行形状：`plan → execute（DAG 批次并行）→ verify → repair（限次）→ synthesize`，
由 `backend/app/modules/ai/harness/runtime.py:328` 的 `build_planned_workflow` 编译。

## 2. 已具备能力（实测确认）

| 能力 | 实现位置 | 状态 |
| --- | --- | --- |
| 身份与预算绑定执行 | `harness/contracts.py:33-166` | 完整：`Principal` 只来自登录会话，`Budget` 锁保护 + Token 预留/结算 |
| 任务恢复期重新鉴权 | `harness/policy.py:15-32` | 完整：按 user_id 重算权限，不信任快照 |
| 意图识别（规则 + 结构化模型） | `harness/intent.py:114-199` | 完整：实体回查原文、缺项强制澄清 |
| 有界计划（依赖/绑定/冻结参数） | `harness/planning.py:68-167` | 完整：拒绝伪造状态、越权工具、越界实体 |
| DAG 并行执行与跳过传播 | `harness/runtime.py:551-612` | 完整：`AI_HARNESS_TOOL_MAX_CONCURRENCY` 限流 |
| 有界修复 | `harness/runtime.py:254-278,640-654` | 仅 `transient` + 只读幂等 + 限次 |
| 证据册（事实/来源/版本核验） | `harness/evidence.py:130-382` | 完整：来源域、批次、时点、版本冲突 |
| 知识引用核验 | `harness/evidence.py:228-290` | 完整：文件名/页码/原文冲突检测 |
| 工具网关（权限/冻结/审批/超时） | `harness/tools/gateway.py:30-138` | 完整：副作用工具强制幂等键 + 审批 |
| 审批记录校验 | `harness/approval.py:35-84` | 框架完整，业务侧尚无副作用工具接入 |
| 持久任务队列（租约 + fencing） | `harness/tasks.py:36-359` | 完整：代次校验、抢占防护、终态保留 |
| LangGraph Checkpoint | `harness/checkpoint.py:46-66` | 仅 PostgreSQL，显式迁移 |
| SSE 流式 + 心跳 + 取消 | `agent/runner.py:197-251` | 完整：队列 100、空闲 ping、断开取消生产者 |
| 流式与落库一致性 | `harness/runtime.py:656-715` | 完整：`content_replace` 兜底，基准全部 `stream_equals_persisted=true` |
| 前端 rAF 合并渲染 | `store/modules/agent.store.ts:251-272` | 完整 |
| RAG 混合检索（向量 + 稀疏） | `rag/store.py:127-197` | 完整，父块回填 |
| 指标语义查重 | `perf/index_ai/semantic.py` | 已实现（P4.2.2） |
| 业务数据范围 | `perf/org/scope.py:471-518` | 完整：身份切换、周期映射、请求级缓存 |

## 3. 缺口（按目标阶段）

| 缺口 | 影响阶段 | 证据 |
| --- | --- | --- |
| 无真实子智能体委派：`agent_role` 只写 Trace 与展示，执行仍是同一模型同一上下文 | P5.3 | `harness/tools/registry.py:50-51`、`harness/runtime.py:441-442,463-466` |
| 无 Agent Registry / Skill Registry：Skill 是静态 Markdown，只在计划后按工具匹配注入提示词 | P5.3 | `harness/skills.py:13-46`、`harness/runtime.py:437-440` |
| 无 Memory 服务：跨轮只有 `session.context.pending/last_intent` | P10.1 | `agent/service.py:145-157` |
| 无文档解析：RAG 只接收纯文本 | P7.2 | `rag/service.py:34-83` |
| 无结构化卡片契约：前端从 `evidence.items` 反推卡片/表格/折线 | P5.2 | `AgentResultRenderer.vue:79-199` |
| 无外部可观测：Trace 仅存 `ai_agent_message.extra` | P10.2 | `agent/service.py:129-144` |
| 首个事件在意图模型返回后才下发 | P5.2 | `harness/runtime.py:358-366`，见 §4 |
| 审批闭环无 UI：`waiting_approval` 只有状态文案 | P5.2/P7 | `views/module_ai/task/index.vue:64-72` |
| 单会话互斥仅进程内，多副本部署存在并发窗口 | P5.2 | `agent/service.py:33`、`agent/service.py:169-177` |

## 4. 实测基线

运行方式（不触碰真实业务库，工具返回合成载荷）：

```bash
cd backend
ENVIRONMENT=dev .venv/bin/python scripts/bench_agent.py --model fake  --tag baseline
ENVIRONMENT=dev .venv/bin/python scripts/bench_agent.py --model real  --tag real-baseline
```

脚本化模型（衡量编排开销，不含模型时延）：

| 用例 | 首事件 ms | 首正文 ms | 总耗时 ms | 模型调用 | 工具调用 | 流式=落库 |
| --- | --- | --- | --- | --- | --- | --- |
| simple_org | 18 | 21 | 26 | 1 | 1 | ✓ |
| simple_contract | 12 | 15 | 19 | 1 | 1 | ✓ |
| general | 13 | 13 | 17 | 2 | 0 | ✓ |
| clarify | 12 | 12 | 16 | 1 | 0 | ✓ |
| complex_parallel | 13 | 17 | 23 | 3 | 3 | ✓ |
| knowledge | 12 | 15 | 20 | 2 | 1 | ✓ |
| multi_turn（2 轮） | 12/12 | 15/15 | 20/19 | 1/1 | 1/1 | ✓ |

结论：

1. **编排本身不是瓶颈**：全流程开销 12–26ms，真实场景时延由模型调用主导。
2. **首事件语义有缺陷**：基准中首事件 12–18ms 是脚本化模型的结果；真实模型下首个 `intent` 事件必须等一次结构化模型调用返回，无法满足「首个有效状态事件 ≤500ms」。需要把「已受理」事件前移到任何模型调用之前。
3. **简单任务仍有 2 次模型调用**：`general` 路径 = 意图分类 + 正文生成，与「简单任务 0–1 次」目标不符；问候类可用规则快路径直接回答。
4. **空结果是有效结果，但被当失败**：`knowledge` 用例 0 命中时 `search_knowledge` 被判 `missing_data`，整轮 `outcome=failed`、`verification=insufficient`。`harness/runtime.py:488-489` 把所有 `empty/not_found/unavailable` 一律归为缺数据，检索类工具应区分「无命中」与「缺数据」。

真实模型基线（DashScope OpenAI 兼容 `glm-5.3`，`--model real` 同名用例，合成工具载荷）：

| 用例 | 首事件 ms | 首正文 ms | 总耗时 ms | 模型调用 | 工具调用 | 事件序（前段） | 结果 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| simple_org | 3 510 | 3 513 | 3 521 | 1 | 1 | intent → plan → step… | completed / verified |
| general | 1 446 | 6 517 | 7 634 | 2 | 0 | intent → content | general |
| complex_parallel | 15 020 | 42 247 | 44 150 | 3 | 3 | **ping** → intent → skills → plan … | completed / verified |
| knowledge | 6 276 | 10 425 | 12 270 | 2 | 1 | intent → skills → plan … content → **content_replace** | failed / insufficient |

关键结论（这是 P5.2 的主要改造依据）：

1. **首个有效事件的实测最差值是目标的 30 倍**：`complex_parallel` 在 15s 内只有一次心跳 `ping`，
   因为 `intent`（模型分类）与 `plan`（模型提案）两次调用都完成之前不发送任何事件。
   目标是 ≤500ms，必须把「已受理 / 正在识别意图」前移到模型调用之前。
2. **简单业务问答 1 次模型调用**（`simple_org` 走确定性 `simple_answer`，不调模型组织语言），
   这部分已达标；但 `general` 仍需 2 次（分类 + 生成），规则快路径可省一次。
3. **空检索结果被判为失败**：`knowledge` 用例 0 命中 → `search_knowledge` 标 `missing_data`
   → `outcome=failed`。同时该轮触发了 `content_replace`：模型正文含证据外数值，
   被服务端确定性文本整体替换——保险机制生效，但用户会看到正文「跳变」，需要在协议层
   提前约束（先给结构化事实，再给措辞）。
4. **时延全部由模型调用主导**：编排开销 12–26ms，模型单次结构化调用 1.4–15s。因此优化重点
   是「减少模型调用次数 + 提前下发事件」，而不是优化 Python 执行路径。

> 注：仓库内 `scripts/bench_agent.py --model real` 当前不可用——临时 SQLite 只建了会话两张表，
> `load_chat_model` 查询 `ai_model_config` 时报表不存在。上述真实数据由 `/tmp` 下的临时脚本
> 复用同一 `run_turn` 链路并注入 `build_model()` 得到，未修改仓库文件。该脚本缺陷留待 P5.2 一并修。

## 5. 环境与依赖实测

| 包 | 声明约束 | 实测安装版本 |
| --- | --- | --- |
| langgraph | `>=0.2.31` | 1.2.22 |
| langchain | `>=0.2.14` | 1.5.0 |
| langchain-core | `>=0.2.14` | 1.8.1 |
| langchain-openai | `>=0.2.0` | 1.8.0 |
| langchain-mcp-adapters | `>=0.3.2` | 0.3.2 |
| langgraph-checkpoint-postgres | `>=3.0,<4` | 3.2.1 |
| pgvector | `>=0.4.2` | 0.5.1 |

要点：声明约束过宽（`>=0.2.x`），实际已运行在 LangChain/LangGraph 1.x 之上。任何新增依赖必须先核对 1.x 兼容性，并把约束收紧到已测版本区间。

### 5.1 资源与并发隐患

| 编号 | 隐患 | 证据 | 影响 |
| --- | --- | --- | --- |
| H-1 | 嵌入调用绕过任务预算：自带 httpx 客户端、60s 超时，不走 `budgeted_call` | `rag/embedding.py:17-27,59` | 知识检索可长时间占用外部调用配额，不计入 `Budget.max_models/max_seconds` |
| H-2 | 单会话互斥只在进程内生效 | `agent/service.py:33,169-177` | 多副本部署时同一会话可能并发执行，历史与澄清状态被覆盖 |
| H-3 | 基准脚本真模型路径不可用 | `scripts/bench_agent.py:254-259` | 临时库缺 `ai_model_config`，`--model real` 直接报错 |

## 6. 结论

现有底座在**安全性与确定性**上已超出多数同类实现：身份重载、预算预留结算、计划冻结、证据核验、fencing 任务队列、流式落库一致性全部到位且可测。
真正缺的是**多智能体的分工与上下文隔离**、**业务侧的结构化产物（卡片/简报/数据证据）**、以及**记忆与文档两条数据通路**，不是重写执行框架。

因此 P5.2–P10 的实施原则确定为：**在现有 Harness 上增量扩展，不新建第二套 Runtime**。
