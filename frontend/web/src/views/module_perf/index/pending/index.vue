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
      <FaSearchBar
        v-show="showSearchBar"
        ref="searchBarRef"
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        :rules="searchBarRules"
        :is-expand="false"
        :show-expand="false"
        :show-reset="true"
        :show-search="true"
        :disabled-search="false"
        @search="handleSearchBarSearch"
        @reset="onResetSearch"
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
        :label-width="120"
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
      :confirm-text="submitConfirmText"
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
          v-model:confirmed="submitForm.duplicate_confirmed"
          :matches="submitDuplicateMatches"
          :applications="submitDuplicateApplications"
          :has-in-flight="submitInFlight"
          :semantic-matches="submitSemanticMatches"
          :confirm-label="labels.duplicateConfirmedSubmit"
          :changeable="canChangeExisting"
          @change-existing="startChangeFromDuplicate"
        />
      </template>
    </FaDialog>

    <PerfIndexChangeDialog ref="editorRef" @saved="handleChangeSaved" />
    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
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
  type PerfPendingIndexStatus,
  type PerfPendingSubmitForm,
} from "@/api/module_perf/index";
import { useAuth } from "@/hooks/core/useAuth";
import { useUserStore } from "@stores";
import PerfIndexChangeDialog from "../components/index-change-dialog.vue";
import PerfIndexDetailDrawer from "../components/index-detail-drawer.vue";
import PerfIndexDuplicatePanel from "../components/index-duplicate-panel.vue";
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

onMounted(() => void loadMeta());

interface PendingSearchForm {
  index_name?: string;
  index_type?: string;
  status?: PerfPendingIndexStatus;
  source?: string;
}

function emptySearchForm(): PendingSearchForm {
  return { index_name: undefined, index_type: undefined, status: undefined, source: undefined };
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
    label: t("module_perf.index.common.name"),
    key: "index_name",
    type: "input",
    placeholder: t("module_perf.index.pending.namePlaceholder"),
    clearable: true,
    span: 6,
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
    span: 6,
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
    span: 6,
  },
  {
    label: t("module_perf.index.pending.source"),
    key: "source",
    type: "input",
    placeholder: t("module_perf.index.pending.sourcePlaceholder"),
    clearable: true,
    span: 6,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const { selectedIds, selectedRows, batchDeleting, onTableSelectionChange } =
  useTableSelection<PerfPendingIndexItem>();

function isEditable(row: PerfPendingIndexItem): boolean {
  return row.status === "pending" || row.status === "rejected";
}

function rowActions(row: PerfPendingIndexItem): TableOperationAction[] {
  const editable = isEditable(row);
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: labels.value.viewFormalIndex,
      artType: "view",
      perm: "module_perf:index:pending",
      disabled: !row.index_id,
      run: () => void openFormalIndex(row),
    },
  ];
  if (!canManagePending.value) return actions;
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
  resetSearchParams,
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
        label: t("module_perf.index.pending.sourceDept"),
        width: 130,
        formatter: (row: PerfPendingIndexItem) => row.source_dept_name || "—",
      },
      {
        prop: "owner_dept_name",
        label: labels.value.ownerDept,
        width: 130,
        formatter: (row: PerfPendingIndexItem) => row.owner_dept_name || "—",
      },
      {
        prop: "submit_count",
        label: labels.value.submitCount,
        width: 90,
        formatter: (row: PerfPendingIndexItem) => String(row.submit_count ?? 0),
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

useActivationRefresh(refreshData);

async function handleSearchBarSearch(params: PendingSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    index_name: params.index_name?.trim() || undefined,
    index_type: params.index_type,
    status: params.status,
    source: params.source?.trim() || undefined,
  });
  await getData();
}

async function onResetSearch() {
  searchForm.value = emptySearchForm();
  await resetSearchParams();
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
  measurement_dimension: undefined,
  annual_target_value: undefined,
  weight: undefined,
  cap_score: undefined,
  source_type: undefined,
  source_contract_id: undefined,
  source_contract_uuid: undefined,
  source_contract_name: undefined,
  source_dept_name: undefined,
  owner_dept_name: undefined,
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
    return { data: { data: row as unknown as PerfPendingIndexForm } };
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
  },
  onUpdateSuccess: async () => {
    ElMessage.success(t("module_perf.index.pending.updated"));
    await refreshUpdate();
  },
});

const OPTIONAL_PENDING_KEYS = [
  "measurement_dimension",
  "annual_target_value",
  "weight",
  "cap_score",
  "source_type",
  "source_contract_uuid",
  "source_contract_name",
  "source_dept_name",
  "owner_dept_name",
] as const;

function normalizePendingForm(form: PerfPendingIndexForm): PerfPendingIndexForm {
  const payload: PerfPendingIndexForm = {
    ...form,
    index_name: form.index_name?.trim() || undefined,
  };
  for (const key of OPTIONAL_PENDING_KEYS) {
    payload[key] = form[key]?.trim() || undefined;
  }
  return payload;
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
    key: "measurement_dimension",
    label: t("module_perf.index.pending.measurementDimension"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.measurementPlaceholder"), maxlength: 200 },
  },
  {
    key: "annual_target_value",
    label: t("module_perf.index.pending.annualTarget"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.targetPlaceholder"), maxlength: 200 },
  },
  {
    key: "weight",
    label: t("module_perf.index.pending.weight"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.weightPlaceholder"), maxlength: 50 },
  },
  {
    key: "cap_score",
    label: t("module_perf.index.pending.capScore"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.capPlaceholder"), maxlength: 50 },
  },
  {
    key: "source_contract_name",
    label: t("module_perf.index.pending.sourceContract"),
    type: "input",
    span: 24,
    props: {
      placeholder: t("module_perf.index.pending.sourceContractPlaceholder"),
      maxlength: 500,
    },
  },
  {
    key: "owner_dept_name",
    label: labels.value.ownerDept,
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.sourceDeptPlaceholder"), maxlength: 200 },
  },
  {
    key: "source_dept_name",
    label: t("module_perf.index.pending.sourceDept"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.pending.sourceDeptPlaceholder"), maxlength: 200 },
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
  } catch {
    // 失败提示由请求拦截器统一给出
  } finally {
    batchDeleting.value = false;
  }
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
  duplicate_confirmed: false,
});

const hasSubmitDuplicates = computed(
  () =>
    submitDuplicateMatches.value.length > 0 ||
    submitInFlight.value ||
    submitSemanticMatches.value.length > 0
);

const submitConfirmText = computed(() =>
  submitDuplicateMatches.value.length > 0 && !submitInFlight.value
    ? labels.value.continueSubmit
    : undefined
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
    type: "textarea",
    span: 24,
    props: {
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
  submitForm.value.duplicate_confirmed = false;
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
    source_dept_id: undefined,
    responsible_dept_id: row.owner_dept_id ?? undefined,
    definition: "",
    duplicate_confirmed: false,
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
  if (
    (submitDuplicateMatches.value.length || submitSemanticMatches.value.length) &&
    !submitForm.value.duplicate_confirmed
  ) {
    ElMessage.warning(labels.value.duplicateHint);
    return;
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
      duplicate_confirmed: submitForm.value.duplicate_confirmed,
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
}
</script>
