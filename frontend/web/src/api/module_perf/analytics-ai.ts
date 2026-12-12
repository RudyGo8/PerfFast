import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const ANALYTICS_PATH = "/perf/analytics/ai";
const DATA_PATH = "/perf/data/ai";

export interface AnalyticsAiQuery {
  period_code?: string | null;
  dept_id?: number | null;
  org_type?: string | null;
}

export interface AnalyticsScope {
  period_id: number | null;
  period_code: string;
  period_name: string;
  dept_id: number | null;
  dept_name: string;
  org_type: string;
  generated_at: string;
  data_version: string;
  rule_version: string;
  field_restricted: boolean;
  status_scope: string[];
}

export interface AnalyticsCounts {
  total: number;
  effective: number;
  pending: number;
  draft: number;
  missing: number;
}

export interface AnalyticsScoreStats {
  count: number;
  average: string | null;
  median: string | null;
  minimum: string | null;
  maximum: string | null;
  total: string | null;
}

export interface AnalyticsDistributionRow {
  name: string;
  count: number;
  percent: string;
}

export interface AnalyticsWeightRow extends AnalyticsDistributionRow {
  weight: string;
}

export interface AnalyticsAchievement {
  total: number;
  achieved: number;
  below: number;
  missing_actual: number;
  uncomparable: number;
  achievement_rate: string | null;
}

export interface AnalyticsAchievementRow {
  dept_name: string;
  index_name: string;
  target: string;
  actual: string;
  unit: string;
  achievement_rate: string | null;
  status: "achieved" | "below" | "uncomparable" | "missing";
  reason: string;
  grade: string;
  basis: "numeric" | "none";
}

export interface AnalyticsProgressRow {
  stage: string;
  label: string;
  count: number;
  total: number;
  percent: string;
}

export interface AnalyticsStrategy {
  period: string;
  quarter: string;
  total: number;
  reported: number;
  completed: number;
  at_risk: number;
  not_reported: number;
  completion_rate: string | null;
  note: string;
}

export interface AnalyticsGap {
  code: string;
  name: string;
  count: number;
  detail: string;
}

export interface AnalyticsOverview {
  scope: AnalyticsScope;
  counts: AnalyticsCounts;
  scores: { comprehensive: AnalyticsScoreStats; final: AnalyticsScoreStats };
  grade_distribution: AnalyticsDistributionRow[];
  score_distribution: AnalyticsDistributionRow[];
  org_type_distribution: AnalyticsDistributionRow[];
  weight_structure: AnalyticsWeightRow[];
  achievement: AnalyticsAchievement;
  achievement_rows: AnalyticsAchievementRow[];
  progress: AnalyticsProgressRow[];
  strategy: AnalyticsStrategy | null;
  gaps: AnalyticsGap[];
  warnings: string[];
}

export interface AnalyticsTrendPoint {
  period_code: string;
  period_name: string;
  start_date: string;
  end_date: string;
  status: string;
  evaluated: boolean;
  comprehensive_score: string | null;
  final_score: string | null;
  change: string | null;
  growth_rate: string | null;
  comparable: boolean;
  reason: string;
}

export interface AnalyticsTrendSeries {
  subject: string;
  dimension: string;
  points: AnalyticsTrendPoint[];
  direction: "up" | "down" | "flat" | "unknown";
  warnings: string[];
}

export interface AnalyticsScoreCompareRow {
  dept_id: number | null;
  dept_name: string;
  self_weighted_score: string | null;
  initial_weighted_score: string | null;
  final_score: string | null;
  self_vs_final: string | null;
  rank: number | null;
}

export interface AnalyticsComparability {
  check: string;
  status: "pass" | "warn" | "unassessed";
  note: string;
}

export interface AnalyticsTrend {
  scope: AnalyticsScope;
  subject_type: "org" | "dept";
  series: AnalyticsTrendSeries[];
  yoy: AnalyticsTrendPoint | null;
  qoq: AnalyticsTrendPoint | null;
  dept_comparison: AnalyticsScoreCompareRow[];
  comparability: AnalyticsComparability[];
  history_periods: string[];
  warnings: string[];
}

export interface AnalyticsContributionRow {
  index_name: string;
  index_type: string;
  weight: string;
  self_score: string | null;
  review_score: string | null;
  final_score: string | null;
  benchmark_score: string | null;
  delta: string | null;
  weighted_delta: string | null;
  share: string | null;
  previous_weight: string | null;
  weight_change: string | null;
  weight_effect: string | null;
  classification: "decomposition" | "correlation" | "uncomparable";
  source: string;
}

export interface AnalyticsContribution {
  scope: AnalyticsScope;
  mode: "self_vs_final" | "benchmark" | "weight_change";
  method: string;
  denominator: string;
  benchmark: string;
  total_delta: string | null;
  rows: AnalyticsContributionRow[];
  hypotheses: string[];
  warnings: string[];
}

export type ContractRuleStatus = "pass" | "warn" | "fail" | "unassessed";

export interface AnalyticsRuleResult {
  code: string;
  name: string;
  version: string;
  scenario: string;
  object: string;
  status: ContractRuleStatus;
  blocking: boolean;
  facts: string[];
  location: string;
  suggestion: string;
  severity: "info" | "warn" | "fail";
  parameter_source: "business" | "auxiliary" | "none";
}

export interface AnalyticsRisk {
  scope: AnalyticsScope;
  rule_version: string;
  summary: Record<string, number>;
  results: AnalyticsRuleResult[];
  key_checks: string[];
  warnings: string[];
}

export interface AnalyticsReportSection {
  code: string;
  title: string;
  content: string;
  items: { label: string; value: string; unit?: string }[];
  source: string;
}

export interface AnalyticsReportChart {
  code: string;
  title: string;
  chart_type: "bar" | "line" | "pie";
  categories: string[];
  series: { name: string; data: string[] }[];
  unit: string;
}

export interface AnalyticsReportTable {
  code: string;
  title: string;
  columns: { key: string; label: string }[];
  rows: Record<string, string>[];
}

export interface AnalyticsReport {
  scope: AnalyticsScope;
  report_type: "dept" | "org" | "quarter" | "risk" | "management";
  title: string;
  sections: AnalyticsReportSection[];
  charts: AnalyticsReportChart[];
  tables: AnalyticsReportTable[];
  sources: { name: string; table: string; filter: string }[];
  key_checks: string[];
  semantic: boolean;
  cache: "hit" | "miss" | "bypass";
  warnings: string[];
}

export interface DataQualityDimension {
  code: string;
  name: string;
  status: ContractRuleStatus;
  findings: number;
  facts: string[];
}

export interface DataQualityFinding {
  code: string;
  name: string;
  dimension: string;
  severity: "high" | "medium" | "low" | "info";
  object: string;
  detail: string;
  source: string;
  suggestion: string;
}

export interface DataQuality {
  scope: AnalyticsScope;
  rule_version: string;
  summary: Record<string, number>;
  dimensions: DataQualityDimension[];
  findings: DataQualityFinding[];
  warnings: string[];
}

export interface CoverageRow {
  dept_id: number | null;
  dept_name: string;
  index_uuid: string | null;
  index_name: string;
  weight: string;
  demand_ids: number[];
  demand_status: string;
  match_method: string;
  confirmed: boolean;
  candidate: boolean;
  missing_fields: string[];
}

export interface CoverageDeptGap {
  dept_id: number;
  dept_name: string;
  indicators: number;
  confirmed: number;
  pending: number;
  missing: number;
  coverage_rate: string | null;
}

export interface CoverageDuplicate {
  index_name: string;
  demand_ids: number[];
  dept_names: string[];
}

export interface Coverage {
  scope: AnalyticsScope;
  summary: Record<string, number>;
  rows: CoverageRow[];
  dept_gaps: CoverageDeptGap[];
  duplicates: CoverageDuplicate[];
  warnings: string[];
}

export interface DemandDraft {
  index_uuid: string | null;
  index_id: number | null;
  index_name: string;
  category: string;
  demand_content: string;
  data_source: string;
  provider_dept_id: number | null;
  provider_dept_name: string;
  requires_manual_selection: boolean;
  supporting_indexes: {
    index_id?: number | null;
    index_uuid?: string | null;
    index_name?: string | null;
  }[];
  similar_demands: { demand_id: number; demand_content: string; status: string; reason: string }[];
  reason: string;
}

export interface DemandReminder {
  demand_id: number;
  demand_content: string;
  provider_dept_name: string;
  owner_name: string;
  deadline: string;
  status: string;
  kind: "overdue" | "due_soon" | "pending_takeover";
}

export interface DemandSuggestion {
  scope: AnalyticsScope;
  drafts: DemandDraft[];
  reminders: DemandReminder[];
  checks: AnalyticsRuleResult[];
  warnings: string[];
}

export interface DataQueryPlan {
  topic: string;
  period_code: string;
  dept_id: number | null;
  keyword: string;
  limit: number;
  matched_by: string;
  confidence: string;
}

export interface DataQuery {
  question: string;
  plan: DataQueryPlan;
  status: "ok" | "unsupported" | "forbidden" | "failed";
  answer: string;
  columns: { key: string; label: string }[];
  rows: Record<string, string>[];
  facts: Record<string, string>[];
  suggestions: string[];
  warnings: string[];
}

export interface MetricDefinitionMatch {
  index_id: number;
  index_uuid: string | null;
  name: string;
  code: string;
  index_type: string;
  category: string;
  status: number;
  version: number;
  score: number;
}

export interface MetricDefinition {
  keyword: string;
  matches: MetricDefinitionMatch[];
  selected: MetricDefinitionMatch | null;
  definition: string;
  target_ref: string;
  history: string;
  source_dept_name: string;
  owner_dept_name: string;
  unit: string;
  related_demand_ids: number[];
  scoring_rule: Record<string, string>;
  policy_note: string;
  facts: Record<string, string>[];
  warnings: string[];
}

/** 分析接口只读：成功后不弹提示条，避免遮挡抽屉内容。 */
const PerfAnalyticsAiAPI = {
  overview(body: AnalyticsAiQuery) {
    return request<ApiResponse<AnalyticsOverview>>({
      url: `${ANALYTICS_PATH}/overview`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  trend(body: AnalyticsAiQuery) {
    return request<ApiResponse<AnalyticsTrend>>({
      url: `${ANALYTICS_PATH}/trend`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  contribution(body: AnalyticsAiQuery) {
    return request<ApiResponse<AnalyticsContribution>>({
      url: `${ANALYTICS_PATH}/contribution`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  risks(body: AnalyticsAiQuery) {
    return request<ApiResponse<AnalyticsRisk>>({
      url: `${ANALYTICS_PATH}/risks`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  report(body: AnalyticsAiQuery & { report_type?: string; semantic?: boolean; refresh?: boolean }) {
    return request<ApiResponse<AnalyticsReport>>({
      url: `${ANALYTICS_PATH}/report`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  quality(body: AnalyticsAiQuery) {
    return request<ApiResponse<DataQuality>>({
      url: `${DATA_PATH}/quality`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  coverage(body: AnalyticsAiQuery) {
    return request<ApiResponse<Coverage>>({
      url: `${DATA_PATH}/coverage`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  demandSuggestions(body: AnalyticsAiQuery) {
    return request<ApiResponse<DemandSuggestion>>({
      url: `${DATA_PATH}/demand-suggestions`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  query(body: {
    question: string;
    period_code?: string | null;
    dept_id?: number | null;
    limit?: number;
  }) {
    return request<ApiResponse<DataQuery>>({
      url: `${DATA_PATH}/query`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  definition(body: { keyword: string; period_code?: string | null }) {
    return request<ApiResponse<MetricDefinition>>({
      url: `${DATA_PATH}/definition`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },
};

export default PerfAnalyticsAiAPI;
