import { computed } from "vue";
import { useI18n } from "vue-i18n";

/**
 * 指标库新增字段的临时文案。
 *
 * 公共翻译文件 `locales/langs/zh.json` / `en.json` 由集成分支统一维护，本分支不直接修改；
 * 待集成分支补 `module_perf.index.*` 词条后，改用 `t()` 并删除本文件。
 */
const LABELS = {
  code: { zh: "指标编号", en: "Index Code" },
  attribute: { zh: "指标属性", en: "Attribute" },
  attributePlaceholder: { zh: "选填：底限型 / 权重指标 / 红黑榜", en: "Optional attribute" },
  sourceDept: { zh: "取数源", en: "Data Source" },
  sourceDeptPlaceholder: { zh: "选择一级部门", en: "Select first-level department" },
  version: { zh: "版本", en: "Version" },
  usageCount: { zh: "历史使用频次", en: "Usage Count" },
  effectiveAt: { zh: "生效时间", en: "Effective At" },
  expiredAt: { zh: "失效时间", en: "Expired At" },
  versionHistory: { zh: "版本历史", en: "Version History" },
  noVersion: { zh: "暂无版本记录", en: "No version records" },
  operator: { zh: "操作人", en: "Operator" },
  changeReason: { zh: "变更原因", en: "Change Reason" },
  changeReasonPlaceholder: { zh: "选填：说明本次变更原因", en: "Optional: describe this change" },
  baseVersion: { zh: "基准版本", en: "Base Version" },
  changeNo: { zh: "申请编号", en: "Application No." },
  submitCount: { zh: "提交次数", en: "Submissions" },
  applicantDept: { zh: "申请人部门", en: "Applicant Dept" },
  applicantRoles: { zh: "发起身份", en: "Applicant Roles" },
  approvalHistory: { zh: "审批历史", en: "Approval History" },
  duplicateTitle: { zh: "发现同名指标", en: "Duplicate Index Found" },
  duplicateHint: {
    zh: "以下指标名称归一后相同。可继续新增（需确认），或对已有指标发起变更。",
    en: "The following indexes have the same normalized name. Continue creating (confirm required), or start a change on an existing index.",
  },
  duplicateConfirmed: {
    zh: "我已知悉同名指标，仍继续新增",
    en: "I understand the duplicate and still want to create",
  },
  duplicateConfirmedSubmit: {
    zh: "我已知悉同名指标，仍继续收录",
    en: "I understand the duplicate and still want to include it",
  },
  inFlightTitle: { zh: "已存在待审批的新增申请", en: "A pending create application exists" },
  inFlightHint: {
    zh: "同名指标已有在途新增申请，请勿重复提交；如内容不同请先等待审批结束。",
    en: "A create application with the same name is in flight. Do not submit again; wait for the approval to finish.",
  },
  changeExisting: { zh: "对已有指标发起变更", en: "Change Existing" },
  ownerDept: { zh: "责任部门", en: "Owner Dept" },
  responsibleDept: { zh: "申请责任部门", en: "Responsible Dept" },
  responsibleDeptPlaceholder: {
    zh: "选择本申请的责任部门（一级部门）",
    en: "Select the responsible first-level department",
  },
  indexCreator: { zh: "指标创建人", en: "Index Creator" },
  actionDirectCreate: { zh: "管理员直接新增", en: "Admin Direct Create" },
  actionDirectUpdate: { zh: "管理员直接修改", en: "Admin Direct Update" },
  actionDirectDelete: { zh: "管理员直接废弃", en: "Admin Direct Delete" },
  actionDirectInclusion: { zh: "管理员直接收录", en: "Admin Direct Inclusion" },
  sourceType: { zh: "候选来源", en: "Source Type" },
  candidateUuid: { zh: "候选UUID", en: "Candidate UUID" },
  indexUuid: { zh: "指标UUID", en: "Index UUID" },
  formalIndex: { zh: "正式指标", en: "Formal Index" },
  actionCreate: { zh: "新建候选", en: "Created" },
  actionSubmit: { zh: "提交审批", en: "Submitted" },
  actionApprove: { zh: "审批通过", en: "Approved" },
  actionReject: { zh: "审批驳回", en: "Rejected" },
  actionEdit: { zh: "编辑候选", en: "Edited" },
  noApprovalHistory: { zh: "暂无审批历史", en: "No approval history" },
} as const;

export type IndexLabelKey = keyof typeof LABELS;

export function useIndexFieldLabels() {
  const { locale } = useI18n();
  return computed<Record<IndexLabelKey, string>>(() => {
    const lang = locale.value.startsWith("zh") ? "zh" : "en";
    return Object.fromEntries(
      Object.entries(LABELS).map(([key, value]) => [key, value[lang]])
    ) as Record<IndexLabelKey, string>;
  });
}
