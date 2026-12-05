<!-- 编制授权：左侧考核部门树 + 右侧已授权人列表，按模块授权与撤销 -->
<template>
  <div class="fa-full-height">
    <ElSplitter :style="'height: 100%'">
      <ElSplitterPanel size="280px" :min="220" :max="420">
        <div class="h-full pr-2">
          <ElCard class="tree-card fa-card-xs flex flex-col h-full mt-0" shadow="hover">
            <template #header>
              <b>{{ t("module_perf.dept.treeTitle") }}</b>
            </template>
            <ElScrollbar class="min-h-0 flex-1">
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
          <ElCard class="fa-table-card">
            <FaTableHeader
              v-model:columns="columnChecks"
              layout="refresh,size,fullscreen,columns,settings"
              :loading="loading"
              @refresh="handleRefresh"
            >
              <template #left>
                <FaTableHeaderLeft
                  :remove-ids="selectedIds"
                  :perm-create="['module_perf:editor_auth:add']"
                  :perm-delete="['module_perf:editor_auth:delete']"
                  :delete-loading="batchDeleting"
                  :create-loading="createLoading"
                  @add="handleAdd"
                  @delete="handleBatchDelete"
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
      width="560px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <FaForm
        :key="grantFormRenderKey"
        ref="dataFormRef"
        v-model="formData"
        :items="grantFormItems"
        :rules="rules"
        label-suffix=":"
        :label-width="100"
        label-position="right"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfEditorAuth",
  inheritAttrs: false,
});

import PerfEditorAuthAPI, {
  type EditorAuthItem,
  type EditorAuthPeriodOption,
  type EditorAuthQuery,
} from "@/api/module_perf/editor_auth";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
import type { EditorAuthModule } from "@/api/module_perf/types";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import {
  formatTree,
  renderTableOperationCell,
  resolveStatusColumns,
  type CascaderNode,
  type TableOperationAction,
} from "@utils";
import { ElMessage } from "element-plus";
import DeptTree from "../org/components/DeptTree.vue";

const { t } = useI18n();

const activeDeptId = ref<number>();
const deptTreeOptions = ref<CascaderNode[]>([]);
const userOptions = ref<Array<{ value: number; label: string }>>([]);
const periods = ref<EditorAuthPeriodOption[]>([]);
const createLoading = ref(false);
const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);

const moduleOptions = computed(() => [
  { label: t("module_perf.modules.contract"), value: "contract" as EditorAuthModule },
  { label: t("module_perf.modules.self_evaluation"), value: "self_evaluation" as EditorAuthModule },
  { label: t("module_perf.modules.data_collection"), value: "data_collection" as EditorAuthModule },
  {
    label: t("module_perf.modules.quarterly_tracking"),
    value: "quarterly_tracking" as EditorAuthModule,
  },
]);

const periodOptions = computed(() => [
  { label: t("module_perf.editorAuth.allPeriods"), value: 0 },
  ...periods.value.map((period) => ({ label: period.name, value: period.id })),
]);

function periodLabel(row: EditorAuthItem) {
  return row.period_id ? (row.period_name ?? "—") : t("module_perf.editorAuth.allPeriods");
}

const moduleLabelMap = computed(
  () => new Map(moduleOptions.value.map((item) => [item.value, item.label]))
);

function moduleLabel(module?: EditorAuthModule) {
  return module ? (moduleLabelMap.value.get(module) ?? module) : "—";
}

const { selectedRows, selectedIds, batchDeleting, onTableSelectionChange } =
  useTableSelection<EditorAuthItem>();

async function revokeRow(row: EditorAuthItem) {
  try {
    await confirmDelete(
      t("module_perf.editorAuth.confirmRevoke", {
        user: row.user_name ?? "",
        dept: row.dept_name ?? "",
        module: moduleLabel(row.module),
        period: periodLabel(row),
      })
    );
    await PerfEditorAuthAPI.deleteEditorAuth([Number(row.id)]);
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

function buildRowActions(row: EditorAuthItem): TableOperationAction[] {
  return [
    {
      key: "revoke",
      label: t("module_perf.editorAuth.revoke"),
      artType: "delete",
      perm: "module_perf:editor_auth:delete",
      run: () => void revokeRow(row),
    },
  ];
}

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: (params: EditorAuthQuery) =>
      PerfEditorAuthAPI.listEditorAuth({ ...params, dept_id: activeDeptId.value }),
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: resolveStatusColumns<EditorAuthItem>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: "序号" },
      {
        prop: "user_name",
        label: "姓名",
        minWidth: 120,
        formatter: (row: EditorAuthItem) => row.user_name ?? "—",
      },
      {
        prop: "dept_name",
        label: "部门",
        minWidth: 140,
        formatter: (row: EditorAuthItem) => row.dept_name ?? "—",
      },
      {
        prop: "module",
        label: "模块",
        width: 120,
        formatter: (row: EditorAuthItem) => moduleLabel(row.module),
      },
      {
        prop: "period_name",
        label: t("module_perf.editorAuth.period"),
        minWidth: 120,
        formatter: periodLabel,
      },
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
        prop: "granted_by_name",
        label: "授权人",
        minWidth: 110,
        formatter: (row: EditorAuthItem) => row.granted_by_name ?? "—",
      },
      { prop: "created_time", label: "授权时间", width: 168, showOverflowTooltip: true },
      {
        prop: "operation",
        label: "操作",
        width: 120,
        fixed: "right",
        align: "center",
        formatter: (row: EditorAuthItem) =>
          renderTableOperationCell(buildRowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
});

interface GrantForm {
  id?: number;
  dept_id?: number;
  user_id?: number;
  modules?: EditorAuthModule[];
  period_id?: number;
}

const initialFormData: GrantForm = {
  id: undefined,
  dept_id: undefined,
  user_id: undefined,
  modules: [],
  period_id: 0,
};

const formData = ref<GrantForm>({ ...initialFormData });
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const grantFormRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  dept_id: [{ required: true, message: "请选择授权部门", trigger: "change" }],
  user_id: [{ required: true, message: "请选择被授权人", trigger: "change" }],
  modules: [
    { type: "array", required: true, min: 1, message: "请至少选择一个模块", trigger: "change" },
  ],
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } = useCrudForm<GrantForm>(
  {
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey: grantFormRenderKey,
    createApi: async (form) => {
      await PerfEditorAuthAPI.createEditorAuth({
        dept_id: Number(form.dept_id),
        user_ids: [Number(form.user_id)],
        modules: form.modules ?? [],
        period_id: form.period_id || undefined,
      });
    },
    titles: { create: t("module_perf.editorAuth.grant") },
    onCreateSuccess: async () => {
      ElMessage.success(t("module_perf.editorAuth.grantSuccess"));
      await refreshCreate();
    },
  }
);

const grantFormItems = computed<FormItem[]>(() => [
  {
    key: "dept_id",
    label: "授权部门",
    type: "treeselect",
    span: 24,
    props: {
      data: deptTreeOptions.value,
      checkStrictly: true,
      filterable: true,
      placeholder: "请选择授权部门",
      props: { children: "children", label: "label" },
      renderAfterExpand: false,
    },
  },
  {
    key: "user_id",
    label: "被授权人",
    type: "select",
    span: 24,
    props: {
      options: userOptions.value,
      filterable: true,
      placeholder: "请选择被授权人",
    },
  },
  {
    key: "period_id",
    label: t("module_perf.editorAuth.period"),
    type: "select",
    span: 24,
    props: { options: periodOptions.value, filterable: true },
  },
  {
    key: "modules",
    label: "可编辑模块",
    type: "checkboxgroup",
    span: 24,
    props: { options: moduleOptions.value },
  },
]);

async function loadDeptTree() {
  const res = await PerfDeptAPI.treeDept();
  deptTreeOptions.value = formatTree(res.data.data ?? []);
}

async function loadUserOptions() {
  const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100 });
  userOptions.value = (res.data.data.items ?? [])
    .filter((user) => user.id != null)
    .map((user) => ({
      value: Number(user.id),
      label: user.name
        ? `${user.name}${user.username ? `（${user.username}）` : ""}`
        : (user.username ?? ""),
    }));
}

async function handleDeptClick() {
  await getData();
}

async function handleRefresh() {
  await refreshData();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    const res = await PerfEditorAuthAPI.listPeriods();
    periods.value = res.data.data ?? [];
    await handleOpenDialog("create", undefined, {
      dept_id: activeDeptId.value,
      modules: [],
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
      selectedRows.value.map(
        (row) => `${row.user_name ?? ""} / ${moduleLabel(row.module)} / ${periodLabel(row)}`
      )
    );
    batchDeleting.value = true;
    await PerfEditorAuthAPI.deleteEditorAuth(ids);
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  } finally {
    batchDeleting.value = false;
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
