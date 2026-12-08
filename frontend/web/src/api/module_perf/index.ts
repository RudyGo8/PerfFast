import { request } from "@utils";

const API_PATH = "/perf/index";

/** 指标状态：0 启用 / 1 停用 */
export type PerfIndexStatus = 0 | 1;

/** 指标属性（导航P1：指标库不锁定，录入时选填） */
export type PerfIndexAttribute = "底限型" | "权重指标" | "红黑榜";

/** 指标库条目（指标管理 / 指标库共用） */
export interface PerfIndexItem extends BaseType {
  name: string;
  code?: string | null;
  index_type: string;
  attribute?: PerfIndexAttribute | null;
  category: string;
  depts?: string | null;
  depts_truncated?: boolean;
  dept_ids?: number[];
  dept_names?: string[];
  source_dept_id?: number | null;
  source_dept_name?: string | null;
  owner_dept_id?: number | null;
  owner_dept_name?: string | null;
  definition?: string | null;
  target_ref?: string | null;
  history?: string | null;
  status: PerfIndexStatus;
  version?: number;
  usage_count?: number;
  effective_at?: string | null;
  expired_at?: string | null;
  sort_order?: number;
  creator_id?: number | null;
  creator_name?: string | null;
}

export interface PerfIndexQuery extends PageQuery {
  keyword?: string;
  name?: string;
  code?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute;
  category?: string;
  status?: PerfIndexStatus;
  /** 仅可选指标（启用且在生效期内），合约选指标使用 */
  usable?: boolean;
  dept_id?: number;
  /** 取数源部门ID */
  source_dept_id?: number;
}

export interface PerfIndexForm extends BaseFormType {
  name?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute | null;
  category?: string;
  dept_ids?: number[];
  source_dept_id?: number | null;
  responsible_dept_id?: number | null;
  definition?: string | null;
  target_ref?: string | null;
  history?: string | null;
  change_reason?: string | null;
  /** 已明确确认同名指标仍继续新增 */
  duplicate_confirmed: boolean;
  /** 客户端幂等键（同一申请人重复提交返回原申请） */
  request_id?: string;
}

/** 同名指标查重结果 */
export interface PerfIndexDuplicateMatch {
  id: number;
  uuid?: string | null;
  name: string;
  code?: string | null;
  index_type: string;
  definition?: string | null;
  status: PerfIndexStatus;
  version: number;
}

export interface PerfIndexDuplicateApplication {
  id: number;
  change_no?: string | null;
  index_name?: string | null;
  change_type: PerfIndexChangeType;
  status: PerfIndexChangeStatus;
  applicant_name?: string | null;
  applied_at?: string | null;
}

export interface PerfIndexDuplicateResult {
  name: string;
  normalized_name: string;
  matches: PerfIndexDuplicateMatch[];
  has_in_flight: boolean;
  applications: PerfIndexDuplicateApplication[];
  semantic_matches: PerfIndexDuplicateMatch[];
}

/** 审批历史条目 */
export interface PerfIndexApprovalHistoryItem {
  action: "create" | "submit" | "approve" | "reject" | "edit" | string;
  fromStatus?: string | null;
  status?: string | null;
  round?: number;
  operatorId?: number | null;
  operatorName?: string | null;
  reason?: string | null;
  detail?: Record<string, unknown> | null;
  at?: string | null;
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
  attributes: PerfIndexAttribute[];
  categories: PerfIndexMetaItem[];
  depts: PerfIndexDeptOption[];
}

/** 指标版本快照 */
export interface PerfIndexVersion extends BaseType {
  index_id: number;
  version: number;
  change_id?: number | null;
  change_type: "create" | "update" | "delete";
  snapshot: Record<string, any>;
  before_snapshot?: Record<string, any> | null;
  diff?: Record<string, any> | null;
  change_reason?: string | null;
  operator_id?: number | null;
  operator_name?: string | null;
  effective_from?: string | null;
}

/** 指标变更类型 */
export type PerfIndexChangeType = "create" | "update" | "delete";

/** 指标变更审批状态（与后端 biz_index_change.status 一致） */
export type PerfIndexChangeStatus =
  | "pending"
  | "pending_ops"
  | "pending_emt"
  | "pending_coo"
  | "pending_workflow"
  | "approved"
  | "rejected"
  | "withdrawn";

/** 指标申请的工作流审批节点 */
export interface PerfIndexWorkflowNode {
  node_key?: string | null;
  node_name: string;
  node_type?: string | null;
  status: "waiting" | "pending" | "approved" | "rejected" | "skipped" | "cancelled" | string;
  round: number;
  approvers: string[];
  comment?: string | null;
  acted_at?: string | null;
}

/** 指标变更审批单 */
export interface PerfIndexChangeItem extends BaseType {
  change_no?: string | null;
  change_type: PerfIndexChangeType;
  index_id?: number | null;
  index_name?: string | null;
  before_data?: Record<string, any> | null;
  after_data?: Record<string, any> | null;
  status: PerfIndexChangeStatus;
  base_version?: number | null;
  period_id?: number | null;
  responsible_dept_id?: number | null;
  responsible_dept_name?: string | null;
  index_creator_id?: number | null;
  index_creator_name?: string | null;
  applicant_identity?: Record<string, unknown> | null;
  request_fingerprint?: string | null;
  duplicate_confirmed?: boolean;
  duplicate_matches?: PerfIndexDuplicateMatch[] | null;
  current_round: number;
  total_rounds: number;
  submit_count?: number;
  approval_history?: PerfIndexApprovalHistoryItem[] | null;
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
  applicant_dept_name?: string | null;
  applicant_role_names?: string[] | null;
  /** 公共工作流实例ID（对象由公共引擎审批；为空表示旧三轮流程） */
  workflow_instance_id?: number | null;
  /** 工作流审批节点（详情返回） */
  workflow_nodes?: PerfIndexWorkflowNode[] | null;
}

export interface PerfIndexChangeQuery extends PageQuery {
  change_no?: string;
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
  change_no?: string | null;
  index_name: string;
  /** 已预留的指标编号（发起收录时分配） */
  code?: string | null;
  index_type: string;
  attribute?: PerfIndexAttribute | null;
  /** 收录时补充的取数源部门名称 */
  data_source_name?: string | null;
  measurement_dimension?: string | null;
  annual_target_value?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  source_type?: string | null;
  source_contract_id?: number | null;
  source_contract_uuid?: string | null;
  source_contract_name?: string | null;
  source_dept_name?: string | null;
  owner_dept_id?: number | null;
  owner_dept_name?: string | null;
  creator_name?: string | null;
  index_id?: number | null;
  index_uuid?: string | null;
  submit_count?: number;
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
  source_type?: string;
  source_contract_id?: number;
  source_contract_uuid?: string;
  source_contract_name?: string;
  source_dept_name?: string;
  owner_dept_id?: number;
  owner_dept_name?: string;
}

export interface PerfPendingSubmitForm {
  id: number;
  category?: string;
  attribute?: PerfIndexAttribute;
  source_dept_id?: number;
  responsible_dept_id?: number;
  definition?: string;
  duplicate_confirmed: boolean;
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

  /** 按当前筛选条件导出指标台账 xlsx（后端 query 参数，不是 body） */
  exportIndex(query: Partial<PerfIndexQuery>) {
    return request<Blob>({
      url: `${API_PATH}/export`,
      method: "post",
      params: query,
      responseType: "blob",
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

  getIndexVersions(id: number) {
    return request<ApiResponse<PerfIndexVersion[]>>({
      url: `${API_PATH}/versions/${id}`,
      method: "get",
    });
  },

  /** 指标名称查重（归一化后精确匹配） */
  checkIndexDuplicate(name: string) {
    return request<ApiResponse<PerfIndexDuplicateResult>>({
      url: `${API_PATH}/duplicate`,
      method: "get",
      params: { name },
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

  resubmitChange(body: { id: number }) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/change/resubmit`,
      method: "post",
      data: body,
    });
  },

  withdrawChange(body: { id: number; reason?: string }) {
    return request<ApiResponse<PerfIndexChangeItem>>({
      url: `${API_PATH}/change/withdraw`,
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
