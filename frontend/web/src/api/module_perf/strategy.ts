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
  name: string;
  annual_target?: string | null;
  q1_target?: string | null;
  q2_target?: string | null;
  q3_target?: string | null;
  q4_target?: string | null;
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
export interface PerfStrategyStats {
  strategy_count: number;
  level1_count: number;
  level2_count: number;
  owner_count: number;
}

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

export type StrategyDashboardState = PerfStrategyRiskStatus | "not_reported";
export type StrategyDashboardFilterState = StrategyDashboardState | "at_risk" | "no_owner";
export type StrategyDashboardNodeLevel = "theme" | "l1" | "l2";

export interface StrategyDashboardQuery extends PerfStrategyTreeQuery {
  state?: StrategyDashboardFilterState;
  include_options?: boolean;
}

export interface StrategyDashboardRow {
  id: number;
  level: StrategyDashboardNodeLevel;
  name: string;
  owner_name: string | null;
  dept_name: string | null;
  child_count: number;
  progress_percent: number | null;
  state: StrategyDashboardState | null;
  summary: string | null;
}

export interface StrategyDashboardDetail extends StrategyDashboardRow {
  annual_target: string | null;
  quarterly_target: string | null;
  quarterly_actual: string | null;
  risk_description: string | null;
  milestone_note: string | null;
  measurement_dimension: string | null;
  progress_grade: PerfStrategyProgressGrade | null;
}

export interface StrategyDashboardOptions {
  periods: string[];
  strategy_owners: string[];
  level1_owners: string[];
  depts: string[];
}

export interface StrategyDashboard {
  period: string | null;
  quarter: PerfTrackingQuarter;
  stats: PerfStrategyStats;
  states: Partial<Record<StrategyDashboardState, number>>;
  unassigned: number;
  themes: { id: number; name: string; total: number; reported: number; completed: number }[];
  trend: { quarter: PerfTrackingQuarter; reported: number; completed: number }[];
  roots: StrategyDashboardRow[];
  options: StrategyDashboardOptions | null;
}

export interface StrategyMapPayload {
  period: string | null;
  quarter: PerfTrackingQuarter;
  options: StrategyDashboardOptions;
  tree: PerfStrategyNode[];
}

const PerfStrategyAPI = {
  getDashboard(params: StrategyDashboardQuery) {
    return request<ApiResponse<StrategyDashboard>>({
      url: `${API_PATH}/dashboard`,
      method: "get",
      params,
    });
  },

  getDashboardChildren(
    level: StrategyDashboardNodeLevel,
    id: number,
    params: StrategyDashboardQuery
  ) {
    return request<ApiResponse<StrategyDashboardRow[]>>({
      url: `${API_PATH}/dashboard/children/${level}/${id}`,
      method: "get",
      params,
    });
  },

  getDashboardDetail(
    level: StrategyDashboardNodeLevel,
    id: number,
    params: StrategyDashboardQuery
  ) {
    return request<ApiResponse<StrategyDashboardDetail>>({
      url: `${API_PATH}/dashboard/detail/${level}/${id}`,
      method: "get",
      params,
    });
  },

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

  /** 统计卡片 */
  getStats(year?: number) {
    return request<ApiResponse<PerfStrategyStats>>({
      url: `${API_PATH}/stats`,
      method: "get",
      params: { year },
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
