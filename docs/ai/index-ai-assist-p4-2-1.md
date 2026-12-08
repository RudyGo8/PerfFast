# P4.2.1 新增指标弹窗「AI 辅助填写」

> 范围：仅在现有「新增指标」弹窗内增加可折叠 AI 区域；不改双列表单、字段、权限和审批流程。
> 不新增菜单，不开发页面级 AI 入口，不自动提交审批。
>
> **P6.2 更新（2026-12-08）**：生成结果不再整稿回填，改为「字段建议 + 逐项采纳」；
> 覆盖确认框已移除，详见 `p6-metric-library-governance.md` §4。本文保留 P4.2.1 原始交付记录。

## 1. 交互

- 位置：身份提示栏下方、`FaForm` 表单上方；默认收起，点击标题展开。
- 输入自然语言业务描述（示例：`我想衡量研发部门的项目交付效率`）。
- 点击「智能生成」：
  1. 后端按当前部门/周期召回指标库、战略与历史合约上下文；
  2. 一次 LLM 生成名称、类型、分类、属性、定义与公式、衡量维度；
  3. 结果作为字段建议展示（当前值 / 建议值），用户逐项采纳后才写入表单，不落库、不提交。
- **申请责任部门**始终由系统按当前身份解析，AI 返回中不包含该字段；回填后仍保持系统值。
- 覆盖保护（P6.2 起）：生成只出建议，不直接改表单；用户已填且与建议不同的字段标记
  「已手动编辑，保留」，「全部采纳」会跳过；单字段可采纳或撤销，生成失败不影响原表单。
- 结果区展示召回依据（指标库候选 + 原因）和模型标识；模型不可用时使用指标库候选降级，
  并明确提示人工核对。
- 推荐应用组织已选择时，用其首个部门作为推荐上下文；未选择时用当前身份部门。

## 2. 后端契约

`POST /api/v1/perf/index/ai/draft`

```json
{
  "description": "我想衡量研发部门的项目交付效率",
  "dept_id": 22,
  "period_id": 3
}
```

返回：

```json
{
  "draft": {
    "name": "研发项目按时交付率",
    "index_type": "业务指标",
    "category": "通用业务",
    "attribute": "权重指标",
    "definition": "衡量研发部门项目交付效率……计算公式：……",
    "target_ref": "",
    "measure_dimension": "时间维度：按季度；对象维度：研发部门项目",
    "source_dept_id": 22
  },
  "basis_id": 5,
  "basis_name": "AI建设与成果",
  "reason": "命中关键词：交付、研发；……",
  "warnings": [],
  "model": "glm-5.3",
  "evidence": [{"metric": "指标推荐匹配度", "verification_status": "verified"}]
}
```

实现复用：

- `IndexLibraryService.page`：指标库候选与历史使用频次；
- `StrategyService.tree`：部门承接的战略/策略名称；
- `ContractService.target_sheet`：历史合约指标与战略承接；
- `IndexSemanticCatalog`：RAG `ai_vector_chunk`（tenant=`perf_index`）稠密检索；
- `budgeted_call` + `load_chat_model`：结构化生成；
- `EvidenceBook`：推荐匹配度事实与来源核验；
- 返回前不写任何业务表。

另外保留只读 `POST /index/ai/recommend`、`POST /index/ai/check` 作为后续 P4.2 页面级能力，
本轮前端不使用；`IndexLibraryService.semantic_duplicates` 已从空实现改为向量查重。

## 3. 文件

| 文件 | 变更 |
| --- | --- |
| `frontend/web/src/api/module_perf/index-ai.ts` | 草稿生成 API（120s 超时） |
| `frontend/web/src/views/module_perf/index/components/index-change-dialog.vue` | 折叠面板、生成、字段建议采纳、查重、样式 |
| `backend/app/modules/perf/index_ai/schema.py` | 草稿/推荐/质量/查重契约 |
| `backend/app/modules/perf/index_ai/service.py` | 上下文召回、LLM 生成、规则、EvidenceBook |
| `backend/app/modules/perf/index_ai/semantic.py` | pgvector 指标目录与语义查重 |
| `backend/app/modules/perf/index_ai/controller.py` | `/perf/index/ai/draft` 等只读接口 |
| `backend/app/modules/perf/index/schema.py` | 查重结果增加 `similarity/match_type` |
| `backend/app/modules/perf/index/library_service.py` | 接入语义查重 |
| `backend/app/api/v1/routers.py` | 注册指标 AI 路由 |
| `backend/tests/test_perf_index_ai.py` | 规则、打分、证据、草稿降级测试 |
| `frontend/web/playwright/index-ai-assist.spec.ts` | 折叠、字段建议、采纳/撤销、责任部门 |

## 4. 验收

```text
后端增量：uv run pytest tests/test_perf_index_ai.py -q
  7 passed

前端类型：pnpm ts:check
  vue-tsc --noEmit --skipLibCheck 通过
前端 lint：eslint（变更文件）通过
浏览器：pnpm exec playwright test playwright/index-ai-assist.spec.ts --project=operations
  2 passed

真实模型（glm-5.3，dev 环境）：
  描述「我想衡量研发部门的项目交付效率，要求按季度统计按时交付的项目占比」
  → 15.0s 返回草稿；名称/类型/分类/属性/定义/衡量维度均由模型生成
  → evidence：指标推荐匹配度 verified
```

截图（`docs/ai/screenshots/p4-2-1/`）：

| 文件 | 内容 |
| --- | --- |
| `00-dialog-collapsed.png` | 默认收起 |
| `01-ai-assist-expanded.png` | 展开输入 |
| `02-ai-assist-generated.png` | 全部采纳后写入表单，责任部门保持系统解析 |
| `03-field-suggestions.png` | 字段建议与「已手动编辑，保留」 |
| `04-adopt-undo.png` | 单字段采纳与撤销 |

## 5. 未纳入

- 页面级 AI 推荐/质量检查入口（本轮明确不做）；
- 自动采纳、自动提交审批；
- 修改申请责任部门解析规则、字段必填规则或审批流程。
