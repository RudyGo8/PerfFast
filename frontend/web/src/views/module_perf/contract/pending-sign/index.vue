<!--
  待签约（P5.3）：签约状态列表（待运营发起 → 待签约 → 乙方已签 → 双方已签 / 已拒签）。
  审批通过后由总裁办运营发起签约；签署按钮以后端 `can_sign` / `sign_party` 为准，
  发起按钮以 `can_initiate` 为准；签约方拒签后退回运营修改并重新审批。
  支持只看当前用户需要处理的记录；详情抽屉展示指标、历史意见、签署记录与版本。
-->
<template>
  <div class="fa-full-height">
    <div v-if="showOverview" class="shrink-0">
      <div class="mb-2 text-sm font-medium">{{ t("module_perf.pendingSign.overviewTitle") }}</div>
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <ElCard
          v-for="card in statCards"
          :key="card.key"
          class="fa-card-xs mt-0 cursor-pointer hover:shadow-md"
          shadow="hover"
          @click="handleStatClick(card.tab)"
        >
          <div class="text-xs text-(--el-text-color-secondary)">{{ t(card.labelKey) }}</div>
          <div class="mt-1 text-2xl font-semibold" :class="card.class">{{ card.value }}</div>
        </ElCard>
      </div>
    </div>

    <FaSearchBar
      v-model="searchForm"
      class="mt-3"
      :items="searchItems"
      :span="4"
      :show-expand="false"
      @search="handleSearch"
      @reset="handleSearchReset"
    />

    <ElCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,size,columns"
        :loading="loading"
        @refresh="loadData"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <ElRadioGroup v-model="activeTab" size="small" @change="applyFilters">
              <ElRadioButton value="all">{{ t("module_perf.pendingSign.tab.all") }}</ElRadioButton>
              <ElRadioButton value="pending_init">{{
                t("module_perf.pendingSign.tab.pendingInit")
              }}</ElRadioButton>
              <ElRadioButton value="pending_b">{{
                t("module_perf.pendingSign.tab.pendingB")
              }}</ElRadioButton>
              <ElRadioButton value="pending_a">{{
                t("module_perf.pendingSign.tab.pendingA")
              }}</ElRadioButton>
              <ElRadioButton value="pending_rejected">{{
                t("module_perf.pendingSign.tab.pendingRejected")
              }}</ElRadioButton>
            </ElRadioGroup>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.contract.total", { count: pagination.total }) }}
            </span>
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
    </ElCard>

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
const router = useRouter();
const { hasAuth } = useAuth();

type SignTab = "all" | "pending_init" | "pending_b" | "pending_a" | "pending_rejected";

interface SignStatCard {
  key: string;
  labelKey: string;
  value: number;
  class: string;
  tab: SignTab | "signed";
}

const stats = reactive({ init: 0, b: 0, a: 0, signed: 0, rejected: 0 });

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

const statCards = computed<SignStatCard[]>(() => [
  {
    key: "init",
    labelKey: "module_perf.pendingSign.overview.init",
    value: stats.init,
    class: "text-(--el-color-primary)",
    tab: "pending_init",
  },
  {
    key: "b",
    labelKey: "module_perf.pendingSign.overview.pendingB",
    value: stats.b,
    class: "text-(--el-color-warning)",
    tab: "pending_b",
  },
  {
    key: "a",
    labelKey: "module_perf.pendingSign.overview.pendingA",
    value: stats.a,
    class: "text-(--el-color-warning)",
    tab: "pending_a",
  },
  {
    key: "signed",
    labelKey: "module_perf.pendingSign.overview.signed",
    value: stats.signed,
    class: "text-(--el-color-success)",
    tab: "signed",
  },
  {
    key: "rejected",
    labelKey: "module_perf.pendingSign.overview.rejected",
    value: stats.rejected,
    class: "text-(--el-color-danger)",
    tab: "pending_rejected",
  },
]);

interface SignSearchForm {
  period_id?: number;
  dept_id?: number;
  party_a_id?: number;
  party_b_id?: number;
  keyword?: string;
  mine?: boolean;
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
const activeTab = ref<SignTab>("all");
const searchForm = ref<SignSearchForm>({});
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: "",
    key: "period_id",
    type: "select",
    props: {
      placeholder: t("module_perf.pendingSign.period"),
      clearable: true,
      options: periodSelectOptions(periods.value),
    },
  },
  {
    label: "",
    key: "dept_id",
    type: "select",
    props: {
      placeholder: t("module_perf.pendingSign.dept"),
      clearable: true,
      filterable: true,
      options: depts.value.map((item) => ({ label: item.dept_name, value: item.dept_id })),
    },
  },
  {
    label: "",
    key: "party_a_id",
    type: "select",
    props: {
      placeholder: t("module_perf.pendingSign.partyA"),
      clearable: true,
      filterable: true,
      options: partyAOptions.value,
    },
  },
  {
    label: "",
    key: "party_b_id",
    type: "select",
    props: {
      placeholder: t("module_perf.pendingSign.partyB"),
      clearable: true,
      filterable: true,
      options: partyBOptions.value,
    },
  },
  {
    label: "",
    key: "keyword",
    type: "input",
    props: { placeholder: t("module_perf.pendingSign.searchPlaceholder"), clearable: true },
  },
  {
    label: "",
    key: "mine",
    type: "checkbox",
    slots: { default: () => t("module_perf.pendingSign.mineOnly") },
  },
]);
const detailVisible = ref(false);
const activeContractId = ref<number>();
const signingId = ref<number>();
const initiatingId = ref<number>();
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
    apiParams: { page_no: 1, page_size: 10, tab: "all" },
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
        width: 160,
        align: "center",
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
    depts.value = res.data.data?.depts ?? [];
  } catch {
    periods.value = [];
    depts.value = [];
  }
}

function formatTime(value?: string | null): string {
  return value ? formatToDateTime(value) : "—";
}

/** 签约总览：复用列表接口 total；已归档用 list 接口，其余用 pending-sign 页签 */
async function loadStats(): Promise<void> {
  const base = {
    page_no: 1,
    page_size: 1,
    period_id: searchForm.value.period_id,
    dept_id: searchForm.value.dept_id,
    party_a_id: searchForm.value.party_a_id,
    party_b_id: searchForm.value.party_b_id,
    keyword: searchForm.value.keyword?.trim() || undefined,
  };
  try {
    const listBase = { ...base };
    const [init, pendingB, pendingA, signed, rejected] = await Promise.all([
      PerfContractAPI.pendingSign({ ...base, tab: "pending_init" }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_b" }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_a" }),
      PerfContractAPI.listContract({
        ...listBase,
        approval_status: "ceo_approved",
        sign_status: "both_signed",
      }),
      PerfContractAPI.pendingSign({ ...base, tab: "pending_rejected" }),
    ]);
    stats.init = init.data.data?.total ?? 0;
    stats.b = pendingB.data.data?.total ?? 0;
    stats.a = pendingA.data.data?.total ?? 0;
    stats.signed = signed.data.data?.total ?? 0;
    stats.rejected = rejected.data.data?.total ?? 0;
  } catch {
    // 统计失败不阻塞列表
  }
}

function handleStatClick(tab: SignStatCard["tab"]): void {
  if (tab === "signed") {
    // 已归档不在待签约页签内，统一去合约总表查看
    void router.push({ path: "/contract/summary" });
    return;
  }
  activeTab.value = tab;
  void handleSearch();
}

async function loadData(): Promise<void> {
  await getData();
}

async function handleSearch(): Promise<void> {
  const form = searchForm.value;
  replaceSearchParams({
    tab: activeTab.value,
    period_id: form.period_id,
    dept_id: form.dept_id,
    party_a_id: form.party_a_id,
    party_b_id: form.party_b_id,
    keyword: form.keyword?.trim() || undefined,
    mine: form.mine === true ? true : undefined,
  });
  await Promise.all([loadData(), loadStats()]);
}

async function handleSearchReset(): Promise<void> {
  searchForm.value = {};
  await handleSearch();
}

function applyFilters(): void {
  void handleSearch();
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
    await Promise.all([loadData(), loadStats()]);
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
    await Promise.all([loadData(), loadStats()]);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.initiateFailed")));
  } finally {
    initiatingId.value = undefined;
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
    await Promise.all([loadData(), loadStats()]);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.rejectFailed")));
  } finally {
    rejectingId.value = undefined;
  }
}

onMounted(async () => {
  await loadPeriods();
  await loadStats();
});
</script>
