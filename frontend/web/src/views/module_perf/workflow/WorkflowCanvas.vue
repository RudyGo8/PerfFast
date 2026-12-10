<template>
  <VueFlow
    class="workflow-canvas"
    :nodes="nodes"
    :edges="edges"
    :min-zoom="0.15"
    :max-zoom="1.8"
    :nodes-draggable="!readonly"
    :nodes-connectable="!readonly"
    :edges-updatable="false"
    :delete-key-code="null"
    fit-view-on-init
    @node-click="emit('select', { kind: 'node', key: $event.node.id })"
    @edge-click="emit('select', { kind: 'edge', key: $event.edge.id })"
    @pane-click="emit('select', undefined)"
    @node-drag-stop="dragStopped"
    @connect="connect"
    @dragover.prevent
    @drop.prevent="drop"
  >
    <template #node-workflow="{ data }">
      <div class="workflow-node" :class="{ active: data.active, invalid: data.invalid }">
        <Handle
          v-if="data.type !== 'START'"
          id="target"
          type="target"
          :position="Position.Left"
          :is-valid-connection="canConnect"
        />
        <span class="node-caption">{{ msg("node." + data.type) }}</span>
        <strong :title="data.name">{{ data.name }}</strong>
        <Handle
          v-if="data.type !== 'END'"
          id="source"
          type="source"
          :position="Position.Right"
          :is-valid-connection="canConnect"
        />
      </div>
    </template>
    <FaFlowCanvasTools pattern-color="var(--el-border-color)" :show-interactive="false" />
    <div v-if="!nodes.length" class="canvas-empty">{{ msg("emptyCanvas") }}</div>
  </VueFlow>
</template>

<script setup lang="ts">
import {
  Handle,
  MarkerType,
  Position,
  VueFlow,
  useVueFlow,
  type Connection,
  type Edge,
  type Node,
  type NodeDragEvent,
  type XYPosition,
} from "@vue-flow/core";
import type { PerfWorkflowValidationIssue, WorkflowNodeType } from "@/api/module_perf/workflow";
import FaFlowCanvasTools from "@/components/workflow/FaFlowCanvasTools.vue";
import { nodeSize, nodeTypes, type Selection, type WorkflowGraph } from "./model";

const props = defineProps<{
  graph: WorkflowGraph;
  readonly: boolean;
  selection?: Selection;
  issues: PerfWorkflowValidationIssue[];
}>();
const emit = defineEmits<{
  select: [selection?: Selection];
  add: [type: WorkflowNodeType, position: XYPosition];
  connect: [connection: Connection];
  move: [positions: Record<string, XYPosition>];
}>();
const { t } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const { findNode, fitView, setCenter, screenToFlowCoordinate, getViewport } = useVueFlow();
const nodes = computed<Node[]>(() =>
  props.graph.document.nodes.map((node) => ({
    id: node.key,
    type: "workflow",
    position: { ...(props.graph.positions[node.key] ?? { x: 0, y: 0 }) },
    data: {
      type: node.type,
      name: node.name,
      active: props.selection?.kind === "node" && props.selection.key === node.key,
      invalid: props.issues.some(({ node_key }) => node_key === node.key),
    },
  }))
);
const edges = computed<Edge[]>(() => {
  const ids = new Set(nodes.value.map(({ id }) => id));
  return props.graph.document.edges
    .filter(({ source, target }) => ids.has(source) && ids.has(target))
    .map((edge) => {
      const active = props.selection?.kind === "edge" && props.selection.key === edge.key;
      const invalid = props.issues.some(({ edge_key }) => edge_key === edge.key);
      const color = invalid
        ? "var(--el-color-danger)"
        : active
          ? "var(--el-color-primary)"
          : "var(--el-text-color-secondary)";
      return {
        id: edge.key,
        source: edge.source,
        target: edge.target,
        sourceHandle: "source",
        targetHandle: "target",
        type: "smoothstep",
        label: edge.label || (edge.is_default ? msg("defaultBranch") : undefined),
        labelStyle: { fill: "var(--el-text-color-primary)" },
        labelBgStyle: { fill: "var(--el-bg-color)" },
        markerEnd: { type: MarkerType.ArrowClosed, color },
        style: { stroke: color, strokeWidth: active || invalid ? 2.5 : 1.5 },
      };
    });
});
function canConnect({ source, target }: Pick<Connection, "source" | "target">) {
  const sourceNode = props.graph.document.nodes.find(({ key }) => key === source);
  return (
    !props.readonly &&
    source !== target &&
    !!sourceNode &&
    sourceNode.type !== "END" &&
    props.graph.document.nodes.some(({ key, type }) => key === target && type !== "START") &&
    (sourceNode.type === "CONDITION" ||
      !props.graph.document.edges.some((edge) => edge.source === source && edge.target === target))
  );
}
function connect(connection: Connection) {
  if (canConnect(connection)) emit("connect", connection);
}
function dragStopped({ node, nodes }: NodeDragEvent) {
  if (props.readonly) return;
  emit(
    "move",
    Object.fromEntries([node, ...nodes].map(({ id, position }) => [id, { ...position }]))
  );
}
function drop(event: DragEvent) {
  const type = event.dataTransfer?.getData("application/perffast-node") as WorkflowNodeType;
  if (props.readonly || !nodeTypes.includes(type)) return;
  emit("add", type, screenToFlowCoordinate({ x: event.clientX, y: event.clientY }));
}
function locate(selection: Selection) {
  const edge =
    selection.kind === "edge"
      ? props.graph.document.edges.find(({ key }) => key === selection.key)
      : undefined;
  const keys = edge ? [edge.source, edge.target] : [selection.key];
  const points = keys.map(findNode).filter((node) => node != null);
  if (!points.length) return;
  const x =
    points.reduce((total, node) => total + node.position.x + nodeSize.width / 2, 0) / points.length;
  const y =
    points.reduce((total, node) => total + node.position.y + nodeSize.height / 2, 0) /
    points.length;
  void setCenter(x, y, { duration: 250, zoom: getViewport().zoom });
}
defineExpose({ locate, fit: () => fitView({ duration: 250, padding: 0.18 }) });
</script>

<style scoped>
.workflow-canvas {
  width: 100%;
  height: 100%;
  background: var(--el-fill-color-extra-light);
}

.workflow-node {
  box-sizing: border-box;
  display: grid;
  gap: 2px;
  align-content: center;
  width: 168px;
  height: 58px;
  padding: 6px 13px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-left: 3px solid var(--el-color-primary);
  border-radius: 7px;
  box-shadow: var(--el-box-shadow-lighter);
}

.workflow-node.active {
  outline: 2px solid var(--el-color-primary);
}

.workflow-node.invalid {
  border-color: var(--el-color-danger);
}

.node-caption {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.workflow-node strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-body);
  white-space: nowrap;
}

.canvas-empty {
  position: absolute;
  top: 50%;
  left: 50%;
  color: var(--el-text-color-secondary);
  text-align: center;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.workflow-canvas :deep(.vue-flow__minimap) {
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
}

.workflow-canvas :deep(.vue-flow__minimap-node) {
  fill: var(--el-color-primary-light-5);
}

.workflow-canvas :deep(.vue-flow__minimap-mask) {
  fill: color-mix(in srgb, var(--el-fill-color-darker) 60%, transparent);
}

.workflow-canvas :deep(.vue-flow__controls-button) {
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
}
</style>
