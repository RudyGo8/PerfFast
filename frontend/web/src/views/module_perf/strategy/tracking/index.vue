<!-- 季度跟踪：按真实周期 + 季度编辑一级策略的季度目标、达成情况、进度与风险 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
        <div class="flex items-center gap-2">
          <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
            t("module_perf.strategy.tracking.period")
          }}</span>
          <ElSelect
            v-model="period"
            class="shrink-0"
            style="width: 170px"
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
        <span v-if="dirtyRows.length" class="ml-auto text-sm text-(--el-color-warning)">
          {{ t("module_perf.strategy.tracking.dirty", { count: dirtyRows.length }) }}
        </span>
      </div>
    </ElCard>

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

    <ElCard v-else v-loading="periodsLoading" class="fa-table-card mt-3">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,columns,settings"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <ElButton
              v-hasPerm="'module_perf:strategy:maintain'"
              type="primary"
              :icon="Check"
              :loading="saving"
              :disabled="!dirtyRows.length"
              @click="handleSave"
            >
              {{
                saving
                  ? t("module_perf.strategy.tracking.saving")
                  : t("module_perf.strategy.tracking.save")
              }}
            </ElButton>
            <ElButton
              :icon="RefreshLeft"
              :disabled="!dirtyRows.length || saving"
              @click="resetRows"
            >
              {{ t("module_perf.strategy.tracking.reset") }}
            </ElButton>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.strategy.tracking.total", { total }) }}
            </span>
          </div>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading"
        row-key="strategy_l1_id"
        :data="rows"
        :columns="columns"
        :pagination="pagination"
        :empty-text="t('module_perf.strategy.tracking.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      >
        <template #quarterly_target="{ row }">
          <ElInput
            v-model="row.quarterly_target"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            :disabled="!row.editable"
            :placeholder="t('module_perf.strategy.tracking.targetPlaceholder')"
          />
        </template>
        <template #quarterly_actual="{ row }">
          <ElInput
            v-model="row.quarterly_actual"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            :disabled="!row.editable"
            :placeholder="t('module_perf.strategy.tracking.actualPlaceholder')"
          />
        </template>
        <template #progress_grade="{ row }">
          <ElSelect
            v-model="row.progress_grade"
            :disabled="!row.editable"
            class="w-full"
            @change="onGradeChange(row)"
          >
            <ElOption
              v-for="grade in PROGRESS_GRADES"
              :key="grade"
              :value="grade"
              :label="t(`module_perf.strategy.status.${grade}`)"
            />
          </ElSelect>
        </template>
        <template #risk_status="{ row }">
          <ElSelect v-model="row.risk_status" :disabled="!row.editable" class="w-full">
            <ElOption
              v-for="risk in RISK_STATUSES"
              :key="risk"
              :value="risk"
              :label="t(`module_perf.strategy.risk.${risk}`)"
            />
          </ElSelect>
        </template>
        <template #risk_description="{ row }">
          <ElInput
            v-model="row.risk_description"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            :disabled="!row.editable"
            :placeholder="t('module_perf.strategy.tracking.riskPlaceholder')"
          />
        </template>
        <template #milestone_note="{ row }">
          <ElInput
            v-model="row.milestone_note"
            type="textarea"
            :autosize="{ minRows: 2, maxRows: 6 }"
            :disabled="!row.editable"
            :placeholder="t('module_perf.strategy.tracking.milestonePlaceholder')"
          />
        </template>
      </FaTable>
    </ElCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfQuarterlyTracking",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategyTrackingItem,
  type PerfStrategyTrackingSaveItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { Check, RefreshLeft } from "@element-plus/icons-vue";
import { ElMessage, ElResult, ElTag } from "element-plus";

const { t } = useI18n();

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

const periods = ref<string[]>([]);
const periodsLoading = ref(false);
const period = ref("");
const activeQuarter = ref<PerfTrackingQuarter>("q1");
const pageError = ref<string>();
const saving = ref(false);
const rows = ref<PerfStrategyTrackingItem[]>([]);
const snapshot = ref<Record<number, string>>({});

function fetchTracking(params: { page_no?: number; page_size?: number }) {
  return PerfStrategyAPI.listTracking({
    page_no: Number(params.page_no ?? 1),
    page_size: Number(params.page_size ?? 100),
    period: period.value,
    quarter: activeQuarter.value,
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
} = useTable({
  core: {
    apiFn: fetchTracking,
    apiParams: { page_no: 1, page_size: 100 },
    immediate: false,
    columnsFactory: () => [
      {
        prop: "strategy_l1_name",
        label: t("module_perf.strategy.tracking.objective"),
        minWidth: 240,
        showOverflowTooltip: true,
      },
      {
        prop: "strategy_name",
        label: t("module_perf.strategy.tracking.strategy"),
        minWidth: 180,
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
        minWidth: 220,
        showOverflowTooltip: true,
        formatter: (row: PerfStrategyTrackingItem) => row.strategy_target ?? "—",
      },
      {
        prop: "quarterly_target",
        label: t("module_perf.strategy.tracking.quarterlyTarget"),
        minWidth: 220,
        useSlot: true,
      },
      {
        prop: "quarterly_actual",
        label: t("module_perf.strategy.tracking.quarterlyActual"),
        minWidth: 220,
        useSlot: true,
      },
      {
        prop: "progress_grade",
        label: t("module_perf.strategy.tracking.progressGrade"),
        width: 150,
        useSlot: true,
      },
      {
        prop: "progress_percent",
        label: t("module_perf.strategy.tracking.progressPercent"),
        width: 100,
        formatter: (row: PerfStrategyTrackingItem) => `${row.progress_percent}%`,
      },
      {
        prop: "risk_status",
        label: t("module_perf.strategy.tracking.riskStatus"),
        width: 140,
        useSlot: true,
      },
      {
        prop: "risk_description",
        label: t("module_perf.strategy.tracking.riskDescription"),
        minWidth: 220,
        useSlot: true,
      },
      {
        prop: "milestone_note",
        label: t("module_perf.strategy.tracking.milestone"),
        minWidth: 220,
        useSlot: true,
      },
      {
        prop: "recorded",
        label: t("module_perf.strategy.tracking.recorded"),
        width: 100,
        formatter: (row: PerfStrategyTrackingItem) =>
          h(
            ElTag,
            { type: row.recorded ? "success" : "info", effect: "light", size: "small" },
            () =>
              row.recorded
                ? t("module_perf.strategy.tracking.recordedYes")
                : t("module_perf.strategy.tracking.recordedNo")
          ),
      },
      {
        prop: "updated_time",
        label: t("module_perf.strategy.tracking.updatedTime"),
        width: 170,
        showOverflowTooltip: true,
        formatter: (row: PerfStrategyTrackingItem) => row.updated_time ?? "—",
      },
    ],
  },
  hooks: {
    onSuccess: (items) => {
      rows.value = items.map((item) => ({ ...item }));
      snapshot.value = Object.fromEntries(
        rows.value.map((row) => [row.strategy_l1_id, rowSignature(row)])
      );
    },
  },
});

const total = computed(() => pagination.total);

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

const dirtyRows = computed(() =>
  rows.value.filter((row) => snapshot.value[row.strategy_l1_id] !== rowSignature(row))
);

function onGradeChange(row: PerfStrategyTrackingItem) {
  row.progress_percent = PROGRESS_PERCENT[row.progress_grade] ?? 0;
}

function resetRows() {
  rows.value = data.value.map((item) => ({ ...item }));
}

async function loadPeriods() {
  periodsLoading.value = true;
  pageError.value = undefined;
  try {
    const res = await PerfStrategyAPI.getTrackingPeriods();
    periods.value = res.data.data ?? [];
    const first = periods.value[0];
    if (first) {
      period.value = first;
    }
  } catch (err) {
    pageError.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    periodsLoading.value = false;
  }
}

async function handleSave() {
  if (!dirtyRows.value.length) return;
  saving.value = true;
  try {
    const items: PerfStrategyTrackingSaveItem[] = dirtyRows.value.map((row) => ({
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
    }));
    const res = await PerfStrategyAPI.saveTracking(items);
    ElMessage.success(
      t("module_perf.strategy.tracking.saved", {
        count: res.data.data?.saved_count ?? items.length,
      })
    );
    await refreshData();
  } catch (err) {
    ElMessage.error(err instanceof Error ? err.message : t("module_perf.common.errorDesc"));
  } finally {
    saving.value = false;
  }
}

async function retry() {
  pageError.value = undefined;
  if (!periods.value.length) await loadPeriods();
  else await refreshData();
}

watch(period, () => {
  if (period.value) void refreshData();
});

watch(activeQuarter, () => {
  if (period.value) void refreshData();
});

onMounted(() => {
  void loadPeriods();
});
</script>

<style scoped>
.strategy-quarter-tabs :deep(.el-tabs__header) {
  margin: 0;
}

.strategy-quarter-tabs :deep(.el-tabs__nav-wrap::after) {
  display: none;
}
</style>
