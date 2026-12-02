import { request } from "@utils";

const API_PATH = "/perf/review";
const SUMMARY_PATH = "/perf/summary";

/** 评价域后端已就绪（自评/初审/得分评审/述职/互评/绩效汇总）。 */
export const PERF_REVIEW_API_READY: boolean = true;

/** 自评单状态 */
export type SelfEvalStatus =
  | "draft"
  | "submitted"
  | "reviewing"
  | "rejected"
  | "approved"
  | "finalized";

/** 进度评价 7 档（阈值与换算分在后端，前端只展示） */
export type ProgressGrade =
  | "not_started"
  | "planning"
  | "mid_execution"
  | "steady_progress"
  | "final_stage"
  | "completed"
  | "exceeded";

/** PBC 分档 */
export type PbcGrade = "A" | "B+" | "B" | "C";

/** 得分评审阶段 */
export type ScoreReviewStage = "emt" | "coo" | "finalized";

/** 得分评审状态 */
export type ScoreReviewStatus = "pending_emt" | "pending_coo" | "finalized" | "rejected";

/** 互评等级 */
export type CrossReviewLevel = "excellent" | "good" | "qualified" | "needs_improvement";

export interface PerfReviewPeriodOption {
  id: number;
  period_code: string;
  name: string;
  is_current: boolean;
}

export interface PerfReviewDeptOption {
  id: number;
  name: string;
  dept_type: string;
}

export interface PerfReviewOptions {
  periods: PerfReviewPeriodOption[];
  depts: PerfReviewDeptOption[];
}

/** 自评行 */
export interface PerfSelfEvalItem extends BaseType {
  period_id?: number;
  dept_id?: number;
  dept_name?: string;
  index_name?: string;
  index_category?: string;
  annual_target?: string;
  weight?: number;
  sort_order?: number;
  progress_grade?: ProgressGrade;
  self_score?: number;
  completion_description?: string;
  supporting_materials?: string;
  next_quarter_plan?: string;
  status?: SelfEvalStatus;
  reject_reason?: string | null;
  submit_count?: number;
  submitted_at?: string | null;
}

export interface PerfSelfEvalGroup {
  category: string;
  items: PerfSelfEvalItem[];
}

/** 自评列表整体响应（按指标类别分组） */
export interface PerfSelfEvalList {
  dept_id?: number | null;
  dept_name?: string;
  period_code?: string;
  overall_status?: SelfEvalStatus;
  groups: PerfSelfEvalGroup[];
}

export interface PerfSelfEvalQuery {
  period_code?: string;
  dept_id?: number;
}

/** 自评可写字段（指标快照由服务端按 index_name 定位，不接受前端改写） */
export interface PerfSelfEvalSaveItem {
  index_name: string;
  progress_grade: ProgressGrade;
  completion_description: string;
  next_quarter_plan: string;
}

export interface PerfSelfEvalPayload {
  period_code: string;
  dept_id: number;
  items: PerfSelfEvalSaveItem[];
}

export interface PerfInitialReviewItem {
  self_eval_id: number;
  index_name: string;
  index_category: string;
  weight: number;
  progress_grade: ProgressGrade;
  self_score: number;
  completion_description: string;
  next_quarter_plan: string;
  review_score: number;
  review_note: string;
}

/** 初审按部门聚合 */
export interface PerfInitialReviewGroup {
  dept_id: number;
  dept_name: string;
  period_code: string;
  submit_time?: string | null;
  items: PerfInitialReviewItem[];
  /** 自评加权分 = Σ(档位分×权重)/Σ权重（与得分评审的 /100 不是同一套公式） */
  weighted_score: number;
}

export interface PerfInitialReviewPayload {
  dept_id: number;
  period_code: string;
  scores: Array<{ index_name: string; review_score: number; review_note: string }>;
}

/** 得分评审指标明细 */
export interface PerfScoreReviewIndicator {
  name: string;
  type: string;
  weight: number;
  base_score: number;
  adjust_score: number;
  adjust_reason: string;
}

export interface PerfScoreAdjustPair {
  value: number;
  reason: string;
}

export interface PerfScoreReviewItem extends BaseType {
  self_eval_id?: number | null;
  period_id?: number;
  period_code?: string;
  dept_id?: number;
  dept_name?: string;
  emt_score?: number | null;
  emt_comment?: string | null;
  emt_reviewer_id?: number | null;
  emt_reviewer_name?: string | null;
  emt_reviewed_at?: string | null;
  coo_score?: number | null;
  coo_comment?: string | null;
  coo_reviewer_id?: number | null;
  coo_reviewer_name?: string | null;
  coo_reviewed_at?: string | null;
  final_score?: number;
  adjustment_reason?: string | null;
  status?: ScoreReviewStatus;
  review_stage?: ScoreReviewStage;
  emt_adjust?: PerfScoreAdjustPair;
  team_adjust?: PerfScoreAdjustPair;
  ai_adjust?: PerfScoreAdjustPair;
  ceo_adjust?: PerfScoreAdjustPair;
  indicator_details?: PerfScoreReviewIndicator[];
}

export interface PerfScoreReviewQuery extends PageQuery {
  period_code?: string;
  dept_id?: number;
  stage?: string;
  keyword?: string;
}

export interface PerfScoreReviewPayload {
  indicator_details: PerfScoreReviewIndicator[];
  emt_adjust: PerfScoreAdjustPair;
  team_adjust: PerfScoreAdjustPair;
  ai_adjust: PerfScoreAdjustPair;
  ceo_adjust: PerfScoreAdjustPair;
}

/** 单个评委对三个维度的打分 */
export interface PerfPresentationJudgeScore {
  judge_id?: number | null;
  judge_name: string;
  score1: number;
  score2: number;
  score3: number;
  comment: string;
}

export interface PerfPresentationScoreItem extends BaseType {
  period_id?: number;
  period_code?: string;
  dept_id?: number;
  dept_name?: string;
  presenter_id?: number | null;
  presenter_name?: string;
  org_type?: string;
  judge_scores?: PerfPresentationJudgeScore[];
  goal_trimmed_score?: number;
  team_trimmed_score?: number;
  ai_trimmed_score?: number;
  final_score?: number;
  overall_comment?: string | null;
  status?: string;
}

export interface PerfPresentationScoreQuery {
  period_code?: string;
  dept_id?: number;
}

export interface PerfPresentationScorePayload {
  dept_id: number;
  period_code: string;
  judge_scores: PerfPresentationJudgeScore[];
  overall_comment?: string;
}

/** 互评维度模板（全公司同一套，维度名由后端返回） */
export interface PerfCrossReviewDimension {
  code: string;
  name: string;
  description: string;
  weight: number;
}

/** 互评部门卡片：reviewed 决定是否还停在待评价 */
export interface PerfCrossReviewDept {
  dept_id: number;
  dept_name: string;
  dept_type: string;
  head_name: string;
  reviewed: boolean;
  reviewed_time?: string | null;
}

export interface PerfCrossReviewSubmission extends BaseType {
  period_id?: number;
  period_code?: string;
  dept_id?: number | null;
  dept_name?: string;
  template_name?: string | null;
  reviewer_id?: number | null;
  reviewer_name?: string;
  dimension_scores?: Array<{ code: string; name: string; level: CrossReviewLevel }>;
  remark?: string | null;
  reviewed_time?: string | null;
}

export interface PerfCrossReviewQuery {
  period_code?: string;
  dept_type?: string;
  keyword?: string;
}

export interface PerfCrossReviewPayload {
  period_code: string;
  dept_id: number;
  dimension_scores: Array<{ code: string; level: CrossReviewLevel }>;
  remark?: string;
}

/** 绩效汇总行：0-100 分与 1.0~1.15 系数两种尺度并存，禁止混算 */
export interface PerfSummaryItem extends BaseType {
  period_id?: number;
  period_code?: string;
  dept_id?: number;
  dept_name?: string;
  head_id?: number | null;
  head_name?: string;
  org_type?: string;
  contract_final_score?: number;
  goal_score?: number;
  team_score?: number;
  ai_score?: number;
  comprehensive_score?: number;
  performance_leveling?: number;
  accelerated_score?: number;
  emt_adjust?: number;
  team_adjust?: number;
  ai_adjust?: number;
  coo_capped_score?: number;
  ceo_adjust?: number;
  final_score?: number;
  pbc_grade?: PbcGrade | null;
  rank?: number | null;
  adjustment_records?: Record<string, { value?: string; reason?: string }> | null;
  special_note?: string | null;
  status?: string;
  archived?: boolean;
  /** 是否已完成评价：仅 true 时分数有意义；未/待评价显示「—」而非 0 */
  evaluated?: boolean;
}

export interface PerfSummaryQuery extends PageQuery {
  period_code?: string;
  dept_type?: string;
}

export interface PerfSummaryPbcDistribution {
  grade: PbcGrade;
  count: number;
  percent: number;
}

export interface PerfSummaryScoreDistribution {
  range: string;
  count: number;
}

export interface PerfSummaryRadar {
  dimension: string;
  org_type: string;
  score: number;
}

export interface PerfSummaryStats {
  total_count?: number;
  pbc_distribution: PerfSummaryPbcDistribution[];
  score_distribution: PerfSummaryScoreDistribution[];
  radar_data: PerfSummaryRadar[];
}

export interface PerfSummaryCalibratePayload {
  emt_adjust: number;
  emt_adjust_reason: string;
  team_adjust: number;
  team_adjust_reason: string;
  ai_adjust: number;
  ai_adjust_reason: string;
  ceo_adjust: number;
  ceo_adjust_reason: string;
  special_note: string;
}

const PerfReviewAPI = {
  /** 评价页周期 + 可访问部门选项 */
  options() {
    return request<ApiResponse<PerfReviewOptions>>({
      url: `${API_PATH}/options`,
      method: "get",
    });
  },

  listSelfEvaluation(query: PerfSelfEvalQuery) {
    return request<ApiResponse<PerfSelfEvalList>>({
      url: `${API_PATH}/self-evaluation`,
      method: "get",
      params: query,
    });
  },

  saveSelfEvaluation(body: PerfSelfEvalPayload) {
    return request<ApiResponse<{ saved_count: number }>>({
      url: `${API_PATH}/self-evaluation/save`,
      method: "post",
      data: body,
    });
  },

  submitSelfEvaluation(body: PerfSelfEvalPayload) {
    return request<ApiResponse<{ submitted_count: number }>>({
      url: `${API_PATH}/self-evaluation/submit`,
      method: "post",
      data: body,
    });
  },

  launchReview(body: PerfSelfEvalPayload) {
    return request<ApiResponse<{ submitted_count: number }>>({
      url: `${API_PATH}/self-evaluation/launch-review`,
      method: "post",
      data: body,
    });
  },

  listInitialReview(query: { period_code?: string }) {
    return request<ApiResponse<PerfInitialReviewGroup[]>>({
      url: `${API_PATH}/initial-review/list`,
      method: "get",
      params: query,
    });
  },

  approveInitialReview(body: PerfInitialReviewPayload) {
    return request<ApiResponse<{ success: boolean }>>({
      url: `${API_PATH}/initial-review/approve`,
      method: "post",
      data: body,
    });
  },

  rejectInitialReview(body: { dept_id: number; period_code: string; reason: string }) {
    return request<ApiResponse<{ rejected_count: number }>>({
      url: `${API_PATH}/initial-review/reject`,
      method: "post",
      data: body,
    });
  },

  listScoreReview(query: PerfScoreReviewQuery) {
    return request<ApiResponse<PageResult<PerfScoreReviewItem>>>({
      url: `${API_PATH}/score-review/list`,
      method: "get",
      params: query,
    });
  },

  detailScoreReview(id: number) {
    return request<ApiResponse<PerfScoreReviewItem>>({
      url: `${API_PATH}/score-review/${id}`,
      method: "get",
    });
  },

  saveScoreReview(id: number, body: PerfScoreReviewPayload) {
    return request<ApiResponse<PerfScoreReviewItem>>({
      url: `${API_PATH}/score-review/${id}`,
      method: "patch",
      data: body,
    });
  },

  approveScoreReview(id: number) {
    return request<ApiResponse<PerfScoreReviewItem>>({
      url: `${API_PATH}/score-review/${id}/approve`,
      method: "post",
    });
  },

  rejectScoreReview(id: number, reason: string) {
    return request<ApiResponse<PerfScoreReviewItem>>({
      url: `${API_PATH}/score-review/${id}/reject`,
      method: "post",
      data: { reason },
    });
  },

  listPresentationScore(query: PerfPresentationScoreQuery) {
    return request<ApiResponse<PerfPresentationScoreItem[]>>({
      url: `${API_PATH}/presentation-score/list`,
      method: "get",
      params: query,
    });
  },

  savePresentationScore(body: PerfPresentationScorePayload) {
    return request<ApiResponse<PerfPresentationScoreItem>>({
      url: `${API_PATH}/presentation-score/save`,
      method: "post",
      data: body,
    });
  },

  listCrossReviewTemplate() {
    return request<ApiResponse<PerfCrossReviewDimension[]>>({
      url: `${API_PATH}/cross-review/template`,
      method: "get",
    });
  },

  listCrossReviewDept(query: PerfCrossReviewQuery) {
    return request<ApiResponse<PerfCrossReviewDept[]>>({
      url: `${API_PATH}/cross-review/dept`,
      method: "get",
      params: query,
    });
  },

  listCrossReviewSubmission(query: PerfCrossReviewQuery) {
    return request<ApiResponse<PerfCrossReviewSubmission[]>>({
      url: `${API_PATH}/cross-review/submission`,
      method: "get",
      params: query,
    });
  },

  submitCrossReview(body: PerfCrossReviewPayload) {
    return request<ApiResponse<{ success: boolean; id: number }>>({
      url: `${API_PATH}/cross-review/submit`,
      method: "post",
      data: body,
    });
  },

  listSummary(query: PerfSummaryQuery) {
    return request<ApiResponse<PageResult<PerfSummaryItem>>>({
      url: `${SUMMARY_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  statsSummary(query: { period_code?: string; dept_type?: string }) {
    return request<ApiResponse<PerfSummaryStats>>({
      url: `${SUMMARY_PATH}/stats`,
      method: "get",
      params: query,
    });
  },

  recalculateSummary(periodCode: string) {
    return request<ApiResponse<{ period_code: string; dept_count: number }>>({
      url: `${SUMMARY_PATH}/recalculate`,
      method: "post",
      data: { period_code: periodCode },
    });
  },

  calibrateSummary(id: number, body: PerfSummaryCalibratePayload) {
    return request<ApiResponse<PerfSummaryItem>>({
      url: `${SUMMARY_PATH}/${id}/calibrate`,
      method: "patch",
      data: body,
    });
  },

  archiveSummary(periodCode: string) {
    return request<ApiResponse<{ archived_count: number }>>({
      url: `${SUMMARY_PATH}/archive`,
      method: "post",
      data: { period_code: periodCode },
    });
  },
};

export default PerfReviewAPI;
