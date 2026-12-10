import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf/inbox";

/** 待办分类：待办 / 已办 / 我发起的 / 抄送我的 */
export type PerfInboxKind = "todo" | "done" | "initiated" | "cc";

export interface PerfInboxItem {
  key: string;
  biz_type: string;
  biz_type_label: string;
  biz_id: number;
  instance_id?: number | null;
  task_id?: number | null;
  title: string;
  period_id?: number | null;
  period_code?: string | null;
  dept_id?: number | null;
  dept_name?: string | null;
  status: string;
  status_label: string;
  node_label?: string | null;
  submitter_id?: number | null;
  submitter_name?: string | null;
  submitted_at?: string | null;
  acted_at?: string | null;
  round_no: number;
  total_rounds?: number | null;
  detail_path?: string | null;
}

export interface PerfInboxQuery extends PageQuery {
  flow_type?: string;
  keyword?: string;
  period_id?: number;
  dept_id?: number;
  status?: string;
  start_time?: string;
  end_time?: string;
}

export interface PerfInboxStatusOption {
  value: string;
  label: string;
}

export interface PerfInboxFlowMeta {
  biz_type: string;
  label: string;
  detail_path?: string | null;
  statuses: PerfInboxStatusOption[];
}

export interface PerfInboxMeta {
  flows: PerfInboxFlowMeta[];
  kinds: { value: PerfInboxKind; label: string }[];
}

export interface PerfInboxCounts {
  todo: number;
  done: number;
  initiated: number;
  cc: number;
}

export interface PerfInboxDeptOption {
  id: number;
  name: string;
}

export interface PerfApprovalNotification {
  id: number;
  title: string;
  node_name: string;
  role_code: string | null;
  biz_type: string;
  biz_id: number;
  instance_id: number | null;
  task_id?: number | null;
  /** 目标制定段位提交通知据此跳转到对应部门/周期 */
  dept_id?: number | null;
  period_id?: number | null;
  created_at: string;
}

export interface PerfInboxSummaryField {
  label: string;
  value: string;
}

export interface PerfInboxActiveNode {
  node_key?: string | null;
  node_name?: string | null;
  node_type?: string | null;
  approve_mode?: string | null;
  status?: string | null;
  branch_key?: string | null;
  entered_at?: string | null;
  handlers: string[];
}

export interface PerfInboxTimelineEntry {
  round_no: number;
  node_key?: string | null;
  node_name?: string | null;
  action: string;
  action_label: string;
  operator_id?: number | null;
  operator_name?: string | null;
  comment?: string | null;
  acted_at?: string | null;
  state: "done" | "current" | "rejected";
  branch_key?: string | null;
}

export interface PerfInboxAction {
  action: string;
  label: string;
  enabled: boolean;
  reason?: string | null;
}

export interface PerfInboxDetail {
  item: PerfInboxItem;
  actionable_contract?: boolean;
  contract_task_id?: number | null;
  definition_name?: string | null;
  summary: PerfInboxSummaryField[];
  active_nodes: PerfInboxActiveNode[];
  timeline: PerfInboxTimelineEntry[];
  actions: PerfInboxAction[];
}

const PerfInboxAPI = {
  approvalNotifications() {
    return request<ApiResponse<{ unread: number; items: PerfApprovalNotification[] }>>({
      url: `${API_PATH}/approval-notifications`,
      method: "get",
      showErrorMessage: false,
    } as ExtendedRequestConfig);
  },

  markApprovalNotificationRead(id: number) {
    return request<ApiResponse<null>>({
      url: `${API_PATH}/approval-notifications/${id}/read`,
      method: "post",
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  list(kind: PerfInboxKind, query: PerfInboxQuery) {
    return request<ApiResponse<PageResult<PerfInboxItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: { kind, ...query },
    });
  },

  detail(
    params: {
      biz_type: string;
      biz_id: number;
      instance_id?: number | null;
      task_id?: number | null;
    },
    showErrorMessage = true
  ) {
    return request<ApiResponse<PerfInboxDetail>>({
      url: `${API_PATH}/detail`,
      method: "get",
      params,
      showErrorMessage,
    } as ExtendedRequestConfig);
  },

  counts() {
    return request<ApiResponse<PerfInboxCounts>>({
      url: `${API_PATH}/counts`,
      method: "get",
    });
  },

  notificationRevision() {
    return request<ApiResponse<number>>({
      url: `${API_PATH}/notification-revision`,
      method: "get",
      showErrorMessage: false,
    } as ExtendedRequestConfig);
  },

  meta() {
    return request<ApiResponse<PerfInboxMeta>>({
      url: `${API_PATH}/meta`,
      method: "get",
    });
  },

  deptOptions(kind: PerfInboxKind) {
    return request<ApiResponse<PerfInboxDeptOption[]>>({
      url: `${API_PATH}/dept-options`,
      method: "get",
      params: { kind },
    });
  },
};

export default PerfInboxAPI;
