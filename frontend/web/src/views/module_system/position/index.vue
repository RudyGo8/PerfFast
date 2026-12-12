<!-- 岗位管理：FA + useTable；操作列前 3 个为 FaButtonTable，其余收入「更多」下拉 -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="positionSearchItems"
      :rules="searchBarRules"
      :is-expand="false"
      :show-expand="true"
      :show-reset="true"
      :show-search="true"
      :disabled-search="false"
      :default-expanded="false"
      include-audit
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <FaTableHeaderLeft
            :remove-ids="selectedIds"
            :perm-create="['module_system:position:create']"
            :perm-export="['module_system:position:export']"
            :perm-delete="['module_system:position:delete']"
            :perm-patch="['module_system:position:patch']"
            :delete-loading="batchDeleting"
            :create-loading="createLoading"
            :more-loading="moreLoading"
            @add="handleAdd"
            @export="openExport"
            @delete="handleBatchDelete"
            @more="handleMoreClick"
          />
        </template>
      </FaTableHeader>

      <FaTable
        ref="faTableRef"
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        @selection-change="onTableSelectionChange"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="640px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <template v-if="dialogVisible.type === 'detail'">
        <FaDescriptions
          :column="4"
          :data="detailFormData"
          :items="positionDetailItems"
          max-height="70vh"
        />
      </template>
      <template v-else>
        <FaForm
          scrollbar
          max-height="70vh"
          :key="positionFormRenderKey"
          ref="dataFormRef"
          v-model="formData"
          :items="positionDialogFormItems"
          :rules="rules"
          label-suffix=":"
          :label-width="100"
          label-position="right"
          :span="24"
          :gutter="16"
          :show-reset="false"
          :show-submit="false"
          class="crud-dialog-art-form"
        >
        </FaForm>
      </template>
    </FaDialog>

    <FaExportDialog
      v-model="exportVisible"
      :content-config="positionExportContentConfig"
      :query-params="exportQueryParams"
      :page-data="data"
      :selection-data="selectedRows"
    />
  </div>
</template>

<script setup lang="ts">
import PositionAPI, {
  type PositionForm,
  type PositionPageQuery,
  type PositionTable,
} from "@/api/module_system/position";
import { useUserStore } from "@stores";
import type { IObject } from "@/components/modal/types";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import { ElMessage } from "element-plus";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import {
  renderTableOperationCell,
  resolveStatusColumns,
  stripPaginationParams,
  cleanEmptyArrayParams,
  toCrudCols,
  type TableOperationAction,
} from "@utils";

defineOptions({
  name: "Position",
  inheritAttrs: false,
});

const { t } = useI18n();
const userStore = useUserStore();

type PositionSearchForm = {
  name?: string;
  status?: number;
  created_id?: number;
  updated_id?: number;
  created_time?: string[];
  updated_time?: string[];
};

function normalizePositionQuery(params: Record<string, unknown>): PositionPageQuery {
  return cleanEmptyArrayParams({ ...params }) as unknown as PositionPageQuery;
}

function buildPositionReplaceParams(p: PositionSearchForm): Record<string, unknown> {
  return {
    name: p.name,
    status: p.status,
    created_id: p.created_id,
    updated_id: p.updated_id,
    created_time:
      Array.isArray(p.created_time) && p.created_time.length === 2 ? p.created_time : undefined,
    updated_time:
      Array.isArray(p.updated_time) && p.updated_time.length === 2 ? p.updated_time : undefined,
  };
}

function buildPositionRowActions(
  row: PositionTable,
  ctx: {
    onDetail: (id: number) => void;
    onEdit: (id: number) => void;
    onDelete: (id: number, name: string) => void;
  }
): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_system.position.actionDetail"),
      artType: "view",
      perm: "module_system:position:detail",
      run: () => ctx.onDetail(row.id!),
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      perm: "module_system:position:update",
      run: () => ctx.onEdit(row.id!),
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      perm: "module_system:position:delete",
      run: () => ctx.onDelete(row.id!, row.name ?? ""),
    },
  ];
  return all;
}

function formatPositionOperationCell(
  row: PositionTable,
  ctx: Parameters<typeof buildPositionRowActions>[1]
) {
  return renderTableOperationCell(buildPositionRowActions(row, ctx), {
    wrapperClass:
      "inline-flex flex-wrap items-center justify-end gap-1 position-table-actions align-middle",
  });
}

const searchForm = ref<PositionSearchForm>({
  name: undefined,
  status: undefined,
  created_id: undefined,
  updated_id: undefined,
  created_time: undefined,
  updated_time: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const STATUS_OPTIONS = [
  { label: t("module_system.position.enabled"), value: 0 },
  { label: t("module_system.position.disabled"), value: 1 },
] as const;

const positionSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_system.position.name"),
    key: "name",
    type: "input",
    placeholder: t("module_system.position.namePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_system.position.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_system.position.statusPlaceholder"),
      options: STATUS_OPTIONS,
      clearable: true,
    },
    span: 6,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<PositionTable>();

const createLoading = ref(false);
const moreLoading = ref(false);

const opCtx = {
  onDetail: (id: number) => void handleOpenDialog("detail", id),
  onEdit: (id: number) => void handleOpenDialog("update", id),
  onDelete: deletePositionRow,
};

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  searchParams,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: PositionAPI.listPosition,
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: resolveStatusColumns<PositionTable>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("table.column.index"), align: "right" },
      {
        prop: "name",
        label: t("module_system.position.name"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "status",
        label: t("module_system.position.status"),
        width: 88,
        status: {
          0: { type: "success", text: t("module_system.position.enabled") },
          1: { type: "danger", text: t("module_system.position.disabled") },
        },
      },
      {
        prop: "order",
        label: t("module_system.position.orderCol"),
        width: 100,
        align: "right",
        showOverflowTooltip: true,
      },
      {
        prop: "description",
        label: t("module_system.position.description"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "created_time",
        label: t("module_system.position.createdTime"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "updated_time",
        label: t("module_system.position.updatedTime"),
        width: 168,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "created_id",
        label: t("module_system.position.createdBy"),
        minWidth: 100,
        formatter: (row: PositionTable) => row.created_by?.name ?? "—",
      },
      {
        prop: "updated_id",
        label: t("module_system.position.updatedBy"),
        minWidth: 100,
        formatter: (row: PositionTable) => row.updated_by?.name ?? "—",
      },
      {
        prop: "operation",
        label: t("orgMapping.operation"),
        width: 200,
        fixed: "right",
        align: "center",
        formatter: (row: PositionTable) => formatPositionOperationCell(row, opCtx),
      },
    ]),
  },
});

const positionCrudCols = toCrudCols(columns);

const exportQueryParams = computed(() => {
  return normalizePositionQuery(stripPaginationParams(searchParams)) as unknown as Record<
    string,
    unknown
  >;
});

const positionExportContentConfig = computed(() => ({
  permPrefix: "module_system:position",
  cols: positionCrudCols.value,
  exportsBlobAction: async (params: IObject) => {
    const merged = normalizePositionQuery({
      ...(exportQueryParams.value as Record<string, unknown>),
      ...params,
    } as Record<string, unknown>);
    const res = await PositionAPI.exportPosition(merged as PositionPageQuery);
    return res.data as Blob;
  },
}));

const detailFormData = ref<PositionTable>({});

const positionDetailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] =
  [
    { label: t("module_system.position.name"), prop: "name" },
    { label: t("module_system.position.order"), prop: "order" },
    {
      label: t("module_system.position.status"),
      prop: "status",
      tag: {
        map: {
          0: { type: "success", text: t("module_system.position.enabled") },
          1: { type: "danger", text: t("module_system.position.disabled") },
        },
      },
    },
    { label: t("module_system.position.createdBy"), prop: "created_by.name" },
    { label: t("module_system.position.updatedBy"), prop: "updated_by.name" },
    { label: t("module_system.position.createdTime"), prop: "created_time" },
    { label: t("module_system.position.updatedTime"), prop: "updated_time" },
    { label: t("module_system.position.description"), prop: "description", span: 4 },
  ];

const formData = ref<PositionForm>({
  id: undefined,
  name: undefined,
  code: undefined,
  order: 1,
  status: 0,
  description: undefined,
});

const { dialogVisible } = useCrudDialog();

const rules = reactive({
  name: [{ required: true, message: t("module_system.position.namePlaceholder"), trigger: "blur" }],
  code: [{ required: true, message: t("module_system.position.codePlaceholder"), trigger: "blur" }],
  order: [
    { required: true, message: t("module_system.position.orderPlaceholder"), trigger: "blur" },
  ],
  status: [{ required: true, message: t("module_system.position.statusRule"), trigger: "blur" }],
});

const initialFormData: PositionForm = {
  id: undefined,
  name: undefined,
  code: undefined,
  order: 1,
  status: 0,
  description: undefined,
};

const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const positionFormRenderKey = ref(0);

// ─── CRUD 表单 ───
const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PositionForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey: positionFormRenderKey,
    detailApi: PositionAPI.detailPosition,
    createApi: PositionAPI.createPosition,
    updateApi: PositionAPI.updatePosition,
    titles: {
      create: t("module_system.position.titleCreate"),
      update: t("module_system.position.titleUpdate"),
      detail: t("module_system.position.titleDetail"),
    },
    detailFormData,
    onCreateSuccess: async () => {
      await refreshCreate();
    },
    onUpdateSuccess: async () => {
      await refreshUpdate();
    },
    onSubmitSuccess: async () => {
      await userStore.getUserInfo();
    },
  });

async function handleAdd() {
  createLoading.value = true;
  try {
    await handleOpenDialog("create");
  } finally {
    createLoading.value = false;
  }
}

const positionDialogFormItems = computed<FormItem[]>(() => [
  {
    label: t("module_system.position.name"),
    key: "name",
    type: "input",
    span: 24,
    props: { placeholder: t("module_system.position.namePlaceholder"), maxlength: 50 },
  },
  {
    label: t("module_system.position.code"),
    key: "code",
    type: "input",
    span: 24,
    props: { placeholder: t("module_system.position.codePlaceholder"), maxlength: 64 },
  },
  {
    label: t("module_system.position.order"),
    key: "order",
    type: "number",
    span: 24,
    props: { controlsPosition: "right", min: 1 },
  },
  {
    label: t("module_system.position.status"),
    key: "status",
    type: "radiogroup",
    span: 24,
    props: {
      options: [
        { label: t("module_system.position.enabled"), value: 0 },
        { label: t("module_system.position.disabled"), value: 1 },
      ],
    },
  },
  {
    label: t("module_system.position.description"),
    key: "description",
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 4,
      maxlength: 100,
      showWordLimit: true,
      placeholder: t("module_system.position.descriptionPlaceholder"),
    },
  },
]);
const { exportVisible, openExport } = useImportExport();

async function handleSearchBarSearch(params: PositionSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(buildPositionReplaceParams(params));
  await getData();
}

async function onResetSearch() {
  searchForm.value = {
    name: undefined,
    status: undefined,
    created_id: undefined,
    updated_id: undefined,
    created_time: undefined,
    updated_time: undefined,
  };
  await resetSearchParams();
}

async function deletePositionRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_system.position.msgConfirmDelete", { name }));
    await PositionAPI.deletePosition([id]);
    await userStore.getUserInfo();
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

async function handleBatchDelete() {
  const ids = selectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      selectedRows.value.map((r) => String(r.name ?? r.id))
    );
    batchDeleting.value = true;
    await PositionAPI.deletePosition(ids);
    await userStore.getUserInfo();
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  } finally {
    batchDeleting.value = false;
  }
}

async function handleMoreClick(value: "enable" | "disable") {
  const ids = selectedIds.value;
  if (!ids.length) {
    ElMessage.warning(t("module_system.position.msgSelectData"));
    return;
  }
  try {
    await confirmToggleStatus(value);
    moreLoading.value = true;
    const status = value === "enable" ? 0 : 1;
    await PositionAPI.batchPosition({ ids, status });
    await refreshData();
    await userStore.getUserInfo();
  } catch {
    // 用户取消
  } finally {
    moreLoading.value = false;
  }
}
</script>
