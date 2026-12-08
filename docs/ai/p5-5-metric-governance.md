# P5.5 智标：指标智能治理 Agent

> 基线：`feature`（含 P5.1–P5.4）。
> 范围：只实施 P5.5；未改指标主数据、审批流与权限体系，未新增长期依赖、未新增数据库迁移。
> 运行时沿用 P5.3 的 LangGraph + Harness + Supervisor 多智能体架构。

## 1. 建设目标与最终能力

把指标全生命周期里「查、防重、荐、诊、评」五类分析接入「智标」专业智能体，
复用既有指标库服务、指标 AI 顾问服务（推荐/查重/体检）与指标语义目录（pgvector 增量同步），
**不重建 Runtime、不重建向量库、不复制业务规则**。

| 能力 | 实现 | 关键约束 |
| --- | --- | --- |
| 语义检索 | `perf_metric_search` | 结构化过滤 + 关键词 + 向量语义；只返回当前身份可见的启用指标 |
| 智能查重 | `perf_metric_duplicates` | 精确同名 + 定义/公式语义相似；三级风险（完全重复/高度相似/可能相关） |
| 智能推荐 | `perf_metric_recommend` | 结构化筛选 + 语义召回 + 规则排序；每条带真实匹配依据 |
| 健康度诊断 | `perf_metric_quality` | 确定性规则 + 固定权重评分；支持草稿与已有指标 |
| 变更影响 | `perf_metric_impact` | SQL 查真实关联：战略、合约、数据需求、版本、在途审批 |

全部工具 `side_effect=read`、无审批要求、**工具内不调用模型**。

## 2. 阶段一：现状审计与复用矩阵

| 能力 | 已有 | 复用方式 | 涉及文件 | 风险 |
| --- | --- | --- | --- | --- |
| 指标主数据（名称/编号/类型/分类/定义/目标/取数源/责任部门/版本/状态） | 已有 | 直接读 `biz_index_library` 与版本表 | `perf/index/model.py` | 无 |
| 指标变更/新增/废弃/收录审批 | 已有（工作流引擎） | **不接入写路径**，只读关联单据 | `perf/index/change_service.py` | AI 不得绕过审批 |
| 指标向量目录与混合检索 | 已有（P4.2） | 复用 `IndexSemanticCatalog`（增量同步、咨询锁、TTL 缓存） | `perf/index_ai/semantic.py` | 未重复建库 |
| 指标 AI 辅助填写 | 已有 | 保持原样（新增/变更弹窗） | `perf/index_ai/service.py` | 无 |
| 推荐/查重/体检服务 | 已有 `IndexAdvisorService` | 包装为工具，关闭内部 LLM 复核 | `perf/index_ai/service.py` | 已修：工具内隐藏模型调用 |
| Supervisor 注册与调度 | 已有 `AgentRegistry` | 智标（`index`）扩工具集，工具归属单一来源 | `harness/agents.py`、`perf/ai_tools/agents.py` | 无 |
| Artifact / Evidence / Trace / SSE | 已有 | 复用 `table`、`checklist` 与证据册 | `harness/artifact.py` | 无 |

**差距与补齐**：语义检索（原来只有关键词分页）、变更影响分析（原来没有）、
健康度评分口径（原来只在草稿体检里隐含）、工具层的模型隔离（原来 `duplicates` 内部调模型）。

## 3. 阶段二～五：工具与业务规则

### 3.1 语义检索 `perf_metric_search`

数据流：结构化过滤（`IndexLibraryService.page`：类型/分类/部门/状态/可用）→ 语义召回
（`IndexSemanticCatalog.search_dense`，未启用或失败自动降级）→ 关键词重合（中文双字滑窗 + 英文词）
→ 打分排序去重。

- 打分：名称完全一致 100 + 文本匹配度 ×60 + 语义相似度 ×40（语义分先截断到 ≥0）；
- 输出含编号、名称、类型、分类、定义摘要、匹配度、匹配理由与语义分；
- 命中/未命中都给确定性答复；有命中数量事实供证据册核验。

### 3.2 智能查重 `perf_metric_duplicates`

复用 `IndexAdvisorService.duplicates`（精确同名 → 向量语义 → 关键词降级）：

| 层级 | 判定 |
| --- | --- |
| 完全重复 | 名称归一后完全一致（`match_type=exact`） |
| 高度相似 | 语义相似度 ≥ 0.8 |
| 可能相关 | 语义相似度 0.55–0.8 |

阈值来自 `SEMANTIC_DUPLICATE_THRESHOLD`（默认 0.5，可配置）；**未做真实样本阈值校准**，
因此只作辅助建议，不替代既有强制校验（同名确认是既有规则，不改）。
**本轮修复**：工具调用时 `use_llm=False`，去掉原先单次 4.2s 的隐藏模型调用。

### 3.3 智能推荐 `perf_metric_recommend`

复用 `IndexAdvisorService.recommend(use_llm=False)`：部门职能 + 战略关联 + 历史合约使用 + 语义召回，
排序后返回匹配度、匹配字段、历史使用次数与推荐理由。理由来自真实匹配项；LLM 只在 Harness
汇总阶段解释，不在工具内生成。

### 3.4 健康度诊断 `perf_metric_quality`

复用 `IndexAdvisorService.check(use_llm=False)` 的确定性规则（完整性/规范性/一致性/可衡量性/重复性），
评分规则**显式固定**：

```text
score = max(0, min(100, 100 − 15 × 未通过项数 − 5 × 提示项数))
```

- 数据来源：指标库字段 + 精确/语义查重结果，全部可回溯到问题清单；
- 缺失数据处理：已有指标不诊断「衡量维度」（主数据未单列该字段），并在 warnings 里说明；
- 问题清单按 `fail / warn / pass` 映射为 `block / warn / info` 的 checklist 产物。

### 3.5 变更影响分析 `perf_metric_impact`

| 关联 | 查询 | 性质 |
| --- | --- | --- |
| 战略 | `biz_strategy_l2.index_id` | 已确认（稳定 ID） |
| 数据需求 | `biz_data_demand_index.index_id` | 已确认（稳定 ID） |
| 经营合约 | `biz_contract_target.index_name = 指标名称` | **潜在影响**：合约按名称快照引用，改名/改口径需人工复核 |
| 历史版本 | `biz_index_library_version` 计数 | 已确认 |
| 在途审批 | `biz_index_change` 未终态单据 | 已确认 |

返回「已确认关联 / 在途审批 / 版本数」，并固定提示合约关联的名称匹配口径。

## 4. 阶段六：多智能体接入

- 智标（`index`）工具集扩为 7 个：`perf_query_indexes`、`perf_index_detail` + 5 个 `perf_metric_*`；
- 新 Skill `metric-governance`（工具 5 个、归属 `index`、5 个场景），与 `index-management` 并存；
- 工具归属仍只由 `AgentSpec.tools` 声明；权限门 `module_perf:index:query` 不满足时整组工具不进入本轮；
- 简单任务走 `plan_from_tools` 快路径（意图 1 次模型调用，无子任务）；跨域任务仍由 Supervisor 拆解。

## 5. 阶段七：前端接入

| 页面 | 接入 |
| --- | --- |
| 指标详情抽屉 | 新增「健康度诊断」「变更影响」两个按钮，`requestAgentOpen` 唤起全局悬浮助手，携带 `entity=index` + `index_id` |
| 指标库 / 指标管理 | 页面级快捷提问（指标口径、指标推荐）由 `/ai/agent/suggestions` 按权限下发 |
| 指标新增 / 变更 | 沿用既有 AI 辅助填写与查重面板，未改动 |

约束：不新增聊天界面、不阻塞页面加载、按需调用；权限以服务端为准。
i18n 词条已同时加入 `zh.json` 与 `en.json`。

## 6. 架构

```mermaid
flowchart TD
    U[用户：找指标 / 怕重复 / 要推荐 / 做体检 / 评估变更] --> H[智汇 Supervisor]
    H --> M[智标 Agent<br/>工具白名单：7 个指标工具]
    M --> R[统一 Runtime<br/>plan → execute → verify → synthesize]

    R --> T1[perf_metric_search<br/>结构化过滤 + 关键词 + 向量]
    R --> T2[perf_metric_duplicates<br/>精确 + 语义三级]
    R --> T3[perf_metric_recommend<br/>部门/战略/历史 + 语义]
    R --> T4[perf_metric_quality<br/>规则 + 固定权重评分]
    R --> T5[perf_metric_impact<br/>战略/合约/需求/版本/在途]

    T1 --> C[IndexSemanticCatalog<br/>pgvector 增量同步 + TTL 缓存]
    T2 --> A[IndexAdvisorService<br/>use_llm=False]
    T3 --> A
    T4 --> A
    T5 --> DB[(PostgreSQL<br/>指标库/战略/合约/需求/审批)]

    T1 --> E[EvidenceBook<br/>事实与来源核验]
    T2 --> E
    T3 --> E
    T4 --> E
    T5 --> E
    E --> AR[Artifact<br/>table / checklist]
    AR --> S[SSE：plan/tool/evidence/artifact/content/done]
    S --> UI[前端：Trace + 产物 + 指标详情跳转]
```

## 7. 真实数据与性能

### 7.1 真实库集成测试（`AI_INTEGRATION_PG=1`，向量关闭以避免外部 embedding 调用）

```text
tests/test_ai_p55_integration.py     6 passed
```

| 用例 | 结果 |
| --- | --- |
| 语义检索 | 返回真实启用指标，每条带匹配理由与匹配度；无权限时为空 |
| 查重（真实指标名） | 命中同名的「完全重复」，层级 high，事实含同名数量 |
| 推荐 | 每条有理由与历史使用次数，均来自真实数据 |
| 健康度 | 评分 = 100 − 15×fail − 5×warn（逐项复算一致）；不诊断衡量维度 |
| 影响分析 | 版本数与库内一致；仅返回四类真实关联；固定提示合约按名称匹配 |
| 只读性 | 五个工具执行前后指标库行数与 `updated_at` 不变 |

### 7.2 工具时延（真实 PostgreSQL，每工具 9 次，向量关闭）

| 工具 | P50 | P95 |
| --- | --- | --- |
| `perf_metric_search` | 9.0 ms | 9.9 ms |
| `perf_metric_duplicates` | 8.7 ms | 10.9 ms |
| `perf_metric_recommend` | 22.2 ms | 50.3 ms |
| `perf_metric_quality` | 6.6 ms | 8.3 ms |
| `perf_metric_impact` | 8.3 ms | 9.5 ms |

最差 P95 = **50.3 ms**（目标 ≤300ms）。

> **修复前后的实测差异**：`perf_metric_duplicates` 初次测得 P50 = 4173.8ms，
> 根因是 `IndexAdvisorService.duplicates` 内部调用模型复核口径差异；
> 工具改为 `use_llm=False` 后降到 8.7ms，同时消除工具内隐藏的模型调用与 Token 消耗。

### 7.3 测试汇总

| 项 | 结果 |
| --- | --- |
| 后端 AI 全量回归（改动前一轮） | **174 passed**（含新增 8 项智标单测） |
| 改动后相关单测 | **41 passed**（智标 8 + perf_index_ai + perf_ai_tools + multi_agent） |
| 真实库集成 | P5.5 **6 passed**（向量关闭）、P5.4 **6 passed**（向量开启） |
| 前端 | **105 passed**、`ts:check`、eslint、prettier 通过 |
| ruff（改动文件） | 通过 |

## 8. Agent / Skills / Tools / Artifact 注册

| 类型 | 名称 | 说明 |
| --- | --- | --- |
| Agent | `index`（智标） | 7 个工具，权限 `module_perf:index:query` |
| Skill | `metric-governance` | 5 工具、5 场景、归属 `index` |
| Tool | `perf_metric_search` / `_duplicates` / `_recommend` / `_quality` / `_impact` | 全部 `read`、无审批 |
| Artifact | `table`（检索/推荐/影响）、`checklist`（健康度） | 严格载荷模型，前端只渲染 |

## 9. 修改文件

**新增**

```text
backend/app/modules/perf/ai_tools/metric.py
backend/app/modules/ai/skills/metric-governance/SKILL.md
backend/tests/test_ai_metric_governance.py
backend/tests/test_ai_p55_integration.py
backend/tests/ai_integration_support.py            # 集成测试共用取身份/调用工具
docs/ai/p5-5-metric-governance.md
```

**修改**

```text
backend/app/modules/perf/ai_tools/{tools,agents}.py        # 注册工具与智标工具集
backend/app/modules/perf/index_ai/service.py               # check/duplicates 增加 use_llm 开关
backend/app/modules/ai/agent/suggestions.py                # 指标库页面快捷提问
backend/tests/test_ai_p54_integration.py                   # 改用共用集成辅助
frontend/web/src/views/module_perf/index/components/index-detail-drawer.vue
frontend/web/src/locales/langs/{zh,en}.json                # 指标 AI 词条
docs/ai/README.md
```

## 10. 已知限制与风险

| 项 | 说明 |
| --- | --- |
| 语义链路未用真实数据验证 | 向量开启的集成测试会把真实指标名称发往外部 embedding 端点，被数据出境策略拦截；本轮以「向量关闭 + 关键词/精确/规则」验证了全部真实库路径。语义召回复用 P4.2 已在用的同一目录与阈值，需在允许出境的实例上补一次验证 |
| 相似度阈值未校准 | `0.5 / 0.55 / 0.8` 与既有 P4.2 一致，未用真实样本重调；文档与答复都只把它当辅助建议 |
| 合约关联按名称 | 合约指标是名称快照，改名或改口径的影响必须人工复核，已固定提示 |
| 衡量维度缺失 | 指标主数据没有独立衡量维度列，已有指标诊断不含该项 |
| 批量诊断 | 未做全库批量体检（避免逐条 LLM/向量调用）；按指标逐个诊断，由用户或后续定时任务驱动 |
| 真实模型 × 真实指标数据同链路 | 与 P5.4 相同：分别验证（真实模型用合成载荷、真实数据不调模型），未在同一条链路执行 |

## 11. 下一阶段建议

1. 用真实指标样本校准语义阈值，并把校准结果写进配置（P6 指标库智能治理）。
2. 指标详情抽屉增加「相似指标」区块，直接复用 `perf_metric_duplicates` 结果。
3. 引入有界批量体检任务（排队 + 预算），对停用/长期未用指标做治理提醒。
4. 合约与指标改为稳定 ID 引用后，影响分析可从「潜在」升级为「已确认」。
