<!--
  战略仪表盘（P4.1 1211 原型）：
  「极简页头（标题 + 周期 + 阈值配置/导出）+ 年度/季度/主责部门筛选 + 4 张 KPI + 健康度分布与部门支撑进度 + 异常与关注策略预警清单」。
  健康灯态按「季度进度 - 季度时间基准」与可配置阈值计算：绿灯正常、黄灯关注、红灯严重落后；
  进度口径来自 P4.3 一级策略季度监控，合约承接率来自二级策略的承接部门映射。
-->
<template>
  <div class="strategy-dashboard strategy-page fa-full-height gap-4">
    <!-- 筛选：年度 / 季度（含时间基准）/ 主责部门；阈值配置与导出放操作区 -->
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
        <ElButton v-if="canConfig" :icon="Setting" @click="openConfig">
          {{ label("alertConfig") }}
        </ElButton>
        <ElButton type="primary" :icon="Download" :loading="exporting" @click="exportBrief">
          {{ label("exportBrief") }}
        </ElButton>
      </template>
    </FaSearchBar>

    <!-- 历史年度只读提示 -->
    <ElAlert
      v-if="isArchived"
      class="archive-banner shrink-0"
      type="info"
      :closable="false"
      show-icon
    >
      <template #title>
        <span>{{ label("archiveHint", { period: period || "" }) }}</span>
        <ElButton link type="primary" @click="backToCurrent">{{ label("backToCurrent") }}</ElButton>
      </template>
    </ElAlert>

    <ElAlert v-if="error" :title="error" type="error" :closable="false" show-icon />
    <FaDashboardSkeleton v-if="loading && !snapshot" />

    <template v-if="snapshot">
      <!-- 4 张 KPI：平均进度 / 绿灯 / 红+黄 / 合约承接率 -->
      <section class="kpi-grid">
        <FaStatsCard
          v-for="item in cards"
          :key="item.key"
          compact
          :title="item.label"
          :value="item.value"
          :description="item.description"
          :tip="item.key === 'alert' ? thresholdHint : undefined"
          :tone="item.tone"
          :trend="item.trend"
        />
      </section>

      <section class="chart-grid">
        <!-- 一级策略季度健康度分布 -->
        <FaChartCard
          :title="label('healthChart')"
          :empty="!snapshot.summary.total"
          :empty-text="label('emptyHealth')"
          min-height="360px"
          heading="h2"
        >
          <template #title
            >{{ label("healthChart") }} <FaInfoTip :content="label('healthChartNote')"
          /></template>
          <div class="health-body">
            <div class="health-donut">
              <FaRingChart
                :data="healthData"
                :show-legend="false"
                height="100%"
                :radius="['57%', '87%']"
                :center-text="String(snapshot.summary.total)"
              />
            </div>
            <FaStatGroup legend class="health-legend" :items="legendItems" @select="toggleLight" />
          </div>
        </FaChartCard>

        <!-- 各主责部门战略支撑进度 -->
        <FaCard as="section" class="dept-card" :title="label('deptChart')" heading="h2">
          <template #actions
            ><span class="fa-stat-caption">{{
              label("benchmarkLine", { value: benchmark })
            }}</span></template
          >
          <div v-if="snapshot.depts.length" class="dept-list">
            <button
              v-for="dept in snapshot.depts"
              :key="dept.dept"
              type="button"
              class="dept-row"
              :class="{ 'is-active': deptName === dept.dept }"
              @click="toggleDept(dept.dept)"
            >
              <div class="dept-top">
                <span class="dept-name">{{ dept.dept }}</span>
                <div class="dept-meta">
                  <span>{{ label("deptL1", { count: dept.total }) }}</span>
                  <span>
                    {{
                      label("deptLights", { green: dept.green, yellow: dept.yellow, red: dept.red })
                    }}
                  </span>
                  <strong :style="{ color: deptColor(dept) }">{{ dept.avg_progress }}%</strong>
                </div>
              </div>
              <ElProgress
                :percentage="dept.avg_progress"
                :stroke-width="8"
                :show-text="false"
                :color="deptColor(dept)"
              />
            </button>
          </div>
          <ElEmpty v-else :image-size="66" :description="label('emptyDept')" />
        </FaCard>
      </section>

      <!-- 异常与关注策略预警清单 -->
      <FaCard as="section" class="alert-card">
        <FaTableHeader
          v-model:showSearchBar="showSearchBar"
          layout="search,refresh,fullscreen"
          :loading="loading"
          @refresh="reload"
        >
          <template #left>
            <div class="flex flex-wrap items-center gap-3">
              <b class="text-sm">{{ alertTitle }}</b>
              <ElRadioGroup v-model="alertFilter" size="small">
                <ElRadioButton value="alert">{{ label("tabAlert") }}</ElRadioButton>
                <ElRadioButton value="red">{{ label("tabRed") }}</ElRadioButton>
                <ElRadioButton value="yellow">{{ label("tabYellow") }}</ElRadioButton>
                <ElRadioButton value="all">{{ label("tabAll") }}</ElRadioButton>
              </ElRadioGroup>
            </div>
          </template>
        </FaTableHeader>
        <FaTable
          :data="alertRows"
          :columns="columns"
          row-key="id"
          :empty-text="label('emptyAlerts')"
          empty-height="180px"
          disable-row-drag
        >
          <template #name="{ row }">
            <div class="alert-name">
              <span class="code-badge">{{ row.code || "—" }}</span>
              <span class="alert-name__text">{{ row.name }}</span>
            </div>
          </template>
          <template #strategy_name="{ row }">
            <ElTag size="small" type="info" effect="plain">{{ row.strategy_name }}</ElTag>
          </template>
          <template #dept="{ row }">
            <span>{{ row.dept }}</span>
            <div v-if="row.emt" class="alert-sub">{{ label("emt", { name: row.emt }) }}</div>
          </template>
          <template #percent="{ row }">
            <strong>{{ row.percent == null ? "—" : `${row.percent}%` }}</strong>
            <div
              v-if="row.lag != null"
              class="alert-sub"
              :class="row.lag < 0 ? 'is-down' : 'is-up'"
            >
              {{ row.lag >= 0 ? `+${row.lag}%` : `${row.lag}%` }} vs {{ label("benchmark") }}
            </div>
          </template>
          <template #light="{ row }">
            <span class="light-tag" :class="`is-${row.light}`">{{ lightLabel(row.light) }}</span>
          </template>
          <template #note="{ row }">
            <div class="alert-note" :title="noteText(row)">
              <div v-if="row.actual" class="alert-note__actual">{{ row.actual }}</div>
              <div v-if="row.risk" class="alert-note__risk">
                {{ label("riskPrefix") }}{{ row.risk }}
              </div>
              <span v-if="!row.actual && !row.risk" class="muted">—</span>
            </div>
          </template>
          <template #actions="{ row }">
            <ElButton link type="primary" @click="openDetail(row)">{{
              label("viewDetail")
            }}</ElButton>
          </template>
        </FaTable>
      </FaCard>
    </template>

    <!-- 一级策略执行详情 -->
    <FaDrawer v-model="drawerOpen" :title="drawerTitle" size="min(560px, 100vw)">
      <template v-if="drawerRow">
        <div class="detail-sub">{{ drawerSub }}</div>
        <dl class="detail-grid">
          <div v-for="item in drawerFields" :key="item.name">
            <dt>{{ item.name }}</dt>
            <dd>{{ item.value || "—" }}</dd>
          </div>
        </dl>
        <div class="quarter-title">
          {{ label("quarterTitle", { quarter: quarterLabel(snapshotQuarter) }) }}
        </div>
        <p class="quarter-note">
          {{ currentQuarter?.actual || "—" }}
          <template v-if="currentQuarter?.risk">
            <br />{{ label("riskPrefix") }}{{ currentQuarter.risk }}
          </template>
        </p>
        <div class="quarter-title">{{ label("quarterTrack") }}</div>
        <div class="quarter-track">
          <div
            v-for="item in drawerRow.quarters"
            :key="item.quarter"
            class="quarter-box"
            :class="{ 'is-current': item.quarter === snapshotQuarter }"
          >
            <span class="quarter-box__label">{{ quarterLabel(item.quarter) }}</span>
            <strong class="quarter-box__value">{{
              item.percent == null ? "—" : `${item.percent}%`
            }}</strong>
            <span class="light-tag" :class="`is-${item.light}`">{{ lightLabel(item.light) }}</span>
          </div>
        </div>
      </template>
      <template #footer>
        <ElButton @click="goMap">{{ label("viewOnMap") }}</ElButton>
        <ElButton type="primary" @click="drawerOpen = false">{{ label("done") }}</ElButton>
      </template>
    </FaDrawer>

    <!-- 预警阈值配置（系统管理员 / 战略管理角色） -->
    <FaDialog v-model="configOpen" :title="label('configTitle')" width="440px">
      <ElForm label-position="top">
        <ElFormItem :label="label('configYellow')">
          <ElInputNumber v-model="config.yellow" :min="1" :max="30" :step="1" />
        </ElFormItem>
        <ElFormItem :label="label('configRed')">
          <ElInputNumber v-model="config.red" :min="5" :max="50" :step="1" />
        </ElFormItem>
      </ElForm>
      <template #footer>
        <ElButton @click="configOpen = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="savingConfig" @click="saveConfig">
          {{ label("configSave") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import "../strategy.scss";
import { computed, onMounted, ref } from "vue";
import { useMutationObserver } from "@vueuse/core";
import { getCssVar } from "@utils";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { Download, Setting } from "@element-plus/icons-vue";
import * as XLSX from "xlsx";
import { ElMessage } from "element-plus";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { useUserStore } from "@stores";
import PerfStrategyDashboardAPI, {
  type StrategyAlertThresholds,
  type StrategyDashboardData,
  type StrategyDashboardDept,
  type StrategyDashboardItem,
  type StrategyDashboardParams,
  type StrategyHealthLight,
} from "@/api/module_perf/strategy-dashboard";
import type { PerfTrackingQuarter } from "@/api/module_perf/strategy";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

defineOptions({ name: "ModulePerfStrategyDashboard", inheritAttrs: false });

const { t } = useI18n();
const router = useRouter();
const userStore = useUserStore();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.dashboard.${key}`, params ?? {});
const quarterLabel = (value?: PerfTrackingQuarter) =>
  value ? t(`module_perf.strategy.tracking.${value}`) : "—";

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4"];
const BENCHMARKS: Record<string, number> = { q1: 25, q2: 50, q3: 75, q4: 100, year: 100 };
// ECharts 需要实际色值，主题切换时与图例同步更新。
const readChartGreen = () => getCssVar("--brand-chart-3").trim();
const chartGreen = ref(readChartGreen());
useMutationObserver(
  document.documentElement,
  () => {
    chartGreen.value = readChartGreen();
  },
  { attributeFilter: ["class"] }
);
const LIGHT_COLORS = {
  yellow: "#D97706",
  red: "#DC2626",
  unreported: "#94A3B8",
};

type AlertFilter = "alert" | "red" | "yellow" | "all" | "green" | "unreported";

const snapshot = ref<StrategyDashboardData>();
const period = ref<string>();
const quarter = ref<PerfTrackingQuarter>();
const deptName = ref<string>();
const showSearchBar = ref(true);
/** 筛选表单（未提交）：点「查询」才写入 period / quarter / deptName 并重新取数。 */
const searchForm = ref<{
  period?: string;
  quarter?: PerfTrackingQuarter;
  dept_name?: string;
}>({});

// 战略仪表盘：年度、季度与部门筛选随每次提问同步给 AI。
useAgentBusinessContext(() => ({
  year: searchForm.value.period
    ? Number.parseInt(searchForm.value.period, 10) || searchForm.value.period
    : undefined,
  quarter: searchForm.value.quarter,
  dept_name: searchForm.value.dept_name || undefined,
}));
const loading = ref(false);
const error = ref("");
const exporting = ref(false);
const savingConfig = ref(false);
const alertFilter = ref<AlertFilter>("alert");
const drawerOpen = ref(false);
const drawerRow = ref<StrategyDashboardItem>();
const configOpen = ref(false);
const config = ref<StrategyAlertThresholds>({ yellow: 5, red: 15 });
let requestId = 0;

const currentPeriod = computed(() => snapshot.value?.options?.current_period ?? undefined);
const isArchived = computed(
  () => !!period.value && !!currentPeriod.value && period.value !== currentPeriod.value
);
const benchmark = computed(
  () =>
    snapshot.value?.benchmark ?? BENCHMARKS[snapshot.value?.quarter ?? quarter.value ?? "q1"] ?? 0
);
const thresholdHint = computed(() =>
  label("thresholdHint", {
    yellow: snapshot.value?.thresholds.yellow ?? 5,
    red: snapshot.value?.thresholds.red ?? 15,
  })
);
const quarterOptions = computed(() =>
  QUARTERS.map((value) => ({
    value,
    label: `${value.toUpperCase()}（${label("benchmarkSuffix", { value: BENCHMARKS[value] ?? 0 })}）`,
  }))
);
const periodOptions = computed(() => {
  const current = snapshot.value?.options?.current_period;
  return (snapshot.value?.options?.periods ?? []).map((value) => ({
    value,
    label: current
      ? `${value}（${value === current ? label("yearCurrent") : label("yearHistory")}）`
      : value,
  }));
});
const deptOptions = computed(() => snapshot.value?.options?.depts ?? []);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: label("year"),
    key: "period",
    type: "select",
    props: { placeholder: label("year"), filterable: true, options: periodOptions.value },
    span: 4,
  },
  {
    label: label("quarter"),
    key: "quarter",
    type: "select",
    props: { placeholder: label("quarter"), options: quarterOptions.value },
    span: 4,
  },
  {
    label: label("dept"),
    key: "dept_name",
    type: "select",
    props: {
      placeholder: label("allDepts"),
      clearable: true,
      filterable: true,
      options: deptOptions.value.map((value) => ({ value, label: value })),
    },
    span: 4,
  },
]);

const canConfig = computed(() => {
  const roles = (userStore.info?.roles ?? []).map((role: { code?: string }) => role.code ?? "");
  return Boolean(userStore.basicInfo.admin_privilege) || roles.includes("strategy_admin");
});

const summary = computed(
  () =>
    snapshot.value?.summary ?? {
      total: 0,
      reported: 0,
      unreported: 0,
      avg_progress: 0,
      green: 0,
      yellow: 0,
      red: 0,
      contract_total: 0,
      contract_linked: 0,
    }
);
const contractRate = computed(() =>
  summary.value.contract_total
    ? Math.round((summary.value.contract_linked / summary.value.contract_total) * 100)
    : 0
);
const percentOf = (value: number) =>
  summary.value.total ? Math.round((value / summary.value.total) * 100) : 0;

const cards = computed(() => {
  const diff = summary.value.avg_progress - benchmark.value;
  return [
    {
      key: "avg",
      label: label("statAvg"),
      value: `${summary.value.avg_progress}%`,
      description: `${
        diff >= 0
          ? label("aheadBenchmark", { value: diff })
          : label("behindBenchmark", { value: Math.abs(diff) })
      }（${label("benchmark")} ${benchmark.value}%）`,
      trend: {
        label: label("statAvgTrend", { count: summary.value.total }),
        tone: "primary" as const,
      },

      tone: "primary" as const,
    },
    {
      key: "green",
      label: label("statGreen"),
      value: summary.value.green,
      description: label("statGreenSub", { percent: percentOf(summary.value.green) }),
      trend: { label: label("lightGreen"), tone: "success" as const },

      tone: "success" as const,
    },
    {
      key: "alert",
      label: label("statAlert"),
      value: summary.value.red + summary.value.yellow,
      description:
        label("statAlertSub", { red: summary.value.red, yellow: summary.value.yellow }) +
        (summary.value.unreported
          ? ` · ${label("statUnreported", { count: summary.value.unreported })}`
          : ""),
      trend: {
        label: summary.value.red ? label("needAttention") : label("controllable"),
        tone: summary.value.red ? ("danger" as const) : ("warning" as const),
      },

      tone: summary.value.red ? ("danger" as const) : ("warning" as const),
    },
    {
      key: "contract",
      label: label("statContract"),
      value: `${contractRate.value}%`,
      description: label("statContractSub", {
        linked: summary.value.contract_linked,
        total: summary.value.contract_total,
      }),
      tone: "info" as const,
    },
  ];
});

const healthLegend = computed(() => {
  const rows: { key: StrategyHealthLight; name: string; value: number }[] = [
    { key: "green", name: label("legendGreen"), value: summary.value.green },
    { key: "yellow", name: label("legendYellow"), value: summary.value.yellow },
    { key: "red", name: label("legendRed"), value: summary.value.red },
  ];
  if (summary.value.unreported) {
    rows.push({
      key: "unreported",
      name: label("legendUnreported"),
      value: summary.value.unreported,
    });
  }
  return rows.map((item) => ({ ...item, percent: percentOf(item.value) }));
});

const legendItems = computed(() =>
  healthLegend.value.map((item) => ({
    key: item.key,
    label: item.name,
    value: item.value,
    description: item.percent + "%",
    color: lightColor(item.key),
    active: alertFilter.value === item.key,
  }))
);
const lightColor = (light: StrategyHealthLight) =>
  light === "green" ? chartGreen.value : LIGHT_COLORS[light];
const lightLabel = (light: StrategyHealthLight) =>
  t(`module_perf.strategy.dashboard.light.${light}`);
const deptColor = (dept: StrategyDashboardDept) =>
  dept.red > 0 ? LIGHT_COLORS.red : dept.yellow > 0 ? LIGHT_COLORS.yellow : "var(--brand-blue-ink)";

const healthData = computed(() =>
  healthLegend.value.map(({ name, value, key }) => ({
    name,
    value,
    itemStyle: { color: lightColor(key) },
  }))
);

const alertRows = computed(() => {
  const rows = snapshot.value?.rows ?? [];
  const filtered =
    alertFilter.value === "alert"
      ? rows.filter((row) => row.light === "red" || row.light === "yellow")
      : alertFilter.value === "all"
        ? rows
        : rows.filter((row) => row.light === alertFilter.value);
  const order: Record<StrategyHealthLight, number> = {
    red: 0,
    yellow: 1,
    unreported: 2,
    green: 3,
  };
  return filtered
    .slice()
    .sort((a, b) => order[a.light] - order[b.light] || (a.lag ?? 0) - (b.lag ?? 0));
});
const alertTitle = computed(() => label("alertTable", { count: alertRows.value.length }));
const noteText = (row: StrategyDashboardItem) =>
  [row.actual, row.risk ? `${label("riskPrefix")}${row.risk}` : ""].filter(Boolean).join("\n");

const columns = computed(() => [
  {
    prop: "name",
    label: label("colName"),
    minWidth: 240,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "strategy_name", label: label("colStrategy"), minWidth: 150, useSlot: true },
  { prop: "dept", label: label("colDept"), minWidth: 140, useSlot: true },
  { prop: "percent", label: label("colPercent"), width: 128, useSlot: true },
  { prop: "light", label: label("colLight"), width: 108, useSlot: true },
  { prop: "note", label: label("colNote"), minWidth: 240, useSlot: true },
  {
    prop: "actions",
    label: label("colActions"),
    width: 108,
    align: "right" as const,
    fixed: "right" as const,
    useSlot: true,
  },
]);

const drawerTitle = computed(() =>
  drawerRow.value ? `${drawerRow.value.code || "—"} · ${drawerRow.value.name}` : ""
);
const drawerSub = computed(() =>
  drawerRow.value
    ? label("drawerSub", {
        period: snapshot.value?.period ?? "",
        strategy: drawerRow.value.strategy_name,
      })
    : ""
);
const drawerFields = computed(() => {
  const row = drawerRow.value;
  if (!row) return [];
  return [
    { name: label("colDept"), value: row.dept },
    { name: label("emtShort"), value: row.emt },
    { name: label("ownerShort"), value: row.owner_name },
    { name: label("l2Count"), value: `${row.l2_total} 项` },
    {
      name: label("contractLinked"),
      value: label("contractLinkedValue", { linked: row.l2_linked, total: row.l2_total }),
    },
  ];
});
const snapshotQuarter = computed(() => snapshot.value?.quarter ?? quarter.value ?? "q1");
const currentQuarter = computed(() =>
  drawerRow.value?.quarters.find((item) => item.quarter === snapshotQuarter.value)
);

function toggleLight(light: StrategyHealthLight) {
  alertFilter.value = light;
}
function toggleDept(dept: string) {
  deptName.value = deptName.value === dept ? undefined : dept;
  void reload();
}

function openDetail(row: StrategyDashboardItem) {
  drawerRow.value = row;
  drawerOpen.value = true;
}
function goMap() {
  void router.push("/strategy/map");
}

async function reload() {
  const id = ++requestId;
  loading.value = true;
  error.value = "";
  const params: StrategyDashboardParams = {
    period: period.value,
    quarter: quarter.value,
    dept_name: deptName.value,
    include_options: true,
  };
  try {
    const res = await PerfStrategyDashboardAPI.getDashboard(params);
    if (id !== requestId) return;
    snapshot.value = res.data.data;
    period.value = snapshot.value.period ?? undefined;
    quarter.value = snapshot.value.quarter;
    // 服务端解析出的周期与季度回填表单，避免下拉与已加载数据不一致
    searchForm.value.period = period.value;
    searchForm.value.quarter = quarter.value;
  } catch {
    if (id === requestId) error.value = t("module_perf.common.errorDesc");
  } finally {
    if (id === requestId) loading.value = false;
  }
}

/** 提交筛选：切换年度时季度与部门回到默认，其余情况按表单取值。 */
function handleSearch() {
  if (searchForm.value.period !== period.value) {
    searchForm.value.quarter = undefined;
    searchForm.value.dept_name = undefined;
  }
  period.value = searchForm.value.period;
  quarter.value = searchForm.value.quarter;
  deptName.value = searchForm.value.dept_name;
  void reload();
}

function handleReset() {
  searchForm.value = { period: currentPeriod.value };
  void handleSearch();
}

function backToCurrent() {
  searchForm.value = { period: currentPeriod.value };
  void handleSearch();
}

function openConfig() {
  config.value = {
    yellow: snapshot.value?.thresholds.yellow ?? 5,
    red: snapshot.value?.thresholds.red ?? 15,
  };
  configOpen.value = true;
}
async function saveConfig() {
  if (config.value.yellow >= config.value.red) {
    ElMessage.warning(label("configOrder"));
    return;
  }
  savingConfig.value = true;
  try {
    await PerfStrategyDashboardAPI.saveAlertConfig(config.value);
    ElMessage.success(label("configSaved"));
    configOpen.value = false;
    await reload();
  } finally {
    savingConfig.value = false;
  }
}

/** 导出战略执行简报：核心指标、当前预警清单、全部策略季度轨迹。 */
async function exportBrief() {
  if (!snapshot.value) return;
  exporting.value = true;
  try {
    const book = XLSX.utils.book_new();
    const kpiSheet = XLSX.utils.aoa_to_sheet([
      [label("title"), label("exportValue")],
      [label("statAvg"), `${summary.value.avg_progress}%`],
      [label("benchmark"), `${benchmark.value}%`],
      [label("statGreen"), `${summary.value.green}（${percentOf(summary.value.green)}%）`],
      [label("legendYellow"), summary.value.yellow],
      [label("legendRed"), summary.value.red],
      [label("legendUnreported"), summary.value.unreported],
      [label("statContract"), `${contractRate.value}%`],
      [
        label("statContractSub", {
          linked: summary.value.contract_linked,
          total: summary.value.contract_total,
        }),
        "",
      ],
      [
        label("thresholdHint", {
          yellow: snapshot.value.thresholds.yellow,
          red: snapshot.value.thresholds.red,
        }),
        "",
      ],
    ]);
    XLSX.utils.book_append_sheet(book, kpiSheet, label("exportKpiSheet"));

    const alertSheet = XLSX.utils.aoa_to_sheet([
      [
        label("colName"),
        label("colStrategy"),
        label("colDept"),
        label("emtShort"),
        label("colPercent"),
        label("colLight"),
        label("colNote"),
      ],
      ...alertRows.value.map((row) => [
        `${row.code || ""} ${row.name}`.trim(),
        row.strategy_name,
        row.dept,
        row.emt ?? "",
        row.percent == null ? "" : `${row.percent}%`,
        lightLabel(row.light),
        [row.actual, row.risk ? `${label("riskPrefix")}${row.risk}` : ""].filter(Boolean).join(" "),
      ]),
    ]);
    XLSX.utils.book_append_sheet(book, alertSheet, label("exportAlertSheet"));

    const detailSheet = XLSX.utils.aoa_to_sheet([
      [
        label("colName"),
        label("colStrategy"),
        label("colDept"),
        ...QUARTERS.map((value) => `${value.toUpperCase()}${label("exportPercent")}`),
        label("colLight"),
      ],
      ...(snapshot.value.rows ?? []).map((row) => [
        `${row.code || ""} ${row.name}`.trim(),
        row.strategy_name,
        row.dept,
        ...QUARTERS.map((value) => {
          const point = row.quarters.find((item) => item.quarter === value);
          return point?.percent == null ? "" : `${point.percent}%`;
        }),
        lightLabel(row.light),
      ]),
    ]);
    XLSX.utils.book_append_sheet(book, detailSheet, label("exportDetailSheet"));

    XLSX.writeFile(
      book,
      `${label("title")}-${snapshot.value.period || ""}-${snapshot.value.quarter.toUpperCase()}.xlsx`
    );
    ElMessage.success(label("exported"));
  } catch {
    ElMessage.error(label("exportFailed"));
  } finally {
    exporting.value = false;
  }
}

onMounted(() => {
  void reload();
});
</script>

<style scoped>
/* ---------- KPI ---------- */
.kpi-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--fa-card-gap);
}

/* ---------- 图表 ---------- */
.chart-grid {
  display: grid;
  grid-template-columns: minmax(400px, 2fr) minmax(0, 3fr);
  gap: var(--fa-card-gap);
}

.health-body {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: var(--fa-card-gap);
  place-content: center;
  align-items: center;
  container-type: inline-size;
}

.health-donut {
  flex: none;
  width: min(46cqi, 320px);
  aspect-ratio: 1;
}

.health-legend {
  flex: 1 1 210px;
  min-width: 0;
  max-width: 320px;
}

@container (width < 430px) {
  .health-donut {
    width: min(100%, 206px);
  }

  .health-legend {
    flex-basis: 100%;
  }
}

.dept-list {
  display: grid;
  gap: 10px;
  align-content: start;
  max-height: 360px;
  padding-right: 4px;
  overflow-y: auto;
}

.dept-row {
  display: grid;
  gap: 6px;
  padding: 8px 10px;
  text-align: start;
  cursor: pointer;
  background: none;
  border: 1px solid transparent;
  border-radius: 8px;
  transition: background-color 0.2s ease;
}

.dept-row:hover,
.dept-row.is-active {
  background: var(--el-fill-color-light);
}

.dept-top {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: baseline;
  justify-content: space-between;
}

.dept-name {
  font-weight: var(--font-weight-medium);
}

.dept-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: baseline;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.dept-meta strong {
  min-width: 38px;
  text-align: end;
}

/* ---------- 预警清单 ---------- */
.alert-name {
  display: grid;
  gap: 4px;
  justify-items: start;
  min-width: 0;
}

.alert-name__text {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-weight: var(--font-weight-medium);
  line-height: 1.4;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
}

.code-badge {
  flex: none;
  padding: 1px 7px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.alert-sub {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.alert-sub.is-down {
  color: var(--el-color-danger);
}

.alert-sub.is-up {
  color: var(--el-color-success);
}

.alert-note {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 3;
  font-size: var(--font-size-caption);
  line-height: 1.45;
  color: var(--el-text-color-regular);
  -webkit-box-orient: vertical;
}

.alert-note__actual {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.alert-note__risk {
  color: var(--el-color-warning-dark-2);
}

.light-tag {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 2px 8px;
  font-size: var(--font-size-caption);
  white-space: nowrap;
  border-radius: 999px;
}

.light-tag.is-green {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
}

.light-tag.is-yellow {
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
}

.light-tag.is-red {
  color: var(--el-color-danger-dark-2);
  background: var(--el-color-danger-light-9);
}

.light-tag.is-unreported {
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
}

/* ---------- 详情抽屉 ---------- */
.detail-sub {
  margin-bottom: 12px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin: 0 0 16px;
}

.detail-grid dt {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.detail-grid dd {
  margin: 2px 0 0;
  font-size: var(--font-size-body);
}

.quarter-title {
  margin: 16px 0 8px;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
}

.quarter-note {
  margin: 0;
  font-size: var(--font-size-data);
  line-height: 1.6;
  color: var(--el-text-color-regular);
  white-space: pre-wrap;
}

.quarter-track {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}

.quarter-box {
  display: grid;
  gap: 4px;
  justify-items: center;
  padding: 8px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.quarter-box.is-current {
  border-color: var(--el-color-primary);
}

.quarter-box__label {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.quarter-box__value {
  font-size: var(--font-size-h3);
}

.muted {
  color: var(--el-text-color-secondary);
}

@media (width <= 1200px) {
  .kpi-grid,
  .chart-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 768px) {
  .kpi-grid,
  .chart-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
