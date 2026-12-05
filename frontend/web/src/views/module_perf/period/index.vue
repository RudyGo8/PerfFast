<!-- 考核周期与排期：左侧周期列表 + 右侧排期时间轴（按阶段分组、组内可拖拽排序） -->
<template>
  <div class="fa-full-height">
    <ElSplitter :style="'height: 100%'">
      <ElSplitterPanel size="340px" :min="280" :max="460">
        <div class="h-full pr-2">
          <ElCard class="fa-table-card mt-0 h-full">
            <FaTableHeader
              v-model:columns="columnChecks"
              layout="refresh,columns,settings"
              :loading="loading"
              @refresh="refreshData"
            >
              <template #left>
                <FaTableHeaderLeft
                  :perm-create="['module_perf:period:add']"
                  :create-loading="periodCreateLoading"
                  @add="handleAddPeriod"
                />
              </template>
            </FaTableHeader>

            <FaTable :loading="loading" row-key="id" :data="data" :columns="columns" />
          </ElCard>
        </div>
      </ElSplitterPanel>

      <ElSplitterPanel :min="560">
        <div class="flex flex-col h-full min-w-0 min-h-0 pl-2">
          <ElCard class="fa-table-card mt-0">
            <template #header>
              <div class="flex flex-wrap items-center justify-between gap-2">
                <b>
                  {{
                    activePeriod
                      ? `${activePeriod.period_code ?? ""} ${activePeriod.name ?? ""} · ${t("module_perf.period.scheduleTitle")}`
                      : t("module_perf.period.scheduleTitle")
                  }}
                </b>
                <div class="flex items-center gap-2">
                  <ElButton
                    size="small"
                    :icon="Refresh"
                    :loading="scheduleLoading"
                    @click="loadSchedules"
                  >
                    {{ t("module_perf.period.refresh") }}
                  </ElButton>
                  <ElButton
                    v-hasPerm="'module_perf:schedule:add'"
                    size="small"
                    type="primary"
                    plain
                    :icon="Plus"
                    :disabled="!activePeriodId"
                    @click="handleAddSchedule"
                  >
                    {{ t("module_perf.period.createSchedule") }}
                  </ElButton>
                </div>
              </div>
            </template>

            <ElScrollbar v-loading="scheduleLoading" class="min-h-0 flex-1 px-3 pb-3">
              <!-- 排期进度：与后端 /schedule/progress 同口径（逾期为未完成且结束日期已过） -->
              <div v-if="activePeriodId" class="mb-3 rounded-md border border-(--el-border-color-lighter) p-3">
                <div class="flex flex-wrap items-center gap-4 text-sm">
                  <span>{{ t("module_perf.period.progressTotal") }} <b>{{ scheduleProgress?.total ?? 0 }}</b></span>
                  <span class="text-(--el-text-color-secondary)">
                    {{ t("module_perf.scheduleStatus.not_started") }} {{ scheduleProgress?.not_started ?? 0 }}
                  </span>
                  <span class="text-(--el-color-primary)">
                    {{ t("module_perf.scheduleStatus.in_progress") }} {{ scheduleProgress?.in_progress ?? 0 }}
                  </span>
                  <span class="text-(--el-color-success)">
                    {{ t("module_perf.scheduleStatus.completed") }} {{ scheduleProgress?.completed ?? 0 }}
                  </span>
                  <span class="text-(--el-color-danger)">
                    {{ t("module_perf.scheduleStatus.overdue") }} {{ scheduleProgress?.overdue ?? 0 }}
                  </span>
                  <span class="ml-auto text-(--el-text-color-secondary)">
                    {{ t("module_perf.period.completionRate") }} {{ scheduleProgress?.completion_rate ?? 0 }}%
                  </span>
                </div>
                <ElProgress
                  class="mt-2"
                  :percentage="Math.min(scheduleProgress?.completion_rate ?? 0, 100)"
                  :show-text="false"
                />
                <div class="mt-2 flex flex-wrap items-center gap-2">
                  <ElSelect
                    v-model="scheduleFilters.status"
                    size="small"
                    class="w-32"
                    clearable
                    :placeholder="t('module_perf.period.statusFilter')"
                    @change="loadSchedules"
                  >
                    <ElOption
                      v-for="item in scheduleStatusOptions"
                      :key="item.value"
                      :label="item.label"
                      :value="item.value"
                    />
                  </ElSelect>
                  <ElInput
                    v-model="scheduleFilters.task_name"
                    size="small"
                    class="w-48"
                    clearable
                    :placeholder="t('module_perf.period.taskKeyword')"
                    @clear="loadSchedules"
                    @keyup.enter="loadSchedules"
                  />
                  <span v-if="scheduleFiltered" class="text-xs text-(--el-color-warning)">
                    {{ t("module_perf.period.reorderDisabledTip") }}
                  </span>
                </div>
              </div>
              <ElEmpty
                v-if="!activePeriodId"
                :image-size="80"
                :description="t('module_perf.period.emptySchedule')"
              />
              <ElEmpty
                v-else-if="!scheduleGroups.length"
                :image-size="80"
                :description="t('module_perf.period.emptyTask')"
              />
              <div v-else class="flex flex-col gap-3 pt-1">
                <div
                  v-for="group in scheduleGroups"
                  :key="group.phase"
                  class="rounded-md border border-(--el-border-color-lighter)"
                >
                  <div
                    class="flex items-center justify-between px-3 py-1.5 bg-(--el-fill-color-light) rounded-t-md"
                  >
                    <span class="text-sm font-medium">{{ group.phase }}</span>
                    <span class="text-xs text-(--el-text-color-secondary)">
                      {{ group.tasks.length }} 项
                    </span>
                  </div>
                  <VueDraggable
                    v-model="group.tasks"
                    :animation="150"
                    handle=".schedule-drag-handle"
                    :disabled="!canEditSchedule || scheduleFiltered"
                    @end="handleReorder"
                  >
                    <div
                      v-for="task in group.tasks"
                      :key="task.id"
                      class="flex flex-wrap items-center gap-3 px-3 py-2 border-t border-(--el-border-color-lighter)"
                    >
                      <ElIcon
                        class="schedule-drag-handle cursor-move text-(--el-text-color-secondary)"
                        :class="{ 'cursor-not-allowed opacity-40': !canEditSchedule || scheduleFiltered }"
                      >
                        <Rank />
                      </ElIcon>
                      <div class="flex-1 min-w-[200px]">
                        <div class="text-sm">{{ task.task_name }}</div>
                        <div class="text-xs text-(--el-text-color-secondary)">
                          {{ task.start_date ?? "—" }} ~ {{ task.end_date ?? "—" }} ·
                          {{ task.work_days ?? 0 }} 工作日 ·
                          {{ task.owner_name || ownerRoleLabel(task.owner_role) }}
                        </div>
                        <!-- 轻量时间轴：任务在周期区间内的相对位置（不引入图表库） -->
                        <div
                          v-if="taskBar(task)"
                          class="relative mt-1 h-1.5 w-full rounded bg-(--el-fill-color-light)"
                          :title="`${task.start_date} ~ ${task.end_date}`"
                        >
                          <div
                            class="absolute top-0 h-1.5 rounded"
                            :class="task.is_overdue ? 'bg-(--el-color-danger)' : 'bg-(--el-color-primary)'"
                            :style="taskBar(task)!"
                          />
                        </div>
                      </div>
                      <ElTag v-if="task.is_overdue" type="danger" size="small">
                        {{ t("module_perf.scheduleStatus.overdue") }}
                      </ElTag>
                      <ElSelect
                        :model-value="task.status"
                        size="small"
                        class="w-28"
                        :disabled="!canEditSchedule"
                        @change="(value) => handleStatusChange(task, value)"
                      >
                        <ElOption
                          v-for="item in scheduleStatusOptions"
                          :key="item.value"
                          :label="item.label"
                          :value="item.value"
                        />
                      </ElSelect>
                      <ElButton
                        v-hasPerm="'module_perf:schedule:edit'"
                        link
                        type="primary"
                        @click="handleEditSchedule(task)"
                      >
                        {{ t("module_perf.period.editTask") }}
                      </ElButton>
                      <ElButton
                        v-hasPerm="'module_perf:schedule:edit'"
                        link
                        type="danger"
                        @click="handleDeleteSchedule(task)"
                      >
                        {{ t("module_perf.period.deleteTask") }}
                      </ElButton>
                    </div>
                  </VueDraggable>
                </div>
              </div>
            </ElScrollbar>
          </ElCard>
        </div>
      </ElSplitterPanel>
    </ElSplitter>

    <FaDialog
      v-model="periodDialog.visible"
      :title="periodDialog.title"
      width="480px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="periodDialog.type"
      :confirm-loading="periodSubmitLoading"
      @cancel="periodHandleClose"
      @close="periodHandleClose"
      @confirm="periodHandleSubmit()"
    >
      <FaForm
        :key="periodFormRenderKey"
        ref="periodFormRef"
        v-model="periodFormData"
        :items="periodFormItems"
        :rules="periodRules"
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

    <FaDialog
      v-model="scheduleDialog.visible"
      :title="scheduleDialog.title"
      width="640px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="scheduleDialog.type"
      :confirm-loading="scheduleSubmitLoading"
      @cancel="scheduleHandleClose"
      @close="scheduleHandleClose"
      @confirm="scheduleHandleSubmit()"
    >
      <FaForm
        :key="scheduleFormRenderKey"
        ref="scheduleFormRef"
        v-model="scheduleFormData"
        scrollbar
        max-height="70vh"
        :items="scheduleFormItems"
        :rules="scheduleRules"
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
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfPeriod",
  inheritAttrs: false,
});

import { Plus, Rank, Refresh } from "@element-plus/icons-vue";
import { VueDraggable } from "vue-draggable-plus";
import PerfPeriodAPI, { type PerfPeriodForm, type PerfPeriodItem } from "@/api/module_perf/period";
import PerfUserAPI from "@/api/module_perf/user";
import PerfScheduleAPI, {
  type PerfScheduleForm,
  type PerfScheduleItem,
  type PerfScheduleProgress,
} from "@/api/module_perf/schedule";
import PerfRoleAPI, { type PerfRoleItem } from "@/api/module_perf/role";
import type { ScheduleStatus } from "@/api/module_perf/types";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { renderTableOperationCell, resolveStatusColumns, type TableOperationAction } from "@utils";
import { ElMessage, ElTag } from "element-plus";

const { t } = useI18n();
const { hasAuth } = useAuth();

const STATUS_OPTIONS = [
  { label: "启用", value: 0 },
  { label: "停用", value: 1 },
] as const;

const canEditSchedule = computed(() => hasAuth("module_perf:schedule:edit"));

const roles = ref<PerfRoleItem[]>([]);
const roleNameMap = computed(
  () => new Map(roles.value.map((role) => [String(role.code ?? ""), role.name ?? ""]))
);

const scheduleStatusOptions = computed(() => [
  { label: t("module_perf.scheduleStatus.not_started"), value: "not_started" as ScheduleStatus },
  { label: t("module_perf.scheduleStatus.in_progress"), value: "in_progress" as ScheduleStatus },
  { label: t("module_perf.scheduleStatus.completed"), value: "completed" as ScheduleStatus },
  { label: t("module_perf.scheduleStatus.overdue"), value: "overdue" as ScheduleStatus },
]);

function ownerRoleLabel(code?: string) {
  if (!code) return "—";
  return roleNameMap.value.get(code) ?? code;
}

const activePeriodId = ref<number>();
const activePeriod = ref<PerfPeriodItem>();
const scheduleGroups = ref<Array<{ phase: string; tasks: PerfScheduleItem[] }>>([]);
const scheduleLoading = ref(false);
const reordering = ref(false);
const scheduleProgress = ref<PerfScheduleProgress>();
const scheduleFilters = ref<{ status?: ScheduleStatus; task_name?: string }>({});
const scheduleFiltered = computed(
  () => Boolean(scheduleFilters.value.status || scheduleFilters.value.task_name)
);
const userOptions = ref<Array<{ label: string; value: number }>>([]);

/** 任务在周期区间内的相对位置（百分比），无周期/任务日期时不画 */
function taskBar(task: PerfScheduleItem) {
  const periodStart = activePeriod.value?.start_date;
  const periodEnd = activePeriod.value?.end_date;
  if (!periodStart || !periodEnd || !task.start_date || !task.end_date) return undefined;
  const start = new Date(periodStart).getTime();
  const end = new Date(periodEnd).getTime();
  const taskStart = new Date(task.start_date).getTime();
  const taskEnd = new Date(task.end_date).getTime();
  if (![start, end, taskStart, taskEnd].every(Number.isFinite) || end <= start) return undefined;
  const left = Math.max(0, Math.min(100, ((taskStart - start) / (end - start)) * 100));
  const width = Math.max(2, Math.min(100 - left, ((taskEnd - taskStart) / (end - start)) * 100));
  return { left: `${left}%`, width: `${width}%` };
}

function periodRowActions(row: PerfPeriodItem): TableOperationAction[] {
  return [
    {
      key: "schedule",
      label: t("module_perf.period.viewSchedule"),
      artType: "view",
      perm: "module_perf:schedule:query",
      run: () => void selectPeriod(row),
    },
    {
      key: "edit",
      label: "编辑",
      artType: "edit",
      perm: "module_perf:period:edit",
      run: () => void handleEditPeriod(row),
    },
    {
      key: "current",
      label: t("module_perf.period.setCurrent"),
      artType: "edit",
      perm: "module_perf:period:edit",
      disabled: row.is_current === true,
      run: () => void handleSetCurrent(row),
    },
  ];
}

const { columns, columnChecks, data, loading, refreshData, refreshCreate, refreshUpdate } =
  useTable({
    core: {
      apiFn: PerfPeriodAPI.listPeriod,
      apiParams: {
        page_no: 1,
        page_size: 100,
      },
      columnsFactory: resolveStatusColumns<PerfPeriodItem>(() => [
        {
          prop: "period_code",
          label: "周期",
          minWidth: 110,
          formatter: (row: PerfPeriodItem) =>
            h("div", { class: "inline-flex items-center gap-1" }, [
              h("span", row.period_code ?? "—"),
              row.is_current ? h(ElTag, { size: "small", type: "success" }, () => "当前") : null,
            ]),
        },
        {
          prop: "name",
          label: "名称",
          minWidth: 110,
          showOverflowTooltip: true,
          formatter: (row: PerfPeriodItem) => row.name ?? "—",
        },
        {
          prop: "operation",
          label: "操作",
          width: 110,
          align: "center",
          formatter: (row: PerfPeriodItem) =>
            renderTableOperationCell(periodRowActions(row), {
              wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
            }),
        },
      ]),
    },
    hooks: {
      onSuccess: (rows) => {
        if (!activePeriodId.value && rows.length > 0) {
          void selectPeriod(rows.find((row) => row.is_current) ?? rows[0]!);
        }
      },
    },
  });

async function selectPeriod(period: PerfPeriodItem) {
  activePeriodId.value = Number(period.id);
  activePeriod.value = period;
  await loadSchedules();
}

async function loadSchedules() {
  if (!activePeriodId.value) {
    scheduleGroups.value = [];
    scheduleProgress.value = undefined;
    return;
  }
  scheduleLoading.value = true;
  try {
    const filters = Object.fromEntries(
      Object.entries(scheduleFilters.value).filter(([, value]) => value !== "" && value != null)
    );
    const [res, progressRes] = await Promise.all([
      PerfScheduleAPI.listSchedule({
        period_id: activePeriodId.value,
        page_no: 1,
        page_size: 100,
        ...filters,
      }),
      PerfScheduleAPI.getScheduleProgress(activePeriodId.value),
    ]);
    const groupMap = new Map<string, PerfScheduleItem[]>();
    (res.data.data.items ?? []).forEach((task) => {
      const phase = task.phase || "未分组";
      const list = groupMap.get(phase);
      if (list) list.push(task);
      else groupMap.set(phase, [task]);
    });
    scheduleGroups.value = [...groupMap.entries()].map(([phase, tasks]) => ({ phase, tasks }));
    scheduleProgress.value = progressRes.data.data;
  } finally {
    scheduleLoading.value = false;
  }
}

async function handleStatusChange(task: PerfScheduleItem, status: unknown) {
  const next = status as ScheduleStatus;
  if (!task.id || next === task.status) return;
  const previous = task.status;
  task.status = next;
  try {
    await PerfScheduleAPI.updateScheduleStatus(Number(task.id), next);
    ElMessage.success(t("module_perf.period.statusSuccess"));
    if (activePeriodId.value) {
      const res = await PerfScheduleAPI.getScheduleProgress(activePeriodId.value);
      scheduleProgress.value = res.data.data;
    }
  } catch {
    task.status = previous;
  }
}

async function handleDeleteSchedule(task: PerfScheduleItem) {
  if (!task.id) return;
  try {
    await confirmDelete(t("module_perf.period.deleteConfirm", { name: task.task_name ?? "" }));
    await PerfScheduleAPI.deleteSchedule(Number(task.id));
    ElMessage.success(t("module_perf.period.deleteSuccess"));
    await loadSchedules();
  } catch {
    // 用户取消
  }
}

async function handleReorder() {
  if (!canEditSchedule.value || reordering.value || scheduleFiltered.value) return;
  const ids = scheduleGroups.value.flatMap((group) => group.tasks.map((task) => Number(task.id)));
  if (!ids.length) return;
  reordering.value = true;
  try {
    await PerfScheduleAPI.reorderSchedule(ids);
    ElMessage.success(t("module_perf.period.reorderSuccess"));
  } catch {
    await loadSchedules();
  } finally {
    reordering.value = false;
  }
}

async function handleSetCurrent(period: PerfPeriodItem) {
  try {
    await confirmAction(
      t("module_perf.period.setCurrentConfirm", {
        name: period.name ?? period.period_code ?? "",
      })
    );
    await PerfPeriodAPI.setCurrentPeriod(Number(period.id));
    ElMessage.success(t("module_perf.period.setCurrentSuccess"));
    await refreshUpdate();
    if (activePeriodId.value === Number(period.id)) {
      activePeriod.value = { ...period, is_current: true };
    }
  } catch {
    // 用户取消
  }
}

// ── 周期表单 ──
const periodFormData = ref<PerfPeriodForm>({
  id: undefined,
  period_code: undefined,
  name: undefined,
  start_date: undefined,
  end_date: undefined,
  status: 0,
});
const periodFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const periodFormRenderKey = ref(0);
const periodCreateLoading = ref(false);
const { dialogVisible: periodDialog } = useCrudDialog();

const periodRules = reactive({
  period_code: [{ required: true, message: "请输入周期编码", trigger: "blur" }],
  name: [{ required: true, message: "请输入周期名称", trigger: "blur" }],
  status: [{ required: true, message: "请选择状态", trigger: "change" }],
});

const {
  submitLoading: periodSubmitLoading,
  handleCloseDialog: periodHandleClose,
  handleOpenDialog: periodHandleOpen,
  handleSubmit: periodHandleSubmit,
} = useCrudForm<PerfPeriodForm>({
  formData: periodFormData,
  initialFormData: {
    id: undefined,
    period_code: undefined,
    name: undefined,
    start_date: undefined,
    end_date: undefined,
    status: 0,
  },
  dialogVisible: periodDialog,
  dataFormRef: periodFormRef,
  formRenderKey: periodFormRenderKey,
  // 周期没有独立详情接口，直接复用列表行数据
  detailApi: async (id) => ({ data: { data: data.value.find((row) => row.id === id) } }),
  createApi: PerfPeriodAPI.createPeriod,
  updateApi: PerfPeriodAPI.updatePeriod,
  titles: {
    create: t("module_perf.period.createPeriod"),
    update: t("module_perf.period.updatePeriod"),
  },
  onCreateSuccess: async () => {
    await refreshCreate();
  },
  onUpdateSuccess: async () => {
    await refreshUpdate();
    if (activePeriod.value?.id === periodFormData.value.id) {
      activePeriod.value = { ...activePeriod.value, ...periodFormData.value };
    }
  },
});

const periodFormItems = computed<FormItem[]>(() => [
  {
    key: "period_code",
    label: "周期编码",
    type: "input",
    span: 24,
    props: { placeholder: "如 26H1", maxlength: 20 },
  },
  {
    key: "name",
    label: "周期名称",
    type: "input",
    span: 24,
    props: { placeholder: "如 2026年上半年", maxlength: 100 },
  },
  {
    key: "start_date",
    label: "开始日期",
    type: "date",
    span: 12,
    props: { placeholder: "请选择开始日期", valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "end_date",
    label: "结束日期",
    type: "date",
    span: 12,
    props: { placeholder: "请选择结束日期", valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "status",
    label: "状态",
    type: "radiogroup",
    span: 24,
    props: { options: STATUS_OPTIONS },
  },
]);

async function handleAddPeriod() {
  periodCreateLoading.value = true;
  try {
    await periodHandleOpen("create");
  } finally {
    periodCreateLoading.value = false;
  }
}

async function handleEditPeriod(row: PerfPeriodItem) {
  if (row.id == null) return;
  await periodHandleOpen("update", Number(row.id));
}

// ── 排期表单 ──
const scheduleFormData = ref<PerfScheduleForm>({
  id: undefined,
  period_id: undefined,
  phase: undefined,
  task_name: undefined,
  start_date: undefined,
  end_date: undefined,
  work_days: undefined,
  owner_role: "",
  owner_id: undefined,
  status: "not_started",
  remark: undefined,
});
const scheduleFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const scheduleFormRenderKey = ref(0);
const { dialogVisible: scheduleDialog } = useCrudDialog();

/** 责任角色留空时按“未指派”提交，避免把空字符串写进枚举列 */
function normalizeScheduleForm(form: PerfScheduleForm): PerfScheduleForm {
  return {
    ...form,
    owner_role: form.owner_role ? form.owner_role : undefined,
    owner_id: form.owner_id || undefined,
  };
}

const scheduleRules = reactive({
  phase: [{ required: true, message: "请输入阶段名称", trigger: "blur" }],
  task_name: [{ required: true, message: "请输入任务名称", trigger: "blur" }],
  status: [{ required: true, message: "请选择任务状态", trigger: "change" }],
});

const {
  submitLoading: scheduleSubmitLoading,
  handleCloseDialog: scheduleHandleClose,
  handleOpenDialog: scheduleHandleOpen,
  handleSubmit: scheduleHandleSubmit,
} = useCrudForm<PerfScheduleForm>({
  formData: scheduleFormData,
  initialFormData: {
    id: undefined,
    period_id: undefined,
    phase: undefined,
    task_name: undefined,
    start_date: undefined,
    end_date: undefined,
    work_days: undefined,
    owner_role: "",
    owner_id: undefined,
    status: "not_started",
    remark: undefined,
  },
  dialogVisible: scheduleDialog,
  dataFormRef: scheduleFormRef,
  formRenderKey: scheduleFormRenderKey,
  // 排期没有独立详情接口，直接复用时间轴上的任务数据
  detailApi: async (id) => ({
    data: {
      data: scheduleGroups.value.flatMap((group) => group.tasks).find((task) => task.id === id),
    },
  }),
  createApi: (form) => PerfScheduleAPI.createSchedule(normalizeScheduleForm(form)),
  updateApi: (id, form) => PerfScheduleAPI.updateSchedule(id, normalizeScheduleForm(form)),
  titles: {
    create: t("module_perf.period.createSchedule"),
    update: t("module_perf.period.updateSchedule"),
  },
  onCreateSuccess: async () => {
    await loadSchedules();
  },
  onUpdateSuccess: async () => {
    await loadSchedules();
  },
});

const scheduleFormItems = computed<FormItem[]>(() => [
  {
    key: "phase",
    label: "阶段名称",
    type: "input",
    span: 12,
    props: { placeholder: "如 一、目标制定", maxlength: 100 },
  },
  {
    key: "task_name",
    label: "任务名称",
    type: "input",
    span: 12,
    props: { placeholder: "请输入任务名称", maxlength: 500 },
  },
  {
    key: "start_date",
    label: "开始日期",
    type: "date",
    span: 12,
    props: { placeholder: "请选择开始日期", valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "end_date",
    label: "结束日期",
    type: "date",
    span: 12,
    props: { placeholder: "请选择结束日期", valueFormat: "YYYY-MM-DD" },
  },
  {
    key: "work_days",
    label: "工作日数",
    type: "number",
    span: 12,
    props: { min: 0 },
  },
  {
    key: "owner_role",
    label: "责任角色",
    type: "select",
    span: 12,
    props: {
      options: roles.value.map((role) => ({ label: role.name, value: role.code })),
      clearable: true,
      filterable: true,
      placeholder: "请选择责任角色",
    },
  },
  {
    key: "owner_id",
    label: "责任人",
    type: "select",
    span: 12,
    props: {
      options: userOptions.value,
      clearable: true,
      filterable: true,
      placeholder: "可选，指定到具体责任人",
    },
  },
  {
    key: "status",
    label: "任务状态",
    type: "select",
    span: 12,
    props: { options: scheduleStatusOptions.value },
  },
  {
    key: "remark",
    label: "备注",
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 3,
      maxlength: 200,
      showWordLimit: true,
      placeholder: "请输入备注",
    },
  },
]);

async function handleAddSchedule() {
  if (!activePeriodId.value) return;
  await scheduleHandleOpen("create", undefined, { period_id: activePeriodId.value });
}

async function handleEditSchedule(task: PerfScheduleItem) {
  if (task.id == null) return;
  await scheduleHandleOpen("update", Number(task.id));
}

onMounted(async () => {
  const [roleRes, userRes] = await Promise.all([
    PerfRoleAPI.listRole(),
    PerfUserAPI.listUser({ page_no: 1, page_size: 100 }),
  ]);
  roles.value = roleRes.data.data ?? [];
  userOptions.value = (userRes.data.data?.items ?? [])
    .filter((user) => user.id != null)
    .map((user) => ({
      label: user.name
        ? `${user.name}${user.username ? `（${user.username}）` : ""}`
        : (user.username ?? ""),
      value: Number(user.id),
    }));
});
</script>
