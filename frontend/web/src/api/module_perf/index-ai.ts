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
};

export default IndexAIAPI;
