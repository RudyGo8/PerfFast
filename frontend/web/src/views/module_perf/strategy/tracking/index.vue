<!--
  季度跟踪：年度 / 季度 / 承接部门筛选 + 行内批量编辑。
  保存按「一级策略 + 周期 + 季度」批量 UPSERT，只提交实际修改的行；
  每行可查看历史版本字段差异，并维护下属二级策略与 P3 正式战略指标的关联。
  文本单元格默认只展示纯文本，点击后才渲染输入框；历史与指标关联弹窗按需异步加载。
-->
<template>
  <div class="fa-full-height">
    <FaCard compact class="shrink-0">
      <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div class="flex items-center gap-2">
          <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
            t("module_perf.strategy.tracking.yearLabel")
          }}</span>
          <ElSelect
            v-model="period"
            class="shrink-0"
            style="width: 150px"
            :placeholder="t('module_perf.strategy.tracking.periodPlaceholder')"
            :loading="periodsLoading"
          >
            <ElOption v-for="item in periods" :key="item" :value="item" :label="item" />
          </ElSelect>
        </div>
        <ElTabs v-model="activeQuarter" class="strategy-quarter-tabs">
          <ElTabPane
            v-for="quarter in QUARTERS"
            :key="quarter"
            :label="t(`module_perf.strategy.tracking.${quarter}`)"
            :name="quarter"
          />
        </ElTabs>
        <div class="flex items-center gap-2">
          <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
            t("module_perf.strategy.tracking.dept")
          }}</span>
          <ElSelect
            v-model="deptId"
            class="shrink-0"
            style="width: 190px"
            clearable
            filterable
            :placeholder="t('module_perf.strategy.tracking.allDepts')"
            :loading="deptOptionsLoading"
          >
            <ElOption
              v-for="item in deptOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </div>
        <ElButton
          v-if="checkPerm('module_perf:review:query')"
          plain
          :icon="DataAnalysis"
          @click="insightVisible = true"
        >
          {{ t("module_perf.insightAi.open") }}
        </ElButton>
        <span v-if="dirtyRows.length" class="ml-auto text-sm text-(--el-color-warning)">
          {{ t("module_perf.strategy.tracking.dirty", { count: dirtyRows.length }) }}
        </span>
      </div>
    </FaCard>

    <template v-if="period && !pageError && !tableError">
      <div class="mt-3 flex shrink-0 flex-wrap items-stretch gap-(--fa-card-gap)">
        <div class="tracking-stats">
          <FaStatsCard
            v-for="item in trackingStats"
            :key="item.key"
            layout="kpi"
            compact
            :title="item.label"
            :value="item.value"
            :description="item.desc"
            :tone="item.tone"
            :icon="item.icon"
          />
        </div>
        <ElButton
          class="tracking-stats-toggle"
          :aria-expanded="showProgressChart"
          @click="showProgressChart = !showProgressChart"
        >
          {{ t("module_perf.strategy.tracking.progressBreakdown") }}
        </ElButton>
      </div>
      <FaChartCard
        v-if="showProgressChart"
        class="mt-3 shrink-0"
        :title="t('module_perf.strategy.tracking.progressBreakdown')"
        :description="t('module_perf.strategy.tracking.currentPageStats')"
        :loading="loading"
        :empty="recordedCount === 0"
        compact
        min-height="48px"
      >
        <ul class="tracking-progress-grid">
          <li v-for="grade in progressBreakdown" :key="grade.key">
            <span class="fa-stat-label">{{ grade.label }}</span>
            <strong class="tabular-nums">{{ grade.count }}</strong>
            <ElProgress
              :percentage="(grade.count / recordedCount) * 100"
              :show-text="false"
              :stroke-width="6"
              :aria-label="grade.label"
              color="var(--brand-nav-color)"
            />
          </li>
        </ul>
      </FaChartCard>
    </template>

    <!-- 周期加载失败 / 列表加载失败 -->
    <ElCard v-if="pageError || tableError" class="fa-card-xs mt-3" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.common.errorTitle')"
        :sub-title="pageError || tableError?.message"
      >
        <template #extra>
          <ElButton type="primary" @click="retry">{{ t("module_perf.common.retry") }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <!-- 真实空数据：跟踪表里没有任何周期 -->
    <ElCard v-else-if="!periodsLoading && !periods.length" class="fa-card-xs mt-3" shadow="hover">
      <ElEmpty :image-size="120" :description="t('module_perf.strategy.tracking.emptyPeriod')" />
    </ElCard>

    <!-- 首屏直接渲染表格骨架：避免「空周期」卡片与表格卡片之间的布局跳动 -->
    <ElCard v-else class="fa-table-card mt-3">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,columns,settings"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <ElButton
              v-if="
                canEdit &&
                (hasAuth('module_perf:strategy:maintain') || rows.some((row) => row.editable))
              "
              type="primary"
              :icon="Check"
              :loading="saving"
              :disabled="!dirtyRows.length"
              :title="t('module_perf.strategy.tracking.saveHint')"
              @click="handleSave"
            >
              {{
                saving
                  ? t("module_perf.strategy.tracking.saving")
                  : t("module_perf.strategy.tracking.save")
              }}
            </ElButton>
            <ElButton
              v-if="canEdit"
              :icon="RefreshLeft"
              :disabled="!dirtyRows.length || saving"
              @click="resetRows"
            >
              {{ t("module_perf.strategy.tracking.reset") }}
            </ElButton>
            <ElDropdown
              v-if="canEdit && editableSelected.length"
              trigger="click"
              @command="applyBatchGrade"
            >
              <ElButton :icon="ArrowDown">
                {{ t("module_perf.strategy.tracking.batchGrade") }}
              </ElButton>
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem v-for="grade in PROGRESS_GRADES" :key="grade" :command="grade">
                    {{ t(`module_perf.strategy.status.${grade}`) }}
                  </ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
            <ElDropdown
              v-if="canEdit && editableSelected.length"
              trigger="click"
              @command="applyBatchRisk"
            >
              <ElButton :icon="ArrowDown">
                {{ t("module_perf.strategy.tracking.batchRisk") }}
              </ElButton>
              <template #dropdown>
                <ElDropdownMenu>
                  <ElDropdownItem v-for="risk in RISK_STATUSES" :key="risk" :command="risk">
                    {{ t(`module_perf.strategy.risk.${risk}`) }}
                  </ElDropdownItem>
                </ElDropdownMenu>
              </template>
            </ElDropdown>
            <ElTag v-if="editableSelected.length" type="info" effect="plain">
              {{
                t("module_perf.strategy.tracking.batchSelected", {
                  count: editableSelected.length,
                })
              }}
            </ElTag>
          </div>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading || periodsLoading"
        row-key="strategy_l1_id"
        :data="rows"
        :columns="columns"
        :pagination="pagination"
        :empty-text="t('module_perf.strategy.tracking.empty')"
        @selection-change="onSelectionChange"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      >
        <!-- 可编辑单元格走列 formatter（稳定的渲染出口）：表格重渲染时只更新 props，不会重建正在编辑的输入框 -->
        <template #index_association="{ row }">
          <ElButton link type="primary" :disabled="!row.level2_count" @click="openAssociation(row)">
            {{
              row.level2_count
                ? `${row.index_bound_count}/${row.level2_count}`
                : t("module_perf.strategy.tracking.associationUnbound")
            }}
          </ElButton>
        </template>
        <template #updated_time="{ row }">
          <div>{{ row.updated_time || "—" }}</div>
          <div v-if="row.updated_by_name" class="text-xs text-(--el-text-color-secondary)">
            {{ row.updated_by_name }}
          </div>
        </template>
        <template #recorded="{ row }">
          <ElTag :type="row.recorded ? 'success' : 'info'" effect="light" size="small">
            {{
              row.recorded
                ? t("module_perf.strategy.tracking.recordedYes")
                : t("module_perf.strategy.tracking.recordedNo")
            }}
          </ElTag>
        </template>
        <template #actions="{ row }">
          <ElButton link type="primary" :disabled="!row.recorded" @click="openHistory(row)">
            {{ t("module_perf.strategy.tracking.history") }}
          </ElButton>
        </template>
      </FaTable>
    </ElCard>

    <!-- 历史与指标关联弹窗按需异步加载：首次打开时才下载并挂载 -->
    <PerfStrategyTrackingHistory v-if="historyMounted" ref="historyRef" />
    <PerfStrategyIndexAssociation
      v-if="associationMounted"
      ref="associationRef"
      @saved="onAssociationSaved"
    />

    <PerfInsightAiDrawer v-model="insightVisible" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfQuarterlyTracking",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategyTrackingItem,
  type PerfStrategyTrackingSaveItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { ArrowDown, Check, DataAnalysis, RefreshLeft } from "@element-plus/icons-vue";
import { HttpError } from "@utils";
import { ElMessage, ElMessageBox, ElResult, ElTag } from "element-plus";
import { h } from "vue";
import { onBeforeRouteLeave } from "vue-router";
import PerfStrategyTrackingCell from "../components/strategy-tracking-cell.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { percentage } from "@/views/dashboard/home/workbench";
import { checkPerm } from "@/utils/checkPerm";

/** 弹窗组件按需加载：先 await 加载器再挂载，保证 open 调用时 ref 已就绪 */
const loadHistory = () => import("../components/strategy-tracking-history.vue");
const loadAssociation = () => import("../components/strategy-index-association.vue");
const PerfStrategyTrackingHistory = defineAsyncComponent(loadHistory);
const PerfStrategyIndexAssociation = defineAsyncComponent(loadAssociation);

/** 行内文本字段：编辑即写回行对象，并增量刷新该行的脏标记 */
type TrackingTextField =
  | "quarterly_target"
  | "quarterly_actual"
  | "risk_description"
  | "milestone_note";

const { t } = useI18n();
const { hasAuth } = useAuth();
const canEdit = computed(() => hasAuth("module_perf:strategy:edit"));

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4", "year"];
const PROGRESS_GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
const RISK_STATUSES: PerfStrategyRiskStatus[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];
/** 与后端 `PROGRESS_GRADE_PERCENT` 一致；改档位时同步百分比（旧前端行为） */
const PROGRESS_PERCENT: Record<PerfStrategyProgressGrade, number> = {
  not_started: 0,
  planning: 15,
  mid_execution: 35,
  steady_progress: 60,
  final_stage: 85,
  completed: 100,
  exceeded: 110,
};
const gradeOptions = computed(() =>
  PROGRESS_GRADES.map((grade) => ({
    value: grade,
    label: t(`module_perf.strategy.status.${grade}`),
  }))
);
const riskOptions = computed(() =>
  RISK_STATUSES.map((risk) => ({ value: risk, label: t(`module_perf.strategy.risk.${risk}`) }))
);

const periods = ref<string[]>([]);
/** 初始即为加载中：首帧直接进入表格骨架，不先渲染空周期卡片 */
const periodsLoading = ref(true);
const deptOptions = ref<PerfStrategyDeptOption[]>([]);
const deptOptionsLoading = ref(false);
const period = ref("");
const insightVisible = ref(false);
const activeQuarter = ref<PerfTrackingQuarter | "">("");
const deptId = ref<number | "">("");
const pageError = ref<string>();
const saving = ref(false);
const rows = ref<PerfStrategyTrackingItem[]>([]);
const snapshot = ref<Record<number, string>>({});
/** 增量脏标记：只有被编辑的行才重算签名，避免每次按键对全表做 JSON.stringify */
const dirtyIds = ref(new Set<number>());
const selectedRows = ref<PerfStrategyTrackingItem[]>([]);
const historyMounted = ref(false);
const associationMounted = ref(false);
const historyRef = ref<{ open: (row: PerfStrategyTrackingItem) => void } | null>(null);
const associationRef = ref<{ open: (row: PerfStrategyTrackingItem) => void } | null>(null);

/** 首次请求未带季度，后端回落后同步 Tab，避免触发二次请求 */
let syncingQuarter = false;
/** 初始化 & 取消筛选回滚期间不触发查询 */
let ready = false;
let reverting = false;

/** 可编辑单元格的 VNode 渲染器：走列 formatter，表格重渲染时只更新 props、不重建组件 */
function textCell(field: TrackingTextField, placeholderKey: string) {
  return (row: PerfStrategyTrackingItem) =>
    h(PerfStrategyTrackingCell, {
      modelValue: row[field],
      disabled: !row.editable,
      placeholder: t(`module_perf.strategy.tracking.${placeholderKey}`),
      "onUpdate:modelValue": (value: string | number) => onCellInput(row, field, value),
      onDraft: () => markDraft(row),
    });
}

function selectCell(
  row: PerfStrategyTrackingItem,
  field: "progress_grade" | "risk_status",
  options: { value: string; label: string }[],
  className?: string
) {
  return h(PerfStrategyTrackingCell, {
    class: className,
    modelValue: row[field],
    options,
    disabled: !row.editable,
    "onUpdate:modelValue": (value: string | number) => onSelectChange(row, field, value),
  });
}

function fetchTracking(params: { page_no?: number; page_size?: number }) {
  return PerfStrategyAPI.listTracking({
    page_no: Number(params.page_no ?? 1),
    page_size: Number(params.page_size ?? 20),
    period: period.value,
    quarter: activeQuarter.value || undefined,
    dept_id: deptId.value === "" ? undefined : deptId.value,
  });
}

const {
  columns,
  columnChecks,
  data,
  loading,
  error: tableError,
  pagination,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  getData,
} = useTable({
  core: {
    apiFn: fetchTracking,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: false,
    columnsFactory: () => [
      {
        type: "selection",
        width: 46,
        fixed: "left",
        selectable: (row: PerfStrategyTrackingItem) => row.editable,
      },
      {
        prop: "strategy_l1_name",
        label: t("module_perf.strategy.tracking.objective"),
        minWidth: 230,
        fixed: "left",
        showOverflowTooltip: true,
      },
      {
        prop: "strategy_name",
        label: t("module_perf.strategy.tracking.strategy"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfStrategyTrackingItem) => row.strategy_name ?? "—",
      },
      {
        prop: "owner_name",
        label: t("module_perf.strategy.tracking.owner"),
        width: 100,
        formatter: (row: PerfStrategyTrackingItem) => row.owner_name ?? "—",
      },
      {
        prop: "strategy_target",
        label: t("module_perf.strategy.tracking.annualTarget"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfStrategyTrackingItem) => row.strategy_target ?? "—",
      },
      {
        prop: "quarterly_target",
        label: t("module_perf.strategy.tracking.quarterlyTarget"),
        minWidth: 210,
        formatter: textCell("quarterly_target", "targetPlaceholder"),
      },
      {
        prop: "quarterly_actual",
        label: t("module_perf.strategy.tracking.quarterlyActual"),
        minWidth: 210,
        formatter: textCell("quarterly_actual", "actualPlaceholder"),
      },
      {
        prop: "progress_grade",
        label: t("module_perf.strategy.tracking.progressGrade"),
        width: 150,
        formatter: (row: PerfStrategyTrackingItem) =>
          selectCell(row, "progress_grade", gradeOptions.value),
      },
      {
        prop: "progress_percent",
        label: t("module_perf.strategy.tracking.progressPercent"),
        width: 96,
        formatter: (row: PerfStrategyTrackingItem) => `${row.progress_percent}%`,
      },
      {
        prop: "risk_status",
        label: t("module_perf.strategy.tracking.riskStatus"),
        width: 130,
        formatter: (row: PerfStrategyTrackingItem) =>
          h("div", { class: "flex items-center gap-1" }, [
            row.recorded
              ? null
              : h(ElTag, { size: "small", type: "info", effect: "plain", class: "shrink-0" }, () =>
                  t("module_perf.strategy.tracking.recordedNo")
                ),
            selectCell(row, "risk_status", riskOptions.value, "min-w-0 flex-1"),
          ]),
      },
      {
        prop: "risk_description",
        label: t("module_perf.strategy.tracking.riskDescription"),
        minWidth: 200,
        formatter: textCell("risk_description", "riskPlaceholder"),
      },
      {
        prop: "milestone_note",
        label: t("module_perf.strategy.tracking.milestone"),
        minWidth: 200,
        formatter: textCell("milestone_note", "milestonePlaceholder"),
      },
      {
        prop: "index_association",
        label: t("module_perf.strategy.tracking.indexAssociation"),
        width: 120,
        useSlot: true,
      },
      {
        prop: "recorded",
        label: t("module_perf.strategy.tracking.recorded"),
        width: 100,
        useSlot: true,
      },
      {
        prop: "updated_time",
        label: t("module_perf.strategy.tracking.updatedTime"),
        width: 170,
        useSlot: true,
      },
      {
        prop: "actions",
        label: t("module_perf.strategy.tracking.history"),
        width: 80,
        fixed: "right",
        useSlot: true,
      },
    ],
  },
  hooks: {
    onSuccess: (items) => {
      rows.value = items.map((item) => ({ ...item }));
      snapshot.value = Object.fromEntries(
        rows.value.map((row) => [row.strategy_l1_id, rowSignature(row)])
      );
      dirtyIds.value.clear();
      selectedRows.value = [];
      if (!activeQuarter.value && items.length) {
        // 后端默认季度与仪表盘一致；同步只更新选中态，不重复请求
        syncingQuarter = true;
        activeQuarter.value = items[0]?.quarter ?? "";
        void nextTick(() => {
          syncingQuarter = false;
        });
      }
    },
  },
});

const total = computed(() => pagination.total);
const showProgressChart = ref(false);
const progressCounts = computed(() => {
  const counts = new Map<PerfStrategyProgressGrade, number>();
  for (const row of data.value) {
    if (row.recorded) counts.set(row.progress_grade, (counts.get(row.progress_grade) ?? 0) + 1);
  }
  return counts;
});
const recordedCount = computed(() =>
  [...progressCounts.value.values()].reduce((sum, count) => sum + count, 0)
);
const trackingStats = computed(() => [
  {
    key: "total",
    label: t("module_perf.strategy.tracking.filteredTotal"),
    value: loading.value ? null : total.value,
    desc: t("module_perf.strategy.tracking.currentPageStats"),
    tone: "primary" as const,
    icon: "ri:list-check-2",
  },
  {
    key: "reported",
    label: t("module_perf.strategy.tracking.reportedOnPage"),
    value: loading.value ? null : recordedCount.value,
    desc: percentage(recordedCount.value, total.value),
    tone: "success" as const,
    icon: "ri:checkbox-circle-line",
  },
]);
const progressBreakdown = computed(() =>
  gradeOptions.value.map((grade) => ({
    key: grade.value,
    label: grade.label,
    count: progressCounts.value.get(grade.value) ?? 0,
  }))
);
const editableSelected = computed(() => selectedRows.value.filter((row) => row.editable));

function rowSignature(row: PerfStrategyTrackingItem) {
  return JSON.stringify({
    quarterly_target: row.quarterly_target ?? "",
    quarterly_actual: row.quarterly_actual ?? "",
    progress_grade: row.progress_grade,
    progress_percent: row.progress_percent,
    risk_status: row.risk_status,
    risk_description: row.risk_description ?? "",
    milestone_note: row.milestone_note ?? "",
  });
}

/** 重新判定单行是否相对快照有改动（只影响该行的脏标记） */
function refreshDirty(row: PerfStrategyTrackingItem) {
  const id = row.strategy_l1_id;
  if (snapshot.value[id] === rowSignature(row)) dirtyIds.value.delete(id);
  else dirtyIds.value.add(id);
}

const dirtyRows = computed(() =>
  rows.value.filter((row) => dirtyIds.value.has(row.strategy_l1_id))
);

/** 文本草稿变化：行字段尚未写回，先把该行标记为未保存（保存 / 离开前失焦会提交草稿） */
function markDraft(row: PerfStrategyTrackingItem) {
  dirtyIds.value.add(row.strategy_l1_id);
}

function onCellInput(
  row: PerfStrategyTrackingItem,
  field: TrackingTextField,
  value: string | number
) {
  row[field] = String(value);
  refreshDirty(row);
}

function onSelectChange(
  row: PerfStrategyTrackingItem,
  field: "progress_grade" | "risk_status",
  value: string | number
) {
  if (field === "progress_grade") {
    row.progress_grade = value as PerfStrategyProgressGrade;
    row.progress_percent = PROGRESS_PERCENT[row.progress_grade] ?? 0;
  } else {
    row.risk_status = value as PerfStrategyRiskStatus;
  }
  refreshDirty(row);
}

function onSelectionChange(selection: PerfStrategyTrackingItem[]) {
  selectedRows.value = selection;
}

function applyBatchGrade(grade: PerfStrategyProgressGrade) {
  for (const row of editableSelected.value) {
    row.progress_grade = grade;
    row.progress_percent = PROGRESS_PERCENT[grade] ?? 0;
    refreshDirty(row);
  }
  ElMessage.success(
    t("module_perf.strategy.tracking.batchApplied", { count: editableSelected.value.length })
  );
}

function applyBatchRisk(risk: PerfStrategyRiskStatus) {
  for (const row of editableSelected.value) {
    row.risk_status = risk;
    refreshDirty(row);
  }
  ElMessage.success(
    t("module_perf.strategy.tracking.batchApplied", { count: editableSelected.value.length })
  );
}

function resetRows() {
  rows.value = data.value.map((item) => ({ ...item }));
  dirtyIds.value.clear();
  selectedRows.value = [];
}

async function loadPeriods() {
  periodsLoading.value = true;
  pageError.value = undefined;
  try {
    const res = await PerfStrategyAPI.getTrackingPeriods();
    periods.value = res.data.data ?? [];
    period.value = periods.value[0] ?? "";
  } catch (err) {
    pageError.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    periodsLoading.value = false;
  }
}

async function loadDeptOptions() {
  deptOptionsLoading.value = true;
  try {
    const res = await PerfStrategyAPI.getDeptOptions();
    deptOptions.value = res.data.data ?? [];
  } catch {
    // 部门筛选不可用不阻塞跟踪列表；接口层已提示错误
  } finally {
    deptOptionsLoading.value = false;
  }
}

function toSaveItem(row: PerfStrategyTrackingItem): PerfStrategyTrackingSaveItem {
  return {
    strategy_l1_id: row.strategy_l1_id,
    expected_revision: row.revision ?? 0,
    period: row.period,
    quarter: row.quarter,
    quarterly_target: row.quarterly_target ?? null,
    quarterly_actual: row.quarterly_actual ?? null,
    progress_grade: row.progress_grade,
    progress_percent: row.progress_percent,
    risk_status: row.risk_status,
    risk_description: row.risk_description ?? null,
    milestone_note: row.milestone_note ?? null,
    dept_id: row.dept_id ?? null,
  };
}

async function handleSave() {
  if (!dirtyRows.value.length) return;
  saving.value = true;
  try {
    const items = dirtyRows.value.map(toSaveItem);
    const res = await PerfStrategyAPI.saveTracking(items);
    ElMessage.success(
      t("module_perf.strategy.tracking.saved", {
        count: res.data.data?.saved_count ?? items.length,
      })
    );
    await refreshData();
  } catch (err) {
    if (err instanceof HttpError && err.code === 409) {
      await handleConflict();
    } else if (!(err instanceof HttpError)) {
      ElMessage.error(err instanceof Error ? err.message : t("module_perf.common.errorDesc"));
    }
  } finally {
    saving.value = false;
  }
}

/** 并发版本冲突：不静默覆盖，给用户「刷新最新」或「保留编辑」的选择 */
async function handleConflict() {
  try {
    await ElMessageBox.confirm(
      t("module_perf.strategy.tracking.conflictMessage"),
      t("module_perf.strategy.tracking.conflictTitle"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.strategy.tracking.conflictRefresh"),
        cancelButtonText: t("module_perf.strategy.tracking.conflictKeep"),
      }
    );
    await refreshData();
  } catch {
    // 保留当前编辑，用户可自行复制后刷新
  }
}

async function openHistory(row: PerfStrategyTrackingItem) {
  if (!historyMounted.value) {
    historyMounted.value = true;
    await loadHistory();
  }
  await nextTick();
  historyRef.value?.open(row);
}

async function openAssociation(row: PerfStrategyTrackingItem) {
  if (dirtyRows.value.length) {
    ElMessage.warning(
      t("module_perf.strategy.tracking.associationDirtyBlock", { count: dirtyRows.value.length })
    );
    return;
  }
  if (!associationMounted.value) {
    associationMounted.value = true;
    await loadAssociation();
  }
  await nextTick();
  associationRef.value?.open(row);
}

async function onAssociationSaved() {
  await refreshData();
}

async function confirmDiscard() {
  try {
    await ElMessageBox.confirm(
      t("module_perf.strategy.tracking.unsavedMessage", { count: dirtyRows.value.length }),
      t("module_perf.strategy.tracking.unsavedTitle"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.strategy.tracking.discard"),
        cancelButtonText: t("module_perf.strategy.tracking.keepEditing"),
      }
    );
    return true;
  } catch {
    return false;
  }
}

async function retry() {
  pageError.value = undefined;
  if (!periods.value.length) await loadPeriods();
  if (period.value) await getData();
}

watch([period, activeQuarter, deptId], async ([newPeriod], [oldPeriod, oldQuarter, oldDept]) => {
  if (!ready || syncingQuarter || reverting) return;
  if (!newPeriod) return;
  if (dirtyRows.value.length && !(await confirmDiscard())) {
    reverting = true;
    period.value = oldPeriod;
    activeQuarter.value = oldQuarter;
    deptId.value = oldDept;
    await nextTick();
    reverting = false;
    return;
  }
  await getData();
});

function hasDirty() {
  return dirtyRows.value.length > 0;
}

function beforeUnload(event: BeforeUnloadEvent) {
  if (!hasDirty()) return;
  event.preventDefault();
  event.returnValue = "";
}

onBeforeRouteLeave(async () => {
  if (!hasDirty()) return true;
  if (!(await confirmDiscard())) return false;
  // KeepAlive 会保留组件状态，确认放弃后要真正丢弃本地修改，避免返回时又出现脏数据
  resetRows();
  return true;
});

onMounted(async () => {
  window.addEventListener("beforeunload", beforeUnload);
  // 部门选项与列表互不依赖：并行加载，列表只等周期，不再被选项阻塞
  void loadDeptOptions();
  await loadPeriods();
  ready = true;
  if (period.value) await getData();
});

onActivated(() => window.addEventListener("beforeunload", beforeUnload));
onDeactivated(() => window.removeEventListener("beforeunload", beforeUnload));
onBeforeUnmount(() => window.removeEventListener("beforeunload", beforeUnload));
</script>

<style scoped>
.tracking-stats {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  min-width: 0;
}

.tracking-stats-toggle {
  align-self: center;
}

.tracking-progress-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 150px), 1fr));
  gap: var(--fa-card-gap);
  padding: 0;
  margin: 0;
  list-style: none;
}

.tracking-progress-grid li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px 8px;
}

.tracking-progress-grid :deep(.el-progress) {
  grid-column: 1 / -1;
}

.strategy-quarter-tabs :deep(.el-tabs__header) {
  margin: 0;
}

.strategy-quarter-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}
</style>
