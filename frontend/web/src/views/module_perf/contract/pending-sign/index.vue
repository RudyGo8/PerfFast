<!--
  待签约（P5.3）：签约状态列表（未发起 → 待签约 → 乙方已签 → 双方已签），签约独立于审批。
  签署按钮的可用性以后端 `can_sign` / `sign_party` 为准（角色 + 签约人双重校验），
  支持只看当前用户作为签约方的待办；详情抽屉展示指标、历史意见、签署记录与版本。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.pendingSign.title") }}</b>
            <ElTag size="small" type="info">{{
              t("module_perf.pendingSign.totalTag", { count: pagination.total })
            }}</ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.pendingSign.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElCheckbox v-model="mineOnly" @change="applyFilters">
            {{ t("module_perf.pendingSign.mineOnly") }}
          </ElCheckbox>
          <ElSelect
            v-model="periodId"
            class="w-40"
            clearable
            :placeholder="t('module_perf.pendingSign.period')"
          >
            <ElOption
              v-for="item in periods"
              :key="item.id"
              :label="`${item.period_code} · ${item.name}`"
              :value="item.id"
            />
          </ElSelect>
          <ElInput
            v-model="keyword"
            class="w-56"
            clearable
            :placeholder="t('module_perf.pendingSign.searchPlaceholder')"
            @keyup.enter="applyFilters"
          />
          <ElButton type="primary" plain @click="applyFilters">{{
            t("module_perf.pendingSign.search")
          }}</ElButton>
        </div>
      </div>
    </ElCard>

    <ElCard class="fa-table-card">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <ElRadioGroup v-model="activeTab" size="small" @change="applyFilters">
            <ElRadioButton value="all">{{ t("module_perf.pendingSign.tab.all") }}</ElRadioButton>
            <ElRadioButton value="pending_b">{{
              t("module_perf.pendingSign.tab.pendingB")
            }}</ElRadioButton>
            <ElRadioButton value="pending_a">{{
              t("module_perf.pendingSign.tab.pendingA")
            }}</ElRadioButton>
          </ElRadioGroup>
          <FaTableHeader
            v-model:columns="columnChecks"
            layout="refresh,columns"
            :loading="loading"
            @refresh="loadData"
          />
        </div>
      </template>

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
  resolveApiError,
  signPartyLabelKey,
} from "../components/contract-meta";

const { t } = useI18n();

type SignTab = "all" | "pending_b" | "pending_a";

const periods = ref<PerfContractPeriodOption[]>([]);
const activeTab = ref<SignTab>("all");
const mineOnly = ref(false);
const periodId = ref<number>();
const keyword = ref("");
const detailVisible = ref(false);
const activeContractId = ref<number>();
const signingId = ref<number>();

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
      key: "sign",
      label: row.sign_party
        ? t(signPartyLabelKey(row.sign_party))
        : t("module_perf.pendingSign.signB"),
      artType: "edit",
      perm: "module_perf:contract:sign",
      disabled: !row.can_sign || signingId.value === row.id,
      run: () => void handleSign(row),
    },
  ];
}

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
  searchParams.tab = activeTab.value;
  searchParams.period_id = periodId.value;
  searchParams.keyword = keyword.value.trim() || undefined;
  searchParams.mine = mineOnly.value ? true : undefined;
  await getData();
}

function applyFilters(): void {
  void loadData();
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

watch(periodId, () => void loadData());

onMounted(async () => {
  await loadPeriods();
});
</script>
