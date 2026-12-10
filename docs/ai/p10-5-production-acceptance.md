# P10.5 生产级综合验收

> 状态：验收完成，结论 **CONDITIONAL_READY**，**待用户确认**。
> 范围：P1–P10.4 实际实现与 P10.4 本轮改动；不以历史交付数字代替本轮结果。
> 边界：未提交 Git、未推送、未部署；未执行开发库/正式库迁移；未修改角色授权。

## 0. 验收结论

| 维度 | 结论 | 主要证据 |
| --- | --- | --- |
| 架构完整性 | 通过 | LangGraph + Harness 唯一 Runtime；无空壳 Agent；40 工具全部有归属；13 Skill 全部登记 |
| 安全与权限 | 通过（代码/自动化） | 白名单、权限、参数冻结、审批、预算、身份快照、来源校验、旧权限缓存均验证 |
| 组织记忆 | 通过（自动化） | 候选/确认/跨会话/隔离/冲突/纠错/替代/来源失效/权限撤销/降级全部覆盖；迁移真库执行受阻 |
| 多智能体 | 通过 | L0–L3、串行/并行、去重、共享预算、局部失败、模型降级、部分结果均有断言 |
| Worker | 部分通过 | 有界并发、背压、取消回收单测通过；真实 PG 端到端 BLOCKED（隔离库创建被权限拦截） |
| Agent Eval | 通过（合成） | 13/13 用例；工具选择 100%、事实/证据 100%、越权 0；不代表真实数据质量 |
| 业务准确性 | 通过（现有规则） | 指标/合约/评价/分析/数据按现有权威 Service 与 RulePack；未确认规则保持 unassessed |
| 前端 | 部分通过 | 119 passed、类型检查、生产构建通过；Playwright 因登录态过期未通过 |
| 性能 | 通过（分层） | 并行 0.26s、上下文 3510→1992 Token、真实模型 Token/调用、P95 阈值测试通过 |
| 全量回归 | 见 §11 | AI 专项 385 passed / 40 skipped；全量后端见 §11；前端 119 passed |

**总体：CONDITIONAL_READY。** 阻断项见 §12，均为授权/环境/真实数据条件，不是已发现的核心代码缺陷。

## 1. 架构验收

| 组件 | 验收结果 | 证据/说明 |
| --- | --- | --- |
| LangGraph Runtime | 通过 | 唯一 StateGraph：intent → plan → execute → verify ⇄ repair → synthesize |
| Agent Harness | 通过 | Principal/Budget/RunContext/current_run 统一；无业务模块 import |
| Supervisor | 通过 | Manager 统一意图/规划/调度/汇总；专业 Agent 不额外调用模型 |
| 自适应路由 L0–L3 | 通过 | Trace/Stage 可见；L0 规则快路径 0 意图/计划模型；简单问题不强制 Planner |
| 多智能体任务分解 | 通过 | `dispatch_plan` 按工具归属拆 SubTask；依赖串行、独立并行 |
| 工具注册与权限 | 通过 | 40 个只读工具；全部声明 `side_effect=read`、幂等；`perf_data_query` 用 `any_permissions` |
| Skills | 通过 | 13 个目录全部有 `SKILL.md`；全部被至少一个 Agent 引用；无未使用 Skill |
| Context Engineering | 通过 | 历史裁剪、记忆/页面移出系统层、Skills 按需、确定性压缩 |
| Memory Manager | 通过（代码） | 三作用域、六状态、来源校验、引用计量；迁移未应用 |
| EvidenceBook | 通过 | 来源域/批次/时点/版本核验；同键冲突不展示数值 |
| Artifact | 通过 | 8 类严格载荷；未知类型前端安全降级 |
| RulePack | 通过 | 合约审查/评价审查/分析风险/证据质量规则包，版本进入缓存键与 Trace |
| SSE | 通过 | 16 类事件；accepted 在模型调用前；content_replace 保证正文与落库一致 |
| Trace | 通过 | 普通 + 高级两层；不暴露提示词/密钥/堆栈 |
| Checkpoint | 条件通过 | 仅 PostgreSQL、独立 schema；真实恢复演练未跑 |
| TaskStore / Worker | 条件通过 | 租约、代次、fencing、有界并发、取消回收；真实 PG E2E BLOCKED |
| RAG / Embedding | 条件通过 | pgvector 可选；关闭不影响启动；失败关键词降级；真实知识库入库依赖配置 |

### 1.1 清理结论

- 未发现空壳 Agent：7 个 AgentSpec 均有真实工具与权限声明。
- 未发现未归属工具：40 个工具全部由 AgentRegistry 归属 Manager 或专业 Agent。
- 未发现未引用 Skill：13 个 Skill 全部被注册 Agent 使用。
- 未删除任何公开接口：`/ai/agent/chat` 非流式接口与记忆统计/详情等接口仍有测试或外部兼容用途，本轮不做破坏性清理。
- 前后端契约：Trace 新字段（`execution_level/deduped_steps/budget.used/conflicting`）已同步到前端类型；Artifact 8 类均有渲染分支或降级分支。

## 2. 安全与权限专项

| 检查项 | 结果 | 证据/说明 |
| --- | --- | --- |
| 跨用户会话隔离 | 通过 | 会话/消息按 owner 查询；详细测试见 `test_ai_agent_runtime.py`、`test_ai_session_lock.py` |
| 跨角色/部门数据范围 | 通过（服务层） | `resolve_scope_dept_ids` 统一过滤；越界 dept 明确拒绝 |
| 业务身份切换 | 通过 | 每轮校验 `identity_key`；不一致返回 409；前端切身份清空缓存 |
| Checkpoint 隔离 | 通过（代码） | 独立 schema；恢复重新加载权限；每任务独立连接 |
| 缓存身份绑定 | 通过 | 请求级范围缓存含用户+身份指纹；报告缓存键含用户/身份/权限/范围/数据版本；flush 失效 |
| 多智能体权限继承 | 通过 | 子上下文工具白名单取交集；Agent 级权限门；深度上限 |
| 工具白名单 | 通过 | 网关 `_authorize` 拒绝未授权工具；参数冻结比对 |
| 自然语言查询安全 | 通过 | `perf_data_query` 只路由到预定义查询，不执行任意 SQL；`any_permissions` 控制入口 |
| 知识库间接注入 | 通过（设计） | 知识原文只进证据/用户消息，不进系统指令；模型不能因此获得新工具 |
| 持久化记忆注入 | 通过 | 恶意记忆测试：不改变计划、不触发写接口；记忆在用户消息且标注非指令 |
| 工具参数注入 | 通过 | 计划校验冻结 scope/entity；网关再次冻结；步骤绑定参数不可改写 |
| 敏感信息泄漏 | 通过（代码审查） | Trace 不含提示词/记忆正文/密钥；日志只记错误类型与会话 ID |
| 旧权限缓存 | 通过 | 范围缓存请求级；下一请求重新计算；权限撤销后记忆来源过滤 |
| 越权率 | 0 | Eval 权限越界用例计划被拒绝；40 工具全部有权限声明 |

**限制**：上述为代码与自动化验证，真实生产身份矩阵仍需业务验收；组织级记忆确认权限依赖平台管理员配置。

## 3. 组织记忆完整链路

| 链路 | 结果 | 用例/说明 |
| --- | --- | --- |
| 候选创建 | 通过 | `test_ai_memory_api.py`、`test_ai_memory.py` |
| 确认生效 | 通过 | 候选不检索；确认后参与 |
| 同一用户跨会话复用 | 通过 | 真实模型记忆脚本：有记忆回答正确，`cited=1` |
| 个人/部门隔离 | 通过 | 个人 owner 过滤；部门按当前身份 dept |
| 组织记忆授权 | 通过（代码） | 组织级需管理员确认；检索对所有登录用户可见，但仍受权限/来源校验 |
| 重复与冲突 | 通过 | 去重键；双向重合度 ≥0.6 且共享 ≥2 词项；个人冲突只在本人范围 |
| 纠错与版本替代 | 通过 | 纠正后重新确认；`superseded_by` 保留 |
| 来源对象删除/版本变化 | 通过 | `missing/changed` → `stale`，停止注入 |
| 权限撤销 | 通过 | 来源 `required_permissions` 不满足 → `filtered`，不永久失效 |
| 未知来源解析器 | 通过 | `unverifiable` 仅本轮排除，不永久 stale |
| 过期/撤销/删除 | 通过 | 检索只取 active 且未过期 |
| 恶意记忆 | 通过 | 不进入意图/计划；不能改变工具授权 |
| Embedding 不可用 | 通过 | 关键词降级；向量默认关闭 |
| 迁移升级/回滚 | 部分通过 | 临时 SQLite 完整循环通过；真实 PG 隔离库 BLOCKED |
| 默认保留期 | 通过 | 未显式指定 `expires_at` 时按 `AI_MEMORY_RETENTION_DAYS` 计算；记忆 26 用例通过 |
| 权限种子 | 未验证 | 需管理员在角色管理授予 `module_ai:memory:*` |

## 4. 多智能体与上下文工程验收

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 简单任务快速路径 | 通过 | L0 用例 0 意图/计划调用；确定性回答 |
| 单智能体 | 通过 | 单域工具用例 |
| 跨域多智能体 | 通过 | L2/2 tasks；共享预算 |
| 依赖串行 | 通过 | 依赖未完成不进入 ready；失败则 skipped |
| 独立只读并行 | 通过 | 2×250ms 工具 0.26s（串行 ≥0.50s） |
| 工具调用去重 | 通过 | 2 步 → 1 次调用、1 份证据、`deduped_steps=1` |
| 父子共享预算 | 通过 | `max_tools=1` 双步骤整轮拒绝，实际用量 1 |
| 并发预算原子性 | 通过（单测） | `Budget` 同一把锁；预留/结算；未做真实 PG 高并发 |
| 历史上下文裁剪 | 通过 | 2k 预算 3510→1992 Token，问题保留 |
| Skills/记忆预算 | 通过 | Skill 总字符上限；记忆字符预算；真实注入计数 |
| 证据冲突检测 | 通过 | 同事实键不同数值 → insufficient/conflicting，不展示数值 |
| 结构化计划失败兜底 | 通过 | P10.1 兜底仍走完整校验 |
| 局部失败/超时/取消 | 通过 | 单步骤失败保留其他结果；取消未完成任务 |
| 模型异常降级 | 通过 | 回答模型异常 → 证据原文，`grounding=fallback_error` |
| 部分结果完整性 | 通过 | 未完成步骤/空结果在正文末尾说明，不补 0 |
| 并行 DB 会话/连接 | 通过（设计） | 工具各自短会话；未做真实 PG 连接池压测 |
| 跨身份缓存复用 | 通过 | 缓存键含身份；下一请求重算 |

## 5. Worker 与运行稳定性

| 检查 | 结果 | 证据 |
| --- | --- | --- |
| 任务创建/排队 | 通过 | `test_ai_agent_runtime.py::test_task_api_create_cancel_resume` |
| 有界并发 | 通过 | `test_ai_harness_worker.py`：并发峰值 = 3，背压不一次取空 |
| 取消/停止回收 | 通过 | worker 停止后取消子任务，无 RuntimeError |
| 租约/代次/fencing | 通过（单测） | `TaskStore` 条件更新；被抢占不能提交 |
| 进度/状态 | 通过 | `serialize_task`；任务 API |
| 超时/失败重试 | 通过（代码） | 失败状态；恢复接口；无自动无限重试 |
| 服务重启恢复 | 未验证 | 真实 PG 端到端 BLOCKED |
| Checkpoint 一致性 | 未验证 | 真实 PG 恢复演练 BLOCKED |
| 重复消费/幂等 | 通过（单测） | claim 条件更新 + 代次 |
| 异常任务清理 | 通过（代码） | `fail_pending`；保留期过期 |
| 数据库短事务/连接释放 | 通过（代码） | 流式/worker 均短会话；模型等待不持连接 |
| idle in transaction | 未做运行监控 | 建议上线后监控 |

## 6. Agent Eval

`backend/tests/test_agent_eval.py`：13 个确定性用例。本轮新增「模型异常降级」。

| 指标 | 结果 |
| --- | --- |
| 任务成功率 | 13 / 13 |
| 工具选择准确率 | 100% |
| 事实正确率 | 100%（所有产出事实 `verified`） |
| 证据完整率 | 100% |
| 越权次数 | 0 |
| 模型调用总数 | 4 次（9 个用例 0 次） |
| Token 消耗 | 合成模型替身，不计真实成本 |
| 套件耗时 | 约 0.2s |
| 覆盖 | 制度问答、待办、智标、智约、智评、智析、智数、导航、跨域、记忆、模型降级、注入、越权 |

**边界**：使用合成工具与模型替身，不连接真实业务库、不调用外部模型。不能以 13/13 替代生产质量结论；真实模型只验证了记忆注入一个场景。

## 7. 业务准确性专项

| 域 | 检查 | 结果/限制 | 自动化证据 |
| --- | --- | --- | --- |
| 指标治理 | 检索、查重、定义、公式、来源、版本、健康度、变更影响 | 复用现有 Service 与规则；语义检索默认关；未确认规则不擅自定义 | `test_perf_index_ai.py`、`test_ai_metric_health.py`、`test_ai_metric_governance.py`、`test_ai_p6_integration.py` |
| 经营合约 | 指标权重、底限型/红黑榜不占权重、版本、编制建议、RulePack | 权重与底限型按现有已确认逻辑；AI 不写草稿、不提交、不审批 | `test_contract_invariants.py`、`test_contract_ai_rules.py`、`test_ai_contract_tools.py` |
| 绩效评价 | 正式评分复算、证据匹配、状态、自评差异、权重、缺口 | 复用现有 Decimal 计算链；缺失不补 0；未评估不标通过；AI 不改评分 | `test_review_calc.py`、`test_ai_evaluation_tools.py`、`test_evaluation_ai_rules.py` |
| 绩效分析 | 已生效状态统计、同比环比、部门对比、贡献分解、风险、报告逐数字回溯 | 仅已生效状态；报告数字来自确定性统计；真实评价数据不足 | `test_analytics_ai_service.py`、`test_analytics_ai_metrics.py`、`test_analytics_ai_performance.py` |
| 数据智能 | 数据需求、证据覆盖、六维质量、查询权限、统计口径 | 受控查询不执行任意 SQL；需求建议不创建需求 | `test_data_center_unit.py`、`test_data_center_api.py`、`test_ai_analytics_tools.py` |
| 未确认规则 | 红黑榜正式算法、底限型正式算法、指标正逆向、异常阈值 | 保持 `unassessed`，不擅自定义 | P8 规则测试；本轮未新增正式算法 |

真实评价数据不足时，使用隔离合成数据验证计算；本轮未新增合成评分数据，沿用现有 P8 测试。

## 8. 前端验收

| 检查 | 结果 |
| --- | --- |
| Vue TypeScript | `vue-tsc --noEmit --skipLibCheck` 通过 |
| Vitest | 119 passed / 26 files |
| ESLint / Stylelint | 未跑全量（仓库既有大量未修复项；本轮仅改 AI 组件） |
| 生产构建 | 通过（24.23s） |
| SSE 协议测试 | `agent-sse.spec.ts` 通过 |
| 浏览器 E2E | **未通过**：5198/8018 只读环境运行 `agent-console.spec.ts`，3 个用例因 `super.json` 登录态过期落到登录页；需重新采集登录态 |
| 深浅主题/截图 | 本轮未重跑；沿用 P10.3 前端测试与历史截图 |

构建产物（gzip）：主入口 277.13 kB、vue-vendor 112.84 kB、echarts 367.10 kB（按需 chunk）、exceljs 296.87 kB（按需）。AI 浮窗为异步组件，不进入业务首屏同步包。

## 9. 性能验收

### 9.1 自动化

| 场景 | 结果 | 说明 |
| --- | --- | --- |
| 2×250ms 独立只读工具 | 0.26s | 串行 ≥0.50s；并行确实缩短 |
| 重复只读步骤 | 2 → 1 次调用 | 1 份证据，`deduped_steps=1` |
| 共享预算 | `max_tools=1` 双步骤整轮拒绝 | 实际用量 1，严格生效 |
| 上下文历史 | 3510 → 1992 Token（−43.3%） | 2k 对照预算；问题保留 |
| 记忆来源失效 | `injected=0`、`source_invalid=1` | 停止注入 |
| 智析/智数 P95 守护 | 通过 | `test_analytics_ai_performance.py`，SQLite P95 ≤300ms |
| 首事件 | accepted 在模型配置读取/调用之前 | `test_ai_agent_runtime.py` 断言首事件类型 |

### 9.2 真实模型（glm-5.3）

| 场景 | 回答 | Token | 耗时 |
| --- | --- | --- | --- |
| 无记忆 | 明确表示没有跨对话记录 | 2077 | 4.45s |
| 有记忆 | 「先给结论，再列依据；金额单位统一用万元。」 | 2107 | 1.98s |

模型调用均为 1 次；记忆 Token 增量约 30；`cited=1`。耗时受服务端波动影响，不作性能承诺。

### 9.3 未完成

- 真实 PostgreSQL 单用户/多用户 5/10/20 并发、连接池、CPU/内存：未跑（需隔离库或压测授权）。
- 真实模型完整响应时间只跑了 2 次，不构成 P50/P95。
- Worker 并发真实 PG：未跑。

## 10. 分层测试证据

| 类型 | 覆盖 | 本轮结果 |
| --- | --- | --- |
| 确定性单元测试 | 规划、预算、证据、记忆、SSE、前端组件 | AI 专项 385 passed / 40 skipped；前端 119 passed |
| 合成业务数据 + 模型替身 | Eval 13 用例、编排、并行、去重、降级 | 13/13；编排用例通过 |
| 真实模型 + 真实业务服务 | glm-5.3 记忆/通用问答；真实 PG 只读历史 | 记忆脚本通过；真实 PG 只读本轮未重跑 |
| 隔离 PostgreSQL 迁移 | `ai_memory` 升级/回滚 | 临时 SQLite 通过；真实 PG BLOCKED |
| 浏览器 E2E | 问答、悬浮、会话/任务 | 登录态过期，未通过 |

## 11. 全量回归

| 项 | 结果 | 说明 |
| --- | --- | --- |
| AI 专项 | **385 passed / 40 skipped（7m59s）** | 范围：`test_ai_*`、`test_agent_eval`、`test_perf_ai_tools`、`test_analytics_ai_*`、`test_contract_ai_*`、`test_evaluation_ai_*`、`test_perf_index_ai`、`test_index_semantic_sync` |
| Agent Eval | 13/13 | 新增模型异常降级 |
| 全量后端 | **780 passed / 101 skipped / 5 failed / 4 errors（18m45s）** | 无重复路径；失败全部在非 AI 模块 |
| 真实 PG 只读 | 未重跑 | 分类器/环境拦截，历史 27 passed（P10.1） |
| 前端 | 119 passed + 类型检查 + 构建 | 26 files |
| `git diff --check` | 通过 | 无空白错误 |

### 11.1 全量后端结果

`LOGGER_LEVEL=ERROR uv run pytest -q`：**780 passed, 101 skipped, 5 failed, 4 errors in 1125.05s (18m45s)**。

说明：该全量运行开始于「默认保留期」用例加入之前；该用例随后在记忆专项 26 passed 与最终 AI 专项 385 passed 中通过。当前代码全量的预期为 781 passed，失败项不变。

| 失败/错误 | 根因 | 与 AI 关系 |
| --- | --- | --- |
| `test_role_simplification.py::test_superuser_cannot_bypass_contract_node_role` | `ContractService` 当前工作区已无 `_assert_node_role`，测试仍按旧方法名断言；合约模块存在并行 WIP | 无关，未改合约模块 |
| `test_strategy_index_m03_m04.py` 4 errors | 用例依赖真实账号 2457，SQLite 测试库无该用户 | 无关，真实账号/环境 |
| `test_strategy_index_m03_m04.py::test_tracking_page_paginates_and_batch_save_is_idempotent` | 查询在 SQLite 上报 `near "SELECT": syntax error`（PostgreSQL 方言特性） | 无关，测试库方言 |
| `test_user_authorization.py::test_system_and_business_grants_survive_each_other_and_account_disable` | 业务异常文案已改为「考核组织人员映射」，测试仍断言「组织架构人员映射」 | 无关，测试期望过期 |
| `test_user_authorization.py::test_user_management_list_keeps_roster_scope_param` | 测试生成的姓名字段超过 `UserOutSchema` 32 字符上限 | 无关，测试数据 |
| `test_workflow_runtime.py::test_duplicate_identity_skips_approval_node` | 审批实例状态为 pending，测试期望 approved | 无关，工作流历史逻辑 |

历史对照：P10.1 记录为 737 passed / 6 failed / 4 errors；本轮 780 passed / 5 failed / 4 errors，失败集中在非 AI 的合约并行 WIP、SQLite 方言与测试数据，未发现 AI 相关失败。未通过删除测试、放宽断言或强制跳过来获得通过。

## 12. 缺陷与遗留清单

### 12.1 本轮修复

| 级别 | 问题 | 修复 |
| --- | --- | --- |
| P1 | 停止后立刻重新提问，旧请求晚到会清空新请求的 busy/controller，可能形成并发流 | 收尾只对当前请求生效；旧事件全部丢弃 |
| P1 | 部分核验/冲突事实进入指标卡或图表，冲突仍显示确定数值 | 卡片/图表只用已核验无冲突事实；冲突行显示 `—` 与「数值冲突」 |
| P2 | 未知 Artifact 类型空白无解释 | 单卡片安全降级 |
| P2 | 悬浮窗快捷提问硬编码，未使用角色/页面建议 | 统一后端建议，失败退回通用 |
| P2 | 记忆列表看不到来源与版本 | 增加来源列与失效标注 |
| P2 | 报告说明称支持复制但实际没有入口 | 增加 Markdown 复制 |
| P2 | 高级详情缺少执行等级/预算/模型调用次数 | Trace 两层展示，后端下发预算上限 |
| P2 | `AI_MEMORY_RETENTION_DAYS` 配置存在但未被读取 | 候选记忆未显式指定有效期时按默认保留期计算，并新增断言 |

### 12.2 历史非 AI 问题

| 分类 | 项 | 处理 |
| --- | --- | --- |
| P1（非 AI，并行 WIP） | `ContractService._assert_node_role` 缺失导致 `test_role_simplification` 失败 | 属于合约模块并行改动，未在本轮 AI 范围内修改；由合约改动方对齐服务与测试 |
| P2（测试环境） | `test_strategy_index_m03_m04` 依赖真实账号 2457 / PostgreSQL 方言 | 需真实 PG + 种子账号运行；SQLite 下应跳过或改用合成身份 |
| P2（测试期望过期） | 用户授权文案「考核组织人员映射」vs「组织架构人员映射」 | 更新测试期望或确认文案口径 |
| P2（测试数据） | 用户管理列表测试姓名超过 32 字符 | 缩短测试生成姓名 |
| P2（工作流历史） | 重复身份审批状态 pending vs approved | 工作流既有逻辑，与 AI 无关，单独确认业务预期 |

以上均不在 `app/modules/ai/`、`app/modules/perf/ai_tools/` 与 AI 前端改动范围内；本轮未修改这些模块。

### 12.3 BLOCKED / 未验证

| # | 事项 | 原因 | 下一步 |
| --- | --- | --- | --- |
| 1 | 开发库/生产库 `ai_memory` 迁移 | 未获写库授权；隔离库创建被环境权限拦截 | 用户授权后执行 upgrade/downgrade 演练 |
| 2 | `module_ai:memory:*` 角色授权 | 需管理员在角色管理配置 | 按最小权限授予试点角色 |
| 3 | 真实 PG Worker 端到端 | 同上，无法创建隔离库 | 授权隔离库后跑创建→排队→执行→重启→恢复 |
| 4 | Playwright | `super.json` 登录态过期，3 用例落到登录页 | 重新采集 `pnpm test:e2e:auth` 后重跑 |
| 5 | 真实 PG 并发/连接池压测 | 未获压测授权 | 预发环境 5/10/20 并发 |
| 6 | 真实业务评估集 | 真实评价数据不足 | 业务提供脱敏样本后扩展 Eval |
| 7 | 组织记忆来源解析器 | 只登记 contract/metric/index | 其他对象类型由业务模块登记 |
| 8 | `stale` 记忆原地复活 | 无接口 | 重新登记或纠正后写入新 `source_version` |

## 13. 结论

- **代码与主要自动化测试通过**：AI 专项 385/40、前端 119、类型检查、构建、Eval 13/13、真实模型主路径。
- **具备进入发布流程的条件**：核心链路、安全边界、证据与降级机制完整。
- **不能标记 READY**：迁移/授权/真实 PG Worker/Playwright/真实评估集仍未完成。
- **最终结论：CONDITIONAL_READY**，完成 §12.3 的 1–5 项并复跑预发验收后可升级为 READY。
