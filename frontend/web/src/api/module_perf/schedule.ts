import { request } from "@utils";
import type { PerfRoleCode, ScheduleStatus } from "@/api/module_perf/types";

const API_PATH = "/perf/schedule";

/** 考核排期任务（时间轴的一条） */
export interface PerfScheduleItem extends BaseType {
  period_id?: number;
  phase?: string;
  task_name?: string;
  start_date?: string;
  end_date?: string;
  work_days?: number;
  owner_role?: PerfRoleCode;
  owner_id?: number;
  owner_name?: string;
  status?: ScheduleStatus;
  remark?: string;
  sort_order?: number;
}

export interface PerfScheduleQuery extends PageQuery {
  period_id?: number;
  phase?: string;
  status?: ScheduleStatus;
}

export interface PerfScheduleForm extends BaseFormType {
  period_id?: number;
  phase?: string;
  task_name?: string;
  start_date?: string;
  end_date?: string;
  work_days?: number;
  owner_role?: PerfRoleCode | "";
  status?: ScheduleStatus;
  remark?: string;
}

const PerfScheduleAPI = {
  listSchedule(query: PerfScheduleQuery) {
    return request<ApiResponse<PageResult<PerfScheduleItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  createSchedule(body: PerfScheduleForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateSchedule(id: number, body: PerfScheduleForm) {
    return request<ApiResponse>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  /** 批量重排：按有序 id 数组持久化 sort_order */
  reorderSchedule(ids: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/reorder`,
      method: "patch",
      data: ids,
    });
  },

  updateScheduleStatus(id: number, status: ScheduleStatus) {
    return request<ApiResponse>({
      url: `${API_PATH}/status/${id}`,
      method: "patch",
      data: { status },
    });
  },
};

export default PerfScheduleAPI;
