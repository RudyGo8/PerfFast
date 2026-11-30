import { request } from "@utils";
import type { PerfRoleCode } from "@/api/module_perf/types";

const API_PATH = "/perf/user";

/** 绩效用户（sys_user + 业务角色） */
export interface PerfUserItem extends BaseType {
  username?: string;
  name?: string;
  /** 工号（sys_user 无该列时后端回落到 username） */
  employee_no?: string;
  dept_id?: number;
  dept_name?: string;
  status?: number;
  role_codes?: PerfRoleCode[];
  role_names?: string[];
}

export interface PerfUserQuery extends PageQuery {
  name?: string;
  employee_no?: string;
  dept_id?: number;
  status?: number;
  role_code?: PerfRoleCode;
}

/** 单个角色的授予结果（含部门作用域） */
export interface PerfUserRoleGrant {
  role_id?: number;
  role_code?: PerfRoleCode;
  role_name?: string;
  dept_ids?: number[];
}

/** 角色授予全量替换入参 */
export interface PerfUserRolePayload {
  roles: Array<{ role_id: number; dept_ids: number[] }>;
}

export interface PerfUserStatusPayload {
  ids: number[];
  status: number;
}

const PerfUserAPI = {
  listUser(query: PerfUserQuery) {
    return request<ApiResponse<PageResult<PerfUserItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detailUser(id: number) {
    return request<ApiResponse<PerfUserItem>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  getUserRoles(id: number) {
    return request<ApiResponse<PerfUserRoleGrant[]>>({
      url: `${API_PATH}/roles/${id}`,
      method: "get",
    });
  },

  updateUserRoles(id: number, body: PerfUserRolePayload) {
    return request<ApiResponse>({
      url: `${API_PATH}/roles/${id}`,
      method: "put",
      data: body,
    });
  },

  updateUserStatus(body: PerfUserStatusPayload) {
    return request<ApiResponse>({
      url: `${API_PATH}/status`,
      method: "patch",
      data: body,
    });
  },
};

export default PerfUserAPI;
