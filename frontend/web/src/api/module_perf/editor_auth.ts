import { request } from "@utils";
import type { EditorAuthModule } from "@/api/module_perf/types";

const API_PATH = "/perf/editor-auth";

/** 编制授权（部门 × 编辑人 × 模块 × 考核周期） */
export interface EditorAuthItem extends BaseType {
  dept_id?: number;
  dept_name?: string;
  user_id?: number;
  user_name?: string;
  module?: EditorAuthModule;
  period_id?: number | null;
  period_name?: string | null;
  granted_by_name?: string;
  status?: number;
}

export interface EditorAuthQuery extends PageQuery {
  dept_id?: number;
  user_id?: number;
  module?: EditorAuthModule;
}

export interface EditorAuthCreatePayload {
  dept_id: number;
  user_ids: number[];
  modules: EditorAuthModule[];
  period_id?: number;
}

export interface EditorAuthPeriodOption {
  id: number;
  name: string;
}

const PerfEditorAuthAPI = {
  listEditorAuth(query: EditorAuthQuery) {
    return request<ApiResponse<PageResult<EditorAuthItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: { ...query, flat: true },
    });
  },

  listPeriods() {
    return request<ApiResponse<EditorAuthPeriodOption[]>>({
      url: `${API_PATH}/periods`,
      method: "get",
    });
  },

  createEditorAuth(body: EditorAuthCreatePayload) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  deleteEditorAuth(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: { ids: body },
    });
  },
};

export default PerfEditorAuthAPI;
