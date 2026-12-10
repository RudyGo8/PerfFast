<template>
  <div class="workflow-designer fa-full-height" v-loading="busy" @keydown="onKeydown">
    <header class="designer-header">
      <div class="flex flex-wrap items-center gap-3">
        <ElButton :icon="ArrowLeft" @click="emit('back')">{{ msg("back") }}</ElButton>
        <div v-if="definition" class="definition-heading">
          <h1>{{ definition.name }}</h1>
          <span>{{ definition.biz_type }} · {{ definition.code }}</span>
        </div>
        <ElTag v-if="definition?.status" effect="plain">{{ msg(definition.status) }}</ElTag>
        <ElTag
          v-if="version?.status"
          :type="version.status === 'draft' ? 'warning' : 'info'"
          effect="plain"
        >
          v{{ version.version_no }} · {{ msg(version.status) }}
        </ElTag>
        <ElText v-if="dirty" type="warning" size="small">{{ msg("unsaved") }}</ElText>
      </div>
      <div v-if="definition" class="flex flex-wrap items-center gap-2">
        <ElSelect
          v-if="definition.versions?.length"
          :model-value="version?.id"
          :aria-label="msg('history')"
          :placeholder="msg('history')"
          class="version-select"
          @update:model-value="switchVersion"
        >
          <ElOption
            v-for="item in definition.versions"
            :key="item.id"
            :value="item.id!"
            :label="`v${item.version_no} · ${msg(item.status ?? 'draft')}`"
          />
        </ElSelect>
        <ElButton
          v-if="canEdit && !draftVersion"
          v-hasPerm="workflowPermissions.edit"
          @click="newDraft"
          >{{ msg("newDraft") }}</ElButton
        >
        <ElButton v-if="version && canValidate" @click="validate">{{ msg("validate") }}</ElButton>
        <ElButton v-if="editable" v-hasPerm="workflowPermissions.edit" @click="saveDraft">{{
          msg("save")
        }}</ElButton>
        <ElButton
          v-if="version?.status === 'draft' && canPublish"
          v-hasPerm="workflowPermissions.publish"
          type="primary"
          :disabled="dirty"
          @click="publish"
          >{{ msg("publish") }}</ElButton
        >
        <ElButton v-if="canManage && definition.published_version_no != null" @click="toggleStatus">
          {{ msg(definition.status === "enabled" ? "disable" : "enable") }}
        </ElButton>
      </div>
    </header>

    <ElResult v-if="loadError" icon="error" :title="msg('loadError')">
      <template #extra
        ><ElButton @click="load">{{ msg("retry") }}</ElButton></template
      >
    </ElResult>
    <ElEmpty v-else-if="definition && !version" :description="msg('noVersion')" />

    <template v-else-if="graph">
      <div class="designer-grid">
        <aside class="designer-sidebar palette">
          <h2>{{ msg("palette") }}</h2>
          <ElText v-if="!editable" type="info" size="small">{{ msg("readOnly") }}</ElText>
          <ElText v-else type="info" size="small">{{ msg("paletteHint") }}</ElText>
          <button
            v-for="type in nodeTypes"
            :key="type"
            type="button"
            class="palette-item"
            :disabled="!editable"
            :draggable="editable"
            @dragstart="startDrag(type, $event)"
            @click="addNode(type)"
          >
            <span>{{ msg("node." + type) }}</span>
            <small>{{ type }}</small>
          </button>
        </aside>

        <main class="designer-main">
          <div class="canvas-toolbar">
            <ElSelect
              :model-value="selectedNode?.key"
              :aria-label="msg('searchNodes')"
              :placeholder="msg('searchNodes')"
              filterable
              class="node-search"
              @update:model-value="locate({ kind: 'node', key: $event })"
            >
              <ElOption
                v-for="node in graph.document.nodes"
                :key="node.key"
                :value="node.key"
                :label="`${node.name} · ${node.key}`"
              />
            </ElSelect>
            <ElButton :icon="Grid" :disabled="!graph.document.nodes.length" @click="autoLayout">{{
              msg("layout")
            }}</ElButton>
            <ElButton @click="variablesVisible = true">{{ msg("variables") }}</ElButton>
            <ElButtonGroup v-if="editable">
              <ElButton :disabled="!undoStack.length" @click="undo">{{ msg("undo") }}</ElButton>
              <ElButton :disabled="!redoStack.length" @click="redo">{{ msg("redo") }}</ElButton>
            </ElButtonGroup>
          </div>
          <div class="canvas-frame">
            <WorkflowCanvas
              ref="canvas"
              :key="version?.id"
              :graph="graph"
              :selection="selection"
              :issues="issues"
              :readonly="!editable || busy"
              @select="selection = $event"
              @add="addNode"
              @connect="addEdge"
              @move="moveNodes"
            />
          </div>
          <section v-if="validationVisible" class="validation-panel" aria-live="polite">
            <div class="flex items-center justify-between gap-2">
              <strong>{{ validationLabel }}</strong>
              <ElButton text @click="validationVisible = false">{{ msg("close") }}</ElButton>
            </div>
            <ul v-if="issues.length">
              <li v-for="(issue, index) in issues" :key="index">
                <ElButton
                  v-if="issue.edge_key || issue.node_key"
                  link
                  type="primary"
                  @click="locateIssue(issue)"
                >
                  {{ issue.edge_key || issue.node_key }}
                </ElButton>
                <span>{{ issue.message }}</span>
              </li>
            </ul>
          </section>
        </main>

        <aside class="designer-sidebar properties">
          <div class="property-heading">
            <div>
              <h2>{{ msg(selectedEdge ? "edgeProperties" : "nodeProperties") }}</h2>
              <ElText v-if="selectedNode" type="primary" size="small">{{
                msg("node." + selectedNode.type)
              }}</ElText>
            </div>
            <ElButton v-if="editable && selection" link type="danger" @click="deleteSelection">{{
              msg("delete")
            }}</ElButton>
          </div>
          <WorkflowProperties
            :document="graph.document"
            :node="selectedNode"
            :edge="selectedEdge"
            :registered-service-keys="registeredServiceKeys"
            :readonly="!editable || busy"
            @node="updateNode"
            @edge="commit(updateEdge(graph, $event))"
            @locate="locate"
          />
        </aside>
      </div>
      <WorkflowVariables
        v-model="variablesVisible"
        :variables="graph.document.variables ?? []"
        :readonly="!editable || busy"
        @change="commit({ ...graph, document: { ...graph.document, variables: $event } })"
      />
    </template>
  </div>
</template>

<script setup lang="ts">
import { ArrowLeft, Grid } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { Connection, XYPosition } from "@vue-flow/core";
import { onBeforeRouteLeave, onBeforeRouteUpdate } from "vue-router";
import PerfWorkflowAPI, {
  type PerfWorkflowDefinitionDetail,
  type PerfWorkflowValidationIssue,
  type PerfWorkflowValidationResult,
  type PerfWorkflowVersion,
  type WorkflowNode,
  type WorkflowNodeType,
} from "@/api/module_perf/workflow";
import { useAuth } from "@/hooks/core/useAuth";
import WorkflowCanvas from "./WorkflowCanvas.vue";
import WorkflowProperties from "./WorkflowProperties.vue";
import WorkflowVariables from "./WorkflowVariables.vue";
import {
  checkGraph,
  createGraph,
  freeBranchPriority,
  layoutDefinition,
  nodeTypes,
  removeElement,
  serializeDefinition,
  serializeLayout,
  updateEdge,
  workflowPermissions,
  type Selection,
  type WorkflowGraph,
} from "./model";

const props = defineProps<{ definitionId: number }>();
const emit = defineEmits<{ back: [] }>();
const { t } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const { hasAuth } = useAuth();
const canValidate = computed(() => hasAuth(workflowPermissions.query));
const canEdit = computed(() => hasAuth(workflowPermissions.edit));
const canPublish = computed(() => hasAuth(workflowPermissions.publish));
const canManage = computed(() => hasAuth(workflowPermissions.manage));
const definition = ref<PerfWorkflowDefinitionDetail>();
const version = ref<PerfWorkflowVersion>();
const editable = computed(
  () => canValidate.value && canEdit.value && version.value?.status === "draft"
);
const draftVersion = computed(() =>
  definition.value?.versions?.find(({ status }) => status === "draft")
);
const graph = shallowRef<WorkflowGraph>();
const canvas = ref<InstanceType<typeof WorkflowCanvas>>();
const registeredServiceKeys = ref<string[]>([]);
const undoStack = shallowRef<WorkflowGraph[]>([]);
const redoStack = shallowRef<WorkflowGraph[]>([]);
const selection = ref<Selection>();
const savedDocument = ref("");
const savedLayout = ref("");
const documentDirty = computed(
  () => graph.value != null && serializeDefinition(graph.value) !== savedDocument.value
);
const layoutDirty = computed(
  () => editable.value && graph.value != null && serializeLayout(graph.value) !== savedLayout.value
);
const dirty = computed(() => documentDirty.value || layoutDirty.value);
const busy = ref(false);
const loadError = ref(false);
const validationVisible = ref(false);
const variablesVisible = ref(false);
const issueResults = shallowRef<PerfWorkflowValidationIssue[]>([]);
const backendValidation = shallowRef<PerfWorkflowValidationResult>();
const issues = computed(
  () =>
    backendValidation.value?.issues ??
    (backendValidation.value
      ? [...backendValidation.value.errors, ...backendValidation.value.warnings]
      : issueResults.value)
);
const validationLabel = computed(() =>
  msg(
    backendValidation.value
      ? backendValidation.value.publishable
        ? "validationPassed"
        : "validationFailed"
      : "localValidation"
  )
);
const selectedNode = computed(() =>
  selection.value?.kind === "node"
    ? graph.value?.document.nodes.find(({ key }) => key === selection.value?.key)
    : undefined
);
const selectedEdge = computed(() =>
  selection.value?.kind === "edge"
    ? graph.value?.document.edges.find(({ key }) => key === selection.value?.key)
    : undefined
);

function clearValidation() {
  issueResults.value = [];
  backendValidation.value = undefined;
  validationVisible.value = false;
}
function setValidation(result: PerfWorkflowValidationResult) {
  backendValidation.value = result;
  validationVisible.value = true;
}
function resetVersion(item?: PerfWorkflowVersion) {
  version.value = item;
  graph.value = item?.definition_json
    ? createGraph(item.definition_json, item.layout_json ?? undefined)
    : undefined;
  savedDocument.value = graph.value ? serializeDefinition(graph.value) : "";
  savedLayout.value = graph.value ? serializeLayout(graph.value) : "";
  selection.value = undefined;
  undoStack.value = [];
  redoStack.value = [];
  variablesVisible.value = false;
  clearValidation();
}
async function requestAction(action: () => Promise<void>) {
  if (busy.value || !canValidate.value) return;
  busy.value = true;
  try {
    await action();
  } finally {
    busy.value = false;
  }
}
async function refreshDefinition() {
  definition.value = (await PerfWorkflowAPI.getDefinition(props.definitionId)).data.data;
}
async function load() {
  loadError.value = false;
  await requestAction(async () => {
    try {
      const [, catalog] = await Promise.all([
        refreshDefinition(),
        PerfWorkflowAPI.listServiceKeys(),
      ]);
      registeredServiceKeys.value = catalog.data.data;
      const id = draftVersion.value?.id ?? definition.value?.versions?.[0]?.id;
      resetVersion(id ? (await PerfWorkflowAPI.getVersion(id)).data.data : undefined);
    } catch {
      loadError.value = true;
    }
  });
}
async function confirm(message: string) {
  try {
    await ElMessageBox.confirm(message, msg("title"), { type: "warning" });
    return true;
  } catch {
    return false;
  }
}
function hasPendingChanges() {
  return dirty.value || Boolean(document.activeElement?.closest("[data-workflow-pending=true]"));
}
function mayLeave() {
  if (busy.value) return false;
  return !hasPendingChanges() || confirm(msg("discard"));
}
onBeforeRouteLeave(mayLeave);
onBeforeRouteUpdate((to, from) => to.query.definition === from.query.definition || mayLeave());
function beforeUnload(event: BeforeUnloadEvent) {
  if (!hasPendingChanges()) return;
  event.preventDefault();
  event.returnValue = "";
}
onMounted(load);
onMounted(() => window.addEventListener("beforeunload", beforeUnload));
onActivated(() => window.addEventListener("beforeunload", beforeUnload));
onDeactivated(() => window.removeEventListener("beforeunload", beforeUnload));
onBeforeUnmount(() => window.removeEventListener("beforeunload", beforeUnload));

async function switchVersion(id: number) {
  if (id === version.value?.id || !(await mayLeave())) return;
  await requestAction(async () => resetVersion((await PerfWorkflowAPI.getVersion(id)).data.data));
}
async function newDraft() {
  if (!canEdit.value || draftVersion.value) return;
  await requestAction(async () => {
    const item = (await PerfWorkflowAPI.createVersion(props.definitionId)).data.data;
    resetVersion(item);
    await refreshDefinition();
  });
}
async function saveDraft() {
  const id = version.value?.id;
  const current = graph.value;
  if (!editable.value || !id || !current) return;
  const unnamed = current.document.nodes.find(({ name }) => !name.trim());
  if (unnamed) {
    ElMessage.warning(msg("nameRequired"));
    locate({ kind: "node", key: unnamed.key });
    return;
  }
  await requestAction(async () => {
    const saved = (
      await PerfWorkflowAPI.saveDraft(id, {
        definition_json: current.document,
        layout_json: current.positions,
      })
    ).data.data;
    version.value = saved;
    graph.value = { ...current, document: saved.definition_json ?? current.document };
    savedDocument.value = serializeDefinition(graph.value);
    savedLayout.value = serializeLayout(graph.value);
    if (saved.validation_result) setValidation(saved.validation_result);
    ElMessage.success(msg("saved"));
  });
}
async function validate() {
  const id = version.value?.id;
  if (!id || !graph.value) return;
  if (documentDirty.value) {
    backendValidation.value = undefined;
    issueResults.value = checkGraph(graph.value.document, msg);
    validationVisible.value = true;
    return;
  }
  await requestAction(async () =>
    setValidation((await PerfWorkflowAPI.validateVersion(id)).data.data)
  );
}
async function publish() {
  const id = version.value?.id;
  if (!id || version.value?.status !== "draft" || !canPublish.value || dirty.value) return;
  await requestAction(async () => {
    const result = (await PerfWorkflowAPI.validateVersion(id)).data.data;
    setValidation(result);
    if (!result.publishable || !(await confirm(msg("confirmPublish")))) return;
    const published = (await PerfWorkflowAPI.publishVersion(id)).data.data;
    resetVersion(published);
    if (published.validation_result) setValidation(published.validation_result);
    await refreshDefinition();
    ElMessage.success(msg("published"));
  });
}
async function toggleStatus() {
  if (!canManage.value || definition.value?.published_version_no == null) return;
  const enabled = definition.value.status === "enabled";
  await requestAction(async () => {
    if (!(await confirm(msg(enabled ? "confirmDisable" : "confirmEnable")))) return;
    const action = enabled ? PerfWorkflowAPI.disableDefinition : PerfWorkflowAPI.enableDefinition;
    await action(props.definitionId);
    await refreshDefinition();
  });
}

function commit(next: WorkflowGraph, layoutOnly = false) {
  if (!editable.value || busy.value || !graph.value) return;
  const current = graph.value;
  if (
    serializeDefinition(current) === serializeDefinition(next) &&
    serializeLayout(current) === serializeLayout(next)
  )
    return;
  undoStack.value = [...undoStack.value.slice(-79), current];
  redoStack.value = [];
  graph.value = next;
  if (!layoutOnly) clearValidation();
}
function undo() {
  if (!editable.value || busy.value || !graph.value || !undoStack.value.length) return;
  redoStack.value = [...redoStack.value, graph.value];
  graph.value = undoStack.value.at(-1);
  undoStack.value = undoStack.value.slice(0, -1);
  selection.value = undefined;
  clearValidation();
}
function redo() {
  if (!editable.value || busy.value || !graph.value || !redoStack.value.length) return;
  undoStack.value = [...undoStack.value, graph.value];
  graph.value = redoStack.value.at(-1);
  redoStack.value = redoStack.value.slice(0, -1);
  selection.value = undefined;
  clearValidation();
}
function startDrag(type: WorkflowNodeType, event: DragEvent) {
  if (!editable.value || !event.dataTransfer) return;
  event.dataTransfer.effectAllowed = "copy";
  event.dataTransfer.setData("application/perffast-node", type);
}
function addNode(type: WorkflowNodeType, position?: XYPosition) {
  const current = graph.value;
  if (!editable.value || busy.value || !current || current.document.nodes.length >= 200) return;
  const key = uniqueKey(
    "node",
    current.document.nodes.map(({ key }) => key)
  );
  const node: WorkflowNode = { key, type, name: msg("node." + type) };
  const points = Object.values(current.positions);
  const right = Math.max(-150, ...points.map(({ x }) => x));
  const top = Math.min(80, ...points.map(({ y }) => y));
  commit({
    positions: { ...current.positions, [key]: position ?? { x: right + 230, y: top } },
    document: { ...current.document, nodes: [...current.document.nodes, node] },
  });
  selection.value = { kind: "node", key };
  if (!position) void nextTick(() => canvas.value?.locate({ kind: "node", key }));
}
function uniqueKey(prefix: string, keys: string[]) {
  const used = new Set(keys);
  let n = 1;
  while (used.has(prefix + "_" + n)) n++;
  return prefix + "_" + n;
}
function addEdge({ source, target }: Connection) {
  const current = graph.value;
  if (
    !current ||
    !editable.value ||
    busy.value ||
    !source ||
    !target ||
    current.document.edges.length >= 500
  )
    return;
  const key = uniqueKey(
    "edge",
    current.document.edges.map(({ key }) => key)
  );
  const priority = freeBranchPriority(current.document.edges, source);
  const conditional = current.document.nodes.some(
    ({ key, type }) => key === source && type === "CONDITION"
  );
  const edges = [
    ...current.document.edges,
    { key, source, target, ...(conditional ? { priority } : {}) },
  ];
  commit({ ...current, document: { ...current.document, edges } });
  selection.value = { kind: "edge", key };
}
function updateNode(node: WorkflowNode) {
  if (!graph.value) return;
  if (node.type === "SIGN") node = { ...node, skip_duplicate: false };
  const document = graph.value.document;
  commit({
    ...graph.value,
    document: {
      ...document,
      nodes: document.nodes.map((item) => (item.key === node.key ? node : item)),
    },
  });
}
function moveNodes(positions: Record<string, XYPosition>) {
  if (graph.value)
    commit({ ...graph.value, positions: { ...graph.value.positions, ...positions } }, true);
}
async function autoLayout() {
  if (!graph.value) return;
  const next = { ...graph.value, positions: layoutDefinition(graph.value.document) };
  if (editable.value) commit(next, true);
  else graph.value = next;
  await nextTick();
  void canvas.value?.fit();
}
function deleteSelection() {
  if (!editable.value || busy.value || !graph.value || !selection.value) return;
  commit(removeElement(graph.value, selection.value));
  selection.value = undefined;
}
function locate(target: Selection) {
  selection.value = target;
  canvas.value?.locate(target);
}
function locateIssue(issue: PerfWorkflowValidationIssue) {
  if (issue.edge_key) locate({ kind: "edge", key: issue.edge_key });
  else if (issue.node_key) locate({ kind: "node", key: issue.node_key });
}
function onKeydown(event: KeyboardEvent) {
  if (
    !editable.value ||
    busy.value ||
    event.defaultPrevented ||
    (event.target instanceof Element &&
      event.target.closest("input, textarea, [contenteditable], [role=combobox]"))
  )
    return;
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
    event.preventDefault();
    if (event.shiftKey) redo();
    else undo();
  } else if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "y") {
    event.preventDefault();
    redo();
  } else if ((event.key === "Delete" || event.key === "Backspace") && selection.value) {
    event.preventDefault();
    deleteSelection();
  }
}
</script>

<style scoped>
.workflow-designer {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: min(730px, calc(100vh - 115px));
  overflow: hidden;
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 9px;
}

.designer-header,
.canvas-toolbar,
.property-heading {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  padding: 10px 12px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.designer-header,
.property-heading {
  justify-content: space-between;
}

.definition-heading h1 {
  margin: 0;
  font-size: var(--font-size-h2);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  overflow-wrap: anywhere;
}

.definition-heading span {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.designer-grid {
  display: grid;
  flex: 1;
  grid-template-columns: clamp(140px, 16%, 200px) minmax(200px, 1fr) clamp(245px, 28%, 350px);
  min-height: 0;
  overflow: auto;
}

.designer-sidebar {
  min-height: 0;
  overflow: auto;
}

.designer-sidebar h2 {
  margin: 0;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
}

.palette {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 13px;
  border-right: 1px solid var(--el-border-color-light);
}

.palette-item {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 6px;
  align-items: center;
  justify-content: space-between;
  min-height: 35px;
  padding: 5px 8px;
  font-size: var(--font-size-data);
  color: inherit;
  text-align: left;
  cursor: grab;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 5px;
}

.palette-item:not(:disabled):hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.palette-item:disabled {
  color: var(--el-text-color-secondary);
  cursor: default;
}

.palette-item small {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.designer-main {
  display: flex;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
}

.canvas-frame {
  position: relative;
  flex: 1;
  min-height: 250px;
  overflow: hidden;
}

.properties {
  border-left: 1px solid var(--el-border-color-light);
}

.node-search {
  width: min(100%, 205px);
}

.version-select {
  width: 160px;
}

.validation-panel {
  max-height: 170px;
  padding: 3px 12px 8px;
  overflow: auto;
  border-top: 1px solid var(--el-border-color-light);
}

.validation-panel li {
  display: flex;
  gap: 8px;
  align-items: baseline;
  overflow-wrap: anywhere;
}
</style>
