import { request } from "@utils";

const API_PATH = "/perf/audit";

/**
 * 业务审计后端就绪开关。
 *
 * 后端已落地 `biz_audit_log`（看板 §6.4 缺口 G5：`sys_operation_log` 只有 HTTP 层字段，
 * 承载不了 before/after 与模拟身份）并暴露 `/perf/audit`，页面按真实接口工作。
 */
export const PERF_AUDIT_API_READY: boolean = true;

/** 操作类型（与 backend/perf/constants.py 一致） */
export type AuditOperationType =
  | "create"
  | "update"
  | "delete"
  | "submit"
  | "approve"
  | "reject"
  | "sign"
  | "switch_identity"
  | "export";

/** 操作结果 */
export type AuditResult = "success" | "failed";

/** 业务模块（旧系统 9 项筛选口径） */
export type AuditOperationModule =
  | "contract"
  | "review"
  | "summary"
  | "index"
  | "demand"
  | "org"
  | "permission"
  | "auth"
  | "system"
  | "strategy";

/** 业务审计行：before/after 是行级快照，不是 HTTP 请求体 */
export interface PerfAuditItem extends BaseType {
  operator_id?: number | null;
  operator_name?: string;
  operation_module?: AuditOperationModule;
  operation_type?: AuditOperationType;
  target_type?: string | null;
  target_id?: string | null;
  target_name?: string | null;
  change_summary?: string | null;
  before_data?: Record<string, unknown> | null;
  after_data?: Record<string, unknown> | null;
  result?: AuditResult;
  error_message?: string | null;
  operated_time?: string;
  simulated_id?: number | null;
  simulated_name?: string | null;
}

export interface PerfAuditQuery extends PageQuery {
  /** 排序 JSON 字符串，如 [{"operated_time":"desc"}] */
  order_by?: string;
  operation_module?: AuditOperationModule;
  operation_type?: AuditOperationType;
  operator_name?: string;
  result?: AuditResult;
  /** 操作时间起（ISO 8601，带时区） */
  start_time?: string;
  /** 操作时间止（ISO 8601，带时区） */
  end_time?: string;
}

const PerfAuditAPI = {
  listAudit(query: PerfAuditQuery) {
    return request<ApiResponse<PageResult<PerfAuditItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  /** 按当前筛选条件导出 xlsx（后端 query 参数，不是 body） */
  exportAudit(query: Partial<PerfAuditQuery>) {
    return request<Blob>({
      url: `${API_PATH}/export`,
      method: "post",
      params: query,
      responseType: "blob",
    });
  },
};

export default PerfAuditAPI;
