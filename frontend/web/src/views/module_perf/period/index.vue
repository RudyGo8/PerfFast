<!-- 考核周期与排期：左侧周期列表 + 右侧排期（列表 / 甘特双视图，按阶段分组、组内可拖拽排序） -->
<template>
  <div class="fa-full-height">
    <ElSplitter class="min-h-0 flex-1">
      <!-- 左侧：考核周期 -->
      <ElSplitterPanel size="320px" :min="260" :max="460">
        <div class="h-full pr-2">
          <ElCard class="fa-table-card mt-0 h-full" :body-style="{ padding: '12px' }">
            <div class="flex min-h-0 flex-1 flex-col">
              <div class="flex shrink-0 items-center justify-between gap-2">
                <b class="text-sm">{{ t("module_perf.period.title") }}</b>
                <div class="flex items-center gap-1">
                  <ElButton
                    link
                    :icon="Refresh"
                    :loading="loading"
                    :title="t('module_perf.period.refresh')"
                    @click="refreshData"
                  />
                  <ElButton
                    v-hasPerm="'module_perf:period:add'"
                    size="small"
                    type="primary"
                    plain
                    :icon="Plus"
                    :loading="periodCreateLoading"
                    @click="handleAddPeriod"
                  >
                    {{ t("module_perf.period.createPeriod") }}
                  </ElButton>
                </div>
              </div>

              <ElInput
                v-model="periodKeyword"
                class="mt-2 shrink-0"
                size="small"
                clearable
                :prefix-icon="Search"
                :placeholder="t('module_perf.period.searchPeriod')"
              />

              <ElScrollbar class="mt-2 min-h-0 flex-1">
                <ElEmpty
                  v-if="!filteredPeriods.length"
                  :image-size="56"
                  :description="t('module_perf.period.emptyPeriod')"
                />
                <div v-else class="flex flex-col gap-0.5 pr-1">
                  <div
                    v-for="period in filteredPeriods"
                    :key="period.id"
                    class="group flex cursor-pointer items-center gap-1 rounded-md px-2 py-1.5 transition-colors"
                    :class="
                      period.id === activePeriodId
                        ? 'bg-(--el-color-primary-light-9)'
                        : 'hover:bg-(--el-fill-color-light)'
                    "
                    @click="selectPeriod(period)"
                  >
                    <div class="min-w-0 flex-1">
                      <div class="flex items-center gap-1.5">
                        <span class="truncate text-sm font-medium">
                          {{ period.period_code || "—" }}
                        </span>
                        <ElTag v-if="period.is_current" size="small" type="success" effect="plain">
                          {{ t("module_perf.period.currentTag") }}
                        </ElTag>
                        <ElTag
                          v-else-if="period.status === 1"
                          size="small"
                          type="info"
                          effect="plain"
                        >
                          {{ t("module_perf.period.disabledTag") }}
                        </ElTag>
                      </div>
                      <div
                        class="truncate text-xs text-(--el-text-color-secondary)"
                        :title="period.name ?? ''"
                      >
                        {{ period.name || "—" }}
                      </div>
                    </div>
                    <div
                      class="flex shrink-0 items-center opacity-0 transition-opacity group-hover:opacity-100 focus-within:opacity-100"
                    >
                      <ElTooltip :content="t('module_perf.period.updatePeriod')" placement="top">
                        <ElButton
                          v-hasPerm="'module_perf:period:edit'"
                          link
                          size="small"
                          :icon="EditPen"
                          @click.stop="handleEditPeriod(period)"
                        />
                      </ElTooltip>
                      <ElTooltip :content="t('module_perf.period.setCurrent')" placement="top">
                        <ElButton
                          v-hasPerm="'module_perf:period:edit'"
                          link
                          size="small"
                          :icon="Select"
                          :disabled="period.is_current === true"
                          @click.stop="handleSetCurrent(period)"
                        />
                      </ElTooltip>
                    </div>
                  </div>
                </div>
              </ElScrollbar>
            </div>
          </ElCard>
        </div>
      </ElSplitterPanel>

      <!-- 右侧：排期 -->
      <ElSplitterPanel :min="560">
        <div class="flex h-full min-h-0 min-w-0 flex-col pl-2">
          <ElCard class="fa-table-card mt-0 min-h-0 flex-1" :body-style="{ padding: '0' }">
            <div
              class="flex shrink-0 items-center justify-between gap-2 border-b border-(--el-border-color-lighter) px-4 py-2.5"
            >
              <b class="truncate text-sm">
                {{
                  activePeriod
                    ? `${activePeriod.period_code ?? ""} ${activePeriod.name ?? ""}`.trim()
                    : t("module_perf.period.scheduleTitle")
                }}
              </b>
              <div class="flex shrink-0 items-center gap-2">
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
                  :icon="Plus"
                  :disabled="!activePeriodId"
                  @click="handleAddSchedule"
                >
                  {{ t("module_perf.period.createSchedule") }}
                </ElButton>
              </div>
            </div>

            <!-- 紧凑指标带：口径与 /schedule/progress 一致 -->
            <div
              v-if="activePeriodId"
              class="flex shrink-0 flex-wrap items-center gap-x-6 gap-y-2 border-b border-(--el-border-color-lighter) px-4 py-2"
            >
              <div v-for="metric in progressMetrics" :key="metric.key" class="min-w-14">
                <div class="text-xs text-(--el-text-color-secondary)">{{ metric.label }}</div>
                <div class="text-xl leading-tight font-semibold" :class="metric.class">
                  {{ metric.value }}
                </div>
              </div>
              <div class="ml-auto w-44">
                <div class="flex items-baseline justify-between gap-2">
                  <span class="text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.period.completionRate") }}
                  </span>
                  <span class="text-xl leading-tight font-semibold">{{ completionRate }}%</span>
                </div>
                <ElProgress
                  class="mt-1"
                  :percentage="Math.min(completionRate, 100)"
                  :show-text="false"
                  :stroke-width="6"
                />
              </div>
            </div>

            <!-- 视图切换与筛选 -->
            <div
              class="flex shrink-0 flex-wrap items-center gap-2 border-b border-(--el-border-color-lighter) px-4 py-2"
            >
              <ElRadioGroup v-model="viewMode" size="small">
                <ElRadioButton value="list">
                  {{ t("module_perf.period.viewList") }}
                </ElRadioButton>
                <ElRadioButton value="gantt">
                  {{ t("module_perf.period.viewGantt") }}
                </ElRadioButton>
              </ElRadioGroup>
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
                class="w-52"
                clearable
                :placeholder="t('module_perf.period.taskKeyword')"
                @clear="loadSchedules"
                @keyup.enter="loadSchedules"
              />
              <span v-if="scheduleFiltered" class="text-xs text-(--el-color-warning)">
                {{ t("module_perf.period.reorderDisabledTip") }}
              </span>
              <div v-if="viewMode === 'gantt'" class="ml-auto flex items-center gap-1">
                <ElButton
                  v-for="item in granularityOptions"
                  :key="item.value"
                  link
                  size="small"
                  :type="ganttGranularity === item.value ? 'primary' : 'info'"
                  @click="ganttGranularity = item.value"
                >
                  {{ item.label }}
                </ElButton>
              </div>
            </div>

            <!-- 列表视图 -->
            <ElScrollbar
              v-if="viewMode === 'list'"
              v-loading="scheduleLoading"
              class="min-h-0 flex-1"
            >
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
              <div v-else class="flex flex-col gap-2 px-4 py-3">
                <div
                  v-for="group in scheduleGroups"
                  :key="group.phase"
                  class="overflow-hidden rounded-md border border-(--el-border-color-lighter)"
                >
                  <button
                    type="button"
                    class="flex w-full cursor-pointer items-center gap-2 bg-(--el-fill-color-light) px-3 py-1.5 text-left"
                    @click="togglePhase(group.phase)"
                  >
                    <ElIcon :size="12">
                      <ArrowDown v-if="!collapsedPhases.has(group.phase)" />
                      <ArrowRight v-else />
                    </ElIcon>
                    <span class="text-sm font-medium">{{ group.phase }}</span>
                    <span class="text-xs text-(--el-text-color-secondary)">
                      {{ t("module_perf.period.taskCount", { count: group.tasks.length }) }}
                    </span>
                  </button>
                  <VueDraggable
                    v-if="!collapsedPhases.has(group.phase)"
                    v-model="group.tasks"
                    :animation="150"
                    handle=".schedule-drag-handle"
                    :disabled="!canEditSchedule || scheduleFiltered"
                    @end="handleReorder"
                  >
                    <div
                      v-for="task in group.tasks"
                      :key="task.id"
                      class="flex flex-wrap items-center gap-3 border-t border-(--el-border-color-lighter) px-3 py-2"
                    >
                      <ElIcon
                        class="schedule-drag-handle cursor-move text-(--el-text-color-secondary)"
                        :class="{
                          'cursor-not-allowed opacity-40': !canEditSchedule || scheduleFiltered,
                        }"
                      >
                        <Rank />
                      </ElIcon>
                      <div class="min-w-[200px] flex-1">
                        <div class="text-sm">{{ task.task_name }}</div>
                        <div class="text-xs text-(--el-text-color-secondary)">
                          {{ task.start_date ?? "—" }} ~ {{ task.end_date ?? "—" }} ·
                          {{ task.work_days ?? 0 }} 工作日 ·
                          {{ task.owner_name || ownerRoleLabel(task.owner_role) }}
                        </div>
                        <div
                          v-if="taskBar(task)"
                          class="relative mt-1 h-1.5 w-full rounded bg-(--el-fill-color-light)"
                          :title="`${task.start_date} ~ ${task.end_date}`"
                        >
                          <div
                            class="absolute top-0 h-1.5 rounded"
                            :class="
                              task.is_overdue ? 'bg-(--el-color-danger)' : 'bg-(--el-color-primary)'
                            "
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

            <!-- 甘特视图：Custom Series + 时间轴 + DataZoom，条位置按真实起止时间绘制 -->
            <ElScrollbar v-else v-loading="scheduleLoading" class="min-h-0 flex-1">
              <ElEmpty
                v-if="!activePeriodId"
                :image-size="80"
                :description="t('module_perf.period.emptySchedule')"
              />
              <ElEmpty
                v-else-if="!ganttRows.length"
                :image-size="80"
                :description="t('module_perf.period.emptyTask')"
              />
              <div v-else class="px-2 py-2" :style="{ height: `${ganttHeight}px` }">
                <FaECharts :options="ganttOption" inherit-theme not-merge height="100%" />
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

import {
  ArrowDown,
  ArrowRight,
  EditPen,
  Plus,
  Rank,
  Refresh,
  Search,
  Select,
} from "@element-plus/icons-vue";
import type { CustomSeriesRenderItemAPI, EChartsOption } from "echarts";
import { VueDraggable } from "vue-draggable-plus";
import { useSettingsStore } from "@stores";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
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
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { getCssVar } from "@utils";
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
const scheduleFiltered = computed(() =>
  Boolean(scheduleFilters.value.status || scheduleFilters.value.task_name)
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

const periodKeyword = ref("");

const { data, loading, refreshData, refreshCreate, refreshUpdate } = useTable({
  core: {
    apiFn: PerfPeriodAPI.listPeriod,
    apiParams: {
      page_no: 1,
      page_size: 100,
    },
  },
  hooks: {
    onSuccess: (rows) => {
      if (!activePeriodId.value && rows.length > 0) {
        void selectPeriod(rows.find((row) => row.is_current) ?? rows[0]!);
      }
    },
  },
});

/** 左侧周期列表：按编码/名称本地过滤，避免在窄面板里靠滚动找 */
const filteredPeriods = computed(() => {
  const keyword = periodKeyword.value.trim().toLowerCase();
  if (!keyword) return data.value;
  return data.value.filter((period) =>
    `${period.period_code ?? ""} ${period.name ?? ""}`.toLowerCase().includes(keyword)
  );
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

// ── 视图切换与甘特图 ──
type GanttGranularity = "today" | "week" | "month" | "year";
const DAY = 24 * 60 * 60 * 1000;

const viewMode = ref<"list" | "gantt">("list");
const collapsedPhases = reactive(new Set<string>());
const ganttGranularity = ref<GanttGranularity>("month");

const granularityOptions = computed(() => [
  { label: t("module_perf.period.today"), value: "today" as GanttGranularity },
  { label: t("module_perf.period.week"), value: "week" as GanttGranularity },
  { label: t("module_perf.period.month"), value: "month" as GanttGranularity },
  { label: t("module_perf.period.year"), value: "year" as GanttGranularity },
]);

function togglePhase(phase: string) {
  if (collapsedPhases.has(phase)) collapsedPhases.delete(phase);
  else collapsedPhases.add(phase);
}

const completionRate = computed(() => Math.round(scheduleProgress.value?.completion_rate ?? 0));

const progressMetrics = computed(() => [
  {
    key: "total",
    label: t("module_perf.period.progressTotal"),
    value: scheduleProgress.value?.total ?? 0,
    class: "",
  },
  {
    key: "not_started",
    label: t("module_perf.scheduleStatus.not_started"),
    value: scheduleProgress.value?.not_started ?? 0,
    class: "text-(--el-text-color-secondary)",
  },
  {
    key: "in_progress",
    label: t("module_perf.scheduleStatus.in_progress"),
    value: scheduleProgress.value?.in_progress ?? 0,
    class: "text-(--el-color-warning)",
  },
  {
    key: "completed",
    label: t("module_perf.scheduleStatus.completed"),
    value: scheduleProgress.value?.completed ?? 0,
    class: "text-(--el-color-success)",
  },
  {
    key: "overdue",
    label: t("module_perf.scheduleStatus.overdue"),
    value: scheduleProgress.value?.overdue ?? 0,
    class: "text-(--el-color-danger)",
  },
]);

/** 图表配色跟随主题：主题色或明暗切换后重新取值 */
const settingsStore = useSettingsStore();
const CHART_VARS = [
  "--el-color-primary",
  "--el-color-success",
  "--el-color-warning",
  "--el-color-danger",
  "--el-color-info",
  "--el-text-color-regular",
  "--el-text-color-secondary",
  "--el-border-color-lighter",
  "--el-fill-color-light",
  "--el-fill-color-lighter",
] as const;
const chartColors = ref<Record<string, string>>({});
watch(
  () => [settingsStore.themeColor, settingsStore.isDark] as const,
  () => {
    chartColors.value = Object.fromEntries(
      CHART_VARS.map((name) => [name, getCssVar(name).trim()])
    );
  },
  { immediate: true, flush: "post" }
);
const token = (name: string) => chartColors.value[name] || getCssVar(name).trim();

/** 日期解析按本地零点计算，避免 date-only 字符串被当成 UTC 而错位一天 */
function parseDay(value?: string): number | undefined {
  if (!value) return undefined;
  const matched = /^(\d{4})-(\d{2})-(\d{2})/.exec(value);
  const stamp = matched
    ? new Date(Number(matched[1]), Number(matched[2]) - 1, Number(matched[3])).getTime()
    : new Date(value).getTime();
  return Number.isFinite(stamp) ? stamp : undefined;
}

function startOfDay(stamp: number): number {
  const date = new Date(stamp);
  return new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
}

interface GanttRow {
  key: string;
  kind: "group" | "task";
  label: string;
  task?: PerfScheduleItem;
}

interface TaskRange {
  start: number;
  end: number;
  /** 缺一侧日期或起止倒置：仍按可得日期绘制，但需显式标注 */
  invalid: boolean;
}

const ganttRows = computed<GanttRow[]>(() => {
  const rows: GanttRow[] = [];
  for (const group of scheduleGroups.value) {
    rows.push({ key: `phase:${group.phase}`, kind: "group", label: group.phase });
    if (collapsedPhases.has(group.phase)) continue;
    for (const task of group.tasks) {
      rows.push({
        key: `task:${task.id ?? task.task_name ?? rows.length}`,
        kind: "task",
        label: task.task_name || "—",
        task,
      });
    }
  }
  return rows;
});

function taskRange(task: PerfScheduleItem): TaskRange | undefined {
  const start = parseDay(task.start_date);
  const end = parseDay(task.end_date);
  if (start === undefined && end === undefined) return undefined;
  if (start === undefined) return { start: end!, end: end!, invalid: true };
  if (end === undefined) return { start, end: start, invalid: true };
  if (end < start) return { start: end, end: start, invalid: true };
  return { start, end, invalid: false };
}

/** 横轴范围覆盖周期、任务与今天：周期外任务照样落在真实位置 */
const ganttBounds = computed(() => {
  const stamps: number[] = [startOfDay(Date.now())];
  const periodStart = parseDay(activePeriod.value?.start_date);
  const periodEnd = parseDay(activePeriod.value?.end_date);
  if (periodStart !== undefined) stamps.push(periodStart);
  if (periodEnd !== undefined) stamps.push(periodEnd);
  for (const row of ganttRows.value) {
    if (!row.task) continue;
    const range = taskRange(row.task);
    if (range) stamps.push(range.start, range.end);
  }
  const min = Math.min(...stamps) - 3 * DAY;
  const max = Math.max(Math.max(...stamps) + 3 * DAY, min + 7 * DAY);
  return { min, max };
});

/** 今天 / 周 / 月 / 年 对应的可见时间窗 */
const ganttWindow = computed(() => {
  const today = startOfDay(Date.now());
  const date = new Date(today);
  switch (ganttGranularity.value) {
    case "today":
      return { from: today - 3 * DAY, to: today + 4 * DAY };
    case "week": {
      const monday = today - ((date.getDay() + 6) % 7) * DAY;
      return { from: monday, to: monday + 7 * DAY - 1 };
    }
    case "month":
      return {
        from: new Date(date.getFullYear(), date.getMonth(), 1).getTime(),
        to: new Date(date.getFullYear(), date.getMonth() + 1, 1).getTime() - 1,
      };
    default:
      return {
        from: new Date(date.getFullYear(), 0, 1).getTime(),
        to: new Date(date.getFullYear() + 1, 0, 1).getTime() - 1,
      };
  }
});

/** DataZoom 用百分比表达可见窗口；窗口完全落在数据范围外时退回全量 */
const ganttZoom = computed(() => {
  const { min, max } = ganttBounds.value;
  const span = max - min || 1;
  const clamp = (value: number) => Math.max(0, Math.min(100, ((value - min) / span) * 100));
  const start = clamp(ganttWindow.value.from);
  const end = clamp(ganttWindow.value.to);
  return end - start < 1 ? { start: 0, end: 100 } : { start, end };
});

const ganttHeight = computed(() => Math.max(240, ganttRows.value.length * 28 + 76));

/** custom series 的 data 项运行时挂在 params.data 上，ECharts 6 的类型未声明该字段 */
function rowOfItem(params: unknown): { row: GanttRow; index: number } {
  return (params as { data: { row: GanttRow; index: number } }).data;
}

function rowHeightOf(api: CustomSeriesRenderItemAPI): number {
  const size = api.size?.([0, 1]) as number[] | undefined;
  return size?.[1] ?? 24;
}

function rowCenterOf(api: CustomSeriesRenderItemAPI, index: number): number {
  const point = api.coord([0, index]) as number[];
  return point[1] ?? 0;
}

const ganttOption = computed<EChartsOption>(() => {
  const rows = ganttRows.value;
  const { min, max } = ganttBounds.value;
  const zoom = ganttZoom.value;
  const textColor = token("--el-text-color-regular");
  const secondary = token("--el-text-color-secondary");
  const today = startOfDay(Date.now());
  const periodStart = parseDay(activePeriod.value?.start_date);
  const periodEnd = parseDay(activePeriod.value?.end_date);
  const spanDays = (max - min) / DAY;

  const statusLabel = (task: PerfScheduleItem) =>
    scheduleStatusOptions.value.find((item) => item.value === task.status)?.label ?? "";

  const bandData = rows.flatMap((row, index) =>
    row.kind === "group" ? [{ row, index, value: [index, min, max] }] : []
  );
  const taskData = rows.flatMap((row, index) => {
    if (row.kind !== "task") return [];
    const range = taskRange(row.task!);
    return [{ row, index, value: [index, range?.start ?? null, range?.end ?? null] }];
  });

  return {
    animation: false,
    grid: { left: 8, right: 20, top: 30, bottom: 34, containLabel: true },
    tooltip: {
      trigger: "item",
      confine: true,
      formatter: (params) => {
        const first = Array.isArray(params) ? params[0] : params;
        const row = (first?.data as { row?: GanttRow } | undefined)?.row;
        if (!row) return "";
        if (row.kind === "group") return `<b>${row.label}</b>`;
        const task = row.task!;
        const lines = [
          `<b>${task.task_name ?? ""}</b>`,
          `${task.start_date ?? "—"} ~ ${task.end_date ?? "—"}`,
          `${t("module_perf.period.statusFilter")}：${statusLabel(task)}`,
          `${t("module_perf.period.owner")}：${task.owner_name || ownerRoleLabel(task.owner_role)}`,
        ];
        if (!taskRange(task)) lines.push(t("module_perf.period.unscheduled"));
        else if (taskRange(task)?.invalid) lines.push(t("module_perf.period.invalidDate"));
        return lines.join("<br/>");
      },
    },
    xAxis: {
      type: "time",
      position: "top",
      min,
      max,
      axisLine: { show: false },
      axisTick: { show: false },
      splitLine: {
        show: true,
        lineStyle: { color: token("--el-border-color-lighter"), type: "dashed" },
      },
      axisLabel: {
        color: secondary,
        fontSize: 11,
        hideOverlap: true,
        formatter: (value: number) => {
          const date = new Date(value);
          const month = date.getMonth() + 1;
          if (spanDays > 300) return `${date.getFullYear()}-${month}`;
          return `${month}${t("module_perf.period.monthUnit")}`;
        },
      },
    },
    yAxis: {
      type: "category",
      inverse: true,
      data: rows.map((row) => row.label),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: {
        fontSize: 12,
        width: 160,
        overflow: "truncate",
        color: (value?: string | number, index?: number) =>
          rows[index ?? -1]?.kind === "group" ? textColor : secondary,
      },
    },
    dataZoom: [
      {
        type: "inside",
        xAxisIndex: 0,
        filterMode: "none",
        start: zoom.start,
        end: zoom.end,
        zoomOnMouseWheel: false,
        moveOnMouseMove: true,
      },
      {
        type: "slider",
        xAxisIndex: 0,
        filterMode: "none",
        start: zoom.start,
        end: zoom.end,
        height: 16,
        bottom: 4,
        showDetail: false,
        brushSelect: false,
        borderColor: "transparent",
        backgroundColor: "transparent",
        fillerColor: token("--el-color-primary") + "22",
        handleStyle: { color: token("--el-border-color-lighter"), borderColor: "transparent" },
        dataBackground: {
          lineStyle: { opacity: 0, color: "transparent" },
          areaStyle: { opacity: 0, color: "transparent" },
        },
      },
    ],
    series: [
      {
        name: t("module_perf.period.scheduleTitle"),
        type: "custom",
        silent: true,
        z: 1,
        data: bandData,
        encode: { x: [1, 2], y: 0 },
        renderItem: (params, api) => {
          const { row, index } = rowOfItem(params);
          const coordSys = params.coordSys as unknown as { x: number; width: number };
          const bandHeight = rowHeightOf(api);
          const y = rowCenterOf(api, index) - bandHeight / 2;
          return {
            type: "group",
            children: [
              {
                type: "rect",
                shape: { x: coordSys.x, y, width: coordSys.width, height: bandHeight },
                style: { fill: token("--el-fill-color-light") },
              },
              {
                type: "text",
                style: {
                  text: row.label,
                  x: coordSys.x + 8,
                  y: y + bandHeight / 2,
                  verticalAlign: "middle",
                  fill: textColor,
                  fontSize: 12,
                  fontWeight: 600,
                },
              },
            ],
          };
        },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: token("--el-color-danger"), type: "dashed", width: 1, opacity: 0.7 },
          label: {
            formatter: t("module_perf.period.today"),
            position: "insideEndTop",
            fontSize: 11,
            color: token("--el-color-danger"),
          },
          data: [{ xAxis: today }],
        },
        markArea:
          periodStart !== undefined && periodEnd !== undefined
            ? {
                silent: true,
                itemStyle: { color: token("--el-fill-color-lighter"), opacity: 0.55 },
                data: [[{ xAxis: periodStart }, { xAxis: periodEnd }]],
              }
            : undefined,
      },
      {
        name: t("module_perf.period.scheduleTitle"),
        type: "custom",
        z: 3,
        data: taskData,
        encode: { x: [1, 2], y: 0 },
        renderItem: (params, api) => {
          const { row, index } = rowOfItem(params);
          const task = row.task!;
          const barHeight = Math.min(14, rowHeightOf(api) * 0.5);
          const y = rowCenterOf(api, index) - barHeight / 2;
          const coordSys = params.coordSys as unknown as { x: number };
          const range = taskRange(task);
          const color = task.is_overdue
            ? token("--el-color-danger")
            : task.status === "completed"
              ? token("--el-color-success")
              : task.status === "in_progress"
                ? token("--el-color-warning")
                : token("--el-color-info");

          if (!range) {
            // 未排期：不给假日期，用虚线占位并标注
            return {
              type: "group",
              children: [
                {
                  type: "rect",
                  shape: { x: coordSys.x + 6, y, width: 96, height: barHeight, r: barHeight / 2 },
                  style: {
                    fill: "transparent",
                    stroke: secondary,
                    lineDash: [3, 3],
                    lineWidth: 1,
                  },
                },
                {
                  type: "text",
                  style: {
                    text: t("module_perf.period.unscheduled"),
                    x: coordSys.x + 14,
                    y: y + barHeight / 2,
                    verticalAlign: "middle",
                    fill: secondary,
                    fontSize: 11,
                  },
                },
              ],
            };
          }

          const startX = (api.coord([range.start, index]) as number[])[0] ?? 0;
          const endX = (api.coord([range.end, index]) as number[])[0] ?? startX;
          return {
            type: "rect",
            shape: {
              x: startX,
              y,
              width: Math.max(3, endX - startX),
              height: barHeight,
              r: barHeight / 2,
            },
            style: {
              fill: color,
              opacity: range.invalid ? 0.45 : 1,
              stroke: range.invalid ? token("--el-color-danger") : "transparent",
              lineDash: range.invalid ? [3, 2] : undefined,
              lineWidth: range.invalid ? 1 : 0,
            },
          };
        },
      },
    ],
  };
});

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
