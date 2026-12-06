# AI Agent 运行时 P2：Runner、会话、SSE、Trace 与持久任务

> 基线：PerfFast `9452013`（P1）；参考：SopFast `feature@da5fd07`。
> 范围：仅后端 AI 运行时与 API；不开发前端页面与绩效专业 Agent，不引入 Agno。

## 1. 分层

```text
HTTP / SSE
  └─ app/modules/ai/agent/controller.py      # 会话、对话、任务接口（权限 + 校验）
       └─ service.py                         # 会话 CRUD、单会话互斥、消息与澄清持久化
            └─ runner.py                     # 统一 Runner：模型/提示词、RunContext、事件、Trace
                 └─ harness/runtime.py       # run_planned_agent：plan→execute→verify→repair→synthesize
                      └─ tools/gateway.py    # 白名单、权限、冻结参数、审批、超时、返回范围复核
                           └─ 业务工具 / RAG 工具（注册接入）
harness/worker.py（常驻） ── runner=agent.worker.run_agent_task ── 同一 Runner 执行计划工作流
```

- Runner 只负责一轮执行与事件；消息落库由 Service 完成；持久任务由 Harness worker 注入
  `run_agent_task`，框架不反向依赖应用模块。
- 模型与提示词优先取「模型配置 / Prompt 模板」，缺失时回退 `OPENAI_*` 与通用默认提示词。

## 2. 接口

| 方法 | 路径 | 权限 | 说明 |
| --- | --- | --- | --- |
| POST | `/ai/agent/session/create` | `module_ai:agent:query` | 创建会话，绑定当前业务身份 |
| GET | `/ai/agent/session/list` | `module_ai:agent:query` | 仅返回本人会话 |
| GET | `/ai/agent/session/detail/{session_id}` | `module_ai:agent:query` | 会话 + 全部消息 |
| PUT | `/ai/agent/session/update/{session_id}` | `module_ai:agent:query` | 重命名 / 归档 |
| DELETE | `/ai/agent/session/delete` | `module_ai:agent:query` | 批量删除本人会话 |
| POST | `/ai/agent/chat` | `module_ai:agent:query` | 非流式一轮对话 |
| POST | `/ai/agent/chat/stream` | `module_ai:agent:query` | SSE 流式对话 |
| POST | `/ai/agent/task/create` | `module_ai:agent:task` | 创建持久任务 |
| GET | `/ai/agent/task/list` | `module_ai:agent:task` | 本人任务列表 |
| GET | `/ai/agent/task/detail/{task_id}` | `module_ai:agent:task` | 任务详情 |
| POST | `/ai/agent/task/cancel/{task_id}` | `module_ai:agent:task` | 取消未结束任务 |
| POST | `/ai/agent/task/resume/{task_id}` | `module_ai:agent:task` | 恢复 waiting_approval/failed 任务 |

权限按钮已加入 `backend/sql/sys_menu.json` 的「AI 助手」下，业务角色授权在后续阶段按需配置。

## 3. SSE 事件协议

`POST /ai/agent/chat/stream` 返回 `text/event-stream`，每帧 `data: {json}`，末帧固定 `data: [DONE]`。

| type | 关键字段 | 时机 |
| --- | --- | --- |
| `intent` | `intent`：分类结果、实体、缺失条件 | 意图识别完成 |
| `plan` | `steps`：计划步骤（工具、依赖、状态） | 计划校验通过 |
| `tool` | `tool`、`step_id`、`status`、`duration_ms`、`error_type` | 工具调用开始/结束 |
| `step` | `step_id`、`tool`、`node`、`status`、`error` | 步骤状态变化 |
| `evidence` | `items`：证据核验报告；`knowledge`：知识引用 | 证据册核验完成 |
| `content` | `content`：正文分片 | 模型流式输出 |
| `error` | `content`：安全错误文案 | 执行失败 |
| `done` | `trace`、`budget`、`session_id`、`error` | 本轮结束 |

- 正文使用 `budgeted_stream` 逐片输出；模型不支持流式或证据为空时退化为单帧完整正文。
- 队列有界（100）；客户端断开即取消生产者，避免后台继续消耗预算。

## 4. Trace 与持久化

每条助手消息 `ai_agent_message.extra` 保存：

```json
{
  "trace": {
    "model": "...", "prompt_code": "agent.system",
    "duration_ms": 1234,
    "token_usage": {"model": "...", "total_tokens": 456},
    "budget": {"models": 1, "tools": 2, "steps": 3, "tokens": 456, "max_seconds": 180},
    "intent": {...}, "plan": [...],
    "steps": [{"type": "step|tool", "tool": "...", "status": "...", "duration_ms": 12}],
    "verification_status": "verified|partial|insufficient",
    "verification": [...],
    "error": "..."
  },
  "plan": [...], "evidence": [...], "verification": [...], "outcome": "completed"
}
```

会话 `context` 保存 `pending`（澄清问题、缺失字段、已确认实体）与 `last_intent`；
下一轮把 `pending` 注入意图上下文，非澄清轮次自动清除。

## 5. 隔离与权限

- 所有会话/消息查询强制 `owner_id`；跨用户访问统一 404，不泄露存在性。
- 会话创建时快照 `auth.identity`（kind/role_code/dept_id）；每轮执行前比对当前身份，
  不一致返回 409，必须新建会话。
- 持久任务在创建与恢复时同样校验身份快照；恢复前由任务 API 校验，worker 执行时重新加载权限。
- 工具集 = `RunContext.allowed_tools ∩ registry.authorized_names(principal)`；有副作用工具默认不进入只读运行时。
- 同一会话单进程互斥；跨进程由任务租约与 SSE 连接唯一性兜底。
- RAG 工具沿用租户隔离（`RAG_TENANT_ID`）与 `module_ai:rag:query` 权限。

## 6. 数据与迁移

新增两张表（均为 `ai_` 前缀，不改业务表）：

| 表 | 关键字段 | 说明 |
| --- | --- | --- |
| `ai_agent_session` | `session_id`、`owner_id`、`identity`、`page_context`、`context`、`status`、`last_active_time` | 会话与澄清状态 |
| `ai_agent_message` | `session_id`、`owner_id`、`role`、`content`、`extra`、`status` | 消息与 Trace |

迁移文件：`backend/app/alembic/versions/2026_12_18_ai_agent_runtime.py`
（revision `fa5bf4821099`，down_revision `20261218_drop_agno`，即 P2 提交时仓库的最后一个迁移）。
迁移对「表已被启动自检创建」的存量库幂等：表已存在则跳过，降级只删除本迁移新增的两张表。

Alembic 升级验证（PostgreSQL）：

```text
全新库 upgrade fa5bf4821099        → ai_agent_session / ai_agent_message 建表成功
downgrade 20261218_drop_agno       → 两表删除，版本回退
再次 upgrade fa5bf4821099          → 存量库升级成功
离线 SQL（drop_agno → fa5bf）      → 正常输出 CREATE TABLE/INDEX
```

> 当前共享工作区并行存在绩效菜单迁移 `20261218_perf_menu_icons`（未提交）。
> 为保证本机与 dev 库仍是单一 head，工作区内额外保留一个**不纳入 P2 提交**的
> 合并迁移 `2026_12_18_merge_agent_menu.py`；P2 提交只包含独立挂链的运行时迁移。

## 7. 测试结果

执行时间：2026-12-06。

```text
# AI 模块增量测试（SQLite TestClient + 单元替身）
tests/test_ai_harness.py            26 passed
tests/test_ai_harness_planned.py    25 passed
tests/test_ai_agent_runtime.py       9 passed
test_ai_config/test_ai_config_api/test_ai_rag  21 passed
合计：81 passed in 249.56s

# 真实 PostgreSQL（隔离克隆库 perf_ai_verify，跑完已删除）
tests/test_ai_integration.py         4 passed in 1.10s
  - Checkpoint 落盘与恢复
  - TaskStore 租约 / fencing
  - worker 注入 runner 后结果回写与步骤持久化
  - 失败任务恢复后由 runner 以新代次完成

ruff check --no-fix <P2 改动文件>    All checks passed
```

覆盖：会话 CRUD 与 owner 隔离、身份变更拒绝、澄清 pending 持久化并回灌下一轮、
消息与 Trace 落库、SSE 事件顺序与正文拼接、任务创建/取消/恢复、RAG 未启用降级。

## 8. 未纳入 P2（后续）

1. 前端会话/流式 UI（P3）。
2. 绩效专业 Agent 与业务工具/证据提取器（P4）。
3. 澄清态跨进程对话状态机、技能与子 Agent 委派、回答展示编排。
4. 审批中断在持久任务中的恢复 UI/回调（Harness 已支持 `interrupt` 与 `resume`，API 侧只做状态恢复）。

## 8. P2 收尾：SSE 连接与事务

- 流式接口不再依赖 `db_getter`。会话校验、历史读取、用户消息落库、助手消息落库
  各自使用独立的短事务（`async_db_session`），SSE 长连接期间不持有数据库事务与连接。
- 非流式接口仍沿用请求事务；流式请求的每段写入即时提交，客户端中途断开不会回滚已完成的段落。
- 测试覆盖：流式服务在不传请求数据库会话（`db=None`）时仍能完成整轮并落库。
