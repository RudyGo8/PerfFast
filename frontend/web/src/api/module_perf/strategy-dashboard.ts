import { request } from "@utils";
import type { PerfTrackingQuarter, StrategyDashboardOptions } from "./strategy";

const API_PATH = "/perf/strategy";

/**
 * 战略仪表盘（P4.1 原型）：按季度时间基准计算一级策略健康灯态，
 * 汇总平均达成进度、合约承接率、部门支撑进度与异常预警清单。
 */
export type StrategyHealthLight = "green" | "yellow" | "red" | "unreported";

export interface StrategyAlertThresholds {
  /** 黄灯滞后阈值（落后季度时间基准的百分点） */
  yellow: number;
  /** 红灯滞后阈值 */
  red: number;
}

export interface StrategyDashboardParams {
  period?: string;
  quarter?: PerfTrackingQuarter;
  dept_name?: string;
  include_options?: boolean;
}

export interface StrategyDashboardSummary {
  /** 一级策略总数（当前筛选口径） */
  total: number;
  /** 已填报季度进度的条数 */
  reported: number;
  /** 未填报条数 */
  unreported: number;
  /** 已填报策略的平均达成进度（0-100 整数） */
  avg_progress: number;
  green: number;
  yellow: number;
  red: number;
  /** 二级策略总数 */
  contract_total: number;
  /** 已明确承接部门的二级策略数 */
  contract_linked: number;
}

export interface StrategyDashboardDept {
  dept: string;
  total: number;
  green: number;
  yellow: number;
  red: number;
  unreported: number;
  avg_progress: number;
}

export interface StrategyDashboardQuarter {
  quarter: PerfTrackingQuarter;
  percent: number | null;
  light: StrategyHealthLight;
  /** 本季度达成情况 */
  actual: string | null;
  /** 风险应对说明 */
  risk: string | null;
}

export interface StrategyDashboardItem {
  id: number;
  code: string | null;
  name: string;
  strategy_name: string;
  dept: string;
  /** 分管 EMT（一级策略主将的分管领导） */
  emt: string | null;
  owner_name: string | null;
  percent: number | null;
  light: StrategyHealthLight;
  /** 当前季度进度 - 时间基准（百分点） */
  lag: number | null;
  actual: string | null;
  risk: string | null;
  l2_total: number;
  l2_linked: number;
  quarters: StrategyDashboardQuarter[];
}

export interface StrategyDashboardData {
  period: string | null;
  quarter: PerfTrackingQuarter;
  /** 季度时间基准：Q1 25 / Q2 50 / Q3 75 / Q4 100；全年为 100 */
  benchmark: number;
  thresholds: StrategyAlertThresholds;
  summary: StrategyDashboardSummary;
  depts: StrategyDashboardDept[];
  rows: StrategyDashboardItem[];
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
  getAlertConfig() {
    return request<ApiResponse<StrategyAlertThresholds>>({
      url: `${API_PATH}/alert-config`,
      method: "get",
    });
  },
  saveAlertConfig(data: StrategyAlertThresholds) {
    return request<ApiResponse<StrategyAlertThresholds>>({
      url: `${API_PATH}/alert-config`,
      method: "put",
      data,
    });
  },
};

export default PerfStrategyDashboardAPI;
