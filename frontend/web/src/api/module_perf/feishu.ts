import { request } from "@utils";

const API_PATH = "/perf/feishu-dept";

/** 飞书通讯录部门镜像（只读） */
export interface FeishuDeptItem {
  id?: number;
  open_department_id?: string;
  department_id?: string;
  name?: string;
  parent_open_department_id?: string;
  leader_open_id?: string;
  leader_name?: string;
  member_count?: number;
  dept_level?: number;
  status?: string;
  sync_batch?: string;
  children?: FeishuDeptItem[];
}

/** 最近一次同步批次 */
export interface FeishuSyncStatus {
  sync_batch?: string;
  started_time?: string;
  finished_time?: string;
  total?: number;
  created?: number;
  updated?: number;
  skipped?: number;
  status?: string;
}

const PerfFeishuAPI = {
  treeFeishuDept() {
    return request<ApiResponse<FeishuDeptItem[]>>({
      url: `${API_PATH}/tree`,
      method: "get",
    });
  },

  syncFeishuDept() {
    return request<ApiResponse<FeishuSyncStatus>>({
      url: `${API_PATH}/sync`,
      method: "post",
    });
  },

  getFeishuSyncStatus() {
    return request<ApiResponse<FeishuSyncStatus>>({
      url: `${API_PATH}/sync/status`,
      method: "get",
    });
  },
};

export default PerfFeishuAPI;
