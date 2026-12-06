# P4.1 绩效业务工具层（只读）

> 基线：PerfFast `7a29340`（P3 + 迁移线性化）。
> 范围：仅业务工具层；未开发专业 Agent，未修改审批流程，未重复实现 P1–P3 能力。

## 1. 分层与约束

```text
agent/runner (P2) → Tool Gateway (P1) → perf_query_*（本轮）
                                      → 现有业务 Service（权限/数据范围）
                                      → EvidenceBook（facts + provenance）
```

- 工具统一放在 `backend/app/modules/perf/ai_tools/`，应用启动时 `register_perf_tools()` 注册。
- **禁止直接 SQL**：工具只打开数据库会话并调用现有 Service；Service 内部继续执行权限、
  数据范围、字段权限与业务状态校验。
- 身份：`tool_auth()` 从 `RunContext.principal + resolved_scope.identity` 还原 `AuthSchema`，
  权限以任务执行时重新加载的结果为准；管理员切到业务身份后同样按该身份收敛。
- 全部 `side_effect="read"`；不暴露提交、审批、签署、编辑、删除等写操作。

## 2. 工具清单

| 工具 | 复用 Service | 权限 | 缺省范围 | 证据事实 |
| --- | --- | --- | --- | --- |
| `perf_query_periods` | `PeriodService.page` | `module_perf:period:query` | — | 考核周期数量 |
| `perf_query_org` | `DeptService.tree` | `module_perf:dept:query` | 身份数据范围 | 组织部门数量 |
| `perf_query_users` | `PerfUserService.page` | `module_perf:user:query` | 页面/身份部门 | 组织用户数量 |
| `perf_query_indexes` | `IndexLibraryService.page` | `module_perf:index:query` | 页面部门 | 指标数量 |
| `perf_index_detail` | `IndexLibraryService.detail` | `module_perf:index:query` | — | 版本、历史使用次数 |
| `perf_query_contracts` | `ContractService.page` | `module_perf:contract:query` | 页面/身份周期与部门 | 经营合约数量 |
| `perf_contract_detail` | `ContractService.detail` | `module_perf:contract:query` | — | 合约目标条数 |
| `perf_query_strategy` | `StrategyService.tree` | `module_perf:strategy:query` | 年度/季度 | 战略主题数量 |
| `perf_query_reviews` | `ReviewService.list_self_eval` | `module_perf:review:query` | 页面/身份周期与部门 | 自评指标数量 |
| `perf_query_summary` | `SummaryService.page` | `module_perf:review:query` | 页面周期 | 综合得分、绩效最终得分 |
| `perf_query_inbox` | `InboxService.page` | `module_perf:inbox:query` | 页面周期/部门 | 待办/已办任务数量 |

知识库查询复用 P2 已注册的 `search_knowledge`（`module_ai:rag:query`）。

## 3. 输入/输出与证据声明

- 每个工具使用独立 Pydantic 输入 Schema（`schemas.py`），作为 LangChain `args_schema`；
- `ToolSpec.output_schema=PerfToolResult` 声明统一输出契约；
- `ToolSpec.evidence_domains={"perf"}` 声明证据来源域；
- 详情类工具用 `ToolSpec.entity_keys` 声明实体参数（`index_id` / `contract_id`），
  计划校验不得超出意图已确认对象；
- 返回统一为：

```json
{
  "status": "ok",
  "scope": {"dept_id": 7, "period_id": 3, "period_code": "2026H2", "identity": {}},
  "data": {"items": [], "total": 1},
  "facts": [{"metric": "经营合约数量", "subject": "当前范围", "value": "1", "unit": "份", "required_domains": ["perf"]}],
  "provenance": [{"domain": "perf", "source_system": "perf_fast", "source_table": "biz_contract", "snapshot_at": "..."}],
  "warnings": []
}
```

- 事实只在 Service 返回值上确定性计算，不接受模型自由文本；
- 来源批次取周期编码（无周期时 `live`），证据册按 `required_domains` 复核来源完整性；
- 业务错误映射为 `status=error` + `error_type`：权限不足 → `permission_denied`，其余 → `invalid_result`。

## 4. 范围感知

- 显式参数优先；
- 缺省部门/周期从 `RunContext.resolved_scope.page_context.filters` 读取，其次用当前业务身份的部门；
- 工具只把范围传给 Service，最终是否可见仍由 Service 的权限与数据范围决定。

## 5. 测试

```text
tests/test_perf_ai_tools.py                         10 passed
tests/test_ai_harness.py                           26 passed
tests/test_ai_harness_planned.py                   25 passed
tests/test_ai_agent_runtime.py                      9 passed
合计                                                70 passed in 33.96s
```

覆盖：

- 注册契约：全部只读、权限非空、输出 Schema、证据域；
- 页面/身份范围注入与 Service 调用参数；
- 汇总得分生成事实并经 `EvidenceBook` 核验为 `verified`；
- 无权限时网关拒绝、业务 403 映射为 `permission_denied`；
- 真实 SQLite 种子库调用 `DeptService`（不直接查表）；
- 静态检查：工具文件不含 `select(` / `db.execute(` / `text(`。

## 6. 真实链路验收

真实模型：DashScope OpenAI 兼容接口 `glm-5.3`（`.env.dev` 已配置有效密钥，
`AI_HARNESS_ENABLE=True`、`VECTOR_STORE_ENABLE=True`）。

```text
问题：当前组织一共有多少个部门？
事件：intent → plan → step → tool → step → tool → step → evidence
      → step → step → content ×11 → done
工具：perf_query_org
证据：组织部门数量 = 38，verification_status = verified
模型：glm-5.3；耗时 16.3s；tokens 4784
回答：当前组织一共有 38 个部门（附证据编号与来源批次）
```

- 规划器给 `perf_query_org` 多写了 schema 不存在的 `entity` 参数，LangChain 校验时已丢弃；
  网关比对步骤绑定时同步只看工具 schema 字段，避免误判为参数篡改（已补回归测试）。
- 角色隔离（stub 链路）：operations / emt / super 看到经营合约 1 份，head 看到 0 份。
- 身份隔离（真实 API）：切换业务身份后继续原会话返回 409；跨用户读取会话返回 404。

## 7. 未纳入 P4.1

- 专业 Agent（P4.2+）：当前由通用 Harness 按意图/计划调用工具；
- 任何写操作与审批动作；
- 分页游标、导出、全文检索；工具单次最多返回 20 条；
- 真实大模型验收：需替换 `backend/env/.env.dev` 的 `OPENAI_API_KEY` 后重跑：
  `AI_HARNESS_ENABLE=True`，或使用 P3 页面直接提问。
