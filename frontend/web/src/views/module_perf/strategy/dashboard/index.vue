<template>
  <div class="strategy-dashboard fa-full-height gap-4">
    <header class="flex flex-wrap items-center justify-between gap-3">
      <h1 class="section-title">{{ label("title") }}</h1>
      <ElButton :icon="Refresh" :loading="loading" @click="reload(true)">
        {{ label("refresh") }}
      </ElButton>
    </header>

    <section class="fa-card filter-bar" :aria-label="label('filters')">
      <label v-for="filter in filters" :key="filter.key" class="filter-field">
        <span>{{ filter.label }}</span>
        <ElSelect
          :model-value="filter.value"
          :aria-label="filter.label"
          :placeholder="filter.placeholder || label('all')"
          :clearable="filter.clearable"
          :disabled="filter.disabled"
          filterable
          @change="filter.change"
        >
          <ElOption v-for="item in filter.options" :key="item.value" v-bind="item" />
        </ElSelect>
      </label>
    </section>

    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <FaDashboardSkeleton v-if="loading && !snapshot" />

    <template v-if="snapshot">
      <ElRow :gutter="20">
        <ElCol v-for="item in cards" :key="item.key" :xs="24" :sm="12" :lg="6" class="mb-5">
          <div class="fa-card h-36 px-6 py-5 transition-shadow">
            <div class="flex h-full items-start justify-between">
              <div class="flex h-full flex-col justify-between">
                <div class="text-3xl font-bold leading-none">
                  <FaCountTo :target="item.value" :duration="1200" />
                </div>
                <div>
                  <div class="text-sm font-medium text-g-600">{{ item.label }}</div>
                  <div class="mt-1 text-xs text-g-500">{{ item.meta }}</div>
                </div>
              </div>
              <div class="flex size-12 items-center justify-center rounded-xl" :class="item.iconBg">
                <FaSvgIcon :icon="item.icon" class="text-2xl" :class="item.iconColor" />
              </div>
            </div>
          </div>
        </ElCol>
      </ElRow>

      <section class="chart-grid -mt-5">
        <article v-for="chart in charts" :key="chart.key" class="fa-card dashboard-panel">
          <h2>{{ chart.title }}</h2>
          <p class="muted">{{ chart.description }}</p>
          <div v-if="chart.hasData" class="chart-body">
            <FaECharts :options="chart.option" height="250px" inherit-theme not-merge />
            <div v-if="chart.key === 'states'" class="ring-total">
              <strong>{{ snapshot.stats.level1_count }}</strong>
              <span>{{ label("statL1") }}</span>
            </div>
          </div>
          <ElEmpty v-else class="chart-empty" :image-size="52" :description="label('noTracking')" />
        </article>
      </section>

      <section class="fa-card dashboard-panel">
        <h2>{{ label("alerts") }}</h2>
        <div class="alert-grid mt-3">
          <button
            v-for="item in alerts"
            :key="item.state"
            type="button"
            class="risk-button"
            :class="item.color"
            :disabled="!item.count || loading"
            :aria-pressed="state === item.state"
            @click="drill(item.state)"
          >
            <FaSvgIcon :icon="item.icon" />
            <span class="min-w-0 flex-1 text-left">{{ stateLabel(item.state) }}</span>
            <strong>{{ item.count }}</strong>
            <FaSvgIcon icon="ri:arrow-right-s-line" />
          </button>
        </div>
      </section>

      <section ref="tableSection" v-loading="loading" class="fa-card dashboard-panel">
        <div class="mb-3 flex flex-wrap items-center justify-between gap-3">
          <h2>{{ label("executionDetail") }}</h2>
          <ElTag v-if="state" closable @close="setState(undefined)">{{ stateLabel(state) }}</ElTag>
        </div>
        <ElAlert
          v-if="branchError"
          class="mb-3"
          type="error"
          :title="t('module_perf.common.errorDesc')"
          :closable="false"
        >
          <ElButton link @click="resetTree">{{ t("module_perf.common.retry") }}</ElButton>
        </ElAlert>
        <FaTable
          :key="treeVersion"
          :data="roots"
          :columns="columns"
          :empty-text="label('emptyFiltered')"
          empty-height="150px"
          row-key="key"
          :tree-props="{ children: 'children', hasChildren: 'hasChildren' }"
          :load="loadChildren"
          :show-table-header="false"
          disable-row-drag
          lazy
        >
          <template #name="{ row }">
            <span class="strategy-node" :class="{ 'font-semibold': row.level === 'theme' }">
              <FaSvgIcon :icon="nodeIcons[row.level as StrategyDashboardNodeLevel]" />
              {{ row.name }}
            </span>
          </template>
          <template #owner_name="{ row }">{{ row.owner_name || "—" }}</template>
          <template #dept_name="{ row }">{{ row.dept_name || "—" }}</template>
          <template #child_count="{ row }">{{
            row.level === "l2" ? "—" : row.child_count
          }}</template>
          <template #progress_percent="{ row }">
            <template v-if="row.progress_percent != null">
              <div class="flex items-center gap-2">
                <ElProgress
                  class="min-w-10 flex-1"
                  :percentage="Math.min(row.progress_percent, 100)"
                  :show-text="false"
                />
                <span>{{ row.progress_percent }}%</span>
              </div>
            </template>
            <span v-else class="muted">—</span>
          </template>
          <template #state="{ row }">
            <ElTag v-if="row.state" size="small" :type="tagType(row.state)" effect="light">
              {{ stateLabel(row.state) }}
            </ElTag>
            <span v-else class="muted">—</span>
          </template>
          <template #summary="{ row }">{{ row.summary || "—" }}</template>
          <template #actions="{ row }">
            <ElButton link type="primary" @click="openDetail(row)">{{
              label("viewDetail")
            }}</ElButton>
          </template>
        </FaTable>
      </section>
    </template>

    <FaDrawer v-model="drawerOpen" :title="drawerRow?.name" size="min(560px, 100vw)">
      <ElSkeleton v-if="detailLoading" :rows="5" animated />
      <ElAlert
        v-else-if="detailError"
        :title="t('module_perf.common.errorDesc')"
        type="error"
        :closable="false"
      >
        <ElButton v-if="drawerRow" link @click="openDetail(drawerRow)">{{
          t("module_perf.common.retry")
        }}</ElButton>
      </ElAlert>
      <dl v-else-if="detailFields.length" class="detail-grid">
        <div v-for="item in detailFields" :key="item.name">
          <dt>{{ item.name }}</dt>
          <dd>{{ item.value }}</dd>
        </div>
      </dl>
      <ElEmpty v-else :image-size="66" :description="label('emptyDetail')" />
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { Refresh } from "@element-plus/icons-vue";
import type { EChartsOption } from "echarts";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { useSettingsStore } from "@/store/modules/setting.store";
import { getCssVar } from "@/utils/ui";
import PerfStrategyAPI, {
  type PerfStrategyTreeLevel,
  type PerfTrackingQuarter,
  type StrategyDashboard,
  type StrategyDashboardDetail,
  type StrategyDashboardFilterState,
  type StrategyDashboardNodeLevel,
  type StrategyDashboardOptions,
  type StrategyDashboardQuery,
  type StrategyDashboardRow,
  type StrategyDashboardState,
} from "@/api/module_perf/strategy";
import { strategyDeptFilterOptions } from "../components/strategy-labels";

defineOptions({ name: "ModulePerfStrategyDashboard", inheritAttrs: false });

type TableRow = StrategyDashboardRow & { key: string; hasChildren: boolean };

const { t } = useI18n();
const settings = useSettingsStore();
const label = (key: string) => t(`module_perf.strategy.dashboard.${key}`);
const quarterLabel = (value: string) => t(`module_perf.strategy.tracking.${value}`);
const stateLabel = (value: StrategyDashboardFilterState) =>
  value === "not_reported" || value === "at_risk" || value === "no_owner"
    ? label(value)
    : t(`module_perf.strategy.risk.${value}`);

const stateColors: Record<StrategyDashboardState, string> = {
  normal: "--el-color-success",
  attention: "--el-color-info",
  warning: "--el-color-warning",
  risk: "--el-color-warning-dark-2",
  severe: "--el-color-danger",
  closed: "--el-color-primary-light-3",
  not_reported: "--el-color-info-light-3",
};
const stateOptions = Object.keys(stateColors) as StrategyDashboardState[];
const chartColors = ref<Record<string, string>>({});
watch(
  () => [settings.themeColor, settings.isDark] as const,
  ([primary]) => {
    chartColors.value = {
      ...Object.fromEntries(
        Object.values(stateColors).map((name) => [name, getCssVar(name).trim()])
      ),
      "--el-color-primary": primary || getCssVar("--el-color-primary").trim(),
    };
  },
  { immediate: true, flush: "post" }
);
const token = (name: string) => chartColors.value[name];
const nodeIcons = { theme: "ri:flag-line", l1: "ri:node-tree", l2: "ri:stack-line" };
const levelOptions = {
  strategy_only: "levelStrategyOnly",
  strategy_level1: "levelStrategyL1",
  full: "levelFull",
} as const;
const quarters: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4", "year"];

const snapshot = ref<StrategyDashboard>();
const options = ref<StrategyDashboardOptions>();
const displayLevel = ref<PerfStrategyTreeLevel>("full");
const period = ref<string>();
const quarter = ref<PerfTrackingQuarter>();
const strategyOwner = ref<string>();
const level1Owner = ref<string>();
const deptName = ref<string>();
const state = ref<StrategyDashboardFilterState>();
const loading = ref(false);
const error = ref("");
const branchError = ref(false);
const treeVersion = ref(0);
const tableSection = ref<HTMLElement>();
const drawerOpen = ref(false);
const drawerRow = ref<StrategyDashboardRow>();
const detail = ref<StrategyDashboardDetail>();
const detailError = ref(false);
const detailLoading = ref(false);
const detailCache = new Map<string, StrategyDashboardDetail>();
let appliedQuery: StrategyDashboardQuery = {};
let requestId = 0;
let detailId = 0;

const toOptions = (values: string[] = []) => values.map((value) => ({ value, label: value }));
const filters = computed(() => [
  {
    key: "period",
    label: label("year"),
    value: period.value,
    options: toOptions(options.value?.periods),
    change: (value: string) => {
      period.value = value;
      quarter.value = undefined;
      void reload();
    },
  },
  {
    key: "quarter",
    label: label("quarter"),
    value: quarter.value,
    options: quarters.map((value) => ({ value, label: quarterLabel(value) })),
    change: (value: PerfTrackingQuarter) => {
      quarter.value = value;
      void reload();
    },
  },
  {
    key: "state",
    label: label("detailState"),
    value: state.value,
    clearable: true,
    options: [...stateOptions, "at_risk", "no_owner"].map((item) => ({
      value: item,
      label: stateLabel(item as StrategyDashboardFilterState),
    })),
    change: setState,
  },
  {
    key: "level",
    label: label("level"),
    value: displayLevel.value,
    options: Object.entries(levelOptions).map(([value, name]) => ({ value, label: label(name) })),
    change: (value: PerfStrategyTreeLevel) => {
      displayLevel.value = value;
      if (value !== "full") deptName.value = undefined;
      void reload();
    },
  },
  {
    key: "strategy-owner",
    label: label("strategyOwner"),
    value: strategyOwner.value,
    clearable: true,
    options: toOptions(options.value?.strategy_owners),
    change: (value: string) => {
      strategyOwner.value = value || undefined;
      void reload();
    },
  },
  {
    key: "level1-owner",
    label: label("level1Owner"),
    value: level1Owner.value,
    clearable: true,
    options: toOptions(options.value?.level1_owners),
    change: (value: string) => {
      level1Owner.value = value || undefined;
      void reload();
    },
  },
  {
    key: "dept",
    label: label("dept"),
    value: deptName.value,
    clearable: true,
    placeholder: displayLevel.value === "full" ? undefined : label("deptOnlyFull"),
    disabled: displayLevel.value !== "full",
    options: toOptions(strategyDeptFilterOptions(options.value?.depts)),
    change: (value: string) => {
      deptName.value = value || undefined;
      void reload();
    },
  },
]);

const cards = computed(() => {
  const values = snapshot.value?.stats;
  return [
    {
      key: "strategy",
      value: values?.strategy_count ?? 0,
      label: label("statStrategy"),
      meta: label("statStrategyMeta"),
      icon: nodeIcons.theme,
      iconBg: "bg-danger/10",
      iconColor: "text-danger",
    },
    {
      key: "l1",
      value: values?.level1_count ?? 0,
      label: label("statL1"),
      meta: label("statL1Meta"),
      icon: nodeIcons.l1,
      iconBg: "bg-theme/10",
      iconColor: "text-theme",
    },
    {
      key: "l2",
      value: values?.level2_count ?? 0,
      label: label("statL2"),
      meta: label("statL2Meta"),
      icon: nodeIcons.l2,
      iconBg: "bg-warning/10",
      iconColor: "text-warning",
    },
    {
      key: "owner",
      value: values?.owner_count ?? 0,
      label: label("statOwner"),
      meta: label("statOwnerMeta"),
      icon: "ri:team-line",
      iconBg: "bg-success/10",
      iconColor: "text-success",
    },
  ];
});

const alerts = computed(() => {
  const counts = snapshot.value?.states;
  return [
    {
      state: "severe",
      count: counts?.severe ?? 0,
      icon: "ri:alarm-warning-line",
      color: "bg-danger/10 text-danger",
    },
    {
      state: "at_risk",
      count: (counts?.attention ?? 0) + (counts?.warning ?? 0) + (counts?.risk ?? 0),
      icon: "ri:error-warning-line",
      color: "bg-warning/10 text-warning",
    },
    {
      state: "not_reported",
      count: counts?.not_reported ?? 0,
      icon: "ri:file-warning-line",
      color: "bg-(--el-fill-color) text-(--el-text-color-regular)",
    },
    {
      state: "no_owner",
      count: snapshot.value?.unassigned ?? 0,
      icon: "ri:user-unfollow-line",
      color: "bg-theme/10 text-theme",
    },
  ] as const;
});

const charts = computed(() => {
  const overview = snapshot.value;
  const states = stateOptions.flatMap((state) => {
    const value = overview?.states[state];
    return value
      ? [{ name: stateLabel(state), value, itemStyle: { color: token(stateColors[state]) } }]
      : [];
  });
  const themes = overview?.themes.filter((theme) => theme.total > 0) ?? [];
  const trend = overview?.trend ?? [];
  const reported = label("reported");
  const completed = label("completed");
  const themeSeries = [
    {
      name: completed,
      color: token("--el-color-primary"),
      values: themes.map((item) => item.completed),
    },
    {
      name: label("openReported"),
      color: token("--el-color-warning"),
      values: themes.map((item) => item.reported - item.completed),
    },
    {
      name: label("not_reported"),
      color: token("--el-color-info-light-3"),
      values: themes.map((item) => item.total - item.reported),
    },
  ];
  const statusOption: EChartsOption = {
    tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
    legend: { type: "scroll", bottom: 0 },
    series: [
      {
        type: "pie",
        center: ["50%", "44%"],
        radius: ["53%", "77%"],
        label: { show: false },
        data: states,
      },
    ],
  };
  const themeOption: EChartsOption = {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { bottom: 0 },
    grid: { left: 100, right: 12, top: 10 },
    xAxis: { type: "value", minInterval: 1 },
    yAxis: {
      type: "category",
      inverse: true,
      data: themes.map((item) => item.name),
      axisLabel: { width: 85, overflow: "truncate", interval: 0 },
    },
    series: themeSeries.map((item) => ({
      name: item.name,
      type: "bar",
      stack: "strategies",
      barMaxWidth: 18,
      itemStyle: { color: item.color },
      data: item.values,
    })),
  };
  const trendOption: EChartsOption = {
    tooltip: { trigger: "axis" },
    legend: { bottom: 0 },
    grid: { left: 37, right: 18 },
    xAxis: { type: "category", data: trend.map((point) => quarterLabel(point.quarter)) },
    yAxis: { type: "value", minInterval: 1 },
    series: [
      {
        name: reported,
        type: "line",
        itemStyle: { color: token("--el-color-primary") },
        data: trend.map((point) => point.reported),
      },
      {
        name: completed,
        type: "line",
        itemStyle: { color: token("--el-color-success") },
        data: trend.map((point) => (point.reported ? point.completed : null)),
      },
    ],
  };
  return [
    {
      key: "states",
      title: label("statusChart"),
      description: label("statusChartNote"),
      hasData: states.length > 0,
      option: statusOption,
    },
    {
      key: "themes",
      title: label("themeChart"),
      description: label("themeChartNote"),
      hasData: themes.length > 0,
      option: themeOption,
    },
    {
      key: "trend",
      title: label("trendChart"),
      description: label("trendChartNote"),
      hasData: trend.some((point) => point.reported > 0),
      option: trendOption,
    },
  ];
});

const columns = computed(() => [
  {
    prop: "name",
    label: label("hierarchy"),
    minWidth: 260,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "owner_name", label: label("owner"), minWidth: 105, useSlot: true },
  {
    prop: "dept_name",
    label: label("dept"),
    minWidth: 110,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "child_count", label: label("childCount"), width: 85, useSlot: true },
  { prop: "progress_percent", label: label("quarterProgress"), minWidth: 130, useSlot: true },
  { prop: "state", label: label("executionState"), width: 95, useSlot: true },
  {
    prop: "summary",
    label: label("progressSummary"),
    minWidth: 190,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "actions",
    label: label("viewDetail"),
    width: 84,
    useSlot: true,
    fixed: "right" as const,
  },
]);

const withTreeKey = (row: StrategyDashboardRow): TableRow => ({
  ...row,
  key: `${row.level}:${row.id}`,
  hasChildren:
    row.child_count > 0 &&
    (row.level === "theme"
      ? appliedQuery.level !== "strategy_only"
      : appliedQuery.level === "full"),
});
const roots = computed(() => snapshot.value?.roots.map(withTreeKey) ?? []);
const detailFields = computed(() => {
  const row = detail.value;
  if (!row) return [];
  const tracking = (key: string) => t(`module_perf.strategy.tracking.${key}`);
  return [
    { name: label("owner"), value: row.owner_name },
    { name: label("dept"), value: row.dept_name },
    { name: label("overview"), value: row.summary },
    { name: tracking("annualTarget"), value: row.annual_target },
    {
      name: tracking("quarterlyTarget"),
      value: appliedQuery.quarter !== "year" ? row.quarterly_target : null,
    },
    { name: tracking("quarterlyActual"), value: row.quarterly_actual },
    {
      name: label("quarterProgress"),
      value: row.progress_percent == null ? null : `${row.progress_percent}%`,
    },
    { name: label("executionState"), value: row.state ? stateLabel(row.state) : null },
    { name: tracking("riskDescription"), value: row.risk_description },
    { name: tracking("milestone"), value: row.milestone_note },
    { name: label("dimension"), value: row.measurement_dimension },
  ].filter((field) => field.value);
});

function resetTree() {
  branchError.value = false;
  treeVersion.value++;
}

async function reload(includeOptions = false) {
  const id = ++requestId;
  loading.value = true;
  error.value = "";
  drawerOpen.value = false;
  detailId++;
  const query: StrategyDashboardQuery = {
    period: period.value,
    quarter: quarter.value,
    level: displayLevel.value,
    strategy_owner: strategyOwner.value,
    level1_owner: level1Owner.value,
    dept_name: deptName.value,
    state: state.value,
  };
  try {
    const res = await PerfStrategyAPI.getDashboard({
      ...query,
      include_options: includeOptions || !options.value,
    });
    if (id !== requestId) return;
    const data = res.data.data;
    snapshot.value = data;
    if (data.options) options.value = data.options;
    period.value = data.period ?? undefined;
    quarter.value = data.quarter;
    appliedQuery = { ...query, period: period.value, quarter: quarter.value };
    detailCache.clear();
    resetTree();
  } catch {
    if (id === requestId) error.value = t("module_perf.common.errorDesc");
  } finally {
    if (id === requestId) loading.value = false;
  }
}

async function loadChildren(
  rawRow: Record<string, unknown>,
  _node: unknown,
  resolve: (rows: TableRow[]) => void
) {
  const { level, id } = rawRow;
  if (typeof id !== "number" || (level !== "theme" && level !== "l1")) {
    resolve([]);
    return;
  }
  const version = treeVersion.value;
  try {
    const res = await PerfStrategyAPI.getDashboardChildren(level, id, appliedQuery);
    if (version === treeVersion.value) resolve(res.data.data.map(withTreeKey));
  } catch {
    if (version === treeVersion.value) {
      branchError.value = true;
      resolve([]);
    }
  }
}

function setState(value?: StrategyDashboardFilterState) {
  state.value = value || undefined;
  return reload();
}

async function drill(value: StrategyDashboardFilterState) {
  if (displayLevel.value === "strategy_only") displayLevel.value = "strategy_level1";
  await setState(state.value === value ? undefined : value);
  await nextTick();
  tableSection.value?.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

async function openDetail(row: StrategyDashboardRow) {
  const id = ++detailId;
  const key = `${row.level}:${row.id}`;
  drawerRow.value = row;
  drawerOpen.value = true;
  detail.value = detailCache.get(key);
  detailError.value = false;
  detailLoading.value = !detail.value;
  if (detail.value) return;
  try {
    const res = await PerfStrategyAPI.getDashboardDetail(row.level, row.id, appliedQuery);
    if (id !== detailId) return;
    detail.value = res.data.data;
    detailCache.set(key, res.data.data);
  } catch {
    if (id === detailId) detailError.value = true;
  } finally {
    if (id === detailId) detailLoading.value = false;
  }
}

function tagType(value: StrategyDashboardState) {
  if (value === "normal") return "success";
  if (value === "severe") return "danger";
  if (value === "risk" || value === "warning") return "warning";
  return "info";
}

onMounted(() => {
  void reload(true);
});
</script>

<style scoped>
.strategy-dashboard {
  padding-bottom: 16px;
}

.section-title {
  padding-inline-start: 10px;
  font-size: var(--font-size-h1);
  font-weight: 700;
  border-inline-start: 4px solid var(--el-color-primary);
}

.filter-bar,
.dashboard-panel {
  padding: 16px;
}

.filter-bar {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 12px;
}

.filter-field {
  display: grid;
  gap: 4px;
  min-width: 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.chart-grid,
.alert-grid {
  display: grid;
  gap: 16px;
}

.chart-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.alert-grid {
  grid-template-columns: repeat(4, minmax(0, 1fr));
}

.dashboard-panel {
  min-width: 0;
}

.dashboard-panel h2 {
  margin: 0;
  font-size: var(--font-size-h3);
  font-weight: 650;
  color: var(--el-text-color-primary);
}

.muted {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.chart-empty {
  height: 250px;
}

.chart-body {
  position: relative;
}

.ring-total {
  position: absolute;
  inset: 44% auto auto 50%;
  display: grid;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  text-align: center;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.ring-total strong {
  font-size: var(--font-size-h1);
  color: var(--el-text-color-primary);
}

.risk-button {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 46px;
  padding: 8px 12px;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: var(--el-border-radius-base);
}

.risk-button:hover:not(:disabled),
.risk-button:focus-visible,
.risk-button[aria-pressed="true"] {
  border-color: currentcolor;
}

.risk-button:disabled {
  cursor: default;
  opacity: 0.65;
}

.strategy-node {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

.strategy-node :deep(svg) {
  flex-shrink: 0;
  color: var(--el-color-primary);
}

.detail-grid {
  display: grid;
  gap: 16px;
}

.detail-grid dt {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.detail-grid dd {
  margin: 4px 0 0;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

@media (width <= 1050px) {
  .chart-grid,
  .alert-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 640px) {
  .chart-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
