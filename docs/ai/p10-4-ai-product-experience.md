# P10.4 AI 业务体验统一

> 状态：代码与自动化测试完成，**待确认**。
> 边界：沿用 LangGraph + Agent Harness 与现有七个业务角色；未新增智能体、工具、微服务或中间件；
> 未修改业务计算、审批、评分与数据权限；未提交 Git、未推送、未部署。

## 0. 结论摘要

| # | 结论 | 依据 |
| --- | --- | --- |
| 1 | 全局悬浮助手与独立问答页共用同一套会话、SSE、快捷提问与回答操作，不再各自维护一套入口逻辑 | §2、§3 |
| 2 | Trace 改为「普通结论摘要 + 可展开执行过程 + 按需高级详情」三层信息，普通用户默认只看到真实参与方、证据、记忆与降级提示 | §4 |
| 3 | 指标卡与图表只使用已核验且无冲突的事实；冲突事实在明细表标注「数值冲突」并隐藏确定数值 | §5 |
| 4 | 结构化产物补充来源/版本、未知类型安全降级、简报正文复制；智析报告补齐 Markdown 复制 | §5、§6 |
| 5 | 记忆治理列表展示来源对象与版本，来源失效明确标注「来源已失效」 | §7 |
| 6 | 会话切换会终止上一轮流式请求；旧请求晚到的事件不能污染新会话、新回答或全局忙碌状态 | §8 |

## 1. 入口与交互审计

| 入口 | 组件/路由 | 会话协议 | 快捷提问 | 结构化结果 | 本轮结论 |
| --- | --- | --- | --- | --- | --- |
| 全局悬浮助手 | `AgentLauncher` → `AgentFloatingWindow` | 同一 `/ai/agent/chat/stream` | 改为后端角色/页面建议，失败退回通用引导 | `AgentResultRenderer` + `AgentArtifacts` | 统一 |
| 独立智能问答 | `views/module_ai/agent/index.vue` + `AgentChatCore` | 同上 | 后端建议，页面/筛选变化后刷新 | 同上 | 统一 |
| 工作台 AI 入口 | `AdminWorkbench` → `requestAgentOpen` | 同上，`scene=workbench` | 页面建议 | 报告/指标卡 | 复用 |
| 指标库 AI | 详情抽屉 → `requestAgentOpen`；指标中心 AI 抽屉 | 同上 / 指标 AI 接口 | 指标页建议 | 产物 + 逐字段采纳 | 复用 |
| 合约编制与审核 | 合约页 AI 抽屉/悬浮助手 | 同上 | 合约页建议 | checklist/brief/table | 复用 |
| 绩效评价 AI | 自评/初审/校准 AI 面板 | 同上 | 通用建议 | evidence_list/checklist/brief | 复用 |
| 绩效分析 AI | `insight-ai-drawer` | 专用确定性接口 | — | 8 段报告 + 表格 | 补复制 |
| 数据中心 AI | 同一 `insight-ai-drawer`（data 模式） | 专用确定性接口 | — | 质量/覆盖/需求建议 | 复用 |
| 组织记忆治理 | `MemoryDrawer` | `/ai/memory/*` | — | FaTable + 表单 | 补来源列 |

审计结论：入口数量多但底层协议已经统一，真正重复的是「回答操作」和「快捷提问」两处，本轮只收敛这两处，不强制所有业务场景采用同一视觉形态。

## 2. 会话与流式交互

| 能力 | 实现 |
| --- | --- |
| 会话创建/切换/历史 | 沿用 P2/P3 持久会话；账号或业务身份变化清空本地会话缓存 |
| 流式输出 | 沿用 SSE，正文按动画帧合并刷新，避免每个分片重渲染 Markdown |
| 停止生成 | 中断本地请求并标记未完成消息；服务端按段落库，已生成内容不丢 |
| 错误重试 | 失败消息保留原问题，重试删除失败轮次后重新发送 |
| 复制回答 | 独立问答页与悬浮窗在回答下方提供复制；复用 `FaCopyButton`，不重复实现剪贴板兼容 |
| 旧请求隔离 | 每个请求持有自己的 `AbortController`；只有当前请求能更新全局 `busy/error`，旧请求的 `content/error/done` 全部丢弃 |
| 重复请求防护 | `busy` 阻止并发发送；切换会话先 `stop()`，避免旧流写入新会话 |
| 页面切换/最小化 | 沿用 SopFast 交互：切页收起、会话保留；最小化恢复同一会话；未做无依据的拖拽重构 |

**修复的真实问题**：用户停止生成后立刻重新提问，旧请求的 `finish()` 可能把新一轮的 `busy` 置为 false、把 `controller` 置空，造成「看起来空闲但仍在流式回答」，再次发送会形成并发请求。现在收尾逻辑只对当前请求生效。

## 3. 页面感知与快捷提问

- 页面上下文契约保持 `page/title/path/entity/filters + scene + identity_key`；后端 `page_defaults` 仍可解析 `dept_id/period_id/period_code`，并作为工具参数缺省值。
- 页面上下文只用于定位与提示；身份、权限与数据范围仍由后端按登录会话重新计算。
- 快捷提问由 `POST /ai/agent/suggestions` 根据服务端权限与页面生成，零模型调用、零数据库查询。
- 悬浮窗不再硬编码三条通用问题：优先展示后端建议（如合约页的「本页合约情况」、指标页的「指标口径」），无建议时才退回通用引导。
- 相同页面/筛选去重请求；切换页面、筛选变化或重新展开时刷新；失败不记住页面键，下次仍会重试。

## 4. Trace 与可解释性

### 4.1 普通视图

完成后默认显示一行真实摘要：

```
由 智汇、智标 完成 · 证据 3 项 · 知识来源 1 篇 · 记忆 1 条
```

并直接标出风险：`回答模型异常，已降级为证据原文`、`数值未通过核验，已回退为证据原文`、`证据不足或不一致 N 项`。

展开「执行过程」可看：意图、子任务分工与依赖、技能版本、注入/引用记忆、证据与知识来源数量、真实工具步骤与耗时、证据核验比例、异常。

### 4.2 高级详情

按需展开，只展示服务端真实字段：

| 分组 | 字段 |
| --- | --- |
| 路由 | `execution_level`（L0–L3）、`plan_mode`（fast/model/fallback/provider/none） |
| 模型 | 模型名、模型调用次数、Token、总耗时 |
| 预算 | 模型/工具/Token 已用量与上限、时长上限 |
| 执行 | 工具调用次数、只读步骤去重数 |
| 产物 | 证据条数、结构化产物个数 |
| 记忆 | retrieved / matched / injected / filtered / source_invalid / cited / tokens / 关键词或向量 |

不展示系统提示词、密钥、完整内部异常堆栈；不模拟「思考过程」；注入数不等于引用数，二者分开显示。

**后端配合**：`AgentRunner._trace` 的 `budget` 改为 `budget_configuration()`，同时下发 `max_*` 与 `used`，避免前端猜测预算上限。

## 5. 事实、冲突与 Artifact 渲染

| 问题 | 处理 |
| --- | --- |
| 部分核验/证据不足的事实被当作结论卡片 | 指标卡只保留 `verification_status=verified` 且无冲突的事实 |
| 图表可能画出未核验或冲突数值 | 图表只使用已核验、无冲突的事实；其余在明细表展示状态 |
| 同一指标多来源冲突仍显示一条确定数值 | 冲突行显示「数值冲突」和 `—`，并在结果区给出黄色提示；不展示任何候选数值 |
| 未知 Artifact 类型导致空白且无解释 | 未知卡片安全降级为「暂不支持展示该产物类型」，不影响同条回答其他产物 |
| 产物无法回溯来源 | 卡片底部展示证据条数与 `version`（规则/数据版本） |
| 报告类产物无法复制 | `brief` 产物提供复制；智析报告在「导出 Markdown」旁提供复制 |

Artifact 契约仍为 8 类：`metric_cards / table / line_chart / bar_chart / checklist / brief / evidence_list / navigation`。图表数值只来自后端结构化数据，前端不参与业务计算。

## 6. 智能报告

- 智析报告继续使用固定 9 段结构：核心结论、绩效概览、战略完成情况、关键数据与趋势、部门及指标差异、风险与数据缺口、待核查事项、改进建议、数据来源及统计口径。
- 已有「导出 Markdown」保留；本轮补齐「复制 Markdown」，复用同一 `reportToMarkdown`，不新建报告设计器。
- 未引入 Excel/PDF 重型依赖。仓库已有 `FaExcelExport` / `excel_util` 的表格导出能力，但报告由多段正文、结论与图表组成，不是单一二维表，直接套用会丢失结构；本轮不强行复用，保留 Markdown 并记录后续扩展条件（先定报告工作簿模板，再复用现有导出器）。

## 7. 组织记忆治理

- 列表新增「来源」列：`source_type · object_type#object_id · v{source_version}`；来源失效时追加「来源已失效」。
- 状态筛选补齐 `superseded`（已替代）与 `rejected`（已驳回），与后端状态枚举一致。
- 候选、确认、纠正、撤销、删除沿用 P10.2/P10.3 接口与权限；本轮不新增自动确认，不擅自授权。
- Trace 中的记忆仍区分注入与引用；来源失效、权限过滤在高级详情可见。

## 8. 修改文件

| 文件 | 说明 |
| --- | --- |
| `frontend/web/src/components/ai-agent/AgentChatCore.vue` | 回答复制；页面变化刷新快捷提问 |
| `frontend/web/src/components/ai-agent/AgentFloatingWindow.vue` | 使用后端快捷提问、回答复制、展开时刷新建议 |
| `frontend/web/src/components/ai-agent/AgentLauncher.vue` | 页面变化预取建议；不可用入口不发请求 |
| `frontend/web/src/components/ai-agent/AgentTrace.vue` | 普通摘要 + 执行过程 + 高级详情；风险与降级提示 |
| `frontend/web/src/components/ai-agent/AgentArtifacts.vue` | 未知类型降级、来源/版本、简报复制 |
| `frontend/web/src/components/ai-agent/AgentResultRenderer.vue` | 仅展示已核验事实；冲突不展示数值 |
| `frontend/web/src/components/ai-agent/MemoryDrawer.vue` | 来源/版本列、状态筛选补齐 |
| `frontend/web/src/views/module_perf/components/insight-ai-drawer.vue` | 报告 Markdown 复制 |
| `frontend/web/src/api/module_ai/agent.ts` | Trace 预算/等级/去重类型与冲突字段 |
| `frontend/web/src/store/modules/agent.store.ts` | 旧请求隔离、会话切换中止、建议去重 |
| `backend/app/modules/ai/agent/runner.py` | Trace 下发预算上限与已用量 |
| `frontend/web/src/components/ai-agent/__tests__/*.spec.ts` | 新增 Trace 高级详情、冲突、未知产物断言 |
| `frontend/web/src/store/modules/__tests__/agent.store.spec.ts` | 新增旧请求晚到、建议去重断言 |
| `backend/tests/test_ai_agent_runtime.py` | 断言 Trace 预算上限/已量与执行等级 |

## 9. 验证

| 项 | 结果 |
| --- | --- |
| 前端全量 Vitest | 119 passed（26 个文件） |
| 前端类型检查 | `vue-tsc --noEmit --skipLibCheck` 通过 |
| 前端生产构建 | 通过（24.23s） |
| 相关后端测试 | `test_ai_agent_runtime.py`、`test_ai_orchestration.py`、`test_agent_eval.py` 通过 |
| AI 专项全量 | 385 passed / 40 skipped（7m59s，P10.3 基线 381/37，范围更宽） |
| 真实模型 | glm-5.3 有记忆回答正确，1 次调用，Token 2077→2107，`cited=1` |

## 10. 未验证与限制

| # | 事项 | 说明 |
| --- | --- | --- |
| 1 | Playwright 本轮未通过 | 使用只读 5198/8018 环境运行 `agent-console.spec.ts`，3 个用例因 `super.json` 登录态过期落到登录页而失败；`test:e2e:auth --account=operations` 重采也返回 `Unexpected end of JSON input`。不是页面断言失败，需在正常开发环境重采登录态后重跑 |
| 2 | 未实现窗口拖拽 | 沿用 SopFast 的停靠/最小化交互；无明确需求不做视觉重构 |
| 3 | 报告 Excel/PDF | 未引入重型依赖；现有 Excel 导出器与报告结构不直接匹配，保留 Markdown |
| 4 | 快捷提问规则仍为固定集合 | 由后端按权限/页面生成，新增页面能力时需同步 `suggestions.py` 规则 |
| 5 | 复制能力依赖浏览器剪贴板 | `FaCopyButton` 已有兼容降级；无剪贴板权限时提示失败，不影响回答 |

## 11. 回滚

- 前端回滚：还原上述 `components/ai-agent/*`、`store/modules/agent.store.ts`、`api/module_ai/agent.ts`、`insight-ai-drawer.vue`。
- 后端回滚：还原 `runner.py` 的 `budget` 字段；无数据库迁移。
- 所有改动不改变业务数据与正式计算，回滚不影响已落库会话与消息。
