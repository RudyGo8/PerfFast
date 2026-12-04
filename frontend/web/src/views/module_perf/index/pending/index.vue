<!--
  待确认指标库：合约签约沉淀的候选指标池（模块未上线前支持手工新建）。
  收录审批通过后由后端写入指标库；候选数据落在 biz_index_change（is_pending_inclusion=true）。
-->
<template>
  <div class="fa-full-height">
    <ElCard v-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.index.common.errorTitle')"
        :sub-title="error?.message"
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
            <FaTableHeaderLeft
              :perm-create="['module_perf:index:add']"
              :create-loading="createLoading"
              @add="openCreate"
            />
          </template>
        </FaTableHeader>

        <FaTable
          :loading="loading"
          row-key="id"
          :data="data"
          :columns="columns"
          :pagination="pagination"
          :empty-text="t('module_perf.index.pending.empty')"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </ElCard>
    </template>

    <FaDialog
      v-model="dialog.visible"
      :title="dialog.title"
      width="720px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialog.type"
      :confirm-loading="submitLoading"
      @cancel="handleClose"
      @close="handleClose"
      @confirm="handleSubmit()"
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

    <FaDialog
      v-model="submitVisible"
      :title="t('module_perf.index.pending.submitTitle')"
      width="620px"
      form-mode="create"
      :confirm-loading="submitActionLoading"
      @cancel="submitVisible = false"
      @close="submitVisible = false"
      @confirm="handleSubmitInclusion"
    >
      <ElAlert type="info" :closable="false" show-icon class="mb-3">
        {{ t("module_perf.index.pending.submitHint", { name: submitItem?.index_name || "" }) }}
      </ElAlert>
      <FaForm
        ref="submitFormRef"
        v-model="submitForm"
        :items="submitFormItems"
        :rules="submitRules"
        label-suffix=":"
        :label-width="100"
        label-position="right"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />

      <ElAlert
        v-if="submitDuplicateApplications.length"
        type="error"
        :closable="false"
        show-icon
        class="mt-2"
      >
        <template #title>{{ labels.inFlightTitle }}</template>
        <div class="text-xs">{{ labels.inFlightHint }}</div>
      </ElAlert>

      <template v-else-if="submitDuplicateMatches.length">
        <ElAlert type="warning" :closable="false" show-icon class="mt-2">
          <template #title>{{ labels.duplicateTitle }}</template>
          <div class="text-xs">{{ labels.duplicateHint }}</div>
        </ElAlert>
        <ElTable
          :data="submitDuplicateMatches"
          size="small"
          border
          max-height="200"
          row-key="id"
          class="mt-2"
        >
          <ElTableColumn prop="name" :label="t('module_perf.index.common.name')" min-width="150" />
          <ElTableColumn prop="code" :label="labels.code" width="90" />
          <ElTableColumn
            prop="index_type"
            :label="t('module_perf.index.common.indexType')"
            width="110"
          />
          <ElTableColumn prop="status" :label="t('module_perf.index.common.status')" width="80">
            <template #default="{ row }">
              {{
                row.status === 0
                  ? t("module_perf.index.common.enabled")
                  : t("module_perf.index.common.disabled")
              }}
            </template>
          </ElTableColumn>
        </ElTable>
        <ElCheckbox v-model="submitForm.duplicate_confirmed" class="mt-2">
          {{ labels.duplicateConfirmedSubmit }}
        </ElCheckbox>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPendingIndexLibrary",
  inheritAttrs: false,
});

import PerfIndexAPI, {
  type PerfIndexDuplicateApplication,
  type PerfIndexDuplicateMatch,
  type PerfIndexMeta,
  type PerfPendingIndexForm,
  type PerfPendingIndexItem,
  type PerfPendingIndexStatus,
  type PerfPendingSubmitForm,
} from "@/api/module_perf/index";
import { useIndexFieldLabels } from "../components/index-labels";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { renderTableOperationCell, resolveStatusColumns, type TableOperationAction } from "@utils";
import { ElAlert, ElCheckbox, ElMessage, ElResult, ElTable, ElTableColumn } from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();

const meta = ref<PerfIndexMeta>({ types: [], attributes: [], categories: [], depts: [] });
const typeOptions = computed(() =>
  meta.value.types.map((item) => ({ label: item.label, value: item.label }))
);
const categoryOptions = computed(() =>
  meta.value.categories.map((item) => ({ label: item.label, value: item.label }))
);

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
    span: 5,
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
    span: 5,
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
    span: 5,
  },
  {
    label: t("module_perf.index.pending.source"),
    key: "source",
    type: "input",
    placeholder: t("module_perf.index.pending.sourcePlaceholder"),
    clearable: true,
    span: 5,
  },
]);

function rowActions(row: PerfPendingIndexItem): TableOperationAction[] {
  const editable = row.status === "pending" || row.status === "rejected";
  return [
    {
      key: "edit",
      label: t("module_perf.index.common.edit"),
      artType: "edit",
      perm: "module_perf:index:edit",
      disabled: !editable,
      run: () => void openEdit(row),
    },
    {
      key: "submit",
      label: t("module_perf.index.pending.submit"),
      artType: "add",
      perm: "module_perf:index:submit",
      disabled: !editable,
      run: () => openSubmit(row),
    },
    {
      key: "delete",
      label: t("module_perf.index.common.delete"),
      artType: "delete",
      perm: "module_perf:index:delete",
      disabled: !editable,
      run: () => void handleDelete(row),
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
  replaceSearchParams,
  resetSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listPending,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfPendingIndexItem>(() => [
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
        width: 160,
        showOverflowTooltip: true,
      },
      {
        prop: "measurement_dimension",
        label: t("module_perf.index.pending.measurementDimension"),
        width: 120,
        formatter: (row: PerfPendingIndexItem) => row.measurement_dimension || "—",
      },
      {
        prop: "annual_target_value",
        label: t("module_perf.index.pending.annualTarget"),
        width: 140,
        formatter: (row: PerfPendingIndexItem) => row.annual_target_value || "—",
      },
      {
        prop: "weight",
        label: t("module_perf.index.pending.weight"),
        width: 90,
        formatter: (row: PerfPendingIndexItem) => row.weight || "—",
      },
      {
        prop: "cap_score",
        label: t("module_perf.index.pending.capScore"),
        width: 90,
        formatter: (row: PerfPendingIndexItem) => row.cap_score || "—",
      },
      {
        prop: "source_contract_name",
        label: t("module_perf.index.pending.sourceContract"),
        minWidth: 180,
        showOverflowTooltip: true,
        formatter: (row: PerfPendingIndexItem) => row.source_contract_name || "—",
      },
      {
        prop: "source_dept_name",
        label: t("module_perf.index.pending.sourceDept"),
        width: 150,
        formatter: (row: PerfPendingIndexItem) => row.source_dept_name || "—",
      },
      {
        prop: "owner_dept_name",
        label: labels.value.ownerDept,
        width: 150,
        formatter: (row: PerfPendingIndexItem) => row.owner_dept_name || "—",
      },
      {
        prop: "creator_name",
        label: t("module_perf.index.common.creator"),
        width: 120,
        formatter: (row: PerfPendingIndexItem) => row.creator_name || "—",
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
        prop: "updated_time",
        label: t("module_perf.index.common.updatedTime"),
        width: 168,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 210,
        align: "center",
        formatter: (row: PerfPendingIndexItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
});

async function loadMeta() {
  const res = await PerfIndexAPI.getIndexMeta();
  meta.value = res.data.data;
}

onMounted(() => void loadMeta());

async function handleSearchBarSearch(params: PendingSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    index_name: params.index_name,
    index_type: params.index_type,
    status: params.status,
    source: params.source,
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
    return { data: { data: row as unknown as PerfPendingIndexForm } };
  },
  createApi: (form) => PerfIndexAPI.createPending(form),
  updateApi: (id, form) => PerfIndexAPI.updatePending(id, form),
  titles: {
    create: t("module_perf.index.pending.createTitle"),
    update: t("module_perf.index.pending.editTitle"),
  },
  onCreateSuccess: async () => {
    ElMessage.success(t("module_perf.index.pending.created"));
    await refreshCreate();
  },
  onUpdateSuccess: async () => {
    ElMessage.success(t("module_perf.index.pending.updated"));
    await refreshUpdate();
  },
});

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
  createLoading.value = true;
  try {
    await handleOpenDialog("create");
  } finally {
    createLoading.value = false;
  }
}

async function openEdit(row: PerfPendingIndexItem) {
  if (row.id == null) return;
  await handleOpenDialog("update", Number(row.id));
}

async function handleDelete(row: PerfPendingIndexItem) {
  if (row.id == null) return;
  try {
    await confirmAction(t("module_perf.index.pending.deleteConfirm", { name: row.index_name }));
    await PerfIndexAPI.deletePending([Number(row.id)]);
    ElMessage.success(t("module_perf.index.pending.deleted"));
    await refreshUpdate();
  } catch {
    // 用户取消或请求失败（拦截器已提示）
  }
}

// ── 提交收录审批 ──
const submitVisible = ref(false);
const submitActionLoading = ref(false);
const submitItem = ref<PerfPendingIndexItem | null>(null);
const submitFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const submitDuplicateMatches = ref<PerfIndexDuplicateMatch[]>([]);
const submitDuplicateApplications = ref<PerfIndexDuplicateApplication[]>([]);
const submitForm = ref<PerfPendingSubmitForm>({
  id: 0,
  category: "",
  attribute: undefined,
  source_dept_id: undefined,
  responsible_dept_id: undefined,
  definition: "",
  duplicate_confirmed: false,
});
const attributeOptions = computed(() =>
  meta.value.attributes.map((item) => ({ label: item, value: item }))
);
const deptOptions = computed(() =>
  meta.value.depts.map((item) => ({ label: item.label, value: item.value }))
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

async function openSubmit(row: PerfPendingIndexItem) {
  if (row.id == null) return;
  submitItem.value = row;
  submitForm.value = {
    id: Number(row.id),
    category: "",
    attribute: undefined,
    source_dept_id: undefined,
    responsible_dept_id: undefined,
    definition: "",
    duplicate_confirmed: false,
  };
  submitDuplicateMatches.value = [];
  submitDuplicateApplications.value = [];
  submitVisible.value = true;
  try {
    const res = await PerfIndexAPI.checkIndexDuplicate(row.index_name);
    submitDuplicateMatches.value = res.data.data.matches;
    submitDuplicateApplications.value = res.data.data.applications;
  } catch {
    // 查重失败不阻断用户填写，提交时后端仍会强制校验
  }
}

async function handleSubmitInclusion() {
  const form = submitFormRef.value;
  if (!form) return;
  const valid = await (form.validate?.() ?? Promise.resolve(false)).catch(() => false);
  if (!valid) return;
  if (submitDuplicateApplications.value.length) {
    ElMessage.error(labels.value.inFlightHint);
    return;
  }
  if (submitDuplicateMatches.value.length && !submitForm.value.duplicate_confirmed) {
    ElMessage.warning(labels.value.duplicateHint);
    return;
  }
  submitActionLoading.value = true;
  try {
    await PerfIndexAPI.submitPending({
      id: submitForm.value.id,
      category: submitForm.value.category?.trim() || undefined,
      attribute: submitForm.value.attribute,
      source_dept_id: submitForm.value.source_dept_id,
      responsible_dept_id: submitForm.value.responsible_dept_id,
      definition: submitForm.value.definition?.trim(),
      duplicate_confirmed: submitForm.value.duplicate_confirmed,
    });
    submitVisible.value = false;
    submitDuplicateMatches.value = [];
    submitDuplicateApplications.value = [];
    ElMessage.success(t("module_perf.index.pending.submitted"));
    await refreshUpdate();
  } finally {
    submitActionLoading.value = false;
  }
}
</script>
