<!--
  审批待办中心（P2.5）：我的待办 / 已办 / 我发起的 / 抄送我的。

  - 数据由后端统一投影：业务模块（合约审批/合约签署/指标变更/得分评审）与通用引擎
    共用同一分页与权限口径；计数与列表同源，避免两处维护待办口径。
  - 页面只读，审批在原业务入口处理；
    业务明细通过「打开业务页面」回原模块查看，敏感字段仍走原数据权限。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      class="mb-3 shrink-0"
      :items="searchItems"
      :span="6"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      :disabled-search="false"
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="mt-0 shrink-0">
      <ElTabs :model-value="activeKind" @tab-change="handleKindChange">
        <ElTabPane
          v-for="kind in kindTabs"
          :key="kind.value"
          :name="kind.value"
          :label="`${kind.label} (${counts?.[kind.value] ?? 0})`"
        />
      </ElTabs>
    </FaCard>

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:showSearchBar="showSearchBar"
        layout="search,refresh,fullscreen"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <b class="text-sm">{{ t("module_perf.workflowInbox.title") }}</b>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading"
        row-key="key"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        :empty-text="t('module_perf.workflowInbox.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <InboxDetailDrawer
      v-model="detailVisible"
      :detail="detail"
      :loading="detailLoading"
      @open-contract-task="openContractTask"
    />
    <FaDrawer
      v-if="contractTask?.contract_task_id"
      v-model="contractTaskVisible"
      :title="contractTask.item.title"
      size="90%"
    >
      <ContractApproval
        v-if="contractTaskVisible"
        :key="contractTask.contract_task_id"
        :task-id="contractTask.contract_task_id"
        :task-contract-id="contractTask.item.biz_id"
        @task-complete="refreshAfterTask"
      />
    </FaDrawer>
    <ContractDetailDrawer
      v-else-if="contractTask?.item.biz_type === 'contract_sign'"
      v-model="contractTaskVisible"
      :contract-id="contractTask.item.biz_id"
      from-task
      @changed="refreshAfterTask"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfWorkflowInbox",
  inheritAttrs: false,
});

import { useIntervalFn } from "@vueuse/core";
import { computed, defineAsyncComponent, h, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import { ElTag } from "element-plus";
import PerfInboxAPI, {
  type PerfInboxCounts,
  type PerfInboxDetail,
  type PerfInboxItem,
  type PerfInboxKind,
  type PerfInboxMeta,
  type PerfInboxQuery,
} from "@/api/module_perf/inbox";
import PerfPeriodAPI, { type PerfPeriodItem } from "@/api/module_perf/period";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { useNoticeStore } from "@/store/modules/notice.store";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import { useTable } from "@/hooks/core/useTable";
import InboxDetailDrawer from "./modules/InboxDetailDrawer.vue";

const ContractApproval = defineAsyncComponent(
  () => import("@/views/module_perf/contract/approval/index.vue")
);
const ContractDetailDrawer = defineAsyncComponent(
  () => import("@/views/module_perf/contract/components/contract-detail-drawer.vue")
);

const { t } = useI18n();
const route = useRoute();
const noticeStore = useNoticeStore();

const activeKind = ref<PerfInboxKind>("todo");
const counts = ref<PerfInboxCounts | null>(null);
const meta = ref<PerfInboxMeta | null>(null);
const periodOptions = ref<PerfPeriodItem[]>([]);
const deptOptions = ref<{ id: number; name: string }[]>([]);

const KIND_LABEL_KEYS: Record<string, string> = {
  todo: "module_perf.workflowInbox.kindTodo",
  done: "module_perf.workflowInbox.kindDone",
  initiated: "module_perf.workflowInbox.kindInitiated",
  cc: "module_perf.workflowInbox.kindCc",
};
const kindTabs = computed(() =>
  (
    meta.value?.kinds ?? [
      { value: "todo", label: "" },
      { value: "done", label: "" },
      { value: "initiated", label: "" },
      { value: "cc", label: "" },
    ]
  ).map((kind) => {
    const key = KIND_LABEL_KEYS[kind.value];
    return { value: kind.value as PerfInboxKind, label: key ? t(key) : kind.label };
  })
);

const flowOptions = computed(() =>
  (meta.value?.flows ?? []).map((flow) => ({ label: flow.label, value: flow.biz_type }))
);

const statusOptions = computed(() => {
  const statuses = searchForm.value.flow_type
    ? (meta.value?.flows.find((flow) => flow.biz_type === searchForm.value.flow_type)?.statuses ??
      [])
    : (meta.value?.flows ?? []).flatMap((flow) => flow.statuses);
  const seen = new Set<string>();
  const unique: { label: string; value: string }[] = [];
  for (const status of statuses) {
    if (seen.has(status.value)) continue;
    seen.add(status.value);
    unique.push({ label: status.label, value: status.value });
  }
  return unique;
});

interface InboxSearchForm {
  flow_type?: string;
  keyword?: string;
  status?: string;
  period_id?: number;
  dept_id?: number;
  time_range?: string[];
}

const searchForm = ref<InboxSearchForm>({});
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.workflowInbox.flowType"),
    key: "flow_type",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.workflowInbox.all"),
      options: flowOptions.value,
      clearable: true,
    },
  },
  {
    label: t("module_perf.workflowInbox.keyword"),
    key: "keyword",
    type: "input",
    span: 6,
    placeholder: t("module_perf.workflowInbox.keywordPlaceholder"),
    props: { clearable: true },
  },
  {
    label: t("module_perf.workflowInbox.status"),
    key: "status",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.workflowInbox.all"),
      options: statusOptions.value,
      clearable: true,
    },
  },
  {
    label: t("module_perf.workflowInbox.period"),
    key: "period_id",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.workflowInbox.all"),
      clearable: true,
      options: periodOptions.value.map((period) => ({
        label: `${period.period_code ?? ""} ${period.name ?? ""}`.trim(),
        value: period.id,
      })),
    },
  },
  {
    label: t("module_perf.workflowInbox.dept"),
    key: "dept_id",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.workflowInbox.all"),
      clearable: true,
      filterable: true,
      options: deptOptions.value.map((dept) => ({ label: dept.name, value: dept.id })),
    },
  },
  {
    label: t("module_perf.workflowInbox.time"),
    key: "time_range",
    type: "daterange",
    span: 12,
    placeholder: t("module_perf.workflowInbox.timeRange"),
    props: { type: "daterange", unlinkPanels: true },
  },
]);

/** 日期区间 → 带时区的 ISO 起止（与审计中心一致，避免 naive 时间差 8 小时）。 */
function buildTimeRange(range?: string[]): Pick<PerfInboxQuery, "start_time" | "end_time"> {
  if (!range?.length || range.length < 2) return {};
  const start = new Date(`${range[0]}T00:00:00`);
  const end = new Date(`${range[1]}T23:59:59.999`);
  return { start_time: start.toISOString(), end_time: end.toISOString() };
}

function searchParams(): PerfInboxQuery {
  const { time_range, ...rest } = searchForm.value;
  return {
    page_no: 1,
    page_size: pagination.size || 20,
    ...rest,
    ...buildTimeRange(time_range),
  };
}

function tagType(status: string) {
  if (status === "rejected") return "danger";
  if (["approved", "finalized", "ceo_approved", "both_signed", "cc"].includes(status))
    return "success";
  if (status.startsWith("pending")) return "warning";
  return "info";
}

function rowActions(row: PerfInboxItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.workflowInbox.viewDetail"),
      artType: "view",
      perm: "module_perf:inbox:query",
      run: () => void openDetail(row),
    },
  ];
}

const {
  columns,
  data,
  loading,
  pagination,
  replaceSearchParams,
  resetSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
} = useTable({
  core: {
    apiFn: (params: PerfInboxQuery) => PerfInboxAPI.list(activeKind.value, params),
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: () => [
      {
        prop: "title",
        label: t("module_perf.workflowInbox.businessTitle"),
        minWidth: 240,
        showOverflowTooltip: true,
      },
      {
        prop: "biz_type_label",
        label: t("module_perf.workflowInbox.flowType"),
        width: 150,
      },
      {
        prop: "dept_name",
        label: t("module_perf.workflowInbox.dept"),
        width: 120,
        formatter: (row: PerfInboxItem) => row.dept_name || "—",
      },
      {
        prop: "period_code",
        label: t("module_perf.workflowInbox.period"),
        width: 100,
        formatter: (row: PerfInboxItem) => row.period_code || "—",
      },
      {
        prop: "node_label",
        label: t("module_perf.workflowInbox.node"),
        minWidth: 140,
        formatter: (row: PerfInboxItem) => row.node_label || "—",
      },
      {
        prop: "status_label",
        label: t("module_perf.workflowInbox.status"),
        width: 140,
        formatter: (row: PerfInboxItem) =>
          h(ElTag, { size: "small", type: tagType(row.status) }, () => row.status_label),
      },
      {
        prop: "submitter_name",
        label: t("module_perf.workflowInbox.submitter"),
        width: 110,
        formatter: (row: PerfInboxItem) => row.submitter_name || "—",
      },
      {
        prop: "sort_time",
        label: t("module_perf.workflowInbox.time"),
        width: 168,
        formatter: (row: PerfInboxItem) => timeText(row),
      },
      {
        prop: "round_no",
        label: t("module_perf.workflowInbox.roundColumn"),
        width: 90,
        formatter: (row: PerfInboxItem) =>
          `${row.round_no}${row.total_rounds ? `/${row.total_rounds}` : ""}`,
      },
      {
        prop: "operation",
        label: t("module_perf.workflowInbox.operation"),
        width: 100,
        align: "center",
        formatter: (row: PerfInboxItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ],
  },
});

function timeText(row: PerfInboxItem) {
  const value =
    activeKind.value === "done" || activeKind.value === "cc"
      ? row.acted_at || row.submitted_at
      : row.submitted_at;
  return value || "—";
}

async function loadCounts() {
  try {
    counts.value = (await PerfInboxAPI.counts()).data.data;
  } catch {
    counts.value = null;
  }
}

let notificationRevision: number | undefined;
const deptOptionsRevision = ref(0);
let checkingRevision = false;
const {
  isActive: pollingNotifications,
  pause: stopNotifications,
  resume: startNotifications,
} = useIntervalFn(checkNotifications, 30_000, { immediate: false, immediateCallback: true });

async function checkNotifications() {
  if (document.hidden || checkingRevision) return;
  checkingRevision = true;
  try {
    const revision = (await PerfInboxAPI.notificationRevision()).data.data;
    const changed = notificationRevision !== undefined && notificationRevision !== revision;
    notificationRevision = revision;
    if (changed && pollingNotifications.value) {
      deptOptionsRevision.value++;
      await Promise.all([loadCounts(), refreshData()]);
    }
  } catch {
    // 短暂的轮询失败交给下一轮，当前列表仍可手动刷新。
  } finally {
    checkingRevision = false;
  }
}

function resumeNotifications() {
  if (!pollingNotifications.value) startNotifications();
}
onMounted(resumeNotifications);
onActivated(resumeNotifications);
onDeactivated(stopNotifications);

async function loadMeta() {
  try {
    meta.value = (await PerfInboxAPI.meta()).data.data;
  } catch {
    meta.value = null;
  }
}

async function loadPeriodOptions() {
  try {
    const response = await PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 });
    periodOptions.value = response.data.data.items ?? [];
  } catch {
    periodOptions.value = [];
  }
}

watch(
  [activeKind, deptOptionsRevision],
  async ([kind], [previousKind], onCleanup) => {
    let current = true;
    onCleanup(() => {
      current = false;
    });
    if (kind !== previousKind) deptOptions.value = [];
    try {
      const response = await PerfInboxAPI.deptOptions(kind);
      if (current) deptOptions.value = response.data.data ?? [];
    } catch {
      // 筛选项加载失败时仍可查询列表。
    }
  },
  { immediate: true }
);

async function handleKindChange(name: string | number) {
  activeKind.value = name as PerfInboxKind;
  delete searchForm.value.dept_id;
  replaceSearchParams(searchParams());
  await getData();
}

async function handleSearchBarSearch() {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(searchParams());
  await getData();
}

async function onResetSearch() {
  searchForm.value = {};
  await resetSearchParams();
}

const detailVisible = ref(false);
const detailLoading = ref(false);
const detail = ref<PerfInboxDetail | null>(null);
const contractTask = ref<PerfInboxDetail | null>(null);
const contractTaskVisible = ref(false);
let detailRequestId = 0;

function openContractTask(item: PerfInboxDetail) {
  contractTask.value = item;
  detailVisible.value = false;
  contractTaskVisible.value = true;
}

async function refreshAfterTask() {
  contractTaskVisible.value = false;
  deptOptionsRevision.value++;
  await Promise.all([loadCounts(), refreshData(), noticeStore.getApprovalNotifications()]);
}

async function openDetail(
  row: Pick<PerfInboxItem, "biz_type" | "biz_id" | "instance_id" | "task_id">,
  direct = false
) {
  const requestId = ++detailRequestId;
  detail.value = null;
  detailVisible.value = !direct;
  detailLoading.value = true;
  try {
    const response = await PerfInboxAPI.detail({
      biz_type: row.biz_type,
      biz_id: row.biz_id,
      instance_id: row.instance_id ?? undefined,
      task_id: row.task_id ?? undefined,
    });
    if (requestId !== detailRequestId) return;
    detail.value = response.data.data;
    if (direct && detail.value?.actionable_contract) openContractTask(detail.value);
    else detailVisible.value = true;
  } catch {
    if (requestId === detailRequestId) detailVisible.value = false;
  } finally {
    if (requestId === detailRequestId) detailLoading.value = false;
  }
}

watch(
  () => [
    route.path,
    route.query.approvalType,
    route.query.approvalId,
    route.query.approvalInstance,
    route.query.approvalTask,
    route.query.openTask,
  ],
  ([path, type, id, instance, task, openTask]) => {
    if (path !== "/workflow/inbox" || typeof type !== "string") return;
    if (typeof id !== "string" || !/^\d+$/.test(id)) return;
    if (instance != null && (typeof instance !== "string" || !/^\d+$/.test(instance))) return;
    if (task != null && (typeof task !== "string" || !/^\d+$/.test(task))) return;
    void openDetail(
      {
        biz_type: type,
        biz_id: Number(id),
        instance_id: instance == null ? undefined : Number(instance),
        task_id: task == null ? undefined : Number(task),
      },
      openTask === "1"
    );
  },
  { immediate: true }
);

onMounted(async () => {
  await Promise.all([loadCounts(), loadMeta(), loadPeriodOptions()]);
});
</script>
