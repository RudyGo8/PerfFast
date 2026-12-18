<!--
  我的合约（P5.3）：签约双方个人视图。

  1209 评审：
  - 仅面向被考核人/签约乙方与签约甲方；运营/管理员/高层统一引导到「合约总表」；
  - 列表列：周期、部门、指标数、审批状态、签约状态、版本、乙方、甲方、生效时间、操作；
  - 操作：查看详情、历史版本对比、申请签后变更（仅已归档生效合约）；
  - 签后变更表单按「修改前 vs 修改后」红绿差异展示，三级审批节点可切换；
  - 签后变更审批链路依赖后端 `contract_amendment_requests`，当前页面完成交互与校验，
    提交按钮待后端接入后开启。
-->
<template>
  <div class="fa-full-height">
    <FaCard v-if="showSummaryRedirect" class="mt-0">
      <ElResult
        icon="info"
        :title="t('module_perf.myContract.redirectTitle')"
        :sub-title="t('module_perf.myContract.redirectHint')"
      >
        <template #extra>
          <ElButton type="primary" @click="goSummary">
            {{ t("module_perf.myContract.goSummary") }}
          </ElButton>
        </template>
      </ElResult>
    </FaCard>

    <template v-else>
      <FaSearchBar
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        label-width="auto"
        :show-expand="false"
        @search="handleSearch"
        @reset="handleSearchReset"
      />

      <FaCard class="fa-table-card">
        <FaTableHeader
          v-model:columns="columnChecks"
          layout="refresh,size,columns"
          :loading="loading"
          @refresh="loadData"
        >
          <template #left>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.contract.total", { count: pagination.total }) }}
            </span>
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
          :empty-text="t('module_perf.myContract.empty')"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </FaCard>
    </template>

    <PerfContractDetailDrawer
      v-model="detailVisible"
      :contract-id="activeContractId"
      @changed="loadData"
    />

    <!-- 历史版本对比：复用冻结版本时间线与字段级 Diff -->
    <FaDrawer
      v-model="versionVisible"
      :title="t('module_perf.myContract.versionCompare')"
      size="1000px"
      @close="versionVisible = false"
    >
      <PerfContractVersionHistory
        v-if="versionContractId"
        :contract-id="versionContractId"
        :current-version="versionCurrentNo"
      />
    </FaDrawer>

    <!-- 申请签后变更：修改前 vs 修改后红绿差异 -->
    <FaDrawer
      v-model="amendVisible"
      :title="t('module_perf.myContract.amendTitle')"
      size="1180px"
      @close="amendVisible = false"
    >
      <div v-loading="amendLoading" class="space-y-3">
        <ElAlert
          type="warning"
          :closable="false"
          show-icon
          :title="t('module_perf.myContract.amendPendingBackend')"
        />

        <div class="grid grid-cols-2 gap-3 text-sm lg:grid-cols-4">
          <div>
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.myContract.dept") }}
            </div>
            <div>{{ amendContract?.dept_name || "—" }}</div>
          </div>
          <div>
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.myContract.period") }}
            </div>
            <div>{{ amendContract?.period_code || "—" }}</div>
          </div>
          <div>
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractVersion.version") }}
            </div>
            <div>
              {{ amendContract?.version_no ? `${amendContract.version_no}.0` : "—" }}
              <span class="text-(--el-text-color-secondary)"> → </span>
              {{ amendContract?.version_no ? `${amendContract.version_no + 1}.0` : "—" }}
            </div>
          </div>
          <div>
            <div class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.myContract.amendChangedCount", { count: changedCount }) }}
            </div>
            <div
              class="font-semibold"
              :class="
                amendWeightTotal === 100 ? 'text-(--el-color-success)' : 'text-(--el-color-danger)'
              "
            >
              {{ t("module_perf.myContract.amendWeightTotal") }} {{ amendWeightTotal }} / 100%
            </div>
          </div>
        </div>

        <ElInput
          v-model="amendReason"
          type="textarea"
          :rows="2"
          maxlength="1000"
          show-word-limit
          :placeholder="t('module_perf.myContract.amendReasonPlaceholder')"
        />

        <div class="flex flex-wrap items-center gap-3">
          <ElRadioGroup v-model="amendNode" size="small">
            <ElRadioButton value="emt">
              {{ t("module_perf.contractApproval.chain.emt") }}
            </ElRadioButton>
            <ElRadioButton value="ops">
              {{ t("module_perf.contractApproval.chain.review") }}
            </ElRadioButton>
            <ElRadioButton value="coo">
              {{ t("module_perf.contractApproval.chain.coo") }}
            </ElRadioButton>
          </ElRadioGroup>
          <ElCheckbox v-model="onlyChanged">
            {{ t("module_perf.myContract.amendOnlyChanged") }}
          </ElCheckbox>
          <span class="ml-auto text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.myContract.amendNodeHint") }}
          </span>
        </div>

        <FaTable
          :data="visibleAmendRows"
          :columns="amendColumns"
          row-key="row_key"
          border
          size="small"
          max-height="460"
          disable-row-drag
          :empty-text="t('module_perf.myContract.amendEmpty')"
        >
          <template #index_name="{ row }">
            <div class="flex min-w-0 items-center gap-1">
              <span class="truncate font-medium">{{ row.index_name || "—" }}</span>
              <ElTag size="small" type="info" effect="plain">
                {{ t("module_perf.contractTarget.nameLocked") }}
              </ElTag>
            </div>
            <div
              v-if="isChanged(row, 'index_name')"
              class="text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "index_name") }}
            </div>
          </template>
          <template #measure_dimension="{ row }">
            <ElInput v-model="row.measure_dimension" size="small" type="textarea" :rows="1" />
            <div
              v-if="isChanged(row, 'measure_dimension')"
              class="mt-1 text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "measure_dimension") }}
            </div>
          </template>
          <template #attribute="{ row }">
            <ElSelect
              v-model="row.attribute"
              size="small"
              class="w-full"
              @change="handleAmendAttribute(row)"
            >
              <ElOption
                v-for="item in AMEND_ATTRIBUTES"
                :key="item.value"
                :label="t(`module_perf.contractTarget.attribute.${item.value}`)"
                :value="item.value"
              />
            </ElSelect>
            <div
              v-if="isChanged(row, 'attribute')"
              class="mt-1 text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "attribute") }}
            </div>
          </template>
          <template #annual_target="{ row }">
            <ElInput v-model="row.annual_target" size="small" />
            <div
              v-if="isChanged(row, 'annual_target')"
              class="mt-1 text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "annual_target") }}
            </div>
          </template>
          <template #weight="{ row }">
            <ElInput
              v-if="row.attribute === '权重指标'"
              v-model="row.weight"
              size="small"
              placeholder="0"
            >
              <template #suffix>%</template>
            </ElInput>
            <span v-else class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractTarget.noWeight") }}
            </span>
            <div
              v-if="isChanged(row, 'weight')"
              class="mt-1 text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "weight") }}
            </div>
          </template>
          <template #data_source_dept="{ row }">
            <ElSelect
              v-if="sourceDeptOptions.length"
              v-model="row.data_source_dept"
              size="small"
              filterable
              allow-create
              clearable
              class="w-full"
            >
              <ElOption v-for="item in sourceDeptOptions" :key="item" :label="item" :value="item" />
            </ElSelect>
            <ElInput v-else v-model="row.data_source_dept" size="small" />
            <div
              v-if="isChanged(row, 'data_source_dept')"
              class="mt-1 text-xs text-(--el-color-danger) line-through"
            >
              {{ oldValue(row, "data_source_dept") }}
            </div>
          </template>
        </FaTable>

        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.myContract.amendRuleHint") }}
        </div>
      </div>

      <template #footer>
        <ElButton @click="amendVisible = false">{{ t("module_perf.pendingSign.cancel") }}</ElButton>
        <ElButton
          type="primary"
          :disabled="!canSubmitAmend"
          :loading="amendSubmitting"
          @click="handleSubmitAmend"
        >
          {{ t("module_perf.myContract.amendSubmit") }}
        </ElButton>
      </template>
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfMyContract",
  inheritAttrs: false,
});

import { ElMessage, ElTag } from "element-plus";
import { useTableStore, useUserStore } from "@stores";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import type { ColumnOption } from "@/types/component";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractTargetItem,
} from "@/api/module_perf/contract";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import PerfContractVersionHistory from "../components/contract-version-history.vue";
import {
  CONTRACT_SIGN_META,
  CONTRACT_SIGN_OPTIONS,
  CONTRACT_STATUS_META,
  CONTRACT_STATUS_OPTIONS,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();
const router = useRouter();
const tableStore = useTableStore();
const userStore = useUserStore();

/** 签后变更审批链路待后端接入；接入后置 true 即可启用提交 */
const AMEND_BACKEND_READY = false;

interface ContractSearchForm {
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  sign_status?: ContractSignStatus;
  keyword?: string;
}

const AMEND_ATTRIBUTES = [
  { value: "权重指标" },
  { value: "底限型指标" },
  { value: "红黑榜" },
] as const;

type AmendField =
  | "index_name"
  | "measure_dimension"
  | "attribute"
  | "annual_target"
  | "weight"
  | "data_source_dept";

interface AmendRow extends PerfContractTargetItem {
  row_key: string;
  old: PerfContractTargetItem;
}

const AUDIT_ROLES = ["president_office_ops", "admin", "superuser", "ceo", "coo", "emt"];
/** 签约甲方/乙方；同时具备审计角色时仍看个人合约，不跳转合约总表 */
const SIGNER_ROLES = ["contract_party_a", "dept_head"];
const periods = ref<PerfContractPeriodOption[]>([]);
const sourceDeptOptions = ref<string[]>([]);
const searchForm = ref<ContractSearchForm>({});
const detailVisible = ref(false);
const activeContractId = ref<number>();

const versionVisible = ref(false);
const versionContractId = ref<number>();
const versionCurrentNo = ref<number>();

const amendVisible = ref(false);
const amendLoading = ref(false);
const amendSubmitting = ref(false);
const amendContract = ref<PerfContractDetail | null>(null);
const amendRows = ref<AmendRow[]>([]);
const amendReason = ref("");
const amendNode = ref<"emt" | "ops" | "coo">("emt");
const onlyChanged = ref(false);

/** 运营/管理员/高层不在此页看全量，统一引导到合约总表；签约双方保留个人合约视图 */
const showSummaryRedirect = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  if (roles.some((code) => SIGNER_ROLES.includes(code))) return false;
  return roles.some((code) => AUDIT_ROLES.includes(code));
});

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
    label: t("module_perf.contract.filter.signer"),
    key: "keyword",
    type: "input",
    props: { placeholder: t("module_perf.contract.filter.signerPlaceholder"), clearable: true },
  },
]);

const amendColumns = computed<ColumnOption[]>(() => [
  {
    prop: "index_name",
    label: t("module_perf.contractTarget.col.index"),
    minWidth: 180,
    useSlot: true,
  },
  {
    prop: "measure_dimension",
    label: t("module_perf.contractTarget.col.dimension"),
    minWidth: 220,
    useSlot: true,
  },
  {
    prop: "attribute",
    label: t("module_perf.contractTarget.col.attribute"),
    width: 140,
    useSlot: true,
  },
  {
    prop: "annual_target",
    label: t("module_perf.contractTarget.col.target"),
    width: 160,
    useSlot: true,
  },
  {
    prop: "weight",
    label: t("module_perf.contractTarget.col.weight"),
    width: 120,
    useSlot: true,
  },
  {
    prop: "data_source_dept",
    label: t("module_perf.contractTarget.col.dataSource"),
    minWidth: 160,
    useSlot: true,
  },
]);

const changedCount = computed(
  () => amendRows.value.filter((row) => changedFields(row).length > 0).length
);

const amendWeightTotal = computed(() =>
  round2(
    amendRows.value
      .filter((row) => row.attribute === "权重指标")
      .reduce((sum, row) => sum + (toNumber(row.weight) ?? 0), 0)
  )
);

const visibleAmendRows = computed(() =>
  onlyChanged.value
    ? amendRows.value.filter((row) => changedFields(row).length > 0)
    : amendRows.value
);

const canSubmitAmend = computed(
  () =>
    AMEND_BACKEND_READY &&
    changedCount.value > 0 &&
    amendWeightTotal.value === 100 &&
    amendReason.value.trim().length > 0 &&
    !amendSubmitting.value
);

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
      key: "versions",
      label: t("module_perf.myContract.versionCompare"),
      artType: "view",
      perm: "module_perf:contract:query",
      disabled: !row.version_no,
      run: () => openVersions(row),
    },
    {
      key: "amend",
      label: t("module_perf.myContract.amendTitle"),
      artType: "edit",
      perm: "module_perf:contract:edit",
      disabled: row.sign_status !== "both_signed" || row.archived,
      run: () => void openAmend(row),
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
  getData,
  resetSearchParams,
  replaceSearchParams,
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
        formatter: (row: PerfContractItem) => (row.version_no ? `${row.version_no}.0` : "—"),
      },
      {
        prop: "party_b_name",
        label: t("module_perf.myContract.partyB"),
        minWidth: 130,
        formatter: (row: PerfContractItem) => row.party_b_name || "—",
      },
      {
        prop: "party_a_name",
        label: t("module_perf.myContract.partyA"),
        minWidth: 130,
        formatter: (row: PerfContractItem) => row.party_a_name || "—",
      },
      {
        prop: "signed_time",
        label: t("module_perf.myContract.effectiveAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => row.signed_time || "—",
      },
      {
        prop: "operation",
        label: t("module_perf.pendingSign.operation"),
        width: 220,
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

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

function toNumber(value?: string | null): number | null {
  if (value === null || value === undefined || value === "") return null;
  const parsed = Number.parseFloat(value);
  return Number.isFinite(parsed) ? parsed : null;
}

function sameValue(field: AmendField, row: AmendRow): boolean {
  return String(row[field] ?? "") === String(row.old[field] ?? "");
}

function isChanged(row: AmendRow, field: AmendField): boolean {
  return !sameValue(field, row);
}

function changedFields(row: AmendRow): AmendField[] {
  return (
    [
      "index_name",
      "measure_dimension",
      "attribute",
      "annual_target",
      "weight",
      "data_source_dept",
    ] as AmendField[]
  ).filter((field) => isChanged(row, field));
}

function oldValue(row: AmendRow, field: AmendField): string {
  const value = row.old[field];
  if (value === null || value === undefined || value === "") {
    return t("module_perf.myContract.amendOldEmpty");
  }
  if (field === "attribute") {
    return t(`module_perf.contractTarget.attribute.${value}`);
  }
  return String(value);
}

function handleAmendAttribute(row: AmendRow): void {
  if (row.attribute !== "权重指标") row.weight = "0";
}

async function loadPeriods(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    sourceDeptOptions.value = res.data.data?.source_depts ?? [];
  } catch {
    periods.value = [];
    sourceDeptOptions.value = [];
  }
}

async function loadData(): Promise<void> {
  await getData();
}

async function handleSearch(): Promise<void> {
  const form = searchForm.value;
  replaceSearchParams({
    period_id: form.period_id,
    approval_status: form.approval_status,
    sign_status: form.sign_status,
    keyword: form.keyword?.trim() || undefined,
  });
  await loadData();
}

async function handleSearchReset(): Promise<void> {
  searchForm.value = {};
  await resetSearchParams();
}

function openDetail(row: PerfContractItem): void {
  if (!row.id) return;
  activeContractId.value = row.id;
  detailVisible.value = true;
}

function openVersions(row: PerfContractItem): void {
  if (!row.id) return;
  versionContractId.value = row.id;
  versionCurrentNo.value = row.version_no;
  versionVisible.value = true;
}

async function openAmend(row: PerfContractItem): Promise<void> {
  if (!row.id) return;
  amendVisible.value = true;
  amendLoading.value = true;
  amendContract.value = null;
  amendRows.value = [];
  amendReason.value = "";
  amendNode.value = "emt";
  onlyChanged.value = false;
  try {
    const res = await PerfContractAPI.detailContract(row.id);
    const detail = res.data.data;
    amendContract.value = detail;
    amendRows.value = (detail?.targets ?? []).map((target) => ({
      ...target,
      row_key: target.uuid || String(target.id ?? ""),
      old: { ...target },
    }));
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    amendLoading.value = false;
  }
}

async function handleSubmitAmend(): Promise<void> {
  if (!AMEND_BACKEND_READY) {
    ElMessage.info(t("module_perf.myContract.amendPendingBackend"));
    return;
  }
  if (changedCount.value === 0) {
    ElMessage.warning(t("module_perf.myContract.amendAtLeastOne"));
    return;
  }
  if (amendWeightTotal.value !== 100) {
    ElMessage.warning(t("module_perf.myContract.amendWeightInvalid"));
    return;
  }
  if (!amendReason.value.trim()) {
    ElMessage.warning(t("module_perf.myContract.amendReasonRequired"));
    return;
  }
  // 后端接入后在此提交；当前仅保留校验链路
  amendSubmitting.value = true;
  try {
    ElMessage.info(t("module_perf.myContract.amendPendingBackend"));
  } finally {
    amendSubmitting.value = false;
  }
}

function goSummary(): void {
  void router.push({ path: "/contract/summary" });
}

onMounted(async () => {
  await loadPeriods();
});
</script>
