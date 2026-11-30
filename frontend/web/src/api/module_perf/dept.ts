import { request } from "@utils";

const API_PATH = "/perf/dept";

/** 考核部门（sys_dept + biz_dept_profile 合并视图） */
export interface PerfDeptItem extends BaseType {
  name?: string;
  code?: string;
  parent_id?: number;
  parent_name?: string;
  order?: number;
  status?: number;
  description?: string;
  /** 部门类型（PBC 分档分组依据） */
  dept_type?: string;
  /** 所属体系 */
  system_name?: string;
  head_id?: number;
  head_name?: string;
  party_a_id?: number;
  party_a_name?: string;
  bp_id?: number;
  bp_name?: string;
  legacy_no?: string;
  feishu_dept_id?: number;
  children?: PerfDeptItem[];
}

export interface PerfDeptQuery extends PageQuery {
  name?: string;
  parent_id?: number;
  dept_type?: string;
  status?: number;
}

export interface PerfDeptForm extends BaseFormType {
  name?: string;
  code?: string;
  parent_id?: number | null;
  order?: number;
  status?: number;
  description?: string;
  dept_type?: string;
  system_name?: string;
  head_id?: number | null;
  head_name?: string;
  party_a_id?: number | null;
  party_a_name?: string;
  bp_id?: number | null;
  bp_name?: string;
}

const PerfDeptAPI = {
  treeDept() {
    return request<ApiResponse<PerfDeptItem[]>>({
      url: `${API_PATH}/tree`,
      method: "get",
    });
  },

  listDept(query: PerfDeptQuery) {
    return request<ApiResponse<PageResult<PerfDeptItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  detailDept(id: number) {
    return request<ApiResponse<PerfDeptItem>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  createDept(body: PerfDeptForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateDept(id: number, body: PerfDeptForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteDept(body: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: body,
    });
  },

  batchDept(body: BatchType) {
    return request<ApiResponse>({
      url: `${API_PATH}/status/batch`,
      method: "patch",
      data: body,
    });
  },
};

export default PerfDeptAPI;
