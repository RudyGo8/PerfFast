<!--
  一级策略季度监控（P4.3 1211 文档）：
  「极简页头 + 4 张统计卡 + 年度/季度/主将/风险/关键词筛选 + 9 列台账 + 更新进展弹窗 + 一键导入识别 + 历史对比」。
  主数据（一级策略/所属战略/主将/年度及季度目标）只读，只维护本季度结果；历史年度只读。
-->
<template>
  <div class="strategy-tracking strategy-page fa-full-height">
    <!-- 筛选：年度 / 季度 / 主将 / 风险 / 关键词；导入放列表工具条 -->
    <FaSearchBar
      v-show="showSearchBar"
      v-model="searchForm"
      class="shrink-0"
      :items="searchItems"
      :span="4"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      @search="handleSearch"
      @reset="handleReset"
    >
      <template #actions>
        <ElButton
          v-if="!pageError && (periodsLoading || periods.length)"
          :icon="Download"
          :loading="exporting"
          @click="exportLedger"
        >
          {{ t("module_perf.strategy.tracking.exportAction") }}
        </ElButton>
      </template>
    </FaSearchBar>

    <!-- 4 张统计卡（全量口径） -->
    <div v-if="period && !pageError" class="tracking-stats stats-grid">
      <FaStatsCard
        v-for="card in statCards"
        :key="card.key"
        compact
        :title="card.label"
        :value="card.value"
        :tip="card.key === 'total' ? t('module_perf.strategy.tracking.statTotalTip') : undefined"
        :description="card.desc"
        :tone="card.tone"
        :loading="statsLoading && !trackingStats"
      />
    </div>

    <FaCard v-if="pageError">
      <ElResult icon="error" :title="t('module_perf.common.errorTitle')" :sub-title="pageError">
        <template #extra>
          <ElButton type="primary" @click="retry">{{ t("module_perf.common.retry") }}</ElButton>
        </template>
      </ElResult>
    </FaCard>

    <FaCard v-else-if="!periodsLoading && !periods.length">
      <ElEmpty :image-size="120" :description="t('module_perf.strategy.tracking.emptyPeriod')" />
    </FaCard>

    <FaCard v-else class="fa-table-card">
      <FaTableHeader
        v-model:showSearchBar="showSearchBar"
        layout="search,refresh,fullscreen"
        :loading="loading"
        @refresh="refreshAll"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.strategy.tracking.total", { total: pagination.total }) }}
            </span>
            <ElButton v-if="canWrite" type="primary" :icon="Upload" @click="openImport">
              {{ t("module_perf.strategy.tracking.importTitle") }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading || periodsLoading"
        row-key="strategy_l1_id"
        :data="rows"
        :columns="ledgerColumns"
        :pagination="pagination"
        :empty-text="t('module_perf.strategy.tracking.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      >
        <template #actual="{ row }">
          <span
            v-if="row.quarterly_actual?.trim()"
            class="tracking-actual"
            :title="row.quarterly_actual"
          >
            {{ row.quarterly_actual }}
          </span>
          <span v-else class="tracking-muted">
            {{ t("module_perf.strategy.tracking.recordedNo") }}
          </span>
        </template>
        <template #progress="{ row }">
          <span v-if="!row.recorded" class="tracking-muted">
            {{ t("module_perf.strategy.tracking.recordedNo") }}
          </span>
          <span v-else class="tracking-progress">
            <b>{{ t(`module_perf.strategy.status.${row.progress_grade}`) }}</b>
            <span class="tracking-progress__percent">{{ row.progress_percent }}%</span>
          </span>
        </template>
        <template #risk="{ row }">
          <span v-if="!row.recorded" class="tracking-muted">
            {{ t("module_perf.strategy.tracking.recordedNo") }}
          </span>
          <StrategyRiskBadge
            v-else
            :state="row.risk_status"
            :label="t(`module_perf.strategy.risk.${row.risk_status}`)"
          />
        </template>
        <template #actions="{ row }">
          <ElSpace wrap :size="6">
            <ElButton v-if="canWrite && row.editable" link type="primary" @click="openUpdate(row)">
              {{ t("module_perf.strategy.tracking.updateAction") }}
            </ElButton>
            <ElButton link type="primary" @click="openCompare(row)">
              {{ t("module_perf.strategy.tracking.historyCompare") }}
            </ElButton>
          </ElSpace>
        </template>
      </FaTable>
    </FaCard>

    <PerfStrategyTrackingDialog
      ref="updateRef"
      :period="period"
      :quarter="activeQuarter"
      @saved="refreshAll"
    />
    <PerfStrategyTrackingImport
      ref="importRef"
      :rows="allRows"
      :period="period"
      :quarter="activeQuarter"
      @imported="refreshAll"
    />
    <PerfStrategyTrackingCompare ref="compareRef" @history="openHistory" />
    <PerfStrategyTrackingHistory v-if="historyMounted" ref="historyRef" />
  </div>
</template>

<script setup lang="ts">
import "../strategy.scss";
defineOptions({
  name: "ModulePerfQuarterlyTracking",
  inheritAttrs: false,
});

import { computed, defineAsyncComponent, nextTick, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import * as XLSX from "xlsx";
import { ElMessage } from "element-plus";
import { Download, Upload } from "@element-plus/icons-vue";
import PerfStrategyAPI, {
  type PerfStrategyTrackingItem,
  type PerfStrategyTrackingQuery,
  type PerfStrategyTrackingStats,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import FaCard from "@/components/cards/fa-card/index.vue";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { useTable } from "@/hooks/core/useTable";
import StrategyRiskBadge from "../components/strategy-risk-badge.vue";
import PerfStrategyTrackingDialog from "../components/strategy-tracking-dialog.vue";
import PerfStrategyTrackingImport from "../components/strategy-tracking-import.vue";
import PerfStrategyTrackingCompare from "../components/strategy-tracking-compare.vue";

const PerfStrategyTrackingHistory = defineAsyncComponent(
  () => import("../components/strategy-tracking-history.vue")
);

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4"];
const RISK_FILTERS = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
  "not_reported",
] as const;

const { t } = useI18n();
const { hasAuth } = useAuth();

type TrackingQuery = Omit<PerfStrategyTrackingQuery, "page_no" | "page_size">;

const periods = ref<string[]>([]);
const periodsLoading = ref(true);
const showSearchBar = ref(true);
/** 筛选表单（未提交）：只有点「查询」才写入 appliedQuery 并重新取数。 */
const searchForm = ref({
  period: "",
  quarter: "" as PerfTrackingQuarter | "",
  owner_name: "",
  risk_status: "",
  keyword: "",
});
/** 已提交的查询条件：列表、统计卡、导入导出与弹窗都以它为准。 */
const appliedQuery = ref<TrackingQuery>({ period: "" });
const period = computed(() => appliedQuery.value.period);
const activeQuarter = computed(() => appliedQuery.value.quarter ?? "");
const pageError = ref<string>();
const trackingStats = ref<PerfStrategyTrackingStats>();
const statsLoading = ref(false);
const exporting = ref(false);
const historyMounted = ref(false);
const historyRef = ref<{ open: (row: PerfStrategyTrackingItem) => void } | null>(null);
const updateRef = ref<InstanceType<typeof PerfStrategyTrackingDialog> | null>(null);
const importRef = ref<InstanceType<typeof PerfStrategyTrackingImport> | null>(null);
const compareRef = ref<InstanceType<typeof PerfStrategyTrackingCompare> | null>(null);

/** 可写：战略管理角色/管理员，且只能改当期年度；历史归档年度只读。 */
const canWrite = computed(
  () => hasAuth("module_perf:strategy:edit") && !!period.value && period.value === periods.value[0]
);
const quarterLabel = computed(() =>
  activeQuarter.value ? t(`module_perf.strategy.tracking.${activeQuarter.value}`) : "—"
);
const periodOptions = computed(() =>
  periods.value.map((value) => ({
    value,
    label: `${value}（${
      value === periods.value[0]
        ? t("module_perf.strategy.tracking.yearCurrent")
        : t("module_perf.strategy.tracking.yearHistory")
    }）`,
  }))
);
const riskFilterOptions = computed(() =>
  RISK_FILTERS.map((value) => ({
    value,
    label:
      value === "not_reported"
        ? t("module_perf.strategy.tracking.recordedNo")
        : t(`module_perf.strategy.risk.${value}`),
  }))
);

const ownerOptions = ref<string[]>([]);
const allRows = ref<PerfStrategyTrackingItem[]>([]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.strategy.dashboard.year"),
    key: "period",
    type: "select",
    props: {
      placeholder: t("module_perf.strategy.tracking.periodPlaceholder"),
      loading: periodsLoading.value,
      options: periodOptions.value,
    },
    span: 6,
  },
  {
    label: t("module_perf.strategy.dashboard.quarter"),
    key: "quarter",
    type: "select",
    props: {
      placeholder: t("module_perf.strategy.tracking.compareQuarter"),
      clearable: true,
      options: QUARTERS.map((value) => ({
        value,
        label: t(`module_perf.strategy.tracking.${value}`),
      })),
    },
    span: 3,
  },
  {
    label: t("module_perf.strategy.tracking.owner"),
    key: "owner_name",
    type: "select",
    props: {
      placeholder: t("module_perf.strategy.tracking.filterOwner"),
      clearable: true,
      filterable: true,
      options: ownerOptions.value.map((value) => ({ value, label: value })),
    },
    span: 4,
  },
  {
    label: t("module_perf.strategy.tracking.riskStatus"),
    key: "risk_status",
    type: "select",
    props: {
      placeholder: t("module_perf.strategy.tracking.filterRisk"),
      clearable: true,
      options: riskFilterOptions.value,
    },
    span: 4,
  },
  {
    label: t("module_perf.strategy.tracking.keyword"),
    key: "keyword",
    type: "input",
    props: {
      placeholder: t("module_perf.strategy.tracking.keywordPlaceholder"),
      clearable: true,
    },
    span: 7,
  },
]);

function applySearchForm() {
  appliedQuery.value = {
    period: searchForm.value.period,
    quarter: searchForm.value.quarter || undefined,
    owner_name: searchForm.value.owner_name || undefined,
    risk_status: searchForm.value.risk_status || undefined,
    keyword: searchForm.value.keyword.trim() || undefined,
  };
}

function query(): TrackingQuery {
  return appliedQuery.value;
}

function fetchTracking(params: { page_no?: number; page_size?: number }) {
  return PerfStrategyAPI.listTracking({
    ...query(),
    page_no: Number(params.page_no ?? 1),
    page_size: Number(params.page_size ?? 20),
  });
}

const { columns, data, loading, pagination, handleSizeChange, handleCurrentChange, getData } =
  useTable({
    core: {
      apiFn: fetchTracking,
      apiParams: { page_no: 1, page_size: 20 },
      immediate: false,
      columnsFactory: () => [
        {
          prop: "strategy_l1_name",
          className: "tracking-text is-strategy-l1-name",
          label: t("module_perf.strategy.tracking.objective"),
          minWidth: 143,
          fixed: "left",
          showOverflowTooltip: true,
        },
        {
          prop: "strategy_name",
          className: "tracking-text is-strategy-name",
          label: t("module_perf.strategy.tracking.strategy"),
          width: 120,
          showOverflowTooltip: true,
          formatter: (row: PerfStrategyTrackingItem) => row.strategy_name ?? "—",
        },
        {
          prop: "owner_name",
          label: t("module_perf.strategy.tracking.owner"),
          width: 80,
          formatter: (row: PerfStrategyTrackingItem) => row.owner_name ?? "—",
        },
        {
          prop: "strategy_target",
          className: "tracking-text is-strategy-target",
          label: t("module_perf.strategy.tracking.annualTarget"),
          minWidth: 128,
          showOverflowTooltip: true,
          formatter: (row: PerfStrategyTrackingItem) => row.strategy_target ?? "—",
        },
        {
          prop: "quarterly_target",
          className: "tracking-text is-quarterly-target",
          label: t("module_perf.strategy.tracking.quarterlyTarget"),
          minWidth: 128,
          showOverflowTooltip: true,
          formatter: (row: PerfStrategyTrackingItem) => row.quarterly_target ?? "—",
        },
        {
          prop: "quarterly_actual",
          className: "tracking-text is-quarterly-actual",
          label: t("module_perf.strategy.tracking.quarterlyActual"),
          minWidth: 166,

          showOverflowTooltip: true,
          useSlot: true,
          slotName: "actual",
        },
        {
          prop: "progress_grade",
          label: t("module_perf.strategy.tracking.progressGrade"),
          width: 120,
          useSlot: true,
          slotName: "progress",
        },
        {
          prop: "risk_status",
          label: t("module_perf.strategy.tracking.riskEvaluation"),
          width: 100,
          useSlot: true,
          slotName: "risk",
        },
        {
          prop: "actions",
          label: t("module_perf.strategy.tracking.actions"),
          width: 182,
          useSlot: true,
          slotName: "actions",
        },
      ],
    },
    hooks: {
      onSuccess: (items) => {
        // 后端未指定季度时回落到最近填报季度：同步已提交条件与表单，不再触发二次请求。
        if (!appliedQuery.value.quarter && items.length) {
          const quarter = items[0]!.quarter;
          appliedQuery.value = { ...appliedQuery.value, quarter };
          searchForm.value.quarter = quarter;
        }
      },
    },
  });

const ledgerColumns = computed(() =>
  (columns?.value ?? []).map((column) =>
    column.prop === "quarterly_target" && activeQuarter.value
      ? {
          ...column,
          label:
            t("module_perf.strategy.tracking.quarterlyTarget") + " (" + quarterLabel.value + ")",
        }
      : column
  )
);
const rows = computed(() => data.value);

const statCards = computed(() => {
  const stats = trackingStats.value;
  const total = stats?.total ?? 0;
  const rate = (value: number) => (total ? `${Math.round((value / total) * 1000) / 10}%` : "—");
  const normal = (stats?.normal ?? 0) + (stats?.closed ?? 0);
  const risky =
    (stats?.attention ?? 0) + (stats?.warning ?? 0) + (stats?.risk ?? 0) + (stats?.severe ?? 0);
  return [
    {
      key: "total",
      label: t("module_perf.strategy.tracking.statTotal"),
      value: stats?.total ?? null,
      desc: quarterLabel.value,
      tone: "primary" as const,
    },
    {
      key: "recorded",
      label: t("module_perf.strategy.tracking.statReported"),
      value: stats ? `${stats.recorded} / ${total}` : null,
      desc: t("module_perf.strategy.tracking.statRate", {
        rate: rate(stats?.recorded ?? 0),
        count: stats?.pending ?? 0,
      }),
      tone: "success" as const,
    },
    {
      key: "normal",
      label: t("module_perf.strategy.tracking.statNormal"),
      value: stats ? normal : null,
      desc: t("module_perf.strategy.tracking.statNormalDesc", { rate: rate(normal) }),
      tone: "primary" as const,
    },
    {
      key: "risky",
      label: t("module_perf.strategy.tracking.statRisky"),
      value: stats ? risky : null,
      desc: t("module_perf.strategy.tracking.statRiskDesc", {
        attention: stats?.attention ?? 0,
        warning: stats?.warning ?? 0,
        risk: stats?.risk ?? 0,
        severe: stats?.severe ?? 0,
      }),
      tone: "warning" as const,
    },
  ];
});

async function loadStats() {
  if (!period.value) return;
  statsLoading.value = true;
  try {
    const res = await PerfStrategyAPI.getTrackingStats(query());
    trackingStats.value = res.data.data;
  } catch {
    trackingStats.value = undefined;
  } finally {
    statsLoading.value = false;
  }
}

async function loadOwnerOptions() {
  try {
    const res = await PerfStrategyAPI.getFilterOptions();
    ownerOptions.value = res.data.data?.level1_owners ?? [];
  } catch {
    ownerOptions.value = [];
  }
}

/** 导入匹配与导出需要全量行，不受当前分页限制；接口单页上限 100，按 has_next 翻页。 */
async function loadAllRows() {
  if (!period.value) return [];
  const collected: PerfStrategyTrackingItem[] = [];
  for (let pageNo = 1; pageNo <= 20; pageNo += 1) {
    const res = await PerfStrategyAPI.listTracking({
      ...query(),
      page_no: pageNo,
      page_size: 100,
    });
    const page = res.data.data;
    collected.push(...(page?.items ?? []));
    if (!page?.has_next) break;
  }
  allRows.value = collected;
  return allRows.value;
}

async function refreshAll() {
  await Promise.all([getData(), loadStats(), loadAllRows()]);
}

async function loadPeriods() {
  periodsLoading.value = true;
  pageError.value = undefined;
  try {
    const res = await PerfStrategyAPI.getTrackingPeriods();
    periods.value = res.data.data ?? [];
    searchForm.value.period = periods.value[0] ?? "";
    applySearchForm();
  } catch (err) {
    pageError.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    periodsLoading.value = false;
  }
}

async function retry() {
  pageError.value = undefined;
  if (!periods.value.length) await loadPeriods();
  if (period.value) await refreshAll();
}

async function handleSearch() {
  applySearchForm();
  if (!period.value) return;
  await refreshAll();
}

function handleReset() {
  searchForm.value = {
    period: periods.value[0] ?? "",
    quarter: "",
    owner_name: "",
    risk_status: "",
    keyword: "",
  };
  void handleSearch();
}

function openUpdate(row: PerfStrategyTrackingItem) {
  updateRef.value?.open(row);
}

function openImport() {
  if (!allRows.value.length) void loadAllRows();
  importRef.value?.open();
}

function openCompare(row: PerfStrategyTrackingItem) {
  if (!period.value) return;
  compareRef.value?.open(row, period.value);
}

let historyLoader: Promise<unknown> | null = null;
async function openHistory(row: PerfStrategyTrackingItem) {
  if (!historyMounted.value) {
    historyMounted.value = true;
    historyLoader = import("../components/strategy-tracking-history.vue");
  }
  // 异步组件首次挂载要等模块解析完成，否则 ref 仍为空，弹窗不会打开。
  await historyLoader;
  await nextTick();
  historyRef.value?.open(row);
}

async function exportLedger() {
  if (!period.value) return;
  exporting.value = true;
  try {
    const items = await loadAllRows();
    if (!items.length) {
      ElMessage.warning(t("module_perf.strategy.tracking.exportEmpty"));
      return;
    }
    const sheetRows = items.map((row) => ({
      [t("module_perf.strategy.tracking.objective")]: row.strategy_l1_name,
      [t("module_perf.strategy.tracking.strategy")]: row.strategy_name ?? "",
      [t("module_perf.strategy.tracking.owner")]: row.owner_name ?? "",
      [t("module_perf.strategy.tracking.annualTarget")]: row.strategy_target ?? "",
      [t("module_perf.strategy.tracking.quarterlyTarget")]: row.quarterly_target ?? "",
      [t("module_perf.strategy.tracking.quarterlyActual")]: row.quarterly_actual ?? "",
      [t("module_perf.strategy.tracking.progressGrade")]: row.recorded
        ? `${t(`module_perf.strategy.status.${row.progress_grade}`)} / ${row.progress_percent}%`
        : t("module_perf.strategy.tracking.recordedNo"),
      [t("module_perf.strategy.tracking.riskEvaluation")]: row.recorded
        ? t(`module_perf.strategy.risk.${row.risk_status}`)
        : t("module_perf.strategy.tracking.recordedNo"),
      [t("module_perf.strategy.tracking.riskDescription")]: row.risk_description ?? "",
    }));
    const sheet = XLSX.utils.json_to_sheet(sheetRows);
    const book = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(book, sheet, t("module_perf.strategy.tracking.pageTitle"));
    XLSX.writeFile(
      book,
      `${t("module_perf.strategy.tracking.pageTitle")}-${period.value}-${quarterLabel.value}.xlsx`
    );
    ElMessage.success(t("module_perf.strategy.tracking.exported", { count: items.length }));
  } catch {
    ElMessage.error(t("module_perf.strategy.tracking.exportFailed"));
  } finally {
    exporting.value = false;
  }
}

onMounted(async () => {
  await Promise.all([loadOwnerOptions(), loadPeriods()]);
  if (period.value) await refreshAll();
});
</script>

<style scoped>
.tracking-stats {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  margin-bottom: var(--fa-card-gap);
}

@media (width >= 1100px) {
  .tracking-stats {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.tracking-muted {
  font-size: var(--font-size-data);
  color: var(--el-text-color-placeholder);
}

.tracking-progress {
  display: inline-flex;
  gap: 6px;
  align-items: baseline;
  font-size: var(--font-size-data);
}

.tracking-progress__percent {
  color: var(--el-text-color-secondary);
}
</style>
