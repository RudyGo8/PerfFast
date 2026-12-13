import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf";

/** KPI 数据状态：ok=真实值；not_implemented=数据源未上线，value 为 null */
export type PerfDashboardKpiState = "ok" | "not_implemented";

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

/** KPI 卡片 */
export interface PerfDashboardKpi {
  key: string;
  label: string;
  value: number | null;
  unit: string;
  state: PerfDashboardKpiState;
}

/** 快捷入口（后端已按权限过滤） */
export interface PerfDashboardQuickLink {
  title: string;
  path: string;
  perm: string;
}

/** 待办条目 */
export interface PerfDashboardTodoItem {
  type: string;
  title: string;
  biz_id: number;
  path: string;
  deadline: string | null;
  biz_type_label?: string;
  dept_name?: string;
  status_label?: string;
  submitted_at?: string | null;
  /** approval=审批引擎待我审批；other=业务表投影的其他待办 */
  category: "approval" | "other";
}

/** 待办列表：total 为未截断总数 */
export interface PerfDashboardTodos {
  total: number;
  items: PerfDashboardTodoItem[];
}

/** 绩效流程阶段 */
export interface PerfDashboardProcessStage {
  code: string;
  name: string;
  status: PerfDashboardProcessStatus;
}

export interface WorkbenchCount {
  name: string;
  value: number;
}

export interface WorkbenchAdminStats {
  contract_status: WorkbenchCount[] | null;
  target_types: WorkbenchCount[] | null;
  dept_signing: { dept_id: number; name: string; signed: number; total: number }[] | null;
  signed_by_day: WorkbenchCount[] | null;
  score_status: WorkbenchCount[] | null;
  pending_contract_approvals: number | null;
  overdue_schedule: number | null;
  /** 评价完成率口径：本周期纳入统计的部门数 / 其中已生效的部门数 */
  evaluation_total: number | null;
  evaluation_effective: number | null;
}

export interface WorkbenchPersonalStats {
  contracts: number | null;
  pending_sign: number | null;
  pending_evaluation: number | null;
  attainment: WorkbenchCount[] | null;
  attainment_history: WorkbenchCount[] | null;
}

export interface WorkbenchDetails {
  audience: "admin" | "personal";
  cycle: (PerfDashboardProcessStage & {
    deadline: string | null;
    available: boolean;
    overdue?: boolean;
    completed_count?: number;
    total_count?: number;
  })[];
  departments: string[];
  admin: WorkbenchAdminStats | null;
  personal: WorkbenchPersonalStats | null;
}

/** 工作台聚合数据 */
export interface PerfDashboard {
  welcome: PerfDashboardWelcome;
  brief?: string;
  kpis: PerfDashboardKpi[];
  quick_links: PerfDashboardQuickLink[];
  todos: PerfDashboardTodos;
  process: PerfDashboardProcessStage[];
  workbench?: WorkbenchDetails | null;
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
