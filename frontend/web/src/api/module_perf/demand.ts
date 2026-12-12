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

/** 数据来源：数据需求提报 / 上传数据（运营直传）/ 数仓数据对接 */
export type DataDemandSource = "biz" | "ops" | "dw";

/** 数仓表目录条目（运营维护，供「数仓数据对接」勾选） */
export interface PerfDwTable extends BaseType {
  name?: string;
  domain?: string;
  description?: string;
}

/** 支撑指标引用（按指标库 ID/UUID 稳定引用，名称/编号由后端回填） */
export interface PerfDemandIndexRef {
  index_id?: number;
  index_uuid?: string;
  index_name?: string;
  index_code?: string;
  /** 旧接口字段，仅兼容历史数据 */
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
  name?: string;
  url?: string;
  size?: number;
  type?: string;
}

export interface PerfDemandFeedback {
  feedback?: string | null;
  feedback_by_id?: number | null;
  feedback_by_name?: string | null;
  feedback_at?: string | null;
}

export interface PerfDemandItem extends BaseType, PerfDemandFeedback {
  period_id?: number;
  period_code?: string;
  source_type?: DataDemandSource;
  demand_content?: string;
  demand_description?: string;
  category?: string;
  data_source?: string | null;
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
  /** 派生逾期：未完成且截止时间已过 */
  is_overdue?: boolean;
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
  source_type?: DataDemandSource;
  category?: string;
  status?: DataDemandStatus;
  provider_dept_id?: number;
  applied_dept_id?: number;
  owner_id?: number;
  overdue_only?: boolean;
  keyword?: string;
}

export interface PerfDemandForm extends BaseFormType {
  period_id?: number;
  source_type?: DataDemandSource;
  demand_content?: string;
  demand_description?: string;
  category?: string;
  data_source?: string | null;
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

export interface PerfDemandAssignForm {
  provider_dept_id?: number;
  owner_id?: number | null;
  deadline?: string | null;
}

/** 进度概览（与后端 `DemandProgressSchema` 同口径） */
export interface PerfDemandProgress {
  period_id: number;
  period_code: string;
  total: number;
  pending_takeover: number;
  updating: number;
  completed: number;
  overdue: number;
  completion_rate: number;
  by_dept: Array<{
    dept_id?: number | null;
    dept_name?: string;
    total: number;
    completed: number;
    overdue: number;
  }>;
}

export interface PerfDemandHistoryChange {
  field: string;
  label: string;
  before?: unknown;
  after?: unknown;
}

export interface PerfDemandHistory {
  id: number;
  operation_type: string;
  operation_label: string;
  operator_id?: number | null;
  operator_name?: string;
  operated_at?: string | null;
  summary?: string | null;
  changes: PerfDemandHistoryChange[];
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

  /** 分配：运营指派承接部门/负责人/截止时间 */
  assignDemand(id: number, body: PerfDemandAssignForm) {
    return request<ApiResponse<PerfDemandItem>>({
      url: `${API_PATH}/assign/${id}`,
      method: "post",
      data: body,
    });
  },

  /** 状态流转（后端按白名单校验，非法流转返回 409）；feedback 仅运营可填 */
  changeDemandStatus(id: number, status: DataDemandStatus, feedback?: string) {
    return request<ApiResponse<PerfDemandItem>>({
      url: `${API_PATH}/status/${id}`,
      method: "patch",
      data: { status, feedback },
    });
  },

  /** 进度概览：与列表同一筛选条件（周期为空取当前周期） */
  getDemandProgress(query: Omit<PerfDemandQuery, keyof PageQuery>) {
    return request<ApiResponse<PerfDemandProgress>>({
      url: `${API_PATH}/progress`,
      method: "get",
      params: query,
    });
  },

  /** 运营删除误建单据（逻辑删除并留痕） */
  deleteDemand(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/delete/${id}`,
      method: "delete",
    });
  },

  listDwTables() {
    return request<ApiResponse<PerfDwTable[]>>({
      url: `${API_PATH}/dw-tables`,
      method: "get",
    });
  },

  createDwTable(body: { name: string; domain?: string; description?: string }) {
    return request<ApiResponse<PerfDwTable>>({
      url: `${API_PATH}/dw-tables`,
      method: "post",
      data: body,
    });
  },

  deleteDwTable(id: number) {
    return request<ApiResponse>({
      url: `${API_PATH}/dw-tables/${id}`,
      method: "delete",
    });
  },

  getDemandHistory(id: number) {
    return request<ApiResponse<PerfDemandHistory[]>>({
      url: `${API_PATH}/history/${id}`,
      method: "get",
    });
  },
};

export default PerfDemandAPI;
