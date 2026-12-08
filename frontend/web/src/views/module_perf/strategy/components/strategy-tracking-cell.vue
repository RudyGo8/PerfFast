<!--
  季度跟踪可编辑单元格：默认只渲染纯文本（不创建输入框、不做 autosize 测量），
  点击或回车后才挂载编辑组件，失焦 / 选完回到展示态。
  文本模式在输入期间只更新本地草稿（draft 事件用于即时标记未保存），失焦时才写回行字段：
  行字段每变一次都会让整张表重渲染，草稿提交能保证连续输入不卡顿。
  传入 options 时为下拉模式（进度评价 / 风险状态），选择即提交。
-->
<template>
  <ElSelect
    v-if="editing && options"
    ref="selectRef"
    :model-value="modelValue"
    class="w-full"
    automatic-dropdown
    @update:model-value="onSelect"
    @visible-change="onVisibleChange"
  >
    <ElOption
      v-for="option in options"
      :key="option.value"
      :value="option.value"
      :label="option.label"
    />
  </ElSelect>
  <ElInput
    v-else-if="editing"
    ref="inputRef"
    v-model="draft"
    type="textarea"
    :autosize="{ minRows: 2, maxRows: 6 }"
    :placeholder="placeholder"
    @input="emit('draft')"
    @blur="commit"
  />
  <div
    v-else
    class="tracking-cell"
    :class="{
      'is-empty': !modelValue,
      'is-disabled': disabled,
      'is-select': options,
    }"
    :title="displayText"
    :tabindex="disabled ? -1 : 0"
    :role="disabled ? undefined : options ? 'combobox' : 'textbox'"
    @click="startEdit"
    @keydown.enter.prevent="startEdit"
  >
    <span class="tracking-cell__text">{{ displayText }}</span>
    <FaSvgIcon v-if="options" icon="ri:arrow-down-s-line" class="tracking-cell__arrow" />
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyTrackingCell" });

import { ElInput, ElSelect } from "element-plus";
import { computed, nextTick, ref } from "vue";

interface CellOption {
  value: string | number;
  label: string;
}

interface Props {
  modelValue?: string | number | null;
  disabled?: boolean;
  placeholder?: string;
  /** 传入即为下拉模式 */
  options?: CellOption[];
}

const props = withDefaults(defineProps<Props>(), {
  modelValue: "",
  disabled: false,
  placeholder: "",
  options: undefined,
});

const emit = defineEmits<{
  "update:modelValue": [value: string | number];
  /** 文本草稿变化（尚未写回行字段）：父级据此即时标记未保存 */
  draft: [];
}>();

const editing = ref(false);
/** 文本模式的本地草稿：进入编辑时取当前值，失焦时提交 */
const draft = ref("");
const inputRef = ref<InstanceType<typeof ElInput> | null>(null);
const selectRef = ref<InstanceType<typeof ElSelect> | null>(null);

const displayText = computed(() => {
  if (props.options) {
    return (
      props.options.find((option) => option.value === props.modelValue)?.label ?? props.placeholder
    );
  }
  return props.modelValue ? String(props.modelValue) : props.placeholder;
});

async function startEdit() {
  if (props.disabled || editing.value) return;
  draft.value = String(props.modelValue ?? "");
  editing.value = true;
  await nextTick();
  // 下拉模式：聚焦即展开选项（automatic-dropdown），无需再点一次
  if (props.options) selectRef.value?.focus();
  else inputRef.value?.focus();
}

/** 失焦提交草稿：值未变也通知父级，由父级重新判定该行是否仍为脏行 */
function commit() {
  if (!editing.value) return;
  editing.value = false;
  emit("update:modelValue", draft.value);
}

function onSelect(value: string | number) {
  emit("update:modelValue", value);
  editing.value = false;
}

function onVisibleChange(visible: boolean) {
  if (!visible) editing.value = false;
}
</script>

<style scoped>
/* 展示态与编辑组件同尺寸：文本 2 行 + 内边距，下拉与选择器等高，切换不产生行高跳动 */
.tracking-cell {
  box-sizing: border-box;
  display: -webkit-box;
  min-height: calc(3em + 12px);
  padding: 5px 11px;
  overflow: hidden;
  -webkit-line-clamp: 3;
  font-size: inherit;
  line-height: 1.5;
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  cursor: text;
  border: 1px solid transparent;
  border-radius: var(--el-border-radius-base);
  -webkit-box-orient: vertical;
}

.tracking-cell.is-select {
  display: flex;
  gap: 8px;
  align-items: center;
  min-height: 32px;
  padding: 0 11px;
  white-space: nowrap;
  cursor: pointer;
}

.tracking-cell__text {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.tracking-cell__arrow {
  flex-shrink: 0;
  color: var(--el-text-color-placeholder);
}

.tracking-cell:hover,
.tracking-cell:focus-visible {
  outline: none;
  border-color: var(--el-border-color);
}

.tracking-cell.is-empty {
  color: var(--el-text-color-placeholder);
}

.tracking-cell.is-disabled {
  color: var(--el-text-color-placeholder);
  cursor: default;
}

.tracking-cell.is-disabled:hover {
  border-color: transparent;
}
</style>
