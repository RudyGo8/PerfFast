<!--
  待签约（P5.3）：签约状态列表（待运营发起 → 待签约 → 乙方已签 → 双方已签 / 已拒签）。
  审批通过后由总裁办运营发起签约；签署按钮以后端 `can_sign` / `sign_party` 为准，
  发起按钮以 `can_initiate` 为准；签约方拒签后退回运营修改并重新审批。
  支持只看当前用户需要处理的记录；详情抽屉展示指标、历史意见、签署记录与版本。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-model="searchForm"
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
import { useTableStore } from "@stores";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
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
const router = useRouter();

type SignTab = "all" | "pending_init" | "pending_b" | "pending_a" | "pending_rejected";

interface SignSearchForm {
  period_id?: number;
  keyword?: string;
  mine?: boolean;
}

const periods = ref<PerfContractPeriodOption[]>([]);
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
    key: "keyword",
    type: "input",
    props: { placeholder: t("module_perf.pendingSign.searchPlaceholder"), clearable: true },
  },
  {
    label: "",
    key: "mine",
    type: "checkbox",
    props: { label: t("module_perf.pendingSign.mineOnly") },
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
  if (row.sign_status === "sign_rejected") {
    actions.push({
      key: "modify",
      label: t("module_perf.pendingSign.gotoModify"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      run: () =>
        router.push({
          path: "/contract/target",
          query: { dept_id: row.dept_id, period_id: row.period_id },
        }),
    });
  }
  actions.push({
    key: "sign",
    label: row.sign_party
      ? t(signPartyLabelKey(row.sign_party))
      : t("module_perf.pendingSign.signB"),
    artType: "edit",
    perm: "module_perf:contract:sign",
    disabled: !row.can_sign || signingId.value === row.id,
    run: () => void handleSign(row),
  });
  if (row.can_sign) {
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
        prop: "dept_name",
        label: t("module_perf.pendingSign.dept"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfContractItem) => row.dept_name ?? "—",
      },
      {
        prop: "period_code",
        label: t("module_perf.pendingSign.period"),
        width: 110,
        formatter: (row: PerfContractItem) => row.period_code ?? "—",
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
        prop: "weight_total",
        label: t("module_perf.pendingSign.weightTotal"),
        width: 110,
        formatter: (row: PerfContractItem) => (row.weight_total ? `${row.weight_total}%` : "—"),
      },
      {
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `V${row.version_no}` : "—"),
      },
      {
        prop: "updated_time",
        label: t("module_perf.pendingSign.updatedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => row.updated_time ?? "—",
      },
      {
        prop: "operation",
        label: t("module_perf.pendingSign.operation"),
        width: 140,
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
  } catch {
    periods.value = [];
  }
}

async function loadData(): Promise<void> {
  await getData();
}

async function handleSearch(): Promise<void> {
  const form = searchForm.value;
  replaceSearchParams({
    tab: activeTab.value,
    period_id: form.period_id,
    keyword: form.keyword?.trim() || undefined,
    mine: form.mine === true ? true : undefined,
  });
  await loadData();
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
    await loadData();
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
    await loadData();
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
    await loadData();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.rejectFailed")));
  } finally {
    rejectingId.value = undefined;
  }
}

onMounted(async () => {
  await loadPeriods();
});
</script>
