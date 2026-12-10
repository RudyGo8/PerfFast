# P11.1 制度知识库建设与生产环境基础收口

> 阶段：P11.1　状态：**代码与自动化验收完成，真实环境验收待授权**
> 关联：`p10-2-organizational-memory.md`、`p10-3-agent-orchestration.md`、`p10-5-production-acceptance.md`、`p7-contract-intelligence.md`

## 0. 结论先行

| 项 | 结果 |
| --- | --- |
| 制度知识库 | 从「通用文本 RAG」升级为**带版本、条款、范围与权限的制度库**：文档登记表 + 条款表 + 通用向量表复用 |
| 解析管线 | 合约与制度**共用一份**解析实现（`ai/knowledge/parser.py`），新增 Markdown/TXT，DOCX/XLSX/PDF 行为不变 |
| 检索 | 权限在 SQL 层生效；关键词为主路径，向量为增强；Embedding 不可用自动降级并记录原因 |
| 回答 | 引用精确到**文件名 + 条款号 + 章节 + 页码 + 版本 + 生效日期**；多份现行制度并存时明确提示 |
| 组织记忆 | 补只读召回接口 `GET /ai/memory/recall`（`touch=False`，不记使用次数），供 P11.2 使用 |
| 迁移 | **单一 head** `75e5958a46ab`，与开发库现有版本记录一致；`downgrade -1` 只回滚本阶段两张表 |
| 测试 | AI 全量 442 passed / 47 skipped；新增制度库 25 用例 + 记忆只读召回 1 用例；改动文件 ruff 全绿 |
| 未验证 | 真实模型/真实 Embedding 的制度问答效果、PG 上的后台索引任务全链路、Playwright 页面验收 |

**本阶段未修改任何正式业务计算规则与审批逻辑**；合约解析行为由 P7 既有 10 个用例守护。

## 1. 制度知识库现状与差距矩阵

| 能力 | P10.5 现状 | P11.1 处理 | 证据 |
| --- | --- | --- | --- |
| 文档类型 | `/ai/rag/document` 只收**纯文本**（`content` 字段），无文件上传 | 新增 `POST /ai/knowledge/documents`：PDF/DOCX/XLSX/MD/TXT 上传 + 内容寻址落盘 | `knowledge/controller.py`、`knowledge/parser.py` |
| 解析 | 合约单据一套（`perf/contract_ai/document.py`），RAG 无解析 | 解析核心抽到通用层，合约改为委托；Markdown/TXT 新增 | `parser.py`、`contract_ai/document.py` |
| 分块 | 字符窗口 800/100 重叠，无结构 | 章节/条款结构化分块（`第X章`/`第X节`/`第X条`/`一、`/`（一）`/Markdown 标题），超长条款内部再切 | `knowledge/chunker.py` |
| 来源定位 | 仅文件级 `indexed_at` | 文件名 + 条款号 + 章节路径 + 页码 + 段落/行位置 | `KnowledgeClauseModel` |
| 版本 | 无版本概念 | `version_label` / `effective_date` / `expiry_date` / `status` / `is_current` / `supersedes` | `KnowledgeDocumentModel` |
| 新旧版本隔离 | 同文件重传即覆盖，语义上分不清 | 同类别同文号生效即把旧版本置 `superseded`，检索只认现行有效 | `service._supersede_previous`、用例 `test_superseded_version_is_not_retrieved` |
| 重复检测/增量 | 按文件名整篇替换 | 内容哈希去重（同内容直接复用登记）+ 索引指纹（`knowledge/v1:hash`）判断是否跳过重建 | `register`、`index_document` |
| 访问权限 | 只有接口级 `module_ai:rag:query`，**任意持权用户可检索全部文档** | 文档级：组织/部门/个人范围 + 必需权限 + 有效状态/日期，检索、清单、详情共用同一判定 | `knowledge/access.py` |
| 检索降级 | 先嵌入再检索，嵌入失败整次不可用 | 关键词为主 + 向量增强（RRF），嵌入失败降级并记录 `degraded` | `search.py`、用例 `test_search_degrades_to_keyword_when_embedding_unavailable` |
| 引用 | 文件 + 页码 + 入库时间 | 追加条款号/章节/版本/生效日期，并进入证据链与 `render_knowledge` | `harness/evidence.py`、`agent/tools.py` |
| 冲突提示 | 无 | 同类别多份现行制度并存时输出 `conflicts` 并以「必要说明」进入回答上下文 | `search._conflicts`、`_conflict_warnings` |
| 上传安全 | 合约有；RAG 无 | 制度复用同一套：扩展名+文件头、大小上限、ZIP 炸弹、路径必须在上传目录、注入提示 | `parser.py` |
| 敏感数据外发 | 无控制 | `sensitivity=restricted` 默认**不送外部 Embedding**，只做关键词检索 | `service._index_vectors` |

### 1.1 仓库内制度文件清单（待入库）

按要求「不自行编造制度内容」，本阶段**没有**把任何文件写进知识库。仓库里现有的都是需求/方案文档，不是制度原文：

| 文件 | 性质 | 是否可作为制度入库 |
| --- | --- | --- |
| `docs/business/经营合约指标库 v5.xlsx` | 指标库主数据 | 否（业务数据，非制度） |
| `docs/business/26年战略&经营合约&组织绩效管理.xlsx` | 目标/合约数据 | 否 |
| `docs/business/26年下半年-经营合约管理系统项目任务书.pdf` | 项目任务书 | 否 |
| `docs/business/组织绩效管理系统 · 导航结构清单·系统需求.pdf`、`搭建需求.pdf`、`智能纪要…pdf` | 需求与纪要 | 否 |
| `docs/P3-P5.1_1207评审修改版/**/*_需求说明.docx` | 页面需求说明 | 否 |

**待业务提供的制度原文**（清单占位，提供后按下方流程入库）：

| 制度 | 类别建议 | 状态 |
| --- | --- | --- |
| 经营合约管理制度 | `contract` | 待提供 |
| 组织绩效管理制度 | `performance` | 待提供 |
| 绩效考核办法 | `appraisal` | 待提供 |
| 指标库管理细则 | `index` | 待提供 |
| 审批及评价操作规范 | `approval` | 待提供 |

## 2. 文档解析与知识检索架构

```text
上传 ──► parser.save_upload（内容寻址、类型/大小/炸弹校验）
        └─► KnowledgeDocumentModel（登记：版本/生效/范围/权限/敏感级）
              └─► index_document（短会话分段）
                    ├─ parse_document_async（线程池 + 超时；DOCX/XLSX/PDF/MD/TXT）
                    ├─ build_clauses（章节/条款结构化，稳定 clause_id）
                    ├─ 写 ai_knowledge_clause（正文 + 词项权重 + 预筛串）
                    └─ 可选：批量 Embedding → ai_vector_chunk（tenant=knowledge，filename=document_id）
```

```text
提问 ──► visible_documents（有效状态/日期 + 范围 + 权限，一次算清可见文档）
        ├─ 关键词：keywords LIKE 预筛（候选上限 300）→ 词项加权重合度打分
        ├─ 向量：可用时 dense_search(source_keys=可见文档ID) → RRF 融合
        ├─ 排序与预算：top_k、KNOWLEDGE_CONTEXT_MAX_CHARS 截断
        └─ 输出：条款级命中 + sources + conflicts + trace（vector_used/degraded/tokens）
              └─► search_knowledge 工具 → 证据册 add_knowledge → render_knowledge → 模型组织回答
```

设计取舍：

- **权限过滤放在 SQL 层**：先把可见文档解析为 ID 集合，条款与向量查询都带 `document_id IN`，未授权文档既不参与召回也不进入上下文。
- **向量表不改结构**：复用 `ai_vector_chunk`，以 `filename=document_id` 作为来源键过滤；关闭向量检索的环境 `ai_knowledge_*` 照常工作，只是没有稠密召回。
- **词项不用哈希键**：制度库的 `terms` 存原始二元词，既能打分也能做 SQL 预筛；指标语义库继续用原有的哈希词项，互不影响。
- **状态分层**：`status`（有效状态）与 `parse_status`（解析/索引状态）分开，旧版本失效后条款仍可治理与追溯。

## 3. 制度问答实际效果（自动化）

| 场景 | 结果 | 证据 |
| --- | --- | --- |
| 按条款定位 | 命中条款带 `clause_no=第三条`、`section_path=…/第二章 编制与审批`、页码 | `test_search_returns_clause_number_and_source` |
| 自然语言问制度 | 关键词召回 Top5（2000 条款语料） | 基准：P50 5.2ms / P95 5.8ms |
| 多制度并存 | `conflicts` 列出各自版本与生效日期，并以「必要说明」进入回答上下文 | `test_conflicting_current_documents_are_reported` |
| 无依据 | 无命中返回 `status=empty`，工具明确「未检索到」，不调用模型编造 | `agent/tools.py`、`knowledge-query` Skill 约束 |
| 版本冲突 | 旧版本 `superseded` 后不再被检索 | `test_superseded_version_is_not_retrieved` |
| 越权检索 | 缺权限文档不进入命中（SQL 层过滤） | `test_search_excludes_documents_without_permission` |
| 恶意文档 | 疑似指令只提示、不执行，且不改变工具与权限 | `test_injection_text_is_reported_not_executed`、`test_contract_ai_document.py::test_prompt_injection_*` |

**未验证**：真实模型（glm-5.3）在真实制度原文上的回答质量与引用准确率——需要业务提供制度文件与外部模型调用授权（见 §7）。

## 4. 组织记忆与权限验收结果

| 项 | 结论 |
| --- | --- |
| `ai_memory` 模型与迁移 | 已存在并处于单一 head 之前（`55528d71e70d` → `20261223_ai_memory` → `9d63de74a5a2` → …），本阶段未改动 |
| 三级作用域 | 个人/部门/组织，检索期按当前身份过滤；本阶段补 `Principal.dept_id`，让**智能体工具**与接口看到同一部门范围 |
| 生命周期 | 候选/确认/纠正/撤销/删除/过期/来源失效由 P10.2/P10.3 覆盖，未改动 |
| 跨会话复用 | 由既有 `MemoryRetriever` 保证 |
| 知识库与记忆边界 | 制度原文只进条款表；记忆只存「已确认的口径/偏好」，不复制制度全文 |
| 只读召回接口 | 新增 `GET /ai/memory/recall`：`touch=False`，不写使用次数，返回 items + trace |
| 迁移安全 | 本阶段新迁移 `down_revision` 指向链尾 `20261209_contract_approval_diffs`；`downgrade -1` 仅回滚 `ai_knowledge_*` 两张表 |

## 5. Worker 与真实环境收口

| 项 | 状态 |
| --- | --- |
| 制度文档解析/索引进持久任务 | 已接入：`KIND=knowledge_doc_index`，`register_knowledge_runners()` 在启动时登记；大文件或非同步场景返回 `task_id`，`GET /ai/knowledge/tasks/{id}` 轮询 |
| 任务创建/排队/执行/取消/重试/恢复 | 复用既有 `TaskStore` + worker（P2 起验证）；本阶段只新增一个 runner，未改调度 |
| 短事务与连接释放 | 入库分三段各自开短会话：读登记 → 线程池解析（不连库）→ 写条款 → 嵌入（不连库）→ 写向量 |
| 角色权限种子 | 沿用既有 `module_ai:rag:query/upload/delete`，**未新增权限串**，避免与现有角色授权脱节；菜单名由迁移改为「制度知识库」 |
| Playwright | 未执行（需要登录态与运行实例授权）；页面已按现有 `AiRag` 路由改造 |
| 真实模型 + 真实业务联合 | 未执行（见 §7） |

## 6. 测试与性能

### 测试

| 范围 | 结果 |
| --- | --- |
| AI + 合约/评价/分析/指标 AI 全量（`-k ai/harness/…`） | **442 passed, 47 skipped**（12 分钟） |
| 新增制度库单测 `tests/test_ai_knowledge.py` | 21 passed |
| 新增制度库接口 `tests/test_ai_knowledge_api.py` | 4 passed |
| 记忆只读召回 | 1 passed（`test_read_only_recall_does_not_count_usage`） |
| P7 合约解析回归 | 10 passed（解析改为复用通用层后行为不变） |
| 改动文件 ruff | 全部通过（仅对改动路径执行） |

### 性能（SQLite，50 份文档 / 2000 条款）

| 指标 | 数值 |
| --- | --- |
| 建库 + 词项生成 | 615 ms（一次性入库 2000 条） |
| 关键词检索 | P50 **5.2 ms**，P95 **5.8 ms**，返回 5 条 |
| 纯向量路径 | 未测（需要可用的 pgvector + 外部 Embedding；dev 上单次嵌入约 180 ms，故默认不开启语义检索时**零模型/零嵌入调用**） |

与 P10.5 基线对比：P10.5 的只读工具 P95 为 50–135 ms（业务查询）。制度检索关键词路径 **5.8 ms**，低于该基线；开启向量增强时额外付出一次嵌入往返（约 180 ms，dev 实测），属于新增外部调用，已在配置中可关闭。

## 7. 未验证事项与上线阻塞清单

| # | 事项 | 原因 | 影响 |
| --- | --- | --- | --- |
| 1 | 真实制度原文入库 + 真实模型问答 | 仓库无制度原文；需业务提供文件 | 回答质量与引用准确率无真实样本 |
| 2 | 真实 Embedding/向量召回质量 | 需要 `VECTOR_STORE_ENABLE` + pgvector + 外部服务；本阶段验证的是降级路径 | 语义召回阈值未校准 |
| 3 | 开发库迁移应用 | 迁移已写入仓库且与开发库 head 一致，但**未在共享库执行验证**；需要写库授权 | 其他环境升级前建议先在克隆库演练 |
| 4 | 后台索引任务全链路（PG） | 需要 PG + worker + 写库授权 | SQLite 上只验证了同步路径 |
| 5 | Playwright 页面验收 | 需要运行实例与登录态 | 页面交互未截图验证 |
| 6 | 角色授权确认 | 沿用既有 `module_ai:rag:*`，未新增权限；需管理员确认目标角色确有该权限 | 无权限用户看不到菜单/按钮 |

> 授权后可一次性完成 1–5：写开发库跑迁移 + 入库两份制度原文 + 用真实模型跑 4 个问答场景 + 截图。

## 8. P11.2 个性化指标推荐前置条件

已具备：

- `GET /ai/memory/recall?query=…&limit=…`：只读、按身份过滤、不产生模型调用、不写使用次数，可直接作为推荐特征的记忆侧输入。
- 知识库检索可限定 `document_id` / `category`，推荐解释可以精确引用「指标库管理细则 第X条」。
- 条款级 `terms` 与文档级 `category/scope` 已入库，可按部门/角色范围做候选召回。

仍缺：

1. 指标推荐所需的**行为事实源**（谁在什么周期采纳/忽略了哪些指标）——属于业务数据，需要 P11.2 明确口径。
2. 推荐结果的**可解释引用格式**尚未定义（建议复用 `KnowledgeHit` 字段：`clause_no/section_path/version_label`）。
3. 个性化排序是否需要模型参与、参与时的预算上限，需 P11.2 决策（当前制度检索默认零模型调用）。

## 9. 回滚

- 迁移：`alembic downgrade -1` 从 head `20261224_knowledge_menu_title` 回退菜单更名；再 `-1` 回退到 `75e5958a46ab` 之前（只删 `ai_knowledge_document` / `ai_knowledge_clause`），**不会影响** `ai_memory` 及其后的合约迁移。
- 代码：`KnowledgeRouter` 从 `app/api/v1/routers.py` 摘除即可停用接口；`search_knowledge` 工具在无可见文档时返回空结果，不影响其他工具。
- 配置：`KNOWLEDGE_ENABLE=False` 关闭检索；`KNOWLEDGE_VECTOR_ENABLE=False` 只走关键词。

## 10. 交付物

| 类型 | 文件 |
| --- | --- |
| 通用解析 | `backend/app/modules/ai/knowledge/parser.py` |
| 结构化分块 | `backend/app/modules/ai/knowledge/chunker.py` |
| 模型 | `backend/app/modules/ai/knowledge/model.py` |
| 访问控制 | `backend/app/modules/ai/knowledge/access.py` |
| 检索 | `backend/app/modules/ai/knowledge/search.py` |
| 服务 | `backend/app/modules/ai/knowledge/service.py` |
| 接口 | `backend/app/modules/ai/knowledge/controller.py`、`schema.py` |
| 持久任务 | `backend/app/modules/ai/knowledge/task.py` |
| 迁移 | `2026_12_24_1000_knowledge_base.py`、`2026_12_24_1001_knowledge_menu_title.py` |
| 前端 | `frontend/web/src/api/module_ai/knowledge.ts`、`src/views/module_ai/rag/index.vue` |
| 测试 | `tests/test_ai_knowledge.py`、`tests/test_ai_knowledge_api.py`、`tests/test_ai_memory.py` |
