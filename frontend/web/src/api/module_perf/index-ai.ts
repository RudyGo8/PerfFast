import { request } from "@utils";

const API_PATH = "/perf/index/ai";

export interface IndexAiDraftFields {
  name: string;
  index_type: string;
  category: string;
  attribute: string | null;
  definition: string;
  target_ref: string;
  measure_dimension: string;
  source_dept_id: number | null;
}

export interface IndexAiEvidence {
  evidence_ids?: string[];
  verification_status?: string;
  metric?: string;
  subject?: string;
  value?: string;
  unit?: string;
  issues?: string[];
}

export interface IndexAiDraftResult {
  draft: IndexAiDraftFields;
  basis_id: number | null;
  basis_name: string;
  reason: string;
  warnings: string[];
  model: string;
  facts: Record<string, unknown>[];
  evidence: IndexAiEvidence[];
  generated_at: string;
}

export interface IndexAiDraftRequest {
  description: string;
  dept_id?: number;
  period_id?: number;
}

export interface IndexAiSimilarItem {
  id: number;
  uuid?: string | null;
  name: string;
  code?: string | null;
  index_type: string;
  category?: string;
  definition?: string | null;
  status: 0 | 1;
  version: number;
  similarity: number | null;
  match_type: "exact" | "semantic" | "keyword";
  level: "high" | "medium" | "low" | "keyword";
  difference: string;
  suggestion: string;
}

export interface IndexAiDuplicateExactItem {
  id: number;
  uuid?: string | null;
  name: string;
  code?: string | null;
  index_type: string;
  definition?: string | null;
  status: 0 | 1;
  version: number;
}

export interface IndexAiDuplicateResult {
  name: string;
  exact: IndexAiDuplicateExactItem[];
  similar: IndexAiSimilarItem[];
  has_risk: boolean;
  source: "vector" | "keyword" | "exact";
  warnings: string[];
  model: string;
  facts: Record<string, unknown>[];
  evidence: IndexAiEvidence[];
  elapsed_ms: number;
  generated_at: string;
}

// ── P6.3 健康度与治理建议（规则计算，无模型调用） ──

export type IndexHealthRuleStatus = "pass" | "warn" | "fail" | "unassessed";

export interface IndexHealthRule {
  code: string;
  label: string;
  status: IndexHealthRuleStatus;
  detail: string;
  basis: string;
  suggestion: string;
}

export interface IndexHealthDimension {
  code: string;
  label: string;
  weight: number;
  status: IndexHealthRuleStatus;
  score: number | null;
  rules: IndexHealthRule[];
}

export interface IndexHealthSuggestion {
  action:
    | "keep"
    | "complete_definition"
    | "optimize_formula"
    | "check_duplicate"
    | "merge"
    | "change"
    | "deprecate"
    | "review";
  label: string;
  reason: string;
  safe: boolean;
  blocked_by: string[];
}

export interface IndexHealthRelations {
  usage_count: number;
  contract_refs: number;
  strategy_refs: number;
  demand_refs: number;
  version_count: number;
  in_flight: number;
  duplicate_names: number;
}

export interface IndexHealthResult {
  index_id: number;
  code?: string | null;
  name: string;
  index_type: string;
  category: string;
  status: number;
  version: number;
  score: number | null;
  grade: string;
  rule_version: string;
  dimensions: IndexHealthDimension[];
  unassessed: string[];
  relations: IndexHealthRelations;
  suggestions: IndexHealthSuggestion[];
  facts: Record<string, unknown>[];
  warnings: string[];
  elapsed_ms: number;
  generated_at: string;
}

export interface IndexHealthBatchResult {
  status: "completed" | "queued" | "running" | "failed" | "cancelled";
  task_id: string | null;
  total: number;
  items: IndexHealthResult[];
  failed: { index_id: number; error: string }[];
  summary: Record<string, unknown>;
  truncated: boolean;
  rule_version: string;
  elapsed_ms: number;
}

export interface IndexHealthBatchQuery {
  index_ids?: number[];
  dept_id?: number;
  category?: string;
  index_type?: string;
  status?: number;
  keyword?: string;
  limit?: number;
}

const IndexAIAPI = {
  /** 自然语言生成新增指标草稿；只返回内存结果，不落库、不提交审批。 */
  generateDraft(data: IndexAiDraftRequest) {
    return request<ApiResponse<IndexAiDraftResult>>({
      url: `${API_PATH}/draft`,
      method: "post",
      data,
      // 生成可能包含向量召回与模型推理，避免默认 15s 超时中断。
      timeout: 120_000,
    });
  },

  /** 名称 + 定义 + 公式语义查重；相似度来自真实 pgvector 检索。 */
  checkDuplicates(data: {
    name: string;
    definition?: string;
    target_ref?: string;
    dept_id?: number;
  }) {
    return request<ApiResponse<IndexAiDuplicateResult>>({
      url: `${API_PATH}/duplicates`,
      method: "post",
      data,
      timeout: 120_000,
    });
  },

  /** 指标详情「相似指标」：按指标 ID 计算并排除自身。 */
  checkSimilar(indexId: number, limit = 5) {
    return request<ApiResponse<IndexAiDuplicateResult>>({
      url: `${API_PATH}/similar`,
      method: "post",
      data: { index_id: indexId, limit },
      timeout: 120_000,
    });
  },

  /** 健康度诊断：固定规则，无模型调用。 */
  checkHealth(indexIds: number[]) {
    return request<ApiResponse<IndexHealthResult[]>>({
      url: `${API_PATH}/health`,
      method: "post",
      data: { index_ids: indexIds },
      timeout: 60_000,
    });
  },

  /** 批量诊断：小批量同步返回，大批量返回 task_id 走持久任务队列。 */
  batchHealth(data: IndexHealthBatchQuery) {
    return request<ApiResponse<IndexHealthBatchResult>>({
      url: `${API_PATH}/health/batch`,
      method: "post",
      data,
      timeout: 120_000,
    });
  },

  getHealthBatch(taskId: string) {
    return request<ApiResponse<IndexHealthBatchResult>>({
      url: `${API_PATH}/health/batch/${taskId}`,
      method: "get",
    });
  },

  cancelHealthBatch(taskId: string) {
    return request<ApiResponse<IndexHealthBatchResult>>({
      url: `${API_PATH}/health/batch/${taskId}/cancel`,
      method: "post",
    });
  },

  retryHealthBatch(taskId: string) {
    return request<ApiResponse<IndexHealthBatchResult>>({
      url: `${API_PATH}/health/batch/${taskId}/retry`,
      method: "post",
    });
  },
};

export default IndexAIAPI;
