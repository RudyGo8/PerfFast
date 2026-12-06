import { request } from "@utils";

const API_PATH = "/perf/feishu-dept";

/** 飞书通讯录部门镜像（只读） */
export interface FeishuDeptItem {
  id?: number;
  open_department_id?: string;
  department_id?: string;
  name?: string;
  parent_open_department_id?: string;
  parent_id?: number | null;
  leader_open_id?: string;
  leader_name?: string;
  member_count?: number;
  /** 成员数是否由同步入参提供；false 表示未同步，不能按 0 人展示 */
  member_count_synced?: boolean;
  dept_path?: string[] | null;
  dept_level?: number;
  status?: string;
  sync_batch?: string | null;
  updated_time?: string | null;
  children?: FeishuDeptItem[];
}

/** 最近一次同步批次 */
export interface FeishuSyncStatus {
  sync_batch?: string | null;
  last_sync_time?: string | null;
  dept_count?: number;
  member_synced_count?: number;
  member_missing_count?: number;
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
