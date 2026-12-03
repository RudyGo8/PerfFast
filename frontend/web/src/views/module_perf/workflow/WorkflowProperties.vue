<template>
  <FaForm
    v-if="node"
    :key="node.key"
    :model-value="node"
    :items="nodeItems"
    :span="24"
    label-position="top"
  >
    <template #key
      ><ElText>{{ node.key }}</ElText></template
    >
    <template #name>
      <ElInput
        :model-value="node.name"
        :aria-label="msg('nodeName')"
        maxlength="100"
        :disabled="readonly"
        @update:model-value="patchNode({ name: $event })"
      />
    </template>
    <template #description>
      <WorkflowCommitInput
        :model-value="node.description ?? ''"
        type="textarea"
        :aria-label="msg('description')"
        maxlength="500"
        :disabled="readonly"
        @change="patchNode({ description: $event })"
      />
    </template>
    <template #handler>
      <ElSelect
        :model-value="node.handler?.mode"
        :aria-label="msg('handler')"
        :disabled="readonly"
        clearable
        @update:model-value="changeHandlerMode"
      >
        <ElOption
          v-for="mode in handlerModes"
          :key="mode"
          :value="mode"
          :label="msg('handlerMode.' + mode)"
        />
      </ElSelect>
    </template>
    <template #user_ids>
      <ElSelect
        multiple
        filterable
        allow-create
        :model-value="node.handler?.user_ids?.map(String) ?? []"
        :aria-label="msg('userIds')"
        :disabled="readonly"
        @update:model-value="changeUserIds"
      >
        <ElOption
          v-for="id in node.handler?.user_ids"
          :key="id"
          :value="String(id)"
          :label="String(id)"
        />
      </ElSelect>
    </template>
    <template #role_codes>
      <ElSelect
        multiple
        filterable
        allow-create
        :model-value="node.handler?.role_codes ?? []"
        :aria-label="msg('roleCodes')"
        :disabled="readonly"
        @update:model-value="patchHandler({ role_codes: $event })"
      >
        <ElOption
          v-for="code in node.handler?.role_codes"
          :key="code"
          :value="code"
          :label="code"
        />
      </ElSelect>
    </template>
    <template #relation>
      <ElSelect
        :model-value="node.handler?.relation"
        :aria-label="msg('relation')"
        :disabled="readonly"
        @update:model-value="patchHandler({ relation: $event })"
      >
        <ElOption
          v-for="relation in relations"
          :key="relation"
          :value="relation"
          :label="msg('relations.' + relation)"
        />
      </ElSelect>
    </template>
    <template #approve_mode>
      <ElSelect
        :model-value="node.approve_mode"
        :aria-label="msg('approveMode')"
        :disabled="readonly"
        clearable
        @update:model-value="patchNode({ approve_mode: $event || null })"
      >
        <ElOption
          v-for="mode in approveModes"
          :key="mode"
          :value="mode"
          :label="msg('approveModes.' + mode)"
        />
      </ElSelect>
    </template>
    <template #fields>
      <ElSelect
        multiple
        filterable
        allow-create
        :model-value="node.fields ?? []"
        :aria-label="msg('fields')"
        :disabled="readonly"
        @update:model-value="changeFields"
      >
        <ElOption v-for="field in node.fields" :key="field" :value="field" :label="field" />
      </ElSelect>
    </template>
    <template #operations>
      <ElSelect
        multiple
        :model-value="node.operations ?? []"
        :aria-label="msg('operations')"
        :disabled="readonly"
        @update:model-value="patchNode({ operations: $event })"
      >
        <ElOption
          v-for="operation in operations"
          :key="operation"
          :value="operation"
          :label="msg('operationsList.' + operation)"
        />
      </ElSelect>
    </template>
    <template #reject_to>
      <ElSelect
        clearable
        filterable
        :model-value="node.reject_to"
        :aria-label="msg('rejectTo')"
        :disabled="readonly"
        @update:model-value="patchNode({ reject_to: $event || null })"
      >
        <ElOption
          v-for="target in specialTargets"
          :key="target"
          :value="target"
          :label="msg('rejectTargets.' + target)"
        />
        <ElOption
          v-for="target in rejectNodes"
          :key="target.key"
          :value="target.key"
          :label="target.name"
        />
      </ElSelect>
    </template>
    <template #skip_duplicate>
      <ElSwitch
        :model-value="node.type === 'APPROVAL' && !!node.skip_duplicate"
        :aria-label="msg('skipDuplicate')"
        :disabled="readonly || node.type === 'SIGN'"
        @update:model-value="patchNode({ skip_duplicate: !!$event })"
      />
      <ElText v-if="node.type === 'SIGN'" type="info" size="small" class="ml-2">{{
        msg("signNoSkip")
      }}</ElText>
    </template>
    <template #config>
      <ElSelect
        v-if="node.type === 'SERVICE'"
        :model-value="serviceKey"
        :aria-label="msg('registeredService')"
        :disabled="readonly || !registeredServiceKeys.length"
        :placeholder="msg(registeredServiceKeys.length ? 'registeredService' : 'noServices')"
        clearable
        @update:model-value="changeService"
      >
        <ElOption v-for="key in registeredServiceKeys" :key="key" :value="key" :label="key" />
      </ElSelect>
      <ElSwitch
        v-else-if="node.type === 'APPROVAL'"
        :model-value="node.config?.comment_required === true"
        :aria-label="msg('commentRequired')"
        :disabled="readonly"
        @update:model-value="setConfig('comment_required', $event)"
      />
      <WorkflowCommitInput
        v-else-if="textConfigKey"
        :model-value="String(node.config?.[textConfigKey] ?? '')"
        :aria-label="msg(textConfigKey)"
        :disabled="readonly"
        @change="setConfig(textConfigKey, $event)"
      />
      <ElText v-else type="info" size="small">{{
        msg(gatewayHint[node.type] ?? "branchHint")
      }}</ElText>
    </template>
    <template #connections>
      <div class="flex flex-col items-start">
        <ElText v-if="!connections.length" type="info" size="small">{{
          msg("noConnections")
        }}</ElText>
        <ElButton
          v-for="link in connections"
          :key="link.key"
          link
          type="primary"
          @click="emit('locate', { kind: 'edge', key: link.key })"
          >{{ link.label || (link.is_default ? msg("defaultBranch") : link.key) }} ·
          {{ link.source }} → {{ link.target }}</ElButton
        >
      </div>
    </template>
  </FaForm>
  <FaForm
    v-else-if="edge"
    :key="edge.key"
    :model-value="edge"
    :items="edgeItems"
    :span="24"
    label-position="top"
  >
    <template #key
      ><ElText>{{ edge.key }} · {{ edge.source }} → {{ edge.target }}</ElText></template
    >
    <template #label>
      <WorkflowCommitInput
        :model-value="edge.label ?? ''"
        :aria-label="msg('edgeLabel')"
        maxlength="100"
        :disabled="readonly"
        @change="patchEdge({ label: $event })"
      />
    </template>
    <template #is_default>
      <ElSwitch
        :model-value="!!edge.is_default"
        :aria-label="msg('defaultBranch')"
        :disabled="readonly"
        @update:model-value="patchEdge({ is_default: !!$event, priority: $event ? 9999 : 0 })"
      />
    </template>
    <template #priority>
      <ElInputNumber
        :model-value="edge.priority ?? 0"
        :aria-label="msg('priority')"
        :min="0"
        :max="9998"
        :precision="0"
        :disabled="readonly"
        @change="patchEdge({ priority: $event ?? 0 })"
      />
    </template>
    <template #condition>
      <div class="flex w-full flex-col gap-2">
        <ConditionEditor
          v-if="edge.condition"
          :condition="edge.condition"
          :fields="conditionFields"
          :readonly="readonly"
          @change="patchEdge({ condition: $event })"
        />
        <div v-if="!readonly" class="flex flex-wrap gap-2">
          <template v-if="!edge.condition">
            <ElButton size="small" @click="patchEdge({ condition: newCondition() })">{{
              msg("addCondition")
            }}</ElButton>
            <ElButton
              size="small"
              @click="patchEdge({ condition: { logic: 'all', conditions: [newCondition()] } })"
              >{{ msg("addGroup") }}</ElButton
            >
          </template>
          <ElButton
            v-else
            size="small"
            link
            type="danger"
            @click="patchEdge({ condition: null })"
            >{{ msg("removeCondition") }}</ElButton
          >
        </div>
      </div>
    </template>
  </FaForm>
  <ElEmpty v-else :image-size="72" :description="msg('selectElement')" />
</template>

<script setup lang="ts">
import WorkflowCommitInput from "./WorkflowCommitInput.vue";
import { ElMessage } from "element-plus";
import type {
  WorkflowApproveMode,
  WorkflowDefinitionDocument,
  WorkflowEdge,
  WorkflowHandlerMode,
  WorkflowHandlerRule,
  WorkflowNode,
} from "@/api/module_perf/workflow";
import FaForm, { type FormItem } from "@/components/forms/fa-form/index.vue";
import ConditionEditor from "./ConditionEditor.vue";
import {
  type Selection,
  conditionContext,
  fieldPathPattern,
  handlerModes,
  newCondition,
  nodeOperations,
  relations,
} from "./model";

const props = defineProps<{
  document: WorkflowDefinitionDocument;
  node?: WorkflowNode;
  edge?: WorkflowEdge;
  registeredServiceKeys: string[];
  readonly: boolean;
}>();
const emit = defineEmits<{
  node: [node: WorkflowNode];
  edge: [edge: WorkflowEdge];
  locate: [selection: Selection];
}>();
const { t } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const approveModes: WorkflowApproveMode[] = ["SINGLE", "ANY", "ALL"];
const specialTargets = ["previous", "start", "submitter"];
const gatewayHint: Partial<Record<WorkflowNode["type"], string>> = {
  JOIN: "joinHint",
  PARALLEL: "parallelHint",
  CONDITION: "branchHint",
};
const roleModes = ["ROLE", "DEPT_ROLE", "PERIOD_ROLE"];
const operations = computed(() =>
  props.node
    ? [...new Set([...(nodeOperations[props.node.type] ?? []), ...(props.node.operations ?? [])])]
    : []
);
const rejectNodes = computed(() =>
  props.document.nodes.filter(({ key }) => key !== props.node?.key && !specialTargets.includes(key))
);
const conditionFields = computed(() => [
  ...conditionContext.map((key) => "context." + key),
  ...(props.document.variables ?? []).map(({ name }) => "vars." + name),
]);
const connections = computed(() =>
  props.document.edges.filter(
    ({ source, target }) => source === props.node?.key || target === props.node?.key
  )
);
const textConfigKey = computed(() => {
  if (props.node?.type === "FILL" || props.node?.type === "CONFIRM") return "form_key";
  if (props.node?.type === "SIGN") return "sign_party";
  if (props.node?.type === "CC") return "message_template";
  return undefined;
});
const serviceKey = computed(() =>
  typeof props.node?.config?.service === "string" ? props.node.config.service : undefined
);
const nodeItems = computed<FormItem[]>(() => {
  const node = props.node;
  if (!node) return [];
  const items = [
    { key: "key", label: msg("nodeKey") },
    { key: "name", label: msg("nodeName") },
    { key: "description", label: msg("description") },
  ];
  const human = node.type in nodeOperations && node.type !== "CC";
  if (human || node.type === "CC") {
    items.push({ key: "handler", label: msg("handler") });
    const mode = node.handler?.mode;
    if (mode === "USER") items.push({ key: "user_ids", label: msg("userIds") });
    if (mode && roleModes.includes(mode))
      items.push({ key: "role_codes", label: msg("roleCodes") });
    if (mode === "RELATION") items.push({ key: "relation", label: msg("relation") });
    items.push({ key: "operations", label: msg("operations") });
  }
  if (human)
    items.push(
      { key: "fields", label: msg("fields") },
      { key: "reject_to", label: msg("rejectTo") }
    );
  if (node.type === "APPROVAL" || node.type === "SIGN") {
    items.push(
      { key: "approve_mode", label: msg("approveMode") },
      { key: "skip_duplicate", label: msg("skipDuplicate") }
    );
  }
  const configLabels: Partial<Record<WorkflowNode["type"], string>> = {
    APPROVAL: "commentRequired",
    SERVICE: "registeredService",
    CONDITION: "branches",
    PARALLEL: "branches",
    JOIN: "joins",
  };
  const configLabel = textConfigKey.value ?? configLabels[node.type];
  if (configLabel) items.push({ key: "config", label: msg(configLabel) });
  items.push({ key: "connections", label: msg("connections") });
  return items;
});
const edgeItems = computed<FormItem[]>(() => {
  const items = [
    { key: "key", label: msg("edgeKey") },
    { key: "label", label: msg("edgeLabel") },
  ];
  if (
    props.document.nodes.some(({ key, type }) => key === props.edge?.source && type === "CONDITION")
  ) {
    items.push({ key: "is_default", label: msg("defaultBranch") });
    if (!props.edge?.is_default)
      items.push(
        { key: "priority", label: msg("priority") },
        { key: "condition", label: msg("condition") }
      );
  }
  return items;
});
function patchNode(change: Partial<WorkflowNode>) {
  if (props.node && !props.readonly) emit("node", { ...props.node, ...change });
}
function patchEdge(change: Partial<WorkflowEdge>) {
  if (props.edge && !props.readonly) emit("edge", { ...props.edge, ...change });
}
function changeHandlerMode(mode?: WorkflowHandlerMode) {
  patchNode({ handler: mode ? { mode } : null });
}
function patchHandler(change: Partial<WorkflowHandlerRule>) {
  if (props.node?.handler) patchNode({ handler: { ...props.node.handler, ...change } });
}
function changeUserIds(ids: string[]) {
  const userIds = ids.map(Number);
  if (
    ids.some((id, i) => !/^\d+$/.test(id) || !Number.isSafeInteger(userIds[i]) || Number(id) < 1)
  ) {
    ElMessage.warning(msg("invalidUserId"));
    return;
  }
  patchHandler({ user_ids: [...new Set(userIds)] });
}
function changeFields(fields: string[]) {
  if (fields.some((field) => !fieldPathPattern.test(field))) {
    ElMessage.warning(msg("invalidField"));
    return;
  }
  patchNode({ fields });
}
function setConfig(key: string, value: unknown) {
  patchNode({ config: { ...props.node?.config, [key]: value } });
}
function changeService(key?: string) {
  if (!key || props.registeredServiceKeys.includes(key)) setConfig("service", key || null);
}
</script>
