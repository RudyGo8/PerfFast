<template>
  <aside class="map-details" :style="{ '--detail-width': `${width}px` }" :aria-label="node.name">
    <div
      class="detail-resize"
      role="separator"
      aria-orientation="vertical"
      tabindex="0"
      :aria-label="label('resize')"
      :aria-valuemin="400"
      :aria-valuemax="480"
      :aria-valuenow="width"
      @pointerdown="startResize"
      @pointermove="moveResize"
      @pointerup="stopResize"
      @lostpointercapture="stopResize"
      @keydown.left.prevent="setWidth(width + 8)"
      @keydown.right.prevent="setWidth(width - 8)"
    />
    <header class="detail-header">
      <span class="detail-icon"><FaSvgIcon :icon="nodeIcon(node)" /></span>
      <div class="min-w-0 flex-1">
        <span class="detail-level">{{ levelLabel(node.level) }}</span>
        <h2>{{ node.level === "company" ? label("company") : node.name }}</h2>
      </div>
      <button
        class="detail-close"
        type="button"
        :aria-label="label('close')"
        @click="emit('close')"
      >
        <FaSvgIcon icon="ri:close-line" />
      </button>
    </header>

    <div v-if="tabs.length > 1" class="detail-tabs">
      <ElTabs v-model="activeTab">
        <ElTabPane v-for="tab in tabs" :key="tab.key" :name="tab.key" :label="label(tab.key)" />
      </ElTabs>
    </div>

    <div class="detail-scroll">
      <template v-if="activeTab === 'basic'">
        <dl class="facts">
          <div v-for="fact in facts" :key="fact.name">
            <dt><FaSvgIcon :icon="fact.icon" />{{ fact.name }}</dt>
            <dd>{{ fact.value }}</dd>
          </div>
        </dl>
        <section v-if="node.level === 'strategy'" class="detail-section">
          <h3>{{ mapLabel("overview") }}</h3>
          <p>{{ node.record.overview || "—" }}</p>
        </section>
      </template>

      <section v-else-if="activeTab === 'annual' && hasTargets" class="detail-section">
        <h3>{{ label("annual") }}</h3>
        <p>{{ annualTarget || "—" }}</p>
      </section>

      <template v-else-if="activeTab === 'targets' && hasTargets">
        <section
          v-for="item in targets"
          :key="item.quarter"
          class="detail-section"
          :class="{ 'detail-section-current': item.quarter === quarter }"
        >
          <h3>{{ mapLabel("quarterTarget", { quarter: quarterLabel(item.quarter) }) }}</h3>
          <p>{{ item.target || "—" }}</p>
        </section>
      </template>

      <template v-else-if="activeTab === 'execution' && node.level === 'level1'">
        <section class="detail-section">
          <h3>{{ label("inQuarter") }} · {{ period }} {{ quarterLabel(quarter) }}</h3>
          <p v-if="!tracking?.recorded">{{ tracking ? label("missing") : label("unavailable") }}</p>
          <template v-else>
            <p>{{ trackingDescription(tracking) }}</p>
            <template v-for="item in currentTrackingFields" :key="item.name">
              <h4 v-if="item.value">{{ item.name }}</h4>
              <p v-if="item.value">{{ item.value }}</p>
            </template>
          </template>
        </section>
        <section class="detail-section">
          <h3>{{ mapLabel("latestTracking") }}</h3>
          <p>{{ latest ? trackingDescription(latest) : label("unavailable") }}</p>
        </section>
        <section v-for="item in progressNotes" :key="item.quarter" class="detail-section">
          <h3>{{ mapLabel("quarterProgress", { quarter: quarterLabel(item.quarter) }) }}</h3>
          <p>{{ item.note || "—" }}</p>
        </section>
      </template>
    </div>
    <footer v-if="$slots.actions" class="detail-actions"><slot name="actions" /></footer>
  </aside>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type {
  PerfStrategyTrackingItem,
  PerfTrackingBrief,
  PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import { nodeIcon, overallProgress, QUARTERS, type MapNode } from "./map-model";
import { useMapCopy } from "./map-copy";

const props = defineProps<{
  node: MapNode;
  period?: string;
  quarter: PerfTrackingQuarter;
  tracking?: PerfStrategyTrackingItem;
  width: number;
}>();
const emit = defineEmits<{ close: []; resize: [number] }>();
const { t, label, mapLabel, levelLabel, quarterLabel } = useMapCopy();

type DetailTab = "basic" | "annual" | "targets" | "execution";
const activeTab = ref<DetailTab>("basic");
watch(
  () => props.node.id,
  () => {
    activeTab.value = "basic";
  }
);
const hasTargets = computed(() => props.node.level === "level1" || props.node.level === "level2");
const tabs = computed(() => {
  const keys: DetailTab[] = ["basic"];
  if (hasTargets.value) keys.push("annual", "targets");
  if (props.node.level === "level1") keys.push("execution");
  return keys.map((key) => ({ key }));
});

const annualTarget = computed(() =>
  props.node.level === "level1" || props.node.level === "level2"
    ? props.node.record.annual_target
    : null
);
const targets = computed(() => {
  const record =
    props.node.level === "level1" || props.node.level === "level2" ? props.node.record : null;
  return QUARTERS.map((quarter) => ({ quarter, target: record?.[`${quarter}_target`] }));
});
const progressNotes = computed(() => {
  const record = props.node.level === "level1" ? props.node.record : null;
  return QUARTERS.map((quarter) => ({ quarter, note: record?.[`${quarter}_progress_desc`] }));
});
const latest = computed(() =>
  props.node.level === "level1" ? props.node.record.latest_tracking : null
);
const currentTrackingFields = computed(() => [
  {
    name: t("module_perf.strategy.tracking.quarterlyTarget"),
    value: props.tracking?.quarterly_target,
  },
  {
    name: t("module_perf.strategy.tracking.quarterlyActual"),
    value: props.tracking?.quarterly_actual,
  },
  {
    name: t("module_perf.strategy.tracking.riskDescription"),
    value: props.tracking?.risk_description,
  },
  { name: t("module_perf.strategy.tracking.milestone"), value: props.tracking?.milestone_note },
]);

function trackingDescription(item: PerfTrackingBrief | PerfStrategyTrackingItem) {
  return [
    item.period,
    quarterLabel(item.quarter),
    t(`module_perf.strategy.status.${item.progress_grade}`),
    `${item.progress_percent}%`,
    t(`module_perf.strategy.risk.${item.risk_status}`),
  ].join(" · ");
}

const facts = computed(() => {
  const node = props.node;
  const facts: { name: string; value: string; icon: string }[] = [];
  function add(name: string, value: string | number | undefined | null, icon: string) {
    facts.push({ name, value: value == null || value === "" ? "—" : String(value), icon });
  }
  if (node.level === "company") {
    add(levelLabel("company"), node.name, "ri:building-2-line");
    add(mapLabel("strategyCountLabel"), node.children.length, "ri:node-tree");
  }
  if (node.level === "strategy" || node.level === "level1") {
    add(
      node.level === "strategy" ? label("leader") : mapLabel("owner"),
      node.owner,
      "ri:user-line"
    );
    add(mapLabel("childrenCount"), node.children.length, "ri:node-tree");
    const overall = overallProgress(node);
    add(
      label("overall"),
      overall.percent === null ? null : `${overall.percent}%`,
      "ri:pie-chart-line"
    );
    add(
      label("overallRisk"),
      overall.risk ? t(`module_perf.strategy.risk.${overall.risk}`) : null,
      "ri:flag-line"
    );
  }
  if (node.level === "strategy" && node.record.theme && node.record.theme !== node.name) {
    add(levelLabel("strategy"), node.record.theme, "ri:compass-3-line");
  }
  if (node.level === "level1") {
    if (node.record.leader_name)
      add(label("supervisor"), node.record.leader_name, "ri:user-star-line");
    if (props.tracking?.dept_name)
      add(mapLabel("dept"), props.tracking.dept_name, "ri:building-line");
    add(
      mapLabel("latestTracking"),
      latest.value ? trackingDescription(latest.value) : null,
      "ri:time-line"
    );
  }
  if (node.level === "level2") {
    if (node.record.version != null) add(label("version"), node.record.version, "ri:history-line");
    add(mapLabel("dept"), node.departments.join(" / "), "ri:building-line");
    add(
      t("module_perf.strategy.dashboard.dimension"),
      node.record.measurement_dimension,
      "ri:ruler-line"
    );
  }
  if (props.period) add(label("year"), props.period, "ri:calendar-line");
  return facts;
});

let drag: { pointerId: number; x: number; width: number } | undefined;
function setWidth(value: number) {
  emit("resize", Math.max(400, Math.min(480, value)));
}
function startResize(event: PointerEvent) {
  if (event.button !== 0) return;
  drag = { pointerId: event.pointerId, x: event.clientX, width: props.width };
  (event.currentTarget as HTMLElement).setPointerCapture(event.pointerId);
}
function moveResize(event: PointerEvent) {
  if (drag?.pointerId === event.pointerId) setWidth(drag.width + drag.x - event.clientX);
}
function stopResize(event: PointerEvent) {
  if (drag?.pointerId === event.pointerId) drag = undefined;
}
</script>

<style scoped>
.map-details {
  position: relative;
  display: flex;
  flex: 0 0 var(--detail-width);
  flex-direction: column;
  width: var(--detail-width);
  min-width: 0;
  min-height: 0;
  color: var(--map-ink);
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 17px;
  box-shadow: var(--map-node-shadow);
}

.detail-resize {
  position: absolute;
  inset: 12px auto 12px -4px;
  z-index: 2;
  width: 8px;
  touch-action: none;
  cursor: col-resize;
  border-radius: 5px;
}

.detail-resize:hover,
.detail-resize:focus-visible {
  background: var(--map-path-glow);
}

.detail-header {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 16px 16px 10px;
}

.detail-header h2 {
  margin: 2px 0 0;
  font-size: var(--font-size-h2);
  font-weight: 720;
  overflow-wrap: anywhere;
}

.detail-level {
  font-size: var(--font-size-caption);
  color: var(--map-muted);
}

.detail-icon {
  display: grid;
  flex: 0 0 38px;
  place-items: center;
  height: 38px;
  font-size: 23px;
  color: var(--map-brand);
  background: var(--map-path-glow);
  border-radius: 11px;
}

.detail-close {
  display: grid;
  flex: 0 0 28px;
  place-items: center;
  height: 28px;
  color: var(--map-muted);
  cursor: pointer;
  border-radius: 8px;
}

.detail-close:hover {
  color: var(--map-icon);
  background: var(--map-icon-bg);
}

.detail-tabs {
  padding-inline: 16px;
}

.detail-tabs :deep(.el-tabs__header) {
  margin: 0;
}

.detail-tabs :deep(.el-tabs__item) {
  padding-inline: 12px;
}

.detail-tabs :deep(.el-tabs__content) {
  display: none;
}

.detail-scroll {
  flex: 1;
  min-height: 0;
  padding: 5px 16px 16px;
  overflow: auto;
  overscroll-behavior: contain;
}

.facts {
  margin: 0 0 12px;
}

.facts > div {
  display: grid;
  grid-template-columns: minmax(105px, 34%) 1fr;
  gap: 8px;
  padding: 9px 2px;
  border-bottom: 1px solid var(--map-node-border);
}

.facts dt {
  display: flex;
  gap: 6px;
  align-items: center;
  color: var(--map-muted);
}

.facts dt :deep(svg) {
  flex-shrink: 0;
  color: var(--map-icon);
}

.facts dd {
  margin: 0;
  overflow-wrap: anywhere;
}

.detail-section {
  padding: 12px;
  margin: 10px 0;
  background: var(--map-icon-bg);
  border: 1px solid var(--map-node-border);
  border-radius: 12px;
}

.detail-section-current {
  border-color: var(--map-brand);
}

.detail-section h3 {
  margin: 0 0 6px;
  font-size: var(--font-size-h3);
  font-weight: 700;
}

.detail-section h4 {
  margin: 10px 0 3px;
  font-weight: 650;
}

.detail-section p {
  margin: 0;
  line-height: 1.65;
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  padding: 10px 16px;
  border-top: 1px solid var(--map-node-border);
}

.detail-actions :deep(.el-button + .el-button) {
  margin-left: 0;
}
@media (width <= 900px) {
  .map-details {
    flex-basis: auto;
    width: 100%;
    max-height: 65vh;
  }

  .detail-resize {
    display: none;
  }

  .detail-scroll {
    max-height: 47vh;
  }
}
</style>
