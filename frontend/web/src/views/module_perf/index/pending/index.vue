<!--
  待确认指标库：合约签约沉淀的候选指标池（模块未上线前支持手工新建）。
  仅管理员（管理员身份生效）或总裁办运营可编辑、删除、发起收录；其余角色只读。
  收录审批通过后由后端写入指标库。
-->
<template>
  <div class="fa-full-height">
    <ElCard v-if="pageError" class="fa-card-xs mt-0" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.index.common.errorTitle')"
        :sub-title="pageError?.message"
      >
        <template #extra>
          <ElButton type="primary" @click="refreshData">{{
            t("module_perf.index.common.retry")
          }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <template v-else>
      <div class="pending-stats shrink-0">
        <ElCard class="fa-card-xs mt-0" shadow="hover" :body-style="{ padding: '14px 18px' }">
          <div class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsPending") }}
          </div>
          <div class="pending-stat-value" style="color: var(--el-color-warning)">
            {{ pendingStats.pending }}
          </div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsPendingCaption") }}
          </div>
        </ElCard>
        <ElCard class="fa-card-xs mt-0" shadow="hover" :body-style="{ padding: '14px 18px' }">
          <div class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsInApproval") }}
          </div>
          <div class="pending-stat-value" style="color: var(--el-color-primary)">
            {{ pendingStats.in_approval }}
          </div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsInApprovalCaption") }}
          </div>
        </ElCard>
        <ElCard class="fa-card-xs mt-0" shadow="hover" :body-style="{ padding: '14px 18px' }">
          <div class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsApproved") }}
          </div>
          <div class="pending-stat-value" style="color: var(--el-color-success)">
            {{ pendingStats.approved }}
          </div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsApprovedCaption") }}
          </div>
        </ElCard>
        <ElCard class="fa-card-xs mt-0" shadow="hover" :body-style="{ padding: '14px 18px' }">
          <div class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsAiFlagged") }}
          </div>
          <div class="pending-stat-value" style="color: var(--el-color-danger)">
            {{ pendingStats.ai_flagged }}
          </div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.pending.statsAiFlaggedCaption") }}
          </div>
        </ElCard>
      </div>

      <FaSearchBar
        v-show="showSearchBar"
        ref="searchBarRef"
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        :rules="searchBarRules"
        :is-expand="false"
        :show-expand="false"
        :show-reset="false"
        :show-search="true"
        :disabled-search="false"
        @search="handleSearchBarSearch"
      />

      <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
        <FaTableHeader
          v-model:columns="columnChecks"
          v-model:showSearchBar="showSearchBar"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <div class="flex flex-wrap items-center gap-3">
              <FaTableHeaderLeft
                v-if="canManagePending"
                :remove-ids="selectedIds"
                :perm-create="['module_perf:index:pending_add']"
                :perm-delete="['module_perf:index:pending_delete']"
                :delete-loading="batchDeleting"
                :create-loading="createLoading"
                @add="openCreate"
                @delete="handleBatchDelete"
              />
              <span class="text-sm text-(--el-text-color-secondary)">
                {{ t("module_perf.index.library.total", { total: pagination.total }) }}
              </span>
            </div>
          </template>
        </FaTableHeader>

        <ElAlert v-if="!canManagePending" type="info" :closable="false" show-icon class="mb-2">
          {{ labels.readonlyHint }}
        </ElAlert>
        <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs">{{ labels.metaLoadFailed }}</span>
            <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
          </div>
        </ElAlert>

        <FaTable
          ref="faTableRef"
          :loading="loading"
          row-key="id"
          :data="data"
          :columns="columns"
          :pagination="pagination"
          :empty-text="t('module_perf.index.pending.empty')"
          @selection-change="onTableSelectionChange"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </ElCard>
    </template>

    <!-- 新建 / 编辑候选 -->
    <FaDialog
      v-model="dialog.visible"
      :title="dialog.title"
      width="720px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialog.type"
      :confirm-loading="submitLoading"
      @cancel="handleDialogClose"
      @close="handleDialogClose"
      @confirm="handleFormSubmit()"
    >
      <FaForm
        :key="formRenderKey"
        ref="formRef"
        v-model="formData"
        scrollbar
        max-height="70vh"
        :items="formItems"
        :rules="formRules"
        label-suffix=":"
        :label-width="160"
        label-position="right"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 发起收录审批 -->
    <FaDialog
      v-model="submitVisible"
      :title="t('module_perf.index.pending.submitTitle')"
      width="720px"
      form-mode="create"
      :confirm-loading="submitActionLoading || submitDuplicateChecking"
      @cancel="closeSubmit"
      @close="closeSubmit"
      @confirm="handleSubmitInclusion"
    >
      <template v-if="submitItem">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="t('module_perf.index.common.name')">
            {{ submitItem.index_name }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="labels.code">{{ submitItem.code || "—" }}</ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.common.indexType')">
            {{ submitItem.index_type || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.pending.measurementDimension')">
            {{ submitItem.measurement_dimension || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.pending.annualTarget')">
            {{ submitItem.annual_target_value || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.pending.weight')">
            {{ submitItem.weight || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.index.pending.sourceContract')" :span="2">
            {{ submitItem.source_contract_name || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <ElAlert type="info" :closable="false" show-icon class="mt-3 mb-3">
          {{ t("module_perf.index.pending.submitHint", { name: submitItem.index_name }) }}
        </ElAlert>

        <FaForm
          ref="submitFormRef"
          v-model="submitForm"
          :items="submitFormItems"
          :rules="submitRules"
          label-suffix=":"
          :label-width="110"
          label-position="right"
          :span="24"
          :gutter="16"
          :show-reset="false"
          :show-submit="false"
          class="crud-dialog-art-form"
        />

        <ElSkeleton v-if="submitDuplicateChecking" :rows="2" animated class="mt-2" />
        <PerfIndexDuplicatePanel
          v-else-if="submitChecked && hasSubmitDuplicates"
          :matches="submitDuplicateMatches"
          :applications="submitDuplicateApplications"
          :has-in-flight="submitInFlight"
          :semantic-matches="submitSemanticMatches"
          :changeable="canChangeExisting"
          @change-existing="startChangeFromDuplicate"
        />
      </template>
    </FaDialog>

    <PerfIndexChangeDialog ref="editorRef" @saved="handleChangeSaved" />
    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
    <PerfIndexPendingDetailDrawer
      v-model="pendingDetailVisible"
      :item="pendingDetailItem"
      :can-edit="canEditPending"
      :can-submit="canSubmitPending"
      @edit="editFromPendingDetail"
      @submit="submitFromPendingDetail"
      @view-formal="viewFormalFromPendingDetail"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPendingIndexLibrary",
  inheritAttrs: false,
});

import PerfIndexAPI, {
  type PerfIndexAttribute,
  type PerfIndexDuplicateApplication,
  type PerfIndexDuplicateMatch,
  type PerfIndexItem,
  type PerfPendingIndexForm,
  type PerfPendingIndexItem,
  type PerfPendingIndexStatistics,
  type PerfPendingIndexStatus,
  type PerfPendingSubmitForm,
} from "@/api/module_perf/index";
import PerfPeriodAPI from "@/api/module_perf/period";
import { useAuth } from "@/hooks/core/useAuth";
import { useUserStore } from "@stores";
import { h } from "vue";
import PerfIndexChangeDialog from "../components/index-change-dialog.vue";
import PerfIndexDetailDrawer from "../components/index-detail-drawer.vue";
import PerfIndexDuplicatePanel from "../components/index-duplicate-panel.vue";
import PerfIndexPendingDetailDrawer from "../components/index-pending-detail-drawer.vue";
import { useIndexFieldLabels } from "../components/index-labels";
import { canManagePendingCandidates } from "../components/index-permission";
import { useActivationRefresh } from "../components/use-activation-refresh";
import { INDEX_ATTRIBUTE_FALLBACK, useIndexMeta } from "../components/use-index-meta";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import {
  renderTableOperationCell,
  resolveStatusColumns,
  type TableError,
  type TableOperationAction,
} from "@utils";
import type { ColumnOption } from "@/types/component";
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElMessage,
  ElResult,
  ElSkeleton,
  ElTag,
} from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { hasAuth } = useAuth();
const userStore = useUserStore();

/** 与后端 PendingIndexService._assert_manager 同口径：管理员身份或总裁办运营 */
const canManagePending = computed(() => canManagePendingCandidates(userStore.basicInfo));
const canChangeExisting = computed(() => hasAuth("module_perf:index:edit"));

const {
  error: metaError,
  typeOptions,
  attributeOptions,
  categoryOptions,
  deptOptions,
  load: loadMeta,
  reload: reloadMeta,
} = useIndexMeta();

onMounted(() => {
  void loadMeta();
  void loadStats();
  void loadPeriodOptions();
});

interface PendingSearchForm {
  keyword?: string;
  index_type?: string;
  status?: PerfPendingIndexStatus;
  period_code?: string;
  source_dept_id?: number;
}

function emptySearchForm(): PendingSearchForm {
  return {
    keyword: undefined,
    index_type: undefined,
    status: undefined,
    period_code: undefined,
    source_dept_id: undefined,
  };
}

const pendingStats = ref<PerfPendingIndexStatistics>({
  pending: 0,
  in_approval: 0,
  approved: 0,
  ai_flagged: 0,
});

async function loadStats() {
  try {
    pendingStats.value = (await PerfIndexAPI.getPendingStatistics()).data.data;
  } catch {
    // 统计失败不阻塞列表
  }
}

const periodOptions = ref<{ label: string; value: string }[]>([]);

async function loadPeriodOptions() {
  try {
    const res = await PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 });
    periodOptions.value = (res.data.data.items ?? [])
      .filter((item) => item.period_code)
      .map((item) => ({ label: item.period_code || "", value: item.period_code || "" }));
  } catch {
    periodOptions.value = [];
  }
}

const searchForm = ref<PendingSearchForm>(emptySearchForm());
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const statusOptions = computed(() => [
  { label: t("module_perf.index.pending.statusPending"), value: "pending" },
  { label: t("module_perf.index.pending.statusInApproval"), value: "in_approval" },
  { label: t("module_perf.index.pending.statusApproved"), value: "approved" },
  { label: t("module_perf.index.pending.statusRejected"), value: "rejected" },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.pending.keyword"),
    key: "keyword",
    type: "input",
    placeholder: t("module_perf.index.pending.keywordPlaceholder"),
    clearable: true,
    span: 8,
  },
  {
    label: t("module_perf.index.common.indexType"),
    key: "index_type",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.pending.sourcePeriod"),
    key: "period_code",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: periodOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.pending.sourceDept"),
    key: "source_dept_id",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: deptOptions.value,
      clearable: true,
      filterable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.common.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: statusOptions.value,
      clearable: true,
    },
    span: 4,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const { selectedIds, selectedRows, batchDeleting, onTableSelectionChange } =
  useTableSelection<PerfPendingIndexItem>();

function isEditable(row: PerfPendingIndexItem): boolean {
  return row.status === "pending" || row.status === "rejected";
}

function renderDuplicateHint(row: PerfPendingIndexItem) {
  if (row.index_id) {
    return h(ElTag, { size: "small", type: "success", effect: "plain" }, () =>
      t("module_perf.index.pending.statusApproved")
    );
  }
  if (row.duplicate_status === "duplicate") {
    return h(ElTag, { size: "small", type: "warning" }, () =>
      t("module_perf.index.pending.duplicateTag", { code: row.duplicate_code || "—" })
    );
  }
  if (row.duplicate_status === "in_flight") {
    return h(ElTag, { size: "small", type: "danger" }, () =>
      t("module_perf.index.pending.inFlightTag")
    );
  }
  return h(ElTag, { size: "small", type: "info", effect: "plain" }, () =>
    t("module_perf.index.pending.aiNoDuplicate")
  );
}

function rowActions(row: PerfPendingIndexItem): TableOperationAction[] {
  const editable = isEditable(row);
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_perf.index.common.detail"),
      artType: "view",
      perm: "module_perf:index:pending",
      run: () => void openPendingDetail(row),
    },
  ];
  if (row.index_id) {
    actions.push({
      key: "formal",
      label: labels.value.viewFormalIndex,
      artType: "view",
      perm: "module_perf:index:pending",
      run: () => void openFormalIndex(row),
    });
  }
  // 操作按钮由 renderTableOperationCell 按权限过滤：协同人员只有 submit，只读角色只有 detail
  actions.push(
    {
      key: "edit",
      label: t("module_perf.index.common.edit"),
      artType: "edit",
      perm: "module_perf:index:pending_edit",
      disabled: !editable,
      run: () => void openEdit(row),
    },
    {
      key: "submit",
      label: t("module_perf.index.pending.submit"),
      artType: "add",
      perm: "module_perf:index:submit",
      disabled: !editable,
      run: () => void openSubmit(row),
    },
    {
      key: "delete",
      label: t("module_perf.index.common.delete"),
      artType: "delete",
      perm: "module_perf:index:pending_delete",
      disabled: !editable,
      run: () => void handleDelete(row),
    }
  );
  return actions;
}

/** useTable 的 error 只做内部状态，页面错误提示通过 onError 钩子收集 */
const pageError = ref<TableError | null>(null);

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  replaceSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listPending,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfPendingIndexItem>(() => [
      ...(canManagePending.value
        ? ([
            { type: "selection", width: 48, fixed: "left" },
          ] as ColumnOption<PerfPendingIndexItem>[])
        : []),
      { type: "globalIndex", width: 60, label: "序号" },
      {
        prop: "change_no",
        label: labels.value.changeNo,
        width: 120,
        formatter: (row: PerfPendingIndexItem) => row.change_no || "—",
      },
      {
        prop: "index_name",
        label: t("module_perf.index.common.name"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfPendingIndexItem) => row.index_name || "—",
      },
      {
        prop: "code",
        label: labels.value.code,
        width: 100,
        formatter: (row: PerfPendingIndexItem) => row.code || "—",
      },
      {
        prop: "index_type",
        label: t("module_perf.index.common.indexType"),
        width: 150,
        showOverflowTooltip: true,
      },
      {
        prop: "attribute",
        label: labels.value.attribute,
        width: 100,
        formatter: (row: PerfPendingIndexItem) => row.attribute || "—",
      },
      {
        prop: "measurement_dimension",
        label: t("module_perf.index.pending.measurementDimension"),
        width: 110,
        formatter: (row: PerfPendingIndexItem) => row.measurement_dimension || "—",
      },
      {
        prop: "annual_target_value",
        label: t("module_perf.index.pending.annualTarget"),
        width: 120,
        formatter: (row: PerfPendingIndexItem) => row.annual_target_value || "—",
      },
      {
        prop: "weight",
        label: t("module_perf.index.pending.weight"),
        width: 80,
        formatter: (row: PerfPendingIndexItem) => row.weight || "—",
      },
      {
        prop: "cap_score",
        label: t("module_perf.index.pending.capScore"),
        width: 80,
        formatter: (row: PerfPendingIndexItem) => row.cap_score || "—",
      },
      {
        prop: "source_contract_name",
        label: t("module_perf.index.pending.sourceContract"),
        minWidth: 170,
        showOverflowTooltip: true,
        formatter: (row: PerfPendingIndexItem) => row.source_contract_name || "—",
      },
      {
        prop: "source_dept_name",
        label: t("module_perf.index.pending.sourcePeriodDept"),
        minWidth: 150,
        showOverflowTooltip: true,
        formatter: (row: PerfPendingIndexItem) =>
          [row.source_period_code, row.source_dept_name].filter(Boolean).join(" · ") || "—",
      },
      {
        prop: "owner_dept_name",
        label: labels.value.ownerDept,
        width: 130,
        formatter: (row: PerfPendingIndexItem) => row.owner_dept_name || "—",
      },
      {
        prop: "duplicate_status",
        label: t("module_perf.index.pending.aiPrecheck"),
        minWidth: 170,
        formatter: (row: PerfPendingIndexItem) => renderDuplicateHint(row),
      },
      {
        prop: "status",
        label: t("module_perf.index.common.status"),
        width: 110,
        status: {
          pending: { type: "info", text: t("module_perf.index.pending.statusPending") },
          in_approval: { type: "warning", text: t("module_perf.index.pending.statusInApproval") },
          approved: { type: "success", text: t("module_perf.index.pending.statusApproved") },
          rejected: { type: "danger", text: t("module_perf.index.pending.statusRejected") },
        },
      },
      {
        prop: "creator_name",
        label: t("module_perf.index.common.creator"),
        width: 110,
        formatter: (row: PerfPendingIndexItem) => row.creator_name || "—",
      },
      {
        prop: "updated_time",
        label: t("module_perf.index.common.updatedTime"),
        width: 165,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 210,
        fixed: "right",
        align: "center",
        formatter: (row: PerfPendingIndexItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

useActivationRefresh(async () => {
  await Promise.all([refreshData(), loadStats()]);
});

async function handleSearchBarSearch(params: PendingSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    keyword: params.keyword?.trim() || undefined,
    index_type: params.index_type,
    status: params.status,
    period_code: params.period_code,
    source_dept_id: params.source_dept_id,
  });
  await getData();
}

// ── 新建 / 编辑候选 ──
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const createLoading = ref(false);
const { dialogVisible: dialog } = useCrudDialog();

const initialForm: PerfPendingIndexForm = {
  id: undefined,
  index_name: undefined,
  index_type: undefined,
  definition: undefined,
  attribute: undefined,
  owner_dept_id: undefined,
  source_dept_id: undefined,
};
const formData = ref<PerfPendingIndexForm>({ ...initialForm });

const formRules = reactive({
  index_name: [
    { required: true, message: t("module_perf.index.pending.nameRequired"), trigger: "blur" },
  ],
  index_type: [
    { required: true, message: t("module_perf.index.pending.typeRequired"), trigger: "change" },
  ],
});

const {
  submitLoading,
  handleCloseDialog: handleClose,
  handleOpenDialog,
  handleSubmit,
} = useCrudForm<PerfPendingIndexForm>({
  formData,
  initialFormData: initialForm,
  dialogVisible: dialog,
  dataFormRef: formRef,
  formRenderKey,
  detailApi: async (id) => {
    const row = data.value.find((item) => Number(item.id) === id);
    if (!row) throw new Error("candidate not found");
    return {
      data: {
        data: {
          id: row.id,
          index_name: row.index_name,
          index_type: row.index_type,
          definition: row.definition ?? undefined,
          attribute: row.attribute ?? undefined,
          owner_dept_id: row.owner_dept_id ?? undefined,
          source_dept_id: row.data_source_id ?? undefined,
        } satisfies PerfPendingIndexForm,
      },
    };
  },
  createApi: (form) => PerfIndexAPI.createPending(normalizePendingForm(form)),
  updateApi: (id, form) => PerfIndexAPI.updatePending(id, normalizePendingForm(form)),
  titles: {
    create: t("module_perf.index.pending.createTitle"),
    update: t("module_perf.index.pending.editTitle"),
  },
  onCreateSuccess: async () => {
    ElMessage.success(t("module_perf.index.pending.created"));
    await refreshData();
    await loadStats();
  },
  onUpdateSuccess: async () => {
    ElMessage.success(t("module_perf.index.pending.updated"));
    await refreshUpdate();
    await loadStats();
  },
});

function normalizePendingForm(form: PerfPendingIndexForm): PerfPendingIndexForm {
  return {
    index_name: form.index_name?.trim() || undefined,
    index_type: form.index_type,
    definition: form.definition?.trim() || undefined,
    attribute: form.attribute,
    owner_dept_id: form.owner_dept_id || undefined,
    source_dept_id: form.source_dept_id || undefined,
  };
}

const formItems = computed<FormItem[]>(() => [
  {
    key: "index_name",
    label: t("module_perf.index.common.name"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.namePlaceholder"), maxlength: 500 },
  },
  {
    key: "index_type",
    label: t("module_perf.index.common.indexType"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeOptions.value,
      filterable: true,
    },
  },
  {
    key: "definition",
    label: t("module_perf.index.common.definition"),
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      placeholder: t("module_perf.index.pending.definitionEditPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
  {
    key: "attribute",
    label: t("module_perf.index.pending.defaultAttribute"),
    type: "select",
    span: 12,
    props: {
      placeholder: labels.value.attributePlaceholder,
      options: attributeOptions.value,
      clearable: true,
    },
  },
  {
    key: "owner_dept_id",
    label: t("module_perf.index.pending.recommendedOrg"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.pending.orgGeneral"),
      options: deptOptions.value,
      filterable: true,
      clearable: true,
    },
  },
  {
    key: "source_dept_id",
    label: t("module_perf.index.pending.dataSource"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.pending.dataSourcePlaceholder"),
      options: deptOptions.value,
      filterable: true,
      clearable: true,
    },
  },
]);

async function openCreate() {
  if (createLoading.value) return;
  createLoading.value = true;
  try {
    await handleOpenDialog("create");
  } finally {
    createLoading.value = false;
  }
}

async function openEdit(row: PerfPendingIndexItem) {
  if (row.id == null || !isEditable(row)) return;
  try {
    await handleOpenDialog("update", Number(row.id));
  } catch {
    await handleClose();
    ElMessage.error(labels.value.detailLoadFailed);
  }
}

async function handleFormSubmit() {
  if (submitLoading.value) return;
  await handleSubmit();
}

async function handleDialogClose() {
  await handleClose();
}

async function handleDelete(row: PerfPendingIndexItem) {
  if (row.id == null || !isEditable(row)) return;
  try {
    await confirmAction(t("module_perf.index.pending.deleteConfirm", { name: row.index_name }));
  } catch {
    return;
  }
  try {
    await PerfIndexAPI.deletePending([Number(row.id)]);
    ElMessage.success(t("module_perf.index.pending.deleted"));
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
    await loadStats();
  } catch {
    // 失败提示由请求拦截器统一给出
  }
}

async function handleBatchDelete() {
  const ids = selectedIds.value;
  if (!ids.length || batchDeleting.value) return;
  try {
    await confirmBatchDelete(
      ids.length,
      selectedRows.value.map((row) => row.index_name)
    );
  } catch {
    return;
  }
  batchDeleting.value = true;
  try {
    const res = await PerfIndexAPI.deletePending(ids);
    const count = res.data.data?.count ?? ids.length;
    ElMessage.success(t("module_perf.index.labels.batchDeleted", { count }));
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
    await loadStats();
  } catch {
    // 失败提示由请求拦截器统一给出
  } finally {
    batchDeleting.value = false;
  }
}

// ── 候选详情抽屉 ──
const pendingDetailVisible = ref(false);
const pendingDetailItem = ref<PerfPendingIndexItem | null>(null);

const canEditPending = computed(() => {
  const item = pendingDetailItem.value;
  return Boolean(item && isEditable(item) && hasAuth("module_perf:index:pending_edit"));
});
const canSubmitPending = computed(() => {
  const item = pendingDetailItem.value;
  return Boolean(item && isEditable(item) && hasAuth("module_perf:index:submit"));
});

function openPendingDetail(row: PerfPendingIndexItem) {
  if (row.id == null) return;
  pendingDetailItem.value = row;
  pendingDetailVisible.value = true;
}

function editFromPendingDetail() {
  const row = pendingDetailItem.value;
  pendingDetailVisible.value = false;
  if (row) void openEdit(row);
}

function submitFromPendingDetail() {
  const row = pendingDetailItem.value;
  pendingDetailVisible.value = false;
  if (row) void openSubmit(row);
}

function viewFormalFromPendingDetail() {
  const row = pendingDetailItem.value;
  if (row) void openFormalIndex(row);
}

// ── 查看收录后的正式指标 ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

async function openFormalIndex(row: PerfPendingIndexItem) {
  if (!row.index_id) return;
  try {
    const res = await PerfIndexAPI.getIndexDetail(row.index_id);
    detailItem.value = res.data.data;
    detailVisible.value = true;
  } catch {
    ElMessage.error(labels.value.detailLoadFailed);
  }
}

// ── 发起收录审批 ──
const submitVisible = ref(false);
const submitActionLoading = ref(false);
const submitDuplicateChecking = ref(false);
const submitChecked = ref(false);
const submitItem = ref<PerfPendingIndexItem | null>(null);
const submitFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const submitDuplicateMatches = ref<PerfIndexDuplicateMatch[]>([]);
const submitSemanticMatches = ref<PerfIndexDuplicateMatch[]>([]);
const submitInFlight = ref(false);
const submitDuplicateApplications = ref<PerfIndexDuplicateApplication[]>([]);
const editorRef = ref<InstanceType<typeof PerfIndexChangeDialog> | null>(null);

const submitForm = ref<PerfPendingSubmitForm>({
  id: 0,
  category: "",
  attribute: undefined,
  source_dept_id: undefined,
  responsible_dept_id: undefined,
  definition: "",
});

const hasSubmitDuplicates = computed(
  () =>
    submitDuplicateMatches.value.length > 0 ||
    submitInFlight.value ||
    submitSemanticMatches.value.length > 0
);

const submitRules = reactive({
  source_dept_id: [
    { required: true, message: labels.value.sourceDeptPlaceholder, trigger: "change" },
  ],
  definition: [
    {
      required: true,
      message: t("module_perf.index.pending.definitionPlaceholder"),
      trigger: "blur",
    },
  ],
});

const submitFormItems = computed<FormItem[]>(() => [
  {
    key: "category",
    label: t("module_perf.index.common.category"),
    type: "select",
    span: 24,
    props: {
      placeholder: t("module_perf.index.pending.categoryPlaceholder"),
      options: categoryOptions.value,
      filterable: true,
      allowCreate: true,
      defaultFirstOption: true,
    },
  },
  {
    key: "attribute",
    label: labels.value.attribute,
    type: "select",
    span: 12,
    props: {
      placeholder: labels.value.attributePlaceholder,
      options: attributeOptions.value,
      clearable: true,
    },
  },
  {
    key: "source_dept_id",
    label: labels.value.sourceDept,
    type: "select",
    span: 12,
    props: {
      placeholder: labels.value.sourceDeptPlaceholder,
      options: deptOptions.value,
      filterable: true,
    },
  },
  {
    key: "responsible_dept_id",
    label: labels.value.responsibleDept,
    type: "select",
    span: 12,
    props: {
      placeholder: labels.value.responsibleDeptPlaceholder,
      options: deptOptions.value,
      filterable: true,
      clearable: true,
    },
  },
  {
    key: "definition",
    label: t("module_perf.index.common.definition"),
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      placeholder: t("module_perf.index.pending.definitionPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
]);

function resetSubmitDuplicateState() {
  submitChecked.value = false;
  submitDuplicateMatches.value = [];
  submitSemanticMatches.value = [];
  submitInFlight.value = false;
  submitDuplicateApplications.value = [];
}

/** 历史候选可能存旧文案，非标准属性不提交，避免后端校验失败 */
function normalizeAttribute(value?: string | null): PerfIndexAttribute | undefined {
  return value && INDEX_ATTRIBUTE_FALLBACK.includes(value as PerfIndexAttribute)
    ? (value as PerfIndexAttribute)
    : undefined;
}

async function runSubmitDuplicateCheck(name: string): Promise<boolean> {
  submitDuplicateChecking.value = true;
  try {
    const res = await PerfIndexAPI.checkIndexDuplicate(name);
    const result = res.data.data;
    submitDuplicateMatches.value = result.matches ?? [];
    submitSemanticMatches.value = result.semantic_matches ?? [];
    submitInFlight.value = result.has_in_flight;
    submitDuplicateApplications.value = result.applications ?? [];
    submitChecked.value = true;
    return true;
  } catch {
    submitChecked.value = false;
    return false;
  } finally {
    submitDuplicateChecking.value = false;
  }
}

async function openSubmit(row: PerfPendingIndexItem) {
  if (row.id == null || !isEditable(row)) return;
  submitItem.value = row;
  submitForm.value = {
    id: Number(row.id),
    category: "",
    attribute: normalizeAttribute(row.attribute),
    source_dept_id: row.data_source_id ?? undefined,
    responsible_dept_id: row.owner_dept_id ?? undefined,
    definition: row.definition ?? "",
  };
  resetSubmitDuplicateState();
  submitVisible.value = true;
  await runSubmitDuplicateCheck(row.index_name);
}

function closeSubmit() {
  submitVisible.value = false;
  submitItem.value = null;
  resetSubmitDuplicateState();
}

async function handleSubmitInclusion() {
  if (submitActionLoading.value || submitDuplicateChecking.value) return;
  const form = submitFormRef.value;
  if (!form) return;
  const valid = await (form.validate?.() ?? Promise.resolve(false)).catch(() => false);
  if (!valid) return;

  const item = submitItem.value;
  if (!item) return;
  if (!submitChecked.value || submitInFlight.value) {
    const checked = await runSubmitDuplicateCheck(item.index_name);
    if (!checked) {
      ElMessage.error(labels.value.duplicateCheckFailed);
      return;
    }
  }
  if (submitInFlight.value) {
    ElMessage.error(labels.value.inFlightHint);
    return;
  }
  if (submitDuplicateMatches.value.length) {
    // 生效库内不允许重名：同名只能对已有指标发起变更
    ElMessage.error(labels.value.duplicateHint);
    return;
  }
  if (submitSemanticMatches.value.length) {
    // 语义相似只是建议，不阻断收录
    ElMessage.warning(labels.value.semanticHint);
  }

  submitActionLoading.value = true;
  try {
    const res = await PerfIndexAPI.submitPending({
      id: submitForm.value.id,
      category: submitForm.value.category?.trim() || undefined,
      attribute: submitForm.value.attribute,
      source_dept_id: submitForm.value.source_dept_id,
      responsible_dept_id: submitForm.value.responsible_dept_id,
      definition: submitForm.value.definition?.trim(),
    });
    submitVisible.value = false;
    submitItem.value = null;
    resetSubmitDuplicateState();
    ElMessage.success(
      res.data.data.status === "approved"
        ? labels.value.directInclusionSuccess
        : t("module_perf.index.pending.submitted")
    );
    await refreshUpdate();
    await loadStats();
  } catch {
    // 失败提示由请求拦截器统一给出
  } finally {
    submitActionLoading.value = false;
  }
}

async function startChangeFromDuplicate(row: PerfIndexDuplicateMatch) {
  closeSubmit();
  await editorRef.value?.openEdit({ id: row.id });
}

async function handleChangeSaved() {
  await refreshData();
  await loadStats();
}
</script>

<style scoped>
.pending-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}

.pending-stat-value {
  margin-top: 4px;
  font-size: 24px;
  font-weight: 600;
  line-height: 32px;
}

@media (width <= 768px) {
  .pending-stats {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
