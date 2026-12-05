import type {
  ContractApprovalAction,
  ContractApprovalStatus,
  ContractSignStatus,
} from "@/api/module_perf/contract";

/** 合约审批状态展示元数据（与后端 7 态一一对应） */
export const CONTRACT_STATUS_META: Record<
  ContractApprovalStatus,
  { type: "info" | "warning" | "success" | "danger" | "primary"; labelKey: string }
> = {
  draft: { type: "info", labelKey: "module_perf.contract.approvalStatus.draft" },
  pending_review: {
    type: "warning",
    labelKey: "module_perf.contract.approvalStatus.pending_review",
  },
  pending_emt: { type: "warning", labelKey: "module_perf.contract.approvalStatus.pending_emt" },
  pending_coo: { type: "warning", labelKey: "module_perf.contract.approvalStatus.pending_coo" },
  pending_ceo: { type: "warning", labelKey: "module_perf.contract.approvalStatus.pending_ceo" },
  ceo_approved: { type: "success", labelKey: "module_perf.contract.approvalStatus.ceo_approved" },
  rejected: { type: "danger", labelKey: "module_perf.contract.approvalStatus.rejected" },
};

/** 合约签约状态展示元数据（与审批状态相互独立） */
export const CONTRACT_SIGN_META: Record<
  ContractSignStatus,
  { type: "info" | "warning" | "primary" | "success"; labelKey: string }
> = {
  unsigned: { type: "info", labelKey: "module_perf.contract.signStatus.unsigned" },
  sign_initiated: { type: "warning", labelKey: "module_perf.contract.signStatus.sign_initiated" },
  party_b_signed: { type: "primary", labelKey: "module_perf.contract.signStatus.party_b_signed" },
  both_signed: { type: "success", labelKey: "module_perf.contract.signStatus.both_signed" },
};

/** 审批流水节点 → i18n 词条 */
export const APPROVAL_NODE_LABEL_KEYS: Record<string, string> = {
  submit: "module_perf.contractApproval.node.submit",
  review: "module_perf.contractApproval.chain.review",
  emt: "module_perf.contractApproval.chain.emt",
  coo: "module_perf.contractApproval.chain.coo",
  ceo: "module_perf.contractApproval.chain.ceo",
  sign: "module_perf.contractApproval.node.sign",
  system: "module_perf.contractApproval.node.system",
};

/** 审批流水动作 → i18n 词条 */
export const APPROVAL_ACTION_LABEL_KEYS: Record<string, string> = {
  submit: "module_perf.contractApproval.action.submit",
  resubmit: "module_perf.contractApproval.action.resubmit",
  approve: "module_perf.contractApproval.action.approve",
  reject: "module_perf.contractApproval.action.reject",
  sign_b: "module_perf.contractApproval.action.sign_b",
  sign_a: "module_perf.contractApproval.action.sign_a",
  legacy_reset: "module_perf.contractApproval.action.legacy_reset",
};

/** 审批状态 → 当前节点（审批页可编辑意见列、动作区判定） */
export const CONTRACT_STATUS_NODE: Record<string, string> = {
  pending_review: "review",
  pending_emt: "emt",
  pending_coo: "coo",
  pending_ceo: "ceo",
};

export const OPINION_COLUMNS: Array<{
  node: string;
  field: "review_opinion" | "emt_opinion" | "coo_opinion" | "ceo_opinion";
  labelKey: string;
}> = [
  {
    node: "review",
    field: "review_opinion",
    labelKey: "module_perf.contractTarget.col.reviewOpinion",
  },
  { node: "emt", field: "emt_opinion", labelKey: "module_perf.contractTarget.col.emtOpinion" },
  { node: "coo", field: "coo_opinion", labelKey: "module_perf.contractTarget.col.cooOpinion" },
  { node: "ceo", field: "ceo_opinion", labelKey: "module_perf.contractTarget.col.ceoOpinion" },
];

export function approvalActionTagType(
  action?: ContractApprovalAction
): "primary" | "success" | "warning" | "danger" | "info" {
  if (action === "reject") return "danger";
  if (action === "approve" || action === "sign_a" || action === "sign_b") return "success";
  if (action === "submit" || action === "resubmit") return "primary";
  return "info";
}

/** 签署方 → 按钮/记录文案词条 */
export function signPartyLabelKey(party: "a" | "b"): string {
  return party === "a"
    ? "module_perf.contractApproval.signPartyA"
    : "module_perf.contractApproval.signPartyB";
}

/** 统一提取后端 `msg`，页面不再各写一份错误解析 */
export function resolveApiError(error: unknown, fallback: string): string {
  const response = (error as { response?: { data?: { msg?: string } } })?.response;
  return response?.data?.msg || fallback;
}
