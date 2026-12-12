import { request } from "@utils";

const API_PATH = "/perf/schedule/stage";

/** 阶段状态：未开启 / 进行中 / 已结束 */
export type StageStatus = "not_started" | "active" | "closed";

/** 一键发起类型：编制 / 签约 / 考核 */
export type StageLaunchKind = "draft" | "sign" | "eval";

/** 考核周期的一个阶段（排期 + 门禁开关 + 催办规则 + 实时进度） */
export interface PerfStageItem extends BaseType {
  period_id: number;
  stage_code: string;
  seq: number;
  name: string;
  module: string;
  start_date?: string | null;
  end_date?: string | null;
  status: StageStatus;
  enabled: boolean;
  notify_roles: string;
  auto_remind: boolean;
  overdue_days: number;
  remind_time: string;
  message_template?: string | null;
  launched_at?: string | null;
  /** 已完成部门数 / 覆盖考核部门数 / 进度百分比（按业务表实时统计） */
  done: number;
  total: number;
  rate: number;
}

/** 阶段控制台总览：周期信息 + 顶部统计 + 7 阶段排期 */
export interface PerfStageOverview {
  period_id: number;
  period_code: string;
  period_name: string;
  period_type: string;
  start_date?: string | null;
  end_date?: string | null;
  is_current: boolean;
  dept_total: number;
  signed_count: number;
  enabled_count: number;
  remind_count: number;
  active_names: string[];
  stages: PerfStageItem[];
}

export interface PerfStageUpdateForm {
  start_date?: string | null;
  end_date?: string | null;
  status: StageStatus;
}

export interface PerfStageRuleForm {
  auto_remind: boolean;
  overdue_days: number;
  remind_time: string;
  message_template?: string | null;
}

/** 一键发起的校验结论 / 执行结果 */
export interface PerfStageLaunchResult {
  kind: StageLaunchKind;
  stage_code: string;
  check: string;
  target: string;
  affected: number;
  dept_names: string[];
  dry_run: boolean;
  launched_at?: string | null;
}

/** 通知与催办留痕 */
export interface PerfStageNotifyLog {
  id: number;
  stage_code: string;
  action_type: string;
  title: string;
  target: string;
  summary: string;
  operator_name: string;
  operated_at?: string | null;
}

const PerfScheduleAPI = {
  getOverview(period_id: number) {
    return request<ApiResponse<PerfStageOverview>>({
      url: `${API_PATH}/overview`,
      method: "get",
      params: { period_id },
    });
  },

  updateStage(id: number, body: PerfStageUpdateForm) {
    return request<ApiResponse<PerfStageItem>>({
      url: `${API_PATH}/${id}`,
      method: "put",
      data: body,
    });
  },

  switchStage(id: number, enabled: boolean) {
    return request<ApiResponse<PerfStageItem>>({
      url: `${API_PATH}/${id}/switch`,
      method: "patch",
      data: { enabled },
    });
  },

  updateRule(id: number, body: PerfStageRuleForm) {
    return request<ApiResponse<PerfStageItem>>({
      url: `${API_PATH}/${id}/rule`,
      method: "put",
      data: body,
    });
  },

  /** 立即催办（飞书推送按现有口径为模拟，只留痕） */
  remindStage(id: number) {
    return request<ApiResponse<PerfStageNotifyLog>>({
      url: `${API_PATH}/${id}/remind`,
      method: "post",
    });
  },

  getLogs(period_id: number, stage_code?: string) {
    return request<ApiResponse<PerfStageNotifyLog[]>>({
      url: `${API_PATH}/logs`,
      method: "get",
      params: { period_id, stage_code },
    });
  },

  /** 一键发起；dry_run=true 只回校验结论 */
  launch(body: { period_id: number; kind: StageLaunchKind; note?: string; dry_run?: boolean }) {
    return request<ApiResponse<PerfStageLaunchResult>>({
      url: `${API_PATH}/launch`,
      method: "post",
      data: body,
    });
  },
};

export default PerfScheduleAPI;
