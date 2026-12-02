<!-- 组织架构：左侧考核部门树 + 右侧部门详情与子部门列表 -->
<template>
  <div class="fa-full-height">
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
    <ElSplitter v-show="embedded || activeTab === 'base'" :style="'height: 100%'">
      <ElSplitterPanel size="280px" :min="220" :max="420">
        <div class="h-full pr-2">
          <ElCard class="tree-card fa-card-xs flex flex-col h-full mt-0" shadow="hover">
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
          </ElCard>
        </div>
      </ElSplitterPanel>

      <ElSplitterPanel :min="520">
        <div class="flex flex-col h-full min-w-0 min-h-0 pl-2">
          <ElCard class="fa-card-xs mt-0 shrink-0 mb-3" shadow="hover">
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
          </ElCard>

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

          <ElCard class="fa-table-card">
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
          </ElCard>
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
defineOptions({
  name: "ModulePerfOrg",
  inheritAttrs: false,
});

import PerfDeptAPI, {
  type PerfDeptForm,
  type PerfDeptItem,
  type PerfDeptQuery,
} from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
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
  { label: "启用", value: 0 },
  { label: "停用", value: 1 },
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
const userOptions = ref<Array<{ value: number; label: string }>>([]);
const userNameMap = ref(new Map<number, string>());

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
    label: "部门名称",
    key: "name",
    type: "input",
    placeholder: "请输入部门名称",
    clearable: true,
    span: 8,
  },
  {
    label: "部门类型",
    key: "dept_type",
    type: "input",
    placeholder: "请输入部门类型",
    clearable: true,
    span: 8,
  },
  {
    label: "状态",
    key: "status",
    type: "select",
    props: { placeholder: "请选择状态", options: STATUS_OPTIONS, clearable: true },
    span: 8,
  },
]);

const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<PerfDeptItem>();

async function deleteDeptRow(id: number, name: string) {
  try {
    await confirmDelete(`确定删除部门「${name}」吗？存在子部门或关联用户时不允许删除。`);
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
      { type: "globalIndex", width: 56, label: "序号" },
      { prop: "name", label: "部门名称", minWidth: 140, showOverflowTooltip: true },
      { prop: "code", label: "部门编码", minWidth: 120, showOverflowTooltip: true },
      {
        prop: "dept_type",
        label: "部门类型",
        minWidth: 110,
        formatter: (row: PerfDeptItem) => row.dept_type || "—",
      },
      {
        prop: "system_name",
        label: "所属体系",
        minWidth: 110,
        formatter: (row: PerfDeptItem) => row.system_name || "—",
      },
      {
        prop: "head_name",
        label: "负责人",
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.head_name || "—",
      },
      {
        prop: "party_a_name",
        label: "甲方",
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.party_a_name || "—",
      },
      {
        prop: "bp_name",
        label: "BP",
        minWidth: 100,
        formatter: (row: PerfDeptItem) => row.bp_name || "—",
      },
      { prop: "order", label: "排序", width: 80 },
      {
        prop: "status",
        label: "状态",
        width: 88,
        status: {
          0: { type: "success", text: "启用" },
          1: { type: "danger", text: "停用" },
        },
      },
      {
        prop: "operation",
        label: "操作",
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
      label: "详情",
      artType: "view",
      perm: "module_perf:dept:query",
      run: () => opCtx.onDetail(row.id!),
    },
    {
      key: "edit",
      label: "编辑",
      artType: "edit",
      perm: "module_perf:dept:edit",
      run: () => opCtx.onEdit(row.id!),
    },
    {
      key: "delete",
      label: "删除",
      artType: "delete",
      perm: "module_perf:dept:delete",
      run: () => opCtx.onDelete(row.id!, row.name ?? ""),
    },
  ];
}

const deptDetailItems: DescriptionsItem[] = [
  { label: "部门名称", prop: "name" },
  { label: "部门编码", prop: "code" },
  { label: "上级部门", prop: "parent_name" },
  { label: "部门类型", prop: "dept_type" },
  { label: "所属体系", prop: "system_name" },
  { label: "负责人", prop: "head_name" },
  { label: "甲方", prop: "party_a_name" },
  { label: "BP", prop: "bp_name" },
  { label: "排序", prop: "order" },
  {
    label: "状态",
    prop: "status",
    tag: { map: { 0: { type: "success", text: "启用" }, 1: { type: "danger", text: "停用" } } },
  },
  { label: "描述", prop: "description", span: 4 },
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
  head_id: undefined,
  head_name: undefined,
  party_a_id: undefined,
  party_a_name: undefined,
  bp_id: undefined,
  bp_name: undefined,
};

const formData = ref<PerfDeptForm>({ ...initialFormData });
const detailFormData = ref<PerfDeptItem>({});
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const deptFormRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  name: [{ required: true, message: "请输入部门名称", trigger: "blur" }],
  code: [{ required: true, message: "请输入部门编码", trigger: "blur" }],
  order: [{ required: true, message: "请输入排序", trigger: "blur" }],
  status: [{ required: true, message: "请选择状态", trigger: "change" }],
});

/** 负责人/甲方/BP 只有 id 变更，提交前用选项回填姓名快照（选项未加载时保留原快照） */
function withUserSnapshots(form: PerfDeptForm): PerfDeptForm {
  const nameOf = (id?: number | null, current?: string) =>
    id == null ? "" : (userNameMap.value.get(id) ?? current ?? "");
  return {
    ...form,
    head_name: nameOf(form.head_id, form.head_name),
    party_a_name: nameOf(form.party_a_id, form.party_a_name),
    bp_name: nameOf(form.bp_id, form.bp_name),
  };
}

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PerfDeptForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey: deptFormRenderKey,
    detailApi: PerfDeptAPI.detailDept,
    createApi: (form) => PerfDeptAPI.createDept(withUserSnapshots(form)),
    updateApi: (id, form) => PerfDeptAPI.updateDept(id, withUserSnapshots(form)),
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
    label: "部门名称",
    type: "input",
    span: 12,
    props: { placeholder: "请输入部门名称", maxlength: 64 },
  },
  {
    key: "code",
    label: "部门编码",
    type: "input",
    span: 12,
    props: { placeholder: "请输入部门编码", maxlength: 64 },
  },
  {
    key: "parent_id",
    label: "上级部门",
    type: "treeselect",
    span: 12,
    props: {
      data: deptTreeOptions.value,
      checkStrictly: true,
      filterable: true,
      clearable: true,
      placeholder: "请选择上级部门",
      props: { label: "label", children: "children" },
      renderAfterExpand: false,
    },
  },
  { key: "order", label: "排序", type: "number", span: 12, props: { min: 0 } },
  {
    key: "dept_type",
    label: "部门类型",
    type: "input",
    span: 12,
    props: { placeholder: "请输入部门类型", maxlength: 50 },
  },
  {
    key: "system_name",
    label: "所属体系",
    type: "input",
    span: 12,
    props: { placeholder: "请输入所属体系", maxlength: 50 },
  },
  {
    key: "head_id",
    label: "负责人",
    type: "select",
    span: 12,
    props: {
      options: userOptions.value,
      filterable: true,
      clearable: true,
      placeholder: "请选择负责人",
    },
  },
  {
    key: "party_a_id",
    label: "甲方",
    type: "select",
    span: 12,
    props: {
      options: userOptions.value,
      filterable: true,
      clearable: true,
      placeholder: "请选择甲方",
    },
  },
  {
    key: "bp_id",
    label: "BP",
    type: "select",
    span: 12,
    props: {
      options: userOptions.value,
      filterable: true,
      clearable: true,
      placeholder: "请选择 BP",
    },
  },
  {
    key: "status",
    label: "状态",
    type: "radiogroup",
    span: 12,
    props: { options: STATUS_OPTIONS },
  },
  {
    key: "description",
    label: "描述",
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 3,
      maxlength: 200,
      showWordLimit: true,
      placeholder: "请输入描述",
    },
  },
]);

async function loadDeptTree() {
  const res = await PerfDeptAPI.treeDept();
  deptTreeOptions.value = formatTree(res.data.data ?? []);
}

async function loadUserOptions() {
  const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100 });
  const items = (res.data.data.items ?? []).filter((u) => u.id != null);
  userOptions.value = items.map((u) => ({
    value: Number(u.id),
    label: u.name ? `${u.name}${u.username ? `（${u.username}）` : ""}` : (u.username ?? ""),
  }));
  userNameMap.value = new Map(items.map((u) => [Number(u.id), u.name ?? u.username ?? ""]));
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
    ElMessage.warning("请先选择要操作的部门");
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
  await Promise.all([loadDeptTree(), loadUserOptions()]);
});
</script>

<style lang="scss" scoped>
/* 左侧部门树内容区：card body 纵向 flex + 滚动条占满剩余高度 */
.tree-card :deep(.el-card__body) {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-height: 0;
  padding: 0;
}
</style>
