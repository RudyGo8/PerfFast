import { request } from "@utils";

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

/** 工作台聚合数据 */
export interface PerfDashboard {
  welcome: PerfDashboardWelcome;
  kpis: PerfDashboardKpi[];
  quick_links: PerfDashboardQuickLink[];
  todos: PerfDashboardTodos;
  process: PerfDashboardProcessStage[];
}

const PerfDashboardAPI = {
  getDashboard() {
    return request<ApiResponse<PerfDashboard>>({
      url: `${API_PATH}/dashboard`,
      method: "get",
    });
  },

  getTodos(limit = 20) {
    return request<ApiResponse<PerfDashboardTodos>>({
      url: `${API_PATH}/todos`,
      method: "get",
      params: { limit },
    });
  },
};

export default PerfDashboardAPI;
