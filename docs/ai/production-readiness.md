# PerfFast AI 上线检查与生产就绪结论

> 状态：**CONDITIONAL_READY**。代码与主要自动化测试通过，但仍有明确上线前置条件。
> 本文件只准备与验证上线条件，不执行正式部署。

## 1. 结论

**CONDITIONAL_READY**：核心 AI 链路、权限边界、证据与回归测试均通过；以下条件未完成前不得进入正式发布：

1. `20261223_ai_memory` 迁移未在开发库/生产库执行（需用户授权）。
2. `module_ai:memory:{query,manage,govern}` 未授予角色（需管理员在「角色管理」配置）。
3. 真实 PostgreSQL 上的持久任务 Worker 端到端未跑（隔离库创建被环境权限拦截）。
4. Playwright 登录态过期，关键页面 E2E 未在本轮通过。
5. Agent Eval 使用合成工具/模型替身，真实业务数据评估集尚未建立。

## 2. 数据库迁移与回滚

| 项 | 内容 |
| --- | --- |
| AI 相关迁移 | `20261218_ai_agent_runtime`、`20261221_ai_session_lock`、`20261223_ai_memory` |
| 当前 head | 以 `uv run alembic heads` 为准；并行 WIP 可能新增迁移，发布前必须确认单一 head |
| 升级 | `uv run main.py upgrade --env=dev`（生产按现有发布流程） |
| 回滚 | `uv run alembic downgrade 55528d71e70d` 仅回滚 `ai_memory`；其余按迁移链逐级回滚 |
| 已验证 | 临时 SQLite 上 `stamp 55528d71e70d → upgrade 20261223_ai_memory → downgrade` 通过：32 列、13 索引，降级后表与版本均回退 |
| 未验证 | 真实 PostgreSQL 隔离库升级/回滚（创建隔离库被权限拦截，记录为 BLOCKED） |
| 数据备份 | 升级前备份业务库与 `ai_agent_checkpoint` schema；`ai_memory` 只新增表，不修改业务表 |

**注意**：`20261223_ai_memory` 迁移在表已存在（启动自检/ORM 建表）时会跳过建表；回滚会删除 `ai_memory` 表。生产执行前确认表中是否已有需要保留的记忆数据。

## 3. 菜单与角色权限

| 权限 | 用途 | 种子/配置 |
| --- | --- | --- |
| `module_ai:agent:query` | 问答、会话、快捷提问、导航 | AI 菜单/角色 |
| `module_ai:agent:task` | 持久任务创建/查询/取消/恢复 | AI 菜单/角色 |
| `module_ai:memory:query` | 记忆列表/详情/统计 | 待授权 |
| `module_ai:memory:manage` | 个人记忆确认/纠正/撤销/删除 | 待授权 |
| `module_ai:memory:govern` | 部门/组织记忆治理 | 待授权 |
| `module_ai:rag:query` | 知识库检索（智识） | AI 菜单/角色 |
| `module_perf:{index,contract,review,inbox,strategy,demand,data_quality}:query` | 各专业 Agent 工具 | 现有绩效角色 |

上线前：

- 在「菜单管理」确认 AI 助手菜单 `route_name`、`component_path`、`keep_alive`。
- 在「角色管理」给需要的角色授予记忆权限；不要用超级管理员代替日常角色验收。
- 验证权限撤销后：下一个请求立即生效；记忆来源权限不足时停止注入。

## 4. 模型与 Embedding 配置

| 配置 | 要求 |
| --- | --- |
| `OPENAI_BASE_URL` / `OPENAI_API_KEY` / `OPENAI_MODEL` | 当前开发配置为 OpenAI 兼容网关 + `glm-5.3`；生产使用实际供应商 |
| `RAG_EMBEDDING_*` | 仅语义检索/知识入库需要；失败自动降级关键词 |
| `AI_MEMORY_VECTOR_ENABLE` | 默认 `False`；开启前确认 embedding 维度与 `ai_memory.embedding` 兼容 |
| `VECTOR_STORE_ENABLE` | 默认 `False`；开启需 PostgreSQL + pgvector |
| 超时/预算 | `AI_HARNESS_TIMEOUT_SECONDS`、`AI_AGENT_HEARTBEAT_SECONDS`、`AI_HARNESS_*` 与业务峰值匹配 |

## 5. PostgreSQL / Redis

| 项 | 检查 |
| --- | --- |
| PostgreSQL | 18；业务库 + `ai_agent_checkpoint` schema；连接池按 `POOL_SIZE/MAX_OVERFLOW` |
| Redis | 会话锁、登录态；生产独立 DB/实例；密码/网络隔离 |
| 长连接 | SSE 请求不持有请求事务；模型等待期间不占用数据库连接 |
| 空闲事务 | Worker/流式落库使用短事务；监控 `idle in transaction` |
| 连接耗尽 | `AI_AGENT_MAX_CONCURRENCY`、`AI_AGENT_WORKER_CONCURRENCY`、工具并发上限共同限流 |

## 6. Worker 启动与健康检查

| 项 | 检查 |
| --- | --- |
| 启动条件 | `AI_HARNESS_ENABLE=True` 且 `AI_AGENT_WORKER_ENABLE=True` |
| 启动日志 | `Agent 持久任务 worker 已启动` |
| 健康指标 | 队列积压、running 任务数、租约过期数、失败率、平均耗时 |
| 停止 | 优雅信号后 5s 完成窗口；超时取消子任务 |
| 恢复 | 服务重启后 `queued` / 租约过期 `running` 任务可被重新领取；代次 fencing 防重复提交 |
| 未验证 | 真实 PG 上的创建→排队→执行→重启恢复全链路（BLOCKED） |

## 7. 并发与预算配置

| 配置 | 默认 | 建议 |
| --- | --- | --- |
| `AI_AGENT_MAX_CONCURRENCY` | 4 | 按模型配额与 DB 连接池压测后调整 |
| `AI_AGENT_QUEUE_TIMEOUT_SECONDS` | 20 | 高峰期明确返回繁忙，不无限排队 |
| `AI_HARNESS_TOOL_MAX_CONCURRENCY` | 4 | 并行只读工具上限；不要超过连接池余量 |
| `AI_AGENT_WORKER_CONCURRENCY` | 3 | 与交互式流量隔离评估 |
| `AI_HARNESS_MAX_MODEL_CALLS/TOOL_CALLS/STEPS/TOKENS` | 12/24/24/64000 | 按业务复杂度与成本预算 |
| `AI_HARNESS_TIMEOUT_SECONDS` | 180 | 需大于最慢工具 + 模型尾延迟 |
| `AI_AGENT_SESSION_LOCK_SECONDS` | 600 | 必须大于单轮总时长上限 |

## 8. Nginx / SSE

```nginx
location /api/v1/ai/agent/chat/stream {
    proxy_pass http://backend;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    proxy_read_timeout 300s;
    add_header X-Accel-Buffering no;
}
```

后端已返回 `Cache-Control: no-cache`、`Connection: keep-alive`、`X-Accel-Buffering: no`；网关仍需关闭缓冲，否则首事件与正文分片会被攒批。

## 9. 日志与异常监控

- 日志只记录错误类型与会话标识，不记录提示词、记忆正文、令牌、密码。
- 监控：SSE 首事件延迟、完整响应时间、模型调用次数/Token、工具 P95、预算耗尽、降级率、Worker 失败率、记忆来源失效率。
- 告警：`BudgetExceeded` 比例、`permission_denied`、`fallback_error`、Worker 租约丢失、DB 连接池等待。
- Trace 落库包含业务证据与回答，按现有数据权限保护；不要导出到无权限环境。

## 10. 发布版本与回滚策略

| 项 | 内容 |
| --- | --- |
| 版本 | 唯一来源仓库根 `VERSION`（当前 1.0.7） |
| 发布 | 后端 + 前端 + Worker 同一版本；先迁移后启动 |
| 代码回滚 | 回滚到上一发布 tag/commit；前端静态资源同步回滚 |
| 数据回滚 | 仅 `ai_memory` 可单独 downgrade；业务表不做逆向变更 |
| 降级 | `AI_HARNESS_ENABLE=False` 关闭持久任务；`AI_MEMORY_ENABLE=False` 关闭记忆；`VECTOR_STORE_ENABLE=False` 关闭向量；AI 接口可按权限整体收回 |
| 备份 | 升级前全库备份 + Checkpoint schema 备份；验证恢复演练 |

## 11. 数据备份要求

- 业务库：每日全量 + 持续 WAL/PITR（按现有 DBA 策略）。
- `ai_agent_checkpoint`：与业务库同实例备份；恢复后确认任务代次与租约一致性。
- `ai_memory`：纳入业务库备份；组织级记忆属于企业知识资产，删除需治理权限与审计。
- 向量表：可由原文/指标目录重建时，不作为唯一备份对象。

## 12. AI 功能降级与关闭

| 场景 | 动作 |
| --- | --- |
| 模型供应商不可用 | 有证据的回答降级为证据原文（`fallback_error`）；无证据的通用问答返回明确错误 |
| Embedding 不可用 | 关键词检索；记忆/知识语义检索自动降级 |
| 记忆表缺失/迁移未执行 | 记忆检索失败被框架吞掉，不影响回答 |
| Worker 不可用 | 交互式问答不受影响；持久任务停留在 `queued`，恢复后继续 |
| 预算耗尽 | 停止新的模型/工具调用，返回已有证据与明确说明 |
| 权限撤销 | 下一请求立即拒绝；记忆来源权限不足停止注入 |
| 需要整体关闭 | 收回 `module_ai:*` 权限或设置 `AI_MEMORY_ENABLE=False` / `AI_HARNESS_ENABLE=False` |

## 13. 上线前检查清单

- [ ] 确认迁移单一 head，并在预发库执行升级/回滚演练。
- [ ] 备份业务库与 Checkpoint schema。
- [ ] 配置模型、Embedding、PostgreSQL、Redis。
- [ ] 配置 Nginx SSE（关闭缓冲、读超时）。
- [ ] 授予 `module_ai:memory:*` 与既有 AI 权限。
- [ ] 启动 Worker，确认健康日志与队列指标。
- [ ] 用真实角色跑一次：问答、待办、指标、合约、评价、分析、数据、导航、记忆。
- [ ] 验证权限撤销、来源失效、预算耗尽、模型异常四种降级。
- [ ] 重采 Playwright 登录态，跑关键场景截图。
- [ ] 确认回滚版本与回滚负责人。

## 14. 生产就绪结论

**CONDITIONAL_READY**。

- 代码、AI 专项回归、前端测试/类型/构建、真实模型主路径通过。
- 阻断项：P10.2 迁移与角色授权未执行；真实 PG Worker E2E 未跑；Playwright 登录态过期；真实业务评估集未建立。
- 在上述条件完成并通过预发验收前，不建议标记 READY 或进入正式发布。
