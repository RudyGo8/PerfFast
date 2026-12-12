import { request } from "@utils";
import type { EditorAuthModule } from "@/api/module_perf/types";

const API_PATH = "/perf/editor-auth";

/** 授权方式：custom 自定义权限 / inherit 同被考核人编辑权限 */
export type EditorAuthMode = "custom" | "inherit";

/** 授权状态：0 生效 / 1 手动停用 / 2 调岗或离职自动失效 */
export type EditorAuthStatus = 0 | 1 | 2;

/** 一条授权（部门 × 辅助编辑者 × 周期），模块以标签列出 */
export interface EditorAuthGrant {
  ids: number[];
  dept_id: number;
  dept_name: string;
  assessed_name?: string | null;
  user_id: number;
  user_name: string;
  username: string;
  period_id?: number | null;
  period_name?: string | null;
  modules: EditorAuthModule[];
  mode: EditorAuthMode;
  custom_perms: string[];
  status: EditorAuthStatus;
  granted_by_name?: string | null;
  updated_time?: string | null;
}

export interface EditorAuthQuery extends PageQuery {
  dept_id?: number;
  module?: EditorAuthModule;
  mode?: EditorAuthMode;
  status?: EditorAuthStatus;
  keyword?: string;
}

export interface EditorAuthStats {
  active: number;
  assistants: number;
  disabled: number;
  revoked: number;
}

export interface EditorAuthOptions {
  /** 全部可编辑权限类型 */
  perm_options: string[];
  /** 授权人本人已有权限（可转授范围） */
  own_perms: string[];
}

export interface EditorAuthHistory {
  id: number;
  operation_type: string;
  operator_name: string;
  operated_at?: string | null;
  summary?: string | null;
}

export interface EditorAuthPeriodOption {
  id: number;
  name: string;
}

export interface EditorAuthCreatePayload {
  dept_id: number;
  user_ids: number[];
  modules: EditorAuthModule[];
  period_id?: number;
  mode: EditorAuthMode;
  custom_perms: string[];
}

export interface EditorAuthUpdatePayload {
  dept_id: number;
  user_id: number;
  period_id?: number | null;
  modules: EditorAuthModule[];
  mode: EditorAuthMode;
  custom_perms: string[];
  status: 0 | 1;
}

const PerfEditorAuthAPI = {
  listEditorAuth(query: EditorAuthQuery) {
    return request<ApiResponse<PageResult<EditorAuthGrant>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  getStats() {
    return request<ApiResponse<EditorAuthStats>>({
      url: `${API_PATH}/stats`,
      method: "get",
    });
  },

  listPeriods() {
    return request<ApiResponse<EditorAuthPeriodOption[]>>({
      url: `${API_PATH}/periods`,
      method: "get",
    });
  },

  getOptions() {
    return request<ApiResponse<EditorAuthOptions>>({
      url: `${API_PATH}/options`,
      method: "get",
    });
  },

  getHistory(dept_id: number, user_id: number, period_id?: number | null) {
    return request<ApiResponse<EditorAuthHistory[]>>({
      url: `${API_PATH}/history`,
      method: "get",
      params: { dept_id, user_id, period_id: period_id ?? undefined },
    });
  },

  createEditorAuth(body: EditorAuthCreatePayload) {
    return request<ApiResponse<{ created: number; activated: number; skipped: number }>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateEditorAuth(body: EditorAuthUpdatePayload) {
    return request<ApiResponse<EditorAuthGrant>>({
      url: `${API_PATH}/update`,
      method: "put",
      data: body,
    });
  },

  /** 批量切换授权状态：停用 / 重新启用 / 调岗失效 */
  setStatus(ids: number[], status: EditorAuthStatus, reason?: string) {
    return request<ApiResponse<number>>({
      url: `${API_PATH}/status`,
      method: "patch",
      data: { ids, status, reason },
    });
  },

  /** 调岗/离职校验：账号已停用或离职的辅助编辑者，其授权立即失效 */
  checkInvalid() {
    return request<ApiResponse<{ revoked: number }>>({
      url: `${API_PATH}/check-invalid`,
      method: "post",
    });
  },
};

export default PerfEditorAuthAPI;
