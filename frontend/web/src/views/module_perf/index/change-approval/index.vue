<!--
  指标变更审批：变更单列表 + 详情抽屉（before/after 差异 + 审批时间轴）。
  已接入公共流程的申请按实际运行节点渲染审批链；未接入的历史单据仍按旧三轮展示。
-->
<template>
  <div class="fa-full-height">
    <ElCard v-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.index.common.errorTitle')"
        :sub-title="error?.message"
      >
        <template #extra>
          <ElButton type="primary" @click="refreshData">{{
            t("module_perf.index.common.retry")
          }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <template v-else>
      <!-- 第一排：指标审批汇总（仅系统管理员 / 总裁办运营） -->
      <section v-if="canViewSummary">
        <div class="change-stat-title">{{ t("module_perf.index.change.summaryTitle") }}</div>
        <div class="change-stat-grid">
          <button
            v-for="card in summaryCards"
            :key="card.key"
            type="button"
            class="change-stat-card"
            :class="{ 'is-active': card.active }"
            @click="drillSummary(card.key)"
          >
            <span class="change-stat-label">{{ card.label }}</span>
            <span class="change-stat-value">{{ card.value }}</span>
          </button>
        </div>
      </section>

      <!-- 第二排：我的审批 -->
      <section>
        <div class="change-stat-title">{{ t("module_perf.index.change.myApprovalTitle") }}</div>
        <div class="change-stat-grid change-stat-grid--mine">
          <button
            v-for="card in myCards"
            :key="card.key"
            type="button"
            class="change-stat-card"
            :class="{ 'is-active': card.active }"
            @click="drillMine(card.key)"
          >
            <span class="change-stat-label">{{ card.label }}</span>
            <span class="change-stat-value">{{ card.value }}</span>
          </button>
        </div>
      </section>

      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <ElTabs :model-value="activeTab" @tab-change="handleTabChange">
          <ElTabPane v-for="tab in tabs" :key="tab.name" :name="tab.name">
            <template #label>
              <span class="change-tab-label">
                {{ tab.label }}
                <span
                  v-if="tab.count"
                  class="change-tab-count"
                  :class="{ 'is-hot': tab.name === 'todo' }"
                >
                  {{ tab.count }}
                </span>
              </span>
            </template>
          </ElTabPane>
        </ElTabs>
      </ElCard>

      <FaSearchBar
        v-show="showSearchBar"
        ref="searchBarRef"
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        :rules="searchBarRules"
        :is-expand="false"
        :show-expand="false"
        :show-reset="true"
        :show-search="true"
        :disabled-search="false"
        @search="handleSearchBarSearch"
      />

      <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
        <FaTableHeader
          v-model:showSearchBar="showSearchBar"
          layout="search,refresh,fullscreen"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <b class="text-sm">{{ t("module_perf.index.change.title") }}</b>
          </template>
        </FaTableHeader>

        <FaTable
          :loading="loading"
          row-key="id"
          :data="data"
          :columns="columns"
          :pagination="pagination"
          :empty-text="t('module_perf.index.change.empty')"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </ElCard>
    </template>

    <FaDrawer
      v-model="detailVisible"
      :title="t('module_perf.index.change.detailTitle')"
      size="860px"
    >
      <template v-if="detailItem">
        <div class="flex flex-wrap items-center gap-2 pb-2">
          <b class="text-base">{{ detailItem.index_name || "—" }}</b>
          <ElTag size="small" :type="changeTypeTag(detailItem.change_type)">
            {{ changeTypeLabel(detailItem.change_type) }}
          </ElTag>
          <ElTag v-if="detailItem.is_pending_inclusion" size="small" type="warning" effect="plain">
            {{ t("module_perf.index.change.inclusionTag") }}
          </ElTag>
          <ElTag size="small" :type="statusTag(detailItem.status)">{{
            statusLabel(detailItem.status)
          }}</ElTag>
          <span v-if="versionPill" class="ver-change-pill">{{ versionPill }}</span>
        </div>

        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="labels.changeNo">
            {{ detailItem.change_no || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.submitCount">
            {{ detailItem.submit_count ?? 1 }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.change.applicant')">
            {{ detailItem.applicant_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.applicantDept">
            {{ detailItem.applicant_dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.responsibleDept">
            {{ detailItem.responsible_dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.indexCreator">
            {{ detailItem.index_creator_name || detailItem.applicant_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.applicantRoles">
            {{ detailItem.applicant_role_names?.join("、") || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.change.appliedAt')">
            {{ detailItem.applied_at || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.change.roundProgress')">
            {{ progressText }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.change.indexId')">
            {{ detailItem.index_id ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailItem.base_version != null" :label="labels.baseVersion">
            V{{ detailItem.base_version }}
          </ElDescriptionsItem>
          <ElDescriptionsItem
            v-if="detailItem.after_data?.changeReason"
            :label="labels.changeReason"
          >
            {{ detailItem.after_data.changeReason }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <div class="ai-precheck">
          <div class="ai-precheck__title">
            ✨ {{ t("module_perf.index.change.aiPrecheckTitle") }}
          </div>
          <div v-if="aiPrecheck.loading" class="text-xs">
            {{ t("module_perf.index.change.aiPrecheckLoading") }}
          </div>
          <div v-else-if="aiPrecheck.error" class="text-xs">
            {{ t("module_perf.index.change.aiPrecheckFailed") }}
          </div>
          <template v-else>
            <div v-if="!aiPrecheck.exact.length && !aiPrecheck.semantic.length" class="text-xs">
              {{ t("module_perf.index.change.aiPrecheckNone") }}
            </div>
            <div v-if="aiPrecheck.exact.length" class="text-xs">
              {{
                t("module_perf.index.change.aiPrecheckExact", { count: aiPrecheck.exact.length })
              }}：
              {{ aiPrecheck.exact.map((row) => `${row.name}（${row.code || "—"}）`).join("、") }}
            </div>
            <div v-if="aiPrecheck.semantic.length" class="text-xs">
              {{
                t("module_perf.index.change.aiPrecheckSimilar", {
                  count: aiPrecheck.semantic.length,
                })
              }}：
              {{
                aiPrecheck.semantic
                  .map(
                    (row) =>
                      `${row.name}（${row.code || "—"}${
                        row.similarity != null ? ` · ${Math.round(row.similarity * 100)}%` : ""
                      }）`
                  )
                  .join("、")
              }}
            </div>
          </template>
        </div>

        <template v-if="isChangeSheet">
          <div class="diff-header">
            <span class="font-medium">{{ t("module_perf.index.change.diffTitle") }}</span>
            <span v-if="versionPill" class="ver-change-pill">
              {{ t("module_perf.index.change.versionChange", { value: versionPill }) }}
            </span>
          </div>
          <div class="diff-split">
            <div class="diff-col diff-col-old">
              <div class="diff-col-title">
                <span>{{ t("module_perf.index.change.beforeTitle") }}</span>
                <span>{{ versionFrom }}</span>
              </div>
              <div v-for="row in changedRows" :key="row.field" class="diff-field-row">
                <div class="diff-field-k">{{ row.field }}</div>
                <div class="diff-field-v">{{ row.before }}</div>
              </div>
              <div v-if="!changedRows.length" class="text-xs">
                {{ t("module_perf.index.change.noFieldChanged") }}
              </div>
            </div>
            <div class="diff-col diff-col-new">
              <div class="diff-col-title">
                <span>{{ t("module_perf.index.change.afterTitle") }}</span>
                <span>{{ versionTo }}</span>
              </div>
              <div v-for="row in changedRows" :key="row.field" class="diff-field-row">
                <div class="diff-field-k">{{ row.field }}</div>
                <div class="diff-field-v">{{ row.after }}</div>
              </div>
            </div>
          </div>
        </template>
        <div v-else class="change-info-box">
          <div>
            <b>{{ t("module_perf.index.common.name") }}：</b>{{ detailItem.index_name || "—" }}
          </div>
          <div>
            <b>{{ t("module_perf.index.common.indexType") }}：</b>
            {{ detailItem.after_data?.indexType || "—" }}
            <span class="mx-2">｜</span>
            <b>{{ labels.attribute }}：</b>{{ detailItem.after_data?.attribute || "—" }}
          </div>
          <div>
            <b>{{ t("module_perf.index.common.definition") }}：</b>
            {{ detailItem.after_data?.definition || "—" }}
          </div>
          <div>
            <b>{{ labels.sourceDept }}：</b>{{ detailItem.after_data?.dataSourceName || "—" }}
          </div>
        </div>

        <div class="mt-5 mb-2 font-medium">{{ t("module_perf.index.change.timeline") }}</div>
        <ElTimeline v-if="workflowNodes.length">
          <ElTimelineItem
            v-for="node in workflowNodes"
            :key="node.node_key || node.round"
            :type="nodeTimelineType(node.status)"
            :timestamp="formatHistoryTime(node.acted_at)"
            placement="top"
          >
            <div class="flex flex-wrap items-center gap-2">
              <b>{{ node.node_name }}</b>
              <ElTag size="small" :type="nodeStatusTag(node.status)">
                {{ nodeStatusLabel(node.status) }}
              </ElTag>
            </div>
            <div v-if="node.approvers.length" class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.index.change.approver") }}：{{ node.approvers.join("、") }}
            </div>
            <div
              v-if="node.comment"
              class="text-xs"
              :class="
                node.status === 'rejected'
                  ? 'text-(--el-color-danger)'
                  : 'text-(--el-text-color-secondary)'
              "
            >
              {{ node.comment }}
            </div>
          </ElTimelineItem>
        </ElTimeline>
        <ElAlert
          v-else-if="detailItem.workflow_instance_id"
          :title="t('module_perf.index.change.workflowTimelineHint')"
          type="info"
          :closable="false"
          show-icon
        />
        <ElTimeline v-else>
          <ElTimelineItem
            v-for="round in rounds"
            :key="round.no"
            :type="round.timelineType"
            :timestamp="round.at"
            placement="top"
          >
            <div class="flex flex-wrap items-center gap-2">
              <b>{{ round.name }}</b>
              <ElTag
                size="small"
                :type="
                  statusTag(
                    round.state === 'passed'
                      ? 'approved'
                      : round.state === 'rejected'
                        ? 'rejected'
                        : round.state === 'current'
                          ? 'pending_ops'
                          : 'pending'
                  )
                "
              >
                {{ roundLabel(round.state) }}
              </ElTag>
            </div>
            <div v-if="round.approver" class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.index.change.approver") }}：{{ round.approver }}
            </div>
            <div v-if="round.reason" class="text-xs text-(--el-color-danger)">
              {{ t("module_perf.index.change.rejectReason") }}：{{ round.reason }}
            </div>
            <div
              v-if="round.state === 'waiting' && detailItem.status === 'pending'"
              class="text-xs text-(--el-text-color-secondary)"
            >
              {{ t("module_perf.index.change.notSubmitted") }}
            </div>
          </ElTimelineItem>
        </ElTimeline>

        <div class="mt-5 mb-2 font-medium">{{ labels.approvalHistory }}</div>
        <ElTimeline v-if="approvalHistory.length">
          <ElTimelineItem
            v-for="(entry, index) in approvalHistory"
            :key="index"
            :timestamp="formatHistoryTime(entry.at)"
            :type="historyType(entry.action)"
          >
            <div class="text-sm">
              {{ historyActionLabel(entry.action) }}
              <span class="text-(--el-text-color-secondary)">
                · {{ entry.operatorName || "—" }}
              </span>
            </div>
            <div
              v-if="entry.reason"
              class="text-xs"
              :class="
                entry.action === 'reject'
                  ? 'text-(--el-color-danger)'
                  : 'text-(--el-text-color-secondary)'
              "
            >
              {{
                entry.action === "reject"
                  ? t("module_perf.index.change.rejectReason")
                  : t("module_perf.index.change.approveCommentLabel")
              }}：{{ entry.reason }}
            </div>
          </ElTimelineItem>
        </ElTimeline>
        <ElEmpty v-else :image-size="40" :description="labels.noApprovalHistory" />

        <template v-if="ccRecords.length">
          <div class="mt-5 mb-2 font-medium">{{ t("module_perf.index.change.ccTrail") }}</div>
          <ElTimeline>
            <ElTimelineItem
              v-for="(record, index) in ccRecords"
              :key="index"
              type="primary"
              :timestamp="formatHistoryTime(record.sent_at)"
              placement="top"
            >
              <div class="text-sm">
                {{ record.node_name || t("module_perf.index.change.ccNode") }} ·
                {{ record.recipient_name }}
              </div>
            </ElTimelineItem>
          </ElTimeline>
        </template>
      </template>
      <template #footer>
        <div>
          <ElInput
            v-if="canApprove"
            v-model="approveComment"
            type="textarea"
            :rows="2"
            maxlength="1000"
            show-word-limit
            :placeholder="t('module_perf.index.change.approveCommentPlaceholder')"
            class="mb-2"
          />
          <div class="flex items-center justify-end gap-2">
            <ElButton @click="detailVisible = false">{{
              t("module_perf.index.common.cancel")
            }}</ElButton>
            <ElButton
              v-if="canWithdraw"
              type="info"
              plain
              :loading="actionLoading"
              @click="handleWithdraw"
            >
              {{ t("module_perf.index.change.withdraw") }}
            </ElButton>
            <ElButton
              v-if="canResubmit"
              type="warning"
              :loading="actionLoading"
              @click="handleResubmit"
            >
              {{ t("module_perf.index.change.resubmit") }}
            </ElButton>
            <ElButton
              v-if="canReject"
              type="danger"
              plain
              :loading="actionLoading"
              @click="openReject"
            >
              {{ t("module_perf.index.change.reject") }}
            </ElButton>
            <ElButton
              v-if="canApprove"
              type="primary"
              :loading="actionLoading"
              @click="handleApprove"
            >
              {{ t("module_perf.index.change.approve") }}
            </ElButton>
          </div>
        </div>
      </template>
    </FaDrawer>

    <FaDialog
      v-model="rejectVisible"
      :title="t('module_perf.index.change.rejectTitle')"
      width="520px"
      form-mode="create"
      :confirm-loading="rejectLoading"
      @cancel="rejectVisible = false"
      @close="rejectVisible = false"
      @confirm="handleReject"
    >
      <div class="mb-2 text-sm">{{ t("module_perf.index.change.rejectReasonLabel") }}</div>
      <ElInput
        v-model="rejectReason"
        type="textarea"
        :rows="4"
        maxlength="1000"
        show-word-limit
        :placeholder="t('module_perf.index.change.rejectReasonPlaceholder')"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfIndexChangeApproval",
  inheritAttrs: false,
});

import PerfInboxAPI from "@/api/module_perf/inbox";
import PerfIndexAPI, {
  type PerfIndexApprovalHistoryItem,
  type PerfIndexChangeCcRecord,
  type PerfIndexChangeItem,
  type PerfIndexChangeQuery,
  type PerfIndexChangeStats,
  type PerfIndexChangeStatus,
  type PerfIndexChangeType,
  type PerfIndexDuplicateMatch,
  type PerfIndexWorkflowNode,
} from "@/api/module_perf/index";
import { canManagePendingCandidates } from "../components/index-permission";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useUserStore } from "@stores";
import { h } from "vue";
import { useIndexFieldLabels } from "../components/index-labels";
import { renderTableOperationCell, resolveStatusColumns, type TableOperationAction } from "@utils";
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElInput,
  ElMessage,
  ElResult,
  ElTabPane,
  ElTabs,
  ElTag,
  ElTimeline,
  ElTimelineItem,
} from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { hasAuth } = useAuth();
const userStore = useUserStore();

type TabName = "todo" | "done" | "cc" | "all";
type TypeFilter = "create" | "update" | "delete" | "inclusion";
type StatusGroup = "in_review" | "approved" | "rejected";

const stats = ref<PerfIndexChangeStats>({
  total: 0,
  in_review: 0,
  approved: 0,
  rejected: 0,
  todo: 0,
  done: 0,
  cc: 0,
});

/** 顶部统计卡只有系统管理员 / 总裁办运营可见（与后端审批汇总口径一致） */
const canViewSummary = computed(() => canManagePendingCandidates(userStore.basicInfo));

/** 「全部记录」仅管理员/运营与只读审批角色可见，协同人员只看本人相关视图 */
const ALL_TAB_ROLES = new Set(["president_office_ops", "ceo", "coo", "emt"]);
const canViewAllTab = computed(
  () =>
    canViewSummary.value ||
    (userStore.basicInfo.roles ?? []).some((role) => ALL_TAB_ROLES.has(role?.code ?? ""))
);

const tabs = computed<{ name: TabName; label: string; count: number }[]>(() => {
  const entries = [
    {
      name: "todo" as TabName,
      label: t("module_perf.index.change.tabTodo"),
      count: stats.value.todo,
    },
    {
      name: "done" as TabName,
      label: t("module_perf.index.change.tabDone"),
      count: stats.value.done,
    },
    { name: "cc" as TabName, label: t("module_perf.index.change.tabCc"), count: stats.value.cc },
  ];
  if (canViewAllTab.value) {
    entries.push({
      name: "all" as TabName,
      label: t("module_perf.index.change.tabAllRecords"),
      count: stats.value.total,
    });
  }
  return entries;
});
const activeTab = ref<TabName>("todo");

const summaryCards = computed(() => [
  {
    key: "total",
    label: t("module_perf.index.change.statTotal"),
    value: stats.value.total,
    active: activeTab.value === "all" && !searchForm.value.status_group,
  },
  {
    key: "in_review",
    label: t("module_perf.index.change.statInReview"),
    value: stats.value.in_review,
    active: activeTab.value === "all" && searchForm.value.status_group === "in_review",
  },
  {
    key: "approved",
    label: t("module_perf.index.change.statApproved"),
    value: stats.value.approved,
    active: activeTab.value === "all" && searchForm.value.status_group === "approved",
  },
  {
    key: "rejected",
    label: t("module_perf.index.change.statRejected"),
    value: stats.value.rejected,
    active: activeTab.value === "all" && searchForm.value.status_group === "rejected",
  },
]);

const myCards = computed(() => [
  {
    key: "todo" as TabName,
    label: t("module_perf.index.change.tabTodo"),
    value: stats.value.todo,
    active: activeTab.value === "todo",
  },
  {
    key: "done" as TabName,
    label: t("module_perf.index.change.tabDone"),
    value: stats.value.done,
    active: activeTab.value === "done",
  },
  {
    key: "cc" as TabName,
    label: t("module_perf.index.change.tabCc"),
    value: stats.value.cc,
    active: activeTab.value === "cc",
  },
]);

interface ChangeSearchForm {
  change_type?: TypeFilter;
  status_group?: StatusGroup;
  applied_range?: string[];
  keyword?: string;
}

function emptySearchForm(): ChangeSearchForm {
  return {
    change_type: undefined,
    status_group: undefined,
    applied_range: undefined,
    keyword: undefined,
  };
}

const searchForm = ref<ChangeSearchForm>(emptySearchForm());
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const typeOptions = computed(() => [
  { label: t("module_perf.index.change.tabCreate"), value: "create" },
  { label: t("module_perf.index.change.tabUpdate"), value: "update" },
  { label: t("module_perf.index.change.tabDelete"), value: "delete" },
  { label: t("module_perf.index.change.typeInclusion"), value: "inclusion" },
]);

const statusGroupOptions = computed(() => [
  { label: t("module_perf.index.change.statInReview"), value: "in_review" },
  { label: t("module_perf.index.change.statApproved"), value: "approved" },
  { label: t("module_perf.index.change.statRejected"), value: "rejected" },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.change.typeLabel"),
    key: "change_type",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.change.statusLabel"),
    key: "status_group",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: statusGroupOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.change.appliedRange"),
    key: "applied_range",
    type: "daterange",
    span: 8,
    placeholder: t("module_perf.index.change.appliedRangePlaceholder"),
    props: { type: "daterange", unlinkPanels: true },
  },
  {
    label: t("module_perf.index.change.keyword"),
    key: "keyword",
    type: "input",
    placeholder: t("module_perf.index.change.keywordPlaceholder"),
    clearable: true,
    span: 8,
  },
]);

/** 审批类型 → 查询条件：「收录」看 is_pending_inclusion，其余看 change_type */
function typeFilter(): Partial<PerfIndexChangeQuery> {
  const type = searchForm.value.change_type;
  if (type === "inclusion") return { is_pending_inclusion: true };
  if (type) return { change_type: type as PerfIndexChangeType, is_pending_inclusion: false };
  return {};
}

/** 日期区间 → 带时区的 ISO 起止（与待办中心/审计中心同口径） */
function appliedRange(): Pick<PerfIndexChangeQuery, "applied_from" | "applied_to"> {
  const range = searchForm.value.applied_range;
  if (!range?.length || range.length < 2) return {};
  return {
    applied_from: new Date(`${range[0]}T00:00:00`).toISOString(),
    applied_to: new Date(`${range[1]}T23:59:59.999`).toISOString(),
  };
}

function searchParams(): PerfIndexChangeQuery {
  return {
    page_no: 1,
    page_size: pagination.size || 20,
    keyword: searchForm.value.keyword?.trim() || undefined,
    status_group: searchForm.value.status_group,
    ...appliedRange(),
    ...typeFilter(),
    ...(activeTab.value === "all" ? {} : { scope: activeTab.value }),
  };
}

function rowActions(row: PerfIndexChangeItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.index.common.detail"),
      artType: "view",
      perm: "module_perf:index:review",
      run: () => void openDetail(row),
    },
  ];
}

const {
  columns,
  data,
  loading,
  error,
  pagination,
  replaceSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listChange,
    // 默认「待我审批」，与顶部 Tab 选中态一致
    apiParams: { page_no: 1, page_size: 20, scope: "todo" },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfIndexChangeItem>(() => [
      {
        prop: "change_no",
        label: labels.value.changeNo,
        width: 120,
        formatter: (row: PerfIndexChangeItem) => row.change_no || "—",
      },
      {
        prop: "change_type",
        label: t("module_perf.index.change.typeLabel"),
        width: 120,
        formatter: (row: PerfIndexChangeItem) => renderChangeType(row),
      },
      {
        prop: "index_name",
        label: t("module_perf.index.change.indexName"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexChangeItem) => row.index_name || "—",
      },
      {
        prop: "index_code",
        label: labels.value.code,
        width: 110,
        formatter: (row: PerfIndexChangeItem) => row.index_code || "—",
      },
      {
        prop: "applicant_name",
        label: t("module_perf.index.change.applicant"),
        width: 130,
        formatter: (row: PerfIndexChangeItem) => row.applicant_name || "—",
      },
      {
        prop: "applied_at",
        label: t("module_perf.index.change.appliedAt"),
        width: 168,
        showOverflowTooltip: true,
      },
      {
        prop: "duplicate_count",
        label: t("module_perf.index.change.aiSummary"),
        minWidth: 150,
        formatter: (row: PerfIndexChangeItem) => renderDuplicateSummary(row),
      },
      {
        prop: "current_node_name",
        label: t("module_perf.index.change.currentNode"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexChangeItem) => row.current_node_name || statusLabel(row.status),
      },
      {
        prop: "approval_chain",
        label: t("module_perf.index.change.approvalChain"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexChangeItem) => renderApprovalChain(row),
      },
      {
        prop: "status",
        label: t("module_perf.index.change.status"),
        width: 120,
        status: {
          pending: { type: "info", text: statusLabel("pending") },
          pending_ops: { type: "warning", text: statusLabel("pending_ops") },
          pending_emt: { type: "warning", text: statusLabel("pending_emt") },
          pending_coo: { type: "warning", text: statusLabel("pending_coo") },
          pending_workflow: { type: "warning", text: statusLabel("pending_workflow") },
          approved: { type: "success", text: statusLabel("approved") },
          rejected: { type: "danger", text: statusLabel("rejected") },
          withdrawn: { type: "info", text: statusLabel("withdrawn") },
        },
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 90,
        align: "center",
        formatter: (row: PerfIndexChangeItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
});

async function loadStats() {
  try {
    const res = await PerfIndexAPI.getChangeStats();
    if (res.data?.data) stats.value = res.data.data;
  } catch {
    // 统计失败不影响列表与审批操作
  }
}

/** 点第一排：切到「全部记录」并联动审批状态筛选 */
function drillSummary(key: string) {
  searchForm.value.status_group = key === "total" ? undefined : (key as StatusGroup);
  activeTab.value = "all";
  void handleTabChange("all");
}

/** 点第二排：切到对应的我的视角 */
function drillMine(key: TabName) {
  activeTab.value = key;
  void handleTabChange(key);
}

async function handleTabChange(name: string | number) {
  activeTab.value = name as TabName;
  replaceSearchParams(searchParams());
  await getData();
}

async function handleSearchBarSearch() {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(searchParams());
  await getData();
}

// ── 详情与审批 ──
const detailVisible = ref(false);
const detailItem = shallowRef<PerfIndexChangeItem | null>(null);
const actionLoading = ref(false);
const approveComment = ref("");
const rejectVisible = ref(false);
const rejectLoading = ref(false);
const rejectReason = ref("");

const aiPrecheck = ref<{
  loading: boolean;
  error: boolean;
  exact: PerfIndexDuplicateMatch[];
  semantic: PerfIndexDuplicateMatch[];
}>({ loading: false, error: false, exact: [], semantic: [] });

/** AI 查重预检：变更单排除指标自身，结果只做提示不阻塞审批 */
async function loadAiPrecheck(item: PerfIndexChangeItem) {
  const name = String(item.after_data?.name || item.index_name || "").trim();
  if (!name) {
    aiPrecheck.value = { loading: false, error: false, exact: [], semantic: [] };
    return;
  }
  aiPrecheck.value = { loading: true, error: false, exact: [], semantic: [] };
  try {
    const result = (await PerfIndexAPI.checkIndexDuplicate(name)).data.data;
    aiPrecheck.value = {
      loading: false,
      error: false,
      exact: (result.matches ?? []).filter((row) => row.id !== item.index_id),
      semantic: (result.semantic_matches ?? []).filter((row) => row.id !== item.index_id),
    };
  } catch {
    aiPrecheck.value = { loading: false, error: true, exact: [], semantic: [] };
  }
}

const ccRecords = computed<PerfIndexChangeCcRecord[]>(() => detailItem.value?.cc_records ?? []);

const isChangeSheet = computed(
  () => detailItem.value?.change_type === "update" && !detailItem.value?.is_pending_inclusion
);

const versionFrom = computed(() => {
  if (!isChangeSheet.value) return "";
  return `v${detailItem.value?.base_version ?? 1}.0`;
});

const versionTo = computed(() => {
  if (!isChangeSheet.value) return "";
  return `v${(detailItem.value?.base_version ?? 1) + 1}.0`;
});

const versionPill = computed(() =>
  versionFrom.value ? `${versionFrom.value} → ${versionTo.value}` : ""
);

const engineActions = ref<string[]>([]);
const route = useRoute();
const router = useRouter();

/** 从待办中心跳转时通过 ?id= 直接打开对应审批单。 */
async function openFromQuery() {
  const id = Number(route.query.id);
  if (!id) return;
  try {
    const res = await PerfIndexAPI.getChangeDetail(id);
    detailVisible.value = true;
    await showDetail(res.data.data);
  } catch {
    // 拦截器已提示（无权限或单据不存在）
  } finally {
    const query = { ...route.query };
    delete query.id;
    void router.replace({ query });
  }
}

onMounted(() => {
  void loadStats();
  void openFromQuery();
});
onActivated(() => {
  void loadStats();
  void openFromQuery();
});

const canActOnLegacy = computed(() => {
  const item = detailItem.value;
  if (!item || item.workflow_instance_id || userStore.basicInfo.admin_privilege) return false;

  const legacyRoleByStatus: Record<string, string> = {
    pending_ops: "president_office_ops",
    pending_emt: "emt",
    pending_coo: "coo",
  };
  const role = legacyRoleByStatus[item.status];
  return Boolean(role && userStore.basicInfo.roles?.some((entry) => entry.code === role));
});

const canApprove = computed(() => canActOnLegacy.value || engineActions.value.includes("approve"));
const canReject = computed(() => canActOnLegacy.value || engineActions.value.includes("reject"));

async function showDetail(item: PerfIndexChangeItem) {
  detailItem.value = item;
  engineActions.value = [];
  approveComment.value = "";
  void loadAiPrecheck(item);
  if (
    !item.id ||
    !item.workflow_instance_id ||
    item.status !== "pending_workflow" ||
    userStore.basicInfo.admin_privilege ||
    !hasAuth("module_perf:index:review")
  )
    return;
  const res = await PerfInboxAPI.detail(
    {
      biz_type: "index_change",
      biz_id: item.id,
      instance_id: item.workflow_instance_id,
    },
    false
  ).catch(() => null);
  if (detailItem.value === item) {
    // 待办中心只读；动作清单仍会按当前身份和实际待办返回。
    engineActions.value = res?.data.data.actions.map(({ action }) => action) ?? [];
  }
}

const canWithdraw = computed(() => {
  const item = detailItem.value;
  return (
    item?.status === "pending_workflow" &&
    !!item.workflow_instance_id &&
    item.applicant_id === userStore.basicInfo.id &&
    hasAuth("module_perf:index:add")
  );
});

const canResubmit = computed(() => {
  const item = detailItem.value;
  return (
    item?.status === "rejected" &&
    !!item.workflow_instance_id &&
    item.applicant_id === userStore.basicInfo.id &&
    hasAuth("module_perf:index:add")
  );
});

async function handleWithdraw() {
  const item = detailItem.value;
  if (!item?.id) return;
  try {
    await confirmAction(
      t("module_perf.index.change.withdrawConfirm", { name: item.index_name || "" })
    );
    actionLoading.value = true;
    const res = await PerfIndexAPI.withdrawChange({ id: Number(item.id) });
    await showDetail(res.data.data);
    ElMessage.success(t("module_perf.index.change.withdrawSuccess"));
    await refreshUpdate();
    await loadStats();
  } catch {
    // 用户取消或请求失败（拦截器已提示）
  } finally {
    actionLoading.value = false;
  }
}

async function handleResubmit() {
  const item = detailItem.value;
  if (!item?.id) return;
  try {
    await confirmAction(
      t("module_perf.index.change.resubmitConfirm", { name: item.index_name || "" })
    );
    actionLoading.value = true;
    const res = await PerfIndexAPI.resubmitChange({ id: Number(item.id) });
    await showDetail(res.data.data);
    ElMessage.success(t("module_perf.index.change.resubmitSuccess"));
    await refreshUpdate();
    await loadStats();
  } catch {
    // 用户取消或请求失败（拦截器已提示）
  } finally {
    actionLoading.value = false;
  }
}

async function openDetail(row: PerfIndexChangeItem) {
  if (row.id == null) return;
  const res = await PerfIndexAPI.getChangeDetail(Number(row.id));
  detailVisible.value = true;
  await showDetail(res.data.data);
}

async function handleApprove() {
  const item = detailItem.value;
  if (!item?.id) return;
  try {
    await confirmAction(
      t("module_perf.index.change.approveConfirm", { name: item.index_name || "" })
    );
    actionLoading.value = true;
    const res = await PerfIndexAPI.approveChange({
      id: Number(item.id),
      round: item.current_round,
      comment: approveComment.value.trim() || undefined,
    });
    await showDetail(res.data.data);
    ElMessage.success(t("module_perf.index.change.approveSuccess"));
    await refreshUpdate();
    await loadStats();
  } catch {
    // 用户取消或请求失败（拦截器已提示）
  } finally {
    actionLoading.value = false;
  }
}

function openReject() {
  rejectReason.value = "";
  rejectVisible.value = true;
}

async function handleReject() {
  const item = detailItem.value;
  if (!item?.id) return;
  if (!rejectReason.value.trim()) {
    ElMessage.warning(t("module_perf.index.change.rejectReasonRequired"));
    return;
  }
  rejectLoading.value = true;
  try {
    const res = await PerfIndexAPI.rejectChange({
      id: Number(item.id),
      round: item.current_round,
      reason: rejectReason.value.trim(),
    });
    await showDetail(res.data.data);
    rejectVisible.value = false;
    ElMessage.success(t("module_perf.index.change.rejectSuccess"));
    await refreshUpdate();
    await loadStats();
  } finally {
    rejectLoading.value = false;
  }
}

// ── 展示映射 ──
const CHANGE_FIELDS = computed<{ key: string; label: string }[]>(() => [
  { key: "name", label: t("module_perf.index.common.name") },
  { key: "code", label: labels.value.code },
  { key: "indexType", label: t("module_perf.index.common.indexType") },
  { key: "attribute", label: labels.value.attribute },
  { key: "category", label: t("module_perf.index.common.category") },
  { key: "depts", label: t("module_perf.index.common.depts") },
  { key: "dataSourceName", label: labels.value.sourceDept },
  { key: "definition", label: t("module_perf.index.common.definition") },
  { key: "targetRef", label: t("module_perf.index.common.targetRef") },
  { key: "history", label: t("module_perf.index.common.history") },
]);

const diffRows = computed(() => {
  const before = detailItem.value?.before_data ?? {};
  const after = detailItem.value?.after_data ?? {};
  return CHANGE_FIELDS.value.map((field) => {
    const beforeValue = formatFieldValue(field.key, before[field.key]);
    const afterValue = formatFieldValue(field.key, after[field.key]);
    return {
      field: field.label,
      before: beforeValue,
      after: afterValue,
      changed: beforeValue !== afterValue,
    };
  });
});

const changedRows = computed(() => diffRows.value.filter((row) => row.changed));

function formatFieldValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (key === "status")
    return Number(value) === 0
      ? t("module_perf.index.common.enabled")
      : t("module_perf.index.common.disabled");
  return String(value);
}

function renderChangeType(row: PerfIndexChangeItem) {
  if (row.is_pending_inclusion) {
    return h(ElTag, { size: "small", type: "warning" }, () =>
      t("module_perf.index.change.typeInclusion")
    );
  }
  return h(ElTag, { size: "small", type: changeTypeTag(row.change_type) }, () =>
    changeTypeLabel(row.change_type)
  );
}

function renderDuplicateSummary(row: PerfIndexChangeItem) {
  const count = row.duplicate_count ?? 0;
  if (count > 0) {
    return h(ElTag, { size: "small", type: "warning" }, () =>
      t("module_perf.index.change.duplicateHint", { count })
    );
  }
  return h(ElTag, { size: "small", type: "info", effect: "plain" }, () =>
    t("module_perf.index.change.noDuplicate")
  );
}

/** 审批链路：发起人 → 已审批人 → 当前待办节点 */
function renderApprovalChain(row: PerfIndexChangeItem): string {
  const decided = (row.approval_history ?? [])
    .filter((item) => item.action === "approve" || item.action === "reject")
    .map((item) => item.operatorName);
  const parts = [row.applicant_name, ...decided, row.current_node_name].filter(
    (name): name is string => Boolean(name)
  );
  return parts.length ? parts.join(" → ") : "—";
}

const approvalHistory = computed<PerfIndexApprovalHistoryItem[]>(() => {
  return detailItem.value?.approval_history ?? [];
});

function historyActionLabel(action: PerfIndexApprovalHistoryItem["action"]): string {
  const map: Record<string, string> = {
    create: labels.value.actionCreate,
    submit: labels.value.actionSubmit,
    approve: labels.value.actionApprove,
    reject: labels.value.actionReject,
    edit: labels.value.actionEdit,
    direct_create: labels.value.actionDirectCreate,
    direct_update: labels.value.actionDirectUpdate,
    direct_delete: labels.value.actionDirectDelete,
    direct_inclusion: labels.value.actionDirectInclusion,
  };
  return map[action] ?? action;
}

function historyType(action: string): "primary" | "success" | "danger" | "info" {
  if (action === "approve") return "success";
  if (action === "reject") return "danger";
  if (action === "edit") return "info";
  return "primary";
}

function formatHistoryTime(value?: string | null): string {
  if (!value) return "";
  return value
    .replace("T", " ")
    .replace(/\.\d+/, "")
    .replace(/(\+00:00|Z)$/, "");
}

const ROUND_NAMES = computed(() => [
  t("module_perf.index.change.roundOps"),
  t("module_perf.index.change.roundEmt"),
  t("module_perf.index.change.roundCoo"),
]);

const rounds = computed(() => {
  const item = detailItem.value;
  if (!item) return [];
  return Array.from({ length: item.total_rounds }, (_, index) => {
    const no = index + 1;
    const approver = [item.ops_approver_name, item.emt_approver_name, item.coo_approver_name][
      index
    ];
    const at =
      [item.ops_approved_at, item.emt_approved_at, item.coo_approved_at][index] ?? undefined;
    const reason =
      [item.ops_reject_reason, item.emt_reject_reason, item.coo_reject_reason][index] ?? undefined;
    let state: "passed" | "rejected" | "current" | "waiting" = "waiting";
    if (reason) state = "rejected";
    else if (at) state = "passed";
    else if (item.status.startsWith("pending_") && no === item.current_round) state = "current";
    const timelineType: "success" | "danger" | "primary" | "info" =
      state === "passed"
        ? "success"
        : state === "rejected"
          ? "danger"
          : state === "current"
            ? "primary"
            : "info";
    return {
      no,
      name: ROUND_NAMES.value[index] ?? `${no}`,
      state,
      approver: approver ?? "",
      at: at ?? "",
      reason: reason ?? "",
      timelineType,
    };
  });
});

const workflowNodes = computed<PerfIndexWorkflowNode[]>(
  () => detailItem.value?.workflow_nodes ?? []
);

const progressText = computed(() => {
  const item = detailItem.value;
  if (!item) return "—";
  if (!item.workflow_instance_id) return `${item.current_round}/${item.total_rounds}`;
  const current = workflowNodes.value
    .filter((node) => node.status === "pending" || node.status === "waiting")
    .map((node) => node.node_name);
  return current.length ? current.join("、") : statusLabel(item.status);
});

function nodeStatusLabel(status: string): string {
  return (
    {
      approved: t("module_perf.index.change.roundPassed"),
      rejected: t("module_perf.index.change.roundRejected"),
      skipped: t("module_perf.index.change.roundSkipped"),
      pending: t("module_perf.index.change.roundCurrent"),
      waiting: t("module_perf.index.change.roundWaiting"),
    }[status] ?? status
  );
}

function nodeStatusTag(status: string): "success" | "danger" | "warning" | "info" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  if (status === "skipped" || status === "waiting") return "info";
  return "warning";
}

function nodeTimelineType(status: string): "success" | "danger" | "warning" | "info" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  return status === "pending" ? "warning" : "info";
}

function roundLabel(state: string): string {
  if (state === "passed") return t("module_perf.index.change.roundPassed");
  if (state === "rejected") return t("module_perf.index.change.roundRejected");
  if (state === "current") return t("module_perf.index.change.roundCurrent");
  return t("module_perf.index.change.roundWaiting");
}

function changeTypeLabel(type: PerfIndexChangeType): string {
  return {
    create: t("module_perf.index.change.typeCreate"),
    update: t("module_perf.index.change.typeUpdate"),
    delete: t("module_perf.index.change.typeDelete"),
  }[type];
}

function changeTypeTag(type: PerfIndexChangeType): "success" | "primary" | "danger" {
  return { create: "success", update: "primary", delete: "danger" }[type] as
    | "success"
    | "primary"
    | "danger";
}

function statusLabel(status: PerfIndexChangeStatus): string {
  return {
    pending: t("module_perf.index.change.statusPending"),
    pending_ops: t("module_perf.index.change.statusPendingOps"),
    pending_emt: t("module_perf.index.change.statusPendingEmt"),
    pending_coo: t("module_perf.index.change.statusPendingCoo"),
    pending_workflow: t("module_perf.index.change.statusPendingWorkflow"),
    approved: t("module_perf.index.change.statusApproved"),
    rejected: t("module_perf.index.change.statusRejected"),
    withdrawn: t("module_perf.index.change.statusWithdrawn"),
  }[status];
}

function statusTag(status: PerfIndexChangeStatus): "info" | "warning" | "success" | "danger" {
  if (status === "approved") return "success";
  if (status === "rejected") return "danger";
  if (status === "pending" || status === "withdrawn") return "info";
  return "warning";
}
</script>

<style scoped>
.change-tab-label {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

.change-tab-count {
  min-width: 18px;
  padding: 0 5px;
  font-size: var(--font-size-caption);
  line-height: 18px;
  color: var(--el-text-color-regular);
  text-align: center;
  background: var(--el-fill-color);
  border-radius: 9px;
}

.change-tab-count.is-hot {
  color: #fff;
  background: var(--el-color-danger);
}

.ai-precheck {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 10px 12px;
  margin-top: 14px;
  font-size: var(--font-size-caption);
  background: color-mix(in srgb, var(--el-color-primary) 6%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-primary) 25%, transparent);
  border-radius: 6px;
}

.ai-precheck__title {
  font-weight: var(--font-weight-semibold);
  color: var(--el-color-primary);
}

.ver-change-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  font-family: Consolas, monospace;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-primary) 30%, transparent);
  border-radius: 10px;
}

.diff-header {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 16px 0 8px;
}

.diff-split {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px;
}

.diff-col {
  padding: 12px 14px;
  font-size: var(--font-size-caption);
  border-radius: 8px;
}

.diff-col-old {
  background: var(--el-color-danger-light-9);
  border: 1px solid var(--el-color-danger-light-7);
}

.diff-col-new {
  background: var(--el-color-success-light-9);
  border: 1px solid var(--el-color-success-light-7);
}

.diff-col-title {
  display: flex;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
}

.diff-col-old .diff-col-title {
  color: var(--el-color-danger);
}

.diff-col-new .diff-col-title {
  color: var(--el-color-success);
}

.diff-field-row {
  margin-bottom: 8px;
}

.diff-field-row:last-child {
  margin-bottom: 0;
}

.diff-field-k {
  margin-bottom: 2px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.diff-col-old .diff-field-v {
  color: var(--el-color-danger);
  text-decoration: line-through;
}

.diff-col-new .diff-field-v {
  font-weight: var(--font-weight-semibold);
  color: var(--el-color-success);
}

.change-info-box {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 12px 14px;
  margin-top: 16px;
  font-size: var(--font-size-data);
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

@media (width <= 768px) {
  .diff-split {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* 统计卡：两排分组，卡片可点击下钻，选中态高亮 */
/* 分组小标题：全库汇总 / 我的审批 */
.change-stat-title {
  margin-bottom: 8px;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.change-stat-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.change-stat-grid--mine {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.change-stat-card {
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: flex-start;
  padding: 14px 18px;
  text-align: left;
  cursor: pointer;
  background: var(--default-box-color);
  border: 1px solid var(--fa-card-border);
  border-radius: calc(var(--custom-radius) + 2px);
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease;
}

.change-stat-card:hover,
.change-stat-card:focus-visible {
  outline: none;
  border-color: var(--el-color-primary);
  box-shadow: 0 4px 14px rgb(0 0 0 / 6%);
}

.change-stat-card.is-active {
  border-color: var(--el-color-primary);
  box-shadow: inset 0 0 0 1px var(--el-color-primary);
}

.change-stat-label {
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

.change-stat-value {
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-h1);
  color: var(--el-text-color-primary);
}
</style>
