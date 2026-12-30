import type { PerfDemandAttachment, PerfDemandDataLink, PerfDemandIndexRef } from "./demand";
import { request } from "@utils";

// 这些操作由页面在整个流程完成后统一提示，保留请求层的错误提示。
const pageFeedback = { showSuccessMessage: false };

const API_PATH = "/perf/review";
const SUMMARY_PATH = "/perf/summary";

/** 评价域后端已就绪（自评/初审/得分评审/述职/互评/绩效汇总）。 */
export const PERF_REVIEW_API_READY: boolean = true;

/** 自评单状态（指标行内部状态） */
export type SelfEvalStatus =
  | "draft"
  | "submitted"
  | "reviewing"
  | "rejected"
  | "approved"
  | "finalized";

/** 自评主记录状态（1210 评审口径） */
export type SelfEvalRecordStatus =
  | "locked"
  | "self_evaluating"
  | "submitted"
  | "rejected"
  | "archived";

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
export type PbcGrade = "S" | "A" | "B+" | "B" | "C" | "-";

/** 得分评审阶段 */
export type ScoreReviewStage = "emt" | "coo" | "finalized";

/** 得分评审状态 */
export type ScoreReviewStatus = "pending_emt" | "pending_coo" | "finalized" | "rejected";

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
  head_name?: string;
}

export interface PerfReviewOptions {
  periods: PerfReviewPeriodOption[];
  depts: PerfReviewDeptOption[];
}

/** 自评附件（复用数据合集附件引用结构） */
export type PerfSelfEvalAttachment = PerfDemandAttachment;

/** P6 数据合集证据条目（contract-version: data-collection-evidence/v1） */
export interface PerfSelfEvalEvidence {
  demand_id: number;
  period_id: number;
  period_code: string;
  demand_content: string;
  data_source?: string | null;
  status: string;
  is_overdue: boolean;
  provider_dept_id?: number | null;
  provider_dept_name?: string | null;
  owner_name?: string | null;
  submitted_at?: string | null;
  update_note?: string | null;
  attachments: PerfDemandAttachment[];
  data_links: PerfDemandDataLink[];
  supporting_indexes: PerfDemandIndexRef[];
  relation: "applied" | "provider" | "both";
}

/** 自评操作历史（来自业务审计，只追加） */
export interface PerfSelfEvalHistory {
  action: string;
  action_label: string;
  operator_id?: number | null;
  operator_name: string;
  operated_time: string;
  summary: string;
  reason?: string | null;
  before_status?: string | null;
  after_status?: string | null;
}

/** 自评行 */
export interface PerfSelfEvalItem extends BaseType {
  period_id?: number;
  dept_id?: number;
  dept_name?: string;
  /** 合约指标明细稳定 ID（定位键） */
  contract_target_id?: number | null;
  /** 指标库条目 UUID（P6 证据匹配键） */
  index_library_uuid?: string | null;
  /** 指标编号 */
  index_code?: string;
  index_name?: string;
  index_category?: string;
  /** 指标属性（权重指标/底限型指标/红黑榜） */
  attribute?: string;
  annual_target?: string;
  weight?: number;
  cap_score?: number | null;
  sort_order?: number;
  actual_value?: string;
  progress_grade?: ProgressGrade;
  self_score?: number;
  completion_description?: string;
  attachments?: PerfSelfEvalAttachment[];
  supporting_materials?: string;
  next_quarter_plan?: string;
  /** 初审/校准只读回显 */
  review_score?: number | null;
  review_adjust_score?: number | null;
  review_final_score?: number | null;
  review_weighted_score?: number | null;
  review_comment?: string;
  /** P6 数据合集证据 */
  evidence?: PerfSelfEvalEvidence[];
  status?: SelfEvalStatus;
  reject_reason?: string | null;
  submit_count?: number;
  submitted_at?: string | null;
}

export interface PerfSelfEvalGroup {
  category: string;
  items: PerfSelfEvalItem[];
}

/** 三方并行填报进度（后端按全量指标统计，财务/BP 只返回计数不暴露明细） */
export interface PerfSelfEvalProgress {
  finance_total: number;
  finance_completed: number;
  team_total: number;
  team_completed: number;
  business_total: number;
  business_completed: number;
}

/** 自评列表整体响应（按指标类别分组） */
export interface PerfSelfEvalList {
  dept_id?: number | null;
  dept_name?: string;
  period_code?: string;
  record_id?: number | null;
  /** 自评主记录状态（1210 评审口径） */
  overall_status?: SelfEvalRecordStatus;
  contract_no?: string;
  contract_status?: string;
  party_b_name?: string;
  emt_name?: string;
  finance_uploaded?: boolean;
  hrbp_uploaded?: boolean;
  assistant_uploaded?: boolean;
  can_save?: boolean;
  /** 仅被考核人/乙方可提交初审 */
  can_submit?: boolean;
  /** 当前用户在本科室的评价角色编码 */
  role_codes?: string[];
  /** 是否系统管理员 */
  is_admin?: boolean;
  /** 三方并行填报进度 */
  progress?: PerfSelfEvalProgress;
  /** 当前身份可上传的维度 */
  upload_types?: Array<"finance" | "hrbp" | "assistant">;
  /** 当前身份可写的指标类型；null/undefined 表示不限 */
  index_write_types?: string[] | null;
  /** 当前身份可见的指标类型；null/undefined 表示不限 */
  visible_types?: string[] | null;
  /** 该部门本期是否已发起考核；false 时完成情况录入整表只读 */
  evaluation_launched?: boolean;
  evidence_contract_version?: string;
  groups: PerfSelfEvalGroup[];
}

export interface PerfSelfEvalQuery {
  period_code?: string;
  dept_id?: number;
}

/** 自评可写字段（指标快照由服务端按合约指标明细稳定 ID 定位，不接受前端改写） */
export interface PerfSelfEvalSaveItem {
  contract_target_id?: number | null;
  index_name?: string;
  actual_value?: string;
  progress_grade?: ProgressGrade;
  completion_description?: string;
  attachments?: PerfSelfEvalAttachment[];
  next_quarter_plan?: string;
}

export interface PerfSelfEvalPayload {
  period_code: string;
  dept_id: number;
  items: PerfSelfEvalSaveItem[];
}

export interface PerfSelfEvalUploadPayload extends PerfSelfEvalPayload {
  upload_type: "finance" | "hrbp" | "assistant";
}

export interface PerfInitialReviewItem {
  self_eval_id?: number | null;
  contract_target_id?: number | null;
  index_code: string;
  index_name: string;
  index_category: string;
  attribute: string;
  annual_target: string;
  weight: number;
  cap_score?: number | null;
  progress_grade: ProgressGrade;
  self_score: number;
  actual_value: string;
  completion_description: string;
  attachments?: PerfSelfEvalAttachment[];
  next_quarter_plan: string;
  review_score: number | null;
  review_weighted_score?: number | null;
  review_note: string;
}

/** 初审状态（1210 评审口径） */
export type InitialReviewStatus =
  | "pending"
  | "audit_passed_pending_submit"
  | "submitted_calibration"
  | "rejected";

/** 初审按部门聚合 */
export interface PerfInitialReviewGroup {
  audit_id?: number | null;
  dept_id: number;
  dept_name: string;
  period_code: string;
  audit_status: InitialReviewStatus;
  submit_time?: string | null;
  contract_no: string;
  party_b_name: string;
  emt_name: string;
  auditor_name: string;
  audited_at?: string | null;
  audit_comment: string;
  pushed_to_calibration_at?: string | null;
  items: PerfInitialReviewItem[];
  /** 初审综合总分 */
  weighted_score: number;
  no_team_score?: number;
  total_weight?: number;
}

export interface PerfInitialReviewStats {
  pending: number;
  audit_passed_pending_submit: number;
  rejected: number;
}

export interface PerfInitialReviewPayload {
  dept_id: number;
  period_code: string;
  scores: Array<{
    contract_target_id?: number | null;
    index_name?: string;
    review_score: number;
    review_note: string;
  }>;
  audit_comment?: string;
}

/** 得分评审指标明细 */
export interface PerfScoreReviewIndicator {
  target_id?: number | null;
  name: string;
  type: string;
  weight: number;
  cap_score?: number | null;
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
  total_score?: number;
  no_team_score?: number;
  emt_adjust?: PerfScoreAdjustPair;
  team_adjust?: PerfScoreAdjustPair;
  ai_adjust?: PerfScoreAdjustPair;
  ceo_adjust?: PerfScoreAdjustPair;
  indicator_details?: PerfScoreReviewIndicator[];
}

/** 校准右侧指标明细 */
export interface PerfCalibrationIndicator {
  contract_target_id?: number | null;
  completion_description: string;
  attachments: PerfSelfEvalAttachment[];
  index_code: string;
  index_name: string;
  index_category: string;
  annual_target: string;
  actual_value: string;
  initial_item_score: number;
  calculated_score: number;
  initial_comment: string;
}

/** 经营合约校准行 */
export interface PerfCalibrationItem extends BaseType {
  id: number;
  audit_id: number;
  dept_id: number;
  dept_name: string;
  period_code: string;
  party_b_name: string;
  emt_name: string;
  initial_score: number;
  calibration_delta?: number | null;
  calibration_note: string;
  calibrated_score?: number | null;
  calibration_status: "pending_calibration" | "calibrated";
  calibrated_by_name: string;
  calibrated_at?: string | null;
  indicators: PerfCalibrationIndicator[];
}

export interface PerfCalibrationQuery {
  period_code?: string;
  status?: string;
  keyword?: string;
}

export interface PerfCalibrationUpdate {
  calibration_delta?: number | null;
  calibration_note: string;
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
  contract_org_id?: number | null;
  contract_org_name?: string;
  presenter_id?: number | null;
  presenter_name?: string;
  org_type?: string;
  goal_raw_score?: number;
  team_raw_score?: number;
  ai_raw_score?: number;
  judge_scores?: PerfPresentationJudgeScore[];
  goal_trimmed_score?: number;
  team_trimmed_score?: number;
  ai_trimmed_score?: number;
  overall_avg_score?: number;
  final_score?: number;
  remark?: string;
  overall_comment?: string | null;
  status?: string;
}

export interface PerfPresentationScoreQuery {
  period_code?: string;
  dept_id?: number;
  org_type?: string;
  keyword?: string;
}

export interface PerfPresentationScorePayload {
  dept_id: number;
  period_code: string;
  presenter_name?: string;
  goal_raw_score?: number | null;
  team_raw_score?: number | null;
  ai_raw_score?: number | null;
  goal_trimmed_score?: number | null;
  team_trimmed_score?: number | null;
  ai_trimmed_score?: number | null;
  remark?: string;
  judge_scores?: PerfPresentationJudgeScore[];
  overall_comment?: string;
}

export interface PerfPresentationStats {
  total_orgs: number;
  recorded: number;
  average_score: number;
  missing: number;
}

export interface PerfPresentationImportResult {
  created: number;
  updated: number;
  skipped: string[];
}

/** 互评维度模板 */
export interface PerfCrossReviewDimension {
  code: string;
  name: string;
  description: string;
  weight: number;
}

export interface PerfCrossReviewDimensionScore {
  code: string;
  score: number;
}

/** 互评关系矩阵一行：评价部门 → 被评部门 */
export interface PerfCrossReviewMatrixRow {
  rater_id: number;
  target_ids: number[];
}

export interface PerfCrossReviewConfigDept {
  id: number;
  name: string;
  dept_type: string;
  head_name: string;
}

/** 跨部门互评配置（按周期） */
export interface PerfCrossReviewConfig {
  period_code: string;
  /** 该周期是否已保存过配置 */
  configured: boolean;
  enabled: boolean;
  /** 计入组织绩效汇总权重（%），关闭时固定为 0 */
  peer_weight: number;
  anonymous: boolean;
  trim_extremes: boolean;
  dimensions: PerfCrossReviewDimension[];
  matrix: PerfCrossReviewMatrixRow[];
  depts: PerfCrossReviewConfigDept[];
}

export interface PerfCrossReviewConfigPayload {
  period_code?: string;
  enabled: boolean;
  peer_weight: number;
  anonymous: boolean;
  trim_extremes: boolean;
  dimensions: PerfCrossReviewDimension[];
  matrix: PerfCrossReviewMatrixRow[];
}

/** 我的互评任务里的被评部门 */
export interface PerfCrossReviewTarget {
  dept_id: number;
  dept_name: string;
  dept_type: string;
  head_name: string;
  submitted: boolean;
  submitted_at?: string | null;
  score?: number | null;
  remark: string;
  dimension_scores: PerfCrossReviewDimensionScore[];
}

export interface PerfCrossReviewTask {
  rater_id: number;
  rater_name: string;
  targets: PerfCrossReviewTarget[];
}

export interface PerfCrossReviewResultDimension {
  code: string;
  name: string;
  weight: number;
  score?: number | null;
}

export interface PerfCrossReviewResultDetail {
  rater_dept_name: string;
  reviewer_name: string;
  score: number;
  remark: string;
  submitted_at: string;
}

/** 被评部门的互评结果 */
export interface PerfCrossReviewResult {
  dept_id: number;
  dept_name: string;
  dept_type: string;
  head_name: string;
  expected_count: number;
  submitted_count: number;
  /** 未计入得分的历史等级评价数 */
  unscored_count: number;
  score?: number | null;
  trimmed: boolean;
  dimension_scores: PerfCrossReviewResultDimension[];
  /** 匿名保护或无权查看时为空 */
  details?: PerfCrossReviewResultDetail[] | null;
}

export interface PerfCrossReviewStats {
  relations: number;
  rater_count: number;
  target_count: number;
  expected: number;
  submitted: number;
}

/** 跨部门互评业务视角：我的任务、可见结果与统计 */
export interface PerfCrossReviewWorkspace {
  period_code: string;
  enabled: boolean;
  /** 计入组织绩效汇总权重（%），关闭时固定为 0 */
  peer_weight: number;
  anonymous: boolean;
  trim_extremes: boolean;
  can_configure: boolean;
  dimensions: PerfCrossReviewDimension[];
  stats: PerfCrossReviewStats;
  tasks: PerfCrossReviewTask[];
  results: PerfCrossReviewResult[];
}

export interface PerfCrossReviewPayload {
  period_code: string;
  rater_id: number;
  dept_id: number;
  dimension_scores: PerfCrossReviewDimensionScore[];
  remark?: string;
}

/** 绩效汇总行：0-100 分与 1.0~1.15 系数两种尺度并存，禁止混算 */
export interface PerfSummaryItem extends BaseType {
  calculation_issues?: string[];
  can_edit_coo?: boolean;
  can_edit_ceo?: boolean;
  period_id?: number;
  period_code?: string;
  dept_id?: number;
  dept_name?: string;
  head_id?: number | null;
  head_name?: string;
  org_type?: string;
  org_score_range?: string;
  emt_name?: string;
  contract_id?: number | null;
  contract_uuid?: string | null;
  score_review_id?: number | null;
  presentation_score_id?: number | null;
  contract_final_score?: number;
  contract_score_note?: string;
  initial_rank?: number | null;
  no_team_score?: number;
  no_team_rank?: number | null;
  goal_score?: number;
  team_score?: number;
  ai_score?: number;
  overall_avg_score?: number;
  comprehensive_score?: number;
  performance_leveling?: number | null;
  accelerated_score?: number | null;
  emt_adjust?: number;
  team_adjust?: number;
  ai_adjust?: number;
  emt_calibrated_score?: number | null;
  coo_total_score?: number | null;
  coo_final_score?: number | null;
  coo_final_adjusted?: number | null;
  coo_capped_score?: number | null;
  coo_capped?: boolean;
  org_calibrated_score?: number | null;
  org_direct_score?: number | null;
  ceo_adjust?: number;
  final_score?: number | null;
  pbc_grade?: PbcGrade | null;
  pbc_proposed?: PbcGrade | null;
  pbc_adjust?: PbcGrade | null;
  coo_sign_comment?: string | null;
  ceo_sign_comment?: string | null;
  rank?: number | null;
  goal_rank?: number | null;
  team_rank?: number | null;
  ai_rank?: number | null;
  overall_avg_rank?: number | null;
  coo_reviewer_name?: string | null;
  coo_reviewed_at?: string | null;
  ceo_reviewer_name?: string | null;
  ceo_reviewed_at?: string | null;
  adjustment_records?: Record<string, { value?: string; reason?: string }> | null;
  special_note?: string | null;
  status?: string;
  archived?: boolean;
  archived_at?: string | null;
  snapshot_version?: number | null;
  coo_confirmed?: boolean;
  ceo_confirmed?: boolean;
  /** 是否已完成评价：仅 true 时分数有意义；未/待评价显示「—」而非 0 */
  evaluated?: boolean;
}

export interface PerfSummaryQuery extends PageQuery {
  period_code?: string;
  dept_type?: string;
  emt_name?: string;
  keyword?: string;
  status?: string;
  pbc_grade?: string;
  only_evaluated?: boolean;
  sort_by?: "contract_score" | "final_score" | "dept_name";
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

export interface PerfSummaryRulePbcItem {
  grade: PbcGrade;
  ratio: number;
}

export interface PerfSummaryRule {
  id?: number;
  period_id?: number | null;
  period_code?: string | null;
  contract_weight: number;
  goal_weight: number;
  team_weight: number;
  ai_weight: number;
  leveling_mode: "manual" | "group_average_ratio";
  acceleration: Record<string, number>;
  caps: Record<string, number>;
  pbc: PerfSummaryRulePbcItem[];
  coo_final_mode: "manual" | "delta_from_contract";
  remark?: string;
}

export interface PerfSummaryRecalculateResult {
  period_code: string;
  dept_count: number;
  rule_configured: boolean;
}

export interface PerfSummaryCeoItem {
  id: number;
  ceo_adjust?: number;
  ceo_adjust_reason?: string;
  pbc_adjust?: PbcGrade | null;
  special_note?: string;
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
  /** 人工覆盖项；不传表示沿用自动派生值 */
  coo_final_adjusted?: number | null;
  coo_final_adjust_reason?: string;
  org_calibrated_score?: number | null;
  org_calibrated_reason?: string;
  special_note: string;
  pbc_proposed?: PbcGrade | null;
  pbc_adjust?: PbcGrade | null;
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

  listSelfEvaluationHistory(query: { period_code: string; dept_id: number }) {
    return request<ApiResponse<PerfSelfEvalHistory[]>>({
      url: `${API_PATH}/self-evaluation/history`,
      method: "get",
      params: query,
    });
  },

  uploadSelfEvaluationAttachment(period: string, deptId: number, targetId: number, file: File) {
    const data = new FormData();
    data.append("period_code", period);
    data.append("dept_id", String(deptId));
    data.append("contract_target_id", String(targetId));
    data.append("file", file);
    return request<ApiResponse<PerfSelfEvalAttachment>>({
      ...pageFeedback,
      url: `${API_PATH}/self-evaluation/attachment`,
      method: "post",
      headers: { "Content-Type": "multipart/form-data" },
      data,
    });
  },

  saveSelfEvaluation(body: PerfSelfEvalPayload) {
    return request<ApiResponse<{ saved_count: number }>>({
      ...pageFeedback,
      url: `${API_PATH}/self-evaluation/save`,
      method: "post",
      data: body,
    });
  },

  submitSelfEvaluation(body: PerfSelfEvalPayload) {
    return request<ApiResponse<{ submitted_count: number }>>({
      ...pageFeedback,
      url: `${API_PATH}/self-evaluation/submit`,
      method: "post",
      data: body,
    });
  },

  uploadSelfEvaluation(body: PerfSelfEvalUploadPayload) {
    return request<ApiResponse<{ uploaded_count: number }>>({
      ...pageFeedback,
      url: `${API_PATH}/self-evaluation/upload`,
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

  listInitialReview(query: { period_code?: string; status?: string; keyword?: string }) {
    return request<ApiResponse<PerfInitialReviewGroup[]>>({
      url: `${API_PATH}/initial-review/list`,
      method: "get",
      params: query,
    });
  },

  statsInitialReview(query: { period_code?: string }) {
    return request<ApiResponse<PerfInitialReviewStats>>({
      url: `${API_PATH}/initial-review/stats`,
      method: "get",
      params: query,
    });
  },

  updateInitialReview(
    auditId: number,
    body: Omit<PerfInitialReviewPayload, "dept_id" | "period_code">
  ) {
    return request<ApiResponse<{ success: boolean }>>({
      ...pageFeedback,
      url: `${API_PATH}/initial-review/${auditId}`,
      method: "patch",
      data: { ...body, audit_id: auditId },
    });
  },

  submitInitialCalibration(body: { period_code: string; audit_ids?: number[] }) {
    return request<ApiResponse<{ submitted_count: number }>>({
      ...pageFeedback,
      url: `${API_PATH}/initial-review/submit-calibration`,
      method: "post",
      data: body,
    });
  },

  approveInitialReview(body: PerfInitialReviewPayload) {
    return request<ApiResponse<{ success: boolean }>>({
      ...pageFeedback,
      url: `${API_PATH}/initial-review/approve`,
      method: "post",
      data: body,
    });
  },

  rejectInitialReview(body: { dept_id: number; period_code: string; reason: string }) {
    return request<ApiResponse<{ rejected_count: number }>>({
      ...pageFeedback,
      url: `${API_PATH}/initial-review/reject`,
      method: "post",
      data: body,
    });
  },

  listCalibrations(query: PerfCalibrationQuery) {
    return request<ApiResponse<PerfCalibrationItem[]>>({
      url: `${API_PATH}/calibration/list`,
      method: "get",
      params: query,
    });
  },

  updateCalibration(id: number, body: PerfCalibrationUpdate) {
    return request<ApiResponse<PerfCalibrationItem>>({
      ...pageFeedback,
      url: `${API_PATH}/calibration/${id}`,
      method: "patch",
      data: body,
    });
  },

  submitCalibration(id: number) {
    return request<ApiResponse<PerfCalibrationItem>>({
      ...pageFeedback,
      url: `${API_PATH}/calibration/${id}/submit`,
      method: "post",
    });
  },

  exportCalibrations(query: PerfCalibrationQuery) {
    return request<Blob>({
      url: `${API_PATH}/calibration/export`,
      method: "get",
      params: query,
      responseType: "blob",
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

  historyScoreReview(id: number) {
    return request<ApiResponse<PerfSelfEvalHistory[]>>({
      url: `${API_PATH}/score-review/${id}/history`,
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
      ...pageFeedback,
      url: `${API_PATH}/presentation-score/save`,
      method: "post",
      data: body,
    });
  },

  statsPresentationScore(query: { period_code?: string }) {
    return request<ApiResponse<PerfPresentationStats>>({
      url: `${API_PATH}/presentation-score/stats`,
      method: "get",
      params: query,
    });
  },

  deletePresentationScore(id: number) {
    return request<ApiResponse<{ success: boolean }>>({
      ...pageFeedback,
      url: `${API_PATH}/presentation-score/${id}`,
      method: "delete",
    });
  },

  importPresentationScore(periodCode: string, file: File) {
    const formData = new FormData();
    formData.append("period_code", periodCode);
    formData.append("file", file);
    return request<ApiResponse<PerfPresentationImportResult>>({
      ...pageFeedback,
      url: `${API_PATH}/presentation-score/import`,
      method: "post",
      data: formData,
      headers: { "Content-Type": "multipart/form-data" },
    });
  },

  exportPresentationScore(query: PerfPresentationScoreQuery) {
    return request<Blob>({
      url: `${API_PATH}/presentation-score/export`,
      method: "get",
      params: query,
      responseType: "blob",
    });
  },

  getCrossReviewConfig(periodCode?: string) {
    return request<ApiResponse<PerfCrossReviewConfig>>({
      url: `${API_PATH}/cross-review/config`,
      method: "get",
      params: { period_code: periodCode || undefined },
    });
  },

  saveCrossReviewConfig(body: PerfCrossReviewConfigPayload) {
    return request<ApiResponse<PerfCrossReviewConfig>>({
      ...pageFeedback,
      url: `${API_PATH}/cross-review/config`,
      method: "put",
      data: body,
    });
  },

  getCrossReviewWorkspace(periodCode?: string) {
    return request<ApiResponse<PerfCrossReviewWorkspace>>({
      url: `${API_PATH}/cross-review/workspace`,
      method: "get",
      params: { period_code: periodCode || undefined },
    });
  },

  submitCrossReview(body: PerfCrossReviewPayload) {
    return request<ApiResponse<{ success: boolean; id: number; score: number }>>({
      ...pageFeedback,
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

  getSummaryRule(periodCode?: string) {
    return request<ApiResponse<PerfSummaryRule | null>>({
      url: `${SUMMARY_PATH}/rule`,
      method: "get",
      params: { period_code: periodCode },
    });
  },

  saveSummaryRule(body: PerfSummaryRule) {
    return request<ApiResponse<PerfSummaryRule>>({
      url: `${SUMMARY_PATH}/rule`,
      method: "put",
      data: body,
    });
  },

  recalculateSummary(periodCode: string) {
    return request<ApiResponse<PerfSummaryRecalculateResult>>({
      url: `${SUMMARY_PATH}/recalculate`,
      method: "post",
      data: { period_code: periodCode },
    });
  },

  cooReviewSummary(periodCode: string, remark = "") {
    return request<ApiResponse<{ coo_reviewed_count: number }>>({
      ...pageFeedback,
      url: `${SUMMARY_PATH}/coo-review`,
      method: "post",
      data: { period_code: periodCode, remark },
    });
  },

  ceoReviewSummary(periodCode: string, items: PerfSummaryCeoItem[] = [], remark = "") {
    return request<ApiResponse<{ ceo_reviewed_count: number }>>({
      ...pageFeedback,
      url: `${SUMMARY_PATH}/ceo-review`,
      method: "post",
      data: { period_code: periodCode, items, remark },
    });
  },

  calibrateSummary(id: number, body: PerfSummaryCalibratePayload) {
    return request<ApiResponse<PerfSummaryItem>>({
      ...pageFeedback,
      url: `${SUMMARY_PATH}/${id}/calibrate`,
      method: "patch",
      data: body,
    });
  },

  exportSummary(query: PerfSummaryQuery) {
    return request<Blob>({
      url: `${SUMMARY_PATH}/export`,
      method: "get",
      params: query,
      responseType: "blob",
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
