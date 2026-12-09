# docs/ai 索引与阶段进度

本目录只放 AI 相关的设计、审计与阶段记录。一次性报告归档到 `docs/history/`。

## 阶段进度

| 阶段 | 状态 | 文档 |
| --- | --- | --- |
| P1 通用 Agent Harness 迁移 | 已完成 | `harness-migration-p1.md` |
| P2 Runner / 会话 / SSE / Trace / 持久任务 | 已完成 | `agent-runtime-p2.md` |
| P3 智能问答、会话、悬浮助手 | 已完成 | `agent-console-p3.md`、`floating-assistant-parity.md` |
| P4 绩效业务工具（只读） | 已完成 | `perf-business-tools-p4.md` |
| P4.2 指标 AI 辅助与查重 | 已完成 | `index-ai-assist-p4-2-1.md`、`index-ai-duplicates-p4-2-2.md` |
| **P5.1 架构审计与技术选型** | **本次交付，待确认** | `p5-1-audit.md`、`p5-1-tech-selection.md`、`p5-1-gap-matrix.md`、`p5-1-architecture.md`、`p5-1-implementation-plan.md` |
| **P5.2 Agent Runtime 与流式输出** | **已完成，待确认** | `p5-2-runtime-streaming.md` |
| **P5.3 多智能体与 Skills** | **已完成，待确认** | `p5-3-multi-agent-skills.md` |
| **P5.4 智汇统一助手** | **已完成，待确认** | `p5-4-unified-assistant.md` |
| **P5.5 智标指标治理** | **已完成，待确认** | `p5-5-metric-governance.md` |
| **P6 指标库智能治理** | **已完成，待确认** | `p6-metric-library-governance.md` |
| **P7 合约编制与审核** | **已完成，待确认** | `p7-contract-intelligence.md` |
| **P8 智评** | **已完成，待确认** | `p8-contract-evaluation-intelligence.md` |
| **P9 分析与数据智能** | **已完成，待确认** | `p9-performance-data-intelligence.md` |
| P10 组织记忆与综合验收 | 未开始 | — |

## P5.1 文档导航

| 文档 | 内容 | 读者 |
| --- | --- | --- |
| `p5-1-audit.md` | PerfFast 现状：分层、已具备能力、缺口、真实模型实测基线、依赖与隐患 | 架构/开发 |
| `p5-1-tech-selection.md` | 8 个开源项目的 Adopt / Adapt / Reference / Reject 结论与许可证核对 | 架构/技术决策 |
| `p5-1-gap-matrix.md` | PerfFast × SopFast × 目标架构 的能力差异矩阵 | 开发 |
| `p5-1-architecture.md` | 目标架构与接口契约（Agent/Skill/SSE v2/Artifact/DataEvidence/RulePack/Memory） | 开发 |
| `p5-1-implementation-plan.md` | P5.2–P10 的分阶段计划、判据、风险、待确认事项 | 项目管理 |

## 阅读顺序

1. 只想看结论：本页「阶段进度」+ `p5-1-implementation-plan.md` §0。
2. 要评审架构：`p5-1-audit.md` §3–§5 → `p5-1-architecture.md`。
3. 要评审选型：`p5-1-tech-selection.md`。
4. 要接手开发：`p5-1-gap-matrix.md` → 对应阶段的实施计划小节。

## P5.1 验收结论

| # | 结论 | 依据 |
| --- | --- | --- |
| 1 | **执行框架不换**：LangGraph + 现有 Harness 是唯一 Runtime，P5.2–P10 全部在其上增量扩展 | `p5-1-tech-selection.md` §2；`p5-1-gap-matrix.md` §1 |
| 2 | **Deep Agents 只借鉴不引入**：能力重叠、强制升级 langchain-core/langgraph、硬依赖 anthropic 与 google-genai 两个未使用供应商 | 同上 §2.2（依赖已实测核对） |
| 3 | **文档解析引 Docling**，隔离为可选 extra + 独立 worker；MarkItDown 仅作 Office 兜底 | 同上 §4 |
| 4 | **记忆自建**，借鉴 LangMem 抽取与 Mem0 分层；Mem0 与 Phoenix 均不直接引入（后者受 ELv2 约束） | 同上 §3、§5 |
| 5 | **P5.2 的首要问题是时延不是功能**：真实模型下首事件最差 15 020ms，须把受理事件前移到任何模型调用之前 | `p5-1-audit.md` §4 |
| 6 | **业务侧最大风险是规则缺失**：红黑榜与底线指标无任何计算实现，必须业务先定规则 | `p5-1-implementation-plan.md` §6、§11 |

**本阶段改动范围**：仅新增 `docs/ai/` 下 5 份文档与本索引；未修改任何业务代码、ORM、迁移、配置或前端。

## P5.2 交付摘要

| 项 | 结果 |
| --- | --- |
| 缺陷修复 | 8 项（快路径校验、Skills 部分授权、数值核验、空结果语义、Skills、基准脚本、寒暄规则） |
| 并发治理 | 数据库级会话锁（新迁移 `20261221_ai_session_lock`），交互式与后台任务共用 |
| SSE 协议 | 新增 `accepted` / `stage` / `artifact`；`agent` 事件只代表真实执行主体 |
| Artifact | 7 种类型契约 + 确定性构建器 + 前端渲染组件 |
| 性能 | 首事件 7–8ms、简单问答 1 次模型调用、工具 P95 25ms、流式落库一致 100% |

详细清单、测试数字与风险见 `p5-2-runtime-streaming.md`。

## P5.3 交付摘要

| 项 | 结果 |
| --- | --- |
| Agent 注册 | `AgentRegistry` + `AgentSpec`，工具归属单一来源；7 个智能体（智汇 + 6 专业）均有真实工具 |
| 真实委派 | 每个专业智能体独立 `RunContext`，工具白名单取交集，预算/身份/冻结范围继承父任务 |
| 任务拆解 | `dispatch_plan` 产出 `SubTask`，交替步骤拆成串行子任务，`SubAgentResult` 由服务端写入 |
| Skills | 按归属 + 授权 + 上下文预算加载，Trace 记录名称/版本/归属 |
| 流式 | 新增 `subtask` 事件，`agent` 事件带 task_id/耗时/证据数；前端展示真实分工 |
| 性能 | 首事件 8–10ms；简单任务 1 次模型调用、0 子任务；工具最差 P95 135ms；多智能体未增加模型调用与 Token |

详细清单、测试数字与风险见 `p5-3-multi-agent-skills.md`。

## P5.4 交付摘要

| 项 | 结果 |
| --- | --- |
| 统一入口 | 4 个入口共用同一 Runtime/会话协议/SSE/Artifact/Trace；新增 `scene` 会话归类 |
| 制度问答 | 复用 RAG；新增「入库时间」作为来源版本；知识库无制度原文时如实返回未命中 |
| 待办助理 | `perf_todo_brief`：按考核周期结束日期判定逾期/即将到期，固定规则打分，只读 |
| 自然语言导航 | `perf_navigate`：只返回当前身份可访问的真实菜单页，输出 navigation 产物 |
| 角色化引导 | `POST /ai/agent/suggestions`：按权限与页面场景生成快捷提问，无模型调用 |
| 性能 | 待办/导航 0 次模型调用；工具最差 P95 50.7ms；后台 166 单测 + 6 真实库集成测试通过 |

详细清单、测试数字与风险见 `p5-4-unified-assistant.md`。

## P5.5 交付摘要

| 项 | 结果 |
| --- | --- |
| 智标 Agent | `index` 扩为 7 工具（检索/查重/推荐/健康度/影响分析 + 原查询），新 Skill `metric-governance` |
| 语义检索 | 结构化过滤 + 关键词 + pgvector 语义，复用 P4.2 指标目录（增量同步、不重建向量库） |
| 智能查重 | 完全重复 / 高度相似(≥0.8) / 可能相关(0.55–0.8)，只作辅助建议 |
| 健康度 | 固定权重评分 `100 − 15×未通过 − 5×提示`，问题清单可回溯 |
| 变更影响 | 战略/数据需求/版本/在途审批为已确认关联；合约按名称匹配标注为潜在影响 |
| 性能 | 工具最差 P95 50.3ms；修掉查重工具内部隐藏的模型调用（4.2s → 8.7ms） |
| 前端 | 指标详情抽屉「健康度诊断 / 变更影响」按钮，复用全局悬浮助手 |

详细清单、测试数字与风险见 `p5-5-metric-governance.md`。

## P6 交付摘要

| 项 | 结果 |
| --- | --- |
| 检索与查重 | 词项/同义词统一、候选上限可配置；阈值 4 项进配置；检索评估 P@1 0.93 / R@5 1.00 / MRR 0.96 |
| 提交前查重 | 600ms 防抖、过期结果作废、提交前强制补查、详情按需相似指标 |
| 智能生成 | 整稿覆盖改为逐字段采纳（采纳/全部采纳/撤销/保留已编辑），生成不改表单 |
| 健康度 | 七维规则 + 可配置权重与扣分 + 未评估维度 + 规则版本 `index-health/v1` |
| 治理建议 | 七类建议；合约/在途/变更历史阻断无条件废弃，合约按名称快照只算潜在影响 |
| 批量诊断 | ≤50 同步、>50 入持久任务队列；分段有界并发、短会话、可取消/重试 |
| 性能 | 单指标健康度 P95 20.1ms、检索 31.7ms、批量 60 条 ≤79ms（真实 PG，向量关闭） |
| 测试 | 后端 AI 回归 194 passed、P6 真实库 5 passed、前端 9 passed + 页面 E2E 9 passed |

详细清单、测试数字与风险见 `p6-metric-library-governance.md`。

## P7 交付摘要

| 项 | 结果 |
| --- | --- |
| 编制顾问 | 合约上下文/历史对比/指标推荐/草稿检查；推荐复用智标，采纳只写本地草稿 |
| 文档解析 | 统一管线 + 持久任务；DOCX/XLSX 原生解析与来源定位；PDF 依赖未装时明确不支持 |
| RulePack | `contract-review/v1` 20 条结论；强制阻断只复用现有提交校验；内容哈希 + 规则版本缓存 |
| 审核简报 | 确定性统计 + 可选 AI 风险分析；版本缓存/异步任务；意见只回填草稿 |
| 智约 | 4 个只读工具 + `contract-governance` Skill；跨域推荐委派智标 |
| 性能 | 审查 P95 14.2ms、简报 32.6ms、上下文 18.6ms（真实合约 5 条指标） |
| 测试 | P7 单测 51、真实库 4、P6 批量 10、E2E 2、Vitest 108、AI/合约回归见文档 |

详细清单、测试数字与风险见 `p7-contract-intelligence.md`。

## P8 交付摘要

| 项 | 结果 |
| --- | --- |
| 数据证据 | 复用 `data-collection-evidence/v1`，稳定 ID/名称/正文三级匹配 + 12 条质量规则；候选不自动成为正式证据 |
| 智能自评 | 确定性事实草稿；逐项采纳/撤销只改前端本地表单；批量复用 TaskStore，默认零模型调用 |
| 智能初审 | `contract-evaluation-review/v1` 19 条规则；评分复算只用现有 Decimal 计算链；差异与版本绑定简报 |
| 红黑榜 | 只有属性标签与人工字段，无正式算法；一律 `unassessed`，不自动排名/扣分/否决 |
| 智评 Agent | 6 个只读工具 + `evaluation-governance` Skill；Agent 共 8 工具，跨域委派智标/智约/智数 |
| 前端 | 自评 AI 面板、初审规则审查、校准审核简报；采纳可撤销，深浅主题截图与 E2E |
| 性能 | SQLite 50 项：上下文/证据/审查/差异/简报 P95 36–47ms；简报 SQL 固定 20 条 |
| 测试 | P8 专项 59、P8+评价/迁移 102、扩展 AI 回归 224、真实 PG 只读 15、前端 110、E2E 2 |

详细清单、测试数字与风险见 `p8-contract-evaluation-intelligence.md`。

## P9 交付摘要

| 项 | 结果 |
| --- | --- |
| 智析 | 统一分析上下文 + 概览/趋势/贡献/RulePack `performance-analysis/v1` + 8 段式报告 |
| 智数 | 需求草稿建议、六维质量诊断、证据覆盖、自然语言受控查询、统计口径问答 |
| 口径 | 仅已生效状态参与统计；待评价/草稿/缺失只计缺口，不补 0；两套得分尺度分开 |
| 多智能体 | 智析 6 工具 / 智数 10 工具 + `performance-analysis`、`data-governance` Skill |
| 前端 | 6 个业务页面接入统一 AI 抽屉，报告可导出 Markdown，默认收起 |
| 性能 | SQLite 40 部门/80 指标：概览 P95 43.8ms、风险 99.6ms、报告 104.4ms；零模型调用 |
| 测试 | P9 专项 33、相关后端 89、AI 全量 203、前端 113 |

详细清单、未验证项与业务验收条件见 `p9-performance-data-intelligence.md`。
**下一步**：等待 P9 确认后进入 P10（组织记忆与综合验收）。
