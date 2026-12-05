<!--
  合约总表（P5.3）：统计卡片（SQL 聚合）+ 多条件筛选 + 宽表 + CSV 导出 + 详情抽屉。
  额外提供「仅看历史在途」与受控兼容重置：只对已提交但没有进行中公共流程实例的
  存量合约开放，操作人限总裁办运营或管理员，重置原因写入审批时间轴与审计日志。
-->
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
          <ElSelect
            v-model="signStatus"
            class="w-40"
            clearable
            :placeholder="t('module_perf.contractSummary.filterSignStatus')"
          >
            <ElOption
              v-for="item in SIGN_OPTIONS"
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
          <ElCheckbox v-model="legacyOnly" @change="applyFilters">
            {{ t("module_perf.contractSummary.legacyOnly") }}
          </ElCheckbox>
          <ElButton type="primary" plain @click="applyFilters">{{
            t("module_perf.contractSummary.search")
          }}</ElButton>
          <ElButton :icon="Download" :loading="exporting" @click="handleExport">
            {{ t("module_perf.contractSummary.export") }}
          </ElButton>
          <ElButton v-if="isAdmin" type="warning" plain @click="openArchive">
            {{ t("module_perf.contractSummary.archive") }}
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

    <PerfContractDetailDrawer
      v-model="detailVisible"
      :contract-id="activeContractId"
      @changed="refreshAll"
    />

    <ElDialog
      v-model="transferVisible"
      :title="t('module_perf.contractSummary.transferTitle')"
      width="520px"
    >
      <div class="space-y-3">
        <div class="text-sm text-(--el-text-color-secondary)">
          {{ transferRow?.dept_name }} · {{ transferRow?.party_b_name || "—" }}
        </div>
        <ElSelect
          v-model="transferUserId"
          filterable
          :loading="userLoading"
          style="width: 100%"
          :placeholder="t('module_perf.contractSummary.transferOwner')"
        >
          <ElOption
            v-for="item in userOptions"
            :key="item.id"
            :label="`${item.name}（${item.username}）`"
            :value="item.id ?? 0"
            :disabled="!item.id"
          />
        </ElSelect>
        <ElInput
          v-model="transferReason"
          type="textarea"
          :rows="3"
          :placeholder="t('module_perf.contractSummary.transferReason')"
        />
      </div>
      <template #footer>
        <ElButton @click="transferVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="primary"
          :loading="transferLoading"
          :disabled="!transferUserId || !transferReason.trim()"
          @click="handleTransfer"
        >
          {{ t("module_perf.contractSummary.transferConfirm") }}
        </ElButton>
      </template>
    </ElDialog>

    <ElDialog
      v-model="archiveVisible"
      :title="t('module_perf.contractSummary.archive')"
      width="520px"
    >
      <div class="space-y-3">
        <ElSelect
          v-model="archivePeriodCode"
          style="width: 100%"
          :placeholder="t('module_perf.contractSummary.archivePeriod')"
        >
          <ElOption
            v-for="item in periods"
            :key="item.id"
            :label="`${item.period_code} · ${item.name}`"
            :value="item.period_code"
          />
        </ElSelect>
        <ElInput
          v-model="archiveReason"
          type="textarea"
          :rows="3"
          :placeholder="t('module_perf.contractSummary.archiveReason')"
        />
        <ElAlert type="warning" :closable="false" show-icon>
          {{ t("module_perf.contractSummary.archiveHint") }}
        </ElAlert>
      </div>
      <template #footer>
        <ElButton @click="archiveVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="warning"
          :loading="archiveLoading"
          :disabled="!archivePeriodCode"
          @click="handleArchive"
        >
          {{ t("module_perf.contractSummary.archiveConfirm") }}
        </ElButton>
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
import { ElMessage, ElMessageBox, ElTag } from "element-plus";
import { useUserStore } from "@stores";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractFilter,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractStats,
} from "@/api/module_perf/contract";
import PerfUserAPI, { type PerfUserItem } from "@/api/module_perf/user";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import {
  CONTRACT_SIGN_META,
  CONTRACT_STATUS_META,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();

const STATUS_OPTIONS = (Object.keys(CONTRACT_STATUS_META) as ContractApprovalStatus[]).map(
  (value) => ({ value, labelKey: CONTRACT_STATUS_META[value].labelKey })
);
const SIGN_OPTIONS = (Object.keys(CONTRACT_SIGN_META) as ContractSignStatus[]).map((value) => ({
  value,
  labelKey: CONTRACT_SIGN_META[value].labelKey,
}));

const periods = ref<PerfContractPeriodOption[]>([]);
const periodId = ref<number>();
const approvalStatus = ref<ContractApprovalStatus>();
const signStatus = ref<ContractSignStatus>();
const keyword = ref("");
const legacyOnly = ref(false);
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
const activeContractId = ref<number>();
const userStore = useUserStore();
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));

const transferVisible = ref(false);
const transferRow = ref<PerfContractItem>();
const transferUserId = ref<number>();
const transferReason = ref("");
const transferLoading = ref(false);
const userLoading = ref(false);
const userOptions = ref<PerfUserItem[]>([]);

const archiveVisible = ref(false);
const archivePeriodCode = ref("");
const archiveReason = ref("");
const archiveLoading = ref(false);

function rowActions(row: PerfContractItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.myContract.viewDetail"),
      artType: "view",
      perm: "module_perf:contract:query",
      run: () => openDetail(row),
    },
    {
      key: "transfer",
      label: t("module_perf.contractSummary.transferTitle"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      disabled: !isAdmin.value || row.archived,
      run: () => void openTransfer(row),
    },
    {
      key: "reset",
      label: t("module_perf.contractVersion.legacyReset"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      disabled: !row.can_reset_legacy,
      run: () => void handleResetLegacy(row),
    },
  ];
}

function openDetail(row: PerfContractItem): void {
  if (!row.id) return;
  activeContractId.value = row.id;
  detailVisible.value = true;
}

async function openTransfer(row: PerfContractItem): Promise<void> {
  if (!row.id || row.archived) return;
  transferRow.value = row;
  transferUserId.value = undefined;
  transferReason.value = "";
  transferVisible.value = true;
  userLoading.value = true;
  try {
    const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100 });
    userOptions.value = res.data.data?.items ?? [];
  } finally {
    userLoading.value = false;
  }
}

async function handleTransfer(): Promise<void> {
  const row = transferRow.value;
  if (!row?.id || !transferUserId.value || !transferReason.value.trim()) return;
  transferLoading.value = true;
  try {
    await PerfContractAPI.transferContract({
      contract_id: row.id,
      new_party_b_id: transferUserId.value,
      reason: transferReason.value.trim(),
    });
    ElMessage.success(t("module_perf.contractSummary.transferSuccess"));
    transferVisible.value = false;
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    transferLoading.value = false;
  }
}

function openArchive(): void {
  archivePeriodCode.value =
    periods.value.find((item) => item.id === periodId.value)?.period_code ??
    periods.value[0]?.period_code ??
    "";
  archiveReason.value = "";
  archiveVisible.value = true;
}

async function handleArchive(): Promise<void> {
  if (!archivePeriodCode.value || archiveLoading.value) return;
  archiveLoading.value = true;
  try {
    const res = await PerfContractAPI.archiveContract({
      period_code: archivePeriodCode.value,
      reason: archiveReason.value.trim(),
    });
    const result = res.data.data;
    ElMessage.success(
      t("module_perf.contractSummary.archiveResult", {
        archived: result?.archived_count ?? 0,
        skipped: result?.skipped_count ?? 0,
      })
    );
    archiveVisible.value = false;
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    archiveLoading.value = false;
  }
}

async function handleResetLegacy(row: PerfContractItem): Promise<void> {  if (!row.id || !row.can_reset_legacy) return;
  let reason: string;
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.contractVersion.legacyResetHint"),
      t("module_perf.contractVersion.legacyReset"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.contractVersion.confirmReset"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
        inputType: "textarea",
        inputPlaceholder: t("module_perf.contractVersion.legacyResetPlaceholder"),
        inputValidator: (value: string) =>
          Boolean(value?.trim()) || t("module_perf.contractVersion.legacyResetRequired"),
      }
    );
    reason = result.value.trim();
  } catch {
    return;
  }
  try {
    await PerfContractAPI.resetLegacyContract({ contract_id: row.id, reason });
    ElMessage.success(t("module_perf.contractVersion.legacyResetSuccess"));
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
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
        width: 140,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_STATUS_META[row.approval_status ?? "draft"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "sign_status",
        label: t("module_perf.contractSummary.col.signStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "legacy_in_flight",
        label: t("module_perf.contractVersion.legacyTag"),
        width: 120,
        formatter: (row: PerfContractItem) =>
          row.legacy_in_flight
            ? h(ElTag, { size: "small", type: "danger", effect: "plain" }, () =>
                t("module_perf.contractVersion.legacyTag")
              )
            : "—",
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
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `V${row.version_no}` : "—"),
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
        width: 150,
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
    const res = await PerfContractAPI.statsContract(currentQuery());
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
    sign_status: signStatus.value,
    keyword: keyword.value.trim() || undefined,
    legacy_only: legacyOnly.value ? true : undefined,
  };
}

async function loadData(): Promise<void> {
  const query = currentQuery();
  searchParams.period_id = query.period_id;
  searchParams.approval_status = query.approval_status;
  searchParams.sign_status = query.sign_status;
  searchParams.keyword = query.keyword;
  searchParams.legacy_only = query.legacy_only;
  await getData();
}

function applyFilters(): void {
  void loadData();
  void loadStats();
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadData(), loadStats()]);
}

function csvCell(value: unknown): string {
  const text = value === null || value === undefined ? "" : String(value);
  return `"${text.replace(/"/g, '""')}"`;
}

async function handleExport(): Promise<void> {
  exporting.value = true;
  try {
    // 导出全部匹配行：接口单页上限 100，按 has_next 继续取页，避免只导出第一页
    const rows: PerfContractItem[] = [];
    let pageNo = 1;
    let hasNext = true;
    while (hasNext && pageNo <= 100) {
      const res = await PerfContractAPI.summaryContract({
        ...currentQuery(),
        page_no: pageNo,
        page_size: 100,
      });
      const page = res.data.data;
      rows.push(...(page?.items ?? []));
      hasNext = page?.has_next === true;
      pageNo += 1;
    }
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
      t("module_perf.contractVersion.version"),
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
          t(CONTRACT_STATUS_META[row.approval_status ?? "draft"].labelKey),
          t(CONTRACT_SIGN_META[row.sign_status ?? "unsigned"].labelKey),
          row.target_count ?? 0,
          row.weight_total ?? "",
          row.cap_score_total ?? "",
          row.version_no ? `V${row.version_no}` : "",
          row.owner_name,
          row.updated_time,
        ]
          .map(csvCell)
          .join(",")
      );
    }
    const blob = new Blob([`${String.fromCharCode(0xfeff)}${lines.join("\n")}`], {
      type: "text/csv;charset=utf-8",
    });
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

watch([periodId, approvalStatus, signStatus], () => applyFilters());

onMounted(async () => {
  await loadPeriods();
  await loadStats();
});
</script>
