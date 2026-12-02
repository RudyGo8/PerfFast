import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf";

/** 绩效流程阶段状态 */
export type PerfDashboardProcessStatus = "done" | "current" | "pending";

/** 欢迎区：当前登录人、角色、部门与考核周期 */
export interface PerfDashboardWelcome {
  name: string;
  role_names: string[];
  dept_name: string;
  period_code: string;
  period_name: string;
}

/** 待办条目 */
export interface PerfDashboardTodoItem {
  type: string;
  title: string;
  biz_id: number;
  path: string;
  deadline: string | null;
}

/** 待办列表：total 为未截断总数 */
export interface PerfDashboardTodos {
  total: number;
  items: PerfDashboardTodoItem[];
}

export interface WorkbenchCount {
  name: string;
  value: number;
}

/** 近期排期 */
export interface WorkbenchScheduleItem {
  id: number;
  phase: string;
  task_name: string;
  status: string;
  start_date: string | null;
  end_date: string | null;
  owner_role: string | null;
}

/** 我的合约列表项 */
export interface WorkbenchContractItem {
  id: number;
  dept_name: string;
  approval_status: string;
  sign_status: string;
  signed_time: string | null;
  updated_time: string | null;
}

/** 管理员端四张卡片的分子/分母；比率由前端计算 */
export interface WorkbenchSummary {
  assessment_departments: number | null;
  contract_targets: number | null;
  contracts: number | null;
  signed_contracts: number | null;
  completed_assessments: number | null;
}

export interface WorkbenchAdminStats {
  summary: WorkbenchSummary | null;
  dept_types: WorkbenchCount[] | null;
  target_types: WorkbenchCount[] | null;
  dept_systems: WorkbenchCount[] | null;
  signed_by_day: WorkbenchCount[] | null;
  upcoming_schedule: WorkbenchScheduleItem[] | null;
  pending_contract_approvals: number | null;
  overdue_schedule: number | null;
  rejected_reviews: number | null;
}

export interface WorkbenchPersonalStats {
  contracts: number | null;
  pending_sign: number | null;
  pending_evaluation: number | null;
  attainment: WorkbenchCount[] | null;
  attainment_history: WorkbenchCount[] | null;
  contract_items: WorkbenchContractItem[] | null;
  upcoming_schedule: WorkbenchScheduleItem[] | null;
}

export interface WorkbenchCycleStage {
  code: string;
  name: string;
  status: PerfDashboardProcessStatus;
  deadline: string | null;
  available: boolean;
}

export interface WorkbenchDetails {
  audience: "admin" | "personal";
  cycle: WorkbenchCycleStage[];
  departments: string[];
  admin: WorkbenchAdminStats | null;
  personal: WorkbenchPersonalStats | null;
}

/** 工作台聚合数据 */
export interface PerfDashboard {
  welcome: PerfDashboardWelcome;
  todos: PerfDashboardTodos;
  workbench: WorkbenchDetails;
}

const PerfDashboardAPI = {
  getDashboard() {
    return request<ApiResponse<PerfDashboard>>({
      url: `${API_PATH}/dashboard`,
      showErrorMessage: false,
      method: "get",
    } as ExtendedRequestConfig);
  },

  getTodos(limit = 20) {
    return request<ApiResponse<PerfDashboardTodos>>({
      url: `${API_PATH}/todos`,
      showErrorMessage: false,
      method: "get",
      params: { limit },
    } as ExtendedRequestConfig);
  },
};

export default PerfDashboardAPI;
