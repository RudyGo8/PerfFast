import { request } from "@utils";
import type {
  FieldPermissionLevel,
  FieldPermissionObjectCode,
  FieldPermissionTargetType,
} from "@/api/module_perf/types";

const API_PATH = "/perf/field-perm";

/** 字段元数据 */
export interface FieldPermField {
  field_code?: string;
  field_name?: string;
}

/** 业务对象及其字段元数据 */
export interface FieldPermObject {
  object_code?: FieldPermissionObjectCode;
  object_name?: string;
  fields?: FieldPermField[];
}

/** 单条字段权限配置 */
export interface FieldPermItem {
  id?: number;
  object_code?: FieldPermissionObjectCode;
  field_code?: string;
  target_type?: FieldPermissionTargetType;
  target_value?: string;
  permission_level?: FieldPermissionLevel;
}

/** 按对象全量覆盖入参 */
export interface FieldPermSavePayload {
  object_code: FieldPermissionObjectCode;
  items: FieldPermItem[];
}

const PerfFieldPermAPI = {
  listFieldPermObjects() {
    return request<ApiResponse<FieldPermObject[]>>({
      url: `${API_PATH}/objects`,
      method: "get",
    });
  },

  listFieldPerm(objectCode: FieldPermissionObjectCode) {
    return request<ApiResponse<FieldPermItem[]>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: { object_code: objectCode },
    });
  },

  saveFieldPerm(body: FieldPermSavePayload) {
    return request<ApiResponse>({
      url: `${API_PATH}/save`,
      method: "put",
      data: body,
    });
  },

  initFieldPerm(objectCode: FieldPermissionObjectCode) {
    return request<ApiResponse>({
      url: `${API_PATH}/init`,
      method: "post",
      data: { object_code: objectCode },
    });
  },
};

export default PerfFieldPermAPI;
