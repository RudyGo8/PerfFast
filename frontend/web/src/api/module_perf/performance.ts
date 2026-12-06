import { request } from "@utils";

import type { PbcGrade, PerfSummaryItem } from "./review";

const PERFORMANCE_PATH = "/perf/performance";

/** 校验异常项 */
export interface PerfPerformanceAnomaly {
  code: string;
  severity: "error" | "warning" | "info" | string;
  message: string;
  field?: string | null;
}

/** P7 `contract-evaluation/v1`：指标级评价结果（稳定关联合约指标明细 + 指标库 UUID） */
export interface PerfEvaluationItem {
  contract_target_id?: number | null;
  index_library_uuid?: string | null;
  index_name: string;
  index_type: string;
  annual_target: string;
  weight: number;
  cap_score?: number | null;
  actual_value: string;
  progress_grade: string;
  self_score: number;
  completion_description: string;
  attachments: unknown[];
  next_quarter_plan: string;
  self_eval_status: string;
  review_score?: number | null;
  review_adjust_score?: number | null;
  review_final_score?: number | null;
  review_weighted_score?: number | null;
  review_comment: string;
}

export interface PerfEvaluationScoreReview {
  id: number;
  status: string;
  review_stage: string;
  total_score: number;
  no_team_score: number;
  final_score: number;
  emt_score?: number | null;
  coo_score?: number | null;
  emt_comment?: string | null;
  coo_comment?: string | null;
  emt_adjust: number;
  team_adjust: number;
  ai_adjust: number;
  ceo_adjust: number;
  adjustment_reason?: string | null;
  emt_reviewer_name?: string | null;
  coo_reviewer_name?: string | null;
  emt_reviewed_at?: string | null;
  coo_reviewed_at?: string | null;
}

export interface PerfEvaluationPresentation {
  id: number;
  status: string;
  goal_trimmed_score: number;
  team_trimmed_score: number;
  ai_trimmed_score: number;
  final_score: number;
  overall_comment?: string | null;
}

export interface PerfEvaluationContractVersion {
  contract_id: number;
  version_no: number;
  version_type: string;
  snapshot_origin: string;
  signed_time?: string | null;
}

/** P7 部门评价结果（P8 唯一消费入口） */
export interface PerfEvaluationDeptResult {
  dept_id: number;
  dept_name: string;
  head_id?: number | null;
  head_name: string;
  org_type: string;
  contract?: PerfEvaluationContractVersion | null;
  self_eval_status: string;
  self_eval_submitted_at?: string | null;
  updated_at?: string | null;
  items: PerfEvaluationItem[];
  total_weight: number;
  self_weighted_score: number;
  initial_weighted_score: number;
  no_team_score: number;
  final_score: number;
  score_review?: PerfEvaluationScoreReview | null;
  presentation?: PerfEvaluationPresentation | null;
}

export interface PerfEvaluationContract {
  id: number;
  uuid: string;
  version_no: number;
  dept_id: number;
  dept_name: string;
  owner_name: string;
  emt_name: string;
  party_a_name: string;
  approval_status: string;
  sign_status: string;
  signed_time?: string | null;
  target_count: number;
  total_weight: number;
}

export interface PerfEvaluationContractTarget {
  id: number;
  seq: number;
  index_name: string;
  index_type: string;
  weight?: number | null;
  cap_score?: number | null;
  source: string;
  index_library_uuid?: string | null;
  strategy_name?: string | null;
}

export interface PerfSummarySnapshotBrief {
  id?: number | null;
  period_id: number;
  period_code: string;
  dept_id: number;
  version: number;
  kind: string;
  status: string;
  row_count: number;
  checksum: string;
  note?: string | null;
  operator_name: string;
  frozen_at?: string | null;
}

export interface PerfSnapshotDetail extends PerfSummarySnapshotBrief {
  summary: Record<string, unknown>;
  evaluation: Record<string, unknown>;
  anomalies: PerfPerformanceAnomaly[];
}

export interface PerfPerformanceDetail {
  summary: PerfSummaryItem;
  contract?: PerfEvaluationContract | null;
  evaluation?: PerfEvaluationDeptResult | null;
  contract_targets: PerfEvaluationContractTarget[];
  anomalies: PerfPerformanceAnomaly[];
  versions: PerfSummarySnapshotBrief[];
  rule_configured: boolean;
  restricted: boolean;
}

export interface PerfPerformancePeriodOverview {
  period_id: number;
  period_code: string;
  period_name: string;
  start_date?: string | null;
  end_date?: string | null;
  is_current: boolean;
  total_count: number;
  evaluated_count: number;
  archived_count: number;
  pending_count: number;
  latest_version?: number | null;
  last_updated?: string | null;
  rule_configured: boolean;
}

export interface PerfValidationItem extends PerfPerformanceAnomaly {
  dept_id?: number | null;
  dept_name: string;
}

export interface PerfValidationReport {
  period_code: string;
  checked_count: number;
  error_count: number;
  warning_count: number;
  items: PerfValidationItem[];
}

export interface PerfPerformanceHistory {
  period_code: string;
  versions: PerfSummarySnapshotBrief[];
}

export interface PerfConfirmResult {
  period_code: string;
  count: number;
  version?: number | null;
}

export interface PerfCeoReviewItem {
  id: number;
  ceo_adjust?: number;
  ceo_adjust_reason?: string;
  pbc_adjust?: PbcGrade | null;
  special_note?: string;
}

const PerfPerformanceAPI = {
  /** 历史周期概览（所有周期的汇总进度与最近版本） */
  periods() {
    return request<ApiResponse<PerfPerformancePeriodOverview[]>>({
      url: `${PERFORMANCE_PATH}/periods`,
      method: "get",
    });
  },

  /** 结果校验：规则、权重、评价完整度、赋分区间、归档快照 */
  validate(periodCode: string) {
    return request<ApiResponse<PerfValidationReport>>({
      url: `${PERFORMANCE_PATH}/validate`,
      method: "get",
      params: { period_code: periodCode },
    });
  },

  /** 历史版本列表；dept_id 为空取整周期 */
  history(periodCode: string, deptId?: number) {
    return request<ApiResponse<PerfPerformanceHistory>>({
      url: `${PERFORMANCE_PATH}/history`,
      method: "get",
      params: { period_code: periodCode, dept_id: deptId },
    });
  },

  /** 冻结快照内容 */
  snapshotDetail(id: number) {
    return request<ApiResponse<PerfSnapshotDetail>>({
      url: `${PERFORMANCE_PATH}/history/${id}`,
      method: "get",
    });
  },

  /** 部门绩效详情 */
  detail(id: number) {
    return request<ApiResponse<PerfPerformanceDetail>>({
      url: `${PERFORMANCE_PATH}/${id}`,
      method: "get",
    });
  },

  /** 人工冻结单个部门当前结果 */
  freeze(id: number, note = "") {
    return request<ApiResponse<PerfConfirmResult>>({
      url: `${PERFORMANCE_PATH}/${id}/freeze`,
      method: "post",
      data: { note },
    });
  },

  /** COO 核定（与 CEO 并行） */
  cooReview(periodCode: string, remark = "") {
    return request<ApiResponse<PerfConfirmResult>>({
      url: `${PERFORMANCE_PATH}/coo-review`,
      method: "post",
      data: { period_code: periodCode, remark },
    });
  },

  /** CEO 核定（可先于 COO） */
  ceoReview(periodCode: string, items: PerfCeoReviewItem[] = [], remark = "") {
    return request<ApiResponse<PerfConfirmResult>>({
      url: `${PERFORMANCE_PATH}/ceo-review`,
      method: "post",
      data: { period_code: periodCode, items, remark },
    });
  },

  /** 归档并生成归档快照 */
  archive(periodCode: string) {
    return request<ApiResponse<PerfConfirmResult>>({
      url: `${PERFORMANCE_PATH}/archive`,
      method: "post",
      data: { period_code: periodCode },
    });
  },
};

export default PerfPerformanceAPI;
