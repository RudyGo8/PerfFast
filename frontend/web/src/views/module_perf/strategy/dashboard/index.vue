<!--
  战略仪表盘：筛选 → KPI → 风险提醒 → 三个分析图表 → 执行明细树表。
  图表口径固定为一级策略的计数（不是百分比）：环形图按风险状态计数，
  主题进度按「已完成 / 已填报未完成 / 未填报」堆叠计数，趋势图只画真实填报的季度。
-->
<template>
  <div class="strategy-dashboard fa-full-height gap-4">
    <!-- 全局筛选：不套外层卡片，单行排布，窄屏自动换行 -->
    <section class="filter-bar" :aria-label="label('filters')">
      <label v-for="filter in filters" :key="filter.key" class="filter-field">
        <span class="filter-label">{{ filter.label }}</span>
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
      <ElButton class="filter-refresh" :icon="Refresh" :loading="loading" @click="reload(true)">
        {{ label("refresh") }}
      </ElButton>
    </section>

    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <FaDashboardSkeleton v-if="loading && !snapshot" />

    <template v-if="snapshot">
      <!-- KPI：左侧图标 + 右侧数字与说明；波浪仅作装饰，不承载数据 -->
      <section class="kpi-grid">
        <article
          v-for="item in cards"
          :key="item.key"
          class="fa-card kpi-card"
          :class="item.accent"
        >
          <svg class="kpi-wave" viewBox="0 0 240 96" preserveAspectRatio="none" aria-hidden="true">
            <path d="M0 62c38-32 70 12 114-4 34-12 58-42 126-54v92H0z" />
            <path d="M0 84c44-24 78 6 122-8 30-10 54-32 118-40v60H0z" />
          </svg>
          <span class="kpi-icon"><FaSvgIcon :icon="item.icon" /></span>
          <div class="kpi-body">
            <strong class="kpi-value"><FaCountTo :target="item.value" :duration="1200" /></strong>
            <span class="kpi-label">{{ item.label }}</span>
            <span class="kpi-meta">{{ item.meta }}</span>
          </div>
        </article>
      </section>

      <!-- 风险与异常：点击任一状态直接筛选明细 -->
      <section class="fa-card alert-bar" :aria-label="label('alerts')">
        <div class="alert-title">
          <FaSvgIcon icon="ri:shield-check-line" />
          <span>{{ label("alerts") }}</span>
        </div>
        <div class="alert-list">
          <button
            v-for="item in alerts"
            :key="item.state"
            type="button"
            class="alert-item"
            :class="item.color"
            :disabled="!item.count || loading"
            :aria-pressed="state === item.state"
            @click="drill(item.state)"
          >
            <FaSvgIcon :icon="item.icon" class="alert-icon" />
            <span class="alert-label">{{ stateLabel(item.state) }}</span>
            <strong class="alert-count">{{ item.count }}</strong>
            <FaSvgIcon icon="ri:arrow-right-s-line" class="alert-arrow" />
          </button>
        </div>
      </section>

      <!-- 三个分析图表：3 : 5 : 4 栅格 -->
      <section class="chart-grid">
        <article class="fa-card panel">
          <header class="panel-head">
            <h2>{{ charts.states.title }}</h2>
            <span class="panel-note">{{ charts.states.note }}</span>
          </header>
          <div v-if="charts.states.hasData" class="states-body">
            <div class="donut">
              <FaECharts :options="charts.states.option" height="100%" inherit-theme not-merge />
              <div class="ring-total">
                <strong>{{ snapshot.stats.level1_count }}</strong>
                <span>{{ label("statL1") }}</span>
              </div>
            </div>
            <ul class="state-legend">
              <li v-for="item in stateLegend" :key="item.key">
                <i class="legend-dot" :style="{ background: item.color }"></i>
                <span class="legend-name">{{ item.name }}</span>
                <span class="legend-value">{{ item.percent }}%</span>
                <span class="legend-value">{{ item.value }}</span>
              </li>
            </ul>
          </div>
          <ElEmpty v-else class="chart-empty" :image-size="52" :description="label('noTracking')" />
        </article>

        <article class="fa-card panel">
          <header class="panel-head">
            <h2>{{ charts.themes.title }}</h2>
            <span class="panel-note">{{ charts.themes.note }}</span>
          </header>
          <div
            v-if="charts.themes.hasData"
            class="chart-body"
            :style="{ height: themeChartHeight }"
          >
            <FaECharts :options="charts.themes.option" height="100%" inherit-theme not-merge />
          </div>
          <ElEmpty v-else class="chart-empty" :image-size="52" :description="label('noTracking')" />
        </article>

        <article class="fa-card panel">
          <header class="panel-head">
            <h2>{{ charts.trend.title }}</h2>
            <span class="panel-note">{{ charts.trend.note }}</span>
          </header>
          <div v-if="charts.trend.hasData" class="chart-body">
            <FaECharts :options="charts.trend.option" height="100%" inherit-theme not-merge />
          </div>
          <ElEmpty v-else class="chart-empty" :image-size="52" :description="label('noTracking')" />
        </article>
      </section>

      <!-- 执行明细：树形懒加载表格 -->
      <section ref="tableSection" v-loading="loading" class="fa-card panel table-panel">
        <header class="panel-head">
          <h2>{{ label("executionDetail") }}</h2>
          <ElTag v-if="state" closable @close="setState(undefined)">{{ stateLabel(state) }}</ElTag>
        </header>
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
            <span class="strategy-node" :class="`is-${row.level}`">
              <FaSvgIcon :icon="nodeIcons[row.level as StrategyDashboardNodeLevel]" />
              <span class="strategy-name">{{ row.name }}</span>
            </span>
          </template>
          <template #owner_name="{ row }">{{ row.owner_name || "—" }}</template>
          <template #dept_name="{ row }">{{ row.dept_name || "—" }}</template>
          <template #child_count="{ row }">{{
            row.level === "l2" ? "—" : row.child_count
          }}</template>
          <template #progress_percent="{ row }">
            <div v-if="row.progress_percent != null" class="progress-cell">
              <ElProgress
                class="progress-bar"
                :percentage="Math.min(row.progress_percent, 100)"
                :show-text="false"
                :stroke-width="6"
              />
              <span class="progress-value">{{ row.progress_percent }}%</span>
            </div>
            <span v-else class="muted">—</span>
          </template>
          <template #state="{ row }">
            <span v-if="row.state" class="state-pill" :class="`state-${row.state}`">
              {{ stateLabel(row.state) }}
            </span>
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
/** 图表里除状态色之外还要用到的主题变量，统一在主题切换时取一次值。 */
const chartExtraVars = [
  "--el-bg-color",
  "--el-fill-color-light",
  "--el-border-color-lighter",
  "--el-text-color-secondary",
] as const;
const chartColors = ref<Record<string, string>>({});
watch(
  () => [settings.themeColor, settings.isDark] as const,
  ([primary]) => {
    chartColors.value = {
      ...Object.fromEntries(
        [...Object.values(stateColors), ...chartExtraVars].map((name) => [
          name,
          getCssVar(name).trim(),
        ])
      ),
      "--el-color-primary": primary || getCssVar("--el-color-primary").trim(),
    };
  },
  { immediate: true, flush: "post" }
);
const token = (name: string) => chartColors.value[name];
const cardIcons = {
  strategy: "ri:flag-2-line",
  level1: "ri:stack-line",
  level2: "ri:node-tree",
  owner: "ri:team-line",
} as const;
const nodeIcons: Record<StrategyDashboardNodeLevel, string> = {
  theme: "ri:folder-2-line",
  l1: "ri:file-list-3-line",
  l2: "ri:file-line",
};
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
      icon: cardIcons.strategy,
      accent: "accent-danger",
    },
    {
      key: "l1",
      value: values?.level1_count ?? 0,
      label: label("statL1"),
      meta: label("statL1Meta"),
      icon: cardIcons.level1,
      accent: "accent-theme",
    },
    {
      key: "l2",
      value: values?.level2_count ?? 0,
      label: label("statL2"),
      meta: label("statL2Meta"),
      icon: cardIcons.level2,
      accent: "accent-warning",
    },
    {
      key: "owner",
      value: values?.owner_count ?? 0,
      label: label("statOwner"),
      meta: label("statOwnerMeta"),
      icon: cardIcons.owner,
      accent: "accent-success",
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
      color: "bg-info/10 text-info",
    },
    {
      state: "no_owner",
      count: snapshot.value?.unassigned ?? 0,
      icon: "ri:user-unfollow-line",
      color: "bg-theme/10 text-theme",
    },
  ] as const;
});

/** 环形图数据与右侧图例：状态、数量、占比一次算出，避免两处口径不一致。 */
const stateLegend = computed(() => {
  const counts = snapshot.value?.states ?? {};
  const items = stateOptions.flatMap((key) => {
    const value = counts[key] ?? 0;
    return value ? [{ key, name: stateLabel(key), value, color: token(stateColors[key]) }] : [];
  });
  const total = items.reduce((sum, item) => sum + item.value, 0);
  return items.map((item) => ({
    ...item,
    percent: total ? ((item.value / total) * 100).toFixed(1) : "0.0",
  }));
});

const themeRows = computed(() => (snapshot.value?.themes ?? []).filter((theme) => theme.total > 0));
/** 主题名称换行后每行至少需要 38px，图表高度跟随主题数量，避免文字被压扁。 */
const themeChartHeight = computed(() => `${Math.max(232, themeRows.value.length * 38)}px`);
const themeProgress = (theme: { total: number; completed: number }) =>
  theme.total ? Math.round((theme.completed / theme.total) * 100) : 0;
/** 趋势图「未填报」底色的内部系列名，不进入图例与提示框。 */
const noDataSeriesName = "__no_data__";

const charts = computed(() => {
  const trend = snapshot.value?.trend ?? [];
  const completedLabel = label("completed");
  const openLabel = label("openReported");
  const untouchedLabel = label("not_reported");

  const statusOption: EChartsOption = {
    tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
    series: [
      {
        type: "pie",
        center: ["50%", "50%"],
        radius: ["62%", "84%"],
        avoidLabelOverlap: false,
        label: { show: false },
        labelLine: { show: false },
        itemStyle: { borderWidth: 2, borderRadius: 4, borderColor: token("--el-bg-color") },
        data: stateLegend.value.map((item) => ({
          name: item.name,
          value: item.value,
          itemStyle: { color: item.color },
        })),
      },
    ],
  };

  const themeOption: EChartsOption = {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
    legend: { bottom: 0 },
    grid: { left: 8, right: 8, top: 8, containLabel: true },
    xAxis: { type: "value", minInterval: 1, axisLine: { show: false } },
    yAxis: [
      {
        type: "category",
        inverse: true,
        data: themeRows.value.map((theme) => theme.name),
        axisTick: { show: false },
        axisLine: { show: false },
        // 主题名称按宽度换行，不再截断成省略号
        axisLabel: { width: 152, overflow: "break", lineHeight: 15, interval: 0, margin: 10 },
      },
      {
        type: "category",
        position: "right",
        inverse: true,
        data: themeRows.value.map((theme) => theme.name),
        axisTick: { show: false },
        axisLine: { show: false },
        splitLine: { show: false },
        axisLabel: {
          margin: 8,
          formatter: (_value: string, index: number) =>
            `${themeProgress(themeRows.value[index] ?? { total: 0, completed: 0 })}%`,
          color: token("--el-text-color-secondary"),
        },
      },
    ],
    series: [
      {
        name: completedLabel,
        type: "bar",
        stack: "themes",
        yAxisIndex: 0,
        barMaxWidth: 14,
        itemStyle: { color: token("--el-color-primary") },
        data: themeRows.value.map((theme) => theme.completed),
      },
      {
        name: openLabel,
        type: "bar",
        stack: "themes",
        yAxisIndex: 0,
        barMaxWidth: 14,
        itemStyle: { color: token("--el-color-warning") },
        data: themeRows.value.map((theme) => theme.reported - theme.completed),
      },
      {
        name: untouchedLabel,
        type: "bar",
        stack: "themes",
        yAxisIndex: 0,
        barMaxWidth: 14,
        itemStyle: {
          color: token("--el-color-info-light-3"),
          borderRadius: [0, 3, 3, 0],
        },
        data: themeRows.value.map((theme) => theme.total - theme.reported),
      },
    ],
  };

  // 未填报季度 reported 为 0：按缺失处理（null），不画成 0，并在该区间标注「暂无数据」
  const labels = trend.map((point) => quarterLabel(point.quarter));
  const hasValue = trend.map((point) => point.reported > 0);
  const noDataLabel = label("noData");
  const trendOption: EChartsOption = {
    tooltip: {
      trigger: "axis",
      formatter: (params) => {
        const all = Array.isArray(params) ? params : [params];
        const rows = all.filter(
          (item) => item.seriesName !== noDataSeriesName && item.value != null
        );
        const title = all[0]?.name ?? "";
        return rows.length
          ? [title, ...rows.map((item) => `${item.marker}${item.seriesName}: ${item.value}`)].join(
              "<br/>"
            )
          : `${title}<br/>${noDataLabel}`;
      },
    },
    legend: { bottom: 0, data: [label("reported"), completedLabel] },
    grid: { left: 8, right: 16, top: 16, containLabel: true },
    xAxis: {
      type: "category",
      boundaryGap: false,
      data: labels,
      axisLine: { show: false },
    },
    yAxis: { type: "value", minInterval: 1 },
    series: [
      {
        name: label("reported"),
        type: "line",
        symbol: "circle",
        symbolSize: 7,
        lineStyle: { width: 2, color: token("--el-color-primary") },
        itemStyle: { color: token("--el-color-primary") },
        data: trend.map((point) => (point.reported > 0 ? point.reported : null)),
      },
      {
        name: completedLabel,
        type: "line",
        symbol: "circle",
        symbolSize: 7,
        lineStyle: { width: 2, color: token("--el-color-success") },
        itemStyle: { color: token("--el-color-success") },
        data: trend.map((point) => (point.reported > 0 ? point.completed : null)),
      },
      {
        // 分类轴上同值区间宽度为 0，改用 custom 系列按格子宽度铺出「未填报」底色
        name: noDataSeriesName,
        type: "custom",
        silent: true,
        z: 1,
        data: hasValue.map((value) => (value ? null : 1)),
        renderItem: (params) => {
          const index = params.dataIndex;
          if (hasValue[index]) return undefined;
          const coord = params.coordSys as unknown as {
            x: number;
            y: number;
            width: number;
            height: number;
          };
          let start = index;
          while (start > 0 && !hasValue[start - 1]) start -= 1;
          let end = index;
          while (end + 1 < hasValue.length && !hasValue[end + 1]) end += 1;
          const step = coord.width / Math.max(1, hasValue.length - 1);
          const x0 = Math.max(coord.x, coord.x + (start - 0.5) * step);
          const x1 = Math.min(coord.x + coord.width, coord.x + (end + 0.5) * step);
          return {
            type: "group",
            children: [
              {
                type: "rect",
                shape: { x: x0, y: coord.y, width: x1 - x0, height: coord.height },
                style: {
                  fill: token("--el-fill-color-light"),
                  stroke: token("--el-border-color-lighter"),
                  lineWidth: 1,
                  lineDash: [4, 4],
                },
              },
              {
                type: "text",
                style: {
                  text: noDataLabel,
                  x: (x0 + x1) / 2,
                  y: coord.y + 14,
                  textAlign: "center",
                  fill: token("--el-text-color-secondary"),
                  fontSize: 12,
                },
              },
            ],
          };
        },
      },
    ],
  };

  return {
    states: {
      title: label("statusChart"),
      note: label("statusChartNote"),
      hasData: stateLegend.value.length > 0,
      option: statusOption,
    },
    themes: {
      title: label("themeChart"),
      note: label("themeChartNote"),
      hasData: themeRows.value.length > 0,
      option: themeOption,
    },
    trend: {
      title: label("trendChart"),
      note: label("trendChartNote"),
      hasData: hasValue.some(Boolean),
      option: trendOption,
    },
  };
});

const columns = computed(() => [
  {
    prop: "name",
    label: label("hierarchy"),
    minWidth: 280,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "owner_name", label: label("owner"), minWidth: 104, useSlot: true },
  {
    prop: "dept_name",
    label: label("dept"),
    minWidth: 112,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "child_count", label: label("childCount"), width: 88, align: "right", useSlot: true },
  { prop: "progress_percent", label: label("quarterProgress"), minWidth: 148, useSlot: true },
  { prop: "state", label: label("executionState"), width: 104, useSlot: true },
  {
    prop: "summary",
    label: label("progressSummary"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "actions",
    label: label("viewDetail"),
    width: 84,
    align: "right",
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

onMounted(() => {
  void reload(true);
});
</script>

<style scoped>
.strategy-dashboard {
  padding-bottom: 16px;
}

/* ---------- 全局筛选 ---------- */
.filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 16px;
  align-items: flex-end;
}

.filter-field {
  display: grid;
  flex: 1 1 150px;
  gap: 6px;
  min-width: 0;
  max-width: 210px;
}

.filter-field :deep(.el-select) {
  width: 100%;
}

.filter-label {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.filter-refresh {
  margin-inline-start: auto;
}

/* ---------- KPI ---------- */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 16px;
}

.kpi-card {
  position: relative;
  display: flex;
  gap: 14px;
  align-items: center;
  min-width: 0;
  padding: 16px 18px;
  overflow: hidden;
}

.accent-danger {
  --kpi-accent: var(--el-color-danger);
}

.accent-theme {
  --kpi-accent: var(--el-color-primary);
}

.accent-warning {
  --kpi-accent: var(--el-color-warning);
}

.accent-success {
  --kpi-accent: var(--el-color-success);
}

.kpi-wave {
  position: absolute;
  right: -4%;
  bottom: -8%;
  z-index: 0;
  width: 62%;
  height: 82%;
  color: var(--kpi-accent);
  pointer-events: none;
}

.kpi-wave path {
  opacity: 0.07;
  fill: currentcolor;
}

.kpi-wave path + path {
  opacity: 0.12;
}

.kpi-icon {
  position: relative;
  z-index: 1;
  display: grid;
  flex: 0 0 auto;
  place-items: center;
  width: 44px;
  height: 44px;
  font-size: 22px;
  color: var(--kpi-accent);
  background: color-mix(in srgb, var(--kpi-accent) 12%, transparent);
  border-radius: 12px;
}

.kpi-body {
  position: relative;
  z-index: 1;
  display: grid;
  gap: 2px;
  min-width: 0;
}

.kpi-value {
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-bold);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-h1);
  color: var(--el-text-color-primary);
}

.kpi-label {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-primary);
}

.kpi-meta {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

/* ---------- 风险与异常 ---------- */
.alert-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 12px 20px;
  align-items: center;
  padding: 12px 16px;
}

.alert-title {
  display: flex;
  flex: 0 0 auto;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-color-danger);
  white-space: nowrap;
}

.alert-list {
  display: grid;
  flex: 1 1 640px;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.alert-item {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 38px;
  padding: 6px 12px;
  font-size: var(--font-size-data);
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 8px;
  transition: border-color 0.2s ease;
}

.alert-item:hover:not(:disabled),
.alert-item:focus-visible,
.alert-item[aria-pressed="true"] {
  border-color: color-mix(in srgb, currentcolor 45%, transparent);
}

.alert-item:disabled {
  cursor: default;
  opacity: 0.6;
}

.alert-label {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.alert-count {
  margin-inline-start: auto;
  font-weight: var(--font-weight-bold);
  font-variant-numeric: tabular-nums;
}

.alert-arrow {
  flex: 0 0 auto;
  opacity: 0.65;
}

/* ---------- 图表 ---------- */
.chart-grid {
  display: grid;
  grid-template-columns: 3fr 5fr 4fr;
  gap: 16px;
  align-items: stretch;
}

.panel {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
  padding: 14px 16px 12px;
}

.panel-head {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  align-items: baseline;
  min-width: 0;
}

.panel-head h2 {
  margin: 0;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.panel-note {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.states-body {
  display: flex;
  gap: 16px;
  align-items: center;
  height: 232px;
}

.donut {
  position: relative;
  flex: 1 1 auto;
  min-width: 120px;
  height: 100%;
}

.ring-total {
  position: absolute;
  inset: 50% auto auto 50%;
  display: grid;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  text-align: center;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.ring-total strong {
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-bold);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-h1);
  color: var(--el-text-color-primary);
}

.state-legend {
  display: grid;
  flex: 0 0 auto;
  gap: 12px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.state-legend li {
  display: grid;
  grid-template-columns: 8px minmax(48px, auto) 46px 30px;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
}

.legend-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.legend-name {
  white-space: nowrap;
}

.legend-value {
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
  text-align: right;
}

.chart-body {
  height: 232px;
}

.chart-empty {
  height: 232px;
}

/* ---------- 明细表 ---------- */
.table-panel {
  padding-bottom: 16px;
}

.strategy-node {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.strategy-node :deep(svg) {
  flex-shrink: 0;
}

.strategy-node.is-theme {
  font-weight: var(--font-weight-semibold);
}

.strategy-node.is-theme :deep(svg) {
  color: var(--el-color-primary);
}

.strategy-node.is-l1 :deep(svg) {
  color: var(--el-color-warning);
}

.strategy-node.is-l2 {
  color: var(--el-text-color-regular);
}

.strategy-node.is-l2 :deep(svg) {
  color: var(--el-text-color-placeholder);
}

.strategy-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.progress-cell {
  display: flex;
  gap: 8px;
  align-items: center;
}

.progress-bar {
  flex: 1;
  min-width: 40px;
}

.progress-value {
  width: 44px;
  font-variant-numeric: tabular-nums;
  text-align: right;
}

.state-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--pill-color);
  white-space: nowrap;
  background: color-mix(in srgb, var(--pill-color) 12%, transparent);
  border-radius: 999px;
}

.state-normal {
  --pill-color: var(--el-color-success);
}

.state-attention {
  --pill-color: var(--el-color-info);
}

.state-warning {
  --pill-color: var(--el-color-warning);
}

.state-risk {
  --pill-color: var(--el-color-warning-dark-2);
}

.state-severe {
  --pill-color: var(--el-color-danger);
}

.state-closed {
  --pill-color: var(--el-color-primary-light-3);
}

.state-not_reported {
  --pill-color: var(--el-color-info);
}

.muted {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

/* ---------- 详情抽屉 ---------- */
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

/* ---------- 响应式 ---------- */
@media (width <= 1560px) {
  .chart-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .chart-grid .panel:last-child {
    grid-column: 1 / -1;
  }
}

@media (width <= 1100px) {
  .kpi-grid,
  .alert-list {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 760px) {
  .kpi-grid,
  .chart-grid,
  .alert-list {
    grid-template-columns: minmax(0, 1fr);
  }

  .states-body {
    height: auto;
  }

  .donut {
    height: 220px;
  }
}
</style>
