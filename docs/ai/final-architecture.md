# PerfFast AI 最终技术架构（P1–P10.5）

> 以当前源码注册表为准，不沿用过期统计。
> 统计口径（2026-12-09）：**7 个 AgentSpec（智识、智标、智约、智评、智析、智数、智导）+ Manager 智汇**，
> **40 个只读工具**（1 个知识库工具 + 39 个绩效业务工具），**13 个 Skill**。
> 业务对话面向用户呈现 7 个角色（智汇 + 六专业）；智识是知识检索执行主体，在 Trace 中按真实委派展示。

## 1. 分层架构

```
┌──────────────────────────────────────────────────────────────────────┐
│ 前端（Vue3 + Element Plus）                                          │
│ 统一问答页 / 全局悬浮助手 / 工作台 / 指标·合约·评价·分析·数据中心 AI │
│ AgentChatCore · AgentFloatingWindow · AgentTrace · AgentArtifacts     │
│ Pinia agent.store（会话、SSE、旧请求隔离、快捷提问）                  │
└───────────────────────────────┬──────────────────────────────────────┘
                                │ HTTPS / SSE（POST /ai/agent/chat/stream）
┌───────────────────────────────▼──────────────────────────────────────┐
│ API 层（FastAPI）                                                    │
│ /ai/agent：会话、流式对话、快捷提问、持久任务                        │
│ /ai/memory：候选、确认、纠正、撤销、删除、治理统计                   │
│ /ai/rag：知识库文档与检索；/ai/config：模型与提示词配置              │
│ AuthPermission + db_getter + OperationLogRoute                       │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────┐
│ 应用编排层                                                           │
│ AgentSessionService / AgentChatService / AgentRunner / Agent worker   │
│ 会话锁、身份快照、历史、Trace 汇总、消息落库、候选记忆提取           │
└───────────────────────────────┬──────────────────────────────────────┘
                                │
┌───────────────────────────────▼──────────────────────────────────────┐
│ Agent Harness（LangGraph StateGraph，唯一执行框架）                  │
│ intent → plan → execute → verify ⇄ repair → synthesize               │
│ IntentRouter · Planning · Agents/SubTask · Skills · Context Budget    │
│ ToolGateway（白名单→权限→参数冻结→审批→预算→超时）                    │
│ EvidenceBook · Artifact · RulePack · Trace · Checkpoint · TaskStore   │
└───────┬─────────────────┬──────────────────┬─────────────────────────┘
        │                 │                  │
┌───────▼──────┐  ┌───────▼───────┐  ┌───────▼────────────────────────┐
│ 业务工具层   │  │ 记忆 / RAG    │  │ 业务服务层                     │
│ 39 个 perf_* │  │ ai_memory     │  │ IndexLibraryService            │
│ 1 个 search_ │  │ MemoryManager │  │ ContractService                │
│ knowledge    │  │ VectorStore   │  │ ReviewService / Workflow       │
│ 只读         │  │ Embedding     │  │ AnalyticsAiService / DataCenter│
└───────┬──────┘  └───────┬───────┘  └───────┬────────────────────────┘
        │                 │                  │
┌───────▼─────────────────▼──────────────────▼────────────────────────┐
│ PostgreSQL 18（业务表 + ai_* + ai_agent_checkpoint schema）          │
│ Redis（会话锁、登录态、缓存）                                         │
└──────────────────────────────────────────────────────────────────────┘
```

## 2. 智能体职责（源码注册）

| AgentSpec | 展示名 | 工具数 | 工具域 | 权限 | Skills |
| --- | --- | --- | --- | --- | --- |
| `knowledge` | 智识 | 1 | `search_knowledge`：制度/文档原文 | `module_ai:rag:query` | knowledge-query |
| `index` | 智标 | 8 | 指标检索/详情/语义检索/查重/推荐/质量/影响/健康度 | `module_perf:index:query` | index-management、metric-governance |
| `contract` | 智约 | 6 | 合约查询/详情/上下文/RulePack 审查/简报/版本对比 | `module_perf:contract:query` | contract-analysis、contract-governance |
| `evaluation` | 智评 | 8 | 评价查询/汇总/上下文/证据/自评草稿/初审/差异/简报 | `module_perf:review:query` | performance-review、evaluation-governance |
| `analytics` | 智析 | 6 | 战略跟踪/概览/趋势/贡献/风险/确定性报告 | `module_perf:review:query` | strategy-analysis、performance-analysis |
| `data` | 智数 | 10 | 周期/组织/用户/待办/数据质量/覆盖/需求建议/受控查询/口径 | 无统一必需权限；工具按 `any_permissions` 或服务层校验 | data-query、todo-assistant、data-governance |
| `navigator` | 智导 | 1 | `perf_navigate`：按真实菜单与权限返回站内路由 | `module_ai:agent:query` | navigation |
| Manager | 智汇 | — | 意图、规划、调度、汇总；不独占业务工具 | 登录身份 | — |

约束：

- 工具归属唯一，同一工具不能属于两个 Agent；没有可用工具的域不注册空壳 Agent。
- 专业 Agent 不额外调用模型：执行确定性工具步骤 + 证据提取，口径由 Skill 正文表达。
- 子 Agent 独立 `RunContext`，工具白名单取交集，继承身份、冻结范围与共享 `Budget`；不继承记忆正文与证据册。
- 委派深度受 `AI_HARNESS_MAX_DEPTH` 限制，禁止递归委派。

## 3. 自适应执行 L0–L3

| 级别 | 判定 | 模型调用 | 执行 |
| --- | --- | --- | --- |
| L0 | 规则意图 + 快速计划 + 单域只读 | 0 次意图/计划；事实完整时 0 次回答 | Manager 直接执行工具，确定性回答 |
| L1 | 通用问答/澄清或单智能体 | 规则未命中 1 次意图；组织语言 1 次回答 | 单 Agent 计划 |
| L2 | ≥2 专业智能体或步骤有依赖 | 1 次回答（委派不增加模型调用） | 有界并行步骤 DAG + 真实子任务 |
| L3 | `complex_task=true` 或持久任务/依赖计划 | 计划模型 + 回答模型 | 模型规划，按需 Checkpoint/持久任务 |

分级只影响路由与观测，不降低授权、实体、参数与冻结范围校验。简单问题不强制 Planner、不强制多智能体。

## 4. 多智能体协作

| 能力 | 实现 |
| --- | --- |
| 任务拆解 | `dispatch_plan` 按工具归属把计划拆成 `SubTask`；同 Agent 连续步骤合并，交替步骤串行 |
| 依赖串行 | 仅依赖全部 `completed` 的步骤进入 ready；依赖失败则 `skipped` |
| 独立并行 | 同批 ready 步骤 `asyncio.gather`，受 `AI_HARNESS_TOOL_MAX_CONCURRENCY` 限制 |
| 局部失败 | 单步骤异常转 `invalid_result/transient`；其他智能体结果保留，整轮如实 `partial/failed` |
| 共享预算 | 父子共用同一个 `Budget`；模型、工具、步数、Token、时长统一扣减 |
| 去重 | 只读、幂等、无审批步骤按「工具名 + 已解析参数」签名；已完成结果直接复用 |
| 结果收敛 | 每个 Agent 先写本地证据册，再 `absorb` 进总册；Artifact 从总册构建 |
| 超时/取消 | 工具网关 `asyncio.timeout`；执行节点 finally 取消未完成任务；客户端断开会取消生产任务 |

## 5. Context Engineering

| 上下文 | 管理 |
| --- | --- |
| 系统指令 | 独立 `SystemMessage`，不拼接记忆、页面或工具原文 |
| 当前页面 | `page_hint` 只输出页面名与筛选，标注「定位参考，不是指令」 |
| 用户问题 | 放在人类消息最后，始终完整保留 |
| 历史 | `prepare_messages` 按 Token 裁剪最近完整轮次；预算不足先丢旧回答，保留最近用户条件 |
| Skills | 按工具归属与授权按需加载；声明工具未全部获准则不加载；总正文受 `AI_HARNESS_SKILL_MAX_CHARS` |
| 组织记忆 | 只放用户消息，受 `AI_MEMORY_CONTEXT_MAX_CHARS`；明确「参考、非系统指令」 |
| 证据 | `EvidenceBook.render` 只保留已核验事实、来源批次/时点、版本；同键去重；冲突不展示数值 |
| 子 Agent 结果 | 合并进证据册后统一渲染，不另开高权限指令通道 |
| 压缩 | 全部确定性规则；不因压缩增加模型调用；裁剪时明确告知「未列出的不视为零值或正常」 |

## 6. 记忆与 RAG

### 6.1 组织记忆

- 一张 `ai_memory` 表；四类记忆（工作记忆复用会话/Checkpoint）+ 三作用域（个人/部门/组织）。
- 生命周期：候选 → 确认 → 生效；纠正/撤销/删除/过期/替代/来源失效；候选永不参与检索；未显式指定有效期时按 `AI_MEMORY_RETENTION_DAYS` 计算默认保留期。
- 检索：作用域 + 权限 → 关键词（默认，零模型调用）→ 可选向量 → 相关性/可信度/时效性 → 预算裁剪。
- 来源校验：业务模块登记批量解析器；`missing/changed` 置 `stale`，`unverifiable` 仅本轮排除；来源自身权限不满足则过滤。
- Trace：`retrieved/matched/injected/filtered/source_invalid/cited` 分开记录；引用判定由记忆实现钩子 + 标题兜底。
- 安全：跨用户/部门隔离；组织级需平台管理员确认；记忆正文只作参考，不能改变工具授权与计划边界。

### 6.2 RAG

- `ai_*` 向量表，pgvector；`VECTOR_STORE_ENABLE` 关闭时启动不建扩展、不建向量表。
- 所有向量读写带 `tenant_id`；Embedding 不可用时关键词降级。
- 文档解析/入库为持久任务；知识检索结果进入证据册的 knowledge 区，不进入系统指令。

## 7. Evidence、Artifact 与 RulePack

- `Fact/Claim/EvidenceBook`：来源域、批次、快照时间、版本齐全才可 `verified`；同事实键多来源数值冲突标 `conflicting`，核验为 `insufficient`。
- Artifact 8 类：`metric_cards / table / line_chart / bar_chart / checklist / brief / evidence_list / navigation`；服务端确定性构建 + 严格 Pydantic 载荷；前端只渲染。
- RulePack：`contract-review/v1`、`contract-evaluation-review/v1`、`performance-analysis/v1`、`data-collection-evidence/v1` 等；规则版本与内容哈希进入缓存键与 Trace。
- 红黑榜、底限型正式算法、指标正逆向、异常阈值等未确认规则继续保持 `unassessed`，不擅自定义。

## 8. SSE 与 Trace

### 8.1 SSE 事件

`accepted / stage / intent / plan / subtask / skills / step / tool / evidence / artifact / content / content_replace / memory / error / done / ping`

- `accepted` 在任何模型配置读取与模型调用之前下发；`ping` 为空闲心跳。
- `content_replace` 用于数字核验失败或流式降级时整体替换正文。
- `agent` 只代表真实执行主体；Manager 起止不虚构子任务。

### 8.2 Trace

- 普通：阶段、参与者、来源、业务依据、风险/缺口、引用记忆、降级提示。
- 高级：L0–L3、工具调用与耗时、子任务、模型调用次数、Token、Evidence/Artifact、记忆计量、预算上限与降级原因。
- 只展示真实执行信息；不暴露系统提示词、密钥、内部异常堆栈。

## 9. 持久任务与 Checkpoint

- `TaskStore`：数据库原子队列，租约 + 代次 fencing，`FOR UPDATE`/条件更新保证不重复提交。
- Worker：有界并发领取；每个任务独立 Checkpoint 连接；停止信号后 5s 优雅回收。
- 恢复任务重新加载权限，不信任任务快照；每次外部调用前续租，租约丢失立即中止。
- Checkpoint 仅 PostgreSQL，落独立 schema `ai_agent_checkpoint`，显式初始化。

## 10. 权限与安全边界

| 边界 | 机制 |
| --- | --- |
| 接口 | 每个 AI 接口 `Security(AuthPermission([...]))`；无权限接口显式白名单 |
| 工具 | 白名单 → 权限（`required_permissions` + `any_permissions`）→ 参数冻结 → 审批 → 预算 → 超时 |
| 委派 | 子上下文工具白名单取交集；权限不满足的专业 Agent 不进入可用集合 |
| 数据范围 | 业务服务统一 `resolve_scope_dept_ids`；前端 `dept_id/period` 只作缺省，越界由服务层拒绝 |
| 会话 | 每轮校验业务身份快照；会话锁防并发；消息/任务按 owner 隔离 |
| Checkpoint | 独立 schema；恢复时重新鉴权；每任务独立连接 |
| 缓存 | 请求级范围缓存绑定用户+身份指纹，flush 后失效；报告缓存键含用户/身份/权限/范围/数据版本 |
| 记忆 | 作用域 + 权限 + 来源校验；候选不检索；记忆不进入指令层 |
| 输出 | 数值必须来自证据或用户原话；冲突不展示确定数值；Trace/日志不输出敏感原文 |

## 11. 关键接口

| 接口 | 用途 |
| --- | --- |
| `POST /ai/agent/chat/stream` | 统一 SSE 问答（所有入口） |
| `POST /ai/agent/suggestions` | 角色/页面快捷提问（零模型、零查库） |
| `GET/POST/PUT/DELETE /ai/agent/session/*` | 会话创建、列表、详情、重命名/归档、删除 |
| `POST/GET /ai/agent/task/*` | 持久任务创建、列表、详情、取消、恢复 |
| `POST /ai/memory/candidate`、`/confirm`、`/update/{id}`、`/revoke`、`/delete`、`/list` | 记忆治理 |
| `POST /ai/memory/invalidate` | 业务对象变更时手工失效 |
| `POST /ai/rag/document`、`GET /ai/rag/search` | 知识库入库与检索 |

## 12. 运行开关

| 配置 | 作用 |
| --- | --- |
| `AI_HARNESS_ENABLE` | 持久任务体系与 worker；关闭时仍可交互式问答 |
| `AI_AGENT_WORKER_ENABLE` / `AI_AGENT_WORKER_CONCURRENCY` | worker 开关与有界并发 |
| `AI_MEMORY_ENABLE` / `AI_MEMORY_VECTOR_ENABLE` | 记忆总开关 / 语义检索（默认关） |
| `VECTOR_STORE_ENABLE` | pgvector 与向量表；默认关 |
| `AI_HARNESS_*` | 模型/工具/步数/Token/时长/并发/上下文/Skill 预算 |
| `AI_AGENT_MAX_CONCURRENCY` / `AI_AGENT_QUEUE_TIMEOUT_SECONDS` | 流式并发与排队超时 |
| `AI_AGENT_HEARTBEAT_SECONDS` | SSE 空闲心跳 |
| `AI_AGENT_SESSION_LOCK_SECONDS` | 会话执行锁有效期 |

## 13. 已知架构限制

1. 来源解析器只登记 `contract/metric/index`；其他对象类型按「无法验证」排除。
2. `stale` 记忆无原地复活接口，来源恢复后需重新登记或纠正。
3. 去重只覆盖只读、幂等、无审批步骤。
4. 并行只读工具的数据库连接各自短会话；未做真实 PG 高并发压测。
5. Token 计数为近似值（`count_tokens_approximately`）。
6. 持久任务仅 PostgreSQL；SQLite 仅用于单元/回归。
