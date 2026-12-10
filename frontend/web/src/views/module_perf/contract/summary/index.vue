<!--
  合约总表（P5.3）：统计卡片（SQL 聚合）+ 多条件筛选 + 宽表 + CSV 导出 + 详情抽屉。
  额外提供「仅看历史在途」与受控兼容重置：只对已提交但没有进行中公共流程实例的
  存量合约开放，操作人限总裁办运营或管理员，重置原因写入审批时间轴与审计日志。
-->
<template>
  <div class="fa-full-height">
    <!-- 顶部全局动作栏：仅运营 / 管理员可见 -->
    <div v-if="isAdmin || isOps" class="flex shrink-0 flex-wrap items-center gap-2">
      <ElButton type="primary" disabled>
        {{ t("module_perf.contractSummary.batchLaunch") }}
      </ElButton>
      <ElButton type="warning" plain disabled>
        {{ t("module_perf.contractSummary.batchRemind") }}
      </ElButton>
      <span class="text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.contractSummary.batchPendingBackend") }}
      </span>
    </div>

    <FaStatGroup class="mt-3 shrink-0" :items="statCards" />

    <FaSearchBar
      v-model="searchForm"
      class="mt-3"
      :items="searchItems"
      :span="4"
      label-width="auto"
      field-flex="0 1 14.5rem"
      :show-expand="false"
      @search="handleSearch"
      @reset="handleSearchReset"
    />

    <ElCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,size,columns"
        :loading="loading"
        @refresh="refreshAll"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.contract.total", { count: pagination.total }) }}
            </span>
            <ElButton v-if="isAdmin" type="warning" plain @click="openArchive">
              {{ t("module_perf.contractSummary.archive") }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>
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
        :size="tableStore.tableSize"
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

import { ElButton, ElMessage, ElMessageBox, ElTag } from "element-plus";
import { useTableStore, useUserStore } from "@stores";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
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
import { checkPerm } from "@/utils/checkPerm";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import {
  CONTRACT_SIGN_META,
  CONTRACT_SIGN_OPTIONS,
  CONTRACT_STATUS_META,
  CONTRACT_STATUS_OPTIONS,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();
const tableStore = useTableStore();

interface SummarySearchForm {
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  sign_status?: ContractSignStatus;
  dept_id?: number;
  incomplete_only?: boolean;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const depts = ref<Array<{ dept_id: number; dept_name: string }>>([]);
const searchForm = ref<SummarySearchForm>({});
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.contract.filter.period"),
    key: "period_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.periodAll"),
      clearable: true,
      options: periodSelectOptions(periods.value, true),
    },
  },
  {
    label: t("module_perf.contract.filter.approvalStatus"),
    key: "approval_status",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.approvalStatusAll"),
      clearable: true,
      options: CONTRACT_STATUS_OPTIONS.map((item) => ({
        label: t(item.labelKey),
        value: item.value,
      })),
    },
  },
  {
    label: t("module_perf.contract.filter.signStatus"),
    key: "sign_status",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.signStatusAll"),
      clearable: true,
      options: CONTRACT_SIGN_OPTIONS.map((item) => ({
        label: t(item.labelKey),
        value: item.value,
      })),
    },
  },
  {
    label: t("module_perf.contract.filter.dept"),
    key: "dept_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.deptAll"),
      clearable: true,
      filterable: true,
      options: depts.value.map((item) => ({ label: item.dept_name, value: item.dept_id })),
    },
  },
  {
    label: "",
    key: "incomplete_only",
    type: "checkbox",
    slots: { default: () => t("module_perf.contractSummary.incompleteOnly") },
  },
]);
const stats = ref<PerfContractStats>({
  total: 0,
  submitted: 0,
  in_approval: 0,
  approved: 0,
  signed: 0,
  rejected: 0,
});
const detailVisible = ref(false);
const activeContractId = ref<number>();
const userStore = useUserStore();
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const isOps = computed(() =>
  Boolean(
    userStore.info?.roles?.some((role: { code?: string }) => role.code === "president_office_ops")
  )
);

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
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_perf.myContract.viewDetail"),
      artType: "view",
      perm: "module_perf:contract:query",
      run: () => openDetail(row),
    },
  ];
  if (isAdmin.value || isOps.value) {
    actions.push({
      key: "remind",
      label: t("module_perf.contractSummary.remind"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      disabled: row.sign_status === "both_signed" || row.archived,
      run: () => ElMessage.info(t("module_perf.contractSummary.batchPendingBackend")),
    });
  }
  actions.push(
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
    }
  );
  return actions;
}

/** 行内「发起考核」：与顶部批量入口同一权限口径；仅已签约归档可点，后端未接入前只提示 */
const canLaunch = computed(
  () => (isAdmin.value || isOps.value) && checkPerm("module_perf:contract:edit")
);

function handleLaunch(row: PerfContractItem): void {
  if (row.sign_status !== "both_signed" || row.archived) return;
  ElMessage.info(t("module_perf.contractSummary.batchPendingBackend"));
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
    periods.value.find((item) => item.id === searchForm.value.period_id)?.period_code ??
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

async function handleResetLegacy(row: PerfContractItem): Promise<void> {
  if (!row.id || !row.can_reset_legacy) return;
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
    label: t("module_perf.contractSummary.stats.total"),
    value: stats.value.total,
    theme: "neutral" as const,
  },
  {
    key: "submitted",
    label: t("module_perf.contractSummary.stats.submitted"),
    value: stats.value.submitted,
    class: "",
  },
  {
    key: "inApproval",
    label: t("module_perf.contractSummary.stats.inApproval"),
    value: stats.value.in_approval,
    theme: "data" as const,
  },
  {
    key: "approved",
    label: t("module_perf.contractSummary.stats.approved"),
    value: stats.value.approved,
    tone: "success" as const,
  },
  {
    key: "signed",
    label: t("module_perf.contractSummary.stats.signed"),
    value: stats.value.signed,
    tone: "success" as const,
  },
  {
    key: "rejected",
    label: t("module_perf.contractSummary.stats.rejected"),
    value: stats.value.rejected,
    tone: "danger" as const,
  },
]);

/** 当前卡点：后端未单独返回时，按审批/签约状态推导责任角色 */
function currentHolder(row: PerfContractItem): { label: string; stayDays: number } {
  const days = daysSince(row.updated_time || row.submitted_time);
  if (row.sign_status === "both_signed") {
    return { label: t("module_perf.contractSummary.holder.done"), stayDays: 0 };
  }
  if (row.sign_status === "sign_rejected") {
    return { label: t("module_perf.contractSummary.holder.ops"), stayDays: days };
  }
  if (row.approval_status === "rejected") {
    return {
      label: row.party_b_name || t("module_perf.contractSummary.holder.partyB"),
      stayDays: days,
    };
  }
  if (row.approval_status === "pending_emt") {
    return { label: row.emt_name || t("module_perf.contractSummary.holder.emt"), stayDays: days };
  }
  if (row.approval_status === "pending_review") {
    return { label: t("module_perf.contractSummary.holder.ops"), stayDays: days };
  }
  if (row.approval_status === "pending_coo") {
    return { label: t("module_perf.contractSummary.holder.coo"), stayDays: days };
  }
  if (row.approval_status === "pending_ceo") {
    return { label: t("module_perf.contractSummary.holder.ceo"), stayDays: days };
  }
  if (row.approval_status === "ceo_approved") {
    if (row.sign_status === "unsigned") {
      return { label: t("module_perf.contractSummary.holder.opsInitiate"), stayDays: days };
    }
    if (row.sign_status === "sign_initiated") {
      return {
        label: row.party_b_name || t("module_perf.contractSummary.holder.partyB"),
        stayDays: days,
      };
    }
    if (row.sign_status === "party_b_signed") {
      return {
        label: row.party_a_name || t("module_perf.contractSummary.holder.partyA"),
        stayDays: days,
      };
    }
  }
  if (row.approval_status === "draft") {
    return { label: t("module_perf.contractSummary.holder.draft"), stayDays: days };
  }
  return { label: "—", stayDays: days };
}

function daysSince(value?: string | null): number {
  if (!value) return 0;
  const time = new Date(value.replace(" ", "T")).getTime();
  if (!Number.isFinite(time)) return 0;
  return Math.max(0, Math.floor((Date.now() - time) / 86_400_000));
}

const {
  columns,
  columnChecks,
  data,
  loading,
  error,
  pagination,
  getData,
  replaceSearchParams,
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
        prop: "current_holder",
        label: t("module_perf.contractSummary.col.currentHolder"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => {
          const info = currentHolder(row);
          const children = [h("span", info.label)];
          if (info.stayDays >= 3) {
            children.push(
              h(ElTag, { size: "small", type: "danger", effect: "plain" }, () =>
                t("module_perf.contractSummary.stayDays", { days: info.stayDays })
              )
            );
          } else if (info.stayDays > 0) {
            children.push(
              h(
                "span",
                { class: "text-xs text-(--el-text-color-secondary)" },
                `${info.stayDays}${t("module_perf.contractSummary.days")}`
              )
            );
          }
          return h("div", { class: "flex flex-wrap items-center gap-1" }, children);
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
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `${row.version_no}.0` : "—"),
      },
      {
        prop: "party_b_name",
        label: t("module_perf.contractSummary.col.partyB"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.party_b_name || row.owner_name || "—",
      },
      {
        prop: "party_a_name",
        label: t("module_perf.contractSummary.col.partyA"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.party_a_name || "—",
      },
      {
        prop: "emt_name",
        label: t("module_perf.contractSummary.col.emt"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.emt_name || "—",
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
        width: 300,
        align: "center",
        fixed: "right",
        formatter: (row: PerfContractItem) =>
          h("div", { class: "inline-flex flex-wrap items-center justify-center gap-2" }, [
            renderTableOperationCell(rowActions(row), {
              wrapperClass: "inline-flex flex-wrap items-center justify-center gap-1",
            }),
            canLaunch.value
              ? h(
                  ElButton,
                  {
                    size: "small",
                    type: "primary",
                    link: true,
                    disabled: row.sign_status !== "both_signed" || row.archived,
                    onClick: () => handleLaunch(row),
                  },
                  () => t("module_perf.contractSummary.launch")
                )
              : null,
          ]),
      },
    ],
  },
});

async function loadPeriods(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    depts.value = res.data.data?.depts ?? [];
  } catch {
    periods.value = [];
    depts.value = [];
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
  const form = searchForm.value;
  return {
    period_id: form.period_id,
    approval_status: form.approval_status,
    sign_status: form.sign_status,
    dept_id: form.dept_id,
    incomplete_only: form.incomplete_only === true ? true : undefined,
  };
}

async function loadData(): Promise<void> {
  replaceSearchParams(currentQuery());
  await getData();
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadData(), loadStats()]);
}

async function handleSearch(): Promise<void> {
  await refreshAll();
}

async function handleSearchReset(): Promise<void> {
  searchForm.value = {};
  await refreshAll();
}

onMounted(async () => {
  await loadPeriods();
  await loadStats();
});
</script>
