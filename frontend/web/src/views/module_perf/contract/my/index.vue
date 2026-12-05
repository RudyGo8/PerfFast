<!--
  我的合约（P5.3）：本人相关（可管理部门 ∪ 甲方/乙方）合约列表 + 详情抽屉。
  列表展示审批/签约状态、冻结版本与签署人；详情抽屉统一展示目标、历史意见、
  签署记录与版本差异。签署按钮以后端 `can_sign` 为准，不在前端推断角色。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.myContract.title") }}</b>
            <ElTag size="small" type="info">{{
              t("module_perf.pendingSign.totalTag", { count: pagination.total })
            }}</ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.myContract.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElSelect
            v-model="periodId"
            class="w-40"
            clearable
            :placeholder="t('module_perf.myContract.periodAll')"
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
            :placeholder="t('module_perf.myContract.approvalStatusAll')"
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
            :placeholder="t('module_perf.myContract.signStatusAll')"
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
            :placeholder="t('module_perf.myContract.keywordPlaceholder')"
            @keyup.enter="applyFilters"
          />
          <ElButton type="primary" plain @click="applyFilters">
            {{ t("module_perf.pendingSign.search") }}
          </ElButton>
        </div>
      </div>
    </ElCard>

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
        :empty-text="t('module_perf.myContract.empty')"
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
  name: "ModulePerfMyContract",
  inheritAttrs: false,
});

import { ElMessage, ElMessageBox, ElTag } from "element-plus";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractItem,
  type PerfContractPeriodOption,
} from "@/api/module_perf/contract";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import {
  CONTRACT_SIGN_META,
  CONTRACT_STATUS_META,
  resolveApiError,
  signPartyLabelKey,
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
const detailVisible = ref(false);
const activeContractId = ref<number>();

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
      disabled: !row.can_sign,
      run: () => void handleSign(row),
    },
  ];
}

async function handleSign(row: PerfContractItem): Promise<void> {
  if (!row.id || !row.sign_party || !row.can_sign) return;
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
  try {
    await PerfContractAPI.signContract({ contract_id: row.id, party: row.sign_party });
    ElMessage.success(t("module_perf.pendingSign.signSuccess"));
    await loadData();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.signFailed")));
  }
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
    apiFn: PerfContractAPI.myContract,
    apiParams: { page_no: 1, page_size: 10 },
    immediate: true,
    columnsFactory: () => [
      {
        prop: "period_code",
        label: t("module_perf.myContract.period"),
        width: 110,
        formatter: (row: PerfContractItem) => row.period_code ?? "—",
      },
      {
        prop: "dept_name",
        label: t("module_perf.myContract.dept"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfContractItem) => row.dept_name ?? "—",
      },
      {
        prop: "target_count",
        label: t("module_perf.myContract.targets"),
        width: 100,
        formatter: (row: PerfContractItem) =>
          row.target_count
            ? t("module_perf.myContract.targetCount", { count: row.target_count })
            : "—",
      },
      {
        prop: "approval_status",
        label: t("module_perf.contractTarget.status"),
        width: 140,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_STATUS_META[row.approval_status ?? "draft"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "sign_status",
        label: t("module_perf.myContract.signStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `V${row.version_no}` : "—"),
      },
      {
        prop: "signers",
        label: t("module_perf.myContract.signers"),
        minWidth: 150,
        formatter: (row: PerfContractItem) =>
          h("div", { class: "leading-5" }, [
            h("div", `${t("module_perf.myContract.partyB")}：${row.party_b_name ?? "—"}`),
            h("div", `${t("module_perf.myContract.partyA")}：${row.party_a_name ?? "—"}`),
          ]),
      },
      {
        prop: "signed_time",
        label: t("module_perf.myContract.signedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => row.signed_time ?? "—",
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
  searchParams.period_id = periodId.value;
  searchParams.approval_status = approvalStatus.value;
  searchParams.sign_status = signStatus.value;
  searchParams.keyword = keyword.value.trim() || undefined;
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

watch([periodId, approvalStatus, signStatus], () => void loadData());

onMounted(async () => {
  await loadPeriods();
});
</script>
