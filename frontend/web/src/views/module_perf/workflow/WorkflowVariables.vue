<template>
  <FaDialog v-model="visible" :title="msg('variables')" width="560px">
    <ElEmpty v-if="!variables.length" :image-size="72" :description="msg('noVariables')" />
    <div class="variable-list">
      <div v-for="(variable, index) in variables" :key="index" class="variable-item">
        <FaForm :model-value="variable" :items="items(variable)" :span="12" label-position="top">
          <template #name>
            <WorkflowCommitInput
              :key="`${variable.name}-${nameRevision}`"
              :model-value="variable.name"
              :aria-label="msg('variableName')"
              :disabled="readonly"
              maxlength="64"
              @change="rename(index, $event)"
            />
          </template>
          <template #type>
            <ElSelect
              :model-value="variable.type"
              :aria-label="msg('variableType')"
              :disabled="readonly"
              @update:model-value="changeType(index, $event)"
            >
              <ElOption
                v-for="type in types"
                :key="type"
                :value="type"
                :label="msg('variableTypes.' + type)"
              />
            </ElSelect>
          </template>
          <template #default>
            <WorkflowCommitInput
              :key="valueRevision"
              :model-value="variable.default == null ? '' : JSON.stringify(variable.default)"
              :aria-label="msg('variableDefault')"
              :disabled="readonly"
              @change="changeDefault(index, $event)"
            />
          </template>
          <template #required>
            <ElSwitch
              :model-value="!!variable.required"
              :aria-label="msg('variableRequired')"
              :disabled="readonly"
              @update:model-value="patch(index, { required: !!$event })"
            />
          </template>
          <template #enum_values>
            <ElSelect
              :model-value="variable.enum_values ?? []"
              :aria-label="msg('enumValues')"
              :disabled="readonly"
              multiple
              allow-create
              filterable
              @update:model-value="patch(index, { enum_values: $event })"
            >
              <ElOption
                v-for="value in variable.enum_values"
                :key="value"
                :value="value"
                :label="value"
              />
            </ElSelect>
          </template>
        </FaForm>
        <ElButton
          v-if="!readonly"
          link
          type="danger"
          class="remove-variable"
          @click="
            emit(
              'change',
              variables.filter((_, i) => i !== index)
            )
          "
          >{{ msg("delete") }}</ElButton
        >
      </div>
    </div>
    <template #footer>
      <ElButton v-if="!readonly" type="primary" plain @click="add">{{
        msg("addVariable")
      }}</ElButton>
      <ElButton @click="visible = false">{{ msg("close") }}</ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import WorkflowCommitInput from "./WorkflowCommitInput.vue";
import { ElMessage } from "element-plus";
import type { WorkflowVariable } from "@/api/module_perf/workflow";
import FaForm, { type FormItem } from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";

const visible = defineModel<boolean>({ required: true });
const props = defineProps<{ variables: WorkflowVariable[]; readonly: boolean }>();
const emit = defineEmits<{ change: [variables: WorkflowVariable[]] }>();
const { t } = useI18n();
const msg = (key: string) => t(`module_perf.workflow.${key}`);
const types: WorkflowVariable["type"][] = [
  "string",
  "number",
  "integer",
  "boolean",
  "date",
  "datetime",
  "enum",
];
const nameRevision = ref(0);
const valueRevision = ref(0);
function items(variable: WorkflowVariable): FormItem[] {
  const form = [
    { key: "name", label: msg("variableName") },
    { key: "type", label: msg("variableType") },
    { key: "default", label: msg("variableDefault") },
    { key: "required", label: msg("variableRequired") },
  ];
  if (variable.type === "enum") form.push({ key: "enum_values", label: msg("enumValues") });
  return form;
}
function patch(index: number, update: Partial<WorkflowVariable>) {
  if (props.readonly) return;
  emit(
    "change",
    props.variables.map((variable, i) => (i === index ? { ...variable, ...update } : variable))
  );
}
function rename(index: number, input: string) {
  const name = input.trim();
  if (
    !/^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(name) ||
    props.variables.some((item, i) => i !== index && item.name === name)
  ) {
    ElMessage.warning(msg("invalidVariable"));
    nameRevision.value++;
    return;
  }
  patch(index, { name });
}
function changeType(index: number, type: WorkflowVariable["type"]) {
  patch(index, { type, default: null, enum_values: type === "enum" ? [] : null });
}
function changeDefault(index: number, input: string) {
  try {
    patch(index, { default: input.trim() ? JSON.parse(input) : null });
  } catch {
    ElMessage.warning(msg("invalidJson"));
    valueRevision.value++;
  }
}
function add() {
  const names = new Set(props.variables.map(({ name }) => name));
  let index = 1;
  while (names.has("variable_" + index)) index++;
  emit("change", [...props.variables, { name: "variable_" + index, type: "string" }]);
}
</script>

<style scoped>
.variable-list {
  max-height: 55vh;
  overflow: auto;
}

.variable-item {
  margin-bottom: 8px;
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
}

.remove-variable {
  margin: 0 16px 8px;
}
</style>
