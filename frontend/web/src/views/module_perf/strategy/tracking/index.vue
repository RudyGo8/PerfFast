<!--
  一级策略季度监控（P4.3 1215 评审修改版）：
  「年度/季度/进度评价/风险状态/主将/关键词筛选 + 4 张统计卡（5 态风险口径）+ 9 列独立台账
   + 更新进展弹窗 + 一键导入识别 + 历史对比抽屉」。
  主数据只读，只维护本季度结果；历史年度只读；7 态进度评价按百分比区间自动匹配。
-->
<template>
  <div class="strategy-tracking strategy-page fa-full-height">
    <template v-if="!pageError">
      <!-- 顶部筛选条：年度 → 季度 → 进度评价 → 风险状态 → 主将 → 关键词 + 重置/导出 -->
      <FaSearchBar
        class="shrink-0"
        :model-value="searchForm"
        :items="filterItems"
        :show-search="false"
        :show-reset="false"
        :show-expand="false"
        :is-expand="false"
      >
        <template #period>
          <ElSelect
            v-model="searchForm.period"
            :loading="periodsLoading"
            :placeholder="label('period')"
            @change="handleSearch"
          >
            <ElOption
              v-for="item in periodOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </template>
        <template #quarter>
          <ElSelect v-model="searchForm.quarter" @change="handleSearch">
            <ElOption v-for="value in QUARTERS" :key="value" :label="label(value)" :value="value" />
          </ElSelect>
        </template>
        <template #progress_grade>
          <ElSelect
            v-model="searchForm.progress_grade"
            clearable
            :placeholder="label('allProgress')"
            @change="handleSearch"
          >
            <ElOption
              v-for="value in TRACKING_PROGRESS_GRADES"
              :key="value"
              :label="t(`module_perf.strategy.trackingProgressRange.${value}`)"
              :value="value"
            />
            <ElOption :label="label('unreported')" value="unreported" />
          </ElSelect>
        </template>
        <template #risk_status>
          <ElSelect
            v-model="searchForm.risk_status"
            clearable
            :placeholder="label('allRisk')"
            @change="handleSearch"
          >
            <ElOption
              v-for="value in TRACKING_RISK_STATUSES"
              :key="value"
              :label="t(`module_perf.strategy.trackingRisk.${value}`)"
              :value="value"
            />
            <ElOption :label="label('unreported')" value="unreported" />
          </ElSelect>
        </template>
        <template #owner_name>
          <ElSelect
            v-model="searchForm.owner_name"
            clearable
            filterable
            :placeholder="label('allOwners')"
            @change="handleSearch"
          >
            <ElOption v-for="name in ownerOptions" :key="name" :label="name" :value="name" />
          </ElSelect>
        </template>
        <template #keyword>
          <ElInput
            v-model="searchForm.keyword"
            clearable
            :placeholder="label('keywordPlaceholder')"
            @input="onKeywordInput"
          />
        </template>
        <template #actions>
          <ElButton @click="handleReset">{{ label("reset") }}</ElButton>
          <ElButton
            v-if="!periodsLoading && periods.length"
            :icon="Download"
            :loading="exporting"
            @click="exportLedger"
          >
            {{ label("exportAction") }}
          </ElButton>
        </template>
      </FaSearchBar>

      <!-- 4 张统计卡（全量口径，5 态风险口径） -->
      <div v-if="period && periods.length" class="tracking-stats stats-grid">
        <FaStatsCard
          v-for="card in statCards"
          :key="card.key"
          compact
          :title="card.label"
          :value="card.value"
          :description="card.desc"
          :tone="card.tone"
          :loading="statsLoading && !trackingStats"
        />
      </div>
    </template>

    <FaCard v-if="pageError">
      <ElResult icon="error" :title="t('module_perf.common.errorTitle')" :sub-title="pageError">
        <template #extra>
          <ElButton type="primary" @click="retry">{{ t("module_perf.common.retry") }}</ElButton>
        </template>
      </ElResult>
    </FaCard>

    <FaCard v-else-if="!periodsLoading && !periods.length">
      <ElEmpty :image-size="120" :description="label('emptyPeriod')" />
    </FaCard>

    <FaCard v-else class="fa-table-card tracking-card">
      <FaTableHeader
        class="tracking-toolbar"
        layout="refresh,fullscreen"
        full-class="tracking-card"
        :loading="loading || periodsLoading"
        @refresh="refreshAll"
      >
        <template #left>
          <div class="toolbar-left">
            <span class="toolbar-count">
              {{ label("tableTotal", { total: pagination.total }) }}
            </span>
            <ElButton v-if="canWrite" type="primary" :icon="Upload" @click="openImport">
              {{ label("importTitle") }}
            </ElButton>
          </div>
        </template>
        <template #right>
          <span class="tag tag-blue">
            {{
              label("periodBadge", { period: formatPeriod(period), quarter: quarterLabel || "—" })
            }}
          </span>
        </template>
      </FaTableHeader>

      <FaTable
        :loading="loading || periodsLoading"
        row-key="strategy_l1_id"
        :data="rows"
        :columns="ledgerColumns"
        :pagination="pagination"
        :empty-text="label('empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      >
        <template #strategy="{ row }">
          <span class="tag tag-gray">{{ row.strategy_name || "—" }}</span>
        </template>
        <template #owner_name="{ row }">
          <span class="cell-owner">{{ row.owner_name || "—" }}</span>
        </template>
        <template #actual="{ row }">
          <template v-if="row.quarterly_actual?.trim()">
            <div class="actual-text">{{ row.quarterly_actual }}</div>
            <div
              v-if="row.risk_description && row.risk_description !== '无'"
              class="actual-risk-note"
            >
              {{ label("riskNotePrefix") }}{{ row.risk_description }}
            </div>
          </template>
          <span v-else class="muted-italic">{{ label("recordedNo") }}</span>
        </template>
        <template #progress="{ row }">
          <span v-if="!row.recorded" class="muted-italic">{{ label("recordedNo") }}</span>
          <span v-else class="progress-cell">
            <b :style="{ color: progressColor(row.progress_grade) }">
              {{ t(`module_perf.strategy.trackingProgress.${row.progress_grade}`) }}
            </b>
            <span class="progress-pct">{{ row.progress_percent }}%</span>
          </span>
        </template>
        <template #risk="{ row }">
          <span v-if="!row.recorded" class="muted-italic">{{ label("recordedNo") }}</span>
          <StrategyRiskBadge
            v-else
            palette="tracking"
            :state="row.risk_status"
            :label="riskLabel(row.risk_status)"
          />
        </template>
        <template #actions="{ row }">
          <ElSpace :size="8" wrap>
            <button
              v-if="canWrite && row.editable"
              type="button"
              class="link-btn is-accent"
              @click="openUpdate(row)"
            >
              {{ label("updateAction") }}
            </button>
            <button type="button" class="link-btn is-secondary" @click="openCompare(row)">
              {{ label("historyCompare") }}
            </button>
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
      :rows="periodRows"
      :period="period"
      :quarter="activeQuarter"
      @imported="refreshAll"
    />
    <PerfStrategyTrackingCompare ref="compareRef" />
  </div>
</template>

<script setup lang="ts">
import "../strategy.scss";
defineOptions({
  name: "ModulePerfQuarterlyTracking",
  inheritAttrs: false,
});

import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import * as XLSX from "xlsx";
import { ElMessage } from "element-plus";
import { Download, Upload } from "@element-plus/icons-vue";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyTrackingItem,
  type PerfStrategyTrackingQuery,
  type PerfStrategyTrackingStats,
  type PerfTrackingQuarter,
  type PerfTrackingRiskStatus,
} from "@/api/module_perf/strategy";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaCard from "@/components/cards/fa-card/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { useTable } from "@/hooks/core/useTable";
import {
  TRACKING_PROGRESS_COLORS,
  TRACKING_PROGRESS_GRADES,
  TRACKING_RISK_STATUSES,
} from "../components/strategy-labels";
import StrategyRiskBadge from "../components/strategy-risk-badge.vue";
import PerfStrategyTrackingDialog from "../components/strategy-tracking-dialog.vue";
import PerfStrategyTrackingImport from "../components/strategy-tracking-import.vue";
import PerfStrategyTrackingCompare from "../components/strategy-tracking-compare.vue";

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4"];

const { t } = useI18n();
const route = useRoute();
const { hasAuth } = useAuth();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.tracking.${key}`, params ?? {});

type TrackingQuery = Omit<PerfStrategyTrackingQuery, "page_no" | "page_size">;

const periods = ref<string[]>([]);
const periodsLoading = ref(true);
const pageError = ref<string>();
const trackingStats = ref<PerfStrategyTrackingStats>();
const statsLoading = ref(false);
const exporting = ref(false);
const ownerOptions = ref<string[]>([]);
const periodRows = ref<PerfStrategyTrackingItem[]>([]);
const routeL1Id = ref<number | undefined>();

const updateRef = ref<InstanceType<typeof PerfStrategyTrackingDialog> | null>(null);
const importRef = ref<InstanceType<typeof PerfStrategyTrackingImport> | null>(null);
const compareRef = ref<InstanceType<typeof PerfStrategyTrackingCompare> | null>(null);

/** 筛选表单：选择即查询；关键词防抖。 */
const searchForm = ref({
  period: "",
  quarter: "" as PerfTrackingQuarter | "",
  progress_grade: "",
  risk_status: "",
  owner_name: "",
  keyword: "",
});
/** 已提交的查询条件：列表、统计卡、导入导出与弹窗都以它为准。 */
const appliedQuery = ref<TrackingQuery>({ period: "" });
const period = computed(() => appliedQuery.value.period);
const activeQuarter = computed(() => appliedQuery.value.quarter ?? "");
const canWrite = computed(
  () => hasAuth("module_perf:strategy:edit") && !!period.value && period.value === periods.value[0]
);
const quarterLabel = computed(() => (activeQuarter.value ? label(activeQuarter.value) : ""));
const formatPeriod = (value: string) => value.replace(/年度$/, " 年度");
const periodOptions = computed(() =>
  periods.value.map((value) => ({
    value,
    label: `${formatPeriod(value)}（${
      value === periods.value[0] ? label("yearCurrent") : label("yearHistory")
    }）`,
  }))
);
/** 筛选栏字段只用于标签与布局，控件由插槽接管（即时联动）。 */
const filterItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: label("period"), type: "select" },
  { key: "quarter", label: label("quarter"), type: "select" },
  { key: "progress_grade", label: label("progressFilter"), type: "select" },
  { key: "risk_status", label: label("riskFilter"), type: "select" },
  { key: "owner_name", label: label("owner"), type: "select" },
  { key: "keyword", label: label("keyword"), type: "input" },
]);
const progressColor = (grade: PerfStrategyProgressGrade) =>
  TRACKING_PROGRESS_COLORS[grade] ?? TRACKING_PROGRESS_COLORS.not_started;
const riskLabel = (risk: PerfTrackingRiskStatus) => t(`module_perf.strategy.trackingRisk.${risk}`);

function applySearchForm() {
  appliedQuery.value = {
    period: searchForm.value.period,
    quarter: searchForm.value.quarter || undefined,
    progress_grade: searchForm.value.progress_grade || undefined,
    risk_status: searchForm.value.risk_status || undefined,
    owner_name: searchForm.value.owner_name || undefined,
    keyword: searchForm.value.keyword.trim() || undefined,
    l1_id: routeL1Id.value,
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
          label: label("colObjective"),
          minWidth: 185,
          fixed: "left",
          showOverflowTooltip: true,
        },
        {
          prop: "strategy_name",
          label: label("colStrategy"),
          minWidth: 140,
          useSlot: true,
          slotName: "strategy",
        },
        {
          prop: "owner_name",
          label: label("colOwner"),
          width: 76,
          useSlot: true,
          slotName: "owner_name",
        },
        {
          prop: "strategy_target",
          className: "tracking-text is-strategy-target",
          label: label("colAnnualTarget"),
          minWidth: 185,
          showOverflowTooltip: true,
          formatter: (row: PerfStrategyTrackingItem) => row.strategy_target ?? "—",
        },
        {
          prop: "quarterly_target",
          className: "tracking-text is-quarterly-target",
          labelClassName: "is-quarterly-target",
          label: label("colQuarterTarget", { quarter: quarterLabel.value || "—" }),
          minWidth: 185,
          showOverflowTooltip: true,
          formatter: (row: PerfStrategyTrackingItem) => row.quarterly_target ?? "—",
        },
        {
          prop: "quarterly_actual",
          className: "tracking-text is-quarterly-actual",
          label: label("colActual"),
          minWidth: 210,
          showOverflowTooltip: true,
          useSlot: true,
          slotName: "actual",
        },
        {
          prop: "progress_grade",
          label: label("colProgress"),
          width: 145,
          useSlot: true,
          slotName: "progress",
        },
        {
          prop: "risk_status",
          label: label("colRisk"),
          width: 115,
          useSlot: true,
          slotName: "risk",
        },
        {
          prop: "actions",
          label: label("colActions"),
          width: 120,
          useSlot: true,
          slotName: "actions",
          align: "right" as const,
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
          void loadStats();
        }
      },
    },
  });

const ledgerColumns = computed(() =>
  (columns?.value ?? []).map((column) =>
    column.prop === "quarterly_target"
      ? {
          ...column,
          label: label("colQuarterTarget", { quarter: quarterLabel.value || "—" }),
        }
      : column
  )
);
const rows = computed(() => data.value);

const statCards = computed(() => {
  const stats = trackingStats.value;
  const total = stats?.total ?? 0;
  const rate = (value: number) => (total ? Math.round((value / total) * 100) : 0);
  const healthy = (stats?.ahead ?? 0) + (stats?.normal ?? 0);
  const risky = (stats?.risk ?? 0) + (stats?.severe_delay ?? 0) + (stats?.paused ?? 0);
  return [
    {
      key: "total",
      label: label("statTotal"),
      value: stats ? stats.total : null,
      desc: label("statQuarterSub", { quarter: quarterLabel.value || "—" }),
      tone: "primary" as const,
    },
    {
      key: "reported",
      label: label("statReported"),
      value: stats ? `${stats.recorded} / ${total}` : null,
      desc: label("statRate", {
        rate: rate(stats?.recorded ?? 0),
        count: stats?.pending ?? 0,
      }),
      tone: "success" as const,
    },
    {
      key: "healthy",
      label: label("statHealthy"),
      value: stats ? healthy : null,
      desc: label("statHealthyDesc", {
        rate: rate(healthy),
        ahead: stats?.ahead ?? 0,
        normal: stats?.normal ?? 0,
      }),
      tone: "success" as const,
    },
    {
      key: "risky",
      label: label("statRisky"),
      value: stats ? risky : null,
      desc: label("statRiskyDesc", {
        risk: stats?.risk ?? 0,
        severe: stats?.severe_delay ?? 0,
        paused: stats?.paused ?? 0,
      }),
      tone: "warning" as const,
    },
  ];
});

/** 统计卡按全量口径：只带年度与季度，不叠加筛选条件。 */
async function loadStats() {
  if (!period.value) return;
  statsLoading.value = true;
  try {
    const res = await PerfStrategyAPI.getTrackingStats({
      period: period.value,
      quarter: appliedQuery.value.quarter,
    });
    trackingStats.value = res.data.data;
  } catch {
    trackingStats.value = undefined;
  } finally {
    statsLoading.value = false;
  }
}

/** 导入匹配需要当前年度/季度全量行（不受筛选影响）；顺带生成主将下拉。 */
async function loadPeriodRows() {
  if (!period.value) return [];
  const collected: PerfStrategyTrackingItem[] = [];
  for (let pageNo = 1; pageNo <= 20; pageNo += 1) {
    const res = await PerfStrategyAPI.listTracking({
      period: period.value,
      quarter: appliedQuery.value.quarter,
      page_no: pageNo,
      page_size: 100,
    });
    const page = res.data.data;
    collected.push(...(page?.items ?? []));
    if (!page?.has_next) break;
  }
  periodRows.value = collected;
  ownerOptions.value = [
    ...new Set(collected.map((item) => (item.owner_name ?? "").trim()).filter(Boolean)),
  ].sort((a, b) => a.localeCompare(b, "zh-CN"));
  return collected;
}

/** 导出按当前筛选条件取全量行（接口单页上限 100，按 has_next 翻页）。 */
async function loadFilteredRows() {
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
  return collected;
}

async function refreshAll() {
  await Promise.all([getData(), loadStats(), loadPeriodRows()]);
}

/** 从路由参数读取仪表盘详情带来的定位条件（年度 / 季度 / 一级策略）。 */
function applyRouteQuery() {
  const queryPeriod = typeof route.query.period === "string" ? route.query.period : "";
  searchForm.value.period = periods.value.includes(queryPeriod)
    ? queryPeriod
    : (periods.value[0] ?? "");
  const queryQuarter = route.query.quarter;
  searchForm.value.quarter =
    queryQuarter === "q1" || queryQuarter === "q2" || queryQuarter === "q3" || queryQuarter === "q4"
      ? queryQuarter
      : "";
  const l1Raw = route.query.l1_id;
  const l1Number = Number(Array.isArray(l1Raw) ? l1Raw[0] : l1Raw);
  routeL1Id.value = Number.isInteger(l1Number) && l1Number > 0 ? l1Number : undefined;
}

async function loadPeriods() {
  periodsLoading.value = true;
  pageError.value = undefined;
  try {
    const res = await PerfStrategyAPI.getTrackingPeriods();
    periods.value = res.data.data ?? [];
    applyRouteQuery();
    applySearchForm();
  } catch (err) {
    pageError.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    periodsLoading.value = false;
  }
}

async function handleSearch() {
  applySearchForm();
  if (!period.value) return;
  await refreshAll();
}

let keywordTimer: ReturnType<typeof setTimeout> | undefined;
function onKeywordInput() {
  if (keywordTimer) clearTimeout(keywordTimer);
  keywordTimer = setTimeout(() => {
    void handleSearch();
  }, 300);
}

function handleReset() {
  routeL1Id.value = undefined;
  searchForm.value = {
    period: periods.value[0] ?? "",
    quarter: "",
    progress_grade: "",
    risk_status: "",
    owner_name: "",
    keyword: "",
  };
  void handleSearch();
}

async function retry() {
  pageError.value = undefined;
  if (!periods.value.length) await loadPeriods();
  if (period.value) await refreshAll();
}

function openUpdate(row: PerfStrategyTrackingItem) {
  updateRef.value?.open(row);
}
function openImport() {
  importRef.value?.open();
}
function openCompare(row: PerfStrategyTrackingItem) {
  if (!period.value) return;
  compareRef.value?.open(row, period.value);
}

async function exportLedger() {
  if (!period.value) return;
  exporting.value = true;
  try {
    const items = await loadFilteredRows();
    if (!items.length) {
      ElMessage.warning(label("exportEmpty"));
      return;
    }
    const sheetRows = items.map((row) => ({
      [label("colObjective")]: row.strategy_l1_name,
      [label("colStrategy")]: row.strategy_name ?? "",
      [label("colOwner")]: row.owner_name ?? "",
      [label("colAnnualTarget")]: row.strategy_target ?? "",
      [label("colQuarterTarget", { quarter: quarterLabel.value || "—" })]:
        row.quarterly_target ?? "",
      [label("colActual")]: row.quarterly_actual ?? "",
      [label("colProgress")]: row.recorded
        ? `${t(`module_perf.strategy.trackingProgress.${row.progress_grade}`)} / ${row.progress_percent}%`
        : label("recordedNo"),
      [label("colRisk")]: row.recorded ? riskLabel(row.risk_status) : label("recordedNo"),
      [label("riskNote")]: row.risk_description ?? "",
    }));
    const sheet = XLSX.utils.json_to_sheet(sheetRows);
    const book = XLSX.utils.book_new();
    XLSX.utils.book_append_sheet(
      book,
      sheet,
      t("module_perf.strategy.tracking.pageTitle") || "季度监控"
    );
    XLSX.writeFile(
      book,
      label("exportFilename", { period: period.value, quarter: quarterLabel.value || "—" })
    );
    ElMessage.success(label("exported", { count: items.length }));
  } catch {
    ElMessage.error(label("exportFailed"));
  } finally {
    exporting.value = false;
  }
}

// 页面被 KeepAlive 缓存时，从仪表盘详情带参跳转不会重新挂载，这里监听路由参数定位策略。
watch(
  () => route.query,
  () => {
    if (route.path !== "/strategy/tracking" || periodsLoading.value || !periods.value.length) {
      return;
    }
    applyRouteQuery();
    void handleSearch();
  }
);

onMounted(async () => {
  await loadPeriods();
  if (period.value) await refreshAll();
});
onBeforeUnmount(() => {
  if (keywordTimer) clearTimeout(keywordTimer);
});
</script>

<style scoped>
.strategy-tracking {
  display: flex;
  flex-direction: column;
  gap: var(--fa-card-gap);
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
}

.tracking-stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  margin: 0;
}

/* 台账工具栏 */
.tracking-toolbar {
  padding-bottom: var(--fa-card-gap);
  margin-bottom: var(--fa-card-gap);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.toolbar-left {
  display: flex;
  flex-wrap: wrap;
  gap: var(--fa-filter-action-gap);
  align-items: center;
}

.toolbar-count {
  font-size: var(--font-size-data);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-data);
  color: var(--el-text-color-regular);
}

.tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  white-space: nowrap;
  border-radius: var(--el-border-radius-small);
}

.tag-blue {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.tag-gray {
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
}

.cell-owner {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.actual-text {
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-regular);
}

.actual-risk-note {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-color-warning-dark-2);
}

.progress-cell {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 4px 6px;
  align-items: baseline;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
}

.progress-cell b {
  font-weight: var(--font-weight-semibold);
}

.progress-pct {
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.muted-italic {
  font-size: var(--font-size-caption);
  font-style: italic;
  line-height: var(--line-height-caption);
  color: var(--el-text-color-placeholder);
}

.link-btn {
  padding: 2px 4px;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-medium);
  cursor: pointer;
  background: transparent;
  border: none;
}

.link-btn:hover {
  text-decoration: underline;
}

.link-btn.is-accent {
  color: var(--el-color-primary);
}

.link-btn.is-secondary {
  color: var(--brand-blue-ink);
}

@media (width <= 1200px) {
  .tracking-stats {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 640px) {
  .tracking-stats {
    grid-template-columns: 1fr;
  }
}
</style>
