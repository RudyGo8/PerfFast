import type {
  ContractAiCheck,
  ContractAiRule,
  ContractAiRuleStatus,
  ContractAiSemanticIssue,
  ContractAiTaskStatus,
} from "./contract-ai";
import type { PerfDemandAttachment, PerfDemandDataLink, PerfDemandIndexRef } from "./demand";
import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf/evaluation/ai";

export interface EvaluationAiQuery {
  period_code: string;
  dept_id: number;
}

export interface EvaluationAiScope {
  period_id: number | null;
  period_code: string;
  dept_id: number | null;
  dept_name: string;
  contract_id: number | null;
  contract_version_no: number | null;
  self_eval_status: string;
  score_review_status: string;
  review_stage: string;
  editable: boolean;
  can_submit: boolean;
}

export interface EvaluationAiMeasure {
  raw: string;
  value: string | null;
  unit: string;
  parseable: boolean;
  reason: string;
}

export interface EvaluationAiItem {
  contract_target_id: number | null;
  index_library_uuid: string | null;
  index_name: string;
  index_type: string;
  annual_target: string;
  weight: string;
  cap_score: string | null;
  actual_value: string;
  progress_grade: string;
  self_score: string;
  completion_description: string;
  attachments: PerfDemandAttachment[];
  next_quarter_plan: string;
  self_eval_status: string;
  review_score: string | null;
  review_adjust_score: string | null;
  review_final_score: string | null;
  review_weighted_score: string | null;
  review_comment: string;
  evidence_count: number;
  confirmed_evidence_count: number;
  data_version: string;
  target_measure: EvaluationAiMeasure;
  actual_measure: EvaluationAiMeasure;
  index_attribute: string;
}

export interface EvaluationAiContext {
  scope: EvaluationAiScope;
  identity: Record<string, unknown>;
  basic_info: Record<string, unknown>;
  items: EvaluationAiItem[];
  summary: Record<string, number | string | boolean>;
  warnings: string[];
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationEvidenceRef {
  demand_id: number;
  demand_content: string;
  status: string;
  is_overdue: boolean;
  data_source: string;
  provider_dept_name: string;
  owner_name: string;
  submitted_at: string;
  update_note: string;
  period_code: string;
  relation: string;
  attachments: PerfDemandAttachment[];
  data_links: PerfDemandDataLink[];
  supporting_indexes: PerfDemandIndexRef[];
  match_method: string;
  match_basis: string[];
  locator: string;
  data_version: string;
}

export interface EvaluationEvidenceRow {
  contract_target_id: number | null;
  index_library_uuid: string | null;
  index_name: string;
  index_version: string;
  index_attribute: string;
  annual_target: string;
  actual_value: string;
  unit: string;
  weight: string;
  period_code: string;
  dept_name: string;
  match_status: "confirmed" | "pending" | "conflict" | "none";
  match_basis: string[];
  evidence: EvaluationEvidenceRef[];
  missing_fields: string[];
  quality: ContractAiRule[];
}

export interface EvaluationEvidence {
  scope: EvaluationAiScope;
  rule_version: string;
  contract_version: string;
  rows: EvaluationEvidenceRow[];
  summary: Record<string, number | Record<string, number>>;
  quality: ContractAiRule[];
  facts: Record<string, unknown>[];
  warnings: string[];
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationSelfDraftItem {
  contract_target_id: number | null;
  index_name: string;
  annual_target: string;
  actual_value: string;
  unit: string;
  weight: string;
  current_description: string;
  proposed_description: string;
  proposed_plan: string;
  achievement_rate: string | null;
  difference: string | null;
  evidence_refs: number[];
  evidence_status: string;
  missing: string[];
  checks: string[];
  source: "deterministic" | "llm_polished";
  narrative: string;
}

export interface EvaluationSelfDraft {
  scope: EvaluationAiScope;
  status: ContractAiTaskStatus;
  task_id: string | null;
  items: EvaluationSelfDraftItem[];
  summary: Record<string, number>;
  warnings: string[];
  model: string;
  error: string;
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationSelfDraftQuery extends EvaluationAiQuery {
  target_ids?: number[];
  semantic?: boolean;
  /** 用户补充说明：仅作撰写线索，不新增事实 */
  note?: string;
  /** 单指标生成时覆盖页面未保存的实际完成值；不落库 */
  actual_value?: string;
}

export interface EvaluationSelfBatchQuery extends EvaluationSelfDraftQuery {
  async?: boolean;
}

export interface EvaluationReview {
  period_code: string;
  dept_id: number;
  contract_id: number | null;
  content_hash: string;
  rule_version: string;
  status: "pass" | "warn" | "fail";
  summary: Record<string, number | string>;
  rules: ContractAiRule[];
  semantic: ContractAiSemanticIssue[];
  blocking: string[];
  cached: boolean;
  stale: boolean;
  facts: Record<string, unknown>[];
  warnings: string[];
  model: string;
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationInitialScore {
  contract_target_id?: number | null;
  index_name?: string;
  review_score?: number | string | null;
  review_note?: string;
}

export interface EvaluationInitialOpinionQuery extends EvaluationAiQuery {
  scores?: EvaluationInitialScore[];
}

export interface EvaluationInitialOpinion {
  period_code: string;
  dept_id: number;
  dept_name: string;
  opinion: string;
  draft: string;
  basis: string[];
  model: string;
  warnings: string[];
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationScoreDiffItem {
  contract_target_id: number | null;
  index_name: string;
  index_type: string;
  weight: string;
  cap_score: string;
  self_score: string | null;
  initial_score: string | null;
  adjust_score: string | null;
  final_score: string | null;
  system_final_score: string | null;
  self_vs_initial: string | null;
  initial_vs_final: string | null;
  manual_vs_system: string | null;
  formula: string;
  adjustment_reason: string;
  evidence_refs: number[];
}

export interface EvaluationScoreDiff {
  scope: EvaluationAiScope;
  rule_version: string;
  totals: Record<string, string>;
  checks: ContractAiRule[];
  items: EvaluationScoreDiffItem[];
  history_compare: {
    available?: boolean;
    period_code?: string;
    added?: string[];
    removed?: string[];
    changed?: { index_name: string; current: string | null; previous: string | null }[];
    reason?: string;
  };
  facts: Record<string, unknown>[];
  warnings: string[];
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationBrief {
  period_code: string;
  dept_id: number;
  contract_id: number | null;
  status: ContractAiTaskStatus;
  task_id: string | null;
  content_hash: string;
  rule_version: string;
  basic_info: Record<string, string | number>;
  structure: { count?: number; by_type?: { type: string; count: number }[]; weight_total?: string };
  scores: Record<string, string>;
  evidence: Record<string, number | Record<string, number>>;
  quality: ContractAiRule[];
  diffs: {
    totals?: Record<string, string>;
    items?: EvaluationScoreDiffItem[];
    history_compare?: EvaluationScoreDiff["history_compare"];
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
  facts: Record<string, unknown>[];
  cached: boolean;
  stale: boolean;
  model: string;
  warnings: string[];
  error: string;
  generated_at: string;
  elapsed_ms: number;
}

export interface EvaluationBriefQuery extends EvaluationAiQuery {
  semantic?: boolean;
  refresh?: boolean;
  async?: boolean;
}

export const PerfEvaluationAiAPI = {
  context(body: EvaluationAiQuery) {
    return request<ApiResponse<EvaluationAiContext>>({
      url: `${API_PATH}/context`,
      method: "post",
      data: body,
    });
  },

  evidence(body: EvaluationAiQuery) {
    return request<ApiResponse<EvaluationEvidence>>({
      url: `${API_PATH}/evidence`,
      method: "post",
      data: body,
    });
  },

  selfDraft(body: EvaluationSelfDraftQuery) {
    return request<ApiResponse<EvaluationSelfDraft>>({
      url: `${API_PATH}/self-draft`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  selfBatch(body: EvaluationSelfBatchQuery) {
    return request<ApiResponse<EvaluationSelfDraft>>({
      url: `${API_PATH}/self-draft/batch`,
      method: "post",
      data: body,
    });
  },

  selfBatchTask(taskId: string) {
    return request<ApiResponse<EvaluationSelfDraft>>({
      url: `${API_PATH}/self-draft/tasks/${taskId}`,
      method: "get",
    });
  },

  cancelSelfBatchTask(taskId: string) {
    return request<ApiResponse<{ cancelled: boolean }>>({
      url: `${API_PATH}/self-draft/tasks/${taskId}/cancel`,
      method: "post",
    });
  },

  retrySelfBatchTask(taskId: string) {
    return request<ApiResponse<EvaluationSelfDraft>>({
      url: `${API_PATH}/self-draft/tasks/${taskId}/retry`,
      method: "post",
    });
  },

  review(body: EvaluationAiQuery & { semantic?: boolean; refresh?: boolean }) {
    return request<ApiResponse<EvaluationReview>>({
      url: `${API_PATH}/review`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  initialOpinion(body: EvaluationInitialOpinionQuery) {
    return request<ApiResponse<EvaluationInitialOpinion>>({
      url: `${API_PATH}/initial-opinion`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  diff(body: EvaluationAiQuery) {
    return request<ApiResponse<EvaluationScoreDiff>>({
      url: `${API_PATH}/diff`,
      method: "post",
      data: body,
    });
  },

  brief(body: EvaluationBriefQuery) {
    return request<ApiResponse<EvaluationBrief>>({
      url: `${API_PATH}/brief`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  briefTask(taskId: string) {
    return request<ApiResponse<EvaluationBrief>>({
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
    return request<ApiResponse<EvaluationBrief>>({
      url: `${API_PATH}/brief/tasks/${taskId}/retry`,
      method: "post",
    });
  },
};

export type { ContractAiRuleStatus, ContractAiRule, ContractAiCheck };
export default PerfEvaluationAiAPI;
