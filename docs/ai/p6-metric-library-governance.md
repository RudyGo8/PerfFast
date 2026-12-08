# P6 指标库智能治理深化

> 基线：`feature`（含 P5.1–P5.5）。
> 范围：只实施 P6；未改指标主数据表结构、审批流与权限体系，未新增数据库迁移与第三方依赖。
> 运行时沿用 P5.3 的 LangGraph + Harness + Supervisor 多智能体架构，新增能力全部登记进智标 Agent。

## 1. 建设目标与复用边界

把 P5.5 已具备的检索、查重、推荐、健康度与影响分析，落成指标全生命周期里可用的治理能力：
检索质量可评估、阈值可配置、提交前必查重、生成按字段采纳、健康度七维可解释、批量诊断可排队、
治理建议带引用安全检查。确定性计算全部用 SQL + 规则；模型只做表达，不参与评分。

| 能力 | 实现位置 | 模型调用 |
| --- | --- | --- |
| 语义检索 / 查重 / 推荐 | 复用 `IndexAdvisorService` + `IndexSemanticCatalog`（增量同步、咨询锁、TTL 缓存） | 工具内 0 次 |
| 检索评估与阈值校准 | `scripts/eval_index_retrieval.py` | 0 次 |
| 健康度与治理建议 | `index_ai/health.py` | 0 次 |
| 批量诊断 | `index_ai/batch.py` + `TaskStore` + Harness worker | 0 次 |
| 字段建议与采纳 | 复用 `index_ai.generate_draft`（P4.2），前端逐字段采纳 | 生成 1 次，采纳 0 次 |

## 2. P6.0 审计与差距矩阵

| 子项 | 基线能力（P5.5） | P6 需求 | 本次落地 |
| --- | --- | --- | --- |
| P6.1 检索质量 | 结构化过滤 + bigram 关键词 + pgvector；候选固定 100 条；无评估 | 同义召回、候选截断可控、可重复评估 | 统一词项模块 + 业务词表、候选上限可配置并告警、评估脚本与样本 |
| P6.1 阈值 | `0.72` 常量，`0.5/0.55/0.8` 分散在 service | 可配置 + 校准 | 4 个阈值进 `Settings`；校准脚本（待人工标注样本） |
| P6.1 提交前查重 | 手动查重 + 生成后查重 + 签名失效 | 必现、一致、防抖、防过期覆盖 | 600ms 防抖、提交前强制补查、结果自动展开、详情按需相似指标 |
| P6.2 生成 | 整稿覆盖（弹确认框） | 逐字段预览/采纳/撤销/保留已编辑 | 字段建议面板：采纳、全部采纳、撤销、恢复采纳前内容 |
| P6.3 健康度 | 5 类规则 + 固定扣分 | 七维、可配置、未评估、规则版本 | 七维规则 + 权重/扣分可配置 + 未评估语义 + 依据与版本 |
| P6.3 批量 | 无 | 选中/筛选、排队、有界并发、取消重试 | ≤50 同步、>50 入 `TaskStore`，分段并发 + 短会话 + 取消/重试 |
| P6.3 治理建议 | 无 | 七类建议 + 引用安全检查 | 建议引擎：引用/在途/变更历史阻断废弃，合约名称快照只算潜在影响 |
| P6.4 Agent | 智标 7 工具 | 新能力接入 | 新增 `perf_metric_health`；Skill/Agent 同步登记 |

## 3. P6.1 语义检索与智能查重

### 3.1 检索链路与召回优化

```text
结构化过滤（部门/类型/分类/状态/可用） → 语义召回（pgvector，失败降级）
→ 关键词覆盖度（统一词项 + 业务同义词）→ 名称完全一致加分 → 排序截断
```

- 词项规则原来在 `index_ai/service.py` 与 `ai_tools/metric.py` 各写一套，现统一到
  `index_ai/terms.py`：中文双字滑窗、英文整词、高频词过滤、同义词扩展。
- `SYNONYMS` 只做召回辅助（如「人效 → 人均产出/人均效能」「采购 → 寻源/供应商」），
  不写主数据、不参与强制查重与评分。业务可继续补充词条。
- 候选集由 `INDEX_SEARCH_CANDIDATE_LIMIT`（默认 500）控制；超过上限时结果附带
  「已按当前候选集排序」告警，而不是静默漏召回。
- 保留 P4.2 的 digest 增量同步、进程内 TTL 缓存、数据库咨询锁与版本化 chunk：
  查询不会触发全量 Embedding 或全库重建。

### 3.2 检索评估（可重复执行）

```bash
cd backend
uv run python scripts/eval_index_retrieval.py \
  --dataset tests/fixtures/index_retrieval_eval.json
```

- 数据集：14 条业务口语/简称查询，命中目标取开发库真实启用指标（59 条）。
- 标注性质：**工程侧按指标名称与定义生成，不是业务人工标注**；未覆盖指标按不相关处理，
  因此数值用于回归对比与召回缺口定位，不能当作人工真值。
- 复算口径：仅关键词召回（与工具同一套 `terms/overlap`），不调用 Embedding；
  衡量的是「向量关闭/降级」路径。

| K | Precision@K | Recall@K | MRR@K |
| --- | --- | --- | --- |
| 1 | 0.9286 | 0.7857 | 0.9286 |
| 3 | 0.4048 | 0.9643 | 0.9643 |
| 5 | 0.2571 | 1.0000 | 0.9643 |
| 10 | 0.1286 | 1.0000 | 0.9643 |

14 条查询在 K=5 时全部命中至少一个标注指标（misses = 0）。

### 3.3 相似度阈值

| 配置项 | 默认值 | 作用 |
| --- | --- | --- |
| `INDEX_SEMANTIC_RECALL_THRESHOLD` | 0.5 | 语义召回下限（进入查重候选） |
| `INDEX_SEMANTIC_RELATED_THRESHOLD` | 0.55 | 「可能相关」下限 |
| `INDEX_SEMANTIC_HIGH_THRESHOLD` | 0.8 | 「高度相似」下限 |
| `INDEX_SEMANTIC_DUPLICATE_THRESHOLD` | 0.72 | 语义查重报告阈值（沿用 P4.2） |

```bash
uv run python scripts/eval_index_retrieval.py --calibrate <人工标注样本.json>
```

校准模式按阈值扫描 precision/recall/F1（duplicate 记正例、related 记半分、unrelated 记负例）。
**本轮未执行校准**：缺少人工标注的相似度样本，且把真实指标文本发往外部 Embedding 需数据出境授权。
因此四个阈值标记为**暂定参数**，只作辅助建议，不替代精确同名等强制校验。

### 3.4 提交前智能查重

| 行为 | 实现 |
| --- | --- |
| 防抖异步 | 名称/定义/目标/类型变化后 600ms 触发查重，输入期间不打后端 |
| 过期结果作废 | 请求返回后比对表单签名，不一致直接丢弃，不覆盖最新内容 |
| 旧结果失效 | 任一参与查重的字段变化即清空结果与「确认继续新增」状态 |
| 提交前必现 | 提交时若没有与当前表单一致的查重结果，当场补查；补查失败则阻止提交并提示 |
| 分级展示 | 完全重复（同名）/ 高度相似（≥0.8）/ 可能相关（0.55–0.8）/ 关键词降级 |
| 打开原指标 | 相似项「查看原指标」复用详情抽屉；「发起变更申请」进入现有审批 |
| 详情按需相似 | `POST /perf/index/ai/similar` 排除自身，抽屉里点「加载相似指标」才请求 |

精确同名仍走既有强制规则（必须显式确认、在途申请直接阻断），语义相似只提醒不阻断。

## 4. P6.2 指标智能生成与逐字段采纳

生成接口契约未变（`POST /perf/index/ai/draft`，仍不落库、不提交、不改变责任部门解析）。
变化在交互：整稿覆盖改为逐字段采纳。

```text
智能生成 → 字段差异预览（当前值 / 建议值） → 单字段采纳 / 全部采纳
→ 人工继续编辑 → 业务校验 → 正常提交
```

- 字段范围严格取现有表单契约：名称、类型、分类、属性、定义、目标参考、取数源。
  `measure_dimension` 只作为生成建议保留在后端响应里，表单没有该字段就不提供采纳。
- 责任部门继续由系统按身份解析，AI 结果不参与该字段。
- 「已手动编辑，保留」：当前值与建议值不同且非空时标记，**全部采纳会跳过该字段**。
- 单字段「撤销」恢复该字段采纳前的内容；「全部撤销」逐个恢复。
- 生成失败只显示错误，不改动表单；采纳只改当前草稿，不写库、不提交。

```mermaid
flowchart LR
  A[自然语言描述] --> B[生成字段建议]
  B --> C{逐字段选择}
  C -->|采纳| D[写入表单草稿]
  C -->|撤销| E[恢复采纳前内容]
  C -->|保留| F[用户已填内容不动]
  D --> G[600ms 防抖查重]
  F --> G
  G --> H[业务校验 → 正常提交审批]
```

## 5. P6.3 指标健康度与治理中心

### 5.1 七维规则与评分

规则版本：`index-health/v1`（`INDEX_HEALTH_RULE_VERSION`）。权重与扣分都可配置：

| 维度 | 默认权重 | 规则（未通过/提示） |
| --- | --- | --- |
| 完整性 | 0.20 | 定义缺失（fail）、目标参考缺失（warn）、取数源未绑定（warn）、类型/分类缺失（fail） |
| 规范性 | 0.15 | 名称过短（warn）、定义不含计算/口径（warn）、属性非标准枚举（warn）、计量单位（**未评估**：主数据无该字段） |
| 一致性 | 0.15 | 定义×目标参考词项无交集（warn）、名称×定义无交集（warn）、公式右侧缺可量化结果（warn/未评估） |
| 重复性 | 0.15 | 同名指标（fail）、语义相似度分级（fail/warn；批量或向量关闭时**未评估**） |
| 活跃度 | 0.15 | 未被已签约合约引用（warn）、最近使用时间（**未评估**：主数据无该字段） |
| 生命周期 | 0.10 | 已停用（warn）、已过失效时间（fail）/未到生效时间（warn）、在途审批（warn）、版本 |
| 关联性 | 0.10 | 战略承接、经营合约（稳定引用 + 名称快照）、数据需求：无引用时 warn |

```text
维度分 = max(0, 100 − 20 × 未通过规则数 − 8 × 提示规则数)
总分   = Σ(维度权重 × 维度分) / Σ(已评估维度权重)     # 整维未评估不参与分母
```

- 评分只由规则算出，LLM 不参与；每个维度返回规则明细、数据来源（`basis`）与规则版本，可逐项复算。
- 数据缺失的维度/规则返回 `unassessed`，**不按 0 分处理**；整维未评估时总分只对已评估维度加权。
- 未改表结构：衡量维度、计量单位、最近使用时间在主数据里没有独立字段，一律如实标记未评估。

### 5.2 批量诊断

| 项 | 实现 |
| --- | --- |
| 范围 | 显式 `index_ids`（勾选）或按部门/分类/类型/状态/关键词筛选，上限 `INDEX_HEALTH_BATCH_MAX=200` |
| 同步/排队 | ≤`INDEX_HEALTH_BATCH_INLINE_MAX=50` 同步返回；超过或大批量进入 `TaskStore`，返回 `task_id` |
| 复用 | 任务队列租约、fencing、取消、恢复与预算；worker 按 `resolved_scope.kind` 分发到业务 runner |
| 并发与连接 | 每 100 条一段，`INDEX_HEALTH_BATCH_CONCURRENCY=4` 有界并发；每段独立短会话，段前续租 |
| 取消/重试 | `POST .../cancel`、`POST .../retry`，取消在下一段生效；状态如实返回 |
| 部分失败 | 逐条失败原因 + 截断标记；不把部分结果包装成全量成功 |
| 定时扫描 | 未默认开启；只做按需诊断 |

### 5.3 治理建议与引用安全检查

| 建议 | 触发 | 约束 |
| --- | --- | --- |
| 补充定义 | 定义缺失 | — |
| 优化计算公式 | 一致性维度 warn/fail | — |
| 检查重复指标 | 精确同名 | — |
| 建议合并 | 语义重复（高度/可能相关） | 只作建议 |
| 建议废弃 | 无合约使用、无战略承接、无数据需求引用、启用中 | 有合约引用 / 在途审批 / 变更历史（版本 >1）时**降级为人工复核** |
| 人工复核 | 上述阻断存在，或总分 <70 且无其他建议 | `safe=false` + `blocked_by` 列出阻断原因 |
| 保持停用 / 保留使用 | 已停用，或健康且有真实引用 | — |

经营合约主要按**指标名称快照**引用（`contract_target.index_name`），只标记为「潜在影响」；
稳定 ID 引用单独计数。本阶段未重构合约数据模型。

```mermaid
flowchart LR
  A[选中指标 / 按筛选范围] --> B{数量 ≤ 50?}
  B -->|是| C[同步诊断]
  B -->|否| D[入持久任务队列]
  D --> E[worker 分段并发诊断<br/>段前续租、短会话]
  C --> F[七维得分 + 问题明细 + 依据]
  E --> F
  F --> G[引用安全检查]
  G -->|合约引用 / 在途 / 变更历史| H[降级：人工复核]
  G -->|无阻断| I[建议废弃]
  G -->|健康且有引用| J[保留使用]
```

### 5.4 前端接入

| 位置 | 能力 |
| --- | --- |
| 指标详情抽屉 | 「健康度」按钮按需诊断：总分、等级、规则版本、七维得分、问题明细与依据、治理建议、使用与关联计数 |
| 指标详情抽屉 | 「加载相似指标」按需请求：同名与语义/关键词相似，排除自身，可打开原指标 |
| 指标详情抽屉 | 「变更影响」继续唤起智标助手（复用 P5.5 路径） |
| 指标库 | 「批量诊断」弹窗：按类型/分类/部门/状态筛选、勾选指标、同步或排队执行、取消/重试、汇总与逐条结果 |
| 指标新增/变更 | 字段建议面板（P6.2）与查重面板（P6.1.3），未新增独立 AI 页面 |

治理能力全部按需加载：打开详情不触发任何 AI 请求，指标列表请求与首屏不受影响；
沿用现有深浅主题、紧凑表格与 `FaTable/FaDialog` 组件。

## 6. P6.4 统一 Agent Runtime 与业务集成

| 类型 | 名称 | 说明 |
| --- | --- | --- |
| Tool | `perf_metric_health` | 七维健康度 + 治理建议；`side_effect=read`、无审批、无模型调用 |
| Artifact | `checklist` + `table` | 问题清单与治理建议，由规则结果确定性构建 |
| Skill | `metric-governance` v1.1.0 | 增加健康度场景，写明评分公式与未评估口径 |
| Agent | `index`（智标） | 工具集 7 → 8，归属仍由 `AgentSpec.tools` 单一声明 |

不新增工具的理由核对：`perf_metric_quality` 面向**草稿**五类规则，不含活跃度、生命周期、
关联性与治理建议；`perf_metric_impact` 只回答「影响了谁」，不回答「该不该治理」。
因此新增一个健康度工具，而不是把三件事混进旧工具。

简单任务仍走 `plan_from_tools` 快路径（一次模型调用、无子任务）；新工具本身零模型调用。

## 7. 架构

```mermaid
flowchart TD
    U[用户：查重 / 生成 / 体检 / 批量治理] --> UI[指标库 / 详情抽屉 / 新增弹窗]
    U --> A[智标 Agent<br/>8 个指标工具]

    UI -->|POST /perf/index/ai/*| C[IndexAiController]
    A --> T[perf_metric_* 工具]

    C --> S[IndexAdvisorService<br/>检索 / 查重 / 推荐 / 相似]
    C --> H[IndexHealthService<br/>七维规则 + 治理建议]
    C -->|>50 条| Q[(TaskStore 持久任务)]
    Q --> W[Harness worker]
    W -->|kind=index_health_batch| H

    S --> V[IndexSemanticCatalog<br/>pgvector 增量同步]
    S --> L[(biz_index_library)]
    H --> DB[(指标 / 合约 / 战略 / 需求 / 版本 / 审批)]

    T --> H
    T --> E[EvidenceBook 事实核验]
    E --> AR[Artifact<br/>checklist / table]
    AR --> SSE[SSE：plan/tool/evidence/artifact/content/done]
```

## 8. 性能基线

测试条件：开发库真实 PostgreSQL，**向量关闭**（避免把真实指标文本发往外部 Embedding），
每项 9 次取 P50/P95；批量 60 条取 3 次。数据规模：启用指标 59 条、全量 60 行。

| 场景 | P50 | P95 | 目标 |
| --- | --- | --- | --- |
| `perf_metric_health`（单指标，七维） | 18.1 ms | 20.1 ms | ≤300 ms |
| `perf_metric_search`（候选 500，向量关闭） | 20.8 ms | 31.7 ms | ≤300 ms |
| 相似指标（排除自身，向量关闭） | 23.9 ms | 27.1 ms | ≤300 ms |
| 批量诊断 20 条 | 25.7 ms | 26.4 ms | ≤300 ms |
| 批量诊断 60 条 | 32–79 ms | — | — |

与 P5.5 基线对比：检索 P95 9.9 → 31.7 ms（候选上限 100 → 500，词项扩展增加计算），
查重 P95 10.9 ms（未改），健康度 8.3 ms（P5.5 五规则）→ 20.1 ms（七维 + 关联批量查询），
影响分析 9.5 ms（未改）。绝对时延仍远低于 300 ms 目标；检索候选提升换来更完整召回。

## 9. 测试与验收

| 项 | 命令/范围 | 结果 |
| --- | --- | --- |
| 后端 P6 单元测试 | `pytest tests/test_ai_metric_health.py` | **16 passed** |
| 后端 P6 批量任务测试 | `pytest tests/test_ai_p6_batch.py` | **9 passed** |
| 后端 P5.5 工具测试 | `pytest tests/test_ai_metric_governance.py` | **8 passed** |
| 后端 AI 全量回归 | `pytest tests/test_ai_*.py tests/test_index_semantic_sync.py tests/test_index_application_governance.py` | **194 passed, 27 skipped** |
| 真实库集成（P6） | `AI_INTEGRATION_PG=1 VECTOR_STORE_ENABLE=false pytest tests/test_ai_p6_integration.py` | **5 passed** |
| 检索评估 | `scripts/eval_index_retrieval.py` | P@1 0.93 / R@5 1.00 / MRR 0.96 |
| 前端类型检查 | `pnpm ts:check` | 通过 |
| 前端单测 | `pnpm test -- src/views/module_perf/index` | **9 passed** |
| 前端 ESLint / Prettier | 改动文件 | 通过 |
| 页面 E2E（AI 辅助填写） | `playwright/index-ai-assist.spec.ts --project=operations` | **2 passed** |
| 页面 E2E（AI 查重） | `playwright/index-ai-duplicates.spec.ts --project=operations` | **5 passed** |
| 页面 E2E（治理面板与批量） | `playwright/index-health-governance.spec.ts --project=operations` | **2 passed** |
| ruff（改动文件） | `ruff check` | 通过 |

E2E 只 mock 模型/查重接口，页面与表单走真实前端；账号来自共享配置的运营身份，
未新增测试用户或授权。深浅主题通过 E2E 中的 dark class 切换截图覆盖。

## 10. 文件清单

**新增**

```text
backend/app/modules/perf/index_ai/terms.py            # 统一词项 + 业务同义词
backend/app/modules/perf/index_ai/health.py           # 七维健康度与治理建议
backend/app/modules/perf/index_ai/batch.py            # 批量诊断持久任务接入
backend/scripts/eval_index_retrieval.py               # 检索评估 / 阈值校准
backend/tests/fixtures/index_retrieval_eval.json      # 检索评估样本
backend/tests/test_ai_metric_health.py                # P6 单元测试
backend/tests/test_ai_p6_integration.py               # 真实库集成测试
backend/tests/test_ai_p6_batch.py                     # 批量任务分发与结果映射
frontend/web/src/views/module_perf/index/components/index-health-batch-dialog.vue
docs/ai/p6-metric-library-governance.md
```

**修改**

```text
backend/app/config/setting.py                         # 阈值 / 健康度权重 / 批量上限
backend/app/__init__.py                               # 登记批量诊断任务执行器
backend/app/modules/ai/harness/worker.py              # 业务任务 runner 注册与分发
backend/app/modules/perf/ai_tools/metric.py           # 统一词项 + perf_metric_health + 候选上限
backend/app/modules/perf/ai_tools/agents.py           # 智标工具集 8 个
backend/app/modules/ai/skills/metric-governance/SKILL.md
backend/app/modules/perf/index_ai/{semantic,service,controller,schema}.py
backend/tests/test_ai_metric_governance.py            # 词项 helper 迁移到共享模块
frontend/web/src/api/module_perf/index-ai.ts          # 健康度 / 相似 / 批量接口
frontend/web/src/views/module_perf/index/components/index-detail-drawer.vue
frontend/web/src/views/module_perf/index/components/index-change-dialog.vue
frontend/web/src/views/module_perf/index/{library,management}/index.vue
frontend/web/src/locales/langs/{zh,en}.json           # 新增词条（中英同步）
frontend/web/playwright/index-ai-{assist,duplicates}.spec.ts   # 适配逐字段采纳
frontend/web/playwright/index-health-governance.spec.ts        # 健康度/相似指标/批量诊断
docs/ai/README.md
```

## 11. 已知风险、未覆盖与待业务确认

| 项 | 状态 | 说明 |
| --- | --- | --- |
| 阈值校准 | **未完成** | 缺人工标注样本；默认阈值仅作辅助建议，需在允许出境的实例上用真实样本校准后写入配置 |
| 语义链路真实验证 | 部分 | 真实库集成测试关闭向量；语义召回复用 P4.2 同一目录与模型，需在授权实例补一次向量开启验证 |
| 健康度权重 | 待业务确认 | 默认权重按治理经验设定，可在 `INDEX_HEALTH_WEIGHTS` 调整；调整后规则版本应同步升级 |
| 废弃口径 | 待业务确认 | 当前以「无使用 + 无承接 + 无需求 + 无阻断」才建议废弃，是否允许直接建议停用需业务确认 |
| 同义词表 | 可扩展 | 目前覆盖 15 组常见业务简称，需业务补充行业术语 |
| 计量单位 / 最近使用时间 | 未评估 | 主数据无对应字段，未擅自改表；如需评估应先业务确认字段口径 |
| 合约关联 | 潜在影响 | 合约主要按名称快照引用，改名/改口径的影响只能提示人工复核 |
| 批量上限 | 参数 | 单次 200 条、50 条同步；更大范围需分批或后续引入定时治理任务 |
| 队列执行实测 | 未做端到端 | 队列创建会写 `ai_agent_task`，开发库写入需单独授权；本轮验证了任务分发、结果映射与权限拒绝（9 项单测），未在开发库实际入队跑完一轮 |
| 前端 E2E 覆盖面 | 部分 | 抽屉健康度/相似指标/批量诊断已有 Playwright 用例（接口 mock + 真实列表）；批量排队轮询与取消未做浏览器级验证 |
