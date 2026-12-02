import { request } from "@utils";

const API_PATH = "/perf/demand";

/**
 * 数据合集（数据需求填报）后端就绪开关。
 *
 * 后端 `biz_data_demand` + `/perf/demand` 已落地，页面按真实接口工作。
 */
export const PERF_DEMAND_API_READY: boolean = true;

/** 数据需求状态（与旧库 data_demands.status 取值一致，四态不可改名） */
export type DataDemandStatus = "pending_takeover" | "updating" | "completed" | "overdue";

/** 支撑指标引用 */
export interface PerfDemandIndexRef {
  id?: number;
  name?: string;
}

/** 数据连接行 */
export interface PerfDemandDataLink {
  label?: string;
  url?: string;
}

/** 附件（走统一存储接口，页面只持有引用） */
export interface PerfDemandAttachment {
  id?: number;
  name?: string;
  url?: string;
  size?: number;
  type?: string;
}

export interface PerfDemandItem extends BaseType {
  period_id?: number;
  period_code?: string;
  demand_content?: string;
  demand_description?: string;
  category?: string;
  supporting_indexes?: PerfDemandIndexRef[];
  /** 涉及应用部门 [{dept_id, dept_name}] */
  applied_depts?: Array<{ dept_id?: number; dept_name?: string }>;
  provider_dept_id?: number | null;
  provider_dept_name?: string | null;
  owner_id?: number | null;
  owner_name?: string | null;
  deadline?: string | null;
  submitted_at?: string | null;
  status?: DataDemandStatus;
  remark?: string | null;
  /** 以下为承接部门填报段，与运营维护的基础信息段各自独立权限 */
  update_note?: string | null;
  attachments?: PerfDemandAttachment[];
  data_links?: PerfDemandDataLink[];
  dept_internal_note?: string | null;
}

export interface PerfDemandQuery extends PageQuery {
  /** 排序 JSON 字符串，如 [{"updated_time":"desc"}] */
  order_by?: string;
  period_code?: string;
  category?: string;
  status?: DataDemandStatus;
  provider_dept_id?: number;
  owner_id?: number;
  keyword?: string;
}

export interface PerfDemandForm extends BaseFormType {
  period_id?: number;
  demand_content?: string;
  demand_description?: string;
  category?: string;
  supporting_indexes?: PerfDemandIndexRef[];
  applied_dept_ids?: number[];
  provider_dept_id?: number | null;
  owner_id?: number | null;
  deadline?: string | null;
  status?: DataDemandStatus;
  remark?: string;
  update_note?: string;
  attachments?: PerfDemandAttachment[];
  data_links?: PerfDemandDataLink[];
  dept_internal_note?: string;
}

const PerfDemandAPI = {
  listDemand(query: PerfDemandQuery) {
    return request<ApiResponse<PageResult<PerfDemandItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  createDemand(body: PerfDemandForm) {
    return request<ApiResponse<PerfDemandItem>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateDemand(id: number, body: PerfDemandForm) {
    return request<ApiResponse<PerfDemandItem>>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  /** 状态流转（后端按白名单校验，非法流转返回 409） */
  changeDemandStatus(id: number, status: DataDemandStatus) {
    return request<ApiResponse<PerfDemandItem>>({
      url: `${API_PATH}/status/${id}`,
      method: "patch",
      data: { status },
    });
  },
};

export default PerfDemandAPI;
