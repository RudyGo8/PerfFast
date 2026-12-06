# 工作台重构：从统计报表到绩效协同工作台

> 范围：仅管理员工作台（`/#/dashboard`，`module_perf/dashboard/index`）。
> 业务身份继续使用原个人门户（`BusinessPortal`），本轮不改；不新增菜单、不引入 UI 框架、不使用 mock 数据。

## 1. 复用与边界

| 能力 | 复用点 | 处理 |
| --- | --- | --- |
| 聚合数据 | `GET /perf/dashboard` | 保留一次请求返回全部区块，不新增接口 |
| 待办口径 | `InboxService`（统一待办中心） | 新增 `count_approval_todo()`，与待办列表同源同权限 |
| 统计图表 | `WorkbenchRing` / `FaHBarChart` / `FaLineChart` | 原样复用，拆到异步子组件 |
| 流程进度 | `WorkbenchCycle` | 原样复用 |
| 快捷入口 | 菜单路由 + 权限 | 按路由表取当前身份可访问页面，不在前端硬编码角色 |
| AI | 悬浮助手（`AgentLauncher`）+ 业务工具 + 证据册 | 新增 `requestAgentOpen()`，「查看分析」打开右侧助手 |

## 2. 页面结构

1. **头部**：`工作台` + `{周期名称} · 当前业务周期`（本轮不做周期切换，`/perf/dashboard` 仍按 `is_current` 取数）。
2. **KPI 四卡**：我的待办 / 待我审批 / 逾期任务 / 合约签约率；点击跳转对应业务页。
3. **AI 业务洞察**：默认由真实数据 + 确定性规则生成概况与建议，不调用模型、不阻塞首屏；
   `查看分析` 打开右侧悬浮助手做深入分析。
4. **我的待办（65%）+ 快捷入口（35%）**：待办显示标题、业务类型 · 部门 · 状态、处理入口，
   `查看全部` 复用原抽屉；快捷入口取目标制定 / 合约审核 / 指标库 / 季度跟踪。
5. **经营合约周期进度**：沿用六阶段组件。
6. **业务统计**：合约状态分布、合约指标类型分布、各部门签约进度、签约累计趋势、得分评审状态分布；
   由 `AdminStats.vue` 异步加载，空数据给紧凑空态。

## 3. 数据口径

| 指标 | 口径 | 数据源 |
| --- | --- | --- |
| 我的待办 | 统一待办中心 `todo` 全部个人待办（含业务表投影与审批引擎） | `InboxService.page(KIND_TODO)` |
| 待我审批 | 仅审批引擎中分配给我、未处理的任务（线性节点 + 运行任务），是「我的待办」的子集 | `InboxService.count_approval_todo()` |
| 逾期任务 | 当前周期逾期排期任务数；无该口径时返回 `null` 显示 `—` | `workbench.admin.overdue_schedule` |
| 合约签约率 | 当前身份可见范围内的已签约 / 合约数 | `workbench.admin.dept_signing` 合计 |

`KpiItemSchema.value` 由 `int` 放宽为 `float`，签约率按百分比小数返回（`unit="%"`）。
`TodoItemSchema` 增加 `biz_type_label` / `dept_name` / `status_label` / `submitted_at`，
供待办行展示业务、部门与状态；审批节点暂无截止字段，`deadline` 保持为空。

## 4. 角色差异

- 管理员（`has_admin_privilege`）使用本布局，数据按业务身份的数据范围收敛。
- 业务身份仍进入 `BusinessPortal`，本轮未改。
- 快捷入口与 KPI 跳转全部以菜单路由 + 权限为准：无权限的页面不出现、不可点击。

## 5. 性能

本地开发环境（1440×1000，同一后端与数据，超管会话，预热后取第二次加载）：

| 指标 | 优化前 | 优化后 |
| --- | --- | --- |
| KPI 卡片可见 | 1152 ms | 689 ms |
| 统计图表就绪 | 1156 ms | 779 ms |
| `/perf/*` 请求数 | 2 | 2 |
| 重复请求 | 0 | 0 |

- 页面仍只发 `/perf/dashboard` 与 `/perf/user/identity/options` 两个请求；
- 统计区拆为异步组件（`AdminStats.vue`），首屏不再等待图表初始化；
- 保留原有 60 秒缓存与数据修订号失效策略，身份切换由整页重载兜底。

## 6. 验收

Playwright（operations 项目，Chromium）：

```text
floating-parity.spec.ts   4 passed   （含首页不出现入口、切页收起浮窗）
agent-console.spec.ts     3 passed   （智能问答页、悬浮助手、会话/任务页）
```

真实库身份核对（`GET /perf/dashboard`）：

| 账号 | audience | 我的待办 | 待我审批 |
| --- | --- | --- | --- |
| super | admin | 0 | 0 |
| operations | personal | 0 | 0 |
| head | personal | 0 | 0 |
| emt | personal | 2 | 1 |
| department | personal | 0 | 0 |

「待我审批」为「我的待办」子集，EMT 账号 2 项待办中 1 项为审批，与待办中心一致。

截图（`docs/perf/screenshots/workbench/`）：

| 文件 | 内容 |
| --- | --- |
| `01-light.png` | 浅色：头部、KPI、AI 洞察、待办与快捷入口 |
| `02-light-stats.png` | 浅色：周期进度与五张统计图 |
| `03-dark.png` | 深色首屏 |
| `04-dark-stats.png` | 深色统计区 |
| `05-assistant.png` | 「查看分析」打开右侧悬浮助手 |

## 7. 未做

- 周期切换（截图中的下拉）：需后端支持按周期取数并调整缓存 key，单独一轮。
- 业务身份工作台统一布局：本轮保留原个人门户。
- 待办截止时间：审批数据源暂无截止字段，未用提交时间冒充。

## 8. AI 智能简报（第二轮）

### UI

- 「AI 业务洞察」改为「AI 智能简报」：紧凑横向卡片，实测高度 80px（范围 72–88px）；
  左侧紫色图标 + 标题 + 一行说明，右侧「生成简报 →」。
- 删除原摘要文字、待审批数量与「去处理」入口，首屏不再堆叠统计文案。
- AI 元素用科技紫 `#7C3AED`（深色主题 `#A78BFA` 保证对比度），业务图标/数值仍用品牌色。

### 交互

| 场景 | 行为 |
| --- | --- |
| 点击「生成简报」 | 展开右侧助手并**自动提交**预设简报任务，无需再点开始 |
| 注入上下文 | `period_code/period_name/audience/departments/my_todos/pending_review/overdue` 与 `identity_key` 合并进 `page_context` |
| 分析中再次点击 | 只展开窗口，不重复发起（防并发） |
| 分析成功后再次点击 | 命中缓存，只展示上次结果（按钮文案变为「查看简报」） |
| 分析失败/取消 | 不写缓存，按钮保持「生成简报」，窗口内可重试 |
| 数据变化 | 数据修订号变化后缓存失效，下次点击重新生成 |
| 身份切换 | store 清空简报与消息并停止分析；服务端会话按 owner + 业务身份隔离 |

简报提示词要求：业务概况 / 战略执行 / 合约进度 / 风险预警 / 行动建议五段，
只用工具返回并经证据核验的事实，缺数据写「暂无数据」，区分「我的待办」与他人待办。

### 性能

- 首屏不调用模型；`/perf/*` 仍为 2 个请求、0 重复。
- 同环境 A/B：KPI 可见 722–746ms（替换前的洞察卡片 823ms 级），无回退。

### 验收

- mock SSE 端到端：自动提交 1 次、分析中重复点击不新增请求、成功后重复点击 0 新增请求、
  失败显示「模型不可用」且不写缓存。
- 截图：`06-brief-light.png`、`07-brief-dark.png`、`08-brief-running-mock.png`、`09-brief-error.png`。
- 真实模型端到端（`qwen-plus`）：27.1s 完成，按钮变为「查看简报」，回答含业务概况/数据结果/知识引用，
  证据面板 18 条全部「已核验」；截图 `10-brief-real.png`。

### 真实模型阻塞（既有问题，非本次引入）

- 现象：`/ai/agent/chat` 返回「处理失败」，日志为
  `Agent 轮次执行失败 ... ValueError 错误=结构化模型未返回有效结果`。
- 定位：`budgeted_call` 用 `with_structured_output(method="function_calling")`，会**强制**
  `tool_choice` 指向复杂 `Plan` schema；当前 glm-5.3（DashScope 兼容模式）对强制调用返回
  空响应（`content=""`、`tool_calls=[]`），而 `tool_choice="auto"` 与简单 schema 均正常。
- 影响：所有需要生成计划的问答都会失败（20:42 的普通问题同样失败），不限于工作台简报。
- 已处理：
  1. `budgeted_call` 增加兜底：强制调用返回空时改用 `tool_choice=auto` 重试并按 schema 解析工具参数，
     两次用量合并结算一次（单测覆盖，54 个 Harness 用例通过）。
  2. 实测该模型的函数调用对复杂 `Plan` schema 依然不稳定（auto 也返回空），
     **换成 `qwen-plus` 后完全正常**：同一简报请求 23.7s 完成，10 步计划 / 10 个工具 /
     18 条证据全部核验通过，结论对缺数据项显式写「暂无数据」。
- 结论：问题可解决，建议把默认模型从 `glm-5.3` 换成支持复杂函数调用的模型（当前验证用 `qwen-plus`）。
  临时验证用的模型配置行已删除，运行环境仍保持原默认配置。
