# AI 交互体系 P3：智能问答、会话、悬浮助手与后台任务

> 基线：PerfFast `085d79f`（P2）；参考：SopFast `feature@da5fd07` 的 `module_ai/chat` 与 `components/sop-ai`。
> 范围：仅前端与菜单/权限接入；未开发绩效专业 Agent，未引入 Agno，未改动后端 Agent 框架。

## 1. 页面与组件

| 入口 | 路由 | 组件 | 说明 |
| --- | --- | --- | --- |
| 智能问答 | `/#/ai-assistant/agent` | `views/module_ai/agent/index.vue` | 左侧会话列表 + 右侧核心对话 |
| 会话列表 | `/#/ai-assistant/sessions` | `views/module_ai/session/index.vue` | 打开 / 重命名 / 删除 |
| 后台任务 | `/#/ai-assistant/tasks` | `views/module_ai/task/index.vue` | 提交、取消、恢复、轮询 |
| 全局悬浮助手 | 所有业务页 | `components/ai-agent/AgentLauncher.vue` | 固定入口 + 浮窗，复用同一核心组件 |

核心组件与状态：

- `components/ai-agent/AgentChatCore.vue`：消息、流式正文、停止/重试、快捷问题、输入框；
- `components/ai-agent/AgentTrace.vue`：意图、计划、工具/步骤、耗时、Token、异常；
- `components/ai-agent/AgentResultRenderer.vue`：指标卡片、证据表格、ECharts 折线图、知识引用；
- `store/modules/agent.store.ts`：问答页与悬浮窗共用同一会话、消息、流式与任务状态；
- `components/ai-agent/context.ts`：页面上下文发布与路由兜底。

## 2. 接口对接

| 场景 | 接口 | 前端处理 |
| --- | --- | --- |
| 会话创建/列表/详情/更新/删除 | `/ai/agent/session/*` | `api/module_ai/agent.ts`，owner 隔离由后端保证 |
| 非流式对话 | `POST /ai/agent/chat` | 保留接口能力；页面统一使用流式 |
| 流式对话 | `POST /ai/agent/chat/stream` | `fetch` + `agent-sse.ts` 解析；`AbortController` 取消 |
| 任务创建/列表/取消/恢复 | `/ai/agent/task/*` | 任务页 8s 轮询；取消/恢复后立即刷新 |

SSE 事件消费：

| 事件 | 前端行为 |
| --- | --- |
| `intent` / `plan` | 写入 Trace 与计划，展示在「执行过程」 |
| `tool` / `step` | 合并步骤状态，运行中显示进度，完成后保留耗时 |
| `content` | 逐片追加到助手消息（Markdown 渲染） |
| `evidence` | 渲染指标卡片、证据表、折线图与知识引用 |
| `error` | 显示可重试错误，保留已收到正文 |
| `done` | 写入完整 Trace、Token 与预算，结束本轮 |
| `[DONE]` | 停止 `busy`，刷新会话列表 |

- 取消：中断本地流并保留已接收正文；后端已完成的段落独立提交。
- 恢复：任务页对 `failed / waiting_approval` 任务调用后端恢复；身份变更时后端返回 409。

## 3. 页面上下文与身份

- 路由变化自动发布 `{ page, title, path, filters }`；标题为 i18n key 时先翻译。
- 业务页面可调用 `useAgentPageContext(() => ({ entity, filters }))` 发布结构化范围。
- 身份：问答前读取 `/perf/user/identity/options` 的 `active` 作为 `identity_key` 随请求发送，
  仅用于提示与 Trace；**最终鉴权仍由后端按登录会话与业务身份判定**，身份变化会返回 409。

## 4. 结构化结果与主题

- 证据 ≥2 个期间时按指标生成 ECharts 折线图；指标卡片取最近去重事实；
  证据表展示对象、期间、数值、单位与核验状态；知识引用保留文件名/页码/原文支持状态。
- 全部样式使用 `--el-*` 变量与 `color-mix`，已用 `html.dark` 验证深色主题。
- Markdown 复用 `FaMarkdownRenderer`（自带 XSS 消毒）；表格使用 `FaTable`/Element Plus。

## 5. 迁移清单

新增：

| 文件 | 作用 |
| --- | --- |
| `src/api/module_ai/agent.ts` | 会话/任务 API + POST SSE |
| `src/api/module_ai/agent-sse.ts` | SSE 分帧解析（跨 chunk/CRLF/多行 data/[DONE]） |
| `src/store/modules/agent.store.ts` | 共享会话与流式状态 |
| `src/components/ai-agent/context.ts` | 页面上下文 |
| `src/components/ai-agent/AgentChatCore.vue` | 核心对话组件 |
| `src/components/ai-agent/AgentTrace.vue` | Trace/步骤展示 |
| `src/components/ai-agent/AgentResultRenderer.vue` | 指标/表格/图表/知识引用 |
| `src/components/ai-agent/AgentLauncher.vue` | 全局悬浮助手 |
| `src/views/module_ai/agent/index.vue` | 智能问答页 |
| `src/views/module_ai/session/index.vue` | 会话列表页 |
| `src/views/module_ai/task/index.vue` | 后台任务页 |
| `playwright/agent-console.spec.ts` | P3 浏览器验收 |
| `src/**/__tests__/agent-*.spec.ts` | SSE、渲染、状态单测 |

修改：

| 文件 | 变更 |
| --- | --- |
| `src/layouts/index.vue` | 挂载全局悬浮助手 |
| `src/store/index.ts` | 导出 Agent store |
| `backend/sql/sys_menu.json` | 启用 AI 助手；新增智能问答/会话列表/后台任务三个页面菜单 |
| `backend/sql/sys_role_menus_perf.json` | 13 个角色授予 `module_ai:agent:query` / `module_ai:agent:task`（含父级目录） |
| `docs/ai/screenshots/p3/*.png` | 验收截图 |

## 6. 测试结果

执行时间：2026-12-06。

```text
# 前端增量单测（含既有 knowledge 用例回归）
vitest run agent-sse / agent-result-renderer / agent.store / knowledge
Test Files 4 passed，Tests 13 passed in 1.93s

# 类型检查 / Lint
vue-tsc --noEmit --skipLibCheck   通过
eslint（新增/修改文件）            通过

# Playwright（Chromium，operations 项目）
agent-console.spec.ts              3 passed in 14.5s
  - 流式正文、步骤、证据、Trace、图表与深色主题
  - 全局悬浮助手复用核心组件
  - 会话列表与后台任务
```

截图（`docs/ai/screenshots/p3/`）：

| 文件 | 内容 |
| --- | --- |
| `01-agent-chat.png` | 智能问答：流式正文 + 指标/表格/图表 + 知识引用 |
| `02-floating-assistant.png` | 全局悬浮助手（业务页） |
| `03-sessions.png` | 会话列表 |
| `04-tasks.png` | 后台任务（完成/失败、恢复按钮） |
| `05-agent-chat-dark.png` | 深色主题 |

> 浏览器说明：当前 WSL 环境未安装 Microsoft Edge，验收使用 Playwright 内置 Chromium；
> `playwright.config.ts` 已支持 `E2E_BROWSER_CHANNEL=msedge`，在装有 Edge 的机器上可直接切换。

## 6.1 最终验收（2026-12-06）

- 独立提交：`c8acbd8 feat(ai): 新增 AI 交互前台与业务控制台`（仅前端/菜单/权限/文档）。
- Alembic 多 head：`7a29340 chore(db): 线性化绩效菜单图标与 Agent 运行时迁移`，
  纳入并行菜单图标迁移与合并节点；仓库 tracked heads 为单一 `20261218_merge_agent_menu`，
  全新 PostgreSQL 库 `upgrade head` 已验证建表成功。
- 真实模型：`backend/env/.env.dev` 的 `OPENAI_API_KEY` 为 12 位占位符，DeepSeek 返回 401，
  **真实 LLM 问答暂无法验收**；需替换为有效密钥后重跑。
- 编排链路：使用本地 OpenAI 兼容 stub 驱动真实后端，SSE 事件
  `intent → plan → step → tool → evidence → content → done` 全部正常；
  证据 `组织部门数量=38` 经证据册核验为 `verified`。
- 身份隔离（真实 API）：EMT 切换身份后原会话对话返回 409；跨用户读取会话返回 404。
- 数据隔离（P4.1 工具）：同一问题下 head 看到合约 0 份，operations/emt/super 看到 1 份。

## 7. 未纳入 P3

1. 绩效专业 Agent 与业务工具/证据提取器（P4）。
2. 会话分页/虚拟滚动、消息全文搜索、导出。
3. 悬浮窗拖拽与多窗口；当前为固定右侧浮层。
4. AI 菜单下既有「知识库 / 向量知识库 / 模型配置 / Prompt 配置」仍保持停用状态，
   仅启用本次三个页面；后续如启用需同步角色授权与验收。
