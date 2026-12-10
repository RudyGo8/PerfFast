# P11.2 个性化指标推荐与多模态档案建设

> 阶段：P11.2　状态：**代码与自动化验收完成，真实环境与真实标注待授权/待业务提供**
> 关联：`p11-1-knowledge-foundation.md`、`p6-metric-library-governance.md`、`p10-2-organizational-memory.md`、`p10-3-agent-orchestration.md`

## 0. 结论先行

| 项 | 结果 |
| --- | --- |
| 个人/部门档案 | 新增 `biz_profile` 一张表 + `/perf/profile/*` 接口：职责/目标/关注方向/经验/流程/战略、附件引用、版本、失效与删除 |
| 档案文件 | **不建第二套存储与解析**：文件走 P11.1 制度知识库（上传/解析/分块/ACL），档案只登记 `document_ids` |
| 多模态 | 解析器新增 PNG/JPEG/WEBP：本地 OCR 或视觉模型二选一，**默认关闭**，未启用时明确报错不编造 |
| 推荐上下文 | `RecommendationContext` 统一组装部门/战略/历史/档案/记忆/制度条款，全部服务端按身份重查，逐类记录耗时与失败原因 |
| 排序 | 权重可配置（`INDEX_RECOMMEND_WEIGHTS`），新增档案/记忆/制度/结构缺口四类信号；默认值与原公式**完全等价** |
| 解释 | 每条推荐带 `basis`（来源+引用）与 `risks`，区分「指标库已有 / 建议调整 / AI 新生成」 |
| 资料转候选 | `POST /perf/index-ai/draft/from-document`：资料 → 指标候选 + 目标值 + 职责片段 + 查重动作（create/change/exists），只读不写库 |
| 记忆融合 | 复用 P10.2 检索，只认 active + 作用域 + 来源版本 + 权限；采纳/拒绝**不自动升级**为组织记忆 |
| 评估 | 合成评估集 8 个查询：P@3=0.50、R@3=0.94、HitRate@3=1.00、依据完整率=1.00（**合成数据，不代表真实准确率**） |
| 回归 | AI 相关全量 **470 passed / 47 skipped**；1 例 P9 时延守护在并发负载下超时，单独重跑通过（见 §6） |
| 未验证 | 真实业务标注、真实 OCR/视觉模型、真实 PostgreSQL 上的推荐链路、Playwright 页面验收 |

## 1. 原始需求差距与完成矩阵

| 需求（P11.2 §） | 现状（P11.1 及以前） | 本阶段处理 | 证据 |
| --- | --- | --- | --- |
| §2 个人档案 | 无 | `biz_profile` personal 作用域：仅本人可见与可管理 | `profile/service.py`、`test_perf_profile.py` |
| §2 部门档案 | 仅有 `sys_dept` 基本信息 | dept 作用域：本部门可见；创建人/管理员可管理 | 同上 |
| §2 档案文件 | 知识库可存文档 | 档案 `document_ids` 引用知识库文档，挂接时校验可读 | `ProfileService.attach` |
| §2 版本/失效/删除 | 无 | `version` 自增、`status=archived`、软删除，检索只认 active | `test_update_bumps_version_and_archives_stop_recommendation` |
| §3 多模态 | 仅 PDF/DOCX/XLSX/MD/TXT | 新增图片类型 + OCR/视觉两条路径 + 明确降级 | `knowledge/parser.py::_parse_image`、`test_image_parsing_reports_limitation_instead_of_inventing` |
| §3 解析输出 | 章节/表格/指标候选（P11.1） | 统一输出：来源、原文、页码/表格位置、指标候选、目标值、职责片段、提取方式、置信度、待确认项 | `profile/extract.py`、`test_draft_from_document_extracts_candidates_and_duties` |
| §4 统一上下文 | 推荐只用部门/战略/历史/关键词/语义 | `RecommendationContext` + `/perf/index-ai/context` | `index_ai/context.py` |
| §5 排序与解释 | 固定权重、单一 reason | 可配置权重 + 9 类依据 + 风险 + origin | `index_ai/service.py`、`test_ai_recommendation.py` |
| §6 记忆融合 | 记忆只在回答时注入 | 已确认记忆参与推荐相关性并给出引用 | `context.enrich`、`test_enrich_reads_profiles_and_confirmed_memory_without_models` |
| §7 生成与查重闭环 | P6 有自然语言草稿与查重 | 新增「资料 → 候选 → 查重动作」，复用同一查重入口 | `draft_from_document`、§5 用例 |
| §8 前端 | 合约 AI 抽屉已有推荐/检查/文档三个 tab | 推荐卡片展示依据与风险；新增「档案」tab | `contract-ai-panel.vue`、`api/module_perf/profile.ts` |
| §9 Agent | 智标/智约/智识已具备 | 未新增智能体：推荐仍由确定性服务承担，复杂任务沿用既有编排 | `AGENT_REGISTRY` 未变 |
| §10 安全/性能 | 见 P11.1 | 档案 ACL、来源版本、降级、短事务、权重可复现 | §5、§6 |

## 2. 推荐上下文与排序架构

```text
请求（keyword / dept_id / period_id / page / categories）
  └─ IndexAdvisorService.context()
       ├─ 部门名称、战略树（既有 Service，按身份过滤）
       ├─ 历史合约指标（既有 ContractService 查询）
       ├─ 档案：ProfileService.retrieve(access, query, dept_id)   ← 只回命中字段摘要
       ├─ 记忆：MemoryRetriever.retrieve(query, touch=False)      ← 只认 active + 权限 + 来源版本
       └─ 制度条款：KnowledgeService.search(access, query)         ← 复用 P11.1 ACL 检索
            ↓
       RecommendationContext（含 trace：每类条数/耗时/失败原因）
            ↓
  候选召回：指标库（部门/可用/有效）+ 关键词 + 可选向量语义
            ↓
  确定性排序：base + keyword + dept + history + strategy + semantic
                     + profile + memory + knowledge + gap
            ↓
  解释：basis[{source, detail, ref}] + risks + origin
            ↓
  证据：EvidenceBook 核验分值/历史次数，返回 facts/evidence
```

- **权重可配置**：`INDEX_RECOMMEND_WEIGHTS="base=0.2,keyword=1,dept=2,history=1.5,strategy=2,semantic=5,profile=2.5,memory=1.5,knowledge=1,gap=1"`。默认值与原公式逐项等价（`min(usage*1.5,6)` ≡ `min(usage,4)*1.5`），所以既有评分用例不需要改。
- **不注入原文**：档案只取命中字段前 120 字、记忆取前 160 字、制度取前 200 字；全部不进入系统指令层。
- **可缺席**：`INDEX_RECOMMEND_CONTEXT_ENABLE=False` 时只用业务数据；档案/记忆/知识任一类失败只记 trace，不影响推荐。
- **语义与外部传输**：制度条款检索跟随 `semantic` 开关（关闭时不调用嵌入服务），与合约编制「不把真实业务数据发外部 Embedding」的既有约束一致。

## 3. 档案与组织记忆融合方案

| 层 | 存什么 | 谁可见 | 检索口径 |
| --- | --- | --- | --- |
| 个人档案 `biz_profile(scope=personal)` | 岗位职责、目标、关注方向、经验、附件 | 本人；管理员 | 只取本人 + 状态有效 + 权限匹配 |
| 部门档案 `biz_profile(scope=dept)` | 部门职责、战略承接、流程、目标、附件 | 本部门；管理员 | 本部门或推荐目标部门 |
| 组织记忆 `ai_memory` | 已确认的口径/偏好/经验 | 按作用域 | 只认 active + 来源版本校验（P10.2/P10.3） |
| 制度知识库 `ai_knowledge_*` | 制度原文与条款 | 按文档范围与权限 | 现行有效 + 条款级引用（P11.1） |
| 正式业务数据 | 指标库/合约/评分 | 按业务权限 | 直接查，不经过档案与记忆 |

边界：

- 档案、记忆、制度条款**只影响相关性排序与解释**，不修改指标库字段，也不改变评分/审批规则；
- 采纳或拒绝推荐**不会自动写入记忆**（写入仍走 `POST /ai/memory/candidate` + 人工确认）；
- 档案更新抬版本号、失效或删除后，`retrieve` 立即不再返回（用例覆盖）。
- 档案不采集无关个人隐私：字段固定为职责/目标/关注/经验/流程/战略，附件是业务资料。

## 4. 多模态文件支持情况

| 类型 | 解析方式 | 当前环境状态 | 输出 |
| --- | --- | --- | --- |
| Markdown / TXT | 原生（含 Markdown 表格 → 结构化表格） | 可用 | 章节、表格、指标候选、职责片段 |
| DOCX | 标准库 zip+XML，标题层级与表格 | 可用 | 同上 + 段落位置 |
| XLSX | openpyxl，工作表即表格 | 可用 | 表格行定位（`工作表 第 N 行`） |
| PDF | pypdf（可选依赖）/ Docling | **本机未安装 pypdf**，返回明确错误 | 安装后按页输出 |
| PNG/JPEG/WEBP | 本地 OCR（`KNOWLEDGE_OCR_ENABLE`）或视觉模型（`KNOWLEDGE_VISION_ENABLE`） | **默认关闭**；未启用时报「当前环境未启用图片解析…」 | OCR/视觉文本 + 「需人工核对」+ 提取方式 |

- 视觉模型路径会把图片**发送到外部服务**，因此单独开关控制，默认关闭；`sensitivity=restricted` 的文档仍不会被向量化。
- 扫描件/图片解析失败不伪造内容：解析器抛业务错误，前端看到明确原因。
- 文档中的指令性文字只被当作文本：`parser.injection_warnings` 提示，不进入系统指令、不改变工具与权限。

## 5. 权限与安全测试结果

| 检查项 | 结果 | 证据 |
| --- | --- | --- |
| 个人档案访问隔离 | 通过：非本人 `get` 抛「无权访问」 | `test_personal_profile_is_visible_only_to_owner` |
| 跨部门档案隔离 | 通过：不同部门不可见；推荐检索也取不到 | `test_dept_profile_requires_same_dept`、`test_retrieval_is_scoped_and_returns_matched_fields_only` |
| 权限撤销一致性 | 通过：每次请求按当前 `permissions` 重算，不缓存 | `test_profile_requires_declared_permissions` |
| 档案删除/版本变化后不再参与推荐 | 通过 | `test_update_bumps_version_and_archives_stop_recommendation`、`test_deleted_profile_disappears_from_list_and_retrieval` |
| 过期档案 | 通过：`expires_at` 到期即不检索 | `test_expired_profile_is_not_retrieved` |
| 附件越权挂接 | 通过：挂接前校验知识库文档可读 | `test_attach_requires_readable_document` |
| 资料越权解析 | 通过：`draft_from_document` 先做文档 ACL | `test_draft_from_document_rejects_unreadable_document` |
| 提示词注入 | 复用 P11.1：只提示不执行 | `test_injection_text_is_reported_not_executed` |
| 记忆作用域 | 通过：候选记忆不参与，确认后才生效；跨部门取不到 | `test_enrich_reads_profiles_and_confirmed_memory_without_models`、`test_enrich_is_scoped_by_identity` |
| 模型/向量不可用降级 | 通过：上下文各来源失败只记 trace；排序仍确定性可复现 | `test_enrich_skips_everything_without_keyword`、`test_context_degrades_when_knowledge_disabled`、`test_deterministic_ranking_is_repeatable` |

### 并发与缓存

- **不做推荐结果缓存**：推荐每次请求重新计算（默认零模型调用，P95 < 5ms 的上下文装配 + 内存排序），
  因此不存在「缓存身份或数据版本错配」的风险；真正的重活（文档解析、批量诊断）走既有持久任务。
- 文档解析在 `parse_document_async` 的线程池内执行并带超时，数据库只在读取登记与写入候选时占用短事务。
- 记忆检索 `touch=False`：推荐读取记忆不写使用次数，避免推荐行为污染记忆统计。

## 6. 推荐评估与性能

### 合成评估集（`tests/test_ai_recommendation_eval.py`）

| 指标 | 数值 |
| --- | --- |
| 用例数 | 8（18 个合成指标的可控语料） |
| Precision@3 | **0.50** |
| Recall@3 | **0.94** |
| HitRate@3 | **1.00** |
| 推荐依据完整率 | **1.00**（每条推荐都有 basis） |
| 确定性 | 同一输入两次排序完全一致 |

> **这是合成标注**：相关指标由构造时人工指定，用于防漂移与性能度量，**不是真实业务准确率**。真实 Precision/Recall 需要业务人员在真实指标库上标注后才能统计。

### 测试

| 范围 | 结果 |
| --- | --- |
| 档案单测 `tests/test_perf_profile.py` | 10 passed |
| 档案接口 `tests/test_perf_profile_api.py` | 3 passed |
| 推荐与上下文 `tests/test_ai_recommendation.py` | 12 passed |
| 合成评估集 `tests/test_ai_recommendation_eval.py` | 3 passed |
| 指标 AI 既有回归（推荐/健康度/工具/P6） | 43 passed / 5 skipped |
| 前端 | eslint 通过、`vue-tsc --noEmit` 通过、vitest 119 passed |
| 后端 AI 相关全量（`-k ai/knowledge/harness/contract_ai/…/profile/recommendation`） | **470 passed / 47 skipped / 1 failed** |
| 其中 1 例失败 | `test_analytics_ai_performance.py::test_analysis_paths_are_fast_and_sql_is_bounded`：该用例断言时延上限，在与其他验证任务并发占满 CPU 时超时；**单独重跑 2 passed**，与本次改动无关 |

### 性能（SQLite，30 份档案，关闭向量与模型）

| 环节 | 数值 |
| --- | --- |
| 上下文装配（档案 + 记忆） | P50 **4.3 ms**，P95 **4.7 ms** |
| 排序 | 纯内存计算，18 候选 < 1 ms |
| 资料解析（MD → 候选） | 单次约 10 ms 级（含线程池调度），详见用例耗时 |
| 模型调用 | 推荐链路默认 **0 次**（`use_llm=False` 时完全确定；合约抽屉沿用既有开关） |

与 P10.5/P11.1 基线对比：P10.5 只读工具 P95 50–135 ms，P11.1 制度检索 P95 5.8 ms；本次新增的上下文装配 P95 4.7 ms，未抬高数量级。

## 7. 关键代码改动

| 类型 | 文件 |
| --- | --- |
| 档案模型/接口 | `app/modules/perf/profile/{model,schema,service,controller}.py` |
| 资料抽取 | `app/modules/perf/profile/extract.py` |
| 推荐上下文 | `app/modules/perf/index_ai/context.py` |
| 推荐引擎 | `app/modules/perf/index_ai/service.py`（context/recommend/_score_candidate/draft_from_document） |
| 合约推荐透传 | `app/modules/perf/contract_ai/{schema,service}.py`（basis/risks） |
| 多模态解析 | `app/modules/ai/knowledge/parser.py`（图片、Markdown 表格） |
| 配置 | `app/config/setting.py`（`INDEX_RECOMMEND_*`、`KNOWLEDGE_OCR_*`、`KNOWLEDGE_VISION_*`） |
| 迁移 | `2026_12_24_1100_profile.py`（revision `87af4bf04cd0`，单一 head） |
| 前端 | `src/api/module_perf/profile.ts`、`contract-ai.ts`、`contract/components/contract-ai-panel.vue`、i18n |
| 测试 | `tests/test_perf_profile.py`、`tests/test_ai_recommendation.py`、`tests/test_ai_recommendation_eval.py` |

## 8. 验收对照（§11）

| # | 场景 | 状态 | 证据 |
| --- | --- | --- | --- |
| 1 | 不同部门获得符合范围的推荐 | 通过（部门预筛 + 部门加权） | `test_department_match_outranks_other_departments`、P6 既有用例 |
| 2 | 同部门不同用户档案影响相关性 | 通过（个人档案只影响本人） | `test_profile_and_memory_terms_raise_score_and_explain_basis` |
| 3 | 当前对话调整推荐方向 | 通过（keyword/page 进入上下文与语义查询） | `IndexRecommendRequest.page`、`context()` |
| 4 | 已确认部门记忆参与推荐 | 通过 | `test_enrich_reads_profiles_and_confirmed_memory_without_models` |
| 5 | 无权限档案/记忆不可访问 | 通过 | §5 表 |
| 6 | PDF/Word/Excel 提取指标候选 | Word/Excel/Markdown 通过；PDF 依赖未安装 | `test_draft_from_document_extracts_candidates_and_duties` |
| 7 | 图片解析成功或明确降级 | 降级通过；OCR/视觉未启用 | `test_image_parsing_reports_limitation_instead_of_inventing` |
| 8 | 相似指标提示新增/变更路径 | 通过（create/change/exists） | `draft_from_document` 动作判定 |
| 9 | 推荐逐项采纳至合约草稿 | 通过（既有 adopt/adoptAll，卡片新增依据展示） | `contract-ai-panel.vue` |
| 10 | 档案删除/版本变化后旧内容不参与 | 通过 | §5 表 |
| 11 | 向量/模型不可用保留确定性推荐 | 通过 | `test_deterministic_ranking_is_repeatable`、降级用例 |
| 12 | 原有能力无回归 | 见 §6 回归 | 全量 AI 用例 |

## 9. 未验证事项与环境阻塞

| # | 事项 | 原因 | 影响 |
| --- | --- | --- | --- |
| 1 | 真实业务标注的推荐准确率 | 无业务标注数据 | 只能给出合成评估结果，不能对外声称准确率 |
| 2 | 真实 OCR（pytesseract/tesseract） | 本机未安装 | 图片只能走「明确降级」路径 |
| 3 | 视觉模型解析图片 | 需要外部模型授权 + 显式开启 | 未验证真实识别质量与外发合规 |
| 4 | PDF 解析 | 本机未安装 pypdf | PDF 资料不可用（沿用 P7 既有结论） |
| 5 | PostgreSQL 上的真实推荐链路 | 需要写库授权与真实指标库数据 | 只在 SQLite 与单元层验证 |
| 6 | Playwright 页面验收 | 需要运行实例与登录态 | 档案 tab、依据展示未截图验收 |
| 7 | 迁移在共享库执行 | 开发库已由运行中的 dev 服务自动升级到 `87af4bf04cd0`；其他环境仍需按发布流程执行 | 需 DBA/发布窗口确认 |

### 保留的 P11.1 未验证事项

- 真实制度原文入库与真实模型问答；
- 真实 Embedding/向量召回质量与阈值校准；
- PostgreSQL 上的后台索引任务全链路；
- 页面 Playwright 验收；
- 目标角色是否已具备 `module_ai:rag:*` 与 `module_perf:contract:*` 权限，需要管理员确认。

## 10. 回滚

- 迁移：`alembic downgrade -1` 从 `87af4bf04cd0` 回滚只删除 `biz_profile`，不影响 P11.1 的知识库表与更早的业务表。
- 配置：`INDEX_RECOMMEND_CONTEXT_ENABLE=False` 关闭档案/记忆/制度上下文；`KNOWLEDGE_OCR_ENABLE` / `KNOWLEDGE_VISION_ENABLE` 默认关闭即停用图片解析。
- 代码：推荐接口未变；新增字段均为可选，旧前端不受影响。
