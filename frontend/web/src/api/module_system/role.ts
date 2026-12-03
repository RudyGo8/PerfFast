import { request } from "@utils";
import { PERF_ROLE_CODES, type PerfRoleCode } from "@/api/module_perf/types";

const API_PATH = "/system/role";

const RoleAPI = {
  listRole(query?: TablePageQuery) {
    return request<ApiResponse<PageResult<RoleTable>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detailRole(query: number) {
    return request<ApiResponse<RoleTable>>({
      url: `${API_PATH}/detail/${query}`,
      method: "get",
    });
  },

  createRole(body: RoleForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateRole(id: number, body: RoleForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteRole(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  batchRole(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/status/batch`,
      method: "patch",
      data: body,
    });
  },

  setPermission(body: permissionDataType) {
    return request<ApiResponse>({
      url: `${API_PATH}/permission`,
      method: "put",
      data: body,
    });
  },

  exportRole(query: TablePageQuery) {
    return request<Blob>({
      url: `${API_PATH}/export`,
      method: "post",
      data: query,
      responseType: "blob",
    });
  },

  getRoleOptions() {
    return request<ApiResponse<RoleOption[]>>({
      url: `${API_PATH}/options`,
      method: "get",
    });
  },
};

export default RoleAPI;

export interface TablePageQuery extends PageQuery, UserByQueryParams {
  name?: string;
  code?: string;
  status?: number;
}

export type RoleCategory = "system" | "business";

/** 角色类型：系统 / 周期责任 / 固定职能 / 委托 */
export type RoleType = "system" | "period" | "function" | "delegated";

export const CONFIGURABLE_ROLE_DUTIES = PERF_ROLE_CODES.filter((code) => code !== "system_admin");

export type RoleDutyCode = PerfRoleCode;

export interface RoleOption {
  value: number;
  label: string;
  code: string;
  category: RoleCategory;
  duty_code?: RoleDutyCode | null;
  system_scope_enabled?: boolean;
}

export interface RoleTable extends BaseType {
  category: RoleCategory;
  role_type?: RoleType;
  holder_count?: number;
  duty_code?: RoleDutyCode | null;
  system_scope_enabled?: boolean;
  name: string;
  order?: number;
  code: string;
  data_scope?: number;
  menus?: permissionMenuType[];
  depts?: permissionDeptType[];
  status?: number;
  description?: string;
}

export interface RoleForm extends BaseFormType {
  category?: RoleCategory;
  duty_code?: RoleDutyCode | null;
  system_scope_enabled?: boolean;
  name?: string;
  order?: number;
  code: string;
  data_scope?: number;
  status?: number;
  description?: string;
}

export interface permissionDataType {
  data_scope: number;
  role_ids: RoleTable["id"][];
  menu_ids: permissionMenuType["id"][];
  dept_ids: permissionDeptType["id"][];
}

export interface permissionDeptType {
  id: number;
  name: string;
  parent_id: number;
  children: permissionDeptType[];
}

export interface permissionMenuType {
  id: number;
  name: string;
  type: number;
  permission: string;
  parent_id?: number;
  status: number;
  description?: string;
  children?: permissionMenuType[];
}
