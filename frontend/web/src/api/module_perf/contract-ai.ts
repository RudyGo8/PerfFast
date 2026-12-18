import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf/contract/ai";

/** 审查/简报规则状态；unassessed 表示未取得数据，不按通过处理 */
export type ContractAiRuleStatus = "pass" | "warn" | "fail" | "unassessed";
export type ContractAiTaskStatus = "completed" | "queued" | "running" | "failed" | "cancelled";

export interface ContractAiScope {
  contract_id: number | null;
  dept_id: number | null;
  dept_name: string;
  period_id: number | null;
  period_code: string;
  approval_status: string;
  editable: boolean;
  can_submit: boolean;
}

/** 编制页当前草稿行（未保存也可分析） */
export interface ContractAiTarget {
  seq?: number;
  source?: string;
  strategy_name?: string | null;
  index_name?: string | null;
  index_type?: string | null;
  attribute?: string | null;
  measure_dimension?: string | null;
  annual_target?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  strategy_level2_id?: string | null;
  index_library_id?: string | null;
  index_library_uuid?: string | null;
  index_snapshot?: Record<string, unknown>;
}

export interface ContractAiTargetOut extends ContractAiTarget {
  historical_usage: number;
  historical_weights: string[];
  historical_targets: string[];
  present_in_draft: boolean;
}

export interface ContractAiDraftQuery {
  contract_id?: number;
  dept_id?: number;
  period_id?: number;
  keyword?: string;
  limit?: number;
  targets?: ContractAiTarget[];
}

export interface ContractAiContext {
  scope: ContractAiScope;
  identity: Record<string, unknown>;
  dept_profile: Record<string, unknown>;
  strategies: {
    id: number;
    strategy_name: string;
    index_name: string;
    measure_dimension?: string | null;
    annual_target?: string | null;
  }[];
  current_targets: ContractAiTargetOut[];
  history: Record<string, unknown>[];
  warnings: string[];
}

/** 推荐依据来源：关键词 / 部门 / 历史合约 / 战略 / 语义 / 档案 / 记忆 / 制度 / 缺口 */
export type ContractAiBasisSource =
  | "keyword"
  | "dept"
  | "history"
  | "strategy"
  | "semantic"
  | "profile"
  | "memory"
  | "knowledge"
  | "gap";

/** 单条推荐依据：来源类型 + 说明 + 可回溯引用 */
export interface ContractAiBasis {
  source: ContractAiBasisSource;
  detail: string;
  ref: string;
}

export interface ContractAiRecommendItem {
  attribute?: string;
  source_dept_name?: string;
  index_id: number;
  code?: string | null;
  name: string;
  index_type: string;
  category: string;
  definition?: string | null;
  measure_dimension?: string | null;
  score: number;
  reason: string;
  matched_on: string[];
  historical_usage: number;
  historical_weights: string[];
  historical_targets: string[];
  strategy_refs: string[];
  present_in_draft: boolean;
  source: string;
  basis: ContractAiBasis[];
  risks: string[];
}

export interface ContractAiSummary {
  status?: string;
  pass?: number;
  warn?: number;
  fail?: number;
  unassessed?: number;
  blocking?: number;
  total?: number;
}

export interface ContractAiRecommendStats {
  target_count?: number;
  weight_total?: string;
  remaining_weight?: string;
  strategy_count?: number;
  strategy_available?: number;
  history_contracts?: number;
  recommendation_count?: number;
  dept_profile?: number;
  rerank?: "ai" | "rule";
}

export interface ContractAiAnalyzeStats {
  target_count?: number;
  weight_total?: string;
  team_weight_total?: string;
  type_distribution?: Record<string, number>;
  attribute_distribution?: Record<string, number>;
  strategy_count?: number;
  blocking?: number;
  summary?: ContractAiSummary;
}

export interface ContractAiRecommend {
  scope: ContractAiScope;
  keyword: string;
  items: ContractAiRecommendItem[];
  missing_dimensions: { category: string; count: number }[];
  duplicate_names: string[];
  stats: ContractAiRecommendStats;
  facts: Record<string, unknown>[];
  warnings: string[];
  model: string;
  generated_at: string;
  elapsed_ms: number;
}

/** 自主新增非库指标：AI 智能填充返回的字段建议 */
export interface ContractAiDraftFillFields {
  index_type: string;
  index_name: string;
  measure_dimension: string;
  attribute: string;
  annual_target: string;
  data_source_dept: string;
  category: string;
}

export interface ContractAiDraftFill {
  draft: ContractAiDraftFillFields;
  basis_name: string;
  reason: string;
  warnings: string[];
  model: string;
}

export interface ContractAiDraftFillQuery {
  description: string;
  dept_id?: number;
  period_id?: number;
  contract_id?: number;
  targets?: ContractAiTarget[];
  allowed_types?: string[];
}

export interface ContractAiCheck {
  code: string;
  label: string;
  status: ContractAiRuleStatus;
  detail: string;
  basis: string;
  suggestion: string;
  location: string;
  blocking?: boolean;
}

export interface ContractAiAnalyze {
  scope: ContractAiScope;
  checks: ContractAiCheck[];
  stats: ContractAiAnalyzeStats;
  history_comparison: Record<string, unknown>[];
  warnings: string[];
  generated_at: string;
  elapsed_ms: number;
}

export interface ContractAiRule {
  code: string;
  name: string;
  version: string;
  scenario: string;
  object: string;
  status: ContractAiRuleStatus;
  blocking: boolean;
  facts: string[];
  location: string;
  suggestion: string;
}

export interface ContractAiSemanticIssue {
  code: string;
  category: string;
  object: string;
  status: ContractAiRuleStatus;
  detail: string;
  suggestion: string;
  source: "llm";
}

export interface ContractAiReview {
  contract_id: number;
  version_no: number;
  content_hash: string;
  rule_version: string;
  status: "pass" | "warn" | "fail";
  summary: {
    status?: string;
    pass?: number;
    warn?: number;
    fail?: number;
    blocking?: number;
    total?: number;
  };
  rules: ContractAiRule[];
  semantic: ContractAiSemanticIssue[];
  cached: boolean;
  stale: boolean;
  facts: Record<string, unknown>[];
  warnings: string[];
  model: string;
  generated_at: string;
  elapsed_ms: number;
}

export interface ContractAiReviewMode {
  role: "emt" | "ops" | "general";
  label: string;
  capabilities: string[];
  identity_kind: string;
  identity_role: string;
  node: string;
  node_label: string;
  at_node: boolean;
  reason: string;
}

export interface ContractAiPeerOrg {
  dept_id: number;
  dept_name: string;
  target_count: number;
  approval_status: string;
}

/** 同类组织对标：描述性统计，flags 为启发式提示，不阻断审批 */
export interface ContractAiPeerBenchmark {
  available: boolean;
  reason: string;
  period_code: string;
  dept_type: string;
  scope: string;
  orgs: ContractAiPeerOrg[];
  counts: Record<string, number>;
  types: { key: string; current: number; median: number; average: number }[];
  attributes: { key: string; current: number; median: number; average: number }[];
  weights: Record<string, number>;
  targets: {
    index_name: string;
    current: string;
    peers: { dept_name: string; target: string }[];
    distinct: number;
    differs: boolean;
  }[];
  peers_only: string[];
  duplicates: Record<string, number>;
  abnormal: Record<string, number>;
  history: Record<string, string | number | boolean>;
  flags: string[];
  warnings: string[];
}

export interface ContractAiOpinionItem {
  contract_id: number;
  period_code: string;
  round: number;
  action: string;
  operator_name: string;
  operated_time: string;
  comment: string;
  handling: { resubmitted?: boolean; adjusted?: boolean; final_status?: string };
}

export interface ContractAiOpinionSummary {
  available: boolean;
  reason: string;
  total: number;
  approve: number;
  reject: number;
  categories: { key: string; count: number }[];
  items: ContractAiOpinionItem[];
  warnings: string[];
}

export interface ContractAiBrief {
  contract_id: number;
  status: ContractAiTaskStatus;
  task_id: string | null;
  version_no: number;
  content_hash: string;
  rule_version: string;
  mode: ContractAiReviewMode;
  basic_info: Record<string, string | number>;
  structure: {
    count?: number;
    by_type?: { key: string; count: number }[];
    by_source?: { key: string; count: number }[];
    by_attribute?: { key: string; count: number }[];
    type_weight?: { key: string; weight: string }[];
  };
  weights: {
    total?: string;
    team_total?: string;
    detail_total?: string;
    max?: string;
    min?: string;
    zero_count?: number;
    top?: { index_name: string; weight: string; index_type: string }[];
  };
  strategy: {
    available?: number;
    linked?: number;
    coverage?: number;
    missing?: string[];
    names?: string[];
  };
  version_diff: Record<string, unknown>;
  history_compare: {
    available?: boolean;
    period_code?: string;
    added?: string[];
    removed?: string[];
    changed?: {
      index_name: string;
      weight: { from: string; to: string };
      target: { from: string; to: string };
    }[];
    reason?: string;
  };
  review: {
    status?: string;
    summary?: Record<string, number | string>;
    rule_version?: string;
    blocking?: string[];
    warnings?: string[];
  };
  risks: ContractAiCheck[];
  key_checks: string[];
  semantic_summary: string;
  peer: ContractAiPeerBenchmark | null;
  opinions: ContractAiOpinionSummary | null;
  opinion_draft: string;
  facts: Record<string, unknown>[];
  cached: boolean;
  stale: boolean;
  model: string;
  warnings: string[];
  error: string;
  generated_at: string;
  elapsed_ms: number;
}

export interface ContractAiDocumentSection {
  title: string;
  level: number;
  text: string;
  location: string;
}

export interface ContractAiDocumentTable {
  name: string;
  location: string;
  rows: string[][];
}

export interface ContractAiExtractedItem {
  attribute?: string;
  index_name: string;
  definition: string;
  formula: string;
  annual_target: string;
  weight: string;
  index_type: string;
  measure_dimension: string;
  dept_name: string;
  period_code: string;
  source_text: string;
  location: string;
  kind: "extracted" | "converted" | "inferred" | "unrecognized";
  confidence: number;
}

export interface ContractAiDocument {
  task_id: string | null;
  status: ContractAiTaskStatus;
  file_name: string;
  file_type: string;
  file_hash: string;
  file_size: number;
  parser: string;
  sections: ContractAiDocumentSection[];
  tables: ContractAiDocumentTable[];
  text_preview: string;
  items: ContractAiExtractedItem[];
  warnings: string[];
  error: string;
  elapsed_ms: number;
}

export const PerfContractAiAPI = {
  translate(body: {
    contract_id: number;
    field: "rejection" | "measure_dimension";
    target_uuid?: string;
  }) {
    return request<ApiResponse<{ source: string; translation: string }>>({
      url: `${API_PATH}/translate`,
      method: "post",
      data: body,
      showErrorMessage: false,
    } as ExtendedRequestConfig);
  },
  getContext(body: ContractAiDraftQuery) {
    return request<ApiResponse<ContractAiContext>>({
      url: `${API_PATH}/context`,
      method: "post",
      data: body,
    });
  },

  recommend(body: ContractAiDraftQuery) {
    return request<ApiResponse<ContractAiRecommend>>({
      url: `${API_PATH}/recommend`,
      method: "post",
      data: body,
    });
  },

  /** 自主新增指标弹窗：单次模型调用生成结构化字段，只回填草稿不保存 */
  fillDraft(body: ContractAiDraftFillQuery) {
    return request<ApiResponse<ContractAiDraftFill>>({
      url: `${API_PATH}/draft`,
      method: "post",
      data: body,
      timeout: 120_000,
    });
  },

  analyze(body: ContractAiDraftQuery) {
    return request<ApiResponse<ContractAiAnalyze>>({
      url: `${API_PATH}/analyze`,
      method: "post",
      data: body,
    });
  },

  review(body: { contract_id: number; semantic?: boolean; refresh?: boolean }) {
    return request<ApiResponse<ContractAiReview>>({
      url: `${API_PATH}/review`,
      method: "post",
      data: body,
    });
  },

  brief(body: { contract_id: number; semantic?: boolean; refresh?: boolean; async?: boolean }) {
    return request<ApiResponse<ContractAiBrief>>({
      url: `${API_PATH}/brief`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  briefTask(taskId: string) {
    return request<ApiResponse<ContractAiBrief>>({
      url: `${API_PATH}/brief/tasks/${taskId}`,
      method: "get",
    });
  },

  cancelBriefTask(taskId: string) {
    return request<ApiResponse<{ cancelled: boolean }>>({
      url: `${API_PATH}/brief/tasks/${taskId}/cancel`,
      method: "post",
    });
  },

  retryBriefTask(taskId: string) {
    return request<ApiResponse<ContractAiBrief>>({
      url: `${API_PATH}/brief/tasks/${taskId}/retry`,
      method: "post",
    });
  },

  uploadDocument(file: File) {
    const data = new FormData();
    data.append("file", file);
    return request<ApiResponse<ContractAiDocument>>({
      url: `${API_PATH}/documents`,
      method: "post",
      data,
      headers: { "Content-Type": "multipart/form-data" },
    });
  },

  documentTask(taskId: string) {
    return request<ApiResponse<ContractAiDocument>>({
      url: `${API_PATH}/documents/tasks/${taskId}`,
      method: "get",
    });
  },

  cancelDocumentTask(taskId: string) {
    return request<ApiResponse<{ cancelled: boolean }>>({
      url: `${API_PATH}/documents/tasks/${taskId}/cancel`,
      method: "post",
    });
  },

  retryDocumentTask(taskId: string) {
    return request<ApiResponse<ContractAiDocument>>({
      url: `${API_PATH}/documents/tasks/${taskId}/retry`,
      method: "post",
    });
  },
};

export default PerfContractAiAPI;
