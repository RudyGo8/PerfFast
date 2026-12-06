# 全局 AI 悬浮助手与 SopFast 对齐

> 参考：SopFast `feature@da5fd07` 的 `components/sop-ai/`。
> 范围：仅悬浮入口、停靠窗、头像、过程展示与布局；后端 API、业务上下文、权限与
> Agent Store 适配 PerfFast。未迁移 S&OP 的 SPU / 渠道 / 能力查询等业务逻辑。

## 1. 源码映射

| SopFast | PerfFast | 处理 |
| --- | --- | --- |
| `SopAiAvatar.vue` | `AgentAvatar.vue` | 逐行复制，仅将 `sop-ai-*` 前缀改为 `agent-ai-*`；SVG、渐变、阴影、眨眼/微笑动画不变 |
| `AnalysisLauncher.vue` | `AgentLauncher.vue` | 复制入口与浮层样式；权限、上下文、Agent Store 换成 PerfFast 版本 |
| `AnalysisWorkspace.vue` | `AgentWorkspace.vue` | 复制停靠布局；挂载位置改为包裹 `#app-content` |
| `AnalysisWindow.vue` | `AgentFloatingWindow.vue` | 复制窗口骨架与全部 CSS；消息/证据/Trace 接 PerfFast store |
| `AnalysisProcess.vue` | `AgentProcess.vue` | 复制过程折叠面板与样式；数据结构映射为 `AgentTraceStep` |

修改 [layouts/index.vue](../../frontend/web/src/layouts/index.vue)：用 `AgentWorkspace` 包住
`#app-content`，移除原全局浮层里的 `AgentLauncher`，避免重复入口。

## 2. 视觉与交互

- 入口：46×46，`right: 16px`，`top: max(96px, calc(38% - 100px))`，无背景/无边框；
  头像自带冰蓝光晕与悬浮动画，指针移动时眼睛跟随；`prefers-reduced-motion` 下静止。
- 展开：停靠右侧，宽度 `clamp(300px, 28vw, 340px)`；窗口圆角 12px、
  `0 6px 20px rgb(0 0 0 / 8%)` 阴影、1px 品牌边框；头部/范围栏/页签/正文/输入区
  与 SopFast 同结构。
- 最小化：销毁窗口内容、收起停靠栏，入口恢复；再次点击恢复同一会话。
- 关闭：收起停靠栏，保留 store 中的会话与消息。
- 跨页面：与 SopFast 一致，切换路由即收起浮窗，只有再次点击入口才展开；
  会话与消息保留在 store 中，重新展开可见上一轮内容，范围栏随当前页面更新。
  进入首页/个人中心等壳层页、完整问答页或权限/账号变化时同样收起。
- 主题：全部使用 `--brand-*`、`--el-*` 与 `color-mix`；`html.dark` 下窗口边框、
  阴影、头像变量均按 SopFast 定义。
- 响应式：`width <= 1100px` 时工作区改为上下分区，助手占下方 52% 高度，
  页面无横向溢出。
- 拖动：SopFast 最新 feature 的窗口是固定停靠栏，其单测明确
  “固定停靠后无需拖动和窗口尺寸订阅”；本轮保持该行为，未自创拖动。

## 3. 与 PerfFast 的适配

- 权限：`module_ai:agent:query`；完整问答页（`AiAgent`）隐藏入口。
- 页面范围：与 SopFast 一致，入口只出现在业务页。兜底上下文对所有路由都成立，
  因此壳层页（`meta.shellRoute`：首页 `/home`、个人中心 `/fastlink/profile`）要显式排除，
  否则首页也会出现悬浮入口。
- 上下文：复用 `agentPageContext`（页面、标题、实体、筛选）；范围栏只展示
  当前页面与筛选，不复制业务响应。
- 状态：复用 `useAgentStore`；浮窗与问答页共享会话、流式消息、Trace、证据与预算。
- 消息：用户气泡、助手 Markdown、`AgentProcess` 执行过程、`AgentResultRenderer`
  指标/证据/知识引用；窄栏隐藏完整证据表，避免横向裁切。
- “在完整助手中继续”：跳转 `/#/ai-assistant/agent?session_id=...`。
- 真实模型：`glm-5.3`，问题“当前组织一共有多少个部门？”，浮窗内完成
  `intent → plan → step → tool → evidence → content → done`；
  回答 38 个部门，证据 `组织部门数量=38` 为 `verified`，Trace 显示
  11.8s / 4482 tokens。

## 4. 验收

```text
Playwright（operations，Chromium）
  floating-parity.spec.ts   4 passed
    - 入口/展开/最小化三态：PerfFast vs SopFast 几何与样式断言
    - 窄屏上下停靠：两系统 dock 宽度一致、页面无横向溢出
    - 切换页面收起浮窗、最小化恢复与会话保留（工作台 → 指标库）
    - 首页不出现入口，业务页显示
  agent-console.spec.ts     3 passed（P3 回归，选择器已更新）

Vitest
  agent-sse / agent-result-renderer / agent.store  10 passed

vue-tsc --noEmit --skipLibCheck                  通过
eslint（新增/修改文件）                            通过
```

几何对比（1440×900，两系统同视口）：

| 元素 | PerfFast | SopFast | 结论 |
| --- | --- | --- | --- |
| 入口 | 46×46，x=1378，y=219 | 46×46，x=1378，y=219 | 一致 |
| 停靠栏 | 340×802 | 340×806 | 宽度一致，高度差来自应用顶栏 |
| 窗口 | 328×778，圆角 12px | 328×782，圆角 12px | 宽度/圆角/阴影一致 |
| 窗口阴影 | `0 6px 20px rgb(0 0 0 / 8%)` | 同左 | 一致 |

截图（`docs/ai/screenshots/floating-parity/`）：

| 文件 | 内容 |
| --- | --- |
| `01-perf-launcher.png` / `04-sop-launcher.png` | 两系统悬浮入口 |
| `02-perf-expanded.png` / `05-sop-expanded.png` | 两系统展开态 |
| `03-perf-minimized.png` / `06-sop-minimized.png` | 两系统最小化 |
| `02b-perf-dark.png` / `05b-sop-dark.png` | 深色主题 |
| `07-perf-cross-page.png` | 切换页面后入口保留、浮窗收起 |
| `08-perf-narrow.png` / `09-sop-narrow.png` | 1000px 窄屏上下停靠 |
| `10-real-answer.png` / `11-real-evidence.png` | 真实模型回答与证据页签 |
| `12-real-minimized.png` | 真实回答后最小化 |

> SopFast 截图只启动其前端（5182），用户/菜单/业务接口用 Playwright 路由 mock 固定，
> 不连接其 T42 数据库；PerfFast 使用本地开发后端与真实模型。

## 5. 未纳入

- 拖动/缩放窗口：SopFast 当前实现无此交互，保持一致。
- S&OP 的 SPU、渠道、竞品能力查询与页面预设问题：属于业务上下文，不迁移。
- 完整问答页的消息布局未改；本轮只对齐全局悬浮助手。
