<template>
  <div class="map-canvas" :aria-label="label('viewport')">
    <div class="map-background" aria-hidden="true" />
    <VueFlow
      :id="flowId"
      class="map-flow"
      :nodes="flowNodes"
      :edges="flowEdges"
      :min-zoom="0.55"
      :max-zoom="1.8"
      :nodes-draggable="false"
      :nodes-connectable="false"
      :elements-selectable="false"
      :zoom-on-double-click="false"
      :delete-key-code="null"
      :only-render-visible-elements="true"
      @nodes-initialized="initializeViewport"
    >
      <template #node-strategy="{ data }">
        <MapNodeCard
          :node="data.node"
          :period="period"
          :progress="data.progress"
          :missing="data.missing"
          :quarterly="Boolean(period) && data.node.level === 'level1'"
          :on-path="data.onPath"
          :selected="selected === data.node.id"
          :expanded="opened.has(data.node.id)"
          :can-expand="data.canExpand"
          @select="emit('select', data.node.id)"
          @toggle="emit('toggle', data.node.id)"
        />
      </template>
      <template #edge-route="edge">
        <MapRoute
          :source-x="edge.data.sourceX"
          :source-y="edge.data.sourceY"
          :target-x="edge.data.targetX"
          :target-y="edge.data.targetY"
          :active="edge.data?.active"
        />
      </template>
      <MiniMap
        v-if="minimap"
        class="map-minimap nodrag nopan"
        position="bottom-right"
        :width="168"
        :height="106"
        :node-color="miniColor"
        :node-stroke-width="2"
        mask-color="var(--map-minimap-mask)"
        pannable
        zoomable
      />
    </VueFlow>
    <div class="orbit-counts" aria-hidden="true">
      <span>{{ label("theme") }} {{ counts.strategy }}</span>
      <span>{{ levelLabel("level1") }} {{ counts.level1 }}</span>
      <span>{{ levelLabel("level2") }} {{ counts.level2 }}</span>
    </div>
    <div v-if="noResults" class="map-no-results" role="status">{{ label("noResults") }}</div>
    <MapToolbar :has-selection="Boolean(selected)" :minimap="minimap" @action="handleAction" />
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, ref, shallowRef, useId, watch } from "vue";
import {
  Position,
  VueFlow,
  useVueFlow,
  type Edge,
  type GraphNode,
  type Node,
  type XYPosition,
} from "@vue-flow/core";
import { MiniMap } from "@vue-flow/minimap";
import "@vue-flow/core/dist/style.css";
import "@vue-flow/minimap/dist/style.css";
import MapNodeCard from "./MapNode.vue";
import MapRoute from "./MapRoute.vue";
import MapToolbar, { type MapAction } from "./MapToolbar.vue";
import { layoutMap, NODE_SIZE, radialRoute, type MapNode, type NodeProgress } from "./map-model";
import { useMapCopy } from "./map-copy";

const props = defineProps<{
  nodes: MapNode[];
  anchor?: string;
  period?: string;
  selected?: string;
  path: ReadonlySet<string>;
  opened: ReadonlySet<string>;
  scope?: ReadonlySet<string>;
  metrics: ReadonlyMap<string, { progress: NodeProgress; missing: boolean }>;
  counts: Record<"strategy" | "level1" | "level2", number>;
  noResults: boolean;
}>();
const emit = defineEmits<{
  select: [string];
  toggle: [string];
  expandAll: [];
  collapseAll: [];
  zoom: [number];
}>();

const { label, levelLabel } = useMapCopy();
const flowId = `perf-strategy-map-${useId()}`;
const { dimensions, setViewport, findNode, setCenter, zoomIn, zoomOut, viewport } =
  useVueFlow(flowId);
const minimap = ref(false);
const positions = shallowRef(new Map<string, XYPosition>());
let initialized = false;

watch(
  () => props.nodes.map((node) => node.id).join("|"),
  () => {
    positions.value = layoutMap(props.nodes, positions.value, props.anchor);
  },
  { immediate: true }
);
watch(
  () => viewport.value.zoom,
  (zoom) => emit("zoom", zoom),
  { immediate: true }
);

const flowNodes = computed<Node[]>(() => {
  const cards: Node[] = props.nodes.flatMap((node) => {
    const position = positions.value.get(node.id);
    if (!position) return [];
    return [
      {
        id: node.id,
        type: "strategy",
        position,
        sourcePosition: Position.Bottom,
        targetPosition: Position.Top,
        width: NODE_SIZE[node.level].width,
        height: NODE_SIZE[node.level].height,
        zIndex: props.path.has(node.id) ? 2 : 1,
        draggable: false,
        selectable: false,
        focusable: false,
        data: {
          node,
          ...props.metrics.get(node.id),
          onPath: props.path.has(node.id),
          canExpand: !props.scope || node.children.some((child) => props.scope?.has(child.id)),
        },
      },
    ];
  });
  return cards;
});

const flowEdges = computed<Edge[]>(() => {
  const byId = new Map(props.nodes.map((node) => [node.id, node]));
  return props.nodes.flatMap((node) => {
    const parent = node.parent && byId.get(node.parent);
    if (!parent) return [];
    const source = positions.value.get(parent.id);
    const target = positions.value.get(node.id);
    if (!source || !target) return [];
    const active = props.path.has(node.id) && props.path.has(parent.id);
    return [
      {
        id: `route:${parent.id}:${node.id}`,
        source: parent.id,
        target: node.id,
        type: "route",
        selectable: false,
        focusable: false,
        data: { active, ...radialRoute(source, parent.level, target, node.level) },
        zIndex: active ? 1 : 0,
      },
    ];
  });
});

function miniColor(node: GraphNode) {
  return node.data.onPath ? "#DE491D" : "var(--map-edge)";
}
const duration = () => (window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 210);
function fit(animate = true) {
  const { width, height } = dimensions.value;
  const nodes = props.nodes
    .filter((node) => node.level === "company" || node.level === "strategy")
    .flatMap((node) => {
      const position = positions.value.get(node.id);
      return position ? [{ ...position, ...NODE_SIZE[node.level] }] : [];
    });
  if (!width || !height || !nodes.length) return Promise.resolve(false);
  const left = Math.min(...nodes.map((node) => node.x));
  const top = Math.min(...nodes.map((node) => node.y));
  const right = Math.max(...nodes.map((node) => node.x + node.width));
  const bottom = Math.max(...nodes.map((node) => node.y + node.height));
  const contentWidth = right - left;
  const zoom = Math.max(
    0.72,
    Math.min(1.05, (width - 48) / contentWidth, (height - 82) / (bottom - top))
  );

  // Center the theme ring at a readable scale regardless of expanded outer detail.
  return setViewport(
    {
      x: (width - contentWidth * zoom) / 2 - left * zoom,
      y: (height - 46 - (bottom - top) * zoom) / 2 - top * zoom,
      zoom,
    },
    { duration: animate ? duration() : 0 }
  );
}
async function initializeViewport() {
  if (initialized) return;
  await nextTick();
  if (initialized || !dimensions.value.width || !dimensions.value.height) return;
  initialized = true;
  await fit(false);
}
async function focus(id = props.selected) {
  if (!id) return;
  await nextTick();
  const position = positions.value.get(id);
  const card = props.nodes.find((node) => node.id === id);
  if (!card || !position) return;
  const size = NODE_SIZE[card.level];
  const measured = findNode(id);
  await setCenter(
    position.x + (measured?.dimensions.width || size.width) / 2,
    position.y + (measured?.dimensions.height || size.height) / 2,
    { zoom: Math.min(1.35, Math.max(0.85, viewport.value.zoom)), duration: duration() }
  );
}
function zoom(direction: "in" | "out") {
  return direction === "in" ? zoomIn({ duration: duration() }) : zoomOut({ duration: duration() });
}
async function handleAction(action: MapAction) {
  if (action === "fit") await fit();
  if (action === "focus") await focus();
  if (action === "expandAll") emit("expandAll");
  if (action === "collapseAll") emit("collapseAll");
  if (action === "minimap") minimap.value = !minimap.value;
  if (action === "layout") {
    positions.value = layoutMap(props.nodes);
    await nextTick();
    await fit();
  }
}
defineExpose({ fit, focus, zoom });
</script>

<style scoped>
.map-canvas {
  position: relative;
  flex: 1 1 0;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--map-background-base);
  border: 1px solid var(--map-node-border);
  border-radius: 16px;
  isolation: isolate;
}

.map-background {
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
}

.map-background::before,
.map-background::after {
  position: absolute;
  inset: 0;
  content: "";
  background-repeat: no-repeat;
  background-position: center;
  background-size: cover;
}

.map-background::before {
  background-color: #e8f1fb;
  background-image: url("./assets/strategy-light.webp");
}

.map-background::after {
  background-color: #08172e;
  background-image: url("./assets/strategy-dark.webp");
  opacity: var(--map-night-opacity);
  transition: opacity 300ms ease;
}

@media (prefers-reduced-motion: reduce) {
  .map-background::after {
    transition: none;
  }
}

.map-flow {
  position: absolute;
  inset: 0;
}

.map-flow :deep(.vue-flow__pane) {
  cursor: grab;
}

.map-flow :deep(.vue-flow__pane.dragging) {
  cursor: grabbing;
}

.map-flow :deep(.vue-flow__minimap) {
  margin-bottom: 62px;
  overflow: hidden;
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 11px;
  box-shadow: var(--map-node-shadow);
}

.orbit-counts {
  position: absolute;
  inset: 12px auto auto 12px;
  display: flex;
  flex-wrap: wrap;
  gap: 0;
  padding: 3px 4px;
  pointer-events: none;
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 9px;
}

.orbit-counts span {
  padding: 2px 9px;
  font-size: var(--font-size-caption);
  color: var(--map-muted);
}

.orbit-counts span + span {
  border-inline-start: 1px solid var(--map-node-border);
}

.map-no-results {
  position: absolute;
  inset: 36% 12px auto;
  width: fit-content;
  padding: 10px 16px;
  margin-inline: auto;
  color: var(--map-muted);
  background: var(--map-surface);
  border: 1px solid var(--map-node-border);
  border-radius: 12px;
}
</style>
