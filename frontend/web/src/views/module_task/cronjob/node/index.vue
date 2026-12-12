<!-- 定时任务节点：Art + useTable -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="nodeSearchItems"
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
            :perm-create="['module_task:cronjob:node:create']"
            :perm-delete="['module_task:cronjob:node:delete']"
            :perm-patch="['module_task:cronjob:node:update']"
            :delete-loading="batchDeleting"
            :more-loading="moreLoading"
            :create-loading="createLoading"
            @add="handleAdd"
            @delete="handleBatchDelete"
            @more="handleBatchMoreStatus"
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

    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="1000px"
      @close="handleCloseDialog"
      @opened="handleDialogOpened"
    >
      <ElSplitter direction="horizontal" :style="'height: 500px'">
        <ElSplitterPanel size="300px" :min="200" :max="400">
          <ElScrollbar :style="'height: 100%'">
            <FaForm
              :key="nodeFormRenderKey"
              ref="dataFormRef"
              v-model="formData"
              :items="nodeDialogFormItems"
              :rules="rules"
              label-suffix=":"
              label-width="85px"
              :span="24"
              :gutter="16"
              :show-reset="false"
              :show-submit="false"
              class="crud-dialog-art-form node-splitter-art-form"
            >
              <template #jobstore>
                <ElSelect
                  v-model="formData.jobstore"
                  :placeholder="t('module_task.cronjob.node.selectJobstore')"
                >
                  <ElOption
                    v-for="item in jobStoreOptions"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </ElSelect>
              </template>
              <template #executor>
                <ElSelect
                  v-model="formData.executor"
                  :placeholder="t('module_task.cronjob.node.selectExecutor')"
                >
                  <ElOption
                    v-for="item in jobExecutorOptions"
                    :key="item.value"
                    :label="item.label"
                    :value="item.value"
                  />
                </ElSelect>
              </template>
              <template #args>
                <div class="flex flex-col gap-2">
                  <div
                    v-for="(_item, index) in argsList"
                    :key="index"
                    class="flex gap-2 items-center [&_.el-input]:flex-1"
                  >
                    <ElInput
                      v-model="argsList[index]"
                      :placeholder="t('module_task.cronjob.node.argValue')"
                    />
                    <ElButton
                      type="danger"
                      :icon="Delete"
                      circle
                      @click="argsList.splice(index, 1)"
                    />
                  </div>
                  <ElButton type="primary" :icon="Plus" @click="argsList.push('')">
                    {{ t("module_task.cronjob.node.addArg") }}
                  </ElButton>
                </div>
              </template>
              <template #kwargs>
                <div class="flex flex-col gap-2">
                  <div
                    v-for="(item, index) in kwargsList"
                    :key="item.key || index"
                    class="flex gap-2 items-center [&_.el-input]:flex-1"
                  >
                    <ElInput v-model="item.key" :placeholder="t('module_task.cronjob.node.key')" />
                    <ElInput
                      v-model="item.value"
                      :placeholder="t('module_task.cronjob.node.value')"
                    />
                    <ElButton
                      type="danger"
                      :icon="Delete"
                      circle
                      @click="kwargsList.splice(index, 1)"
                    />
                  </div>
                  <ElButton
                    type="primary"
                    :icon="Plus"
                    @click="kwargsList.push({ key: '', value: '' })"
                  >
                    {{ t("module_task.cronjob.node.addKwarg") }}
                  </ElButton>
                </div>
              </template>
              <template #coalesce>
                <ElRadioGroup v-model="formData.coalesce">
                  <ElRadio :value="true">{{ t("module_task.cronjob.common.yes") }}</ElRadio>
                  <ElRadio :value="false">{{ t("module_task.cronjob.common.no") }}</ElRadio>
                </ElRadioGroup>
              </template>
              <template #max_instances>
                <ElInputNumber
                  v-model="formData.max_instances"
                  controls-position="right"
                  :min="1"
                  :max="10"
                />
              </template>
              <template #trigger_args>
                <template v-if="formData.trigger === 'cron'">
                  <ElInput
                    v-model="formData.trigger_args"
                    :placeholder="t('module_task.cronjob.node.cronPlaceholder')"
                    readonly
                    @click="openCron = true"
                  />
                  <FaDialog
                    v-model="openCron"
                    :title="t('module_task.cronjob.node.cronTitle')"
                    width="min(700px, calc(100vw - 48px))"
                    append-to-body
                  >
                    <FaCron v-model="cronTempValue" />
                    <template #footer>
                      <ElButton @click="openCron = false">{{ t("common.cancel") }}</ElButton>
                      <ElButton type="primary" @click="confirmCron">{{
                        t("common.confirm")
                      }}</ElButton>
                    </template>
                  </FaDialog>
                </template>
                <template v-else-if="formData.trigger === 'interval'">
                  <ElPopover
                    :visible="openInterval"
                    width="600px"
                    trigger="click"
                    :persistent="false"
                    placement="auto-end"
                  >
                    <template #reference>
                      <ElInput
                        v-model="formData.trigger_args"
                        :placeholder="t('module_task.cronjob.node.clickToSetInterval')"
                        @click="openInterval = true"
                      />
                    </template>
                    <FaIntervalTab
                      :cron-value="formData.trigger_args"
                      @confirm="handleIntervalConfirm"
                      @cancel="openInterval = false"
                    />
                  </ElPopover>
                </template>
                <template v-else-if="formData.trigger === 'date'">
                  <ElDatePicker
                    v-model="formData.trigger_args"
                    type="datetime"
                    format="YYYY-MM-DD HH:mm:ss"
                    value-format="YYYY-MM-DD HH:mm:ss"
                    :placeholder="t('module_task.cronjob.node.selectExecTime')"
                    :style="'width: 100%'"
                  />
                </template>
              </template>
            </FaForm>
          </ElScrollbar>
        </ElSplitterPanel>

        <ElSplitterPanel>
          <div class="flex flex-col h-full pl-4">
            <div class="flex items-center justify-between py-2.5">
              <span class="text-sm font-semibold">{{ t("module_task.cronjob.node.handler") }}</span>
              <span class="text-xs">{{ t("module_task.cronjob.node.handlerHint") }}</span>
            </div>
            <Codemirror
              ref="codeEditorRef"
              v-model:value="formData.func"
              :options="codeEditorOptions"
              border
              height="calc(100% - 40px)"
              width="100%"
            />
          </div>
        </ElSplitterPanel>
      </ElSplitter>

      <template #footer>
        <div class="dialog-footer">
          <ElButton @click="handleCloseDialog">{{ t("common.cancel") }}</ElButton>
          <ElButton type="primary" :loading="submitLoading" @click="handleSubmit">{{
            t("common.confirm")
          }}</ElButton>
        </div>
      </template>
    </FaDialog>
  </div>
</template>

<script lang="ts" setup>
defineOptions({
  name: "Node",
  inheritAttrs: false,
});

import NodeAPI, { type NodeTable, type NodeForm } from "@/api/module_task/cronjob/node";
import { confirmToggleStatus } from "@/hooks/core/useConfirm";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { renderTableOperationCell, resolveStatusColumns, type TableOperationAction } from "@utils";
import { Delete, Plus } from "@element-plus/icons-vue";
import FaCron from "@/components/others/fa-cron/index.vue";
import Codemirror, { CmComponentRef } from "codemirror-editor-vue3";
import type { EditorConfiguration } from "codemirror";
import "codemirror/mode/python/python.js";
import "codemirror/theme/dracula.css";

const { t } = useI18n();

/** 可选对象字面量 */
type OptionItem = { label: string; value: string };

/** 存储器选项（对应 ap_scheduler jobstores 配置，不再依赖字典） */
const jobStoreOptions: OptionItem[] = [
  { label: t("module_task.cronjob.node.store.default"), value: "default" },
  { label: t("module_task.cronjob.node.store.sqlalchemy"), value: "sqlalchemy" },
  { label: t("module_task.cronjob.node.store.memory"), value: "memory" },
];

/** 执行器选项（对应 ap_scheduler executors 配置：default=AsyncIOExecutor / threadpool / processpool） */
const jobExecutorOptions: OptionItem[] = [
  { label: t("module_task.cronjob.node.exec.async"), value: "default" },
  { label: t("module_task.cronjob.node.exec.threadpool"), value: "threadpool" },
  { label: t("module_task.cronjob.node.exec.processpool"), value: "processpool" },
];

type NodeSearchForm = {
  name?: string;
  code?: string;
  created_id?: number;
  updated_id?: number;
  created_time?: string[];
  updated_time?: string[];
};

function buildNodeReplaceParams(u: NodeSearchForm): Record<string, unknown> {
  return {
    name: u.name,
    code: u.code,
    created_id: u.created_id,
    updated_id: u.updated_id,
    created_time:
      Array.isArray(u.created_time) && u.created_time.length === 2 ? u.created_time : undefined,
    updated_time:
      Array.isArray(u.updated_time) && u.updated_time.length === 2 ? u.updated_time : undefined,
  };
}

const searchForm = ref<NodeSearchForm>({
  name: undefined,
  code: undefined,
  created_id: undefined,
  updated_id: undefined,
  created_time: undefined,
  updated_time: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const nodeTriggerLabelMap: Record<string, string> = {
  cron: "Cron",
  interval: t("module_task.cronjob.node.triggerInterval"),
  date: t("module_task.cronjob.node.triggerOnce"),
};

function formatNodeTriggerCell(row: NodeTable): string {
  const trigger = row.trigger;
  if (!trigger) return t("module_task.cronjob.node.noSchedule");
  const label = nodeTriggerLabelMap[trigger] ?? trigger;
  return row.trigger_args ? `${label} ${row.trigger_args}` : label;
}

const nodeSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_task.cronjob.node.name"),
    key: "name",
    type: "input",
    placeholder: t("module_task.cronjob.node.namePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_task.cronjob.node.code"),
    key: "code",
    type: "input",
    placeholder: t("module_task.cronjob.node.codePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_task.cronjob.col.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_task.cronjob.common.selectStatus"),
      options: [
        { label: t("module_task.cronjob.common.enabled"), value: 0 },
        { label: t("module_task.cronjob.common.disabled"), value: 1 },
      ],
      clearable: true,
    },
    span: 6,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);
const selectedRows = ref<NodeTable[]>([]);
const selectedIds = computed(() =>
  selectedRows.value.map((r) => r.id).filter((id): id is number => typeof id === "number")
);
const batchDeleting = ref(false);
const moreLoading = ref(false);

function onTableSelectionChange(rows: NodeTable[]) {
  selectedRows.value = rows;
}

async function deleteNodeRow(id: number | undefined, name: string | number) {
  if (id == null) return;
  try {
    await confirmDelete(t("module_task.cronjob.node.deleteConfirm", { name }));
    await NodeAPI.deleteNode([id]);
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

function buildNodeRowActions(row: NodeTable): TableOperationAction[] {
  const disabled = row.status === 1;
  const all: TableOperationAction[] = [
    {
      key: "execute",
      label: t("module_task.cronjob.node.executeNow"),
      artType: "more",
      icon: "ri:play-circle-line",
      iconColor: "var(--el-color-primary)",
      perm: "module_task:cronjob:node:execute",
      run: () => {
        if (row.id != null) void handleExecuteOnce(row.id);
      },
    },
    {
      key: disabled ? "enable" : "disable",
      label: disabled
        ? t("module_task.cronjob.common.enabled")
        : t("module_task.cronjob.common.disabled"),
      artType: "more",
      icon: disabled ? "ri:play-line" : "ri:pause-circle-line",
      iconColor: disabled ? "var(--el-color-success)" : "var(--el-color-warning)",
      perm: "module_task:cronjob:node:update",
      run: () => {
        if (row.id != null) void handleToggleRowStatus(row);
      },
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      icon: "ri:edit-2-line",
      perm: "module_task:cronjob:node:update",
      run: () => {
        if (row.id != null) void handleOpenDialog("update", row.id);
      },
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      icon: "ri:delete-bin-4-line",
      perm: "module_task:cronjob:node:delete",
      run: () => {
        void deleteNodeRow(row.id, String(row?.name ?? row?.id ?? ""));
      },
    },
  ];
  return all;
}

/** 立即执行一次（走后端临时 job，不影响已保存的执行计划） */
async function handleExecuteOnce(id: number) {
  try {
    await NodeAPI.executeNode(id);
    await refreshData();
  } catch (error: unknown) {
    if (import.meta.env.DEV) console.error(error);
  }
}

/** 单行启停联动（后端会同步注册/卸载调度） */
async function handleToggleRowStatus(row: NodeTable) {
  if (row.id == null) return;
  const enable = row.status === 1;
  try {
    await confirmToggleStatus(enable ? "enable" : "disable");
    await NodeAPI.batchNode({ ids: [row.id], status: enable ? 0 : 1 });
    await refreshData();
  } catch {
    // 用户取消
  }
}

/** 批量启停联动 */
async function handleBatchMoreStatus(type: "enable" | "disable") {
  const ids = selectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmToggleStatus(type);
    moreLoading.value = true;
    await NodeAPI.batchNode({ ids, status: type === "enable" ? 0 : 1 });
    selectedRows.value = [];
    faTableRef.value?.elTableRef?.clearSelection();
    await refreshData();
  } catch {
    // 用户取消
  } finally {
    moreLoading.value = false;
  }
}

function formatNodeOperationCell(row: NodeTable) {
  return renderTableOperationCell(buildNodeRowActions(row), {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1 cronjob-node-table-actions",
  });
}

async function handleBatchDelete() {
  const ids = selectedIds.value;
  if (ids.length === 0) return;
  try {
    await confirmBatchDelete(
      ids.length,
      selectedRows.value.map((r) => String(r?.name ?? r?.id ?? ""))
    );
    batchDeleting.value = true;
    await NodeAPI.deleteNode(ids);
    selectedRows.value = [];
    await refreshRemove();
  } catch {
    // 用户取消
  } finally {
    batchDeleting.value = false;
  }
}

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
    apiFn: NodeAPI.listNode,
    apiParams: {
      page_no: 1,
      page_size: 10,
    },
    columnsFactory: resolveStatusColumns<NodeTable>(() => [
      { type: "selection", width: 48, fixed: "left" },
      { type: "globalIndex", width: 56, label: t("table.column.index") },
      {
        prop: "name",
        label: t("module_task.cronjob.node.name"),
        minWidth: 140,
        showOverflowTooltip: true,
      },
      {
        prop: "code",
        label: t("module_task.cronjob.node.code"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      {
        prop: "trigger",
        label: t("module_task.cronjob.node.schedule"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: formatNodeTriggerCell,
      },
      {
        prop: "status",
        label: t("module_task.cronjob.col.status"),
        width: 86,
        align: "center",
        status: {
          0: { type: "success", text: t("module_task.cronjob.common.enabled") },
          1: { type: "danger", text: t("module_task.cronjob.common.disabled") },
        },
      },
      {
        prop: "next_run_time",
        label: t("module_task.cronjob.node.nextRun"),
        minWidth: 165,
        showOverflowTooltip: true,
      },
      {
        prop: "created_time",
        label: t("module_task.cronjob.col.createdAt"),
        minWidth: 165,
        sortable: true,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_task.cronjob.col.actions"),
        width: 250,
        fixed: "right",
        align: "center",
        formatter: (row: NodeTable) => formatNodeOperationCell(row),
      },
    ]),
  },
});

async function handleSearchBarSearch(params: NodeSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams(buildNodeReplaceParams(params));
  await getData();
}

async function onResetSearch() {
  searchForm.value = {
    name: undefined,
    code: undefined,
    created_id: undefined,
    updated_id: undefined,
    created_time: undefined,
    updated_time: undefined,
  };
  await resetSearchParams();
}

const codeEditorOptions: EditorConfiguration = {
  mode: "python",
  lineNumbers: true,
  smartIndent: true,
  indentUnit: 4,
  tabSize: 4,
  theme: "dracula",
  lineWrapping: true,
  autofocus: false,
};

const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const nodeFormRenderKey = ref(0);
const submitLoading = ref(false);
const createLoading = ref(false);
const openCron = ref(false);
const cronTempValue = ref("");
const confirmCron = () => {
  if (cronTempValue.value) formData.value.trigger_args = cronTempValue.value;
  openCron.value = false;
};
const openInterval = ref(false);
const codeEditorRef = ref<CmComponentRef>();

const defaultCodeBlock = `def handler(*args, **kwargs):
    """
    Demo: 调用工程中的方法处理数据

    演示如何:
    1. 从工程中导入方法
    2. 调用处理器处理数据
    3. 返回处理结果
    """

    # 从工程中导入方法
    from app.plugin.module_task.cronjob.node.handlers.demo_handler import (
        demo_handler,
        process_data
    )

    print("=" * 50)
    print("Demo 任务开始执行")
    print("=" * 50)

    # 1. 调用 demo_handler
    print("1. 调用 demo_handler:")
    result1 = demo_handler("参数1", "参数2", key="value")
    print(f"   返回: {result1}")

    # 2. 调用 process_data 计算平均值
    print("2. 数据处理 - 计算平均值:")
    numbers = [10, 20, 30, 40, 50]
    result2 = process_data(numbers, operation="avg")
    print(f"   输入: {numbers}")
    print(f"   结果: {result2}")

    # 3. 调用 process_data 计算总和
    print("3. 数据处理 - 计算总和:")
    result3 = process_data(numbers, operation="sum")
    print(f"   输入: {numbers}")
    print(f"   结果: {result3}")

    print("=" * 50)
    print("Demo 任务执行完成")
    print("=" * 50)

    return {
        "status": "success",
        "demo_result": result1,
        "avg_result": result2,
        "sum_result": result3
    }
`;

const formData = ref<NodeForm>({
  id: undefined,
  name: "",
  code: undefined,
  jobstore: "default",
  executor: "default",
  func: defaultCodeBlock,
  args: undefined,
  kwargs: undefined,
  coalesce: false,
  max_instances: 1,
  trigger: undefined,
  trigger_args: undefined,
  start_date: undefined,
  end_date: undefined,
});

const argsList = ref<string[]>([]);
const kwargsList = ref<{ key: string; value: string }[]>([]);

const dialogVisible = reactive({
  title: "",
  visible: false,
  type: "create" as "create" | "update" | "detail",
});

const rules = reactive({
  name: [
    { required: true, message: t("module_task.cronjob.node.namePlaceholder"), trigger: "blur" },
  ],
  code: [
    { required: true, message: t("module_task.cronjob.node.codePlaceholder"), trigger: "blur" },
  ],
  trigger_args: [
    { required: true, message: t("module_task.cronjob.node.planArgsRequired"), trigger: "blur" },
  ],
});

const nodeDialogFormItems = computed<FormItem[]>(() => {
  const trig = formData.value.trigger;
  let planArgsLabel = t("module_task.cronjob.node.scheduleParams");
  if (trig === "cron") planArgsLabel = t("module_task.cronjob.trigger.cron");
  else if (trig === "interval") planArgsLabel = t("module_task.cronjob.node.intervalTime");
  else if (trig === "date") planArgsLabel = t("module_task.cronjob.node.execTime");
  const isRangePlan = trig === "cron" || trig === "interval";

  return [
    {
      label: t("module_task.cronjob.node.name"),
      key: "name",
      type: "input",
      span: 24,
      props: { placeholder: t("module_task.cronjob.node.namePlaceholder"), maxlength: 50 },
    },
    {
      label: t("module_task.cronjob.node.code"),
      key: "code",
      type: "input",
      span: 24,
      props: { placeholder: t("module_task.cronjob.node.codePlaceholder"), maxlength: 32 },
    },
    {
      label: t("module_task.cronjob.node.schedule"),
      key: "trigger",
      type: "select",
      span: 24,
      placeholder: "",
      props: {
        clearable: true,
        placeholder: t("module_task.cronjob.node.triggerPlaceholder"),
        options: [
          { label: t("module_task.cronjob.trigger.cron"), value: "cron" },
          { label: t("module_task.cronjob.trigger.interval"), value: "interval" },
          { label: t("module_task.cronjob.node.triggerFixedTime"), value: "date" },
        ],
      },
    },
    {
      label: planArgsLabel,
      key: "trigger_args",
      type: "input",
      span: 24,
      placeholder: "",
      hidden: !trig,
    },
    {
      label: t("common.startTimeText"),
      key: "start_date",
      type: "datetime",
      span: 24,
      hidden: !isRangePlan,
      props: {
        type: "datetime",
        format: "YYYY-MM-DD HH:mm:ss",
        valueFormat: "YYYY-MM-DD HH:mm:ss",
        placeholder: t("module_task.cronjob.node.startTimePlaceholder"),
        style: { width: "100%" },
      },
    },
    {
      label: t("common.endTimeText"),
      key: "end_date",
      type: "datetime",
      span: 24,
      hidden: !isRangePlan,
      props: {
        type: "datetime",
        format: "YYYY-MM-DD HH:mm:ss",
        valueFormat: "YYYY-MM-DD HH:mm:ss",
        placeholder: t("module_task.cronjob.node.endTimePlaceholder"),
        style: { width: "100%" },
      },
    },
    {
      label: t("module_task.cronjob.node.jobstore"),
      key: "jobstore",
      type: "select",
      span: 24,
      placeholder: "",
    },
    {
      label: t("module_task.cronjob.node.executor"),
      key: "executor",
      type: "select",
      span: 24,
      placeholder: "",
    },
    {
      label: t("module_task.cronjob.node.args"),
      key: "args",
      type: "input",
      span: 24,
      placeholder: "",
    },
    {
      label: t("module_task.cronjob.node.kwargs"),
      key: "kwargs",
      type: "input",
      span: 24,
      placeholder: "",
    },
    {
      label: t("module_task.cronjob.job.coalesce"),
      key: "coalesce",
      type: "radiogroup",
      span: 24,
      placeholder: "",
    },
    {
      label: t("module_task.cronjob.job.maxInstances"),
      key: "max_instances",
      type: "number",
      span: 24,
      props: {
        controlsPosition: "right",
        min: 1,
        max: 10,
      },
    },
  ];
});

const initialFormData: Partial<NodeForm> = {
  id: undefined,
  name: "",
  code: undefined,
  jobstore: "default",
  executor: "default",
  func: defaultCodeBlock,
  args: undefined,
  kwargs: undefined,
  coalesce: false,
  max_instances: 5,
  trigger: undefined,
  trigger_args: undefined,
  start_date: undefined,
  end_date: undefined,
};

async function resetForm() {
  dataFormRef.value?.resetFields();
  dataFormRef.value?.clearValidate();
  Object.assign(formData.value, initialFormData);
  argsList.value = [];
  kwargsList.value = [];
  openCron.value = false;
  openInterval.value = false;
}

async function handleCloseDialog() {
  dialogVisible.visible = false;
  await resetForm();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    await handleOpenDialog("create");
  } finally {
    createLoading.value = false;
  }
}

async function handleOpenDialog(type: "create" | "update", id?: number) {
  dialogVisible.type = type;
  if (id) {
    const response = await NodeAPI.detailNode(id);
    dialogVisible.title = t("module_task.cronjob.node.updateTitle");
    Object.assign(formData.value, response.data.data);
    const data = response.data.data;
    argsList.value = data.args ? data.args.split(",").map((v: string) => v.trim()) : [];
    kwargsList.value = data.kwargs
      ? Object.entries(JSON.parse(data.kwargs)).map(([key, value]) => ({
          key,
          value: String(value),
        }))
      : [];
  } else {
    dialogVisible.title = t("module_task.cronjob.node.addTitle");
    formData.value.id = undefined;
    argsList.value = [];
    kwargsList.value = [];
  }
  nodeFormRenderKey.value += 1;
  dialogVisible.visible = true;
}

function handleDialogOpened() {
  nextTick(() => {
    setTimeout(() => {
      codeEditorRef.value?.refresh?.();
    }, 100);
  });
}

async function handleSubmit() {
  dataFormRef.value?.validate(async (valid: boolean) => {
    if (valid) {
      submitLoading.value = true;
      const id = formData.value.id;
      const trig = formData.value.trigger;
      const kvList = kwargsList.value.filter((v) => v.key.trim());
      try {
        // 显式组装：执行计划随节点定义一起保存，trigger 为空则不排程
        const submitData = {
          name: formData.value.name,
          code: formData.value.code || undefined,
          jobstore: formData.value.jobstore,
          executor: formData.value.executor,
          func: formData.value.func,
          coalesce: formData.value.coalesce,
          max_instances: formData.value.max_instances,
          args: argsList.value.filter((v) => v.trim()).join(",") || undefined,
          kwargs:
            kvList.length > 0
              ? JSON.stringify(Object.fromEntries(kvList.map((v) => [v.key, v.value])))
              : undefined,
          trigger: trig || undefined,
          trigger_args: trig ? formData.value.trigger_args || undefined : undefined,
          start_date:
            trig === "cron" || trig === "interval"
              ? formData.value.start_date || undefined
              : undefined,
          end_date:
            trig === "cron" || trig === "interval"
              ? formData.value.end_date || undefined
              : undefined,
        };
        if (id) {
          await NodeAPI.updateNode(id, submitData);
        } else {
          await NodeAPI.createNode(submitData);
        }
        dialogVisible.visible = false;
        await resetForm();
        if (id) {
          await refreshUpdate();
        } else {
          await refreshCreate();
        }
      } catch (error: unknown) {
        if (import.meta.env.DEV) console.error(error);
      } finally {
        submitLoading.value = false;
      }
    }
  });
}

const handleIntervalConfirm = (value: string) => {
  formData.value.trigger_args = value;
  openInterval.value = false;
};

watch(openCron, (val) => {
  if (val) cronTempValue.value = formData.value.trigger_args || "";
});
</script>

<style scoped lang="scss">
.node-splitter-art-form :deep(.el-row > .el-col:last-child) {
  display: none;
}

.node-splitter-art-form :deep(.el-form-item__content) {
  max-width: 100%;
}

.node-splitter-art-form :deep(section) {
  padding-right: 10px;
  padding-left: 10px;
}
</style>
