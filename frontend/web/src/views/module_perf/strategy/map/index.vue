<!--
  战略地图：公司 → 战略主题 → 一级策略 → 二级策略的分层画布。
  复用项目已有 @vue-flow/core + dagre 技术栈（不新增图形依赖），
  布局采用固定节点尺寸的 LR 分层（参考 G6 compact-box / ECharts tree 的紧凑树思路）。
-->
<template>
  <div class="strategy-map fa-full-height flex flex-col">
    <!-- 筛选与操作 -->
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="map-toolbar-head">
        <div class="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 class="section-title">{{ t("module_perf.strategy.map.title") }}</h1>
          <p class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.strategy.map.subtitle") }}
          </p>
          <ElTooltip :content="t('module_perf.strategy.map.hint')" placement="bottom">
            <ElIcon class="map-help"><QuestionFilled /></ElIcon>
          </ElTooltip>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElTooltip :content="t('module_perf.strategy.map.caliberHint')" placement="bottom">
            <span v-if="period" class="map-caliber">
              <ElIcon :size="13"><Calendar /></ElIcon>
              {{ period }} · {{ quarterLabel }}
            </span>
          </ElTooltip>
          <ElTooltip :content="t('module_perf.strategy.map.refresh')" placement="top">
            <ElButton :icon="Refresh" circle :loading="loading" @click="refresh" />
          </ElTooltip>
        </div>
      </div>

      <div class="map-filter-bar">
        <label class="map-filter">
          <span class="map-filter__label">{{ t("module_perf.strategy.map.year") }}</span>
          <ElSelect
            v-model="period"
            class="map-filter__select"
            :placeholder="t('module_perf.strategy.map.all')"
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
        </label>

        <div class="map-filter">
          <span class="map-filter__label">{{ t("module_perf.strategy.map.quarter") }}</span>
          <ElSegmented
            :model-value="quarter"
            :options="quarterOptions"
            size="small"
            @change="onQuarterChange"
          />
        </div>

        <label class="map-filter">
          <span class="map-filter__label">{{ t("module_perf.strategy.map.dept") }}</span>
          <ElSelect
            v-model="deptName"
            class="map-filter__select is-wide"
            :placeholder="t('module_perf.strategy.map.all')"
            clearable
            filterable
            @change="onDeptChange"
          >
            <ElOption v-for="item in deptFilterOptions" :key="item" :value="item" :label="item" />
          </ElSelect>
        </label>

        <label class="map-filter">
          <span class="map-filter__label">{{ t("module_perf.strategy.map.riskFilter") }}</span>
          <ElSelect
            v-model="riskFilter"
            class="map-filter__select"
            :placeholder="t('module_perf.strategy.map.all')"
          >
            <ElOption
              v-for="item in riskOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </label>

        <label class="map-filter">
          <span class="map-filter__label">{{ t("module_perf.strategy.map.progressFilter") }}</span>
          <ElSelect
            v-model="progressFilter"
            class="map-filter__select"
            :placeholder="t('module_perf.strategy.map.all')"
          >
            <ElOption
              v-for="item in progressOptions"
              :key="item.value"
              :value="item.value"
              :label="item.label"
            />
          </ElSelect>
        </label>

        <ElInput
          v-model="keyword"
          class="map-search"
          :placeholder="t('module_perf.strategy.map.searchPlaceholder')"
          clearable
          @keyup.enter="locateMatches"
        >
          <template #prefix
            ><ElIcon><Search /></ElIcon
          ></template>
        </ElInput>

        <div class="map-actions">
          <ElButton text :icon="Expand" @click="expandAll">
            {{ t("module_perf.strategy.map.expandAll") }}
          </ElButton>
          <ElButton text :icon="Fold" @click="collapseAll">
            {{ t("module_perf.strategy.map.collapseAll") }}
          </ElButton>
          <ElButton text :icon="RefreshLeft" @click="resetLayout">
            {{ t("module_perf.strategy.map.resetLayout") }}
          </ElButton>
          <ElButton text :icon="FullScreen" @click="requestFit">
            {{ t("module_perf.strategy.map.fitView") }}
          </ElButton>
          <ElDivider direction="vertical" />
          <ElButton
            :icon="ZoomOut"
            circle
            text
            :title="t('module_perf.strategy.map.zoomOut')"
            @click="zoomOut()"
          />
          <span class="map-zoom-label">{{ zoomPercent }}%</span>
          <ElButton
            :icon="ZoomIn"
            circle
            text
            :title="t('module_perf.strategy.map.zoomIn')"
            @click="zoomIn()"
          />
        </div>
      </div>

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
          <span class="map-stat is-risk"
            ><b>{{ stats.risk }}</b
            >{{ t("module_perf.strategy.map.statsRisk") }}</span
          >
          <span class="map-stat"
            ><b>{{ stats.untracked }}</b
            >{{ t("module_perf.strategy.map.statsUntracked") }}</span
          >
        </div>

        <div class="map-legend" :aria-label="t('module_perf.strategy.map.legend')">
          <span v-for="item in LEGEND_STATES" :key="item" class="map-legend__item">
            <i class="map-legend__dot" :style="{ backgroundColor: legendColor(item) }" />
            {{ legendLabel(item) }}
          </span>
          <span class="map-legend__item">
            <i class="map-legend__line" />
            {{ t("module_perf.strategy.map.legendInherit") }}
          </span>
          <span class="map-legend__item">
            <i class="map-legend__line is-risk" />
            {{ t("module_perf.strategy.map.legendRisk") }}
          </span>
        </div>

        <div class="ml-auto flex flex-wrap items-center gap-2">
          <template v-if="filtersActive">
            <span class="text-(--el-color-primary)">
              {{ t("module_perf.strategy.map.matched", { count: matchedCount }) }}
            </span>
            <ElButton
              v-if="matches.matched.size"
              link
              type="primary"
              :icon="Aim"
              @click="locateMatches"
            >
              {{ t("module_perf.strategy.map.locateHit") }}
            </ElButton>
          </template>
        </div>
      </div>
    </ElCard>

    <!-- 画布 -->
    <ElCard
      v-loading="loading"
      class="fa-card-xs mt-3 min-h-0 flex-1"
      shadow="hover"
      :body-style="{ padding: '12px' }"
    >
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

      <div v-else ref="canvasRef" class="map-canvas">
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
            <PerfStrategyMapNode :data="data" :selected="selected" @toggle="toggleNode(id)" />
          </template>
          <FaFlowCanvasTools :pattern-color="patternColor" :show-interactive="true" />
        </VueFlow>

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
    </ElCard>

    <PerfStrategyMapDetail
      v-model="drawerVisible"
      :modal="false"
      :lock-scroll="false"
      :node="selectedNode"
      :chain="detailChain"
      :period="period"
      :quarter="quarter"
      :can-edit="canEdit"
      @locate="focusSelected"
      @toggle="selectedNode && toggleNode(mapDataId(selectedNode))"
      @select-node="selectNode"
      @edit="openEditNode"
      @create="openCreateChild"
      @delete="handleDeleteNode"
    />

    <PerfStrategyNodeEditor ref="editorRef" :dept-options="deptOptions" @saved="handleNodeSaved" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfStrategyMap",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyNode,
  type PerfStrategyProgressGrade,
  type PerfTrackingQuarter,
  type StrategyDashboardOptions,
} from "@/api/module_perf/strategy";
import {
  MarkerType,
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
  Calendar,
  Expand,
  Fold,
  FullScreen,
  QuestionFilled,
  Refresh,
  RefreshLeft,
  Search,
  ZoomIn,
  ZoomOut,
} from "@element-plus/icons-vue";
import { ElMessage, ElResult } from "element-plus";
import { refDebounced } from "@vueuse/core";
import FaFlowCanvasTools from "@/components/workflow/FaFlowCanvasTools.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { useSettingsStore } from "@/store/modules/setting.store";
import PerfStrategyNodeEditor from "../components/strategy-node-editor.vue";
import { strategyDeptFilterOptions, useStrategyFieldLabels } from "../components/strategy-labels";
import PerfStrategyMapDetail from "./components/strategy-map-detail.vue";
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
const LEGEND_STATES: MapState[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "not_reported",
];
const PROGRESS_GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
const RISK_EDGE_STATES = new Set<MapState>(["attention", "warning", "risk", "severe"]);
const STATE_COLORS: Record<MapState, string> = {
  normal: "var(--el-color-success)",
  attention: "var(--el-color-info)",
  warning: "var(--el-color-warning)",
  risk: "#f97316",
  severe: "var(--el-color-danger)",
  closed: "var(--el-text-color-disabled)",
  not_reported: "var(--el-border-color-dark)",
};

const { t } = useI18n();
const labels = useStrategyFieldLabels();
const { hasAuth } = useAuth();
const settings = useSettingsStore();
const canEdit = computed(() => hasAuth("module_perf:strategy:maintain"));

const { zoomIn, zoomOut, setCenter, setViewport, getViewport } = useVueFlow();

const tree = ref<PerfStrategyNode[]>([]);
const options = ref<StrategyDashboardOptions>();
const period = ref("");
const quarter = ref<QuarterKey>("q3");
const deptName = ref<string>();
const riskFilter = ref<MapState | "all">("all");
const progressFilter = ref<PerfStrategyProgressGrade | "all">("all");
const keyword = ref("");
const debouncedKeyword = refDebounced(keyword, 180);
const expanded = ref(new Set<string>());
const manualPositions = ref<Record<string, { x: number; y: number }>>({});
const selectedId = ref<string>();
const drawerVisible = ref(false);
const loading = ref(false);
const error = ref("");
const zoomPercent = ref(100);
const canvasRef = ref<HTMLElement>();
const deptOptions = ref<PerfStrategyDeptOption[]>([]);
const editorRef = ref<InstanceType<typeof PerfStrategyNodeEditor> | null>(null);
const periodQuarterCache = new Map<string, QuarterKey>();
let dashboardSeq = 0;
let periodSeq = 0;
let treeSeq = 0;
let filtersWereActive = false;

const patternColor = computed(() => (settings.isDark ? "#30363d" : "#e4e7ed"));
const quarterLabel = computed(() => t(`module_perf.strategy.tracking.${quarter.value}`));
const periodOptions = computed(() => {
  const periods = options.value?.periods ?? [];
  const list = periods.map((value) => ({ value, label: value }));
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
const riskOptions = computed(() => [
  { value: "all", label: t("module_perf.strategy.map.all") },
  ...RISK_STATES.map((state) => ({ value: state, label: legendLabel(state) })),
]);
const progressOptions = computed(() => [
  { value: "all", label: t("module_perf.strategy.map.all") },
  ...PROGRESS_GRADES.map((grade) => ({
    value: grade,
    label: t(`module_perf.strategy.status.${grade}`),
  })),
]);

function legendLabel(state: MapState) {
  return state === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : t(`module_perf.strategy.risk.${state}`);
}
function legendColor(state: MapState) {
  return STATE_COLORS[state];
}

const graph = computed(() => buildMapGraph(tree.value, expanded.value));
const positions = computed(() => layoutMapGraph(graph.value, manualPositions.value));
const filtersActive = computed(
  () => !!keyword.value.trim() || riskFilter.value !== "all" || progressFilter.value !== "all"
);
const matches = computed(() =>
  matchMapTree(tree.value, {
    keyword: debouncedKeyword.value,
    risk: riskFilter.value,
    progress: progressFilter.value,
  })
);

watch(matches, (result) => {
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

/** 筛选高亮：命中节点 + 祖先链 + 命中分支的下级；未命中分支置灰但不隐藏。 */
const highlightIds = computed(() => {
  if (!matches.value.active) return null;
  const ids = new Set<string>(["company"]);
  matches.value.ancestors.forEach((id) => ids.add(id));
  matches.value.matched.forEach((id) => ids.add(id));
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
    data: {
      ...item.data,
      dimmed: !!highlightIds.value && !highlightIds.value.has(item.id),
      chain: !!chainIds.value?.has(item.id),
      matched: matches.value.matched.has(item.id),
      active: selectedId.value === item.id,
    },
    draggable: true,
    selectable: false,
    focusable: false,
    zIndex: item.data.level === "company" ? 3 : selectedId.value === item.id ? 2 : 1,
  }))
);

const flowEdges = computed<Edge[]>(() => {
  const edges: Edge[] = [];
  graph.value.edges.forEach((edge) => {
    const source = graph.value.nodeMap.get(edge.source);
    const target = graph.value.nodeMap.get(edge.target);
    if (!source || !target) return;
    const branchState = target.data.level === "level2" ? source.data.state : target.data.state;
    const branchRisky = !!branchState && RISK_EDGE_STATES.has(branchState);
    // 风险流光只用在「一级策略」承接边上；公司 → 战略的扇形边保持中性，避免满屏虚线。
    const risky = branchRisky && target.data.level === "level1";
    const dimmed =
      !!highlightIds.value &&
      !(highlightIds.value.has(edge.source) && highlightIds.value.has(edge.target));
    const inChain = !!chainIds.value?.has(edge.source) && !!chainIds.value?.has(edge.target);
    const color =
      branchRisky && target.data.level !== "strategy" && branchState
        ? STATE_COLORS[branchState]
        : target.data.level === "level2"
          ? "var(--el-border-color-darker)"
          : "var(--el-border-color-dark)";
    edges.push({
      id: edge.id,
      source: edge.source,
      target: edge.target,
      type: "smoothstep",
      animated: risky && !dimmed,
      style: {
        stroke: inChain ? "var(--el-color-primary)" : color,
        strokeWidth: inChain ? 2.4 : risky ? 2 : 1.3,
        opacity: dimmed ? 0.08 : inChain ? 1 : risky ? 0.85 : 0.55,
      },
      markerEnd: {
        type: MarkerType.ArrowClosed,
        color: inChain ? "var(--el-color-primary)" : color,
        width: 12,
        height: 12,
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
      } else if (RISK_EDGE_STATES.has(item.risk_status)) {
        risk += 1;
      }
    });
  });
  return { strategies: tree.value.length, level1, level2, risk, untracked };
});

const matchedCount = computed(
  () => graph.value.nodes.filter((item) => matches.value.matched.has(item.id)).length
);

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

function visibleIds(): string[] {
  return graph.value.nodes.map((item) => item.id);
}
/** 固定节点尺寸已知，直接按图坐标计算视口，不依赖 DOM 测量。 */
async function fitToNodes(
  ids: string[],
  options: { padding?: number; minZoom?: number; maxZoom?: number; duration?: number } = {}
) {
  await nextTick();
  const el = canvasRef.value;
  if (!el || !ids.length) return;
  let minX = Infinity;
  let minY = Infinity;
  let maxX = -Infinity;
  let maxY = -Infinity;
  ids.forEach((id) => {
    const node = graph.value.nodeMap.get(id);
    const position = positions.value[id];
    if (!node || !position) return;
    minX = Math.min(minX, position.x);
    minY = Math.min(minY, position.y);
    maxX = Math.max(maxX, position.x + node.data.width);
    maxY = Math.max(maxY, position.y + node.data.height);
  });
  if (!Number.isFinite(minX)) return;
  const width = el.clientWidth;
  const height = el.clientHeight;
  if (!width || !height) return;
  const padding = options.padding ?? 56;
  const zoom = Math.min(
    options.maxZoom ?? 1,
    Math.max(
      options.minZoom ?? 0.1,
      Math.min(
        (width - padding * 2) / Math.max(1, maxX - minX),
        (height - padding * 2) / Math.max(1, maxY - minY)
      )
    )
  );
  await setViewport(
    {
      x: width / 2 - ((minX + maxX) / 2) * zoom,
      y: height / 2 - ((minY + maxY) / 2) * zoom,
      zoom,
    },
    { duration: options.duration ?? 320 }
  );
}
function requestFit() {
  void fitToNodes(visibleIds());
}
/** 首屏聚焦公司 + 首个已填报战略及其邻近战略，避免全图适配导致文字过小。 */
async function focusEntry() {
  const anchorIndex = tree.value.findIndex((theme) =>
    (theme.children ?? []).some((l1) => l1.latest_tracking)
  );
  const start = Math.max(
    0,
    Math.min(anchorIndex < 0 ? 0 : anchorIndex, Math.max(0, tree.value.length - 4))
  );
  const entry = [
    "company",
    ...tree.value.slice(start, start + 4).map((theme) => `strategy-${theme.id}`),
  ];
  const anchor = tree.value[anchorIndex < 0 ? start : anchorIndex];
  const ids = new Set(entry.filter((id) => graph.value.nodeMap.has(id)));
  const addChildren = (parent: string) => {
    (graph.value.childrenMap.get(parent) ?? []).forEach((child) => {
      if (ids.has(child)) return;
      ids.add(child);
      addChildren(child);
    });
  };
  // 只把锚点战略的下级纳入首屏包围盒，其余战略保持折叠/局部展开状态。
  if (anchor) addChildren(`strategy-${anchor.id}`);
  await fitToNodes([...ids], { maxZoom: 0.9, padding: 48 });
}
function onViewportChange(viewport: ViewportTransform) {
  zoomPercent.value = Math.round(viewport.zoom * 100);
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
  selectedId.value = undefined;
  drawerVisible.value = false;
}

function selectNode(nodeOrId: MapNodeData | string) {
  selectedId.value = typeof nodeOrId === "string" ? nodeOrId : mapDataId(nodeOrId);
  drawerVisible.value = true;
}
async function focusSelected() {
  if (selectedId.value) await focusNode(selectedId.value);
}
async function focusNode(id: string) {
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
  const zoom = Math.max(getViewport().zoom, 0.55);
  void setCenter(position.x + node.data.width / 2, position.y + node.data.height / 2, {
    duration: 350,
    zoom,
  });
}
function toggleNode(id: string) {
  const next = new Set(expanded.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expanded.value = next;
  manualPositions.value = {};
}
async function expandAll() {
  expanded.value = expandableIds(tree.value);
  manualPositions.value = {};
  await nextTick();
  // 全展开后整图尺寸远超视口，直接适配会缩成不可读的缩略图；
  // 聚焦首个有数据的战略及其一级策略列，二级策略向右平移查看。
  const anchor =
    tree.value.find((theme) => (theme.children ?? []).some((l1) => l1.latest_tracking)) ??
    tree.value[0];
  const ids = ["company"];
  if (anchor) {
    ids.push(`strategy-${anchor.id}`);
    (anchor.children ?? []).forEach((l1) => ids.push(`level1-${l1.id}`));
  }
  await fitToNodes(
    ids.filter((id) => graph.value.nodeMap.has(id)),
    {
      minZoom: 0.45,
      maxZoom: 0.9,
      padding: 48,
    }
  );
}
async function collapseAll() {
  expanded.value = new Set();
  manualPositions.value = {};
  await nextTick();
  requestFit();
}
async function resetLayout() {
  manualPositions.value = {};
  await nextTick();
  requestFit();
}
function locateMatches() {
  const visible = [...matches.value.matched].filter((id) => graph.value.nodeMap.has(id));
  if (!visible.length) return;
  // 命中过多时按全局分布查看，保证「定位」覆盖所有命中节点。
  const many = visible.length > 10;
  void fitToNodes(visible, {
    minZoom: many ? 0.12 : 0.3,
    maxZoom: 0.9,
    padding: many ? 48 : 80,
    duration: 420,
  });
}

function onQuarterChange(value: string | number | boolean) {
  quarter.value = String(value) as QuarterKey;
  void reloadTree();
}
async function onDeptChange() {
  if (deptName.value) {
    await reloadTree(true, "fit");
    return;
  }
  await reloadTree(false, "entry", true);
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
    const res = await PerfStrategyAPI.getDashboard({ include_options: true });
    if (seq !== dashboardSeq) return;
    const snapshot = res.data.data;
    options.value = snapshot.options ?? undefined;
    period.value = snapshot.period ?? "";
    quarter.value = snapshot.quarter;
    if (snapshot.period) periodQuarterCache.set(snapshot.period, snapshot.quarter);
    await reloadTree(false, "entry");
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
    let nextQuarter = periodQuarterCache.get(value);
    if (!nextQuarter) {
      // 顺带补全年度/部门选项：首屏请求未返回就切换年度时也不会丢失筛选来源
      const res = await PerfStrategyAPI.getDashboard({ period: value, include_options: true });
      if (res.data.data.options) options.value = res.data.data.options;
      nextQuarter = res.data.data.quarter;
      periodQuarterCache.set(value, nextQuarter);
    }
    if (seq !== periodSeq) return;
    quarter.value = nextQuarter;
    await reloadTree(false, "entry");
  } catch (err) {
    if (seq === periodSeq) {
      error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
    }
  } finally {
    if (seq === periodSeq) loading.value = false;
  }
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
      dept_name: deptName.value || undefined,
    });
    if (seq !== treeSeq) return;
    const nodes = res.data.data ?? [];
    tree.value = nodes;
    const valid = expandableIds(nodes);
    let next = resetExpansion
      ? new Set<string>()
      : new Set([...expanded.value].filter((id) => valid.has(id)));
    if (expandBranches) next = expandableIds(nodes);
    if (!next.size && nodes.length) next = defaultExpandedIds(nodes);
    expanded.value = next;
    manualPositions.value = {};
    if (focus === "entry") await focusEntry();
    else if (focus === "fit") requestFit();
  } catch (err) {
    if (seq === treeSeq) {
      error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
    }
  } finally {
    if (seq === treeSeq) loading.value = false;
  }
}

async function ensureDeptOptions() {
  if (deptOptions.value.length) return;
  const res = await PerfStrategyAPI.getDeptOptions();
  deptOptions.value = res.data.data ?? [];
}

async function openEditNode() {
  const node = selectedNode.value;
  if (!node || node.level === "company" || !node.record) return;
  if (node.level === "level2") await ensureDeptOptions();
  editorRef.value?.open({ level: node.level, mode: "edit", record: node.record });
}

async function openCreateChild() {
  const node = selectedNode.value;
  if (!node || node.level === "company" || node.level === "level2" || !node.record) return;
  if (node.level === "level1") await ensureDeptOptions();
  editorRef.value?.open({
    level: node.level === "strategy" ? "level1" : "level2",
    mode: "create",
    parentId: node.record.id,
  });
}

async function handleNodeSaved() {
  drawerVisible.value = false;
  await reloadTree();
}

async function handleDeleteNode() {
  const node = selectedNode.value;
  if (!node || node.level === "company" || !node.record) return;
  try {
    await confirmAction(labels.value.deleteConfirm.replace("{name}", node.name));
    if (node.level === "strategy") await PerfStrategyAPI.deleteStrategy(node.record.id as number);
    else if (node.level === "level1") await PerfStrategyAPI.deleteL1(node.record.id as number);
    else await PerfStrategyAPI.deleteL2(node.record.id as number);
    ElMessage.success(labels.value.deleteSuccess);
    drawerVisible.value = false;
    await reloadTree();
  } catch {
    // 用户取消或接口失败（拦截器已提示）
  }
}

onMounted(() => {
  void loadDashboard();
});
</script>

<style scoped>
.map-toolbar-head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
}

.map-caliber {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 3px 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-radius: 999px;
}

.map-help {
  color: var(--el-text-color-placeholder);
  cursor: help;
}

.map-filter-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
  align-items: center;
  margin-top: 12px;
}

.map-filter {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.map-filter__label {
  white-space: nowrap;
}

.map-filter__select {
  width: 132px;
}

.map-filter__select.is-wide {
  width: 190px;
}

.map-search {
  width: 230px;
}

.map-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  align-items: center;
  margin-left: auto;
}

.map-zoom-label {
  min-width: 38px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.map-status-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 18px;
  align-items: center;
  padding-top: 10px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  border-top: 1px dashed var(--el-border-color-lighter);
}

.map-stats {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 14px;
}

.map-stat b {
  margin-right: 4px;
  font-size: 14px;
  color: var(--el-text-color-primary);
}

.map-stat.is-risk b {
  color: var(--el-color-danger);
}

.map-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 10px;
  align-items: center;
}

.map-legend__item {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  white-space: nowrap;
}

.map-legend__dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
}

.map-legend__line {
  display: inline-block;
  width: 22px;
  border-top: 1.5px solid var(--el-border-color-dark);
}

.map-legend__line.is-risk {
  border-top: 2px dashed var(--el-color-danger);
}

.map-canvas {
  position: relative;
  height: calc(100vh - 360px);
  min-height: 520px;
  overflow: hidden;
  background: var(--el-bg-color);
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

.map-flow :deep(.vue-flow__minimap) {
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.map-flow :deep(.vue-flow__minimap-node) {
  fill: var(--el-border-color-darker);
}

.map-flow :deep(.vue-flow__minimap-mask) {
  fill: color-mix(in srgb, var(--el-bg-color) 72%, transparent);
}

.map-flow :deep(.vue-flow__controls) {
  overflow: hidden;
  border-radius: 8px;
  box-shadow: var(--el-box-shadow-lighter);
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
  top: 12px;
  left: 50%;
  z-index: 5;
  width: min(560px, calc(100% - 24px));
  transform: translateX(-50%);
}
</style>
