<!-- 我的合约：本人相关（可管理部门 ∪ 甲方/乙方）合约列表 + 详情抽屉（目标明细 + 审批时间轴） -->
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

    <ElDialog
      v-model="detailVisible"
      :title="t('module_perf.myContract.detailTitle')"
      width="980px"
    >
      <div v-if="detail" class="flex flex-col gap-3">
        <div class="grid grid-cols-2 gap-3 lg:grid-cols-4">
          <div v-for="item in detailItems" :key="item.key" class="min-w-0">
            <div class="text-xs text-(--el-text-color-secondary)">{{ t(item.labelKey) }}</div>
            <div class="truncate text-sm">{{ item.value }}</div>
          </div>
        </div>
        <div>
          <b class="text-sm">{{ t("module_perf.myContract.targetsTitle") }}</b>
          <ElTable :data="detail.targets ?? []" row-key="id" border size="small" class="mt-2">
            <ElTableColumn
              type="index"
              width="48"
              :label="t('module_perf.contractTarget.col.seq')"
            />
            <ElTableColumn
              prop="strategy_name"
              :label="t('module_perf.contractTarget.col.strategy')"
              min-width="120"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="index_name"
              :label="t('module_perf.contractTarget.col.index')"
              min-width="170"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="index_type"
              :label="t('module_perf.contractTarget.col.type')"
              width="120"
            />
            <ElTableColumn
              prop="measure_dimension"
              :label="t('module_perf.contractTarget.col.dimension')"
              min-width="160"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="annual_target"
              :label="t('module_perf.contractTarget.col.target')"
              min-width="100"
              show-overflow-tooltip
            />
            <ElTableColumn
              prop="weight"
              :label="t('module_perf.contractTarget.col.weight')"
              width="80"
            >
              <template #default="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
            </ElTableColumn>
            <ElTableColumn
              prop="cap_score"
              :label="t('module_perf.contractTarget.col.capScore')"
              width="90"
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
        <div>
          <b class="text-sm">{{ t("module_perf.myContract.timelineTitle") }}</b>
          <ElEmpty
            v-if="!(detail.approval_records ?? []).length"
            :image-size="50"
            :description="t('module_perf.contractApproval.emptyTimeline')"
          />
          <ElTimeline v-else class="mt-2">
            <ElTimelineItem
              v-for="record in detail.approval_records"
              :key="record.id"
              :timestamp="record.operated_time ?? ''"
            >
              <div class="text-sm">
                <b>{{ nodeLabel(record.node) }}</b>
                <span class="mx-1">·</span>
                <span>{{ actionLabel(record.action) }}</span>
                <span v-if="record.operator_name" class="ml-2 text-(--el-text-color-secondary)">
                  {{ record.operator_name }}
                </span>
              </div>
              <div v-if="record.comment" class="mt-1 text-xs">{{ record.comment }}</div>
            </ElTimelineItem>
          </ElTimeline>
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
  name: "ModulePerfMyContract",
  inheritAttrs: false,
});

import { ElMessage, ElTag } from "element-plus";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type ContractApprovalAction,
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractPeriodOption,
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

const SIGN_OPTIONS = (Object.keys(SIGN_META) as ContractSignStatus[]).map((value) => ({
  value,
  labelKey: SIGN_META[value].labelKey,
}));

const NODE_LABEL: Record<string, string> = {
  submit: "module_perf.contractApproval.node.submit",
  review: "module_perf.contractApproval.chain.review",
  emt: "module_perf.contractApproval.chain.emt",
  coo: "module_perf.contractApproval.chain.coo",
  ceo: "module_perf.contractApproval.chain.ceo",
  sign: "module_perf.contractApproval.node.sign",
  system: "module_perf.contractApproval.node.system",
};

const ACTION_LABEL: Record<string, string> = {
  submit: "module_perf.contractApproval.action.submit",
  resubmit: "module_perf.contractApproval.action.resubmit",
  approve: "module_perf.contractApproval.action.approve",
  reject: "module_perf.contractApproval.action.reject",
  sign_b: "module_perf.contractApproval.action.sign_b",
  sign_a: "module_perf.contractApproval.action.sign_a",
  legacy_reset: "module_perf.contractApproval.action.legacy_reset",
};

const periods = ref<PerfContractPeriodOption[]>([]);
const periodId = ref<number>();
const signStatus = ref<ContractSignStatus>();
const detailVisible = ref(false);
const detail = ref<PerfContractDetail | null>(null);

const detailItems = computed(() => [
  { key: "dept", labelKey: "module_perf.myContract.dept", value: detail.value?.dept_name ?? "—" },
  {
    key: "period",
    labelKey: "module_perf.myContract.period",
    value: detail.value?.period_code ?? "—",
  },
  {
    key: "approval",
    labelKey: "module_perf.contractTarget.status",
    value: statusLabel(detail.value?.approval_status),
  },
  {
    key: "sign",
    labelKey: "module_perf.myContract.signStatus",
    value: signLabel(detail.value?.sign_status),
  },
  {
    key: "partyB",
    labelKey: "module_perf.myContract.partyB",
    value: detail.value?.party_b_name ?? "—",
  },
  {
    key: "partyA",
    labelKey: "module_perf.myContract.partyA",
    value: detail.value?.party_a_name ?? "—",
  },
  {
    key: "weight",
    labelKey: "module_perf.pendingSign.weightTotal",
    value: detail.value?.weight_total ? `${detail.value.weight_total}%` : "—",
  },
  {
    key: "signedAt",
    labelKey: "module_perf.myContract.signedAt",
    value: detail.value?.signed_time ?? "—",
  },
]);

function statusLabel(status?: ContractApprovalStatus): string {
  return t(STATUS_META[status ?? "draft"].labelKey);
}

function signLabel(status?: ContractSignStatus): string {
  return t(SIGN_META[status ?? "unsigned"].labelKey);
}

function nodeLabel(node?: string): string {
  return node && NODE_LABEL[node] ? t(NODE_LABEL[node]) : (node ?? "—");
}

function actionLabel(action?: ContractApprovalAction): string {
  return action && ACTION_LABEL[action] ? t(ACTION_LABEL[action]) : (action ?? "—");
}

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
        width: 110,
        formatter: (row: PerfContractItem) =>
          row.target_count
            ? t("module_perf.myContract.targetCount", { count: row.target_count })
            : "—",
      },
      {
        prop: "approval_status",
        label: t("module_perf.contractTarget.status"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = STATUS_META[row.approval_status ?? "draft"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "sign_status",
        label: t("module_perf.myContract.signStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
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
        width: 110,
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
  searchParams.sign_status = signStatus.value;
  await getData();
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

watch([periodId, signStatus], () => void loadData());

onMounted(async () => {
  await loadPeriods();
});
</script>
