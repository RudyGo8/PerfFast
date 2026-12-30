<!--
  仪表盘（P4.1 1215 评审修改版 V2）：
  「精简筛选栏 + 4 张可下钻统计卡 + 双独立环形图 + 各战略一级策略推进情况 + 7 列监控清单 + 下钻弹窗/详情抽屉」。
  展示口径沿用 V2 原型：风险 6 态、进度 7 态；数据来自 /perf/strategy/dashboard（全年度取最新已填报季度）。
-->
<template>
  <div class="strategy-dashboard strategy-page fa-full-height">
    <ElAlert v-if="error" type="error" :closable="false" show-icon class="shrink-0">
      <template #title>
        <span class="inline-flex flex-wrap items-center gap-2">
          <span>{{ error }}</span>
          <ElButton link type="primary" size="small" @click="reload">
            {{ label("retry") }}
          </ElButton>
        </span>
      </template>
    </ElAlert>

    <FaDashboardSkeleton v-if="loading && !snapshot" />

    <template v-if="snapshot">
      <!-- 历史年度只读提示 -->
      <ElAlert v-if="isArchived" type="warning" :closable="false" show-icon class="shrink-0">
        <template #title>
          <span class="inline-flex flex-wrap items-center gap-2">
            <span>{{ label("archiveHint") }}</span>
            <ElButton size="small" @click="backToCurrent">
              {{ label("backToCurrent", { year: currentYearText }) }}
            </ElButton>
          </span>
        </template>
      </ElAlert>

      <!-- 顶部精简筛选与操作栏 -->
      <FaSearchBar
        class="shrink-0"
        :model-value="filterForm"
        :items="filterItems"
        :show-search="false"
        :show-reset="false"
        :show-expand="false"
        :is-expand="false"
      >
        <template #period>
          <ElSelect v-model="period" :placeholder="label('year')" @change="onPeriodChange">
            <ElOption
              v-for="item in periodOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </template>
        <template #quarter>
          <ElSelect v-model="quarter" @change="onPeriodModeChange">
            <ElOption
              v-for="item in quarterOptions"
              :key="item.value"
              :label="item.label"
              :value="item.value"
            />
          </ElSelect>
        </template>
        <template #dept_name>
          <ElSelect v-model="org" clearable :placeholder="label('allOrgs')" @change="onOrgChange">
            <ElOption v-for="item in orgOptions" :key="item" :label="item" :value="item" />
          </ElSelect>
        </template>
        <template #actions>
          <ElButton
            v-if="canExport"
            type="primary"
            :icon="Download"
            :loading="exporting"
            @click="exportBrief"
          >
            {{ label("exportBrief") }}
          </ElButton>
        </template>
      </FaSearchBar>

      <!-- 4 张可下钻核心统计卡 -->
      <section class="stats-row">
        <FaStatsCard
          compact
          clickable
          tone="primary"
          :title="label('statStrategy')"
          :value="strategies.length"
          :unit="label('unitItem')"
          :description="label('drillHint')"
          @activate="openDrill('strategy')"
        />
        <FaStatsCard
          compact
          clickable
          tone="primary"
          :title="label('statL1')"
          :value="level1.length"
          :unit="label('unitItem')"
          :description="label('drillHint')"
          @activate="openDrill('l1')"
        />
        <FaStatsCard
          compact
          clickable
          tone="primary"
          :title="label('statL2')"
          :value="level2.length"
          :unit="label('unitItem')"
          :description="label('drillHint')"
          @activate="openDrill('l2')"
        />
        <FaStatsCard
          compact
          clickable
          tone="success"
          :title="label('statContract')"
          :value="`${contractRate}%`"
          @activate="openDrill('contract')"
        >
          <template #footer>
            <div class="contract-footer">
              <div class="contract-footer__row">
                <span>
                  {{ label("contractSub", { linked: contractedCount, total: level2.length }) }}
                </span>
                <span class="drill-hint">{{ label("drillHint") }}</span>
              </div>
              <div class="mini-badges">
                <span class="mini-badge is-done">
                  {{ label("contractDone", { count: contractedCount }) }}
                </span>
                <span v-if="pendingCount > 0" class="mini-badge is-pending">
                  {{ label("contractPending", { count: pendingCount }) }}
                </span>
                <span v-else class="mini-badge is-done-all">{{ label("contractAllDone") }}</span>
              </div>
            </div>
          </template>
        </FaStatsCard>
      </section>

      <!-- 双栏独立环形图 -->
      <section class="donuts-grid">
        <FaChartCard
          :title="label('riskChart')"
          :description="label('chartHint')"
          :empty="!riskLegend.length"
          :empty-text="label('emptyChart')"
          min-height="220px"
        >
          <template #actions>
            <span class="tag tag-gray">{{ label("riskChartTag") }}</span>
          </template>
          <div class="donut-wrap">
            <div class="donut-box">
              <FaRingChart
                :data="riskChartData"
                :show-legend="false"
                height="100%"
                :radius="ringRadius"
                :center-text="riskShare"
                :center-caption="label('riskShare')"
                :value-unit="label('unitItem')"
                hover-center
              />
            </div>
            <FaStatGroup
              legend
              class="donut-legend"
              :items="riskLegendItems"
              @select="toggleDrillRisk"
            />
          </div>
        </FaChartCard>

        <FaChartCard
          :title="label('progChart')"
          :description="label('chartHint')"
          :empty="!progLegend.length"
          :empty-text="label('emptyChart')"
          min-height="220px"
        >
          <template #actions>
            <span class="tag tag-gray">{{ label("progChartTag") }}</span>
          </template>
          <div class="donut-wrap">
            <div class="donut-box">
              <FaRingChart
                :data="progChartData"
                :show-legend="false"
                height="100%"
                :radius="ringRadius"
                :center-text="progShare"
                :center-caption="label('progShare')"
                :value-unit="label('unitItem')"
                hover-center
              />
            </div>
            <FaStatGroup
              legend
              class="donut-legend"
              :items="progLegendItems"
              @select="toggleDrillProg"
            />
          </div>
        </FaChartCard>
      </section>

      <!-- 各战略一级策略推进情况 -->
      <FaCard :title="label('strategyProgress')">
        <template #actions>
          <span class="tag tag-gray">
            {{ label("strategyCountTag", { count: strategyRows.length }) }}
          </span>
        </template>
        <div v-if="strategyRows.length" class="strategy-progress-list">
          <button
            v-for="row in strategyRows"
            :key="row.id"
            type="button"
            class="strat-row"
            :class="{ active: drillStrategyId === row.id }"
            @click="toggleDrillStrategy(row.id)"
          >
            <div class="strat-top">
              <span class="strat-left">
                <span class="strat-title">{{ row.name }}</span>
                <span v-if="row.chief" class="strat-chief-pill">
                  {{ label("strategyChief", { name: row.chief }) }}
                </span>
                <span class="strat-count">
                  {{ label("strategyL1Count", { count: row.items.length }) }}
                </span>
              </span>
              <span class="strat-meta">
                <span
                  v-for="badge in row.badges"
                  :key="badge.key"
                  class="mini-badge"
                  :style="{ background: badge.bg, color: badge.tc }"
                >
                  {{ badge.label }} {{ badge.count }}
                </span>
                <strong class="strat-pct">
                  {{ row.reportedCount ? `${row.avgPct}%` : "—" }}
                </strong>
              </span>
            </div>
            <div class="progress-track">
              <div class="progress-fill" :style="{ width: `${Math.min(row.avgPct, 100)}%` }" />
            </div>
          </button>
        </div>
        <div v-else class="empty-state">{{ label("emptyStrategyProgress") }}</div>
      </FaCard>

      <!-- 一级策略执行与风险监控清单 -->
      <FaCard class="fa-table-card list-card">
        <FaTableHeader class="list-header" layout="refresh" :loading="loading" @refresh="reload">
          <template #left>
            <div class="list-header__left">
              <h3 class="fa-card-title">{{ label("listTitle") }}</h3>
              <span class="card-sub">
                {{ label("listCount", { count: monitorRows.length }) }}
              </span>
              <div class="tab-pills">
                <button
                  v-for="tab in listTabs"
                  :key="tab.key"
                  type="button"
                  class="tab-pill"
                  :class="{ active: listTab === tab.key }"
                  @click="setListTab(tab.key)"
                >
                  {{ tab.label }}
                </button>
              </div>
            </div>
          </template>
        </FaTableHeader>

        <div v-if="activeFilterParts.length" class="active-filter-bar">
          <span>{{ label("activeFilter", { text: activeFilterParts.join(" ｜ ") }) }}</span>
          <button type="button" class="link-btn" @click="clearDrillFilters">
            {{ label("clearFilter") }}
          </button>
        </div>

        <FaTable
          :data="monitorRows"
          :columns="monitorColumns"
          :empty-text="label('emptyList')"
          empty-height="120px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #strategy_name="{ row }">
            <span class="tag tag-teal">{{ row.strategy_name }}</span>
          </template>
          <template #owner_name="{ row }">
            <span class="cell-owner">{{ row.chief || "—" }}</span>
          </template>
          <template #progress="{ row }">
            <span
              class="pill"
              :style="{
                background: gradeCfg(row.snapGradeKey).bg,
                color: gradeCfg(row.snapGradeKey).tc,
              }"
            >
              {{ gradeCfg(row.snapGradeKey).label }}
            </span>
            <div v-if="row.snapshot.percent != null" class="cell-percent">
              {{ label("percentLine", { percent: row.snapshot.percent }) }}
              <span v-if="isAnnual && row.snapshot.quarter" class="cell-percent-src">
                ({{ row.snapshot.quarter.toUpperCase() }})
              </span>
            </div>
            <div v-else class="cell-percent">—</div>
          </template>
          <template #risk="{ row }">
            <span
              class="pill"
              :style="{
                background: riskCfgOf(row.snapRiskKey).bg,
                color: riskCfgOf(row.snapRiskKey).tc,
              }"
            >
              {{ riskCfgOf(row.snapRiskKey).label }}
            </span>
          </template>
          <template #actual="{ row }">
            <template v-if="row.snapshot.actual">
              <span
                v-if="isAnnual && row.snapshot.recorded && row.snapshot.quarter"
                class="q-source-tag"
              >
                {{ label("sourceQuarterTag", { quarter: row.snapshot.quarter.toUpperCase() }) }}
              </span>
              <span>{{ row.snapshot.actual }}</span>
            </template>
            <span v-else class="muted-italic">{{ label("noActual") }}</span>
          </template>
          <template #actions="{ row }">
            <button type="button" class="link-btn" @click="openDetail(row)">
              {{ label("viewDetail") }}
            </button>
          </template>
        </FaTable>
      </FaCard>
    </template>

    <!-- 统计卡下钻明细弹窗 -->
    <FaDialog
      v-model="drillVisible"
      :title="drillTitle"
      width="920px"
      :close-on-click-modal="false"
    >
      <div class="modal-sub">{{ drillSub }}</div>
      <template v-if="drillType === 'strategy'">
        <FaTable
          :data="strategyDrillRows"
          :columns="strategyDrillColumns"
          :empty-text="label('emptyModal')"
          empty-height="100px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #actions="{ row }">
            <button type="button" class="link-btn" @click="drillStrategyFromModal(row.id)">
              {{ label("filterStrategyAction") }}
            </button>
          </template>
        </FaTable>
      </template>
      <template v-else-if="drillType === 'l1'">
        <FaTable
          :data="level1"
          :columns="l1DrillColumns"
          :empty-text="label('emptyModal')"
          empty-height="100px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #strategy_name="{ row }">
            <span class="tag tag-teal">{{ row.strategy_name }}</span>
          </template>
          <template #progress="{ row }">
            <span
              class="pill is-small"
              :style="{
                background: gradeCfg(snapGradeKey(row)).bg,
                color: gradeCfg(snapGradeKey(row)).tc,
              }"
            >
              {{ gradeCfg(snapGradeKey(row)).label
              }}{{ row.snapshot.percent != null ? ` · ${row.snapshot.percent}%` : "" }}
            </span>
          </template>
          <template #risk="{ row }">
            <span
              class="pill is-small"
              :style="{
                background: riskCfgOf(snapRiskKey(row)).bg,
                color: riskCfgOf(snapRiskKey(row)).tc,
              }"
            >
              {{ riskCfgOf(snapRiskKey(row)).label }}
            </span>
          </template>
          <template #actions="{ row }">
            <button type="button" class="link-btn" @click="openDetailFromModal(row)">
              {{ label("viewDetail") }}
            </button>
          </template>
        </FaTable>
      </template>
      <template v-else-if="drillType === 'l2'">
        <FaTable
          :data="level2"
          :columns="l2DrillColumns"
          :empty-text="label('emptyModal')"
          empty-height="100px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #parent="{ row }">
            <span>{{ l1Name(row.level1_id) }}</span>
          </template>
          <template #org="{ row }">
            <span class="tag tag-gray">{{ row.org || "—" }}</span>
          </template>
          <template #contract="{ row }">
            <span class="pill is-small" :style="contractPillStyle(row)">
              {{ contractPillText(row) }}
            </span>
          </template>
        </FaTable>
      </template>
      <template v-else-if="drillType === 'contract'">
        <div class="tab-pills contract-tabs">
          <button
            v-for="tab in contractTabs"
            :key="tab.key"
            type="button"
            class="tab-pill"
            :class="{ active: contractTab === tab.key }"
            @click="contractTab = tab.key"
          >
            {{ tab.label }}
          </button>
        </div>
        <FaTable
          :data="contractDrillRows"
          :columns="contractDrillColumns"
          :empty-text="label('emptyContract')"
          empty-height="100px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #org="{ row }">
            <span class="tag tag-gray">{{ row.org || "—" }}</span>
          </template>
          <template #parent="{ row }">
            <span>{{ l1Name(row.level1_id) }}</span>
          </template>
          <template #contract="{ row }">
            <span class="pill is-small" :style="contractPillStyle(row)">
              {{ contractPillText(row) }}
            </span>
          </template>
        </FaTable>
      </template>
      <template #footer>
        <ElButton type="primary" @click="drillVisible = false">
          {{ label("modalClose") }}
        </ElButton>
      </template>
    </FaDialog>

    <!-- 一级策略执行详情 -->
    <FaDrawer v-model="detailOpen" :title="detailTitle" size="640px">
      <template v-if="detailL1">
        <div class="detail-sub">{{ detailSub }}</div>
        <div class="detail-grid">
          <div class="detail-box">
            <div class="k">{{ label("detailStrategy") }}</div>
            <div class="v">{{ detailL1.strategy_name || "—" }}</div>
          </div>
          <div class="detail-box">
            <div class="k">{{ label("detailOwner") }}</div>
            <div class="v">{{ detailL1.chief || "—" }}</div>
          </div>
          <div class="detail-box is-wide">
            <div class="k">{{ label("detailAnnualTarget") }}</div>
            <div class="v is-target">{{ detailL1.annual_target || "—" }}</div>
          </div>
        </div>

        <div class="section-h">{{ label("detailQuarterTrack") }}</div>
        <div v-for="track in detailL1.quarters" :key="track.quarter" class="q-track-item">
          <div class="q-track-head">
            <strong class="q-track-quarter"
              >{{ track.quarter.toUpperCase() }} {{ t("module_perf.strategy.map.quarter") }}</strong
            >
            <span class="q-track-pills">
              <span
                class="pill is-small"
                :style="{
                  background: gradeCfg(trackGradeKey(track)).bg,
                  color: gradeCfg(trackGradeKey(track)).tc,
                }"
              >
                {{ gradeCfg(trackGradeKey(track)).label
                }}{{ track.recorded && track.percent != null ? ` · ${track.percent}%` : "" }}
              </span>
              <span
                class="pill is-small"
                :style="{
                  background: riskCfgOf(trackRiskKey(track)).bg,
                  color: riskCfgOf(trackRiskKey(track)).tc,
                }"
              >
                {{ riskCfgOf(trackRiskKey(track)).label }}
              </span>
            </span>
          </div>
          <div class="q-track-target">
            {{ label("detailQuarterTarget", { target: track.quarterly_target || "—" }) }}
          </div>
          <div v-if="track.actual" class="q-track-actual">
            {{ label("detailActual", { actual: track.actual }) }}
          </div>
          <div v-else class="muted-italic">{{ label("detailNoActual") }}</div>
          <div v-if="track.risk_note && track.risk_note !== '无'" class="risk-note">
            {{ label("detailRiskNote", { note: track.risk_note }) }}
          </div>
        </div>

        <div class="section-h">
          {{ label("detailL2Title", { count: detailL2.length }) }}
        </div>
        <FaTable
          :data="detailL2"
          :columns="detailL2Columns"
          :empty-text="label('emptyModal')"
          empty-height="80px"
          row-key="id"
          disable-row-drag
        >
          <template #name="{ row }">
            <span class="cell-name">{{ row.name }}</span>
          </template>
          <template #org="{ row }">
            <span class="tag tag-gray">{{ row.org || "—" }}</span>
          </template>
          <template #contract="{ row }">
            <span class="pill is-small" :style="contractPillStyle(row)">
              {{ contractPillText(row, true) }}
            </span>
          </template>
        </FaTable>
      </template>
      <template #footer>
        <div class="detail-footer">
          <div class="detail-footer__left">
            <ElButton @click="goTracking">{{ label("goTracking") }}</ElButton>
            <ElButton @click="goMap">{{ label("goMap") }}</ElButton>
          </div>
          <ElButton type="primary" @click="detailOpen = false">
            {{ label("done") }}
          </ElButton>
        </div>
      </template>
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
import "../strategy.scss";
import { computed, onMounted, ref } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import { Download } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaSearchBar, { type SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaCard from "@/components/cards/fa-card/index.vue";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import FaChartCard from "@/components/cards/fa-chart-card/index.vue";
import FaStatGroup from "@/components/cards/fa-stat-group/index.vue";
import FaRingChart from "@/components/charts/fa-ring-chart/index.vue";
import type { StatGroupItem } from "@/components/cards/card.types";
import download from "@/utils/download";
import { checkPerm } from "@/utils/checkPerm";
import PerfStrategyDashboardAPI, {
  type StrategyDashboardData,
  type StrategyDashboardL1,
  type StrategyDashboardL2,
  type StrategyDashboardRiskState,
  type StrategyDashboardStrategy,
  type StrategyDashboardTrack,
} from "@/api/module_perf/strategy-dashboard";
import type {
  PerfStrategyProgressGrade,
  PerfTrackingQuarter,
  StrategyDashboardOptions,
} from "@/api/module_perf/strategy";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

defineOptions({ name: "ModulePerfStrategyDashboard", inheritAttrs: false });

type RiskKey = StrategyDashboardRiskState;
type GradeKey = PerfStrategyProgressGrade | "unreported";
type ListTab = "abnormal" | "high_risk" | "mid_risk" | "healthy" | "all";
type DrillType = "strategy" | "l1" | "l2" | "contract";
type ContractTab = "all" | "done" | "pending";

interface ConfigItem {
  label: string;
  bg: string;
  tc: string;
  abnormal?: boolean;
}
interface MonitorRow extends StrategyDashboardL1 {
  snapRiskKey: RiskKey;
  snapGradeKey: GradeKey;
}

const { t } = useI18n();
const router = useRouter();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.dashboard.${key}`, params ?? {});

const QUARTERS: PerfTrackingQuarter[] = ["year", "q1", "q2", "q3", "q4"];
const RISK_ORDER = ["severe", "risk", "warning", "attention", "unreported", "normal", "closed"];
const RISK_LEGEND_ORDER: RiskKey[] = [
  "normal",
  "closed",
  "attention",
  "warning",
  "risk",
  "severe",
  "unreported",
];
const RISK_BADGE_ORDER: RiskKey[] = [
  "severe",
  "risk",
  "warning",
  "attention",
  "normal",
  "closed",
  "unreported",
];
const PROG_ORDER: GradeKey[] = [
  "exceeded",
  "completed",
  "final_stage",
  "steady_progress",
  "mid_execution",
  "planning",
  "not_started",
  "unreported",
];

const RISK_STYLE: Record<RiskKey, { bg: string; tc: string; abnormal: boolean }> = {
  normal: { bg: "var(--vi-risk-normal)", tc: "var(--vi-risk-ink)", abnormal: false },
  attention: { bg: "var(--vi-risk-attention)", tc: "var(--vi-risk-ink)", abnormal: true },
  warning: { bg: "var(--vi-risk-warning)", tc: "var(--vi-risk-ink)", abnormal: true },
  risk: { bg: "var(--vi-risk-risk)", tc: "var(--vi-white)", abnormal: true },
  severe: { bg: "var(--vi-risk-severe)", tc: "var(--vi-white)", abnormal: true },
  closed: { bg: "var(--vi-risk-closed)", tc: "var(--vi-white)", abnormal: false },
  unreported: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--vi-ink-3)", abnormal: false },
};
const PROG_STYLE: Record<GradeKey, { bg: string; tc: string }> = {
  not_started: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--vi-ink-2)" },
  planning: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--vi-ink-2)" },
  mid_execution: { bg: "var(--vi-kpi3-icon-bg)", tc: "var(--vi-kpi3-icon-fg)" },
  steady_progress: { bg: "var(--vi-kpi4-icon-bg)", tc: "var(--vi-kpi4-icon-fg)" },
  final_stage: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--brand-blue-ink)" },
  completed: { bg: "var(--vi-kpi4-icon-bg)", tc: "var(--vi-kpi4-icon-fg)" },
  exceeded: { bg: "var(--vi-primary-soft)", tc: "var(--brand-orange-ink)" },
  unreported: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--vi-ink-3)" },
};

const riskCfg = computed<Record<RiskKey, ConfigItem>>(() => {
  const entries = Object.entries(RISK_STYLE) as [RiskKey, (typeof RISK_STYLE)[RiskKey]][];
  return Object.fromEntries(
    entries.map(([key, style]) => [
      key,
      {
        bg: style.bg,
        tc: style.tc,
        abnormal: style.abnormal,
        label: key === "unreported" ? label("not_reported") : t(`module_perf.strategy.risk.${key}`),
      },
    ])
  ) as unknown as Record<RiskKey, ConfigItem>;
});
const progCfg = computed<Record<GradeKey, ConfigItem>>(() => {
  const entries = Object.entries(PROG_STYLE) as [GradeKey, (typeof PROG_STYLE)[GradeKey]][];
  return Object.fromEntries(
    entries.map(([key, style]) => [
      key,
      {
        ...style,
        label:
          key === "unreported" ? label("not_reported") : t(`module_perf.strategy.status.${key}`),
      },
    ])
  ) as unknown as Record<GradeKey, ConfigItem>;
});

const gradeCfg = (key: GradeKey) => progCfg.value[key] ?? progCfg.value.unreported;
const riskCfgOf = (key: RiskKey) => riskCfg.value[key] ?? riskCfg.value.unreported;

const snapshot = ref<StrategyDashboardData>();
const options = ref<StrategyDashboardOptions | null>(null);
const period = ref("");
const quarter = ref<PerfTrackingQuarter>("year");
const org = ref("");
const loading = ref(false);
const error = ref("");
const exporting = ref(false);
let requestId = 0;

const strategies = computed<StrategyDashboardStrategy[]>(() => snapshot.value?.strategies ?? []);
const level1 = computed<StrategyDashboardL1[]>(() => snapshot.value?.level1 ?? []);
const level2 = computed<StrategyDashboardL2[]>(() => snapshot.value?.level2 ?? []);
const l1NameMap = computed(() => new Map(level1.value.map((item) => [item.id, item.name])));
const l1Name = (id: number) => l1NameMap.value.get(id) ?? "—";

const canExport = computed(() => checkPerm("module_perf:strategy:export"));
const isAnnual = computed(() => quarter.value === "year");
const currentPeriod = computed(() => options.value?.current_period ?? snapshot.value?.period ?? "");
const isArchived = computed(
  () => !!period.value && !!currentPeriod.value && period.value !== currentPeriod.value
);
const yearText = computed(() => (period.value || "").replace(/年度$/, ""));
const currentYearText = computed(() => currentPeriod.value.replace(/年度$/, ""));
const formatPeriod = (value: string) => value.replace(/年度$/, " 年度");
const periodLabel = computed(() =>
  quarter.value === "year" ? label("allYear") : quarter.value.toUpperCase()
);
const orgLabel = computed(() => org.value || label("allOrgs"));

const periodOptions = computed(() =>
  (options.value?.periods ?? []).map((value) => ({
    value,
    label: `${formatPeriod(value)}（${
      value === options.value?.current_period ? label("yearCurrent") : label("yearHistory")
    }）`,
  }))
);
const quarterOptions = computed(() =>
  QUARTERS.map((value) => ({
    value,
    label: value === "year" ? label("allYear") : value.toUpperCase(),
  }))
);
const orgOptions = computed(() => options.value?.depts ?? []);
/** 筛选栏字段只用于标签与布局，控件由插槽接管（即时联动）。 */
const filterForm = computed(() => ({
  period: period.value,
  quarter: quarter.value,
  dept_name: org.value,
}));
const filterItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: label("year"), type: "select" },
  { key: "quarter", label: label("quarter"), type: "select" },
  { key: "dept_name", label: label("org"), type: "select" },
]);

const contractedCount = computed(() => level2.value.filter((item) => item.contracted).length);
const pendingCount = computed(() => level2.value.length - contractedCount.value);
const contractRate = computed(() =>
  level2.value.length ? Math.round((contractedCount.value / level2.value.length) * 100) : 0
);

useAgentBusinessContext(() => ({
  year: period.value ? Number.parseInt(yearText.value, 10) || yearText.value : undefined,
  quarter: quarter.value,
  dept_name: org.value || undefined,
}));

/* ---------- 快照口径 ---------- */
function snapRiskKey(item: StrategyDashboardL1): RiskKey {
  return item.snapshot.recorded ? item.snapshot.risk : "unreported";
}
function snapGradeKey(item: StrategyDashboardL1): GradeKey {
  if (!item.snapshot.recorded || !item.snapshot.grade) return "unreported";
  return item.snapshot.grade;
}
function trackGradeKey(track: StrategyDashboardTrack): GradeKey {
  if (!track.recorded || !track.grade) return "unreported";
  return track.grade;
}
function trackRiskKey(track: StrategyDashboardTrack): RiskKey {
  return track.recorded ? track.risk : "unreported";
}

/* ---------- 环形图 ---------- */
function countByRisk() {
  const counts: Partial<Record<RiskKey, number>> = {};
  level1.value.forEach((item) => {
    const key = snapRiskKey(item);
    counts[key] = (counts[key] ?? 0) + 1;
  });
  return counts;
}
const riskLegend = computed(() => {
  const counts = countByRisk();
  const total = level1.value.length;
  return RISK_LEGEND_ORDER.filter((key) => (counts[key] ?? 0) > 0).map((key) => {
    const count = counts[key] ?? 0;
    return {
      key,
      label: riskCfg.value[key].label,
      count,
      percent: total ? Math.round((count / total) * 100) : 0,
    };
  });
});
const riskChartData = computed(() =>
  riskLegend.value.map((item) => ({
    name: item.label,
    value: item.count,
  }))
);
const riskLegendItems = computed<StatGroupItem<RiskKey>[]>(() =>
  riskLegend.value.map((item, index) => ({
    key: item.key,
    label: item.label,
    value: `${item.count} ${label("unitItem")}`,
    description: `(${item.percent}%)`,
    color: `var(--brand-chart-${(index % 5) + 1})`,
    active: drillRisk.value === item.key,
  }))
);

const progLegend = computed(() => {
  const counts: Partial<Record<GradeKey, number>> = {};
  level1.value.forEach((item) => {
    const key = snapGradeKey(item);
    counts[key] = (counts[key] ?? 0) + 1;
  });
  const total = level1.value.length;
  return PROG_ORDER.filter((key) => (counts[key] ?? 0) > 0).map((key) => {
    const count = counts[key] ?? 0;
    return {
      key,
      label: progCfg.value[key].label,
      count,
      percent: total ? Math.round((count / total) * 100) : 0,
    };
  });
});
const progChartData = computed(() =>
  progLegend.value.map((item) => ({
    name: item.label,
    value: item.count,
  }))
);
const progLegendItems = computed<StatGroupItem<GradeKey>[]>(() =>
  progLegend.value.map((item, index) => ({
    key: item.key,
    label: item.label,
    value: `${item.count} ${label("unitItem")}`,
    description: `(${item.percent}%)`,
    color: `var(--brand-chart-${(index % 5) + 1})`,
    active: drillProg.value === item.key,
  }))
);

const ringRadius = ["61%", "82%"];
const isHighRisk = (key: RiskKey) => key === "risk" || key === "severe";
const riskShare = computed(() => {
  const count = riskLegend.value.reduce(
    (sum, item) => sum + (isHighRisk(item.key) ? item.count : 0),
    0
  );
  return level1.value.length ? `${Math.round((count / level1.value.length) * 100)}%` : "—";
});
const progShare = computed(
  () => `${progLegend.value.find((item) => item.key === "final_stage")?.percent ?? 0}%`
);

/* ---------- 各战略推进情况 ---------- */
const strategyRows = computed(() => {
  const rows = strategies.value.map((strategy) => {
    const items = level1.value.filter((item) => item.strategy_id === strategy.id);
    const reported = items.filter((item) => item.snapshot.percent != null);
    const avgPct = reported.length
      ? Math.round(
          reported.reduce((sum, item) => sum + (item.snapshot.percent ?? 0), 0) / reported.length
        )
      : 0;
    const abnormal = items.filter((item) => RISK_STYLE[snapRiskKey(item)].abnormal).length;
    const riskSummary: Partial<Record<RiskKey, number>> = {};
    items.forEach((item) => {
      const key = snapRiskKey(item);
      riskSummary[key] = (riskSummary[key] ?? 0) + 1;
    });
    const badges = RISK_BADGE_ORDER.filter((key) => (riskSummary[key] ?? 0) > 0).map((key) => ({
      key,
      label: riskCfg.value[key].label,
      bg: RISK_STYLE[key].bg,
      tc: RISK_STYLE[key].tc,
      count: riskSummary[key] ?? 0,
    }));
    return {
      ...strategy,
      items,
      reportedCount: reported.length,
      avgPct,
      abnormal,
      badges,
    };
  });
  return rows.sort((a, b) => b.abnormal - a.abnormal || a.avgPct - b.avgPct);
});

/* ---------- 监控清单 ---------- */
const listTab = ref<ListTab>("abnormal");
const drillRisk = ref<RiskKey | null>(null);
const drillProg = ref<GradeKey | null>(null);
const drillStrategyId = ref<number | null>(null);

const listTabs = computed<{ key: ListTab; label: string }[]>(() => [
  { key: "abnormal", label: label("tabAbnormal") },
  { key: "high_risk", label: label("tabHighRisk") },
  { key: "mid_risk", label: label("tabMidRisk") },
  { key: "healthy", label: label("tabHealthy") },
  { key: "all", label: label("tabAll") },
]);

const activeFilterParts = computed(() => {
  const parts: string[] = [];
  if (drillRisk.value) {
    parts.push(label("filterRiskPart", { label: riskCfg.value[drillRisk.value].label }));
  }
  if (drillProg.value) {
    parts.push(label("filterProgPart", { label: progCfg.value[drillProg.value].label }));
  }
  if (drillStrategyId.value != null) {
    const strategy = strategies.value.find((item) => item.id === drillStrategyId.value);
    if (strategy) {
      parts.push(
        label("filterStrategyPart", { name: strategy.name, chief: strategy.chief || "—" })
      );
    }
  }
  return parts;
});

const monitorRows = computed<MonitorRow[]>(() => {
  let rows = [...level1.value];
  if (listTab.value === "abnormal") {
    rows = rows.filter((item) => RISK_STYLE[snapRiskKey(item)].abnormal);
  } else if (listTab.value === "high_risk") {
    rows = rows.filter((item) => isHighRisk(snapRiskKey(item)));
  } else if (listTab.value === "mid_risk") {
    rows = rows.filter((item) => ["warning", "attention"].includes(snapRiskKey(item)));
  } else if (listTab.value === "healthy") {
    rows = rows.filter((item) => ["normal", "closed"].includes(snapRiskKey(item)));
  }
  if (drillRisk.value) {
    rows = rows.filter((item) => snapRiskKey(item) === drillRisk.value);
  }
  if (drillProg.value) {
    rows = rows.filter((item) => snapGradeKey(item) === drillProg.value);
  }
  if (drillStrategyId.value != null) {
    rows = rows.filter((item) => item.strategy_id === drillStrategyId.value);
  }
  rows.sort((a, b) => {
    const ra = RISK_ORDER.indexOf(snapRiskKey(a));
    const rb = RISK_ORDER.indexOf(snapRiskKey(b));
    if (ra !== rb) return ra - rb;
    return (a.snapshot.percent ?? 999) - (b.snapshot.percent ?? 999);
  });
  return rows.map((item) => ({
    ...item,
    snapRiskKey: snapRiskKey(item),
    snapGradeKey: snapGradeKey(item),
  }));
});

const monitorColumns = computed(() => [
  {
    prop: "name",
    label: label("colName"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "strategy_name",
    label: label("colStrategy"),
    minWidth: 150,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "owner_name", label: label("colOwner"), width: 90, useSlot: true },
  { prop: "progress", label: label("colProgress"), minWidth: 140, useSlot: true },
  { prop: "risk", label: label("colRisk"), width: 110, useSlot: true },
  { prop: "actual", label: label("colActual"), minWidth: 240, useSlot: true },
  {
    prop: "actions",
    label: label("colActions"),
    width: 96,
    useSlot: true,
    align: "right" as const,
  },
]);

function setListTab(tab: ListTab) {
  listTab.value = tab;
  drillRisk.value = null;
}
function toggleDrillRisk(key: RiskKey) {
  drillRisk.value = drillRisk.value === key ? null : key;
  if (drillRisk.value) listTab.value = "all";
}
function toggleDrillProg(key: GradeKey) {
  drillProg.value = drillProg.value === key ? null : key;
  if (drillProg.value) listTab.value = "all";
}
function toggleDrillStrategy(strategyId: number) {
  drillStrategyId.value = drillStrategyId.value === strategyId ? null : strategyId;
  if (drillStrategyId.value != null) listTab.value = "all";
}
function clearDrillFilters() {
  drillRisk.value = null;
  drillProg.value = null;
  drillStrategyId.value = null;
}

/* ---------- 下钻弹窗 ---------- */
const drillType = ref<DrillType | null>(null);
const drillVisible = computed({
  get: () => drillType.value != null,
  set: (value: boolean) => {
    if (!value) drillType.value = null;
  },
});
const contractTab = ref<ContractTab>("all");

const drillTitle = computed(() => {
  switch (drillType.value) {
    case "strategy":
      return label("drillStrategyTitle", { count: strategies.value.length });
    case "l1":
      return label("drillL1Title", { count: level1.value.length });
    case "l2":
      return label("drillL2Title", { count: level2.value.length });
    case "contract":
      return label("drillContractTitle", {
        linked: contractedCount.value,
        total: level2.value.length,
      });
    default:
      return "";
  }
});
const drillSub = computed(() =>
  label("modalSub", {
    year: yearText.value || "—",
    period: periodLabel.value,
    org: orgLabel.value,
  })
);

const strategyDrillRows = computed(() =>
  strategies.value.map((strategy) => {
    const l1s = level1.value.filter((item) => item.strategy_id === strategy.id);
    const l1Ids = new Set(l1s.map((item) => item.id));
    const l2s = level2.value.filter((item) => l1Ids.has(item.level1_id));
    return { ...strategy, l1Count: l1s.length, l2Count: l2s.length };
  })
);
const strategyDrillColumns = computed(() => [
  {
    prop: "name",
    label: label("colStrategyName"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "chief", label: label("colStrategyChief"), width: 100 },
  { prop: "l1Count", label: label("colL1Count"), width: 130, align: "right" as const },
  { prop: "l2Count", label: label("colL2Count"), width: 130, align: "right" as const },
  { prop: "actions", label: label("colLink"), width: 140, useSlot: true, align: "right" as const },
]);
const l1DrillColumns = computed(() => [
  {
    prop: "name",
    label: label("colName"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "strategy_name",
    label: label("colStrategy"),
    minWidth: 140,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "chief", label: label("colOwner"), width: 90 },
  { prop: "progress", label: label("colProgress"), minWidth: 140, useSlot: true },
  { prop: "risk", label: label("colRisk"), width: 110, useSlot: true },
  {
    prop: "actions",
    label: label("colActions"),
    width: 100,
    useSlot: true,
    align: "right" as const,
  },
]);
const l2DrillColumns = computed(() => [
  {
    prop: "name",
    label: label("colL2Name"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "parent",
    label: label("colParentL1"),
    minWidth: 180,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "org",
    label: label("colOrg"),
    minWidth: 120,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "target", label: label("colTarget"), minWidth: 180, showOverflowTooltip: true },
  {
    prop: "contract",
    label: label("colContractStatus"),
    width: 160,
    useSlot: true,
    showOverflowTooltip: true,
  },
]);
const contractDrillColumns = computed(() => [
  {
    prop: "name",
    label: label("colL2Name"),
    minWidth: 200,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "org",
    label: label("colOrg"),
    minWidth: 120,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "parent",
    label: label("colParentL1"),
    minWidth: 180,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "target", label: label("colTarget"), minWidth: 170, showOverflowTooltip: true },
  {
    prop: "contract",
    label: label("colContractStatus"),
    width: 160,
    useSlot: true,
    showOverflowTooltip: true,
  },
]);
const contractTabs = computed<{ key: ContractTab; label: string }[]>(() => [
  { key: "all", label: label("contractTabAll", { count: level2.value.length }) },
  { key: "done", label: label("contractTabDone", { count: contractedCount.value }) },
  { key: "pending", label: label("contractTabPending", { count: pendingCount.value }) },
]);
const contractDrillRows = computed(() => {
  if (contractTab.value === "done") return level2.value.filter((item) => item.contracted);
  if (contractTab.value === "pending") return level2.value.filter((item) => !item.contracted);
  return level2.value;
});

function contractPillText(row: StrategyDashboardL2, detail = false) {
  if (!row.contracted) return label("pendingSync");
  return detail
    ? label("detailContracted", { period: row.period || "—" })
    : label("contractedWithPeriod", { period: row.period || "—" });
}
function contractPillStyle(row: StrategyDashboardL2) {
  return row.contracted
    ? { background: "var(--vi-kpi4-icon-bg)", color: "var(--vi-kpi4-icon-fg)" }
    : { background: "var(--vi-primary-soft)", color: "var(--brand-orange-ink)" };
}
function openDrill(type: DrillType) {
  if (type === "contract") contractTab.value = "all";
  drillType.value = type;
}
function drillStrategyFromModal(strategyId: number) {
  drillType.value = null;
  drillStrategyId.value = strategyId;
  listTab.value = "all";
}
function openDetailFromModal(row: StrategyDashboardL1) {
  drillType.value = null;
  openDetail(row);
}

/* ---------- 详情抽屉 ---------- */
const detailL1 = ref<StrategyDashboardL1 | null>(null);
const detailOpen = computed({
  get: () => detailL1.value != null,
  set: (value: boolean) => {
    if (!value) detailL1.value = null;
  },
});
const detailTitle = computed(() => detailL1.value?.name ?? label("detailTitle"));
const detailSub = computed(() =>
  label("detailSub", {
    year: yearText.value || "—",
    strategy: detailL1.value?.strategy_name || "—",
    chief: detailL1.value?.chief || "—",
  })
);
const detailL2 = computed(() =>
  detailL1.value ? level2.value.filter((item) => item.level1_id === detailL1.value?.id) : []
);
const detailL2Columns = computed(() => [
  {
    prop: "name",
    label: label("colL2Name"),
    minWidth: 190,
    useSlot: true,
    showOverflowTooltip: true,
  },
  {
    prop: "org",
    label: label("colOrg"),
    minWidth: 100,
    useSlot: true,
    showOverflowTooltip: true,
  },
  { prop: "target", label: label("colTarget"), minWidth: 140, showOverflowTooltip: true },
  {
    prop: "contract",
    label: label("colContractStatus"),
    width: 140,
    useSlot: true,
    showOverflowTooltip: true,
  },
]);

function openDetail(row: StrategyDashboardL1) {
  detailL1.value = row;
}
function goTracking() {
  const target = detailL1.value;
  if (!target) return;
  detailL1.value = null;
  void router.push({
    path: "/strategy/tracking",
    query: {
      period: period.value,
      l1_id: String(target.id),
      ...(quarter.value !== "year" ? { quarter: quarter.value } : {}),
    },
  });
}
function goMap() {
  detailL1.value = null;
  void router.push({
    path: "/strategy/map",
    query: {
      year: yearText.value,
      ...(quarter.value !== "year" ? { quarter: quarter.value } : {}),
    },
  });
}

/* ---------- 数据加载与导出 ---------- */
async function reload() {
  const id = ++requestId;
  loading.value = true;
  error.value = "";
  try {
    const res = await PerfStrategyDashboardAPI.getDashboard({
      period: period.value || undefined,
      quarter: quarter.value,
      dept_name: org.value || undefined,
      include_options: true,
    });
    if (id !== requestId) return;
    snapshot.value = res.data.data;
    options.value = snapshot.value.options;
    if (!period.value && snapshot.value.period) period.value = snapshot.value.period;
    if (options.value && org.value && !options.value.depts.includes(org.value)) {
      org.value = "";
    }
  } catch {
    if (id === requestId) error.value = label("loadFailed");
  } finally {
    if (id === requestId) loading.value = false;
  }
}

function resetDrills() {
  drillRisk.value = null;
  drillProg.value = null;
  drillStrategyId.value = null;
}
function onPeriodChange() {
  org.value = "";
  resetDrills();
  void reload();
}
function onPeriodModeChange() {
  resetDrills();
  void reload();
}
function onOrgChange() {
  resetDrills();
  void reload();
}
function backToCurrent() {
  period.value = currentPeriod.value;
  org.value = "";
  resetDrills();
  void reload();
}

async function exportBrief() {
  if (exporting.value) return;
  exporting.value = true;
  try {
    const res = await PerfStrategyDashboardAPI.exportBrief({
      period: period.value || undefined,
      quarter: quarter.value,
      dept_name: org.value || undefined,
    });
    const filename = `${yearText.value}年度_${periodLabel.value}_${orgLabel.value}_战略执行简报.xlsx`;
    download.saveAs(new Blob([res.data]), filename);
    ElMessage.success(label("exported", { filename }));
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
.strategy-dashboard {
  display: flex;
  flex-direction: column;
  gap: var(--fa-card-gap);
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
}

.stats-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--fa-card-gap);
}

/* 统计卡底部：合约承接说明与徽章 */
.contract-footer {
  display: flex;
  flex-direction: column;
  gap: 4px;
  width: 100%;
  min-width: 0;
}

.contract-footer__row {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: center;
  justify-content: space-between;
}

.drill-hint {
  color: var(--el-color-primary);
}

.mini-badges {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
}

.mini-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-caption);
  white-space: nowrap;
  border-radius: 999px;
}

.mini-badge.is-done {
  color: var(--el-color-success-dark-2);
  background: var(--el-color-success-light-9);
}

.mini-badge.is-pending {
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
}

.mini-badge.is-done-all {
  color: var(--el-color-info-dark-2);
  background: var(--el-color-info-light-9);
}

/* 双栏环形图 */
.donuts-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--fa-card-gap);
}

.donut-wrap {
  display: flex;
  flex: 1;
  flex-wrap: wrap;
  gap: var(--fa-card-gap);
  align-items: center;
  justify-content: center;
  padding: 4px 0;
}

.donut-box {
  position: relative;
  flex: 0 0 196px;
  height: 196px;
}

.donut-legend {
  flex: 1 1 200px;
  min-width: 0;
  max-width: 320px;
}

/* 各战略一级策略推进情况 */
.strategy-progress-list {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--fa-card-gap);
}

.strat-row {
  display: block;
  width: 100%;
  padding: 10px 12px;
  font: inherit;
  color: inherit;
  text-align: start;
  cursor: pointer;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--fa-card-radius);
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.strat-row:hover {
  background: var(--el-fill-color-light);
  border-color: var(--el-border-color);
}

.strat-row.active {
  background: var(--el-color-primary-light-9);
  border-color: var(--el-color-primary);
}

.strat-top {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.strat-left {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.strat-title {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-data);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.strat-chief-pill {
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-regular);
  white-space: nowrap;
  background: var(--el-fill-color);
  border-radius: var(--el-border-radius-small);
}

.strat-count {
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.strat-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.strat-pct {
  min-width: 36px;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  font-variant-numeric: tabular-nums;
  text-align: end;
}

.progress-track {
  height: 7px;
  overflow: hidden;
  background: var(--el-fill-color-darker);
  border-radius: 999px;
}

.progress-fill {
  height: 100%;
  background: var(--fa-accent-blue);
  border-radius: 999px;
  transition: width 0.3s ease;
}

/* 监控清单 */
.card-sub {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-regular);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.list-header {
  margin-bottom: var(--fa-card-gap);
}

.list-header__left {
  display: flex;
  flex-wrap: wrap;
  gap: 6px var(--fa-card-gap);
  align-items: center;
}

.tab-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.tab-pill {
  padding: 4px 10px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: var(--el-border-radius-base);
  transition:
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.tab-pill:hover {
  background: var(--el-fill-color-light);
}

.tab-pill.active {
  color: var(--el-color-white);
  background: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.contract-tabs {
  margin-bottom: var(--fa-card-gap);
}

.active-filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 8px 12px;
  margin-bottom: var(--fa-card-gap);
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border: 1px solid var(--el-color-primary-light-7);
  border-radius: var(--el-border-radius-base);
}

.active-filter-bar .link-btn {
  margin-left: auto;
  font-size: var(--font-size-caption);
}

.cell-name {
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.cell-owner {
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-primary);
}

.cell-percent {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-caption);
  color: var(--el-text-color-regular);
}

.cell-percent-src {
  font-weight: var(--font-weight-regular);
  color: var(--el-text-color-secondary);
}

.tag {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  white-space: nowrap;
  border-radius: var(--el-border-radius-small);
}

.tag-teal {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.tag-gray {
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
}

.pill {
  display: inline-flex;
  align-items: center;
  padding: 1px 10px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-caption);
  white-space: nowrap;
  border-radius: 999px;
}

.pill.is-small {
  padding: 1px 8px;
}

.q-source-tag {
  display: inline-block;
  padding: 1px 6px;
  margin-right: 5px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  vertical-align: middle;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-radius: var(--el-border-radius-small);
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
  color: var(--el-color-primary);
  cursor: pointer;
  background: transparent;
  border: none;
}

.link-btn:hover {
  text-decoration: underline;
}

.empty-state {
  padding: 24px 16px;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
  text-align: center;
}

.modal-sub {
  margin-bottom: var(--fa-card-gap);
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

/* 详情抽屉 */
.detail-sub {
  margin-bottom: var(--fa-card-gap);
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.detail-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  margin-bottom: var(--fa-card-gap);
}

.detail-box {
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--el-border-radius-base);
}

.detail-box.is-wide {
  grid-column: 1 / -1;
}

.detail-box .k {
  margin-bottom: 2px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.detail-box .v {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-data);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.detail-box .v.is-target {
  font-weight: var(--font-weight-regular);
}

.section-h {
  margin: var(--fa-card-gap) 0 8px;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
}

.q-track-item {
  padding: 10px 12px;
  margin-bottom: 8px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--el-border-radius-base);
}

.q-track-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.q-track-quarter {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-data);
  color: var(--el-text-color-primary);
}

.q-track-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.q-track-target {
  margin-bottom: 4px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.q-track-actual {
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}

.risk-note {
  padding: 6px 8px;
  margin-top: 6px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-color-warning-dark-2);
  overflow-wrap: anywhere;
  background: var(--el-color-warning-light-9);
  border-radius: var(--el-border-radius-small);
}

.detail-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
}

.detail-footer__left {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

@media (width <= 1200px) {
  .stats-row {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .donuts-grid {
    grid-template-columns: 1fr;
  }
}

@media (width <= 960px) {
  .strategy-progress-list {
    grid-template-columns: 1fr;
  }
}

@media (width <= 640px) {
  .stats-row {
    grid-template-columns: 1fr;
  }

  .donut-legend {
    flex-basis: 100%;
    max-width: 320px;
  }
}
</style>
