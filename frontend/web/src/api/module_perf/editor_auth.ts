import { request } from "@utils";
import type { EditorAuthModule } from "@/api/module_perf/types";

const API_PATH = "/perf/editor-auth";

/** 编制授权（部门 × 编辑人 × 模块） */
export interface EditorAuthItem extends BaseType {
  dept_id?: number;
  dept_name?: string;
  user_id?: number;
  user_name?: string;
  module?: EditorAuthModule;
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
  user_id: number;
  module: EditorAuthModule;
}

const PerfEditorAuthAPI = {
  listEditorAuth(query: EditorAuthQuery) {
    return request<ApiResponse<PageResult<EditorAuthItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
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
      data: body,
    });
  },
};

export default PerfEditorAuthAPI;
