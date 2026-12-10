# P11.3 经营合约智能审查深化

> 阶段：P11.3　状态：**代码与自动化验收完成，真实业务数据与页面化验收待授权**
> 关联：`p7-contract-intelligence.md`、`p11-1-knowledge-foundation.md`、`p11-2-personalized-metric-recommendation.md`

## 0. 结论先行

| 项 | 结果 |
| --- | --- |
| 审计结论 | P7 已有 RulePack（11 组规则）、审核简报、版本缓存、异步任务、意见草稿；本阶段**只补真实差距**，未新增智能体、未改提交校验口径 |
| 差异化审核 | 服务端按「会话身份 + 合约审批节点」推导视角（EMT / 总裁办运营 / 通用）；接口**不接收任何视角参数**，前端无法指定身份 |
| EMT 视角 | 结构、指标质量、权重口径、重复、目标值、赋分规则、战略承接、简报、意见草稿（复用既有规则与统计） |
| 运营视角 | EMT 全部能力 + 历史 EMT 意见归纳 + 同类组织对标 + 指标类型/属性结构检查 |
| 同类组织对标 | 同周期 + 同部门类型 + 已提交合约 + 当前数据范围内的部门；描述性统计与同名指标目标值差异，**只提示、不阻断** |
| 提交前检查 | 新增 1 条 WARN 规则「属性与权重一致性」；阻断仍**只**来自现有提交校验；`analyze` 输出补充 `blocking` 风险等级 |
| 页面集成 | 审核页简报组件进入即自动加载确定性结果；默认零模型调用；「AI 风险分析」仍需显式勾选 |
| 缓存失效 | `content_hash` 增加**审批/签约流水指纹 + 权限摘要**，规则版本升到 `contract-review/v2`；对标与意见每次实时计算不缓存 |
| 性能 | 对标（30 组织 × 8 指标）P50 8.3ms / P95 9.2ms；意见归纳（10 份合约）P50 2.0ms / P95 2.9ms（SQLite，零模型调用） |
| 测试 | 新增 16 个用例；P7 合约 AI 既有 30 用例 + 21 passed/4 skipped 集成用例全绿；AI 相关全量 **494 passed / 49 skipped**；前端 124 passed + `vue-tsc` + eslint |
| 未验证 | 真实 PostgreSQL/开发库页面验收、Playwright、真实模型语义分析、真实业务阈值确认 |

## 1. 已有实现审计与差距

| 需求（P11.3 §） | P7 现状 | 本阶段处理 |
| --- | --- | --- |
| §1 EMT 视角：结构/质量/权重/重复/目标值/评分规则/战略 | RulePack + `structure`/`weights`/`strategy`/`key_checks` 已具备 | 视角化输出：`mode` 标明能力清单与当前节点；内容复用既有规则，不重写 |
| §1 运营视角：覆盖 EMT + 历史意见归纳 + 对标 + 类型/属性结构 | 无视角概念；无历史意见归纳；无对标 | 新增 `mode`、`opinions`、`peer` 三块，新增属性结构 WARN 规则 |
| §1 审核简报与意见草稿 | 简报已有；草稿由前端拼装 | 服务端按视角生成 `opinion_draft`，前端优先使用，旧缓存回退本地拼装 |
| §1 按身份与节点自动选择、前端不可指定 | 身份只用于缓存隔离 | 新增 `review.py::resolve_review_mode`，纯服务端推导 |
| §2 同类组织对标 | 只有本部门历史对比（`history_compare`） | 新增 `peer.py`：可比口径、分布、同名目标值差异、重复/异常、历史变化 |
| §3 提交前质量检查 | 11 组规则、位置/依据/建议 | 新增属性规则；`ContractAiCheck.blocking`；属性分布进统计 |
| §4 页面集成 | 需手动点「生成简报」；缓存不含审核记录/权限 | 自动加载；哈希加入审批流水与权限摘要；运营视角区块实时计算 |
| §5 验收与文档 | — | 本文档 + 16 个新用例 + README 更新 |

## 2. 差异化审核

### 2.1 视角如何确定

`app/modules/perf/contract_ai/review.py::resolve_review_mode`：

| 输入 | 来源 | 说明 |
| --- | --- | --- |
| 业务身份 | `AuthSchema.identity`（会话） | `kind` + `role_code` + `dept_id`，由 `IdentityService` 在切换时写入 |
| 管理员资格 | `has_admin_privilege(auth)` | 只有显式管理员身份才按管理员口径；业务身份一律收敛 |
| 审批节点 | `biz_contract.approval_status` | `pending_emt → emt_review`、`pending_review → ops_review`、`pending_coo → coo_review` |

输出 `ContractAiReviewMode`：`role`（emt/ops/general）、`label`、`capabilities`、`node`、`node_label`、
`at_node`、`reason`。接口入参没有任何视角字段，前端传什么都不会改变视角。

- `role=emt`：EMT 能力清单；`at_node` 表示当前是否确实在 EMT 节点。
- `role=ops`：EMT 能力 + 3 项运营能力；同一份 RulePack 与同一数据范围。
- `role=general`（管理员、被考核人、COO/CEO 等其他身份）：仍输出确定性结果，只做通用提示，
  不额外暴露跨部门对标，避免「换个身份就能看到别人合约」。

### 2.2 审核内容映射

| 审核能力 | 数据来源 |
| --- | --- |
| 合约结构与指标质量 | `structure`（条数、类型、来源、属性、类型权重）+ RulePack |
| 权重口径与合计 | `weights`（合计、团队管理、最高/最低、0 权重行）+ 现有阻断规则 |
| 重复指标 | `duplicate-name` / `duplicate-reference` 规则 |
| 目标值可核对性 | `target-format` 规则 + `history_compare` |
| 赋分规则完整性 | `cap-score` 规则 + 权重属性 |
| 战略承接 | `strategy`（可用/已关联/缺失）+ `strategy-link` 规则 |
| 审核简报 | `basic_info/structure/weights/strategy/version_diff/history_compare/risks/key_checks` |
| 意见草稿 | `opinion_draft`（确定性文本，必须人工编辑） |
| 历史 EMT 意见归纳 | `opinions`（运营视角，见 §2.3） |
| 同类组织对标 | `peer`（运营视角，见 §3） |
| 类型与属性结构 | `structure.by_attribute` / `type_weight` + `attribute-weight` WARN |

### 2.3 历史 EMT 意见归纳（运营视角）

`review.py::emt_opinion_summary`：

- 范围：当前部门最近 10 份合约（含当前合约），读取 `biz_contract_approval` 中 `node=emt` 的记录；
- 处理情况为确定性判定：**该轮之后是否重新提交**（后续轮次出现 submit/resubmit）、
  **后续轮次是否改动过目标行**（`adjustments`/`target_diffs` 非空）、**合约最终审批状态**；
- 主题分类按意见文本是否提及规则关键词（权重/目标值/重复/定义/战略/指标库/部门职责），
  明确标注「按关键词归类，未经语义分析」；
- 没有历史意见时返回 `available=false` 与原因，不编造历史。

## 3. 同类组织对标

`app/modules/perf/contract_ai/peer.py`。

### 3.1 可比口径

| 条件 | 取值 | 理由 |
| --- | --- | --- |
| 考核周期 | 与当前合约同一 `period_id` | 不同周期的目标不可直接比较 |
| 组织分类 | `biz_contract.dept_type` 相同 | 部门类型快照是现有 PBC 分档分组依据 |
| 合约状态 | `submit_count > 0` | 草稿不参与，避免空合约拉低中位数 |
| 数据范围 | `ContractService.readable_dept_ids(period_id)` | 与合约模块同一权限口径；`None` 才代表不限部门 |
| 排除 | 当前部门 | 不与自身比较 |
| 上限 | 30 份合约 | 控制查询与渲染规模 |

历史变化对比上一个 `period_code`（同一批部门的合约），只统计指标名称集合的增减。

### 3.2 输出

| 区块 | 内容 |
| --- | --- |
| `orgs` | 可比部门、指标条数、审批状态 |
| `counts` | 当前/中位数/最小/最大/平均指标数 |
| `types` / `attributes` | 指标类型/属性的占比：当前 vs 同类中位数/均值 |
| `weights` | 当前最高权重 vs 同类中位数 |
| `targets` | 同名指标的目标值差异（同类各组织取值、去重值数量、是否不一致） |
| `peers_only` | 同类组织有、本合约没有的指标名称 |
| `duplicates` / `abnormal` | 重复组数、非权重指标带权重行数、定义缺失行数：当前 vs 同类中位数 |
| `history` | 上一周期同类组织的指标增减与中位数 |
| `flags` | 启发式差异提示（2 倍阈值），**只提示、不阻断** |
| `warnings` | 可比组织不足、数据范围受限等说明 |

没有可比组织时返回 `available=false` 并说明原因（例如 EMT 只有本部门范围），不生成任何伪造统计。

## 4. 提交前质量检查

- 正式阻断**未新增**：仍是 `_check_targets_ready` / `_check_weight_total` / `_check_team_weight`、
  合约主体与归档只读等现有提交校验；AI 语义结果只作 `warn`。
- 新增 `attribute-weight`（WARN）：底限型/红黑榜填写了权重，提交时会被现有入库口径清零，属客观矛盾；
  属性为空按「权重指标」处理是既有默认，不再提示。
- `analyze` 的每条检查包含：`location`（第 N 条）、`basis`（规则版本 + 场景）、`status`（风险等级）、
  `blocking`（是否提交阻断）、`suggestion`（修改建议），并补充 `attribute_distribution` 与 `blocking` 计数。
- RulePack 版本升级为 `contract-review/v2`，旧缓存按版本自动失效。

## 5. 页面集成与缓存

- `contract-ai-brief.vue`：进入审核详情即自动加载（`semantic=false`，零模型调用），
  合约切换时按新 `contractId` 重新加载；加载中不阻塞页面其他区域。
- 展示顺序：基础信息 → 结构/战略标签 → **审核视角**（标签 + 节点 + 能力提示）→ 重点核查 →
  规则风险 → 历史对比 → **同类组织对标** → **历史 EMT 意见** → AI 总结 → 意见草稿按钮。
- 「AI 风险分析」保持默认关闭；勾选后才把合约字段发送给模型，并持续显示数据外发提示。
- 缓存键（`content_hash`）包含：
  1. 规则版本；
  2. 有效身份（用户、身份类型、角色、部门、**权限集合摘要**）；
  3. 合约头（id/部门/周期/冻结版本号）；
  4. 目标行内容与指标库/战略快照；
  5. **审批/签约流水指纹**（条数 + 最大记录 ID）。
- 对标与意见归纳**不进缓存**：每次请求实时查询，其他部门合约或历史审核记录变化后立即反映；
- 语义分析结果随简报缓存，内容/身份/规则/流水任一变化即重算。

## 6. 验收对照

| # | 场景 | 结果 | 证据 |
| --- | --- | --- | --- |
| 1 | EMT 与运营视角能力差异 | 通过：运营 ⊃ EMT，且运营独有 3 项 | `test_emt_and_ops_modes_differ_and_ops_covers_emt` |
| 2 | 管理员/其他身份退回通用视角 | 通过 | `test_admin_and_other_roles_use_general_mode` |
| 3 | 身份字典缺失不误判高权限 | 通过 | `test_resolver_ignores_untrusted_identity_shape` |
| 4 | 身份与节点不匹配明确提示 | 通过：`at_node=false` + 节点名 | 同上 |
| 5 | 同类组织只取同周期同类型 | 通过：财务部（不同类型）被排除 | `test_peer_benchmark_uses_same_type_period_and_scope` |
| 6 | 跨部门权限：受限范围不对标 | 通过：`scope=[本部门]` 时 `available=false` 并说明 | 同上 |
| 7 | 缺少部门类型不猜测 | 通过 | `test_peer_benchmark_without_dept_type_is_not_guessed` |
| 8 | 同名指标目标值差异 | 通过：营收不一致、交付一致 | `test_compare_peers_reports_distribution_and_target_differences` |
| 9 | 重复/异常配置只提示 | 通过：重复组、非权重带权重进入 `flags` | `test_compare_peers_flags_duplicates_and_non_weight_conflicts_only_as_flags` |
| 10 | 同类组织历史变化 | 通过：上一周期增减统计 | `test_peer_history_compares_previous_period_names` |
| 11 | EMT 意见归纳与处理情况 | 通过：驳回 → 已重提 → 最终已审批 | `test_emt_opinion_summary_reports_handling` |
| 12 | 无历史意见如实说明 | 通过 | `test_emt_opinion_summary_without_history_is_explicit` |
| 13 | 运营视角装配对标与意见；EMT 不跨部门 | 通过 | `test_attach_review_view_adds_peer_and_opinions_for_ops`、`..._keeps_emt_view_free_of_cross_dept_data` |
| 14 | 属性规则仅 WARN、不阻断 | 通过 | `test_attribute_rule_is_warn_only_and_never_blocking` |
| 15 | 审核记录/权限变化使缓存失效 | 通过：哈希随流水与权限摘要变化 | `test_content_hash_invalidates_on_approval_and_permission_changes` |
| 16 | 意见草稿为建议、不自动审批 | 通过 | `test_opinion_draft_summarises_mode_and_is_not_an_approval` |

## 7. 测试与性能

### 测试

| 范围 | 结果 |
| --- | --- |
| 新增 P11.3 用例（`tests/test_contract_ai_review_view.py`） | **16 passed** |
| P7 既有合约 AI 用例（rules/service/cache/document） | **30 passed**（RulePack 升 v2 后无回归） |
| 合约 AI 任务/工具/集成（task/tools/p7 integration） | **21 passed / 4 skipped** |
| 前端 | eslint 通过、`vue-tsc --noEmit` 通过、vitest **124 passed**（含并行会话新增用例） |
| 改动文件 lint | `ruff check` 全绿 |

> 后端 AI 相关全量回归：**494 passed / 49 skipped**（`-k "ai or knowledge or harness or contract_ai or memory or orchestration or agent or profile or recommendation or p7 or p8 or p9 or rule"`，P11.2 基线 470 passed）。

### 性能（SQLite，关闭向量与模型）

| 路径 | 规模 | 延迟 |
| --- | --- | --- |
| 同类组织对标 `peer_benchmark` | 30 个同类组织 × 8 指标 × 2 周期 | P50 **8.3ms** / P95 **9.2ms** |
| 历史 EMT 意见归纳 `emt_opinion_summary` | 10 份合约 + 全部审批流水 | P50 **2.0ms** / P95 **2.9ms** |
| 模型调用 | 默认路径 | **0 次**（仅勾选 AI 风险分析时 1 次） |

对标与意见都是固定条数查询（合约 ≤30、流水 ≤10 份合约），不随全库数据量线性增长。

## 8. 关键代码改动

| 文件 | 说明 |
| --- | --- |
| `perf/contract_ai/review.py`（新增） | 视角推导、能力清单、历史 EMT 意见归纳 |
| `perf/contract_ai/peer.py`（新增） | 同类组织对标查询与纯函数比较 |
| `perf/contract_ai/rules.py` | 新增 `attribute-weight` WARN；`RULE_VERSION → contract-review/v2` |
| `perf/contract_ai/schema.py` | `ContractAiReviewMode`/`PeerBenchmark`/`OpinionSummary`；`ContractAiCheck.blocking` |
| `perf/contract_ai/service.py` | 视角装配、意见草稿、结构/权重统计扩展、哈希加入流水与权限 |
| `perf/contract/contract_service.py` | `readable_dept_ids` 暴露同一数据范围口径 |
| `frontend/.../contract-ai-brief.vue` | 自动加载、视角/对标/意见展示、服务端草稿 |
| `frontend/src/api/module_perf/contract-ai.ts` | 新增类型与字段 |
| `frontend/src/locales/langs/{zh,en}.json` | 15 组新词条，中英对称 |

未新增智能体、未新增工具、未改审批链与提交校验。

## 9. 未验证事项与阻塞

1. **真实业务数据验收**：开发库查询属未授权数据库操作，本轮未读取真实合约数据；
   对标中位数、同名目标值差异、历史意见归纳均只在构造数据上验证。
2. **页面化验收**：Playwright 未运行（登录态/浏览器条件）；本轮只做类型检查和单测。
3. **真实模型语义分析**：本轮未调用外部模型；`semantic=true` 的提示与降级沿用 P7 结论。
4. **业务阈值**：对标差异提示使用 2 倍启发式倍数，未经业务确认；任何提示都不阻断审批。
5. **部门类型口径**：对标依赖 `biz_contract.dept_type` 快照；历史合约若为空则不参与对标并提示。
6. **意见主题分类**：按关键词归类，不等于语义归纳；需要更准确的归纳时应由业务确认是否引入模型。

## 10. 回滚

- 代码：`review.py`、`peer.py` 为新增文件，删除即回到 P7 行为；`rules.py` 版本号改回 v1 可恢复旧缓存键。
- 数据：本阶段**未新增表、未新增迁移**，仅使用既有 `biz_contract`、`biz_contract_target`、
  `biz_contract_approval`、`biz_contract_ai_report`；回滚无需数据库变更。
- 缓存：旧规则版本的行仍在 `biz_contract_ai_report`，按 `rule_version` 过滤，不影响运行。
