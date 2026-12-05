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
  /** 派生逾期：未完成且结束日期已过 */
  is_overdue?: boolean;
}

export interface PerfScheduleQuery extends PageQuery {
  period_id?: number;
  phase?: string;
  status?: ScheduleStatus;
  owner_role?: PerfRoleCode;
  task_name?: string;
}

export interface PerfScheduleProgress {
  period_id: number;
  period_code: string;
  total: number;
  not_started: number;
  in_progress: number;
  completed: number;
  overdue: number;
  completion_rate: number;
}

export interface PerfScheduleForm extends BaseFormType {
  period_id?: number;
  phase?: string;
  task_name?: string;
  start_date?: string;
  end_date?: string;
  work_days?: number;
  owner_role?: PerfRoleCode | "";
  owner_id?: number | null;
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

  /** 批量重排：按有序 id 数组持久化 sort_order（必须是该周期全部任务） */
  reorderSchedule(ids: number[]) {
    return request<ApiResponse>({
      url: `${API_PATH}/reorder`,
      method: "patch",
      data: { ids },
    });
  },

  updateScheduleStatus(id: number, status: ScheduleStatus) {
    return request<ApiResponse>({
      url: `${API_PATH}/status/${id}`,
      method: "patch",
      data: { status },
    });
  },

  deleteSchedule(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete/${id}`,
      method: "delete",
    });
  },

  getScheduleProgress(periodId: number) {
    return request<ApiResponse<PerfScheduleProgress>>({
      url: `${API_PATH}/progress/${periodId}`,
      method: "get",
    });
  },
};

export default PerfScheduleAPI;
