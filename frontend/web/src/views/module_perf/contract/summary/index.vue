<!-- 合约总表：统计卡片（真实计数）+ 多条件筛选 + 宽表 + CSV 导出 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.contractSummary.title") }}</b>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractSummary.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElSelect
            v-model="periodId"
            class="w-40"
            clearable
            :placeholder="t('module_perf.contractSummary.filterPeriod')"
          >
            <ElOption
              v-for="item in periods"
              :key="item.id"
              :label="`${item.period_code} · ${item.name}`"
              :value="item.id"
            />
          </ElSelect>
          <ElSelect
            v-model="approvalStatus"
            class="w-40"
            clearable
            :placeholder="t('module_perf.contractSummary.filterStatus')"
          >
            <ElOption
              v-for="item in STATUS_OPTIONS"
              :key="item.value"
              :label="t(item.labelKey)"
              :value="item.value"
            />
          </ElSelect>
          <ElInput
            v-model="keyword"
            class="w-48"
            clearable
            :placeholder="t('module_perf.contractSummary.filterKeyword')"
            @keyup.enter="applyFilters"
          />
          <ElButton type="primary" plain @click="applyFilters">{{
            t("module_perf.contractSummary.search")
          }}</ElButton>
          <ElButton :icon="Download" :loading="exporting" @click="handleExport">
            {{ t("module_perf.contractSummary.export") }}
          </ElButton>
        </div>
      </div>
    </ElCard>

    <div class="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-6">
      <ElCard v-for="card in statCards" :key="card.key" class="fa-card-xs mt-0" shadow="hover">
        <div class="text-xs text-(--el-text-color-secondary)">{{ t(card.labelKey) }}</div>
        <div class="mt-1 text-2xl font-semibold" :class="card.class">{{ card.value }}</div>
      </ElCard>
    </div>

    <ElCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,columns"
        :loading="loading"
        @refresh="loadData"
      />
      <ElAlert v-if="error" type="error" :closable="false" show-icon class="mb-2">
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadData">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>
      <FaTable
        row-key="id"
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        :empty-text="t('module_perf.contractSummary.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <ElDialog
      v-model="detailVisible"
      :title="t('module_perf.myContract.detailTitle')"
      width="980px"
    >
      <div v-if="detail" class="flex flex-col gap-3">
        <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div class="min-w-0">
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractSummary.col.dept") }}
            </div>
            <div class="truncate text-sm">{{ detail.dept_name || "—" }}</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractSummary.col.period") }}
            </div>
            <div class="truncate text-sm">{{ detail.period_code || "—" }}</div>
          </div>
          <div class="min-w-0">
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.myContract.signStatus") }}
            </div>
            <div class="truncate text-sm">
              {{ t(SIGN_META[detail.sign_status ?? "unsigned"].labelKey) }}
            </div>
          </div>
          <div class="min-w-0">
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractSummary.col.owner") }}
            </div>
            <div class="truncate text-sm">{{ detail.owner_name || "—" }}</div>
          </div>
        </div>
        <div>
          <b class="text-sm">{{ t("module_perf.myContract.targetsTitle") }}</b>
          <ElTable :data="detail.targets ?? []" row-key="uuid" border size="small" class="mt-2">
            <ElTableColumn
              type="index"
              width="48"
              :label="t('module_perf.contractTarget.col.seq')"
            />
            <ElTableColumn
              prop="index_name"
              :label="t('module_perf.contractTarget.col.index')"
              min-width="180"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="index_type"
              :label="t('module_perf.contractTarget.col.type')"
              width="120"
            />
            <ElTableColumn
              prop="annual_target"
              :label="t('module_perf.contractTarget.col.target')"
              min-width="120"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="weight"
              :label="t('module_perf.contractTarget.col.weight')"
              width="90"
            >
              <template #default="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              prop="cap_score"
              :label="t('module_perf.contractTarget.col.capScore')"
              width="100"
            >
              <template #default="{ row }">{{
                row.cap_score ? `${row.cap_score}分` : "—"
              }}</template>
            </ElTableColumn>
            <template #empty>
              <ElEmpty :image-size="50" :description="t('module_perf.myContract.noTargets')" />
            </template>
          </ElTable>
        </div>
      </div>
      <template #footer>
        <ElButton type="primary" @click="detailVisible = false">{{
          t("module_perf.myContract.close")
        }}</ElButton>
      </template>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfContractSummary",
  inheritAttrs: false,
});

import { Download } from "@element-plus/icons-vue";
import { ElMessage, ElTag } from "element-plus";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractDetail,
  type PerfContractFilter,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractStats,
} from "@/api/module_perf/contract";
import { renderTableOperationCell, type TableOperationAction } from "@utils";

const { t } = useI18n();

const STATUS_META: Record<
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

const SIGN_META: Record<
  ContractSignStatus,
  { type: "info" | "warning" | "primary" | "success"; labelKey: string }
> = {
  unsigned: { type: "info", labelKey: "module_perf.contract.signStatus.unsigned" },
  sign_initiated: { type: "warning", labelKey: "module_perf.contract.signStatus.sign_initiated" },
  party_b_signed: { type: "primary", labelKey: "module_perf.contract.signStatus.party_b_signed" },
  both_signed: { type: "success", labelKey: "module_perf.contract.signStatus.both_signed" },
};

const STATUS_OPTIONS = (Object.keys(STATUS_META) as ContractApprovalStatus[]).map((value) => ({
  value,
  labelKey: STATUS_META[value].labelKey,
}));

const periods = ref<PerfContractPeriodOption[]>([]);
const periodId = ref<number>();
const approvalStatus = ref<ContractApprovalStatus>();
const keyword = ref("");
const stats = ref<PerfContractStats>({
  total: 0,
  submitted: 0,
  in_approval: 0,
  approved: 0,
  signed: 0,
  rejected: 0,
});
const exporting = ref(false);
const detailVisible = ref(false);
const detail = ref<PerfContractDetail | null>(null);

function rowActions(row: PerfContractItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.myContract.viewDetail"),
      artType: "view",
      perm: "module_perf:contract:query",
      run: () => void openDetail(row),
    },
  ];
}

async function openDetail(row: PerfContractItem): Promise<void> {
  if (!row.id) return;
  try {
    const res = await PerfContractAPI.detailContract(row.id);
    detail.value = res.data.data ?? null;
    detailVisible.value = true;
  } catch (error: unknown) {
    const response = (error as { response?: { data?: { msg?: string } } })?.response;
    ElMessage.error(response?.data?.msg || t("module_perf.pageState.errorDesc"));
  }
}

const statCards = computed(() => [
  {
    key: "total",
    labelKey: "module_perf.contractSummary.stats.total",
    value: stats.value.total,
    class: "text-(--el-color-primary)",
  },
  {
    key: "submitted",
    labelKey: "module_perf.contractSummary.stats.submitted",
    value: stats.value.submitted,
    class: "",
  },
  {
    key: "inApproval",
    labelKey: "module_perf.contractSummary.stats.inApproval",
    value: stats.value.in_approval,
    class: "text-(--el-color-warning)",
  },
  {
    key: "approved",
    labelKey: "module_perf.contractSummary.stats.approved",
    value: stats.value.approved,
    class: "text-(--el-color-success)",
  },
  {
    key: "signed",
    labelKey: "module_perf.contractSummary.stats.signed",
    value: stats.value.signed,
    class: "text-(--el-color-success)",
  },
  {
    key: "rejected",
    labelKey: "module_perf.contractSummary.stats.rejected",
    value: stats.value.rejected,
    class: "text-(--el-color-danger)",
  },
]);

const {
  columns,
  columnChecks,
  data,
  loading,
  error,
  pagination,
  searchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: PerfContractAPI.summaryContract,
    apiParams: { page_no: 1, page_size: 10 },
    immediate: true,
    columnsFactory: () => [
      {
        prop: "dept_name",
        label: t("module_perf.contractSummary.col.dept"),
        minWidth: 160,
        showOverflowTooltip: true,
      },
      {
        prop: "dept_type",
        label: t("module_perf.contractSummary.col.deptType"),
        width: 120,
        formatter: (row: PerfContractItem) => row.dept_type || "—",
      },
      {
        prop: "period_code",
        label: t("module_perf.contractSummary.col.period"),
        width: 100,
        formatter: (row: PerfContractItem) => row.period_code ?? "—",
      },
      {
        prop: "approval_status",
        label: t("module_perf.contractSummary.col.approvalStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = STATUS_META[row.approval_status ?? "draft"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "sign_status",
        label: t("module_perf.contractSummary.col.signStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "target_count",
        label: t("module_perf.contractSummary.col.targetCount"),
        width: 100,
        formatter: (row: PerfContractItem) => String(row.target_count ?? 0),
      },
      {
        prop: "weight_total",
        label: t("module_perf.contractSummary.col.weightTotal"),
        width: 110,
        formatter: (row: PerfContractItem) => (row.weight_total ? `${row.weight_total}%` : "—"),
      },
      {
        prop: "cap_score_total",
        label: t("module_perf.contractSummary.col.capTotal"),
        width: 120,
        formatter: (row: PerfContractItem) =>
          row.cap_score_total ? `${row.cap_score_total}分` : "—",
      },
      {
        prop: "owner_name",
        label: t("module_perf.contractSummary.col.owner"),
        width: 120,
        formatter: (row: PerfContractItem) => row.owner_name || "—",
      },
      {
        prop: "updated_time",
        label: t("module_perf.contractSummary.col.updatedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => row.updated_time ?? "—",
      },
      {
        prop: "operation",
        label: t("module_perf.pendingSign.operation"),
        width: 100,
        align: "center",
        fixed: "right",
        formatter: (row: PerfContractItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-center gap-1",
          }),
      },
    ],
  },
});

async function loadPeriods(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
  } catch {
    periods.value = [];
  }
}

async function loadStats(): Promise<void> {
  try {
    const res = await PerfContractAPI.statsContract({
      period_id: periodId.value,
      approval_status: approvalStatus.value,
      keyword: keyword.value.trim() || undefined,
    });
    stats.value = res.data.data ?? {
      total: 0,
      submitted: 0,
      in_approval: 0,
      approved: 0,
      signed: 0,
      rejected: 0,
    };
  } catch {
    // 统计失败不清空表格，卡片保持上次值
  }
}

function currentQuery(): PerfContractFilter {
  return {
    period_id: periodId.value,
    approval_status: approvalStatus.value,
    keyword: keyword.value.trim() || undefined,
  };
}

async function loadData(): Promise<void> {
  const query = currentQuery();
  searchParams.period_id = query.period_id;
  searchParams.approval_status = query.approval_status;
  searchParams.keyword = query.keyword;
  await getData();
}

function applyFilters(): void {
  void loadData();
  void loadStats();
}

function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  return `"${text.replace(/"/g, '""')}"`;
}

async function handleExport(): Promise<void> {
  exporting.value = true;
  try {
    const res = await PerfContractAPI.summaryContract({
      ...currentQuery(),
      page_no: 1,
      page_size: 100,
    });
    const rows = res.data.data?.items ?? [];
    if (!rows.length) {
      ElMessage.warning(t("module_perf.contractSummary.exportEmpty"));
      return;
    }
    const headers = [
      t("module_perf.contractSummary.col.dept"),
      t("module_perf.contractSummary.col.deptType"),
      t("module_perf.contractSummary.col.period"),
      t("module_perf.contractSummary.col.approvalStatus"),
      t("module_perf.contractSummary.col.signStatus"),
      t("module_perf.contractSummary.col.targetCount"),
      t("module_perf.contractSummary.col.weightTotal"),
      t("module_perf.contractSummary.col.capTotal"),
      t("module_perf.contractSummary.col.owner"),
      t("module_perf.contractSummary.col.updatedAt"),
    ];
    const lines = [headers.map(csvCell).join(",")];
    for (const row of rows) {
      lines.push(
        [
          row.dept_name,
          row.dept_type,
          row.period_code,
          t(STATUS_META[row.approval_status ?? "draft"].labelKey),
          t(SIGN_META[row.sign_status ?? "unsigned"].labelKey),
          row.target_count ?? 0,
          row.weight_total ?? "",
          row.cap_score_total ?? "",
          row.owner_name,
          row.updated_time,
        ]
          .map(csvCell)
          .join(",")
      );
    }
    const blob = new Blob([`\uFEFF${lines.join("\n")}`], { type: "text/csv;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = `contract-summary-${new Date().toISOString().slice(0, 10)}.csv`;
    link.click();
    URL.revokeObjectURL(link.href);
    ElMessage.success(t("module_perf.contractSummary.exportSuccess", { count: rows.length }));
  } catch {
    ElMessage.error(t("module_perf.contractSummary.exportFailed"));
  } finally {
    exporting.value = false;
  }
}

watch(periodId, () => applyFilters());
watch(approvalStatus, () => applyFilters());

onMounted(async () => {
  await loadPeriods();
  await loadStats();
});
</script>
