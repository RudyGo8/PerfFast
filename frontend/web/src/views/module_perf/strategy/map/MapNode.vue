<template>
  <div
    class="map-node"
    :class="[`map-node--${node.level}`, { 'is-path': onPath, 'is-selected': selected }]"
    :data-map-node="node.id"
  >
    <Handle v-if="node.parent" type="target" :position="Position.Top" :connectable="false" />
    <Handle
      v-if="node.children.length"
      type="source"
      :position="Position.Bottom"
      :connectable="false"
    />

    <button
      v-if="node.level === 'company'"
      type="button"
      class="company-platform nodrag nopan"
      :aria-pressed="selected"
      @click.stop="emit('select')"
    >
      <span class="platform-halo" />
      <span class="platform-base" />
      <span class="platform-top" />
      <FaSvgIcon icon="ri:flag-2-fill" class="platform-flag" />
      <span class="platform-label">
        <strong>{{ label("company") }}</strong>
        <span v-if="period">{{ period }}</span>
      </span>
    </button>
    <template v-else>
      <button
        type="button"
        class="node-body nodrag nopan"
        :aria-pressed="selected"
        :title="node.name"
        @click.stop="emit('select')"
      >
        <span class="node-icon"><FaSvgIcon :icon="nodeIcon(node)" /></span>
        <span class="node-copy">
          <strong>{{ node.name }}</strong>
          <small v-if="node.owner">{{ node.owner }}</small>
          <small v-else-if="node.departments.length">{{ node.departments.join(" / ") }}</small>
        </span>
        <span class="node-metric">
          <strong v-if="progress.percent !== null" :title="metricTitle">
            <i v-if="progress.risk" class="node-risk" :class="`tone-${tone}`" />
            {{ progress.percent }}%
          </strong>
          <small v-else-if="missing" :title="label('missing')">{{ label("missing") }}</small>
          <small v-else :title="label('noTracking')">{{ label("noTracking") }}</small>
          <span
            v-if="progress.percent !== null"
            class="node-progress"
            :class="`tone-${tone}`"
            :title="metricTitle"
          >
            <span :style="{ width: `${Math.max(0, Math.min(100, progress.percent))}%` }" />
          </span>
          <span
            v-else-if="progress.risk"
            class="node-risk"
            :class="`tone-${tone}`"
            :title="t(`module_perf.strategy.risk.${progress.risk}`)"
          />
        </span>
      </button>
      <button
        v-if="node.children.length && canExpand"
        type="button"
        class="node-toggle nodrag nopan"
        :aria-label="mapLabel(expanded ? 'collapse' : 'expand')"
        :aria-expanded="expanded"
        @click.stop="emit('toggle')"
      >
        <FaSvgIcon :icon="expanded ? 'ri:subtract-line' : 'ri:add-line'" />
      </button>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { Handle, Position } from "@vue-flow/core";
import { nodeIcon, type MapNode, type NodeProgress } from "./map-model";
import { useMapCopy } from "./map-copy";

const props = defineProps<{
  node: MapNode;
  period?: string;
  progress: NodeProgress;
  missing: boolean;
  quarterly: boolean;
  onPath: boolean;
  selected: boolean;
  expanded: boolean;
  canExpand: boolean;
}>();
const emit = defineEmits<{ select: []; toggle: [] }>();
const { t, label, mapLabel } = useMapCopy();
const metricTitle = computed(() => {
  const basis = label(props.quarterly ? "inQuarter" : "overall");
  const { risk, grade } = props.progress;
  return [
    basis,
    grade && t(`module_perf.strategy.status.${grade}`),
    risk && t(`module_perf.strategy.risk.${risk}`),
  ]
    .filter(Boolean)
    .join(" · ");
});
const tone = computed(() => {
  const risk = props.progress.risk;
  if (risk === "severe") return "danger";
  if (risk === "warning" || risk === "risk" || risk === "attention") return "warning";
  return risk === "normal" || risk === "closed" ? "normal" : "neutral";
});
</script>

<style scoped>
.map-node {
  position: relative;
  width: 100%;
  height: 100%;
  color: var(--map-ink);
  background: var(--map-node);
  border: 1px solid var(--map-node-border);
  border-radius: 12px;
  box-shadow: var(--map-node-shadow);
}

.map-node.is-path:not(.map-node--company) {
  border-color: var(--map-path-border);
}

.map-node.is-selected:not(.map-node--company) {
  background: var(--map-active-node);
  border-color: var(--map-brand);
  box-shadow:
    0 0 0 2px var(--map-path-glow),
    var(--map-node-shadow);
}

.map-node :deep(.vue-flow__handle) {
  width: 2px;
  height: 2px;
  pointer-events: none;
  background: transparent;
  border: 0;
}

.map-node--company {
  background: transparent;
  border: 0;
  box-shadow: none;
}

.node-body {
  display: grid;
  grid-template-columns: 28px minmax(0, 1fr) max-content;
  gap: 2px 8px;
  align-content: center;
  align-items: center;
  width: 100%;
  height: 100%;
  padding: 4px 11px;
  text-align: start;
  cursor: pointer;
  border-radius: inherit;
}

/* Vue Flow disables pointer events on non-draggable, non-selectable nodes. */
.node-body,
.company-platform,
.node-toggle {
  pointer-events: auto;
}

.node-body:focus-visible,
.company-platform:focus-visible,
.node-toggle:focus-visible {
  outline: 2px solid var(--map-brand);
  outline-offset: 3px;
}

.node-icon {
  display: grid;
  grid-row: 1 / span 2;
  grid-column: 1;
  place-items: center;
  width: 28px;
  height: 28px;
  font-size: 18px;
  color: var(--map-icon);
  background: var(--map-icon-bg);
  border-radius: 8px;
}

.is-path .node-icon {
  color: var(--map-brand);
  background: var(--map-path-glow);
}

.node-copy {
  display: contents;
}

.node-copy strong {
  display: -webkit-box;
  grid-row: 1;
  grid-column: 2 / -1;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: var(--font-size-data);
  font-weight: 680;
  line-height: 1.08;
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
}

.node-copy small {
  grid-row: 2;
  grid-column: 2;
}

.node-copy small,
.node-metric small {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--map-muted);
  white-space: nowrap;
}

.node-metric {
  display: grid;
  grid-row: 2;
  grid-column: 3;
  gap: 1px;
  justify-items: end;
  max-width: 67px;
  line-height: 1.1;
}

.node-metric strong {
  display: inline-flex;
  gap: 3px;
  align-items: center;
  font-size: var(--font-size-data);
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}

.node-progress {
  display: block;
  width: 40px;
  height: 3px;
  overflow: hidden;
  background: var(--map-track);
  border-radius: 5px;
}

.node-progress > span {
  display: block;
  height: 100%;
  background: var(--map-tone);
  border-radius: inherit;
}

.node-risk {
  width: 6px;
  height: 6px;
  background: var(--map-tone);
  border-radius: 50%;
}

.tone-normal {
  --map-tone: var(--el-color-success);
}

.tone-warning {
  --map-tone: var(--map-icon);
}

.tone-danger {
  --map-tone: var(--el-color-danger);
}

.tone-neutral {
  --map-tone: var(--map-icon);
}

.node-toggle {
  position: absolute;
  top: 50%;
  right: -9px;
  z-index: 1;
  display: grid;
  place-items: center;
  width: 19px;
  height: 19px;
  font-size: 13px;
  color: var(--map-icon);
  cursor: pointer;
  background: var(--map-node);
  border: 1px solid var(--map-node-border);
  border-radius: 50%;
  transform: translateY(-50%);
}

.is-path .node-toggle {
  color: var(--map-brand);
  border-color: var(--map-brand);
}

.company-platform {
  position: relative;
  width: 100%;
  height: 100%;
  color: #fff;
  text-shadow: 0 1px 3px #8f3108a6;
  cursor: pointer;
  border-radius: 28%;
  isolation: isolate;
}

.platform-top,
.platform-base,
.platform-halo {
  position: absolute;
  inset-inline: 5px;
  top: 60px;
  height: 84px;
  border-radius: 50%;
}

.platform-halo {
  inset-inline: -12px;
  top: 97px;
  height: 60px;
  background: #ff9a3950;
  border: 1px solid #fff5d8;
  box-shadow:
    0 0 21px #ff8b3290,
    0 16px 21px #2259963b;
  transform: perspective(350px) rotateX(29deg);
}

.platform-base {
  top: 82px;
  background: linear-gradient(90deg, #db461a, #f46613 50%, #b9340d);
  border: 2px solid #ffbc65;
  box-shadow:
    0 6px 0 #f07d2b,
    0 12px 0 #ffe1a3,
    0 17px 24px #fa69276b;
  transform: perspective(350px) rotateX(22deg);
}

.platform-top {
  background:
    repeating-radial-gradient(ellipse at center, transparent 0 13px, #ffdb9a4f 14px 15px),
    linear-gradient(125deg, #ff9d35, #ee5516);
  border: 2px solid #ffca83;
  box-shadow: inset 0 0 10px #ffe4a492;
  transform: perspective(350px) rotateX(28deg);
}

.platform-flag {
  position: absolute;
  top: 5px;
  left: 50%;
  font-size: 79px;
  color: #ff721c;
  filter: drop-shadow(0 3px 4px #f3833790);
  transform: translateX(-51%) rotate(-7deg);
}

.platform-label {
  position: absolute;
  inset: auto 0 21px;
  display: grid;
  gap: 1px;
  font-size: var(--font-size-data);
}

.platform-label strong {
  font-size: var(--font-size-h3);
  font-weight: 750;
}
</style>
