import { request } from "@utils";
import type { ExtendedRequestConfig } from "@/utils/http";

const API_PATH = "/perf/contract";

/**
 * 合约域后端就绪开关。
 *
 * P3 已交付：`app/modules/perf/contract/` 的 16 个接口已在 `routers.py` 的 `/perf` 域注册，
 * 页面按真实数据流运行（加载中 → 空态 / 失败重试 / 正常渲染），不使用 Mock 数据。
 */
export const PERF_CONTRACT_API_READY: boolean = true;

/** 合约审批状态（7 态，与后端 `contract_service.STATUS_*` 一一对应） */
export type ContractApprovalStatus =
  | "draft"
  | "pending_review"
  | "pending_emt"
  | "pending_coo"
  | "pending_ceo"
  | "ceo_approved"
  | "rejected";

/** 签约状态，与审批状态相互独立 */
export type ContractSignStatus =
  | "unsigned"
  | "sign_initiated"
  | "party_b_signed"
  | "both_signed"
  | "sign_rejected";

/** 合约目标来源，决定目标矩阵的锁定字段（4 来源 × 7 字段） */
export type ContractTargetSource = "strategy" | "library" | "ai" | "manual";

/** 指标属性：只有「权重指标」占权重，底限型/红黑榜权重固定为 0 */
export type ContractTargetAttribute = "权重指标" | "底限型指标" | "红黑榜";

/** 审批/签约流水的节点与动作 */
export type ContractApprovalNode = "submit" | "review" | "emt" | "coo" | "ceo" | "sign" | "system";
export type ContractApprovalAction =
  | "submit"
  | "resubmit"
  | "approve"
  | "reject"
  | "sign_initiate"
  | "sign_b"
  | "sign_a"
  | "sign_reject_b"
  | "sign_reject_a"
  | "legacy_reset";

/** 合约目标行（`uuid` 为稳定明细ID，继承自 BaseType，保存/重提后保持不变） */
export interface PerfContractTargetItem extends BaseType {
  contract_id?: number;
  seq?: number;
  source?: ContractTargetSource;
  /** 二级策略名称（全部来源可编辑） */
  strategy_name?: string | null;
  index_name?: string | null;
  index_type?: string | null;
  /** 指标属性：底限型/红黑榜不占权重 */
  attribute?: ContractTargetAttribute;
  /** 取数源（一级部门名称快照） */
  data_source_dept?: string | null;
  measure_dimension?: string | null;
  annual_target?: string | null;
  /** 权重与赋分上限保留 string：null/空串 = 未填，禁止转 number（看板 §6.3 陷阱 1） */
  weight?: string | null;
  cap_score?: string | null;
  /** 超额赋分值 = 权重 ×（赋分上限 − 100）/ 100 */
  excess_score?: string | null;
  /** 上游来源主键：新增 strategy/library 行时必填 */
  strategy_level2_id?: string | null;
  index_library_id?: string | null;
  /** 指标库条目稳定 UUID 与引用版本快照（库条目后续变更不回写） */
  index_library_uuid?: string | null;
  index_snapshot?: Record<string, unknown> | null;
  /** 四列审批意见：由审批节点按当前节点写入，目标制定页只读 */
  review_opinion?: string | null;
  emt_opinion?: string | null;
  coo_opinion?: string | null;
  ceo_opinion?: string | null;
}

/** 目标整表保存的行入参（新增行不带 id；已有行也可只带 uuid 定位） */
export interface PerfContractTargetFormItem {
  id?: number;
  uuid?: string;
  source: ContractTargetSource;
  strategy_name?: string;
  index_name?: string;
  index_type?: string;
  attribute?: ContractTargetAttribute;
  data_source_dept?: string;
  measure_dimension?: string;
  annual_target?: string;
  weight?: string;
  cap_score?: string;
  strategy_level2_id?: string;
  index_library_id?: string;
}

/** 审批流水中的逐条意见快照（历史意见：同列被重提覆盖后仍可追溯） */
export interface PerfContractApprovalOpinion {
  target_id?: number;
  index_name?: string | null;
  field?: string;
  value?: string | null;
}

/** 审批流水（详情时间轴） */
export interface PerfContractApprovalRecord extends BaseType {
  round?: number;
  node?: ContractApprovalNode;
  action?: ContractApprovalAction;
  operator_id?: number | null;
  operator_name?: string;
  comment?: string | null;
  adjustments?: Array<Record<string, unknown>> | null;
  opinions?: PerfContractApprovalOpinion[] | null;
  target_diffs?: Array<Record<string, unknown>> | null;
  operated_time?: string | null;
}

/** 签署记录：审批流水的 sign_b/sign_a；历史合约由签署时间合成 */
export interface PerfContractSignRecord {
  party: "a" | "b";
  action?: string;
  operator_id?: number | null;
  operator_name?: string;
  comment?: string | null;
  operated_time?: string | null;
  version_no?: number;
}

/** 合约列表/详情公共字段 */
export interface PerfContractItem extends BaseType {
  period_id?: number;
  period_code?: string | null;
  period_name?: string | null;
  dept_id?: number;
  dept_name?: string;
  dept_type?: string;
  owner_name?: string;
  approval_status?: ContractApprovalStatus;
  sign_status?: ContractSignStatus;
  current_node?: string | null;
  submit_count?: number;
  reject_reason?: string | null;
  emt_id?: number | null;
  emt_name?: string;
  party_a_id?: number | null;
  party_a_name?: string;
  party_b_id?: number | null;
  party_b_name?: string;
  submitted_time?: string | null;
  party_b_signed_time?: string | null;
  party_a_signed_time?: string | null;
  signed_time?: string | null;
  /** 当前冻结版本号（0=未冻结；签约后为 1，合约调整后递增） */
  version_no?: number;
  target_count?: number;
  weight_total?: string | null;
  cap_score_total?: string | null;
  /** 团队管理指标权重合计（提交时须 ≤ 10%） */
  team_weight_total?: string | null;
  /** 在途但没有进行中的公共流程实例（P2 接入前存量，需受控兼容重置） */
  legacy_in_flight?: boolean;
  /** 当前用户持有该合约当前节点的审批待办（服务端权威判定） */
  can_approve?: boolean;
  /** 当前用户是该合约当前待签方的服务端权威判定 */
  can_sign?: boolean;
  /** 当前用户可签署的签约方 */
  sign_party?: "a" | "b" | null;
  /** 当前用户可发起该合约签约（审批通过且未发起） */
  can_initiate?: boolean;
  /** 当前用户可执行历史在途兼容重置 */
  can_reset_legacy?: boolean;
  /** 归档时间（归档后只读） */
  archived_at?: string | null;
  archive_reason?: string | null;
  archived?: boolean;
  /** 发起考核时间（空=未发起）；有值即操作列显示「已发起考核」 */
  evaluation_launched_at?: string | null;
}

/** 一键批量发起考核的结果 / 预览 */
export interface PerfContractEvaluationBatchResult {
  count: number;
  dept_names: string[];
  dry_run: boolean;
}

/** 版本差异中的单个字段变更（OpenMetadata / Frappe 风格） */
export interface PerfContractVersionFieldChange {
  name: string;
  oldValue?: unknown;
  newValue?: unknown;
}

/** 版本差异中的目标行变更 */
export interface PerfContractVersionTargetChange {
  uuid?: string | null;
  id?: number | null;
  seq?: number | null;
  index_name?: string | null;
  index_type?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  changes?: PerfContractVersionFieldChange[];
}

/** 合约版本差异：相对上一版不可变快照生成 */
export interface PerfContractVersionDiff {
  previousVersion?: number | null;
  fieldsAdded?: PerfContractVersionFieldChange[];
  fieldsUpdated?: PerfContractVersionFieldChange[];
  fieldsDeleted?: PerfContractVersionFieldChange[];
  targetsAdded?: PerfContractVersionTargetChange[];
  targetsRemoved?: PerfContractVersionTargetChange[];
  targetsUpdated?: PerfContractVersionTargetChange[];
}

/** 合约冻结版本（签约 V1，后续调整追加 V2+） */
export interface PerfContractVersion extends BaseType {
  contract_id?: number;
  version_no?: number;
  version_type?: "signed" | "amended" | string;
  /** 快照来源（signing=真实签约；backfill=历史重建） */
  snapshot_origin?: "signing" | "backfill" | string;
  reason?: string | null;
  operator_name?: string;
  snapshot?: PerfContractSignedSnapshot;
  /** 相对上一版本的差异（首个版本为空） */
  diff?: PerfContractVersionDiff | null;
}

export interface PerfContractDetail extends PerfContractItem {
  targets?: PerfContractTargetItem[];
  approval_records?: PerfContractApprovalRecord[];
  sign_records?: PerfContractSignRecord[];
}

export interface PerfContractPeriodOption {
  id: number;
  period_code: string;
  name: string;
  is_current?: boolean;
}

export interface PerfContractDeptOption {
  dept_id: number;
  dept_name: string;
  dept_type?: string;
  party_a_id?: number | null;
  party_a_name?: string;
  party_b_id?: number | null;
  party_b_name?: string;
}

export interface PerfContractOptions {
  periods: PerfContractPeriodOption[];
  depts: PerfContractDeptOption[];
  /** 取数源候选（一级部门名称） */
  source_depts?: string[];
}

/** 目标制定页整表 */
export interface PerfContractTargetSheet {
  contract?: PerfContractDetail | null;
  targets: PerfContractTargetItem[];
  field_permissions: Record<string, "hidden" | "read" | "edit">;
  /** 仅返回可见类型的明细，其他类型只提供数量 */
  visible_index_types?: string[];
  index_type_counts?: Record<string, number>;
  /** 当前身份可写的指标类型；null/undefined 表示不限 */
  index_write_types?: string[] | null;
  /** 服务端权威判定：当前身份可保存该部门目标 */
  can_edit?: boolean;
  /** 服务端权威判定：当前身份可提交该部门合约（提交审批，进审批流） */
  can_submit?: boolean;
  /** 服务端权威判定：当前身份可把本人负责的部分提交给乙方部门负责人 */
  can_submit_section?: boolean;
  /** 各段编制完成标记：strategy/finance/hrbp → 是否已提交给乙方 */
  section_ready?: Record<string, boolean>;
  dept?: PerfContractDeptOption | null;
  period?: PerfContractPeriodOption | null;
}

/** 合约统计卡片 */
export interface PerfContractStats {
  total: number;
  submitted: number;
  in_approval: number;
  approved: number;
  signed: number;
  rejected: number;
}

/** 审批页顶部统计：各状态数量一次返回；coo_buffer 仅对有审批权限者给出 */
export interface PerfContractApprovalStats {
  todo: number;
  pending_emt: number;
  pending_review: number;
  pending_coo: number;
  reviewed: number;
  rejected: number;
  coo_buffer: number | null;
}

/** 战略承接可选指标（二级策略） */
export interface PerfContractStrategyOption {
  id: number;
  uuid?: string | null;
  strategy_name: string;
  index_name: string;
  measure_dimension?: string | null;
  annual_target?: string | null;
}

/** 指标库可选指标 */
export interface PerfContractLibraryOption {
  id: number;
  uuid?: string | null;
  version?: string | null;
  name: string;
  index_type: string;
  attribute?: string | null;
  category?: string;
  definition?: string | null;
  target_ref?: string | null;
  /** 取数源部门名称 */
  source_dept?: string | null;
  dept_names?: string[];
}

/** 已签约合约快照（评价模块取数数据契约） */
export interface PerfContractSignedTarget {
  /** 目标行主键（存量自评按此关联；跨模块首选 uuid） */
  id?: number | null;
  uuid: string;
  seq?: number;
  source?: ContractTargetSource;
  strategy_name?: string | null;
  index_name?: string | null;
  index_type?: string | null;
  /** 指标属性：底限型/红黑榜不占权重 */
  attribute?: ContractTargetAttribute;
  /** 取数源（一级部门名称快照） */
  data_source_dept?: string | null;
  measure_dimension?: string | null;
  annual_target?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  excess_score?: string | null;
  strategy_level2_id?: string | null;
  index_library_uuid?: string | null;
  index_snapshot?: Record<string, unknown> | null;
}

export interface PerfContractSignedSnapshot {
  contract_id: number;
  contract_uuid?: string | null;
  period_id: number;
  period_code?: string | null;
  dept_id: number;
  dept_name: string;
  dept_type?: string;
  owner_name?: string;
  party_a_id?: number | null;
  party_a_name?: string;
  party_b_id?: number | null;
  party_b_name?: string;
  party_b_signed_time?: string | null;
  party_a_signed_time?: string | null;
  signed_time?: string | null;
  frozen_time?: string | null;
  version_no?: number;
  /** 快照来源（signing=真实签约；backfill=历史重建；live=尚未冻结读取实时数据） */
  snapshot_origin?: "signing" | "backfill" | "live" | string;
  targets: PerfContractSignedTarget[];
}

export interface PerfContractFilter {
  period_id?: number;
  period_code?: string;
  dept_id?: number;
  dept_type?: string;
  party_a_id?: number;
  party_b_id?: number;
  approval_status?: ContractApprovalStatus | string;
  /** 当前待办节点（review/emt/coo_submit/coo），用于区分共用状态的两个运营节点 */
  current_node?: string;
  sign_status?: ContractSignStatus | string;
  keyword?: string;
  /** 只看当前用户有审批待办的合约 */
  todo?: boolean;
  /** 只看已提交但没有进行中流程实例的历史在途合约 */
  legacy_only?: boolean;
  /** 只看未完成签约归档的部门 */
  incomplete_only?: boolean;
}

export interface PerfContractQuery extends PageQuery, PerfContractFilter {}

export interface PerfContractPendingSignQuery extends PageQuery {
  /** 签约状态筛选：all=全部签约状态（含已归档生效） */
  tab?: "all" | "pending_init" | "pending_b" | "pending_a" | "pending_rejected" | "signed";
  /** 只看当前用户需要处理的合约（与待办中心 contract_sign 同口径） */
  mine?: boolean;
  period_id?: number;
  dept_id?: number;
  party_a_id?: number;
  party_b_id?: number;
}

export interface PerfContractTargetSheetQuery {
  contract_id?: number;
  dept_id?: number;
  period_id?: number;
}

/** 目标矩阵整表保存：提交完整目标集合，后端按来源校验锁定字段与权重合计 */
export interface PerfContractTargetPayload {
  contract_id?: number;
  dept_id: number;
  period_id: number;
  targets: PerfContractTargetFormItem[];
}

/** 初审目标调整项（增量） */
export interface PerfContractTargetAdjustment {
  target_id: number;
  weight_delta?: string;
  cap_score_delta?: string;
}

/**
 * 逐条审批意见：只能写当前节点对应的那一列，其余列由后端 403 拒绝。
 * null / 不传 = 不改动，空串 = 清空。
 */
export interface PerfContractTargetOpinion {
  target_id: number;
  review_opinion?: string;
  emt_opinion?: string;
  coo_opinion?: string;
  ceo_opinion?: string;
}

/** 审核期在线编辑：只允许文档明确的五个字段，名称/类型/UUID 锁定 */
export interface PerfContractApprovalTargetEdit {
  id: number;
  measure_dimension?: string | null;
  attribute?: ContractTargetAttribute;
  annual_target?: string | null;
  weight?: string | null;
  cap_score?: string | null;
  data_source_dept?: string | null;
}

export interface PerfContractApprovalTargetAdd {
  source: "manual" | "library";
  index_name?: string;
  index_type?: string;
  attribute?: ContractTargetAttribute;
  data_source_dept?: string;
  measure_dimension?: string;
  annual_target?: string;
  weight?: string;
  cap_score?: string;
  index_library_id?: string;
}

export interface PerfContractApprovePayload {
  contract_id: number;
  comment?: string;
  adjustments?: PerfContractTargetAdjustment[];
  opinions?: PerfContractTargetOpinion[];
  target_edits?: PerfContractApprovalTargetEdit[];
  target_deletes?: number[];
  target_adds?: PerfContractApprovalTargetAdd[];
}

export interface PerfContractBatchSubmitResult {
  submitted: number[];
  failed: Array<{ contract_id: number; msg: string }>;
}

export interface PerfContractBatchInitiateResult {
  initiated: number[];
  failed: Array<{ contract_id: number; msg: string }>;
}

const PerfContractAPI = {
  listContract(query: PerfContractQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/list`,
      method: "get",
      params: query,
    });
  },

  myContract(query: PerfContractQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/my`,
      method: "get",
      params: query,
    });
  },

  pendingApproval(query: PerfContractQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/pending-approval`,
      method: "get",
      params: query,
    });
  },

  cooBuffer(query: PerfContractQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/coo-buffer`,
      method: "get",
      params: query,
    });
  },

  batchSubmitCoo(body: { contract_ids: number[] }) {
    return request<ApiResponse<PerfContractBatchSubmitResult>>({
      url: `${API_PATH}/coo-buffer/batch-submit`,
      method: "post",
      data: body,
    });
  },

  pendingSign(query: PerfContractPendingSignQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/pending-sign`,
      method: "get",
      params: query,
    });
  },

  summaryContract(query: PerfContractQuery) {
    return request<ApiResponse<PageResult<PerfContractItem>>>({
      url: `${API_PATH}/summary`,
      method: "get",
      params: query,
    });
  },

  statsContract(query: PerfContractFilter = {}) {
    return request<ApiResponse<PerfContractStats>>({
      url: `${API_PATH}/stats`,
      method: "get",
      params: query,
    });
  },

  approvalStats(query: PerfContractFilter = {}) {
    return request<ApiResponse<PerfContractApprovalStats>>({
      url: `${API_PATH}/approval-stats`,
      method: "get",
      params: query,
    });
  },

  contractOptions(periodId?: number) {
    return request<ApiResponse<PerfContractOptions>>({
      url: `${API_PATH}/options`,
      params: { period_id: periodId },
      method: "get",
    });
  },

  targetSheet(query: PerfContractTargetSheetQuery) {
    return request<ApiResponse<PerfContractTargetSheet>>({
      url: `${API_PATH}/target/sheet`,
      method: "get",
      params: query,
    });
  },

  detailContract(id: number, task?: { id?: number }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: task ? `${API_PATH}/task/detail/${id}` : `${API_PATH}/detail/${id}`,
      method: "get",
      params: task?.id ? { task_id: task.id } : undefined,
    });
  },

  contractVersions(id: number) {
    return request<ApiResponse<PerfContractVersion[]>>({
      url: `${API_PATH}/versions/${id}`,
      method: "get",
    });
  },

  signedSnapshot(query: { dept_id: number; period_id?: number; period_code?: string }) {
    return request<ApiResponse<PerfContractSignedSnapshot>>({
      url: `${API_PATH}/signed-snapshot`,
      method: "get",
      params: query,
    });
  },

  strategyOptions(deptId: number, periodId?: number) {
    return request<ApiResponse<PerfContractStrategyOption[]>>({
      url: `${API_PATH}/target/strategy-options`,
      method: "get",
      params: { dept_id: deptId, period_id: periodId },
    });
  },

  libraryOptions(query: {
    dept_id?: number;
    period_id?: number;
    index_type?: string;
    keyword?: string;
  }) {
    return request<ApiResponse<PerfContractLibraryOption[]>>({
      url: `${API_PATH}/target/library-options`,
      method: "get",
      params: query,
    });
  },

  saveTarget(body: PerfContractTargetPayload) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/target/save`,
      method: "post",
      data: body,
    });
  },

  submitTargetSection(body: PerfContractTargetPayload) {
    return request<ApiResponse<PerfContractTargetSheet>>({
      url: `${API_PATH}/target/submit-section`,
      method: "post",
      data: body,
    });
  },

  submitTarget(body: { contract_id: number; comment?: string }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/target/submit`,
      method: "post",
      data: body,
    });
  },

  approveContract(body: PerfContractApprovePayload, taskId?: number) {
    return request<ApiResponse<PerfContractDetail>>({
      url: taskId ? `${API_PATH}/task/${taskId}/approve` : `${API_PATH}/approve`,
      method: "post",
      data: body,
    });
  },

  rejectContract(body: { contract_id: number; comment: string }, taskId?: number) {
    return request<ApiResponse<PerfContractDetail>>({
      url: taskId ? `${API_PATH}/task/${taskId}/reject` : `${API_PATH}/reject`,
      method: "post",
      data: body,
    });
  },

  initiateSignContract(body: { contract_id: number }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/sign/initiate`,
      method: "post",
      data: body,
    });
  },

  /** 一键发起签约：批量推进当前筛选范围内审批通过且未发起签约的合约 */
  initiateSignContractBatch(body: {
    period_id?: number;
    dept_id?: number;
    party_a_id?: number;
    party_b_id?: number;
  }) {
    return request<ApiResponse<PerfContractBatchInitiateResult>>({
      url: `${API_PATH}/sign/initiate-batch`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  rejectSignContract(
    body: { contract_id: number; party: "a" | "b"; reason: string },
    fromTask = false
  ) {
    return request<ApiResponse<PerfContractDetail>>({
      url: fromTask ? `${API_PATH}/task/reject-sign` : `${API_PATH}/sign/reject`,
      method: "post",
      data: body,
    });
  },

  signContract(body: { contract_id: number; party: "a" | "b" }, fromTask = false) {
    return request<ApiResponse<PerfContractDetail>>({
      url: fromTask ? `${API_PATH}/task/sign` : `${API_PATH}/sign`,
      method: "post",
      data: body,
    });
  },

  /** 发起考核（运营/管理员）：记录发起时间并提醒自评人；成功提示由页面统一给出 */
  launchEvaluation(body: { contract_id: number }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/evaluation/launch`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  /** 一键批量发起考核；`dry_run` 只取预览清单 */
  launchEvaluationBatch(body: {
    period_id: number;
    dept_id?: number;
    dept_type?: string;
    dry_run?: boolean;
  }) {
    return request<ApiResponse<PerfContractEvaluationBatchResult>>({
      url: `${API_PATH}/evaluation/launch-batch`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  /** 飞书催办（模拟发送）：后端解析当前卡点责任人并落审计 */
  remindContract(body: { contract_id: number }) {
    return request<ApiResponse<{ count: number; targets: string[] }>>({
      url: `${API_PATH}/remind`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  remindContractBatch(body: { period_id: number; dept_id?: number; dept_type?: string }) {
    return request<ApiResponse<{ count: number; targets: string[] }>>({
      url: `${API_PATH}/remind-batch`,
      method: "post",
      data: body,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
  },

  /** 历史在途合约受控重置（仅运营/管理员，后端校验无进行中实例） */
  resetLegacyContract(body: { contract_id: number; reason: string }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/legacy/reset`,
      method: "post",
      data: body,
    });
  },

  /** 合约指标季度监控（只追加，季度结束后只读） */
  contractTracking(query: PerfContractTrackingQuery) {
    return request<ApiResponse<PerfContractTracking>>({
      url: `${API_PATH}/tracking`,
      method: "get",
      params: query,
    });
  },

  saveContractTracking(body: PerfContractTrackingPayload) {
    return request<ApiResponse<PerfContractTracking>>({
      url: `${API_PATH}/tracking/save`,
      method: "post",
      data: body,
    });
  },

  /** 变更合约归属人（仅管理员） */
  transferContract(body: { contract_id: number; new_party_b_id: number; reason: string }) {
    return request<ApiResponse<PerfContractDetail>>({
      url: `${API_PATH}/transfer`,
      method: "post",
      data: body,
    });
  },

  /** 按周期一键归档（仅管理员，仅已签约且考核完成） */
  archiveContract(body: { period_code: string; reason?: string }) {
    return request<
      ApiResponse<{ archived_count: number; skipped_count: number; dept_names: string[] }>
    >({
      url: `${API_PATH}/archive`,
      method: "post",
      data: body,
    });
  },
};

export default PerfContractAPI;

export interface PerfContractTrackingItem {
  contract_target_id: number;
  index_name: string;
  index_type: string;
  annual_target: string;
  weight?: string | null;
  quarter: string;
  plan_content: string;
  actual_progress: string;
  completion_rate?: number | string | null;
  status: "draft" | "submitted" | "locked" | "empty";
  revision_count: number;
  updated_by_name?: string | null;
  updated_time?: string | null;
}

export interface PerfContractTracking {
  period_code: string;
  dept_id: number;
  dept_name: string;
  quarter: string;
  quarter_options: string[];
  locked: boolean;
  items: PerfContractTrackingItem[];
}

export interface PerfContractTrackingQuery {
  period_code: string;
  dept_id: number;
  quarter?: string;
}

export interface PerfContractTrackingPayload {
  period_code: string;
  dept_id: number;
  quarter: string;
  submit?: boolean;
  items: {
    contract_target_id: number;
    plan_content: string;
    actual_progress: string;
    completion_rate?: number | string | null;
  }[];
}
