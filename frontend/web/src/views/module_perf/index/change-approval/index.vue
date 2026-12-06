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
      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <ElTabs :model-value="activeTab" @tab-change="handleTabChange">
          <ElTabPane v-for="tab in tabs" :key="tab.name" :label="tab.label" :name="tab.name" />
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
        :show-reset="false"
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

        <div class="mt-4 mb-2 font-medium">{{ t("module_perf.index.change.diffTitle") }}</div>
        <ElTable :data="diffRows" size="small" border :row-class-name="diffRowClass">
          <ElTableColumn prop="field" :label="t('module_perf.index.change.field')" width="120" />
          <ElTableColumn
            prop="before"
            :label="t('module_perf.index.change.before')"
            min-width="220"
          >
            <template #default="{ row }">
              <span class="whitespace-pre-wrap">{{ row.before }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn prop="after" :label="t('module_perf.index.change.after')" min-width="220">
            <template #default="{ row }">
              <span class="whitespace-pre-wrap">{{ row.after }}</span>
            </template>
          </ElTableColumn>
        </ElTable>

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
            <div v-if="entry.reason" class="text-xs text-(--el-color-danger)">
              {{ t("module_perf.index.change.rejectReason") }}：{{ entry.reason }}
            </div>
          </ElTimelineItem>
        </ElTimeline>
        <ElEmpty v-else :image-size="40" :description="labels.noApprovalHistory" />
      </template>
      <template #footer>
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
  type PerfIndexChangeItem,
  type PerfIndexChangeQuery,
  type PerfIndexChangeStatus,
  type PerfIndexChangeType,
  type PerfIndexWorkflowNode,
} from "@/api/module_perf/index";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useUserStore } from "@stores";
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
  ElTable,
  ElTableColumn,
  ElTabs,
  ElTag,
  ElTimeline,
  ElTimelineItem,
} from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { hasAuth } = useAuth();
const userStore = useUserStore();

type TabName = "all" | "create" | "update" | "delete" | "inclusion";

const tabs = computed<{ name: TabName; label: string }[]>(() => [
  { name: "all", label: t("module_perf.index.change.tabAll") },
  { name: "create", label: t("module_perf.index.change.tabCreate") },
  { name: "update", label: t("module_perf.index.change.tabUpdate") },
  { name: "delete", label: t("module_perf.index.change.tabDelete") },
  { name: "inclusion", label: t("module_perf.index.change.tabInclusion") },
]);
const activeTab = ref<TabName>("all");

interface ChangeSearchForm {
  change_no?: string;
  index_name?: string;
  status?: PerfIndexChangeStatus;
  applicant_name?: string;
}

function emptySearchForm(): ChangeSearchForm {
  return {
    change_no: undefined,
    index_name: undefined,
    status: undefined,
    applicant_name: undefined,
  };
}

const searchForm = ref<ChangeSearchForm>(emptySearchForm());
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const statusOptions = computed(() => [
  { label: t("module_perf.index.change.statusPending"), value: "pending" },
  { label: t("module_perf.index.change.statusPendingOps"), value: "pending_ops" },
  { label: t("module_perf.index.change.statusPendingEmt"), value: "pending_emt" },
  { label: t("module_perf.index.change.statusPendingCoo"), value: "pending_coo" },
  { label: t("module_perf.index.change.statusPendingWorkflow"), value: "pending_workflow" },
  { label: t("module_perf.index.change.statusApproved"), value: "approved" },
  { label: t("module_perf.index.change.statusRejected"), value: "rejected" },
  { label: t("module_perf.index.change.statusWithdrawn"), value: "withdrawn" },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: labels.value.changeNo,
    key: "change_no",
    type: "input",
    placeholder: labels.value.changeNo,
    clearable: true,
    span: 5,
  },
  {
    label: t("module_perf.index.change.indexName"),
    key: "index_name",
    type: "input",
    placeholder: t("module_perf.index.change.namePlaceholder"),
    clearable: true,
    span: 5,
  },
  {
    label: t("module_perf.index.change.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: statusOptions.value,
      clearable: true,
    },
    span: 5,
  },
  {
    label: t("module_perf.index.change.applicant"),
    key: "applicant_name",
    type: "input",
    placeholder: t("module_perf.index.change.applicantPlaceholder"),
    clearable: true,
    span: 5,
  },
]);

function tabFilter(): Partial<PerfIndexChangeQuery> {
  if (activeTab.value === "inclusion") return { is_pending_inclusion: true };
  if (activeTab.value === "all") return {};
  return { change_type: activeTab.value as PerfIndexChangeType, is_pending_inclusion: false };
}

function searchParams(): PerfIndexChangeQuery {
  return {
    page_no: 1,
    page_size: pagination.size || 20,
    change_no: searchForm.value.change_no,
    index_name: searchForm.value.index_name,
    status: searchForm.value.status,
    applicant_name: searchForm.value.applicant_name,
    ...tabFilter(),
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
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfIndexChangeItem>(() => [
      {
        prop: "change_no",
        label: labels.value.changeNo,
        width: 120,
        formatter: (row: PerfIndexChangeItem) => row.change_no || "—",
      },
      {
        prop: "index_name",
        label: t("module_perf.index.change.indexName"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexChangeItem) => row.index_name || "—",
      },
      {
        prop: "change_type",
        label: t("module_perf.index.change.changeType"),
        width: 130,
        status: {
          create: { type: "success", text: changeTypeLabel("create") },
          update: { type: "primary", text: changeTypeLabel("update") },
          delete: { type: "danger", text: changeTypeLabel("delete") },
        },
      },
      {
        prop: "is_pending_inclusion",
        label: t("module_perf.index.change.source"),
        width: 120,
        formatter: (row: PerfIndexChangeItem) =>
          row.is_pending_inclusion
            ? t("module_perf.index.change.inclusionTag")
            : t("module_perf.index.change.libraryChange"),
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
        prop: "current_round",
        label: t("module_perf.index.change.roundProgress"),
        width: 110,
        formatter: (row: PerfIndexChangeItem) =>
          row.workflow_instance_id
            ? statusLabel(row.status)
            : `${row.current_round}/${row.total_rounds}`,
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
const rejectVisible = ref(false);
const rejectLoading = ref(false);
const rejectReason = ref("");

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

onMounted(openFromQuery);
onActivated(openFromQuery);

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
    });
    await showDetail(res.data.data);
    ElMessage.success(t("module_perf.index.change.approveSuccess"));
    await refreshUpdate();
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

function formatFieldValue(key: string, value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (key === "status")
    return Number(value) === 0
      ? t("module_perf.index.common.enabled")
      : t("module_perf.index.common.disabled");
  return String(value);
}

function diffRowClass({ row }: { row: { changed: boolean } }) {
  return row.changed ? "is-changed" : "";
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
:deep(.is-changed) {
  background: var(--el-fill-color-light);
}
</style>
