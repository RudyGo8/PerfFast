import { request } from "@utils";

const API_PATH = "/perf/strategy";

/**
 * 战略域（战略主题 → 一级策略 → 二级策略 / 季度跟踪 / 战略支撑度）后端接口。
 * 数据来自 P2 ETL 从妙搭迁入的真实四表 + G1 补齐的战略支撑度表。
 */
export const PERF_STRATEGY_API_READY = true;

/** 进度档位（与 backend/app/modules/perf/constants.py 一一对应） */
export type PerfStrategyProgressGrade =
  | "not_started"
  | "planning"
  | "mid_execution"
  | "steady_progress"
  | "final_stage"
  | "completed"
  | "exceeded";

/** 风险状态 */
export type PerfStrategyRiskStatus =
  | "normal"
  | "attention"
  | "warning"
  | "risk"
  | "severe"
  | "closed";

/** 树展开层级 */
export type PerfStrategyTreeLevel = "strategy_only" | "strategy_level1" | "full";

/** 季度跟踪周期（旧库取值：q1-q4 + 全年） */
export type PerfTrackingQuarter = "q1" | "q2" | "q3" | "q4" | "year";

/** 一级策略最近一条跟踪摘要 */
export interface PerfTrackingBrief {
  period: string;
  quarter: PerfTrackingQuarter;
  progress_grade: PerfStrategyProgressGrade;
  progress_percent: number;
  risk_status: PerfStrategyRiskStatus;
  quarterly_target?: string | null;
  quarterly_actual?: string | null;
}

/** 二级策略承接部门（承接部门 / 对应签订经营合约部门） */
export interface PerfStrategyDeptRef {
  dept_id: number;
  dept_name: string;
  relation: "host" | "contract";
}

/** 二级策略绑定的 P3 正式指标引用（与合约引用契约同字段） */
export interface PerfStrategyIndexRef {
  id: number;
  uuid: string;
  version: number;
  code: string | null;
  name: string;
  usable: boolean;
}

/** 二级策略（承接层，旧库没有进度/风险字段）。`index` 与表格行号字段冲突，显式排除。 */
export interface PerfStrategyL2 extends Omit<BaseType, "index"> {
  index_id?: number | null;
  index?: PerfStrategyIndexRef | null;
  level1_id: number;
  /** 二级策略编号（如 L2-26-01） */
  code?: string | null;
  name: string;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
  /** 已同步的经营合约周期编码（如 ["26H1","26H2"]），按合约目标行实时统计 */
  synced_periods?: string[];
  dept_id?: number | null;
  dept_name?: string | null;
  depts?: PerfStrategyDeptRef[];
  measurement_dimension?: string | null;
  version?: number;
  sort_order?: number;
  status?: string;
}

/** 一级策略 */
export interface PerfStrategyL1 extends BaseType {
  measurement_dimension?: string | null;
  strategy_id: number;
  /** 一级策略编号（如 L1-26-01） */
  code?: string | null;
  name: string;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
  q1_progress_desc?: string | null;
  q2_progress_desc?: string | null;
  q3_progress_desc?: string | null;
  q4_progress_desc?: string | null;
  overall_progress: PerfStrategyProgressGrade;
  progress_grade: PerfStrategyProgressGrade;
  progress_percent: number;
  risk_status: PerfStrategyRiskStatus;
  owner_id?: number | null;
  owner_name?: string | null;
  leader_id?: number | null;
  leader_name?: string | null;
  reported?: boolean | null;
  latest_tracking?: PerfTrackingBrief | null;
  /** 下属二级策略数（按当前筛选口径）；分层懒加载时无需展开即可统计 */
  child_count?: number;
  children: PerfStrategyL2[];
  sort_order?: number;
  status?: string;
}

/** 战略主题（树根） */
export interface PerfStrategyNode extends BaseType {
  year?: number | null;
  /** 战略编号（如 S-26-01） */
  code?: string | null;
  name: string;
  theme?: string | null;
  overview?: string | null;
  leader_id?: number | null;
  leader_name?: string | null;
  progress_grade: PerfStrategyProgressGrade;
  progress_percent: number;
  risk_status: PerfStrategyRiskStatus;
  children: PerfStrategyL1[];
  sort_order?: number;
  status?: string;
}

/** 统计卡片 */
export interface PerfStrategyTreeQuery {
  year?: number;
  period?: string;
  quarter?: PerfTrackingQuarter;
  level?: PerfStrategyTreeLevel;
  strategy_owner?: string;
  level1_owner?: string;
  dept_name?: string;
  /** 维护页带出已停用记录以便重新启用 */
  include_inactive?: boolean;
}

/** 季度跟踪表的一行 */
export interface PerfStrategyTrackingItem extends BaseType {
  revision?: number | null;
  strategy_l1_id: number;
  strategy_l1_name: string;
  strategy_name?: string | null;
  strategy_target?: string | null;
  owner_name?: string | null;
  dept_id?: number | null;
  dept_name?: string | null;
  period: string;
  quarter: PerfTrackingQuarter;
  quarterly_target?: string | null;
  quarterly_actual?: string | null;
  progress_grade: PerfStrategyProgressGrade;
  progress_percent: number;
  risk_status: PerfStrategyRiskStatus;
  risk_description?: string | null;
  milestone_note?: string | null;
  recorded: boolean;
  editable: boolean;
  updated_by_name?: string | null;
  level2_count: number;
  index_bound_count: number;
}

export interface PerfStrategyTrackingQuery extends PageQuery {
  period: string;
  /** 省略时后端按仪表盘口径回落到本周期最近填报季度 */
  quarter?: PerfTrackingQuarter;
  dept_id?: number;
  /** 一级策略ID（历史对比按单条策略查询） */
  l1_id?: number;
  /** 主将姓名模糊筛选 */
  owner_name?: string;
  /** 风险状态评价；not_reported 表示未填报 */
  risk_status?: string;
  /** 关键词：策略 / 所属战略 / 主将 / 达成情况 */
  keyword?: string;
}

/** 季度监控统计卡：口径与列表一致（同周期、同筛选、同数据范围） */
export interface PerfStrategyTrackingStats {
  total: number;
  recorded: number;
  pending: number;
  normal: number;
  closed: number;
  attention: number;
  warning: number;
  risk: number;
  severe: number;
}

export interface PerfStrategyTrackingSaveItem {
  expected_revision?: number;
  strategy_l1_id: number;
  period: string;
  quarter: PerfTrackingQuarter;
  quarterly_target?: string | null;
  quarterly_actual?: string | null;
  progress_grade: PerfStrategyProgressGrade;
  progress_percent: number;
  risk_status: PerfStrategyRiskStatus;
  risk_description?: string | null;
  milestone_note?: string | null;
  dept_id?: number | null;
  dept_name?: string | null;
}

export interface PerfStrategyTrackingChange {
  field: keyof Pick<
    PerfStrategyTrackingItem,
    | "quarterly_target"
    | "quarterly_actual"
    | "progress_grade"
    | "progress_percent"
    | "risk_status"
    | "risk_description"
    | "milestone_note"
    | "dept_id"
    | "dept_name"
  >;
  before: string | number | null;
  after: string | number | null;
}

export interface PerfStrategyTrackingVersion {
  revision: number;
  snapshot: Pick<
    PerfStrategyTrackingItem,
    | "quarterly_target"
    | "quarterly_actual"
    | "progress_grade"
    | "progress_percent"
    | "risk_status"
    | "risk_description"
    | "milestone_note"
    | "dept_id"
    | "dept_name"
  >;
  changes: PerfStrategyTrackingChange[];
  updated_at: string;
  updated_by: number | null;
  updated_by_name?: string | null;
}

/** 战略支撑度记录（G1） */
export interface PerfStrategySupportItem extends BaseType {
  dept_id: number;
  dept_name: string;
  period: string;
  delivery_quality: number;
  delivery_timeliness: number;
  collaboration_smoothness: number;
  business_contract_cooperation: number;
  project_score_bonus: number;
  strategy_alignment_bonus: number;
  non_self_strategy_bonus: number;
  total_score: number;
  performance_bonus: number;
}

export interface PerfStrategySupportQuery extends PageQuery {
  period?: string;
  dept_id?: number;
  dept_name?: string;
}

export interface PerfStrategySupportSave {
  dept_id: number;
  period: string;
  delivery_quality: number;
  delivery_timeliness: number;
  collaboration_smoothness: number;
  business_contract_cooperation: number;
  project_score_bonus: number;
  strategy_alignment_bonus: number;
  non_self_strategy_bonus: number;
}

/** 承接部门下拉选项 */
export interface PerfStrategyDeptOption {
  value: number;
  label: string;
}

/** 人员下拉选项（战略主将 / 负责人 / 分管领导） */
export interface PerfStrategyUserOption {
  value: number;
  label: string;
  dept_name: string | null;
}

/** 合约模块引用的稳定二级策略契约（uuid + version） */
export interface PerfStrategyContractOption {
  year: number | null;
  index: {
    id: number;
    uuid: string;
    version: number;
    code: string | null;
    name: string;
    usable: boolean;
  } | null;
  id: number;
  uuid: string;
  name: string;
  level1_id: number;
  level1_name: string;
  annual_target?: string | null;
  measurement_dimension?: string | null;
  version: number;
  dept_names: string[];
}

/** 战略主题新建/修改 */
export interface PerfStrategySave {
  year?: number;
  code?: string | null;
  name?: string;
  theme?: string | null;
  overview?: string | null;
  leader_id?: number | null;
  sort_order?: number;
  status?: "active" | "inactive";
}

/** 一级策略新建/修改 */
export interface PerfStrategyL1Save {
  measurement_dimension?: string | null;
  strategy_id?: number;
  code?: string | null;
  name?: string;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
  q1_progress_desc?: string | null;
  q2_progress_desc?: string | null;
  q3_progress_desc?: string | null;
  q4_progress_desc?: string | null;
  overall_progress?: PerfStrategyProgressGrade;
  risk_status?: PerfStrategyRiskStatus;
  owner_id?: number | null;
  leader_id?: number | null;
  sort_order?: number;
  status?: "active" | "inactive";
}

/** 二级策略新建/修改（承接部门全量替换） */
export interface PerfStrategyL2Save {
  index_id?: number | null;
  level1_id?: number;
  code?: string | null;
  name?: string;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
  measurement_dimension?: string | null;
  host_dept_ids?: number[];
  contract_dept_ids?: number[];
  sort_order?: number;
  status?: "active" | "inactive";
}

export interface StrategyDashboardOptions {
  periods: string[];
  /** 当前维护年度；其余年度按历史归档展示 */
  current_period?: string | null;
  /** 当前考核周期所在年度；早于它的战略年度按历史归档只读 */
  current_year?: number | null;
  strategy_owners: string[];
  level1_owners: string[];
  depts: string[];
}

export interface StrategyMapPayload {
  period: string | null;
  quarter: PerfTrackingQuarter;
  options: StrategyDashboardOptions;
  tree: PerfStrategyNode[];
}

/** ==================== 年度生命周期：一键导入 / 复制上年 / 同步经营合约 ==================== */

export type StrategyImportSheet = "strategy" | "level1" | "level2";

/** 导入模板「公司战略」页签的一行（row 为 Excel 行号，含表头） */
export interface StrategyImportStrategyRow {
  row: number;
  code?: string | null;
  name?: string | null;
  leader_name?: string | null;
  year?: number | null;
  overview?: string | null;
}

/** 导入模板「一级策略」页签的一行 */
export interface StrategyImportL1Row {
  row: number;
  code?: string | null;
  name?: string | null;
  strategy_code?: string | null;
  owner_name?: string | null;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
}

/** 导入模板「二级策略」页签的一行 */
export interface StrategyImportL2Row {
  row: number;
  code?: string | null;
  indicator_code?: string | null;
  name?: string | null;
  level1_code?: string | null;
  dept_names: string[];
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
}

export interface StrategyImportPayload {
  year: number;
  strategies: StrategyImportStrategyRow[];
  level1: StrategyImportL1Row[];
  level2: StrategyImportL2Row[];
}

export interface StrategyImportRowResult {
  sheet: StrategyImportSheet;
  row: number;
  code?: string | null;
  name?: string | null;
  action: "create" | "update" | "error";
  message?: string | null;
}

export interface StrategyImportCheck {
  year: number;
  valid: boolean;
  rows: StrategyImportRowResult[];
}

export interface StrategyImportCounts {
  strategy: number;
  level1: number;
  level2: number;
}

export interface StrategyImportResult {
  year: number;
  created: StrategyImportCounts;
  updated: StrategyImportCounts;
}

export interface StrategyCloneResult {
  source_year: number;
  target_year: number;
  strategies: number;
  level1: number;
  level2: number;
}

export interface StrategySyncPeriodOption {
  period_code: string;
  name: string;
  half: "H1" | "H2";
}

export interface StrategySyncItem {
  strategy_l2_id: number;
  code?: string | null;
  indicator_code?: string | null;
  name: string;
  dept_id: number;
  dept_name: string;
  target_value?: string | null;
  action: "create" | "update" | "skip" | "blocked";
  message?: string | null;
}

export interface StrategySyncPreview {
  year: number;
  period_code: string;
  half: "H1" | "H2";
  rule: "q2_target" | "annual_target";
  total: number;
  dept_count: number;
  created: number;
  updated: number;
  skipped: number;
  blocked: number;
  items: StrategySyncItem[];
}

export interface StrategySyncResult {
  year: number;
  period_code: string;
  half: "H1" | "H2";
  created: number;
  updated: number;
  skipped: number;
}

const PerfStrategyAPI = {
  /** 战略三级树（仪表盘与地图共用）；传入 signal 时由调用方取消在途请求 */
  getTree(query: PerfStrategyTreeQuery = {}, signal?: AbortSignal) {
    return request<ApiResponse<PerfStrategyNode[]>>({
      url: `${API_PATH}/tree`,
      method: "get",
      params: query,
      signal,
    });
  },

  /** 策略管理页筛选项（周期 / 一级策略责任人 / 承接部门），不触发仪表盘统计 */
  getFilterOptions() {
    return request<ApiResponse<StrategyDashboardOptions>>({
      url: `${API_PATH}/filter-options`,
      method: "get",
    });
  },

  /** 若干一级策略下的二级策略（含承接部门与指标），按一级策略 ID 分组；树表格展开与指标关联弹窗按需加载 */
  getL2Children(
    level1Ids: number[],
    query: { include_inactive?: boolean; dept_name?: string } = {}
  ) {
    return request<ApiResponse<Record<string, PerfStrategyL2[]>>>({
      url: `${API_PATH}/l2/children`,
      method: "get",
      params: { level1_ids: level1Ids, ...query },
    });
  },

  /** 战略地图首屏：筛选选项 + 默认周期 + 完整树，单次往返 */
  getMap(query: PerfStrategyTreeQuery = {}) {
    return request<ApiResponse<StrategyMapPayload>>({
      url: `${API_PATH}/map`,
      method: "get",
      params: query,
    });
  },

  /** 跟踪表里真实出现过的周期 */
  getTrackingPeriods() {
    return request<ApiResponse<string[]>>({
      url: `${API_PATH}/tracking/periods`,
      method: "get",
    });
  },

  /** 季度跟踪分页列表 */
  listTracking(query: PerfStrategyTrackingQuery) {
    return request<ApiResponse<PageResult<PerfStrategyTrackingItem>>>({
      url: `${API_PATH}/tracking`,
      method: "get",
      params: query,
    });
  },

  /** 季度监控统计卡（全量口径，不受分页影响） */
  getTrackingStats(query: Omit<PerfStrategyTrackingQuery, "page_no" | "page_size">) {
    return request<ApiResponse<PerfStrategyTrackingStats>>({
      url: `${API_PATH}/tracking/stats`,
      method: "get",
      params: query,
    });
  },

  getTrackingHistory(id: number) {
    return request<ApiResponse<PerfStrategyTrackingVersion[]>>({
      url: `${API_PATH}/tracking/${id}/history`,
      method: "get",
    });
  },

  /** 批量保存季度跟踪（按 l1 + period + quarter UPSERT） */
  saveTracking(items: PerfStrategyTrackingSaveItem[]) {
    return request<ApiResponse<{ saved_count: number }>>({
      url: `${API_PATH}/tracking/save`,
      method: "post",
      data: { items },
    });
  },

  /** 战略支撑度列表（G1） */
  listSupport(query: PerfStrategySupportQuery) {
    return request<ApiResponse<PageResult<PerfStrategySupportItem>>>({
      url: `${API_PATH}/support/list`,
      method: "get",
      params: query,
    });
  },

  /** 承接部门选项（一级考核部门） */
  getDeptOptions() {
    return request<ApiResponse<PerfStrategyDeptOption[]>>({
      url: `${API_PATH}/dept-options`,
      method: "get",
    });
  },

  /** 人员选项（仅维护角色可查，与写入时的人员校验同口径） */
  getUserOptions() {
    return request<ApiResponse<PerfStrategyUserOption[]>>({
      url: `${API_PATH}/user-options`,
      method: "get",
    });
  },

  /** 部门可承接的二级策略（合约引用契约） */
  getContractOptions(deptId: number, scope?: { year?: number; period_id?: number }) {
    return request<ApiResponse<PerfStrategyContractOption[]>>({
      url: `${API_PATH}/options`,
      method: "get",
      params: { dept_id: deptId, ...scope },
    });
  },

  createStrategy(body: PerfStrategySave) {
    return request<ApiResponse<PerfStrategyNode>>({
      url: API_PATH,
      method: "post",
      data: body,
    });
  },

  updateStrategy(id: number, body: PerfStrategySave) {
    return request<ApiResponse<PerfStrategyNode>>({
      url: `${API_PATH}/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteStrategy(id: number) {
    return request<ApiResponse<{ deleted: number }>>({
      url: `${API_PATH}/${id}`,
      method: "delete",
    });
  },

  createL1(body: PerfStrategyL1Save) {
    return request<ApiResponse<PerfStrategyL1>>({
      url: `${API_PATH}/l1`,
      method: "post",
      data: body,
    });
  },

  updateL1(id: number, body: PerfStrategyL1Save) {
    return request<ApiResponse<PerfStrategyL1>>({
      url: `${API_PATH}/l1/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteL1(id: number) {
    return request<ApiResponse<{ deleted: number }>>({
      url: `${API_PATH}/l1/${id}`,
      method: "delete",
    });
  },

  createL2(body: PerfStrategyL2Save) {
    return request<ApiResponse<PerfStrategyL2>>({
      url: `${API_PATH}/l2`,
      method: "post",
      data: body,
    });
  },

  updateL2(id: number, body: PerfStrategyL2Save) {
    return request<ApiResponse<PerfStrategyL2>>({
      url: `${API_PATH}/l2/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteL2(id: number) {
    return request<ApiResponse<{ deleted: number }>>({
      url: `${API_PATH}/l2/${id}`,
      method: "delete",
    });
  },

  /** 年度策略导入校验预览（不写库） */
  checkImport(body: StrategyImportPayload) {
    return request<ApiResponse<StrategyImportCheck>>({
      url: `${API_PATH}/import/check`,
      method: "post",
      data: body,
    });
  },

  /** 一键导入年度策略（按编号新增或更新，单事务写入三表） */
  importStrategy(body: StrategyImportPayload) {
    return request<ApiResponse<StrategyImportResult>>({
      url: `${API_PATH}/import`,
      method: "post",
      data: body,
    });
  },

  /** 复制上一年度三层战略树初始化新年度 */
  cloneYear(body: { source_year: number; target_year: number }) {
    return request<ApiResponse<StrategyCloneResult>>({
      url: `${API_PATH}/clone-year`,
      method: "post",
      data: body,
    });
  },

  /** 年度内可同步的半年度合约周期 */
  getSyncPeriods(year: number) {
    return request<ApiResponse<StrategySyncPeriodOption[]>>({
      url: `${API_PATH}/sync-contracts/periods`,
      method: "get",
      params: { year },
    });
  },

  /** 同步战略指标至经营合约预览 */
  previewSyncContracts(year: number, periodCode: string) {
    return request<ApiResponse<StrategySyncPreview>>({
      url: `${API_PATH}/sync-contracts/preview`,
      method: "get",
      params: { year, period_code: periodCode },
    });
  },

  /** 同步战略指标至经营合约（幂等写入） */
  syncContracts(body: { year: number; period_code: string }) {
    return request<ApiResponse<StrategySyncResult>>({
      url: `${API_PATH}/sync-contracts`,
      method: "post",
      data: body,
    });
  },

  /** 录入/修改战略支撑度（按 dept + period UPSERT） */
  saveSupport(data: PerfStrategySupportSave) {
    return request<ApiResponse<PerfStrategySupportItem>>({
      url: `${API_PATH}/support/save`,
      method: "post",
      data,
    });
  },
};

export default PerfStrategyAPI;
