<template>
  <div ref="pageRef" class="strategy-map fa-full-height">
    <header class="map-heading">
      <h1>{{ label("title") }}</h1>
      <p>{{ label("subtitle") }}</p>
    </header>

    <section class="map-filters" :aria-label="label('title')">
      <ElAutocomplete
        v-model="keyword"
        class="map-search"
        :aria-label="mapLabel('searchPlaceholder')"
        :placeholder="mapLabel('searchPlaceholder')"
        :fetch-suggestions="suggest"
        :trigger-on-focus="false"
        :teleported="false"
        :debounce="120"
        popper-class="strategy-map-search-options"
        clearable
        @select="selectResult"
        @keyup.enter="goToFirstResult"
      >
        <template #prefix><FaSvgIcon icon="ri:search-line" /></template>
        <template #default="{ item }">
          <div class="truncate">{{ item.value }}</div>
          <small>{{ item.meta }}</small>
        </template>
      </ElAutocomplete>

      <label class="map-filter">
        <span>{{ label("year") }}</span>
        <ElSelect
          :teleported="false"
          v-model="period"
          :aria-label="label('year')"
          :disabled="!periods.length"
        >
          <ElOption v-for="item in periods" :key="item" :label="item" :value="item" />
        </ElSelect>
      </label>
      <label class="map-filter">
        <span>{{ label("quarter") }}</span>
        <ElSelect
          :teleported="false"
          v-model="quarter"
          :aria-label="label('quarter')"
          :disabled="!period"
        >
          <ElOption
            v-for="item in quarterOptions"
            :key="item"
            :label="quarterLabel(item)"
            :value="item"
          />
        </ElSelect>
      </label>
      <label class="map-filter">
        <span>{{ mapLabel("riskFilter") }}</span>
        <ElSelect
          :teleported="false"
          v-model="risk"
          :aria-label="mapLabel('riskFilter')"
          clearable
          :placeholder="mapLabel('all')"
        >
          <ElOption
            v-for="item in RISKS"
            :key="item"
            :value="item"
            :label="t(`module_perf.strategy.risk.${item}`)"
          />
          <ElOption v-if="period" value="missing" :label="label('missing')" />
        </ElSelect>
      </label>
      <label class="map-filter map-filter--department">
        <span>{{ mapLabel("dept") }}</span>
        <ElSelect
          :teleported="false"
          v-model="department"
          :aria-label="mapLabel('dept')"
          clearable
          filterable
          :placeholder="mapLabel('all')"
        >
          <ElOption v-for="item in departments" :key="item" :label="item" :value="item" />
        </ElSelect>
      </label>
      <label class="map-filter">
        <span>{{ mapLabel("progressFilter") }}</span>
        <ElSelect
          :teleported="false"
          v-model="status"
          :aria-label="mapLabel('progressFilter')"
          clearable
          :placeholder="mapLabel('all')"
        >
          <ElOption
            v-for="item in GRADES"
            :key="item"
            :value="item"
            :label="t(`module_perf.strategy.status.${item}`)"
          />
          <ElOption v-if="period" value="missing" :label="label('missing')" />
        </ElSelect>
      </label>

      <div class="map-view-tools" role="group" :aria-label="label('viewport')">
        <button
          type="button"
          :aria-label="mapLabel('zoomOut')"
          :title="mapLabel('zoomOut')"
          @click="canvas?.zoom('out')"
        >
          <FaSvgIcon icon="ri:subtract-line" />
        </button>
        <button
          type="button"
          class="zoom-value"
          :aria-label="label('fit')"
          :title="label('fit')"
          @click="canvas?.fit()"
        >
          {{ Math.round(zoom * 100) }}%
        </button>
        <button
          type="button"
          :aria-label="mapLabel('zoomIn')"
          :title="mapLabel('zoomIn')"
          @click="canvas?.zoom('in')"
        >
          <FaSvgIcon icon="ri:add-line" />
        </button>
        <button
          type="button"
          :aria-label="mapLabel('refresh')"
          :title="mapLabel('refresh')"
          :disabled="loading"
          @click="loadData"
        >
          <FaSvgIcon icon="ri:refresh-line" />
        </button>
        <button
          type="button"
          :aria-label="label(fullscreen ? 'exitFullscreen' : 'fullscreen')"
          :title="label(fullscreen ? 'exitFullscreen' : 'fullscreen')"
          :aria-pressed="fullscreen"
          @click="toggleFullscreen"
        >
          <FaSvgIcon :icon="fullscreen ? 'ri:fullscreen-exit-line' : 'ri:fullscreen-line'" />
        </button>
      </div>
    </section>

    <ElAlert v-if="error" :title="error" type="error" show-icon :closable="false">
      <ElButton link @click="loadData">{{ t("module_perf.common.retry") }}</ElButton>
    </ElAlert>
    <ElAlert v-if="trackingError" :title="label('trackingError')" type="warning" :closable="false">
      <ElButton link @click="loadQuarter">{{ t("module_perf.common.retry") }}</ElButton>
    </ElAlert>

    <div v-loading="loading && !tree.length" class="map-body">
      <MapCanvas
        v-if="tree.length"
        ref="canvas"
        :nodes="visible"
        :period="period"
        :anchor="layoutAnchor"
        :selected="selectedId"
        :path="selectedPath"
        :opened="opened"
        :scope="filterScope"
        :metrics="metrics"
        :counts="layerCounts"
        :no-results="Boolean(filterScope && filterScope.size === 0 && !trackingLoading)"
        @select="selectNode"
        @toggle="toggleNode"
        @expand-all="expandAll"
        @collapse-all="collapseAll"
        @zoom="zoom = $event"
      />
      <ElEmpty v-else-if="!loading && !error" class="map-empty" :description="mapLabel('empty')" />

      <MapDetails
        v-if="detailsOpen && selectedNode"
        :node="selectedNode"
        :period="period"
        :quarter="quarter"
        :tracking="trackingFor(selectedNode)"
        :width="detailWidth"
        @resize="detailWidth = $event"
        @close="detailsOpen = false"
      >
        <template v-if="canEdit" #actions>
          <ElButton
            v-if="selectedNode.level !== 'company'"
            type="primary"
            :icon="Edit"
            @click="openEditor('edit')"
          >
            {{ t("common.edit") }}
          </ElButton>
          <ElButton
            v-if="selectedNode.level !== 'level2'"
            :icon="Plus"
            @click="openEditor('create')"
          >
            {{ labels.createChild }}
          </ElButton>
          <ElButton
            v-if="selectedNode.level !== 'company'"
            type="danger"
            plain
            :icon="Delete"
            @click="deleteNode"
          >
            {{ t("common.delete") }}
          </ElButton>
        </template>
      </MapDetails>
    </div>

    <PerfStrategyNodeEditor ref="editor" :dept-options="deptOptions" @saved="loadData" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { Delete, Edit, Plus } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useAuth } from "@/hooks/core/useAuth";
import { confirmAction } from "@/hooks/core/useConfirm";
import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyNode,
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import PerfStrategyNodeEditor from "../components/strategy-node-editor.vue";
import { useStrategyFieldLabels } from "../components/strategy-labels";
import MapCanvas from "./MapCanvas.vue";
import MapDetails from "./MapDetails.vue";
import { useMapCopy } from "./map-copy";
import {
  buildMap,
  COMPANY_ID,
  GRADES,
  indexMap,
  nodePath,
  overallProgress,
  quarterProgress,
  QUARTERS,
  RISKS,
  visibleMap,
  type MapNode,
} from "./map-model";

defineOptions({ name: "ModulePerfStrategyMap", inheritAttrs: false });

type SearchResult = { id: string; value: string; meta: string };
const { t, label, mapLabel, levelLabel, quarterLabel } = useMapCopy();
const labels = useStrategyFieldLabels();
const { hasAuth } = useAuth();
const canEdit = computed(() => hasAuth("module_perf:strategy:edit"));
const quarterOptions = [...QUARTERS, "year"] as const;

const tree = shallowRef<PerfStrategyNode[]>([]);
const periods = ref<string[]>([]);
const period = ref<string>();
const quarter = ref<PerfTrackingQuarter>(QUARTERS[Math.floor(new Date().getMonth() / 3)] ?? "q1");
const tracking = shallowRef(new Map<number, PerfStrategyTrackingItem>());
const trackingCache = new Map<string, Promise<Map<number, PerfStrategyTrackingItem>>>();
const trackingLoading = ref(false);
const trackingError = ref(false);
const loading = ref(false);
const error = ref("");
const keyword = ref("");
const risk = ref<PerfStrategyRiskStatus | "missing">();
const status = ref<PerfStrategyProgressGrade | "missing">();
const department = ref<string>();
const expanded = shallowRef(new Set<string>());
const layoutAnchor = ref<string>(COMPANY_ID);
const selectedId = ref<string>();
const detailsOpen = ref(false);
const detailWidth = ref(422);
const zoom = ref(1);
const fullscreen = ref(false);
const pageRef = ref<HTMLElement>();
const canvas = ref<InstanceType<typeof MapCanvas>>();
const editor = ref<InstanceType<typeof PerfStrategyNodeEditor>>();
const deptOptions = ref<PerfStrategyDeptOption[]>([]);
let deptOptionsReady = false;
let dataRevision = 0;
let trackingRevision = 0;
let leaving = false;

const root = computed(() => buildMap(tree.value, label("companyName")));
const nodes = computed(() => indexMap(root.value));
const selectedNode = computed(() =>
  selectedId.value ? nodes.value.get(selectedId.value) : undefined
);
const selectedPath = computed(() => nodePath(selectedId.value, nodes.value));
const layerCounts = computed(() => {
  const counts = { strategy: 0, level1: 0, level2: 0 };
  for (const node of nodes.value.values()) {
    if (node.level !== "company") counts[node.level]++;
  }
  return counts;
});

function trackingFor(node: MapNode) {
  return node.level === "level1" && node.record.id != null
    ? tracking.value.get(node.record.id)
    : undefined;
}

const departments = computed(() => {
  const names = new Set([...nodes.value.values()].flatMap((node) => node.departments));
  for (const record of tracking.value.values()) if (record.dept_name) names.add(record.dept_name);
  if (department.value) names.add(department.value);
  return [...names].sort((a, b) => a.localeCompare(b));
});

const metrics = computed(
  () =>
    new Map(
      [...nodes.value.values()].map((node) => {
        const row = trackingFor(node);
        return [
          node.id,
          {
            progress:
              period.value && node.level === "level1"
                ? quarterProgress(row)
                : overallProgress(node),
            missing: row?.recorded === false,
          },
        ];
      })
    )
);

const filterScope = computed<Set<string> | undefined>((previous) => {
  if (trackingLoading.value && (risk.value || status.value)) return previous;
  if (!risk.value && !status.value && !department.value) return undefined;
  const scope = new Set<string>();
  for (const node of nodes.value.values()) {
    if (node.level === "company") continue;
    const initiative = node.level === "level2" && node.parent ? nodes.value.get(node.parent) : node;
    const row = initiative ? trackingFor(initiative) : undefined;
    const metric = initiative ? metrics.value.get(initiative.id) : undefined;
    // The chosen quarter has a record only for initiatives. Parent paths are retained for context.
    if (period.value && node.level === "strategy" && (risk.value || status.value)) continue;
    if (
      risk.value &&
      (risk.value === "missing" ? !metric?.missing : metric?.progress.risk !== risk.value)
    )
      continue;
    if (
      status.value &&
      (status.value === "missing" ? !metric?.missing : metric?.progress.grade !== status.value)
    )
      continue;
    if (
      department.value &&
      !node.departments.includes(department.value) &&
      !(node.level === "level1" && row?.dept_name === department.value)
    )
      continue;
    nodePath(node.id, nodes.value).forEach((id) => scope.add(id));
  }
  return scope;
});

const filterCollapsed = shallowRef(new Set<string>());
const opened = computed(() => {
  if (!filterScope.value) return expanded.value;
  return new Set([...filterScope.value].filter((id) => !filterCollapsed.value.has(id)));
});
const visible = computed(() => visibleMap(root.value, opened.value, filterScope.value));
watch([risk, status, department, period, quarter], () => {
  layoutAnchor.value = selectedId.value || COMPANY_ID;
  filterCollapsed.value = new Set();
});
watch(visible, (visibleNodes) => {
  if (selectedId.value && !visibleNodes.some((node) => node.id === selectedId.value)) {
    selectedId.value = undefined;
    detailsOpen.value = false;
  }
});

function selectNode(id: string) {
  selectedId.value = id;
  detailsOpen.value = true;
}

function toggleNode(id: string) {
  layoutAnchor.value = id;
  const target = filterScope.value ? filterCollapsed : expanded;
  const next = new Set(target.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  target.value = next;
}

function expandAll() {
  layoutAnchor.value = selectedId.value ?? COMPANY_ID;
  expanded.value = new Set(
    [...nodes.value.values()].filter((node) => node.children.length).map((node) => node.id)
  );
  filterCollapsed.value = new Set();
}

function collapseAll() {
  layoutAnchor.value = COMPANY_ID;
  expanded.value = new Set();
  filterCollapsed.value = new Set(root.value.children.map((node) => node.id));
}

function matchingSearch(value: string): SearchResult[] {
  const terms = value.trim().toLocaleLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  return [...nodes.value.values()].flatMap((node) => {
    const location = [...node.departments, trackingFor(node)?.dept_name]
      .filter(Boolean)
      .join(" / ");
    const parent =
      node.parent === COMPANY_ID || !node.parent ? undefined : nodes.value.get(node.parent)?.name;
    const text = [node.name, node.owner, location, parent]
      .filter(Boolean)
      .join(" ")
      .toLocaleLowerCase();
    if (!terms.every((term) => text.includes(term))) return [];
    return [
      {
        id: node.id,
        value: node.name,
        meta: [levelLabel(node.level), node.owner, location].filter(Boolean).join(" · "),
      },
    ];
  });
}

function suggest(value: string, done: (results: SearchResult[]) => void) {
  done(matchingSearch(value));
}

async function selectResult(item: Record<string, unknown> | SearchResult) {
  if (typeof item.id !== "string" || !nodes.value.has(item.id)) return;
  if (filterScope.value && item.id !== COMPANY_ID && !filterScope.value.has(item.id)) {
    risk.value = undefined;
    status.value = undefined;
    department.value = undefined;
  }
  const path = nodePath(item.id, nodes.value);
  const next = new Set(expanded.value);
  const collapsed = new Set(filterCollapsed.value);
  path.delete(item.id);
  for (const ancestor of path) {
    next.add(ancestor);
    collapsed.delete(ancestor);
  }
  layoutAnchor.value =
    [...path].find((id) => visible.value.some((node) => node.id === id)) ?? COMPANY_ID;
  expanded.value = next;
  filterCollapsed.value = collapsed;
  selectNode(item.id);
  await nextTick();
  await canvas.value?.focus(item.id);
}

function goToFirstResult() {
  const item = matchingSearch(keyword.value)[0];
  if (item && item.id !== selectedId.value) void selectResult(item);
}

async function requestQuarter(value: string, selectedQuarter: PerfTrackingQuarter) {
  const records = new Map<number, PerfStrategyTrackingItem>();
  let page = 1;
  let hasNext: boolean;
  do {
    const response = await PerfStrategyAPI.listTracking({
      period: value,
      quarter: selectedQuarter,
      page_no: page,
      page_size: 100,
    });
    const data = response.data.data;
    for (const row of data.items) records.set(row.strategy_l1_id, row);
    hasNext = data.has_next;
    page++;
  } while (hasNext && !leaving);
  return records;
}

async function loadQuarter() {
  const id = ++trackingRevision;
  trackingError.value = false;
  trackingLoading.value = Boolean(period.value);
  tracking.value = new Map();
  if (!period.value) return;

  const key = JSON.stringify([period.value, quarter.value]);
  let pending = trackingCache.get(key);
  if (!pending) {
    pending = requestQuarter(period.value, quarter.value);
    trackingCache.set(key, pending);
  }
  try {
    const records = await pending;
    if (id === trackingRevision && !leaving) tracking.value = records;
  } catch {
    if (trackingCache.get(key) === pending) trackingCache.delete(key);
    if (id === trackingRevision && !leaving) trackingError.value = true;
  } finally {
    if (id === trackingRevision && !leaving) trackingLoading.value = false;
  }
}

async function loadData() {
  const id = ++dataRevision;
  loading.value = true;
  error.value = "";
  const previousPeriod = period.value;
  const [hierarchy, years] = await Promise.allSettled([
    PerfStrategyAPI.getTree({ level: "full" }),
    PerfStrategyAPI.getTrackingPeriods(),
  ]);
  if (id !== dataRevision || leaving) return;
  trackingCache.clear();
  if (hierarchy.status === "fulfilled") tree.value = hierarchy.value.data.data ?? [];
  else error.value = t("module_perf.common.errorDesc");
  if (years.status === "fulfilled") {
    periods.value = years.value.data.data ?? [];
    if (!period.value || !periods.value.includes(period.value)) period.value = periods.value[0];
  } else {
    trackingError.value = true;
  }
  if (period.value === previousPeriod && period.value) void loadQuarter();
  loading.value = false;
}

async function ensureDeptOptions() {
  if (deptOptionsReady) return;
  const response = await PerfStrategyAPI.getDeptOptions();
  deptOptions.value = response.data.data;
  deptOptionsReady = true;
}

async function openEditor(mode: "edit" | "create") {
  const node = selectedNode.value;
  if (!node || !canEdit.value) return;
  try {
    if (fullscreen.value) await document.exitFullscreen();
    if (mode === "edit" && node.level !== "company") {
      if (node.level === "level2") await ensureDeptOptions();
      editor.value?.open({ level: node.level, mode, record: node.record });
    } else if (mode === "create" && node.level !== "level2") {
      if (node.level === "level1") await ensureDeptOptions();
      const level =
        node.level === "company" ? "strategy" : node.level === "strategy" ? "level1" : "level2";
      editor.value?.open({ level, mode, parentId: node.record?.id });
    }
  } catch {
    // The request interceptor reports department lookup errors.
  }
}

async function deleteNode() {
  const node = selectedNode.value;
  if (!node || node.level === "company" || node.record.id == null || !canEdit.value) return;
  try {
    if (fullscreen.value) await document.exitFullscreen();
    await confirmAction(labels.value.deleteConfirm.replace("{name}", node.name));
    if (node.level === "strategy") await PerfStrategyAPI.deleteStrategy(node.record.id);
    else if (node.level === "level1") await PerfStrategyAPI.deleteL1(node.record.id);
    else await PerfStrategyAPI.deleteL2(node.record.id);
    ElMessage.success(labels.value.deleteSuccess);
    detailsOpen.value = false;
    await loadData();
  } catch {
    // Cancellation and API failures are handled by the shared dialog and interceptor.
  }
}

function syncFullscreen() {
  fullscreen.value = document.fullscreenElement === pageRef.value;
}

async function toggleFullscreen() {
  try {
    if (fullscreen.value) await document.exitFullscreen();
    else if (pageRef.value?.requestFullscreen) await pageRef.value.requestFullscreen();
    else ElMessage.warning(label("fullscreenUnavailable"));
  } catch {
    ElMessage.warning(label("fullscreenUnavailable"));
  }
}

watch([period, quarter], () => {
  void loadQuarter();
});
onMounted(() => {
  document.addEventListener("fullscreenchange", syncFullscreen);
  void loadData();
});
onBeforeUnmount(() => {
  leaving = true;
  trackingCache.clear();
  document.removeEventListener("fullscreenchange", syncFullscreen);
});
</script>

<style scoped>
.strategy-map {
  --map-brand: #de491d;
  --map-performance: #0f3e4d;
  --map-edge: #75899f;
  --map-ink: #172a45;
  --map-muted: #526785;
  --map-icon: #116bb2;
  --map-icon-bg: #edf5fd;
  --map-node: #fff;
  --map-active-node: #fffaf6;
  --map-node-border: #9fb2c646;
  --map-node-shadow: 0 3px 12px #16344b15, 0 1px 2px #16344b0c;
  --map-path-border: #d8825c85;
  --map-path-glow: #de491d25;
  --map-track: #dce8f4;
  --map-surface: #fafdfff5;
  --map-caption: var(--map-performance);
  --map-background-base: #e8f1fb;
  --map-night-opacity: 0;
  --map-minimap-mask: #1d405740;

  gap: 12px;
  min-height: 0;
  color: var(--map-ink);
}

:global(html.dark .strategy-map) {
  --map-edge: #6283a7;
  --map-ink: #e8eff8;
  --map-muted: #a4bad2;
  --map-icon: #86c7ff;
  --map-icon-bg: #233b57;
  --map-node: #142840eb;
  --map-active-node: #2b2c39f5;
  --map-node-border: #6586a647;
  --map-node-shadow: 0 3px 12px #020e1d5c, 0 1px 2px #020e1d47;
  --map-path-border: #ec8c6480;
  --map-path-glow: #f37b3b30;
  --map-track: #374c65;
  --map-surface: #172638f5;
  --map-caption: #34516e;
  --map-background-base: #08172e;
  --map-night-opacity: 1;
  --map-minimap-mask: #0a162ca0;
}

.strategy-map:fullscreen {
  box-sizing: border-box;
  width: 100%;
  height: 100dvh;
  padding: 18px;
  background: var(--el-bg-color-page);
}

.map-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: baseline;
}

.map-heading h1 {
  display: flex;
  gap: 10px;
  align-items: center;
  margin: 0;
  font-size: var(--font-size-h1);
  font-weight: 760;
  color: var(--map-ink);
}

.map-heading h1::before {
  width: 7px;
  height: 24px;
  content: "";
  background: linear-gradient(#ffab35, var(--map-brand));
  border-radius: 6px;
}

.map-heading p {
  margin: 0;
  font-size: var(--font-size-data);
  color: var(--map-muted);
}

.map-filters {
  display: flex;
  flex-wrap: wrap;
  gap: 7px 10px;
  align-items: center;
}

.map-search {
  flex: 1 1 220px;
  width: 220px;
  min-width: 170px;
  max-width: 300px;
}

.map-filter {
  display: flex;
  gap: 5px;
  align-items: center;
  font-size: var(--font-size-caption);
  color: var(--map-muted);
  white-space: nowrap;
}

.map-filter :deep(.el-select) {
  width: 98px;
}

.map-filter--department :deep(.el-select) {
  width: 128px;
}

.map-filters :deep(.el-input__wrapper),
.map-filters :deep(.el-select__wrapper) {
  border-radius: 10px;
}

.map-view-tools {
  display: flex;
  margin-inline-start: auto;
  color: var(--map-ink);
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 11px;
}

.map-view-tools button {
  display: grid;
  place-items: center;
  min-width: 33px;
  height: 30px;
  cursor: pointer;
}

.map-view-tools button + button {
  border-inline-start: 1px solid var(--map-node-border);
}

.map-view-tools button:hover {
  color: var(--map-icon);
  background: var(--map-icon-bg);
}

.map-view-tools button:focus-visible {
  outline: 2px solid var(--map-brand);
  outline-offset: -2px;
}

.map-view-tools button:disabled {
  cursor: default;
  opacity: 0.53;
}

.map-view-tools button.zoom-value {
  min-width: 46px;
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
}

.map-body {
  display: flex;
  flex: 1 1 0;
  gap: 12px;
  min-height: 470px;
}

.map-empty {
  flex: 1;
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 17px;
}
@media (width <= 900px) {
  .map-body {
    flex-direction: column;
  }

  .map-body :deep(.map-canvas) {
    flex: 1 0 510px;
  }

  .strategy-map:fullscreen {
    overflow: auto;
  }
}
</style>
