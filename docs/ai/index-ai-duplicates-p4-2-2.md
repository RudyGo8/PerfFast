# P4.2.2 AI 指标语义查重

> 范围：在 P4.2.1 的「新增指标」弹窗内增加 AI 查重与相似指标列表；不新增菜单/页面，
> 不提前实施 P4.2.3 质量检查。保留原双列表单、字段、权限和审批机制。
>
> **P6.1 更新（2026-12-08）**：字段变化后 600ms 防抖自动查重；提交前若结果缺失或与当前
> 表单不一致会强制补查；详情抽屉新增按需「相似指标」。详见 `p6-metric-library-governance.md` §3。

## 1. UI

- 「AI 辅助填写」默认收起；展开后「智能生成」右侧增加「AI 查重」。
- 输入框 500 字上限并显示字数；提示语说明查重使用真实指标库与向量检索。
- 有生成或查重结果后显示「生成结果 / 相似指标」两个 Tab：
  - 生成结果：指标库召回依据、模型标识、降级提示；
  - 相似指标：紧凑列表，展示名称、编号、真实相似度、定义、口径差异与建议。
- 相似项操作：
  - 查看原指标：复用现有指标详情抽屉；
  - 发起变更申请：关闭新增弹窗，进入现有「修改指标」申请；
  - 风险确认：存在同名或高度相似时显示「确认继续新增」。
- 采纳字段建议后自动查重（600ms 防抖）；也可手动点击「AI 查重」。
- 名称、定义、公式或指标类型修改后，旧查重结果立即失效；防抖后自动重新查重。
- 提交前若没有与当前表单一致的查重结果，先补查再继续；补查失败则阻止提交。
- 提交前若存在风险且未确认，弹出「指标查重提醒」；确认后仍会执行原有精确查重治理。

## 2. 后端

`POST /api/v1/perf/index/ai/duplicates`

```json
{
  "name": "研发项目按时交付率",
  "definition": "统计研发部门在计划时间内完成交付的项目占比",
  "target_ref": "季度≥90%",
  "dept_id": 22
}
```

返回：

```json
{
  "exact": [{"id": 5, "name": "AI建设与成果", "code": "B002", "match_type": "exact"}],
  "similar": [
    {
      "id": 5,
      "name": "AI建设与成果",
      "code": "B002",
      "similarity": 1.0,
      "match_type": "exact",
      "level": "high",
      "difference": "名称完全一致；请优先复用已有指标，或发起变更申请。",
      "suggestion": "复用或变更已有指标，避免重复新增。"
    },
    {
      "id": 18,
      "name": "准时交付率（OTD）",
      "code": "B018",
      "similarity": 0.5609,
      "match_type": "semantic",
      "level": "medium",
      "difference": "对象为订单，不是研发项目；统计口径不同。",
      "suggestion": "若确为研发项目交付，请保留独立指标并说明差异。"
    }
  ],
  "has_risk": true,
  "source": "vector",
  "elapsed_ms": 9620,
  "evidence": [{"metric": "指标语义相似度", "subject": "准时交付率（OTD）", "value": "0.5609", "verification_status": "verified"}]
}
```

实现：

- **精确查重**：复用 `IndexLibraryService.exact_duplicates`（归一化名称 + 在途申请）；
- **混合检索**：查询文本 = 名称 + 定义 + 公式；复用 RAG pgvector，指标目录按每个指标独立文档写入
  `ai_vector_chunk`（tenant=`perf_index`），相似度来自 `VectorStore.dense_search` 的余弦分数；
- **口径差异**：只对 high/medium 候选调用一次 `budgeted_call` + `DuplicateReview`；
  模型失败时使用规则差异，不伪造相似度；
- **降级**：向量不可用时返回 `source=keyword`、`similarity=null`、`match_type=keyword`，
  相似项来自现有 `IndexLibraryService.page` 关键词查询；
- **证据**：同名数量、每个语义相似度写入 `EvidenceBook`（`index_duplicates`），返回 verified/证据 ID；
- **权限**：接口沿用 `module_perf:index:query` 或 `module_perf:index:add`；
  所有指标读取仍走现有 Service；不写业务表、不提交审批；
- **既有治理**：原 `/perf/index/duplicate`、精确查重面板、新增/变更审批流程不变。

## 3. 文件

| 文件 | 变更 |
| --- | --- |
| `backend/app/modules/perf/index_ai/schema.py` | 查重请求/结果/LLM 差异契约 |
| `backend/app/modules/perf/index_ai/service.py` | 精确+向量+关键词混合查重、差异分析、证据 |
| `backend/app/modules/perf/index_ai/semantic.py` | 逐指标向量文档与真实余弦相似度 |
| `backend/app/modules/perf/index_ai/controller.py` | `POST /index/ai/duplicates` |
| `backend/app/modules/perf/index/library_service.py` | 公开精确查重入口，语义查重接入 pgvector |
| `frontend/web/src/api/module_perf/index-ai.ts` | 查重 API 与类型 |
| `frontend/web/src/views/module_perf/index/components/index-change-dialog.vue` | 双 Tab、相似列表、失效、风险确认 |
| `frontend/web/src/views/module_perf/index/management/index.vue` | 查看原指标事件接线 |
| `frontend/web/playwright/index-ai-duplicates.spec.ts` | 查重 UI 验收 |
| `backend/tests/test_perf_index_ai.py` | 查重服务增量测试 |

## 4. 验收

```text
后端：pytest tests/test_perf_index_ai.py -q        9 passed
前端：pnpm ts:check                               通过
      eslint（变更文件）                          通过
Playwright：
  index-ai-duplicates.spec.ts                     5 passed
  index-ai-assist.spec.ts（P4.2.1 回归）           2 passed

真实环境（dev PostgreSQL + pgvector + glm-5.3）：
  首次查重（含指标目录向量重建）：12.6s；后续：9.6s
  样例：名称「AI建设与成果」+ 定义「通过验收的成果数量」
  → exact 命中 B002，similarity=1.0
  → 语义候选 56%/53% 等，真实余弦分数
  → LLM 输出口径差异与建议
  → 证据：同名数量 1、语义相似度逐项 verified
```

截图（`docs/ai/screenshots/p4-2-2/`）：

| 文件 | 内容 |
| --- | --- |
| `01-duplicate-result.png` | 主动查重、相似度、口径差异与继续新增 |
| `02-continue-confirmed.png` | 已确认继续新增 |
| `03-original-index.png` | 查看原指标详情抽屉 |
| `04-change-application.png` | 从相似项发起变更申请 |
| `05-degraded-dark.png` | 向量降级为关键词 + 深色主题 |
| `06-submit-risk-confirm.png` | 提交前风险确认 |
| `07-auto-duplicate.png` | 采纳字段建议后自动查重 |
| `08-real-vector-check.png` | 真实指标库/向量/模型查重结果 |

## 5. 未纳入

- P4.2.3 指标质量检查；
- 自动新增、自动变更、自动提交审批；
- 新菜单、独立页面或新的设计体系。
