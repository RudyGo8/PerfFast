<!--
  指标管理：检索 + 新增/编辑/删除指标。
  所有写操作都生成指标变更审批单（三轮：总裁办运营 → 分管 EMT → COO），
  审批通过后才真正写入指标库，复刻旧系统流程。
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
          :empty-text="t('module_perf.index.management.empty')"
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
        :label-width="100"
        label-position="right"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfIndexManagement",
  inheritAttrs: false,
});

import PerfIndexAPI, {
  type PerfIndexAttribute,
  type PerfIndexForm,
  type PerfIndexItem,
  type PerfIndexMeta,
  type PerfIndexStatus,
} from "@/api/module_perf/index";
import PerfIndexDetailDrawer from "../components/index-detail-drawer.vue";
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
import { ElMessage, ElResult } from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();

interface IndexSearchForm {
  name?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute;
  category?: string;
  status?: PerfIndexStatus;
}

function emptySearchForm(): IndexSearchForm {
  return {
    name: undefined,
    index_type: undefined,
    attribute: undefined,
    category: undefined,
    status: undefined,
  };
}

const meta = ref<PerfIndexMeta>({ types: [], attributes: [], categories: [], depts: [] });

const searchForm = ref<IndexSearchForm>(emptySearchForm());
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const typeOptions = computed(() =>
  meta.value.types.map((item) => ({ label: item.label, value: item.label }))
);
const categoryOptions = computed(() =>
  meta.value.categories.map((item) => ({
    label: `${item.label} (${item.count})`,
    value: item.label,
  }))
);
const deptOptions = computed(() =>
  meta.value.depts.map((item) => ({ label: item.label, value: item.value }))
);
const categoryFormOptions = computed(() =>
  meta.value.categories.map((item) => ({ label: item.label, value: item.label }))
);

const attributeOptions = computed(() =>
  meta.value.attributes.map((item) => ({ label: item, value: item }))
);

const statusOptions = computed(() => [
  { label: t("module_perf.index.common.enabled"), value: 0 },
  { label: t("module_perf.index.common.disabled"), value: 1 },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.common.name"),
    key: "name",
    type: "input",
    placeholder: t("module_perf.index.management.namePlaceholder"),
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
    label: labels.value.attribute,
    key: "attribute",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: attributeOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.common.category"),
    key: "category",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: categoryOptions.value,
      clearable: true,
      filterable: true,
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
]);

function rowActions(row: PerfIndexItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.index.common.detail"),
      artType: "view",
      perm: "module_perf:index:query",
      run: () => void openDetail(row),
    },
    {
      key: "edit",
      label: t("module_perf.index.common.edit"),
      artType: "edit",
      perm: "module_perf:index:edit",
      run: () => void openEdit(row),
    },
    {
      key: "delete",
      label: t("module_perf.index.common.delete"),
      artType: "delete",
      perm: "module_perf:index:delete",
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
  refreshRemove,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listIndex,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfIndexItem>(() => [
      {
        prop: "name",
        label: t("module_perf.index.common.name"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) => row.name || "—",
      },
      {
        prop: "code",
        label: labels.value.code,
        width: 120,
        formatter: (row: PerfIndexItem) => row.code || "—",
      },
      {
        prop: "index_type",
        label: t("module_perf.index.common.indexType"),
        width: 160,
        showOverflowTooltip: true,
      },
      {
        prop: "attribute",
        label: labels.value.attribute,
        width: 110,
        formatter: (row: PerfIndexItem) => row.attribute || "—",
      },
      {
        prop: "usage_count",
        label: labels.value.usageCount,
        width: 120,
        formatter: (row: PerfIndexItem) => String(row.usage_count ?? 0),
      },
      {
        prop: "category",
        label: t("module_perf.index.common.category"),
        minWidth: 140,
        showOverflowTooltip: true,
      },
      {
        prop: "depts",
        label: t("module_perf.index.common.depts"),
        minWidth: 240,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) =>
          row.depts
            ? `${row.depts}${row.depts_truncated ? `（${t("module_perf.index.common.deptsTruncated")}）` : ""}`
            : "—",
      },
      {
        prop: "status",
        label: t("module_perf.index.common.status"),
        width: 100,
        status: {
          0: { type: "success", text: t("module_perf.index.common.enabled") },
          1: { type: "danger", text: t("module_perf.index.common.disabled") },
        },
      },
      {
        prop: "creator_name",
        label: t("module_perf.index.common.creator"),
        width: 120,
        formatter: (row: PerfIndexItem) => row.creator_name || "—",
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
        formatter: (row: PerfIndexItem) =>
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

async function handleSearchBarSearch(params: IndexSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    name: params.name,
    index_type: params.index_type,
    attribute: params.attribute,
    category: params.category,
    status: params.status,
  });
  await getData();
}

async function onResetSearch() {
  searchForm.value = emptySearchForm();
  await resetSearchParams();
}

// ── 详情 ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

async function openDetail(row: PerfIndexItem) {
  if (row.id == null) return;
  const res = await PerfIndexAPI.getIndexDetail(Number(row.id));
  detailItem.value = res.data.data;
  detailVisible.value = true;
}

// ── 新增 / 修改申请 ──
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const createLoading = ref(false);
const { dialogVisible: dialog } = useCrudDialog();

const initialForm: PerfIndexForm = {
  id: undefined,
  name: undefined,
  index_type: undefined,
  attribute: undefined,
  category: undefined,
  dept_ids: [],
  source_dept_id: undefined,
  definition: undefined,
  target_ref: undefined,
  history: undefined,
  change_reason: undefined,
};
const formData = ref<PerfIndexForm>({ ...initialForm });

const formRules = reactive({
  name: [
    { required: true, message: t("module_perf.index.management.nameRequired"), trigger: "blur" },
  ],
  index_type: [
    { required: true, message: t("module_perf.index.management.typeRequired"), trigger: "change" },
  ],
  definition: [
    {
      required: true,
      message: t("module_perf.index.management.definitionPlaceholder"),
      trigger: "blur",
    },
  ],
  source_dept_id: [
    {
      required: true,
      message: labels.value.sourceDeptPlaceholder,
      trigger: "change",
    },
  ],
});

const {
  submitLoading,
  handleCloseDialog: handleClose,
  handleOpenDialog,
  handleSubmit,
} = useCrudForm<PerfIndexForm>({
  formData,
  initialFormData: initialForm,
  dialogVisible: dialog,
  dataFormRef: formRef,
  formRenderKey,
  detailApi: async (id) => PerfIndexAPI.getIndexDetail(id),
  createApi: (form) => PerfIndexAPI.createIndex(normalizeForm(form)),
  updateApi: (id, form) => PerfIndexAPI.updateIndex(id, normalizeForm(form)),
  titles: {
    create: t("module_perf.index.management.createTitle"),
    update: t("module_perf.index.management.editTitle"),
  },
  onCreateSuccess: async () => {
    ElMessage.success(t("module_perf.index.management.applied"));
    await refreshCreate();
  },
  onUpdateSuccess: async () => {
    ElMessage.success(t("module_perf.index.management.applied"));
    await refreshUpdate();
  },
});

function normalizeForm(form: PerfIndexForm): PerfIndexForm {
  return {
    ...form,
    name: form.name?.trim(),
    category: form.category?.trim(),
    dept_ids: form.dept_ids ?? [],
    change_reason: form.change_reason?.trim() || undefined,
  };
}

const formItems = computed<FormItem[]>(() => [
  {
    key: "name",
    label: t("module_perf.index.common.name"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.management.namePlaceholder"), maxlength: 500 },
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
      // 指标类型正式入库后锁定
      disabled: dialog.type === "update",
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
    key: "category",
    label: t("module_perf.index.common.category"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: categoryFormOptions.value,
      filterable: true,
      allowCreate: true,
      defaultFirstOption: true,
    },
  },
  {
    key: "dept_ids",
    label: t("module_perf.index.common.depts"),
    type: "select",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.deptsPlaceholder"),
      options: deptOptions.value,
      multiple: true,
      filterable: true,
      collapseTags: true,
      collapseTagsTooltip: true,
    },
  },
  {
    key: "source_dept_id",
    label: labels.value.sourceDept,
    type: "select",
    span: 24,
    props: {
      placeholder: labels.value.sourceDeptPlaceholder,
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
      placeholder: t("module_perf.index.management.definitionPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
  {
    key: "target_ref",
    label: t("module_perf.index.common.targetRef"),
    type: "textarea",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.targetPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
  {
    key: "history",
    label: t("module_perf.index.common.history"),
    type: "textarea",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.historyPlaceholder"),
      rows: 2,
      maxlength: 5000,
    },
  },
  {
    key: "change_reason",
    label: labels.value.changeReason,
    type: "textarea",
    span: 24,
    props: {
      placeholder: labels.value.changeReasonPlaceholder,
      rows: 2,
      maxlength: 1000,
    },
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

async function openEdit(row: PerfIndexItem) {
  if (row.id == null) return;
  await handleOpenDialog("update", Number(row.id));
}

async function handleDelete(row: PerfIndexItem) {
  if (row.id == null) return;
  try {
    await confirmAction(t("module_perf.index.management.deleteConfirm", { name: row.name }));
    const res = await PerfIndexAPI.deleteIndex([Number(row.id)]);
    const count = res.data.data?.count ?? 0;
    if (count > 0) ElMessage.success(t("module_perf.index.management.deleted"));
    else ElMessage.warning(t("module_perf.index.management.alreadyDisabled"));
    await refreshRemove();
  } catch {
    // 用户取消或请求失败（拦截器已提示）
  }
}
</script>
