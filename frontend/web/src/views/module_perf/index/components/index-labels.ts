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
  inFlightApplicationHint: {
    zh: "请在指标变更审批中跟踪以下申请，审批结束后再决定是否新增或变更。",
    en: "Track these applications in the change approval page and wait until they finish.",
  },
  ownerDept: { zh: "责任部门", en: "Owner Dept" },
  actionCreate: { zh: "新建候选", en: "Created" },
  actionSubmit: { zh: "提交审批", en: "Submitted" },
  actionApprove: { zh: "审批通过", en: "Approved" },
  actionReject: { zh: "审批驳回", en: "Rejected" },
  actionEdit: { zh: "编辑候选", en: "Edited" },
  noApprovalHistory: { zh: "暂无审批历史", en: "No approval history" },
  // ── P3.5 页面交互 ──
  keyword: { zh: "关键词", en: "Keyword" },
  keywordPlaceholder: {
    zh: "输入名称 / 编号 / 定义",
    en: "Name / code / definition",
  },
  versionCurrent: { zh: "当前版本", en: "Current" },
  versionDetailTitle: { zh: "版本详情", en: "Version Detail" },
  versionDiffTab: { zh: "字段差异", en: "Field Diff" },
  versionSnapshotTab: { zh: "版本快照", en: "Snapshot" },
  versionNoDiff: { zh: "该版本没有字段差异", en: "No field changes in this version" },
  versionLoadFailed: { zh: "版本历史加载失败", en: "Failed to load version history" },
  versionChangeAdded: { zh: "新增", en: "Added" },
  versionChangeUpdated: { zh: "修改", en: "Updated" },
  versionChangeDeleted: { zh: "删除", en: "Deleted" },
  versionField: { zh: "字段", en: "Field" },
  versionBefore: { zh: "变更前", en: "Before" },
  versionAfter: { zh: "变更后", en: "After" },
  viewVersion: { zh: "查看版本", en: "View version" },
  deptIds: { zh: "推荐组织ID", en: "Recommended Dept IDs" },
  deptNames: { zh: "推荐组织", en: "Recommended Depts" },
  sourceDeptId: { zh: "取数源ID", en: "Data Source ID" },
  creatorId: { zh: "创建人ID", en: "Creator ID" },
  sortOrder: { zh: "排序", en: "Sort Order" },
  uuid: { zh: "UUID", en: "UUID" },
  deptsTruncatedField: { zh: "推荐组织是否截断", en: "Depts Truncated" },
  capturedAt: { zh: "快照时间", en: "Captured At" },
  yes: { zh: "是", en: "Yes" },
  no: { zh: "否", en: "No" },
  refresh: { zh: "刷新", en: "Refresh" },
  libraryHint: {
    zh: "指标库支持按类型 / 分类 / 适用部门检索；有权限的用户可直接发起新增、变更或废弃申请，审批通过后生效。",
    en: "Filter by type, category or department. Authorized users can submit create, change or deprecation requests; changes apply after approval.",
  },
  changeEntry: { zh: "变更", en: "Change" },
  wasteEntry: { zh: "废弃", en: "Deprecate" },
  wasteConfirm: {
    zh: "确认对「{name}」发起废弃申请？审批通过后该指标将停用。",
    en: "Submit a deprecation request for “{name}”? It will be disabled after approval.",
  },
  wasteSkipped: { zh: "该指标已停用，无需重复废弃", en: "The index is already disabled" },
  createHint: {
    zh: "新增申请提交后进入审批流，审批通过后才写入指标库。",
    en: "The new index enters approval and only lands in the library after approval.",
  },
  editHint: {
    zh: "修改内容在审批通过后生效，指标库当前数据保持不变。",
    en: "Changes take effect after approval; the library keeps its current data until then.",
  },
  duplicateCheckFailed: {
    zh: "查重请求失败，请稍后重试",
    en: "Duplicate check failed, please retry",
  },
  semanticTitle: { zh: "相似指标（智能查重）", en: "Similar Indexes (AI Check)" },
  semanticHint: {
    zh: "以下指标与输入名称语义相近，请确认是否在已有指标上发起变更。",
    en: "These indexes look semantically similar. Consider changing an existing index instead.",
  },
  continueCreate: { zh: "仍要新增", en: "Create Anyway" },
  continueSubmit: { zh: "仍要收录", en: "Include Anyway" },
  viewFormalIndex: { zh: "查看正式指标", en: "View Index" },
  batchDeleted: { zh: "已删除 {count} 条待确认指标", en: "Deleted {count} candidate(s)" },
  readonlyHint: {
    zh: "仅总裁办运营或管理员可编辑、删除和发起收录，当前为只读访问。",
    en: "Only the President's Office operators or administrators can edit, delete or include candidates. Read-only access.",
  },
  metaLoadFailed: {
    zh: "筛选项加载失败，部分筛选与表单选项不可用。",
    en: "Failed to load filter options; some filters and form fields are unavailable.",
  },
  metaRetry: { zh: "重新加载", en: "Reload" },
  emptySearchResult: { zh: "没有符合筛选条件的指标", en: "No indexes match the filters" },
  detailLoadFailed: { zh: "指标详情加载失败", en: "Failed to load index detail" },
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

/** 版本快照字段（camelCase）→ 文案键；未知字段直接显示原键名。 */
export const VERSION_FIELD_LABEL_KEYS: Record<string, IndexLabelKey | string> = {
  uuid: "uuid",
  name: "name",
  code: "code",
  indexType: "indexType",
  attribute: "attribute",
  category: "category",
  depts: "depts",
  deptsTruncated: "deptsTruncatedField",
  deptIds: "deptIds",
  deptNames: "deptNames",
  dataSourceId: "sourceDeptId",
  dataSourceName: "sourceDept",
  definition: "definition",
  targetRef: "targetRef",
  history: "history",
  status: "status",
  version: "version",
  effectiveAt: "effectiveAt",
  expiredAt: "expiredAt",
  creatorId: "creatorId",
  creatorName: "creator",
  sortOrder: "sortOrder",
};
