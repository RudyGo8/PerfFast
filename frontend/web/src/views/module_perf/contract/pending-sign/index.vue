<!--
  合约签署（P5.3）：签约状态列表（待运营发起 → 待乙方签约 → 待甲方签约 → 已归档生效 / 拒签待运营处理）。
  审批通过后由总裁办运营发起签约；签署按钮以后端 `can_sign` / `sign_party` 为准，
  发起按钮以 `can_initiate` 为准；签约方拒签后退回运营修改并重新审批。
  1209 评审：筛选栏只用 5 个下拉（考核周期 / 签约状态 / 部门 / 签约甲方 / 签约乙方），无文本搜索框；
  统计卡点击即把签约状态下拉切到对应状态。详情抽屉展示指标、历史意见、签署记录与版本。
  进入页面默认「待我签约」：列表只展示当前用户需要处理的合约（后端 `mine=true`）。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-model="searchForm"
      :items="searchItems"
      :span="4"
      label-width="auto"
      :show-expand="false"
      @search="handleSearch"
      @reset="handleSearchReset"
    />

    <FaStatGroup
      v-if="showOverview"
      class="mt-3 shrink-0"
      :items="statCards"
      @select="handleStatClick"
    />

    <FaCard class="fa-table-card">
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
            <ElButton
              v-if="canInitiateAll && stats.init > 0"
              type="primary"
              plain
              :loading="batchInitiating"
              @click="handleInitiateAll"
            >
              {{ t("module_perf.pendingSign.initiateAll") }}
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
        :empty-text="t('module_perf.pendingSign.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <PerfContractDetailDrawer
      v-model="detailVisible"
      :contract-id="activeContractId"
      @changed="loadData"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPendingSign",
  inheritAttrs: false,
});

import { ElMessage, ElMessageBox, ElTag } from "element-plus";
import { useTableStore, useUserStore } from "@stores";
import { formatToDateTime } from "@utils";
import { useAuth } from "@/hooks/core/useAuth";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type PerfContractDeptOption,
  type PerfContractItem,
  type PerfContractPeriodOption,
} from "@/api/module_perf/contract";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import {
  CONTRACT_SIGN_META,
  periodSelectOptions,
  resolveApiError,
  signPartyLabelKey,
} from "../components/contract-meta";

const { t } = useI18n();
const tableStore = useTableStore();
const userStore = useUserStore();
const { hasAuth } = useAuth();

/** 签约状态筛选值：mine 表示只看当前用户待处理的合约；其余与后端 pending-sign 的 tab 一一对应 */
type SignStatus =
  | "all"
  | "mine"
  | "pending_init"
  | "pending_b"
  | "pending_a"
  | "pending_rejected"
  | "signed";

/** 签约状态下拉项：与统计卡同一口径 */
const SIGN_STATUS_OPTIONS: Array<{ value: Exclude<SignStatus, "all">; labelKey: string }> = [
  { value: "mine", labelKey: "module_perf.pendingSign.overview.mine" },
  { value: "pending_init", labelKey: "module_perf.pendingSign.overview.init" },
  { value: "pending_b", labelKey: "module_perf.pendingSign.overview.pendingB" },
  { value: "pending_a", labelKey: "module_perf.pendingSign.overview.pendingA" },
  { value: "signed", labelKey: "module_perf.pendingSign.overview.signed" },
  { value: "pending_rejected", labelKey: "module_perf.pendingSign.overview.rejected" },
];

const stats = reactive({ mine: 0, init: 0, b: 0, a: 0, signed: 0, rejected: 0 });

/** 签约总览只对运营/管理员/只读高层展示；签约双方聚焦个人待签任务 */
const showOverview = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  return (
    roles.some((code) =>
      ["president_office_ops", "admin", "superuser", "ceo", "coo", "emt"].includes(code)
    ) || hasAuth("module_perf:contract:approve")
  );
});

/** 拒签运营处理入口：仅运营/管理员可见；在线修订与重新发起待后端接入 */
const canOpsHandle = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  return roles.includes("president_office_ops") || Boolean(userStore.basicInfo.admin_privilege);
});

/** 一键发起签约：与单行发起同一角色闸门与权限 */
const canInitiateAll = computed(() => canOpsHandle.value && hasAuth("module_perf:contract:edit"));

interface SignSearchForm {
  period_id?: number;
  tab?: Exclude<SignStatus, "all">;
  dept_id?: number;
  party_a_id?: number;
  party_b_id?: number;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const depts = ref<PerfContractDeptOption[]>([]);
/** 签约甲乙双方候选：复用部门选项里的人员映射，避免拉取全量用户 */
const partyAOptions = computed(() => {
  const seen = new Map<number, string>();
  for (const item of depts.value) {
    if (item.party_a_id && !seen.has(item.party_a_id)) {
      seen.set(item.party_a_id, item.party_a_name || item.dept_name);
    }
  }
  return [...seen].map(([value, label]) => ({ label, value }));
});
const partyBOptions = computed(() => {
  const seen = new Map<number, string>();
  for (const item of depts.value) {
    if (item.party_b_id && !seen.has(item.party_b_id)) {
      seen.set(item.party_b_id, item.party_b_name || item.dept_name);
    }
  }
  return [...seen].map(([value, label]) => ({ label, value }));
});
const searchForm = ref<SignSearchForm>({});
const statsByStatus = computed(
  () =>
    ({
      mine: { value: stats.mine, tone: "emphasis" },
      pending_init: { value: stats.init, tone: "primary" },
      pending_b: { value: stats.b, tone: "warning" },
      pending_a: { value: stats.a, tone: "warning" },
      signed: { value: stats.signed, tone: "success" },
      pending_rejected: { value: stats.rejected, tone: "danger" },
    }) as const
);
const statCards = computed(() =>
  SIGN_STATUS_OPTIONS.map(({ value, labelKey }) => ({
    key: value,
    label: t(labelKey),
    active: searchForm.value.tab === value,
    ...statsByStatus.value[value],
  }))
);

/** 默认考核周期：当期（1209 评审：默认当期，支持切换） */
const defaultPeriodId = ref<number>();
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
    label: t("module_perf.contract.filter.signStatus"),
    key: "tab",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.signStatusAll"),
      clearable: true,
      options: SIGN_STATUS_OPTIONS.map((item) => ({ label: t(item.labelKey), value: item.value })),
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
    label: t("module_perf.contract.filter.partyA"),
    key: "party_a_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.partyAAll"),
      clearable: true,
      filterable: true,
      options: partyAOptions.value,
    },
  },
  {
    label: t("module_perf.contract.filter.partyB"),
    key: "party_b_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.partyBAll"),
      clearable: true,
      filterable: true,
      options: partyBOptions.value,
    },
  },
]);
const detailVisible = ref(false);
const activeContractId = ref<number>();
const signingId = ref<number>();
const initiatingId = ref<number>();
const batchInitiating = ref(false);
const rejectingId = ref<number>();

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
  if (row.can_initiate) {
    actions.push({
      key: "initiate",
      label: t("module_perf.pendingSign.initiate"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      disabled: initiatingId.value === row.id,
      run: () => void handleInitiate(row),
    });
  }
  if (row.sign_status === "sign_rejected" && canOpsHandle.value) {
    actions.push({
      key: "ops-handle",
      label: t("module_perf.pendingSign.opsHandle"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      run: () => {
        openDetail(row);
        ElMessage.info(t("module_perf.pendingSign.opsPendingBackend"));
      },
    });
  }
  if (row.can_sign && row.sign_party) {
    actions.push({
      key: "sign",
      label: t(signPartyLabelKey(row.sign_party)),
      artType: "edit",
      perm: "module_perf:contract:sign",
      disabled: signingId.value === row.id,
      run: () => void handleSign(row),
    });
    actions.push({
      key: "reject",
      label: t("module_perf.pendingSign.reject"),
      artType: "delete",
      icon: "ri:close-circle-line",
      perm: "module_perf:contract:sign",
      disabled: rejectingId.value === row.id,
      run: () => void handleRejectSign(row),
    });
  }
  return actions;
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
    apiFn: PerfContractAPI.pendingSign,
    apiParams: { page_no: 1, page_size: 10, tab: "all", mine: true },
    immediate: true,
    columnsFactory: () => [
      {
        prop: "period_code",
        label: t("module_perf.pendingSign.period"),
        width: 110,
        formatter: (row: PerfContractItem) => row.period_code ?? "—",
      },
      {
        prop: "dept_name",
        label: t("module_perf.pendingSign.dept"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfContractItem) => row.dept_name ?? "—",
      },
      {
        prop: "party_b_name",
        label: t("module_perf.pendingSign.partyB"),
        minWidth: 130,
        formatter: (row: PerfContractItem) => row.party_b_name ?? "—",
      },
      {
        prop: "party_a_name",
        label: t("module_perf.pendingSign.partyA"),
        minWidth: 130,
        formatter: (row: PerfContractItem) => row.party_a_name ?? "—",
      },
      {
        prop: "sign_status",
        label: t("module_perf.pendingSign.signStatus"),
        width: 140,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `${row.version_no}.0` : "—"),
      },
      {
        prop: "party_b_signed_time",
        label: t("module_perf.pendingSign.partyBSignedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => formatTime(row.party_b_signed_time),
      },
      {
        prop: "party_a_signed_time",
        label: t("module_perf.pendingSign.partyASignedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => formatTime(row.party_a_signed_time),
      },
      {
        prop: "operation",
        label: t("module_perf.pendingSign.operation"),
        width: 190,
        align: "center",
        formatter: (row: PerfContractItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex items-center justify-center gap-1",
          }),
      },
    ],
  },
});

async function loadPeriods(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    depts.value = res.data.data?.depts ?? [];
    defaultPeriodId.value = periods.value.find((item) => item.is_current)?.id;
  } catch {
    periods.value = [];
    depts.value = [];
  }
}

function formatTime(value?: string | null): string {
  return value ? formatToDateTime(value) : "—";
}

/** 签约总览：待我签约与 5 个签约状态都复用签约列表接口的 total，与列表同一套筛选条件 */
async function loadStats(): Promise<void> {
  const base = {
    page_no: 1,
    page_size: 1,
    period_id: searchForm.value.period_id,
    dept_id: searchForm.value.dept_id,
    party_a_id: searchForm.value.party_a_id,
    party_b_id: searchForm.value.party_b_id,
  };
  try {
    const [mine, init, pendingB, pendingA, signed, rejected] = await Promise.all([
      PerfContractAPI.pendingSign({ ...base, tab: "all", mine: true }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_init" }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_b" }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_a" }),
      PerfContractAPI.pendingSign({ ...base, tab: "signed" }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_rejected" }),
    ]);
    stats.mine = mine.data.data?.total ?? 0;
    stats.init = init.data.data?.total ?? 0;
    stats.b = pendingB.data.data?.total ?? 0;
    stats.a = pendingA.data.data?.total ?? 0;
    stats.signed = signed.data.data?.total ?? 0;
    stats.rejected = rejected.data.data?.total ?? 0;
  } catch {
    // 统计失败不阻塞列表
  }
}

/** 统计卡下钻：把签约状态筛选切到对应状态 */
function handleStatClick(tab: Exclude<SignStatus, "all">): void {
  searchForm.value.tab = tab;
  void handleSearch();
}

async function loadData(): Promise<void> {
  await getData();
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadData(), loadStats()]);
}

async function handleSearch(): Promise<void> {
  const form = searchForm.value;
  replaceSearchParams({
    tab: form.tab && form.tab !== "mine" ? form.tab : "all",
    mine: form.tab === "mine",
    period_id: form.period_id,
    dept_id: form.dept_id,
    party_a_id: form.party_a_id,
    party_b_id: form.party_b_id,
  });
  await refreshAll();
}

async function handleSearchReset(): Promise<void> {
  searchForm.value = { period_id: defaultPeriodId.value, tab: "mine" };
  await handleSearch();
}

function openDetail(row: PerfContractItem): void {
  if (!row.id) return;
  activeContractId.value = row.id;
  detailVisible.value = true;
}

async function handleSign(row: PerfContractItem): Promise<void> {
  if (!row.id || !row.sign_party || !row.can_sign || signingId.value) return;
  try {
    await ElMessageBox.confirm(
      t("module_perf.pendingSign.signConfirm", { dept: row.dept_name ?? "" }),
      t(signPartyLabelKey(row.sign_party)),
      {
        type: "warning",
        confirmButtonText: t("module_perf.pendingSign.confirmSign"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
  } catch {
    return;
  }
  signingId.value = row.id;
  try {
    await PerfContractAPI.signContract({ contract_id: row.id, party: row.sign_party });
    ElMessage.success(t("module_perf.pendingSign.signSuccess"));
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.signFailed")));
  } finally {
    signingId.value = undefined;
  }
}

async function handleInitiate(row: PerfContractItem): Promise<void> {
  if (!row.id || !row.can_initiate || initiatingId.value) return;
  try {
    await ElMessageBox.confirm(
      t("module_perf.pendingSign.initiateConfirm", { dept: row.dept_name ?? "" }),
      t("module_perf.pendingSign.initiate"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.pendingSign.initiate"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
  } catch {
    return;
  }
  initiatingId.value = row.id;
  try {
    await PerfContractAPI.initiateSignContract({ contract_id: row.id });
    ElMessage.success(t("module_perf.pendingSign.initiateSuccess"));
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.initiateFailed")));
  } finally {
    initiatingId.value = undefined;
  }
}

async function handleInitiateAll(): Promise<void> {
  if (batchInitiating.value) return;
  if (!stats.init) {
    ElMessage.info(t("module_perf.pendingSign.initiateAllEmpty"));
    return;
  }
  try {
    await ElMessageBox.confirm(
      t("module_perf.pendingSign.initiateAllConfirm", { count: stats.init }),
      t("module_perf.pendingSign.initiateAll"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.pendingSign.initiateAll"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
  } catch {
    return;
  }
  batchInitiating.value = true;
  try {
    const form = searchForm.value;
    const res = await PerfContractAPI.initiateSignContractBatch({
      period_id: form.period_id,
      dept_id: form.dept_id,
      party_a_id: form.party_a_id,
      party_b_id: form.party_b_id,
    });
    const initiated = res.data.data?.initiated.length ?? 0;
    const failed = res.data.data?.failed.length ?? 0;
    if (failed) {
      ElMessage.warning(t("module_perf.pendingSign.initiateAllPartial", { ok: initiated, failed }));
    } else {
      ElMessage.success(t("module_perf.pendingSign.initiateAllSuccess", { count: initiated }));
    }
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.initiateAllFailed")));
  } finally {
    batchInitiating.value = false;
  }
}

async function handleRejectSign(row: PerfContractItem): Promise<void> {
  if (!row.id || !row.sign_party || !row.can_sign || rejectingId.value) return;
  let reason: string;
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.pendingSign.rejectHint", { dept: row.dept_name ?? "" }),
      t("module_perf.pendingSign.rejectTitle", { party: t(signPartyLabelKey(row.sign_party)) }),
      {
        type: "warning",
        inputType: "textarea",
        inputPlaceholder: t("module_perf.pendingSign.rejectReasonPlaceholder"),
        inputValidator: (value: string) =>
          Boolean(value?.trim()) || t("module_perf.pendingSign.rejectReasonRequired"),
        confirmButtonText: t("module_perf.pendingSign.reject"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
    reason = result.value.trim();
  } catch {
    return;
  }
  rejectingId.value = row.id;
  try {
    await PerfContractAPI.rejectSignContract({
      contract_id: row.id,
      party: row.sign_party,
      reason,
    });
    ElMessage.success(t("module_perf.pendingSign.rejectSuccess"));
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.rejectFailed")));
  } finally {
    rejectingId.value = undefined;
  }
}

onMounted(async () => {
  await loadPeriods();
  searchForm.value = { period_id: defaultPeriodId.value, tab: "mine" };
  await handleSearch();
});
</script>
