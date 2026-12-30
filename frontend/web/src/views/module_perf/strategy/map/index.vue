<!--
  战略地图：公司 → 战略主题 → 一级策略 → 二级策略的分层画布。
  按可见子树高度居中排列四层节点，使用 Vue Flow 处理缩放、平移和节点交互。
-->
<template>
  <div
    class="strategy-map strategy-page fa-full-height flex flex-col"
    :class="{ 'is-dark': settings.isDark, 'has-detail': detailOpen, 'is-wide': isWide }"
    :style="{ '--map-detail-width': DETAIL_SIZE, ...stateColorVars }"
  >
    <!-- 筛选与操作 -->
    <FaCard compact class="map-toolbar-card shrink-0">
      <FaSearchBar
        bare
        :items="searchItems"
        :show-search="false"
        :show-reset="false"
        :show-expand="false"
      >
        <template #period>
          <ElSelect
            v-model="period"
            :placeholder="t('module_perf.strategy.map.year')"
            :aria-label="t('module_perf.strategy.map.year')"
            filterable
            @change="onPeriodChange"
          >
            <ElOption
              v-for="item in periodOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </template>
        <template #quarter>
          <ElSegmented
            :model-value="quarter"
            :options="quarterOptions"
            :aria-label="t('module_perf.strategy.map.quarter')"
            @change="onQuarterChange"
          />
        </template>
        <template #dept>
          <ElSelect
            v-model="deptName"
            :placeholder="t('module_perf.strategy.map.dept')"
            :aria-label="t('module_perf.strategy.map.dept')"
            clearable
            filterable
            @change="onDeptChange"
          >
            <ElOption v-for="item in deptFilterOptions" :key="item" :value="item" :label="item" />
          </ElSelect>
        </template>
        <template #risk_filter>
          <ElSelect
            v-model="riskFilter"
            :placeholder="t('module_perf.strategy.map.riskFilter')"
            :aria-label="t('module_perf.strategy.map.riskFilter')"
            clearable
            :disabled="isAnnual"
          >
            <ElOption
              v-for="item in riskOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </template>
        <template #progress_filter>
          <ElSelect
            v-model="progressFilter"
            :placeholder="t('module_perf.strategy.map.progressFilter')"
            :aria-label="t('module_perf.strategy.map.progressFilter')"
            clearable
            :disabled="isAnnual"
          >
            <ElOption
              v-for="item in progressOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </template>
        <template #keyword>
          <ElInput
            v-model="keyword"
            :placeholder="t('module_perf.strategy.map.searchPlaceholder')"
            clearable
            @keyup.enter="locateMatches"
          >
            <template #prefix
              ><ElIcon><Search /></ElIcon
            ></template>
          </ElInput>
        </template>
      </FaSearchBar>

      <div class="map-status-bar">
        <div class="map-stats">
          <span class="map-stat"
            ><b>{{ stats.strategies }}</b
            >{{ t("module_perf.strategy.map.statsStrategy") }}</span
          >
          <span class="map-stat"
            ><b>{{ stats.level1 }}</b
            >{{ t("module_perf.strategy.map.statsL1") }}</span
          >
          <span class="map-stat"
            ><b>{{ stats.level2 }}</b
            >{{ t("module_perf.strategy.map.statsL2") }}</span
          >
          <span v-if="!isAnnual" class="map-stat is-risk"
            ><b>{{ stats.risk }}</b
            >{{ t("module_perf.strategy.map.statsRisk") }}</span
          >
          <span v-if="!isAnnual" class="map-stat is-muted"
            ><b>{{ stats.untracked }}</b
            >{{ t("module_perf.strategy.map.statsUntracked") }}</span
          >
        </div>

        <FaInfoTip placement="bottom-start" effect="light" :popper-style="{ width: '236px' }"
          ><template #content>
            <div class="map-legend-panel">
              <span v-for="item in LEGEND_STATES" :key="item" class="map-legend__item">
                <i
                  class="map-legend__dot"
                  :class="{ 'is-empty': item === 'not_reported' }"
                  :style="
                    item === 'not_reported' ? undefined : { backgroundColor: legendColor(item) }
                  "
                />
                {{ legendLabel(item) }}
              </span>
              <span class="map-legend__item">
                <i class="map-legend__line" />
                {{ t("module_perf.strategy.map.legendInherit") }}
              </span>
              <p class="map-legend__note">
                {{ t("module_perf.strategy.map.legendUntrackedHint") }}
              </p>
            </div>
          </template>
          <button type="button" class="map-legend-trigger">
            <ElIcon :size="14"><InfoFilled /></ElIcon>
            <span>{{ t("module_perf.strategy.map.legend") }}</span>
          </button>
        </FaInfoTip>

        <FaInfoTip :content="t('module_perf.strategy.map.filterHint')" />

        <div class="map-status-extra">
          <ElTag
            v-if="selectedNode"
            class="map-focus-tag"
            size="small"
            type="info"
            effect="plain"
            closable
            @close="clearSelection"
          >
            {{ t("module_perf.strategy.map.focusBranch") }} · {{ selectedNode.name }}
          </ElTag>
          <template v-if="filtersActive">
            <span class="map-matched">
              {{ t("module_perf.strategy.map.matched", { count: matchedCount }) }}
            </span>
            <ElButton v-if="matches.matched.size" link :icon="Aim" @click="locateNext">
              {{ t("module_perf.strategy.map.locateHit") }}
            </ElButton>
          </template>
        </div>

        <div class="map-actions">
          <ElSegmented
            v-model="viewMode"
            :aria-label="t('module_perf.strategy.map.title')"
            :options="[
              { value: 'tree', label: t('module_perf.strategy.map.treeView') },
              { value: 'branch', label: t('module_perf.strategy.map.branchView') },
            ]"
            @change="changeView"
          />
          <ElButtonGroup v-if="viewMode === 'tree'">
            <ElButton @click="expandAll">{{ t("module_perf.strategy.map.expandAll") }}</ElButton>
            <ElButton @click="collapseAll">{{
              t("module_perf.strategy.map.collapseAll")
            }}</ElButton>
          </ElButtonGroup>
          <div class="map-tools">
            <FaInfoTip :content="t('module_perf.strategy.map.resetLayout')">
              <ElButton
                :icon="RefreshLeft"
                :aria-label="t('module_perf.strategy.map.resetLayout')"
                @click="resetLayout"
              />
            </FaInfoTip>
            <FaInfoTip :content="t('module_perf.strategy.map.refresh')">
              <ElButton
                :icon="Refresh"
                :aria-label="t('module_perf.strategy.map.refresh')"
                :loading="loading"
                @click="refresh"
              />
            </FaInfoTip>
          </div>
        </div>
      </div>
    </FaCard>

    <!-- 画布 -->
    <FaCard v-loading="loading" class="map-card min-h-0 flex-1">
      <ElResult
        v-if="error && !tree.length"
        icon="error"
        :title="t('module_perf.strategy.map.loadFailed')"
        :sub-title="error"
      >
        <template #extra>
          <ElButton type="primary" @click="loadDashboard">
            {{ t("module_perf.strategy.map.refresh") }}
          </ElButton>
        </template>
      </ElResult>

      <template v-else-if="viewMode === 'branch'">
        <ElAlert v-if="error" :title="error" type="error" :closable="false" />
        <ElEmpty
          v-if="!loading && (!tree.length || (matches.active && !matches.matched.size))"
          :description="
            t(
              matches.active
                ? 'module_perf.strategy.map.emptyFiltered'
                : 'module_perf.strategy.map.empty'
            )
          "
        />
        <StrategyBranch
          v-else
          ref="branchRef"
          :key="period"
          :graph="detailGraph"
          :annual="isAnnual"
          :period="period + ' · ' + t('module_perf.strategy.tracking.' + quarter)"
          :visible="highlightIds"
          :matched="matches.matched"
          @detail="selectNode"
          @navigate="clearSelection"
        />
      </template>
      <div v-else ref="canvasRef" class="map-canvas">
        <div v-if="columnHeaders.length" class="map-columns" aria-hidden="true">
          <span
            v-for="column in columnHeaders"
            :key="column.level"
            class="map-columns__item"
            :class="`is-${column.level}`"
            :style="{ left: `${column.center}px`, opacity: column.opacity }"
          >
            <i class="map-columns__dot" />
            {{ column.label }}
          </span>
        </div>

        <VueFlow
          class="map-flow"
          :nodes="flowNodes"
          :edges="flowEdges"
          :min-zoom="0.1"
          :max-zoom="1.8"
          :nodes-draggable="true"
          :nodes-connectable="false"
          :elements-selectable="false"
          :edges-updatable="false"
          :delete-key-code="null"
          :only-render-visible-elements="true"
          :prevent-scrolling="true"
          :zoom-on-double-click="false"
          :fit-view-on-init="false"
          @node-click="onNodeClick"
          @node-drag-stop="onNodeDragStop"
          @pane-click="onPaneClick"
          @viewport-change="onViewportChange"
        >
          <template #node-map="{ id, data, selected }">
            <PerfStrategyMapNode
              :data="data"
              :selected="selected"
              :active="selectedId === id"
              :dimmed="!!highlightIds && !highlightIds.has(id)"
              :chain="!!chainIds?.has(id)"
              :matched="matches.matched.has(id)"
              :period-label="period + ' · ' + t('module_perf.strategy.tracking.' + quarter)"
              :annual="isAnnual"
              @toggle="toggleNode(id)"
            />
          </template>
          <Background :pattern-color="patternColor" :gap="22" />
        </VueFlow>

        <div class="map-canvas-tools">
          <ElButton
            text
            circle
            size="small"
            :icon="ZoomOut"
            :title="t('module_perf.strategy.map.zoomOut')"
            @click="zoomOut()"
          />
          <span class="map-zoom-label">{{ zoomPercent }}%</span>
          <ElButton
            text
            circle
            size="small"
            :icon="ZoomIn"
            :title="t('module_perf.strategy.map.zoomIn')"
            @click="zoomIn()"
          />
          <span class="map-canvas-tools__divider" />
          <ElButton
            text
            size="small"
            :title="t('module_perf.strategy.map.resetView')"
            :aria-label="t('module_perf.strategy.map.resetView')"
            @click="resetView"
          >
            {{ t("module_perf.strategy.map.resetView") }}
          </ElButton>
        </div>

        <ElAlert
          v-if="error && tree.length"
          class="map-error"
          type="error"
          :title="error"
          :closable="false"
          show-icon
        >
          <ElButton link @click="refresh">{{ t("module_perf.strategy.map.refresh") }}</ElButton>
        </ElAlert>

        <div v-if="!loading && !tree.length" class="map-empty">
          <ElEmpty :image-size="120" :description="t('module_perf.strategy.map.empty')" />
        </div>

        <div v-if="!loading && matches.active && !matches.matched.size" class="map-empty">
          <ElEmpty :image-size="90" :description="t('module_perf.strategy.map.emptyFiltered')" />
        </div>
      </div>
    </FaCard>

    <PerfStrategyMapDetail
      v-model="drawerVisible"
      :modal="false"
      :modal-penetrable="true"
      :lock-scroll="false"
      :size="DETAIL_SIZE"
      :node="selectedNode"
      :chain="detailChain"
      :period="period"
      :quarter="quarter"
      :annual="isAnnual"
      @locate="focusSelected"
      @toggle="selectedNode && toggleNode(mapDataId(selectedNode))"
      @select-node="selectNode"
    />
  </div>
</template>

<script setup lang="ts">
import FaCard from "@/components/cards/fa-card/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import "../strategy.scss";
defineOptions({
  name: "ModulePerfStrategyMap",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyNode,
  type PerfStrategyProgressGrade,
  type PerfTrackingQuarter,
  type StrategyDashboardOptions,
} from "@/api/module_perf/strategy";
import {
  VueFlow,
  useVueFlow,
  type Edge,
  type Node,
  type NodeDragEvent,
  type NodeMouseEvent,
  type ViewportTransform,
} from "@vue-flow/core";
import {
  Aim,
  InfoFilled,
  Refresh,
  RefreshLeft,
  Search,
  ZoomIn,
  ZoomOut,
} from "@element-plus/icons-vue";
import { ElResult } from "element-plus";
import { refDebounced, useMediaQuery } from "@vueuse/core";
import { Background } from "@vue-flow/background";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/core/dist/theme-default.css";
import { getCssVar } from "@utils";
import { useSettingsStore } from "@/store/modules/setting.store";
import {
  STRATEGY_RISK_STATES,
  strategyDeptFilterOptions,
  strategyRiskColor,
} from "../components/strategy-labels";
import PerfStrategyMapDetail from "./components/strategy-map-detail.vue";
import StrategyBranch from "./components/strategy-branch.vue";
import PerfStrategyMapNode from "./components/strategy-map-node.vue";
import {
  buildMapGraph,
  defaultExpandedIds,
  expandableIds,
  layoutMapGraph,
  matchMapTree,
  type MapNodeData,
  type MapState,
} from "./graph";

type QuarterKey = PerfTrackingQuarter;

const QUARTERS: QuarterKey[] = ["q1", "q2", "q3", "q4", "year"];
const RISK_STATES: MapState[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
  "not_reported",
];
const LEGEND_STATES: MapState[] = [...STRATEGY_RISK_STATES];
const PROGRESS_GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
/** 详情抽屉宽度：按 1211 文档固定 360px，宽屏下画布同步让位。 */
const DETAIL_WIDTH = 360;
const DETAIL_SIZE = `min(${DETAIL_WIDTH}px, 100vw)`;
const DETAIL_DOCK_QUERY = "(min-width: 1440px)";
const RISKY_STATES = new Set<MapState>(["attention", "warning", "risk", "severe"]);
/** 节点与图例共用同一组 6 态色标，作为 CSS 变量注入节点样式。 */
const stateColorVars = Object.fromEntries(
  STRATEGY_RISK_STATES.map((state) => [`--map-state-${state}`, strategyRiskColor(state)])
) as Record<string, string>;

const { t } = useI18n();
const settings = useSettingsStore();
const isWide = useMediaQuery(DETAIL_DOCK_QUERY);
const reduceMotion = useMediaQuery("(prefers-reduced-motion: reduce)");

const { zoomIn, zoomOut, setCenter, setViewport, getViewport } = useVueFlow();

const viewMode = ref<"branch" | "tree">("tree");
const branchRef = ref<InstanceType<typeof StrategyBranch>>();
async function changeView() {
  clearSelection();
  expanded.value = defaultExpandedIds(tree.value);
  await nextTick();
  if (matches.value.active) locateMatches();
  else if (viewMode.value === "tree") await focusEntry();
}
const tree = ref<PerfStrategyNode[]>([]);
const options = ref<StrategyDashboardOptions>();
const period = ref("");
const quarter = ref<QuarterKey>("q3");
const deptName = ref<string>();
const riskFilter = ref<MapState | "">("");
const progressFilter = ref<PerfStrategyProgressGrade | "">("");
const keyword = ref("");
const debouncedKeyword = refDebounced(keyword, 180);
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: t("module_perf.strategy.map.year") },
  { key: "quarter", label: t("module_perf.strategy.map.quarter"), wide: true },
  { key: "dept", label: t("module_perf.strategy.map.dept") },
  { key: "risk_filter", label: t("module_perf.strategy.map.riskFilter") },
  { key: "progress_filter", label: t("module_perf.strategy.map.progressFilter") },
  { key: "keyword", label: t("module_perf.strategy.map.keywordLabel") },
]);
const expanded = ref(new Set<string>());
const manualPositions = ref<Record<string, { x: number; y: number }>>({});
const selectedId = ref<string>();
const drawerVisible = ref(false);
const loading = ref(false);
const error = ref("");
const zoomPercent = ref(100);
const viewport = ref<ViewportTransform>({ x: 0, y: 0, zoom: 1 });
const canvasRef = ref<HTMLElement>();
const periodQuarterCache = new Map<string, QuarterKey>();
let dashboardSeq = 0;
let periodSeq = 0;
let treeSeq = 0;
let filtersWereActive = false;
let locateCursor = 0;

const patternColor = computed(() =>
  settings.isDark ? getCssVar("--vi-border-soft").trim() : getCssVar("--vi-border").trim()
);
const periodOptions = computed(() => {
  const periods = options.value?.periods ?? [];
  const current = options.value?.current_period ?? periods[0];
  const list = periods.map((value) => ({
    value,
    label: `${value}（${
      value === current
        ? t("module_perf.strategy.map.yearCurrent")
        : t("module_perf.strategy.map.yearHistory")
    }）`,
  }));
  if (period.value && !periods.includes(period.value)) {
    list.unshift({ value: period.value, label: period.value });
  }
  return list;
});
const quarterOptions = computed(() =>
  QUARTERS.map((value) => ({ value, label: t(`module_perf.strategy.tracking.${value}`) }))
);
// 与仪表盘/策略管理同一口径：按战略树实际可匹配的承接部门名筛选
const deptFilterOptions = computed(() => strategyDeptFilterOptions(options.value?.depts));
const riskOptions = computed(() =>
  RISK_STATES.map((state) => ({ value: state, label: legendLabel(state) }))
);
const progressOptions = computed(() =>
  PROGRESS_GRADES.map((grade) => ({
    value: grade,
    label: t(`module_perf.strategy.status.${grade}`),
  }))
);

function legendLabel(state: MapState) {
  return state === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : t(`module_perf.strategy.risk.${state}`);
}
function legendColor(state: MapState) {
  return strategyRiskColor(state);
}

const isAnnual = computed(() => quarter.value === "year");
const graph = computed(() => buildMapGraph(tree.value, expanded.value, isAnnual.value));
const positions = computed(() => layoutMapGraph(graph.value, manualPositions.value));

/** 画布内的列标题：跟随视口平移/缩放，始终压在对应层级列的上方。 */
const columnHeaders = computed(() => {
  const defs: { level: MapNodeData["level"]; label: string }[] = [
    { level: "company", label: t("module_perf.strategy.level.company") },
    { level: "strategy", label: t("module_perf.strategy.map.statsStrategy") },
    { level: "level1", label: t("module_perf.strategy.level.level1") },
    { level: "level2", label: t("module_perf.strategy.level.level2") },
  ];
  const zoom = viewport.value.zoom;
  const opacity = zoom < 0.35 ? 0 : 1;
  return defs.flatMap((def) => {
    const nodes = graph.value.nodes.filter((item) => item.data.level === def.level);
    const xs = nodes
      .map((item) => positions.value[item.id]?.x)
      .filter((value): value is number => value !== undefined);
    if (!nodes.length || !xs.length) return [];
    const x = Math.min(...xs);
    return [
      {
        ...def,
        center: viewport.value.x + (x + nodes[0]!.data.width / 2) * zoom,
        opacity,
      },
    ];
  });
});

const filtersActive = computed(
  () => !!keyword.value.trim() || !!riskFilter.value || !!progressFilter.value || !!deptName.value
);
const matches = computed(() =>
  matchMapTree(tree.value, {
    keyword: debouncedKeyword.value,
    risk: riskFilter.value || "all",
    progress: progressFilter.value || "all",
    dept: deptName.value || "",
  })
);

watch(matches, (result) => {
  locateCursor = 0;
  if (!result.active) {
    if (filtersWereActive) {
      filtersWereActive = false;
      expanded.value = defaultExpandedIds(tree.value);
      manualPositions.value = {};
      void nextTick().then(() => focusEntry());
    }
    return;
  }
  filtersWereActive = true;
  const next = new Set(expanded.value);
  let changed = false;
  result.ancestors.forEach((id) => {
    if (id === "company" || next.has(id)) return;
    next.add(id);
    changed = true;
  });
  if (changed) {
    manualPositions.value = {};
    expanded.value = next;
  }
  void nextTick().then(() => locateMatches());
});

/** 筛选高亮：命中节点 + 祖先链；仅风险/进度筛选时同步点亮命中分支的下级。 */
const highlightIds = computed(() => {
  if (!matches.value.active) return null;
  const ids = new Set<string>(["company"]);
  matches.value.ancestors.forEach((id) => ids.add(id));
  matches.value.matched.forEach((id) => ids.add(id));
  const branchOnly = !deptName.value && (!keyword.value.trim() || viewMode.value === "branch");
  if (!branchOnly) return ids;
  const addDescendants = (id: string) => {
    (graph.value.childrenMap.get(id) ?? []).forEach((child) => {
      if (ids.has(child)) return;
      ids.add(child);
      addDescendants(child);
    });
  };
  matches.value.matched.forEach(addDescendants);
  return ids;
});

const chainIds = computed(() => {
  if (!selectedId.value) return null;
  const ids = new Set<string>([selectedId.value]);
  let current = graph.value.nodeMap.get(selectedId.value);
  while (current?.data.parentId) {
    ids.add(current.data.parentId);
    current = graph.value.nodeMap.get(current.data.parentId);
  }
  const addDescendants = (id: string) => {
    (graph.value.childrenMap.get(id) ?? []).forEach((child) => {
      if (ids.has(child)) return;
      ids.add(child);
      addDescendants(child);
    });
  };
  addDescendants(selectedId.value);
  return ids;
});

const flowNodes = computed<Node<MapNodeData>[]>(() =>
  graph.value.nodes.map((item) => ({
    id: item.id,
    type: "map",
    position: positions.value[item.id] ?? { x: 0, y: 0 },
    // 交互态（选中/高亮/链路）通过节点插槽 props 传入，节点对象只随树与布局变化，
    // 否则每次点击都会重建整张图的节点数据，Vue Flow 需要逐节点重新 diff。
    data: item.data,
    draggable: true,
    selectable: false,
    focusable: false,
    // 选中节点的层级交给 CSS（:has(.is-active)），节点对象不随选中变化
    zIndex: item.data.level === "company" ? 3 : undefined,
  }))
);

const flowEdges = computed<Edge[]>(() => {
  const edges: Edge[] = [];
  graph.value.edges.forEach((edge) => {
    const target = graph.value.nodeMap.get(edge.target);
    if (!target || !graph.value.nodeMap.has(edge.source)) return;
    const dimmed =
      !!highlightIds.value &&
      !(highlightIds.value.has(edge.source) && highlightIds.value.has(edge.target));
    const inChain = !!chainIds.value?.has(edge.source) && !!chainIds.value?.has(edge.target);
    // 连线只承担承接关系，不叠加风险色；风险由一级策略标签表达。
    const color =
      target.data.level === "level2" ? "var(--el-border-color)" : "var(--el-border-color-dark)";
    edges.push({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "default",
      style: {
        stroke: inChain ? "var(--el-color-primary)" : color,
        strokeWidth: inChain ? 2 : 1,
        strokeLinecap: "round",
        opacity: dimmed ? 0.14 : inChain ? 1 : 0.55,
      },
    });
  });
  return edges;
});

const stats = computed(() => {
  let level1 = 0;
  let level2 = 0;
  let risk = 0;
  let untracked = 0;
  tree.value.forEach((theme) => {
    (theme.children ?? []).forEach((item) => {
      level1 += 1;
      level2 += item.children?.length ?? 0;
      if (!item.latest_tracking) {
        untracked += 1;
      } else if (RISKY_STATES.has(item.risk_status)) {
        risk += 1;
      }
    });
  });
  return { strategies: tree.value.length, level1, level2, risk, untracked };
});

const matchIds = computed(() =>
  graph.value.nodes.filter((item) => matches.value.matched.has(item.id)).map((item) => item.id)
);
const matchedCount = computed(() => matchIds.value.length);

/** 详情使用完整树节点，节点被收起后详情仍可查看。 */
const detailGraph = computed(() => buildMapGraph(tree.value, expandableIds(tree.value)));
function mapDataId(data: MapNodeData): string {
  return data.id;
}
function withState(data: MapNodeData): MapNodeData {
  return {
    ...data,
    collapsed: data.level !== "company" && data.level !== "level2" && !expanded.value.has(data.id),
    active: selectedId.value === data.id,
  };
}
const selectedNode = computed<MapNodeData | null>(() => {
  const node = detailGraph.value.nodeMap.get(selectedId.value ?? "");
  return node ? withState(node.data) : null;
});
const detailChain = computed<MapNodeData[]>(() => {
  const chain: MapNodeData[] = [];
  let current = detailGraph.value.nodeMap.get(selectedId.value ?? "");
  while (current) {
    chain.unshift(withState(current.data));
    current = current.data.parentId
      ? detailGraph.value.nodeMap.get(current.data.parentId)
      : undefined;
  }
  return chain;
});
const detailOpen = computed(() => drawerVisible.value && !!selectedNode.value);
const detailDocked = computed(() => detailOpen.value && isWide.value);

/** 抽屉让位/复位时按剩余画布重新摆放当前可见节点：能放下就居中，超宽则左侧对齐。 */
watch(detailDocked, (docked) => {
  const el = canvasRef.value;
  if (!el) return;
  const ids = visibleIds();
  if (!ids.length) return;
  // 固定节点尺寸 + 当前视口即可算出屏幕坐标，不再逐节点 getBoundingClientRect 强制布局
  const bounds = nodeBounds(ids);
  if (!Number.isFinite(bounds.minX)) return;
  const zoom = viewport.value.zoom;
  const paneLeft = el.getBoundingClientRect().left;
  const minX = paneLeft + viewport.value.x + bounds.minX * zoom;
  const maxRight = paneLeft + viewport.value.x + bounds.maxX * zoom;
  const width = el.clientWidth + (docked ? -DETAIL_WIDTH : DETAIL_WIDTH);
  if (width <= 0) return;
  const padding = 40;
  const contentWidth = maxRight - minX;
  const shift =
    contentWidth <= width - padding * 2
      ? paneLeft + width / 2 - (minX + maxRight) / 2
      : paneLeft + padding - minX;
  if (Math.abs(shift) < 1) return;
  const current = getViewport();
  void setViewport(
    { ...current, x: current.x + shift },
    { duration: reduceMotion.value ? 0 : 280 }
  );
});

function visibleIds(): string[] {
  return graph.value.nodes.map((item) => item.id);
}
function nodeBounds(ids: string[]) {
  const bounds = { minX: Infinity, minY: Infinity, maxX: -Infinity, maxY: -Infinity };
  ids.forEach((id) => {
    const node = graph.value.nodeMap.get(id);
    const position = positions.value[id];
    if (!node || !position) return;
    bounds.minX = Math.min(bounds.minX, position.x);
    bounds.minY = Math.min(bounds.minY, position.y);
    bounds.maxX = Math.max(bounds.maxX, position.x + node.data.width);
    bounds.maxY = Math.max(bounds.maxY, position.y + node.data.height);
  });
  return bounds;
}
/** 固定节点尺寸已知，直接按图坐标计算视口，不依赖 DOM 测量。 */
async function fitToNodes(
  ids: string[],
  options: {
    padding?: number;
    paddingTop?: number;
    minZoom?: number;
    maxZoom?: number;
    duration?: number;
  } = {}
) {
  await nextTick();
  const el = canvasRef.value;
  if (!el || !ids.length) return;
  const bounds = nodeBounds(ids);
  if (!Number.isFinite(bounds.minX)) return;
  const width = el.clientWidth;
  const height = el.clientHeight;
  if (!width || !height) return;
  const padding = options.padding ?? 40;
  // 顶部给画布内的列标题留出空间，避免首屏把第一行节点压在标题下面。
  const paddingTop = options.paddingTop ?? 52;
  const boxWidth = Math.max(1, width - padding * 2);
  const boxHeight = Math.max(1, height - paddingTop - padding);
  const zoom = Math.min(
    options.maxZoom ?? 1,
    Math.max(
      options.minZoom ?? 0.1,
      Math.min(
        boxWidth / Math.max(1, bounds.maxX - bounds.minX),
        boxHeight / Math.max(1, bounds.maxY - bounds.minY)
      )
    )
  );
  const centerX = (bounds.minX + bounds.maxX) / 2;
  const centerY = (bounds.minY + bounds.maxY) / 2;
  const contentWidth = (bounds.maxX - bounds.minX) * zoom;
  const contentHeight = (bounds.maxY - bounds.minY) * zoom;
  // 内容超出可读画布时顶部/左侧对齐，避免把首个战略与公司根节点居中到视口外。
  await setViewport(
    {
      x: contentWidth <= boxWidth ? width / 2 - centerX * zoom : padding - bounds.minX * zoom,
      y:
        contentHeight <= boxHeight
          ? paddingTop + boxHeight / 2 - centerY * zoom
          : paddingTop - bounds.minY * zoom,
      zoom,
    },
    { duration: options.duration ?? 320 }
  );
}
// 长树保持字号可读，以公司为视口中心。宽度不足时优先让四列同时可见。
async function focusEntry() {
  await nextTick();
  const el = canvasRef.value;
  const root = graph.value.nodeMap.get("company");
  const point = positions.value.company;
  if (!el || !root || !point || !el.clientWidth) return;
  const bounds = nodeBounds(visibleIds());
  const width = Math.max(1, bounds.maxX - bounds.minX);
  const zoom = Math.min(0.9, Math.max(0.55, (el.clientWidth - 64) / width));
  await setViewport({
    x:
      (el.clientWidth - width * zoom < 0 ? 24 : (el.clientWidth - width * zoom) / 2) -
      bounds.minX * zoom,
    y: (el.clientHeight + 40) / 2 - (point.y + root.data.height / 2) * zoom,
    zoom,
  });
}
function onViewportChange(transform: ViewportTransform) {
  zoomPercent.value = Math.round(transform.zoom * 100);
  viewport.value = { ...transform };
}

function onNodeClick({ event, node }: NodeMouseEvent) {
  if ((event.target as HTMLElement | null)?.closest("[data-map-toggle]")) return;
  selectNode(node.id);
}
function onNodeDragStop({ node }: NodeDragEvent) {
  manualPositions.value = {
    ...manualPositions.value,
    [node.id]: { x: node.position.x, y: node.position.y },
  };
}
function onPaneClick() {
  clearSelection();
}
function clearSelection() {
  selectedId.value = undefined;
  drawerVisible.value = false;
}

function selectNode(nodeOrId: MapNodeData | string) {
  selectedId.value = typeof nodeOrId === "string" ? nodeOrId : mapDataId(nodeOrId);
  if (viewMode.value === "branch") void branchRef.value?.locate(selectedId.value);
  drawerVisible.value = true;
}
async function focusSelected() {
  if (viewMode.value === "branch") return branchRef.value?.locate(selectedId.value ?? "");
  if (selectedId.value) await focusNode(selectedId.value);
}
async function focusNode(id: string, minZoom = 0.55) {
  let node = graph.value.nodeMap.get(id);
  if (!node) {
    // 目标被收起时先展开祖先链，再居中到节点。
    const parents: string[] = [];
    let current = detailGraph.value.nodeMap.get(id)?.data.parentId;
    while (current) {
      parents.unshift(current);
      current = detailGraph.value.nodeMap.get(current)?.data.parentId;
    }
    const next = new Set(expanded.value);
    parents.forEach((parent) => next.add(parent));
    expanded.value = next;
    await nextTick();
    node = graph.value.nodeMap.get(id);
  }
  const position = positions.value[id];
  if (!node || !position) return;
  const zoom = Math.max(getViewport().zoom, minZoom);
  void setCenter(position.x + node.data.width / 2, position.y + node.data.height / 2, {
    duration: 350,
    zoom,
  });
}
async function toggleNode(id: string) {
  if (viewMode.value === "branch") {
    viewMode.value = "tree";
    await nextTick();
    await focusEntry();
  }
  const before = positions.value[id];
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
  manualPositions.value = {};
  const after = positions.value[id];
  if (!before || !after) return;
  const { x, y, zoom } = getViewport();
  await nextTick();
  await setViewport({
    x: x + (before.x - after.x) * zoom,
    y: y + (before.y - after.y) * zoom,
    zoom,
  });
}
async function expandAll() {
  expanded.value = expandableIds(tree.value);
  resetView();
}
async function collapseAll() {
  expanded.value = new Set();
  resetView();
}
/** 重置：同时复位筛选条件与画布视图（文档 1211 工具条口径）。 */
async function resetLayout() {
  deptName.value = undefined;
  riskFilter.value = "";
  progressFilter.value = "";
  keyword.value = "";
  clearSelection();
  expanded.value = defaultExpandedIds(tree.value);
  resetView();
}
function resetView() {
  if (viewMode.value === "branch") {
    void branchRef.value?.locate("company");
    return;
  }
  manualPositions.value = {};
  void focusEntry();
}
function orderedMatchIds(): string[] {
  return [...matchIds.value].sort((a, b) => {
    const left = positions.value[a];
    const right = positions.value[b];
    return (left?.y ?? 0) - (right?.y ?? 0) || (left?.x ?? 0) - (right?.x ?? 0);
  });
}
/** 定位命中节点时带出所属战略分支（同级 + 直属下级），避免只看到一个孤立的节点。 */
async function focusMatch(id: string) {
  if (viewMode.value === "branch") return branchRef.value?.locate(id);
  if (graph.value.nodeMap.get(id)?.data.collapsed) {
    expanded.value = new Set([...expanded.value, id]);
    manualPositions.value = {};
    await nextTick();
  }
  const ids = new Set<string>([id]);
  let currentId = id;
  while (true) {
    const parentId = graph.value.nodeMap.get(currentId)?.data.parentId;
    if (!parentId) break;
    const parent = graph.value.nodeMap.get(parentId);
    // 公司层不进入搜索视口：公司节点与首个战略对齐，跨分支定位时会拉出一个空旷的包围盒。
    if (!parent || parent.data.level === "company") break;
    ids.add(parentId);
    (graph.value.childrenMap.get(parentId) ?? []).forEach((sibling) => ids.add(sibling));
    if (parent.data.level === "strategy") break;
    currentId = parentId;
  }
  (graph.value.childrenMap.get(id) ?? []).forEach((child) => ids.add(child));
  await fitToNodes([...ids], {
    minZoom: 0.5,
    maxZoom: 0.9,
    padding: 44,
    paddingTop: 52,
    duration: 360,
  });
}
function focusFirstMatch() {
  const ids = orderedMatchIds();
  if (!ids.length) return;
  locateCursor = ids.length > 1 ? 1 : 0;
  void focusMatch(ids[0]!);
}
function locateMatches() {
  if (viewMode.value === "branch") return focusFirstMatch();
  const visible = matchIds.value;
  if (!visible.length) return;
  // 命中范围过大时整体适配会缩到不可读；改为聚焦首个命中，其余用「定位命中」逐个轮询。
  const el = canvasRef.value;
  const bounds = nodeBounds(visible);
  if (el && Number.isFinite(bounds.minX)) {
    const padding = 40;
    const paddingTop = 52;
    const fitZoom = Math.min(
      0.9,
      Math.min(
        (el.clientWidth - padding * 2) / Math.max(1, bounds.maxX - bounds.minX),
        (el.clientHeight - paddingTop - padding) / Math.max(1, bounds.maxY - bounds.minY)
      )
    );
    if (fitZoom < 0.5) {
      focusFirstMatch();
      return;
    }
  }
  void fitToNodes(visible, {
    minZoom: 0.3,
    maxZoom: 0.9,
    padding: 72,
    paddingTop: 52,
    duration: 420,
  });
}
/** 搜索定位按画布顺序逐个居中，连续点击可轮询全部命中节点。 */
async function locateNext() {
  const ids = orderedMatchIds();
  if (!ids.length) return;
  const id = ids[locateCursor % ids.length]!;
  locateCursor += 1;
  await focusMatch(id);
}

// 全年是纯战略展示模式：风险/进度筛选置灰且不保留旧条件。
watch(isAnnual, (annual) => {
  if (!annual) return;
  riskFilter.value = "";
  progressFilter.value = "";
});

function onQuarterChange(value: string | number | boolean) {
  quarter.value = String(value) as QuarterKey;
  void reloadTree();
}
/** 承接部门改为前端高亮：不再重取树，避免服务端裁枝导致全景被打散。 */
async function onDeptChange() {
  await nextTick();
  if (matches.value.active) locateMatches();
}

async function refresh() {
  if (!options.value) {
    await loadDashboard();
    return;
  }
  await reloadTree();
}

async function loadDashboard() {
  const seq = ++dashboardSeq;
  loading.value = true;
  error.value = "";
  try {
    // 首屏一次请求拿齐选项、默认周期与完整树，不再「仪表盘 → 树」串行两次往返
    const res = await PerfStrategyAPI.getMap({
      level: "full",
      period: period.value || undefined,
      // 未选周期时由服务端决定默认季度，避免客户端 q3 覆盖服务端结论
      quarter: period.value ? quarter.value : undefined,
    });
    if (seq !== dashboardSeq) return;
    const snapshot = res.data.data;
    options.value = snapshot.options;
    period.value = snapshot.period ?? "";
    quarter.value = snapshot.quarter;
    if (snapshot.period) periodQuarterCache.set(snapshot.period, snapshot.quarter);
    await applyTree(snapshot.tree ?? [], "entry");
  } catch (err) {
    if (seq === dashboardSeq) {
      error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
    }
  } finally {
    if (seq === dashboardSeq) loading.value = false;
  }
}

async function onPeriodChange(value: string) {
  const seq = ++periodSeq;
  ++dashboardSeq;
  period.value = value;
  if (!value) {
    await reloadTree();
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    const nextQuarter = periodQuarterCache.get(value);
    if (nextQuarter) {
      if (seq !== periodSeq) return;
      quarter.value = nextQuarter;
      await reloadTree(false, "entry");
      return;
    }
    // 未缓存季度时用 /map 一次拿齐季度、选项与完整树：原来要先仪表盘再串行取树
    const res = await PerfStrategyAPI.getMap({
      period: value,
      level: "full",
    });
    if (seq !== periodSeq) return;
    const snapshot = res.data.data;
    options.value = snapshot.options;
    quarter.value = snapshot.quarter;
    if (snapshot.period) periodQuarterCache.set(snapshot.period, snapshot.quarter);
    ++treeSeq; // 作废切换前仍在途的树请求
    await applyTree(snapshot.tree ?? [], "entry");
  } catch (err) {
    if (seq === periodSeq) {
      error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
    }
  } finally {
    if (seq === periodSeq) loading.value = false;
  }
}

async function applyTree(
  nodes: PerfStrategyNode[],
  focus: "entry" | "fit" | "none",
  expandBranches = false,
  resetExpansion = false
) {
  tree.value = nodes;
  const valid = expandableIds(nodes);
  let next = resetExpansion
    ? new Set<string>()
    : new Set([...expanded.value].filter((id) => valid.has(id)));
  if (expandBranches) next = expandableIds(nodes);
  if (!next.size && nodes.length) next = defaultExpandedIds(nodes);
  expanded.value = next;
  manualPositions.value = {};
  if (focus !== "none" && viewMode.value === "tree") await focusEntry();
}

async function reloadTree(
  expandBranches = false,
  focus: "entry" | "fit" | "none" = "none",
  resetExpansion = false
) {
  const seq = ++treeSeq;
  if (!period.value) {
    tree.value = [];
    return;
  }
  loading.value = true;
  error.value = "";
  try {
    const res = await PerfStrategyAPI.getTree({
      period: period.value,
      quarter: quarter.value,
      level: "full",
    });
    if (seq !== treeSeq) return;
    await applyTree(res.data.data ?? [], focus, expandBranches, resetExpansion);
  } catch (err) {
    if (seq === treeSeq) {
      error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
    }
  } finally {
    if (seq === treeSeq) loading.value = false;
  }
}

onMounted(() => {
  void loadDashboard();
});
</script>

<style scoped>
/* 地图专属色板：层级色条 / 进度 / 风险 / 公司根节点，统一在这里适配深浅主题。 */
.strategy-map {
  --map-risk: var(--vi-brand-orange);
  --map-accent-strategy: var(--brand-blue-ink);
  --map-accent-l1: var(--vi-brand-teal);
  --map-accent-l2: var(--brand-green-ink);
  --map-level2-bg: var(--default-box-color);
  --map-progress: var(--vi-brand-teal);
  --map-node-bg: var(--el-bg-color);
  --map-company-bg: var(--vi-company-bg);
  --map-company-border: rgb(255 255 255 / 10%);
  --map-company-accent: var(--brand-green);
  --map-company-dot: var(--vi-ink-1);

  transition: padding-right 0.28s ease;
}

/* 宽屏把右侧抽屉的宽度让出来：画布只占剩余空间，不再伸到抽屉下面。 */
.strategy-map.is-wide.has-detail {
  padding-right: var(--map-detail-width);
}

.strategy-map.is-dark {
  --map-company-border: rgb(255 255 255 / 14%);
}

/* 季度属于筛选条件，品牌色留给地图视图。 */
.map-toolbar-card :deep(.search-field .el-segmented) {
  --el-segmented-item-selected-color: var(--el-text-color-primary);
  --el-segmented-item-selected-bg-color: var(--el-fill-color-darker);
}

.map-actions,
.map-tools {
  display: flex;
  gap: 8px;
  align-items: center;
}

.map-actions {
  flex-wrap: wrap;
  justify-content: flex-end;
  margin-inline-start: auto;
}

.map-actions .el-segmented,
.map-actions .el-button {
  height: var(--fa-filter-control-height);
}

.map-actions .el-button {
  --el-button-hover-text-color: var(--el-text-color-primary);
  --el-button-hover-bg-color: var(--el-fill-color-light);
  --el-button-hover-border-color: var(--el-border-color-dark);
  --el-button-active-text-color: var(--el-text-color-primary);
  --el-button-active-bg-color: var(--el-fill-color);
  --el-button-active-border-color: var(--el-border-color-darker);
}

.map-tools .el-button {
  width: var(--fa-filter-control-height);
  padding: 0;
  margin: 0;
  font-size: var(--font-size-h3);
}

.map-status-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: center;
  padding-top: 8px;
  margin-top: 8px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  border-top: 1px solid var(--el-border-color-lighter);
}

.map-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
  align-items: baseline;
}

.map-stat {
  display: inline-flex;
  gap: 4px;
  align-items: baseline;
  white-space: nowrap;
}

.map-stat + .map-stat::before {
  margin-right: 8px;
  color: var(--el-text-color-placeholder);
  content: "·";
}

.map-stat b {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-primary);
}

.map-stat.is-risk b {
  color: var(--el-color-danger);
}

.map-stat.is-muted b {
  color: var(--el-text-color-secondary);
}

.map-legend-trigger {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding: 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: none;
}

.map-legend-trigger:hover {
  color: var(--el-text-color-primary);
}

.map-legend-panel {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 6px 14px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.map-legend__item {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  white-space: nowrap;
}

.map-legend__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.map-legend__dot.is-empty {
  background: transparent;
  border: 1px dashed var(--el-text-color-placeholder);
}

.map-legend__line {
  display: inline-block;
  width: 20px;
  border-top: 1.5px solid var(--el-border-color-dark);
}

.map-legend__note {
  grid-column: 1 / -1;
  margin: 2px 0 0;
  line-height: 1.5;
  color: var(--el-text-color-placeholder);
}

.map-status-extra {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 10px;
  align-items: center;
}

.map-focus-tag {
  max-width: 260px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.map-matched {
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

/* 画布：卡片 body 作为 flex 容器，画布直接填满剩余高度。 */
.map-card {
  display: flex;
  flex-direction: column;
  overflow: hidden;
}

.map-canvas {
  position: relative;
  flex: 1;
  min-height: 360px;
  overflow: hidden;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.map-flow {
  width: 100%;
  height: 100%;
}

.map-flow :deep(.vue-flow__pane) {
  cursor: grab;
}

.map-flow :deep(.vue-flow__node-map) {
  padding: 0;
  background: transparent;
  border: none;
}

/* 选中节点压在相邻节点之上；状态类在节点组件内部，故用 :has 选择 */
.map-flow :deep(.vue-flow__node:has(.map-node.is-active)) {
  z-index: 2;
}

.map-columns {
  position: absolute;
  inset: 0 0 auto;
  z-index: 4;
  height: 38px;
  overflow: hidden;
  pointer-events: none;
  background: linear-gradient(var(--el-bg-color) 70%, transparent);
}

.map-columns__item {
  position: absolute;
  top: 8px;
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 2px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  background: color-mix(in srgb, var(--el-bg-color) 82%, transparent);
  border-radius: 6px;
  backdrop-filter: blur(4px);
  transform: translateX(-50%);
  transition: opacity 0.2s ease;
}

.map-columns__dot {
  width: 6px;
  height: 6px;
  background: var(--el-border-color-darker);
  border-radius: 50%;
}

.map-columns__item.is-company .map-columns__dot {
  background: var(--map-company-dot);
}

.map-columns__item.is-strategy .map-columns__dot {
  background: var(--map-accent-strategy);
}

.map-columns__item.is-level1 .map-columns__dot {
  background: var(--map-accent-l1);
}

.map-columns__item.is-level2 .map-columns__dot {
  background: var(--map-accent-l2);
}

.map-canvas-tools {
  position: absolute;
  bottom: 12px;
  left: 12px;
  z-index: 4;
  display: flex;
  gap: 1px;
  align-items: center;
  height: 30px;
  padding: 0 4px;
  background: color-mix(in srgb, var(--el-bg-color) 88%, transparent);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  backdrop-filter: blur(6px);
}

.map-zoom-label {
  min-width: 36px;
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.map-canvas-tools__divider {
  width: 1px;
  height: 14px;
  margin: 0 3px;
  background: var(--el-border-color-lighter);
}

.map-empty {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  pointer-events: none;
}

.map-error {
  position: absolute;
  top: 44px;
  left: 50%;
  z-index: 5;
  width: min(560px, calc(100% - 24px));
  transform: translateX(-50%);
}

@media (width <= 900px) {
  .map-status-extra {
    margin-left: 0;
  }

  .map-canvas {
    min-height: 420px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .strategy-map {
    transition: none;
  }

  .map-columns__item {
    transition: none;
  }
}
</style>
