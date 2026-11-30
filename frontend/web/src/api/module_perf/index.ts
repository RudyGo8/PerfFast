import { request } from "@utils";

const API_PATH = "/perf/index";

/** 指标状态：0 启用 / 1 停用 */
export type PerfIndexStatus = 0 | 1;

/** 指标库条目（指标管理 / 指标库共用） */
export interface PerfIndexItem extends BaseType {
  name: string;
  index_type: string;
  category: string;
  depts?: string | null;
  depts_truncated?: boolean;
  dept_ids?: number[];
  dept_names?: string[];
  definition?: string | null;
  target_ref?: string | null;
  history?: string | null;
  status: PerfIndexStatus;
  sort_order?: number;
  creator_name?: string | null;
}

export interface PerfIndexQuery extends PageQuery {
  name?: string;
  index_type?: string;
  category?: string;
  status?: PerfIndexStatus;
  dept_id?: number;
}

export interface PerfIndexForm extends BaseFormType {
  name?: string;
  index_type?: string;
  category?: string;
  dept_ids?: number[];
  definition?: string | null;
  target_ref?: string | null;
  history?: string | null;
  status?: PerfIndexStatus;
}

export interface PerfIndexMetaItem {
  label: string;
  count: number;
}

export interface PerfIndexDeptOption {
  value: number;
  label: string;
}

export interface PerfIndexMeta {
  types: PerfIndexMetaItem[];
  categories: PerfIndexMetaItem[];
  depts: PerfIndexDeptOption[];
}

/** 指标变更类型 */
export type PerfIndexChangeType = "create" | "update" | "delete";

/** 指标变更审批状态（与后端 biz_index_change.status 一致） */
export type PerfIndexChangeStatus =
  | "pending"
  | "pending_ops"
  | "pending_emt"
  | "pending_coo"
  | "approved"
  | "rejected";

/** 指标变更审批单 */
export interface PerfIndexChangeItem extends BaseType {
  change_type: PerfIndexChangeType;
  index_id?: number | null;
  index_name?: string | null;
  before_data?: Record<string, any> | null;
  after_data?: Record<string, any> | null;
  status: PerfIndexChangeStatus;
  current_round: number;
  total_rounds: number;
  is_pending_inclusion: boolean;
  ops_approver_id?: number | null;
  ops_approver_name?: string | null;
  ops_approved_at?: string | null;
  ops_reject_reason?: string | null;
  emt_approver_id?: number | null;
  emt_approver_name?: string | null;
  emt_approved_at?: string | null;
  emt_reject_reason?: string | null;
  coo_approver_id?: number | null;
  coo_approver_name?: string | null;
  coo_approved_at?: string | null;
  coo_reject_reason?: string | null;
  applied_at?: string | null;
  applicant_id?: number | null;
  applicant_name?: string | null;
}

export interface PerfIndexChangeQuery extends PageQuery {
  index_name?: string;
  change_type?: PerfIndexChangeType;
  status?: PerfIndexChangeStatus;
  is_pending_inclusion?: boolean;
  applicant_name?: string;
}

export interface PerfIndexApproveForm {
  id: number;
  round?: number;
}

export interface PerfIndexRejectForm {
  id: number;
  round?: number;
  reason: string;
}

/** 待确认指标（候选池）状态 */
export type PerfPendingIndexStatus = "pending" | "in_approval" | "approved" | "rejected";

/** 待确认指标（候选池） */
export interface PerfPendingIndexItem extends BaseType {
  index_name: string;
  index_type: string;
  measurement_dimension?: string | null;
  annual_target_value?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  source_contract_name?: string | null;
  source_dept_name?: string | null;
  creator_name?: string | null;
  status: PerfPendingIndexStatus;
}

export interface PerfPendingIndexQuery extends PageQuery {
  index_name?: string;
  index_type?: string;
  status?: PerfPendingIndexStatus;
  source?: string;
}

export interface PerfPendingIndexForm extends BaseFormType {
  index_name?: string;
  index_type?: string;
  measurement_dimension?: string;
  annual_target_value?: string;
  weight?: string;
  cap_score?: string;
  source_contract_name?: string;
  source_dept_name?: string;
}

export interface PerfPendingSubmitForm {
  id: number;
  category: string;
  definition?: string;
}

const PerfIndexAPI = {
  // ---------- 指标库 ----------
  listIndex(query: PerfIndexQuery) {
    return request<ApiResponse<PageResult<PerfIndexItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  getIndexMeta() {
    return request<ApiResponse<PerfIndexMeta>>({
      url: `${API_PATH}/meta`,
      method: "get",
    });
  },

  getIndexDetail(id: number) {
    return request<ApiResponse<PerfIndexItem>>({
      url: `${API_PATH}/detail/${id}`,
      method: "get",
    });
  },

  createIndex(body: PerfIndexForm) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/create`,
      method: "post",
      data: body,
    });
  },

  updateIndex(id: number, body: PerfIndexForm) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deleteIndex(ids: number[]) {
    return request<ApiResponse<{ count: number }>>({
      url: `${API_PATH}/delete`,
      method: "delete",
      data: ids,
    });
  },

  // ---------- 指标变更审批 ----------
  listChange(query: PerfIndexChangeQuery) {
    return request<ApiResponse<PageResult<PerfIndexChangeItem>>>({
      url: `${API_PATH}/change/list`,
      method: "get",
      params: query,
    });
  },

  getChangeDetail(id: number) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/change/detail/${id}`,
      method: "get",
    });
  },

  approveChange(body: PerfIndexApproveForm) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/change/approve`,
      method: "post",
      data: body,
    });
  },

  rejectChange(body: PerfIndexRejectForm) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/change/reject`,
      method: "post",
      data: body,
    });
  },

  // ---------- 待确认指标库 ----------
  listPending(query: PerfPendingIndexQuery) {
    return request<ApiResponse<PageResult<PerfPendingIndexItem>>>({
      url: `${API_PATH}/pending/list`,
      method: "get",
      params: query,
    });
  },

  createPending(body: PerfPendingIndexForm) {
    return request<ApiResponse<PerfPendingIndexItem>>({
      url: `${API_PATH}/pending/create`,
      method: "post",
      data: body,
    });
  },

  updatePending(id: number, body: PerfPendingIndexForm) {
    return request<ApiResponse<PerfPendingIndexItem>>({
      url: `${API_PATH}/pending/update/${id}`,
      method: "put",
      data: body,
    });
  },

  deletePending(ids: number[]) {
    return request<ApiResponse<{ count: number }>>({
      url: `${API_PATH}/pending/delete`,
      method: "delete",
      data: ids,
    });
  },

  submitPending(body: PerfPendingSubmitForm) {
    return request<ApiResponse<PerfPendingIndexItem>>({
      url: `${API_PATH}/pending/submit`,
      method: "post",
      data: body,
    });
  },
};

export default PerfIndexAPI;
