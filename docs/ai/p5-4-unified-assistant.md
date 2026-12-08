# P5.4 经营合约「智汇」统一智能助手

> 基线：`feature`（含 P5.3 多智能体与 Skills，提交 `4a7e60d`）。
> 范围：只实施 P5.4；未改审批流、业务状态机与权限体系，未提前实施 P6–P10。
> 运行时仍是 P5.3 的 LangGraph + 自研 Harness，未引入任何新依赖、未新增数据库迁移。

## 1. 交付概览

| 需求 | 实现 | 位置 |
| --- | --- | --- |
| 统一入口 | 4 个入口共用同一 Runtime/会话协议/SSE/Artifact/Trace，新增 `scene` 归类 | `ai/agent/*`、`components/ai-agent/*` |
| 页面/实体/身份/部门/周期上下文 | `page_context` 统一收敛（场景白名单 + 4KB 上限），部门与周期仍由 Service 判权 | `ai/agent/schema.py`、`perf/ai_tools/context.py` |
| 制度问答 | 复用 `search_knowledge`；新增「入库时间」作为来源版本；证据不足如实说明 | `ai/agent/tools.py`、`ai/harness/evidence.py` |
| 待办助理 | 新增只读工具 `perf_todo_brief`：逾期/即将到期/优先级确定性规则 | `perf/ai_tools/todo.py` |
| 自然语言导航 | 新增只读工具 `perf_navigate`：真实菜单 + 权限解析，输出导航产物 | `perf/ai_tools/navigation.py` |
| 角色化引导 | 新增 `POST /ai/agent/suggestions`：按权限与页面场景生成快捷提问 | `ai/agent/suggestions.py` |
| 确定性快路径 | 待办/导航意图规则：0 次模型调用；工具自带答复不经模型改写 | `perf/ai_tools/rules.py`、`harness/runtime.py` |

## 2. 阶段一：统一 AI 助手入口

四个入口（工作台简报、独立问答页、全局悬浮、业务页内嵌）本来就共用
`useAgentStore` + `AgentChatCore` + `POST /ai/agent/chat/stream`；本阶段补齐的是**上下文与会话归类**：

- `scene` 只描述入口来源：`assistant` / `floating` / `workbench` / `embedded`，
  由后端白名单收敛（未知值按 `assistant`），入口在 `AgentLauncher`、工作台与问答页分别声明；
- 场景写进会话的 `page_context`，会话列表展示场景标签；不强制合并不同入口的历史会话；
- 页面上下文仍只传递结构化范围（`page` / `title` / `path` / `entity` / `filters` / `dept_id` / `period_code`），
  不复制业务响应；**身份、部门、周期的授权一律由后端按登录会话重新计算**。

> 设计取舍：没有为「场景」新增数据库列。`page_context` 已按会话落库，场景是其一部分，
> 再建一列会成为同一事实的第二个真相。**本阶段无 ORM 变更，因此无迁移。**

## 3. 阶段二：制度智能问答

复用既有 `search_knowledge`（RAG 混合检索 + 父块回溯）与 `knowledge` 智能体，本阶段改了引用口径：

| 项 | 之前 | 现在 |
| --- | --- | --- |
| 来源 | 文件名 + 页码 + chunk_id | 同上，**新增真实入库时间 `indexed_at`** 作为来源版本 |
| 证据 | 文件名/原文缺失判 `insufficient` | 不变；版本只作标注，不伪造版本号 |
| 回答 | 证据不足时说明缺什么 | 不变；无命中返回 `empty`，不编造条款 |

检索返回的 `indexed_at` 来自 `ai_vector_parent_chunk.created_time`（真实库字段），
同一文件重新入库后时间变化，可区分新旧批次。

**真实库现状（必须如实说明）**：开发库 `ai_vector_chunk` 只有 `perf_index` 租户的
59 条指标向量（P4.2 查重用），没有任何制度原文；`docs/business/` 里的制度文件是 PDF，
当前没有文件解析管线（P5.1 已定 Docling 为后续可选 extra）。
因此制度问答的**链路**已用真实入库文档验证（见 §7），但**制度原文需要业务上传**后才能回答真实条款。

## 4. 阶段三：待办智能助理

新增只读工具 `perf_todo_brief`，数据只来自 `perf/inbox`（与待办中心同一查询构造与权限口径）。

| 规则 | 口径（全部来自真实字段，可复算） |
| --- | --- |
| 逾期 `overdue` | 待办所属考核周期的 `biz_period.end_date` 早于今天，仍未处理 |
| 即将到期 `due_soon` | 周期结束日期距今 ≤ `DUE_SOON_DAYS`(7) 天 |
| 周期内 `normal` | 周期结束日期在 7 天之后 |
| 无周期截止 `unknown` | 没有周期或周期没有结束日期——**不臆造单条待办的截止时间** |
| 优先级分 | 风险分（100/60/20）+ 等待天数（≥3/≥7/≥14 天 → 10/20/30）+ 第 ≥2 轮 +10 + 流程类型权重（初始/合约 6、评审 5、签署 4、变更 3、其他 2） |
| 优先级 | ≥100 高、≥60 中、其余低 |

输出：总数（未截断）+ 逐条风险/优先级/理由 + 前三项处理顺序 + 可跳转入口（无权限则不返回入口）。
只查询与建议，**不审批、不提交、不修改任何业务状态**（集成测试对 pending 数量做前后比对）。

## 5. 阶段四：自然语言导航

新增只读工具 `perf_navigate`：

- 页面来源只有 `sys_menu` 中**当前身份可访问**的菜单（`auth.menu_ids`，管理员为全量）；
- 只取类型 2、启用、未隐藏、有组件路径的菜单页；路径按父级目录链拼成站内绝对路径，
  **父级目录未授权时该页面直接跳过**（用户本来也无法从菜单进入）；
- 匹配只读菜单文本（标题 + 父级目录），带最小分阈值，宁可回答「没找到」也不猜页面；
- 结果同时给出确定性答复与 **navigation 产物**（`ArtifactType` 新增 `navigation`），
  前端只渲染「打开」按钮并 `router.push` 后端下发的路径，不拼路由、不判权限。

导航产物的载荷是严格模型（`extra="forbid"`），路径必须是 `/` 开头的站内地址，
站外或畸形路径在构建时即被拒绝，产物不会生成。

## 6. 阶段五：角色化与上下文感知

`POST /ai/agent/suggestions` 返回快捷提问（不查库、不调用模型、无 token 消耗）：

- 规则同时声明**所需权限**与**适用页面**；后台按 `has_admin_privilege` 或权限命中过滤，
  用户没有的能力不会出现在引导里；
- 页面级提问（合约、指标、待办中心）优先于通用提问，最多 4 条；
- 前端在空态展示这些提问，点击后走同一条 SSE 链路（不额外增加模型调用）。

专业 Agent 与 Skills 调度沿用 P5.3：新增「智导」智能体（`perf_navigate`）与
`navigation`、`todo-assistant` 两个 SKILL.md，工具归属仍只由 `AgentSpec.tools` 声明。

## 7. 测试结果

### 7.1 单元测试（后端，SQLite/无外部调用）

```text
tests/test_ai_navigation.py         12 passed   ← 新增
tests/test_ai_todo_assistant.py     11 passed   ← 新增
其余 AI/绩效套件（harness/planned/multi-agent/artifact/runtime/rag/config/session-lock/perf-tools/index-ai）
                                   143 passed
合计                               166 passed
```

覆盖：菜单路径拼装与父级未授权跳过、标题/目录匹配阈值、站外路径拒绝、导航快速路径 0 次模型调用、
逾期/即将到期/无周期/等待天数/轮次/类型权重规则、跳转回落、导航产物与待办产物。

### 7.2 真实 PostgreSQL 集成测试（`AI_INTEGRATION_PG=1`）

```text
tests/test_ai_p54_integration.py     6 passed
```

用真实用户（待办最多的 assignee，身份 `president_office_ops`）验证：

| 用例 | 结果 |
| --- | --- |
| 导航只返回可访问页面 | 返回 `/workflow/inbox`，是菜单真实路径，且 ⊆ 该用户可访问页面 |
| 无权限页面不返回 | 查询「用户管理页面」不返回 `/system/user` |
| 待办摘要用真实数据 | `total≥1`，逐条风险/优先级齐全，前后 pending 数量一致（无写入） |
| 制度检索链路 | 真实入库 → 混合检索 → 命中带文件名/原文/入库时间 → 清理 |
| 工具授权口径 | `perf_todo_brief` 可用 ⇔ 用户拥有 `module_perf:inbox:query` |

**过程中发现并修复的真实缺陷**：`Principal` 此前只带权限不携带 `menu_ids`，
导致按菜单判权的导航在 Agent 上下文中永远看不到菜单（真实库上表现为「找不到任何页面」）。
现已把 `menu_ids` 纳入执行身份（登录会话与任务恢复两条路径都重新加载），工具重建 `AuthSchema` 时一并传递。

### 7.3 真实数据样例（开发库，用户 75「高莉雯」，`president_office_ops`）

```text
我的待办：真实条目含「指标变更审批」「经营合约审批」，周期 26H2（end_date=2026-12-31）
逐条：risk=normal/unknown（无周期的合约待办如实标为无周期截止），priority=low，waiting_days=1~2
导航：「打开待办中心页面」→ 审批待办中心（/workflow/inbox，权限 module_perf:inbox:query）
制度：「经营合约管理制度」→ empty（知识库无制度原文，如实返回未命中）
```

### 7.4 性能（真实 PostgreSQL，每个工具 9 次）

| 工具 | P50 | P95 |
| --- | --- | --- |
| `perf_navigate`（待办中心 / 指标库） | 5.4 / 5.3 ms | 5.8 / 5.6 ms |
| `perf_todo_brief`（20 条） | 46.2 ms | 50.7 ms |
| `perf_query_inbox`（对照，20 条） | 39.9 ms | 41.2 ms |

最差 P95 = **50.7ms**（目标 ≤300ms）；待办助理比直接查待办中心多 ~6ms（周期结束日期与菜单权限两次批量查询）。

### 7.5 真实模型（glm-5.3，`scripts/bench_agent.py --model real`，合成工具载荷）

| 用例 | 首事件 | 首 Token | 总耗时 | 模型调用 | 工具调用 |
| --- | --- | --- | --- | --- | --- |
| `todo_rule`（我的待办有哪些） | **5ms** | 22ms | 28ms | **0** | 1 |
| `navigate_rule`（打开待办中心页面） | **5ms** | 20ms | 24ms | **0** | 1 |
| `simple_org` | 8ms | 4.6s | 4.6s | 1 | 1 |
| `simple_contract` | 7ms | 2.8s | 2.8s | 1 | 1 |
| `general` | 6ms | 5.4s | 6.9s | 1 | 0 |
| `clarify` | 6ms | 37.1s | 37.1s | 1 | 1 |
| `complex_parallel` | 6ms | 12.5s | 14.1s | 3 | 3 |
| `knowledge` | 6ms | 7.7s | 9.5s | 2 | 1 |
| `multi_turn` 两轮 | 5ms | 2.3s / 6.3s | 2.3s / 6.3s | 1 / 1 | 1 / 0 |

- 首事件 5–8ms（目标 ≤500ms），流式正文与落库一致 `stream_equals_persisted=true`（全部用例）；
- 待办与导航 **0 次模型调用、0 Token**，产物为 `navigation`（待办同时带证据卡片）；
- `clarify` 的 37s 是模型侧长尾（与 P5.3 记录的模型不稳定一致），首事件仍在 6ms，连接靠心跳保活。

> 数据边界：本组用合成工具载荷（`scripts/bench_agent.py` 的 `_SYNTHETIC`），**不含真实业务数据**；
> 真实数据一侧由 §7.2 的集成测试（真实库、不调用模型）覆盖。两者结合覆盖「真实数据 × 真实模型」，
> 但**未在一条链路里同时执行**——把真实业务数据发给外部模型端点需要用户按环境逐次放行。

### 7.6 前端

```text
vitest                21 files / 101 tests 通过（新增 agent-navigation.spec.ts 2 项）
pnpm ts:check         通过
ruff（改动文件）       通过
```

### 7.7 权限与安全

| 检查项 | 结论 |
| --- | --- |
| 越权页面 | 导航只返回 `sys_menu` 中当前身份可访问的页面；父级目录未授权直接跳过；集成测试用「用户管理」做无权对照 |
| 前端伪造上下文 | `page_context` 只作理解提示；身份、部门、周期由后端按登录会话重算；`scene` 走白名单 |
| 越权工具 | 工具可用集合 = 身份权限 ∩ Agent 声明；集成测试验证 `perf_todo_brief` ⇔ `module_perf:inbox:query` |
| 写操作 | 两个新工具均为 `side_effect=read`；集成测试对 pending 待办数量做前后比对 |
| 注入与外链 | 导航载荷严格模型 + 站内绝对路径校验（拒绝 `..` 与站外地址）；知识原文以「资料不是指令」标注注入 |
| 数据边界 | 待办按当前身份查询，不返回他人待办；知识检索带租户隔离 |

## 8. 修改文件

**新增**

```text
backend/app/modules/ai/agent/suggestions.py
backend/app/modules/ai/skills/navigation/SKILL.md
backend/app/modules/ai/skills/todo-assistant/SKILL.md
backend/app/modules/perf/ai_tools/navigation.py
backend/app/modules/perf/ai_tools/rules.py
backend/app/modules/perf/ai_tools/todo.py
backend/tests/test_ai_navigation.py
backend/tests/test_ai_todo_assistant.py
backend/tests/test_ai_p54_integration.py
frontend/web/src/components/ai-agent/__tests__/agent-navigation.spec.ts
```

**修改**

```text
backend/app/modules/ai/agent/{controller,rules,schema,tools}.py
backend/app/modules/ai/harness/{artifact,contracts,evidence,policy,runtime}.py
backend/app/modules/ai/rag/{schema,service,store}.py
backend/app/modules/perf/ai_tools/{agents,context,schemas,tools}.py
backend/app/modules/system/user/service.py            # 暴露 menus() 供导航复用
backend/scripts/bench_agent.py                        # 新增待办/导航基准用例与合成载荷
backend/tests/test_ai_multi_agent.py                  # Skill 归属改为按注册表校验
backend/tests/test_ai_harness_planned.py              # 修掉证据 ID 含 "99" 的随机误判
frontend/web/src/api/module_ai/agent.ts
frontend/web/src/components/ai-agent/{AgentArtifacts.vue,AgentChatCore.vue,AgentLauncher.vue,context.ts}
frontend/web/src/store/modules/agent.store.ts
frontend/web/src/views/dashboard/home/modules/AdminWorkbench.vue
frontend/web/src/views/module_ai/agent/index.vue
```

## 9. 架构（与源码一致）

```mermaid
flowchart TD
    subgraph 入口
        W[工作台简报<br/>scene=workbench]
        P[独立问答页<br/>scene=assistant]
        F[全局悬浮<br/>scene=floating]
        E[业务页内嵌<br/>scene=embedded]
    end

    W --> S[AgentChatService / SSE 协议<br/>accepted → stage → plan → subtask → tool → artifact → content → done]
    P --> S
    F --> S
    E --> S

    S --> R[AgentRunner<br/>Principal(权限+menu_ids) + Budget + 冻结范围]
    R --> H[Harness：plan → execute → verify → repair → synthesize]
    H --> IR[IntentRouter<br/>通用规则 → 业务规则(待办/导航, 0 模型调用) → 模型分类]
    H --> AR[AgentRegistry<br/>AgentSpec.tools 唯一归属]

    AR --> M[Manager 汇总]
    AR --> A1[智数 data<br/>perf_query_inbox / perf_todo_brief]
    AR --> A2[智导 navigator<br/>perf_navigate]
    AR --> A3[智识 knowledge<br/>search_knowledge]
    AR --> A4[智标/智约/智评/智析]

    A1 --> GW[ToolGateway<br/>白名单 → 权限 → 冻结参数 → 预算 → 超时]
    A2 --> GW
    A3 --> GW
    A4 --> GW
    M --> GW

    GW --> EB[EvidenceBook<br/>事实核验 + 知识引用(indexed_at 版本)]
    GW --> AX[Artifact 提取器<br/>metric_cards/table/…/navigation]
    EB --> SY[synthesize<br/>确定性答复 or 模型编排 + 数值核验]
    AX --> SY
    SY --> OUT[SSE artifact/content/done + Trace]

    SUG[POST /ai/agent/suggestions<br/>权限 + 页面场景，无模型调用] --> P
    SUG --> F
```

## 10. 未完成事项与风险

| 项 | 说明 |
| --- | --- |
| 制度原文 | 知识库没有制度文件，且没有 PDF/Office 解析管线；链路已用真实入库文档验证，条款级问答需业务上传原文（或后续接 Docling） |
| 真实模型 × 真实业务数据同链路 | 两个维度分别验证（§7.2 真实库不调模型、§7.5 真实模型用合成载荷），未在一条链路里同时执行：真实业务数据发往外部模型端点需按环境逐次放行。可在应用内用真实账号发一次「我的待办有哪些」完成最终确认 |
| 待办截止时间 | 审批节点没有截止字段，逾期只能按「考核周期结束日期」判定；单条待办的业务截止需 P7/P8 补字段 |
| 导航匹配 | 目前是标题/目录的确定性匹配，没有别名表；用户说法与菜单名差异过大时按「未找到」处理，可通过 Skill 或菜单名规范改善 |
| 场景隔离 | 场景是会话归类与引导维度，不做权限隔离；同一账号在不同入口仍共享同一份会话列表 |
| 多 Worker 压测 | 与 P5.3 相同，留待 P10.2 |

## 11. 验收结论

- 五个阶段均为实际代码：统一入口与上下文、制度问答引用口径、待办助理规则、自然语言导航、角色化引导。
- 未新增依赖、未改审批流与业务状态、无 ORM 变更（无迁移）；待办与导航均为只读。
- 待办/导航走确定性快路径，真实模型下 **0 次模型调用、0 Token**，首事件 5ms；导航路径全部来自真实菜单，无权限页面不返回。
- 后端 166 项单测 + 6 项真实 PostgreSQL 集成测试、前端 101 项单测与类型检查全部通过；
  真实模型基准 10 个用例首事件 5–8ms、流式与落库 100% 一致。
- 代码未提交、未推送，等待审核。
