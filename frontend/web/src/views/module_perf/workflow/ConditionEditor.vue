<template>
  <div v-if="group" class="condition-group">
    <ElSelect
      :aria-label="msg('logic')"
      :model-value="group.logic"
      :disabled="readonly"
      @update:model-value="emit('change', { ...group, logic: $event })"
    >
      <ElOption :label="msg('logicAll')" value="all" />
      <ElOption :label="msg('logicAny')" value="any" />
    </ElSelect>
    <div v-for="(child, index) in group.conditions" :key="index" class="condition-child">
      <ConditionEditor
        :condition="child"
        :depth="depth + 1"
        :readonly="readonly"
        :fields="fields"
        @change="changeChild(index, $event)"
      />
      <ElButton
        v-if="!readonly && group.conditions.length > 1"
        link
        type="danger"
        @click="removeChild(index)"
      >
        {{ msg("removeCondition") }}
      </ElButton>
    </div>
    <div v-if="!readonly && group.conditions.length < 50" class="flex flex-wrap gap-2">
      <ElButton size="small" @click="addChild(false)">{{ msg("addCondition") }}</ElButton>
      <ElButton v-if="depth < 5" size="small" @click="addChild(true)">{{
        msg("addGroup")
      }}</ElButton>
    </div>
  </div>
  <div v-else-if="leaf" class="condition-leaf">
    <ElSelect
      :aria-label="msg('conditionField')"
      :model-value="leaf.field === unconfiguredConditionField ? undefined : leaf.field"
      :placeholder="msg('conditionField')"
      filterable
      :disabled="readonly"
      @update:model-value="emit('change', { ...leaf, field: $event })"
    >
      <ElOption
        v-for="field in availableFields"
        :key="field"
        :label="fieldLabel(field)"
        :value="field"
      />
    </ElSelect>
    <ElSelect
      :aria-label="msg('operator')"
      :model-value="leaf.op"
      :disabled="readonly"
      @update:model-value="changeOp"
    >
      <ElOption v-for="op in conditionOps" :key="op" :label="msg('op.' + op)" :value="op" />
    </ElSelect>
    <WorkflowCommitInput
      v-if="needsValue(leaf.op)"
      :key="inputRevision"
      :model-value="JSON.stringify(leaf.value)"
      :aria-label="msg('conditionValue')"
      :placeholder="msg('conditionValue')"
      :disabled="readonly"
      @change="changeValue"
    />
  </div>
</template>

<script setup lang="ts">
import WorkflowCommitInput from "./WorkflowCommitInput.vue";
import { ElMessage } from "element-plus";
import type {
  WorkflowCondition,
  WorkflowConditionGroup,
  WorkflowConditionOp,
} from "@/api/module_perf/workflow";
import { conditionOps, newCondition, unconfiguredConditionField } from "./model";

type Condition = WorkflowCondition | WorkflowConditionGroup;
const props = withDefaults(
  defineProps<{
    condition: Condition;
    fields: string[];
    readonly: boolean;
    depth?: number;
  }>(),
  { depth: 0 }
);
const emit = defineEmits<{ change: [condition: Condition] }>();
const { t, te } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const group = computed(() => ("logic" in props.condition ? props.condition : undefined));
const leaf = computed(() => ("field" in props.condition ? props.condition : undefined));
const availableFields = computed(() => [
  ...new Set([
    ...props.fields,
    ...(leaf.value?.field && leaf.value.field !== unconfiguredConditionField
      ? [leaf.value.field]
      : []),
  ]),
]);
/**
 * 下拉显示中文，值仍是英文键（后端只认 `context.xxx` / `vars.xxx`）。
 * 词条键用下划线连接：vue-i18n 会把含点号的键名当路径解析，无法命中扁平键。
 */
function fieldLabel(field: string) {
  if (!field.startsWith("context.")) return field;
  const key = `module_perf.workflow.contextField_${field.slice(8)}`;
  return te(key) ? t(key) : field;
}
const inputRevision = ref(0);
function changeChild(index: number, child: Condition) {
  if (!group.value) return;
  const conditions = group.value.conditions.slice();
  conditions[index] = child;
  emit("change", { ...group.value, conditions });
}
function removeChild(index: number) {
  if (group.value)
    emit("change", {
      ...group.value,
      conditions: group.value.conditions.filter((_, i) => i !== index),
    });
}
function addChild(nested: boolean) {
  if (!group.value) return;
  const leaf = newCondition();
  const child: Condition = nested ? { logic: "all", conditions: [leaf] } : leaf;
  emit("change", { ...group.value, conditions: [...group.value.conditions, child] });
}
const needsValue = (op: WorkflowConditionOp) => op !== "exists" && op !== "empty";
const needsList = (op: WorkflowConditionOp) => op === "in" || op === "not_in";
function changeOp(op: WorkflowConditionOp) {
  if (!leaf.value) return;
  let value = leaf.value.value;
  if (!needsValue(op)) value = null;
  else if (needsList(op) && !Array.isArray(value)) value = [];
  else if (value == null) value = "";
  emit("change", { ...leaf.value, op, value });
}
function changeValue(input: string) {
  if (!leaf.value) return;
  try {
    const value: unknown = JSON.parse(input);
    if (value === null || (needsList(leaf.value.op) && !Array.isArray(value))) throw new Error();
    emit("change", { ...leaf.value, value });
  } catch {
    ElMessage.warning(msg(needsList(leaf.value.op) ? "invalidArray" : "invalidJson"));
    inputRevision.value++;
  }
}
</script>

<style scoped>
.condition-group,
.condition-leaf,
.condition-child {
  display: grid;
  gap: 8px;
  width: 100%;
  min-width: 0;
}

.condition-child {
  padding-left: 8px;
  border-left: 2px solid var(--el-border-color);
}
</style>
