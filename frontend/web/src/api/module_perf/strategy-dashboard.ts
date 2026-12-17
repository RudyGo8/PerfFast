import { request } from "@utils";
import type {
  PerfStrategyProgressGrade,
  PerfTrackingQuarter,
  StrategyDashboardOptions,
} from "./strategy";

const API_PATH = "/perf/strategy";

/** 仪表盘展示口径 6 态风险状态（P4.1 1215 V2 原型） */
export type StrategyDashboardRiskState =
  | "normal"
  | "attention"
  | "warning"
  | "risk"
  | "severe"
  | "closed"
  | "unreported";

export interface StrategyDashboardParams {
  period?: string;
  /** `year` 表示全年度模式（默认） */
  quarter?: PerfTrackingQuarter;
  dept_name?: string;
  include_options?: boolean;
}

export interface StrategyDashboardSummary {
  total: number;
  reported: number;
  unreported: number;
  avg_progress: number;
  green: number;
  yellow: number;
  red: number;
  contract_total: number;
  contract_linked: number;
}

export interface StrategyDashboardStrategy {
  id: number;
  code: string | null;
  name: string;
  chief: string | null;
}

export interface StrategyDashboardSnapshot {
  /** 快照来源季度（全年度模式标注） */
  quarter: PerfTrackingQuarter | null;
  recorded: boolean;
  percent: number | null;
  grade: PerfStrategyProgressGrade | null;
  risk: StrategyDashboardRiskState;
  actual: string | null;
  risk_note: string | null;
}

export interface StrategyDashboardTrack extends StrategyDashboardSnapshot {
  quarter: PerfTrackingQuarter;
  quarterly_target: string | null;
}

export interface StrategyDashboardL1 {
  id: number;
  code: string | null;
  name: string;
  strategy_id: number;
  strategy_name: string;
  chief: string | null;
  annual_target: string | null;
  q1_target: string | null;
  q2_target: string | null;
  q3_target: string | null;
  q4_target: string | null;
  snapshot: StrategyDashboardSnapshot;
  quarters: StrategyDashboardTrack[];
}

export interface StrategyDashboardL2 {
  id: number;
  level1_id: number;
  name: string;
  org: string | null;
  target: string | null;
  contracted: boolean;
  period: string | null;
}

export interface StrategyDashboardData {
  period: string | null;
  quarter: PerfTrackingQuarter;
  summary: StrategyDashboardSummary;
  strategies: StrategyDashboardStrategy[];
  level1: StrategyDashboardL1[];
  level2: StrategyDashboardL2[];
  options: StrategyDashboardOptions | null;
}

const PerfStrategyDashboardAPI = {
  getDashboard(params: StrategyDashboardParams) {
    return request<ApiResponse<StrategyDashboardData>>({
      url: `${API_PATH}/dashboard`,
      method: "get",
      params,
    });
  },
  /** 导出战略执行简报（仅系统管理员，后端校验并写审计） */
  exportBrief(params: StrategyDashboardParams) {
    return request<Blob>({
      url: `${API_PATH}/dashboard/export`,
      method: "get",
      params,
      responseType: "blob",
    });
  },
};

export default PerfStrategyDashboardAPI;
