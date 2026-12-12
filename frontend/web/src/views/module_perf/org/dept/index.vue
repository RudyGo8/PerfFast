<!-- 考核组织：左侧考核部门树 + 右侧部门详情与子部门列表 -->
<template>
  <div class="fa-full-height" :class="{ 'ops-page': !embedded }">
    <ElTabs v-if="!embedded" v-model="activeTab">
      <ElTabPane :label="t('orgMapping.mappingTab')" name="mapping" />
      <ElTabPane :label="t('orgMapping.baseTab')" name="base" />
      <ElTabPane :label="t('orgMapping.grantsTab')" name="grants" />
    </ElTabs>
    <PersonnelMappingPanel
      v-if="!embedded && activeTab !== 'base'"
      :tab="activeTab === 'mapping' ? 'mapping' : 'grants'"
      :writable="canWriteMapping"
    />
    <ElSplitter v-show="embedded || activeTab === 'base'" class="min-h-0 flex-1">
      <ElSplitterPanel size="280px" :min="220" :max="420">
        <div class="h-full pr-2">
          <FaCard
            body-class="flex flex-col flex-1 min-h-0"
            class="tree-card flex flex-col h-full mt-0"
          >
            <template #header>
              <b>{{ t("module_perf.dept.treeTitle") }}</b>
            </template>
            <ElScrollbar class="dept-tree-scroll min-h-0 flex-1">
              <DeptTree
                v-model="activeDeptId"
                :data="deptTreeOptions"
                @node-click="handleDeptClick"
              />
            </ElScrollbar>
          </FaCard>
        </div>
      </ElSplitterPanel>

      <ElSplitterPanel :min="520">
        <div class="fa-full-height h-full overflow-auto pl-2">
          <ElAlert
            v-if="embedded"
            class="mb-3 shrink-0"
            type="info"
            :closable="false"
            :title="t('module_perf.dept.embeddedTip')"
          />
          <FaCard class="mt-0 shrink-0 mb-3">
            <template #header>
              <b>{{ t("module_perf.dept.detailTitle") }}</b>
            </template>
            <FaDescriptions
              v-if="activeDeptId"
              v-loading="detailLoading"
              :column="4"
              :data="detailData"
              :items="deptDetailItems"
              :scrollbar="false"
            />
            <ElEmpty v-else :image-size="60" :description="t('module_perf.dept.emptyDetail')" />
          </FaCard>

          <FaSearchBar
            v-show="showSearchBar"
            ref="searchBarRef"
            v-model="searchForm"
            :items="searchItems"
            :rules="searchBarRules"
            :is-expand="false"
            :show-expand="false"
            :show-reset="true"
            :show-search="true"
            :disabled-search="false"
            @search="handleSearchBarSearch"
            @reset="onResetSearch"
          />

          <FaCard class="fa-table-card">
            <FaTableHeader
              v-model:columns="columnChecks"
              v-model:showSearchBar="showSearchBar"
              :loading="loading"
              @refresh="handleRefresh"
            >
              <template #left>
                <FaTableHeaderLeft
                  :remove-ids="selectedIds"
                  :perm-create="['module_perf:dept:add']"
                  :perm-delete="['module_perf:dept:delete']"
                  :perm-patch="['module_perf:dept:edit']"
                  :delete-loading="batchDeleting"
                  :create-loading="createLoading"
                  :more-loading="moreLoading"
                  @add="handleAdd"
                  @delete="handleBatchDelete"
                  @more="handleMoreClick"
                />
              </template>
            </FaTableHeader>

            <FaTable
              ref="faTableRef"
              row-key="id"
              :loading="loading"
              :data="data"
              :columns="columns"
              :pagination="pagination"
              @selection-change="onTableSelectionChange"
              @pagination:size-change="handleSizeChange"
              @pagination:current-change="handleCurrentChange"
            />
          </FaCard>
        </div>
      </ElSplitterPanel>
    </ElSplitter>

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="720px"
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
          :items="deptDetailItems"
          max-height="70vh"
        />
      </template>
      <template v-else>
        <FaForm
          :key="deptFormRenderKey"
          ref="dataFormRef"
          v-model="formData"
          scrollbar
          max-height="70vh"
          :items="deptDialogFormItems"
          :rules="rules"
          label-suffix=":"
          :label-width="100"
          label-position="right"
          :span="12"
          :gutter="16"
          :show-reset="false"
          :show-submit="false"
          class="crud-dialog-art-form"
        />
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import "@/views/module_perf/operations.scss";
defineOptions({
  name: "ModulePerfOrg",
  inheritAttrs: false,
});

import PerfDeptAPI, {
  type PerfDeptForm,
  type PerfDeptItem,
  type PerfDeptQuery,
} from "@/api/module_perf/dept";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDescriptions, {
  type DescriptionsItem,
} from "@/components/display/fa-descriptions/index.vue";
import {
  formatTree,
  renderTableOperationCell,
  resolveStatusColumns,
  type CascaderNode,
  type TableOperationAction,
} from "@utils";
import { ElMessage } from "element-plus";
import DeptTree from "../components/DeptTree.vue";
import PersonnelMappingPanel from "../components/PersonnelMappingPanel.vue";
import { useAuth } from "@/hooks/core/useAuth";

defineProps<{ embedded?: boolean }>();
const { t } = useI18n();
const { hasAuth } = useAuth();
const canWriteMapping = computed(
  () => hasAuth("module_perf:dept:edit") && hasAuth("module_perf:user:assign")
);
const activeTab = ref("mapping");

const STATUS_OPTIONS = [
  { label: t("module_perf.index.common.enabled"), value: 0 },
  { label: t("module_perf.index.common.disabled"), value: 1 },
] as const;

type DeptSearchForm = {
  name?: string;
  dept_type?: string;
  status?: number;
};

const activeDeptId = ref<number>();
const detailLoading = ref(false);
const detailData = ref<PerfDeptItem>({});
const deptTreeOptions = ref<CascaderNode[]>([]);

const createLoading = ref(false);
const moreLoading = ref(false);
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);

const searchBarRules: Record<string, unknown> = {};
const searchForm = ref<DeptSearchForm>({
  name: undefined,
  dept_type: undefined,
  status: undefined,
});

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.dept.name"),
    key: "name",
    type: "input",
    placeholder: t("module_perf.dept.namePlaceholder"),
    clearable: true,
    span: 8,
  },
  {
    label: t("module_perf.contractSummary.col.deptType"),
    key: "dept_type",
    type: "input",
    placeholder: t("module_perf.dept.typePlaceholder"),
    clearable: true,
    span: 8,
  },
  {
    label: t("module_perf.index.common.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_perf.dept.statusPlaceholder"),
      options: STATUS_OPTIONS,
      clearable: true,
    },
    span: 8,
  },
]);

const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<PerfDeptItem>();

async function deleteDeptRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_perf.dept.deleteConfirm", { name }));
    await PerfDeptAPI.deleteDept([id]);
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
    await loadDeptTree();
  } catch {
    // 用户取消或后端拒绝
  }
}

const opCtx = {
  onDetail: (id: number) => void handleOpenDialog("detail", id),
  onEdit: (id: number) => void handleOpenDialog("update", id),
  onDelete: deleteDeptRow,
};

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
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
    apiFn: (params: PerfDeptQuery) =>
      PerfDeptAPI.listDept({
        ...params,
        parent_id: activeDeptId.value,
      }),
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: resolveStatusColumns<PerfDeptItem>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("module_perf.demand.seq") },
      {
        prop: "name",
        label: t("module_perf.dept.name"),
        minWidth: 140,
        showOverflowTooltip: true,
      },
      {
        prop: "code",
        label: t("module_perf.dept.code"),
        minWidth: 120,
        showOverflowTooltip: true,
      },
      {
        prop: "dept_type",
        label: t("module_perf.contractSummary.col.deptType"),
        minWidth: 110,
        formatter: (row: PerfDeptItem) => row.dept_type || "—",
      },
      {
        prop: "system_name",
        label: t("module_perf.dept.system"),
        minWidth: 110,
        formatter: (row: PerfDeptItem) => row.system_name || "—",
      },
      {
        prop: "head_name",
        label: t("module_perf.crossReview.head"),
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.head_name || "—",
      },
      {
        prop: "party_a_name",
        label: t("module_perf.myContract.partyA"),
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.party_a_name || "—",
      },
      {
        prop: "bp_name",
        label: "BP",
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.bp_name || "—",
      },
      { prop: "order", label: t("module_perf.strategy.manage.sortOrder"), width: 80 },
      {
        prop: "status",
        label: t("module_perf.index.common.status"),
        width: 88,
        status: {
          0: { type: "success", text: t("module_perf.index.common.enabled") },
          1: { type: "danger", text: t("module_perf.index.common.disabled") },
        },
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 200,
        fixed: "right",
        align: "center",
        formatter: (row: PerfDeptItem) =>
          renderTableOperationCell(buildRowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
});

function buildRowActions(row: PerfDeptItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.dataCenter.common.detail"),
      artType: "view",
      perm: "module_perf:dept:query",
      run: () => opCtx.onDetail(row.id!),
    },
    {
      key: "edit",
      label: t("module_perf.index.common.edit"),
      artType: "edit",
      perm: "module_perf:dept:edit",
      run: () => opCtx.onEdit(row.id!),
    },
    {
      key: "delete",
      label: t("module_perf.index.common.delete"),
      artType: "delete",
      perm: "module_perf:dept:delete",
      run: () => opCtx.onDelete(row.id!, row.name ?? ""),
    },
  ];
}

const deptDetailItems: DescriptionsItem[] = [
  { label: t("module_perf.dept.name"), prop: "name" },
  { label: t("module_perf.dept.code"), prop: "code" },
  { label: t("module_perf.feishu.parentDept"), prop: "parent_name" },
  { label: t("module_perf.contractSummary.col.deptType"), prop: "dept_type" },
  { label: t("module_perf.dept.system"), prop: "system_name" },
  { label: t("module_perf.crossReview.head"), prop: "head_name" },
  { label: t("module_perf.myContract.partyA"), prop: "party_a_name" },
  { label: "BP", prop: "bp_name" },
  { label: t("module_perf.strategy.manage.sortOrder"), prop: "order" },
  {
    label: t("module_perf.index.common.status"),
    prop: "status",
    tag: {
      map: {
        0: { type: "success", text: t("module_perf.index.common.enabled") },
        1: { type: "danger", text: t("module_perf.index.common.disabled") },
      },
    },
  },
  { label: t("module_perf.dept.description"), prop: "description", span: 4 },
];

const initialFormData: PerfDeptForm = {
  id: undefined,
  name: undefined,
  code: undefined,
  parent_id: undefined,
  order: 1,
  status: 0,
  description: undefined,
  dept_type: undefined,
  system_name: undefined,
};

const formData = ref<PerfDeptForm>({ ...initialFormData });
const detailFormData = ref<PerfDeptItem>({});
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const deptFormRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  name: [{ required: true, message: t("module_perf.dept.namePlaceholder"), trigger: "blur" }],
  code: [{ required: true, message: t("module_perf.dept.codePlaceholder"), trigger: "blur" }],
  order: [
    { required: true, message: t("module_perf.strategy.manage.sortPlaceholder"), trigger: "blur" },
  ],
  status: [{ required: true, message: t("module_perf.dept.statusPlaceholder"), trigger: "change" }],
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PerfDeptForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey: deptFormRenderKey,
    detailApi: PerfDeptAPI.detailDept,
    createApi: (form) => PerfDeptAPI.createDept(form),
    updateApi: (id, form) => PerfDeptAPI.updateDept(id, form),
    titles: {
      create: t("module_perf.dept.create"),
      update: t("module_perf.dept.update"),
      detail: t("module_perf.dept.detail"),
    },
    detailFormData,
    onCreateSuccess: async () => {
      await loadDeptTree();
      await refreshCreate();
    },
    onUpdateSuccess: async () => {
      await loadDeptTree();
      await refreshUpdate();
      const selectedId = activeDeptId.value;
      if (selectedId != null && selectedId === formData.value.id) {
        await loadDeptDetail(selectedId);
      }
    },
  });

const deptDialogFormItems = computed<FormItem[]>(() => [
  {
    key: "name",
    label: t("module_perf.dept.name"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.dept.namePlaceholder"), maxlength: 64 },
  },
  {
    key: "code",
    label: t("module_perf.dept.code"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.dept.codePlaceholder"), maxlength: 64 },
  },
  {
    key: "parent_id",
    label: t("module_perf.feishu.parentDept"),
    type: "treeselect",
    span: 12,
    props: {
      data: deptTreeOptions.value,
      checkStrictly: true,
      filterable: true,
      clearable: true,
      placeholder: t("module_perf.dept.parentPlaceholder"),
      props: { label: "label", children: "children" },
      renderAfterExpand: false,
    },
  },
  {
    key: "order",
    label: t("module_perf.strategy.manage.sortOrder"),
    type: "number",
    span: 12,
    props: { min: 0 },
  },
  {
    key: "dept_type",
    label: t("module_perf.contractSummary.col.deptType"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.dept.typePlaceholder"), maxlength: 50 },
  },
  {
    key: "system_name",
    label: t("module_perf.dept.system"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.dept.systemPlaceholder"), maxlength: 50 },
  },
  {
    key: "status",
    label: t("module_perf.index.common.status"),
    type: "radiogroup",
    span: 12,
    props: { options: STATUS_OPTIONS },
  },
  {
    key: "description",
    label: t("module_perf.dept.description"),
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 3,
      maxlength: 200,
      showWordLimit: true,
      placeholder: t("module_perf.dept.descriptionPlaceholder"),
    },
  },
]);

async function loadDeptTree() {
  const res = await PerfDeptAPI.treeDept();
  deptTreeOptions.value = formatTree(res.data.data ?? []);
}

async function loadDeptDetail(id: number) {
  detailLoading.value = true;
  try {
    const res = await PerfDeptAPI.detailDept(id);
    detailData.value = res.data.data ?? {};
  } finally {
    detailLoading.value = false;
  }
}

async function handleDeptClick(id: number) {
  await loadDeptDetail(id);
  await getData();
}

async function handleSearchBarSearch(params: DeptSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({ ...params });
  await getData();
}

async function onResetSearch() {
  searchForm.value = { name: undefined, dept_type: undefined, status: undefined };
  await resetSearchParams();
}

async function handleRefresh() {
  await loadDeptTree();
  if (activeDeptId.value) await loadDeptDetail(activeDeptId.value);
  await refreshData();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    await handleOpenDialog("create", undefined, {
      parent_id: activeDeptId.value,
      status: 0,
      order: 1,
    });
  } finally {
    createLoading.value = false;
  }
}

async function handleBatchDelete() {
  const ids = selectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      selectedRows.value.map((r) => r.name ?? String(r.id))
    );
    batchDeleting.value = true;
    await PerfDeptAPI.deleteDept(ids);
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
    await loadDeptTree();
  } catch {
    // 用户取消或后端拒绝
  } finally {
    batchDeleting.value = false;
  }
}

async function handleMoreClick(value: "enable" | "disable") {
  const ids = selectedIds.value;
  if (!ids.length) {
    ElMessage.warning(t("module_perf.dept.selectDeptFirst"));
    return;
  }
  try {
    await confirmToggleStatus(value);
    moreLoading.value = true;
    await PerfDeptAPI.batchDept({ ids, status: value === "enable" ? 0 : 1 });
    await refreshData();
    if (activeDeptId.value) await loadDeptDetail(activeDeptId.value);
  } catch {
    // 用户取消
  } finally {
    moreLoading.value = false;
  }
}

onMounted(async () => {
  await loadDeptTree();
});
</script>
