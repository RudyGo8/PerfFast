<!--
  按需编辑单元格（目标制定 / 季度跟踪 / 完成情况录入 / 字段权限共用）：
  - 默认只展示文本，点击后才出现输入框/下拉，避免整表常驻输入框；
  - `editable=false` 时不可进入编辑，`locked=true` 额外显示锁图标（来源字段锁定）；
  - `dirty=true` 用浅底色提示「已修改未保存」；
  - 文本单元格：Enter 或失焦提交，Esc 取消；下拉单元格：选中即提交，失焦取消。
-->
<template>
  <div
    class="editable-cell group/cell relative -mx-1 flex min-h-7 items-center rounded px-1"
    :class="cellClass"
    :title="titleText"
    @click="startEdit"
  >
    <template v-if="editing">
      <ElSelect
        v-if="type === 'select'"
        ref="selectRef"
        v-model="draft"
        size="small"
        automatic-dropdown
        :placeholder="placeholder"
        @change="commit"
        @blur="cancel"
      >
        <ElOption
          v-for="item in options"
          :key="item.value"
          :label="item.label"
          :value="item.value"
        />
      </ElSelect>
      <ElInput
        v-else
        ref="inputRef"
        v-model="draft"
        size="small"
        :placeholder="placeholder"
        :maxlength="maxlength"
        @keyup.enter="commit"
        @keyup.esc="cancel"
        @blur="commit"
      />
    </template>
    <template v-else>
      <slot name="display" :value="valueText">
        <span class="truncate text-data" :class="textClass">{{ displayText }}</span>
      </slot>
      <ElIcon v-if="locked" class="ml-1 shrink-0 text-(--el-text-color-secondary)" :size="12">
        <Lock />
      </ElIcon>
    </template>
  </div>
</template>

<script setup lang="ts">
import { Lock } from "@element-plus/icons-vue";
import type { InputInstance, SelectInstance } from "element-plus";

defineOptions({ name: "PerfEditableCell" });

interface Props {
  modelValue?: string | number | null;
  /** 可进入编辑；false 时只展示 */
  editable?: boolean;
  /** 来源锁定：只展示并显示锁图标 */
  locked?: boolean;
  type?: "text" | "select";
  options?: Array<{ label: string; value: string }>;
  placeholder?: string;
  maxlength?: number;
  /** 展示后缀，如权重列的 % */
  suffix?: string;
  /** 已修改未保存 */
  dirty?: boolean;
  /** 锁定时悬停提示 */
  lockTip?: string;
}

const props = withDefaults(defineProps<Props>(), {
  modelValue: "",
  editable: false,
  locked: false,
  type: "text",
  options: () => [],
  placeholder: "",
  maxlength: undefined,
  suffix: "",
  dirty: false,
  lockTip: "",
});

const emit = defineEmits<{ "update:modelValue": [string]; commit: [] }>();

const editing = ref(false);
const draft = ref("");
const committed = ref(false);
const inputRef = ref<InputInstance>();
const selectRef = ref<SelectInstance>();

const valueText = computed(() => {
  const raw = props.modelValue;
  if (raw === null || raw === undefined) return "";
  return String(raw);
});

const displayText = computed(() => {
  if (!valueText.value) return "—";
  return props.suffix ? `${valueText.value}${props.suffix}` : valueText.value;
});

const titleText = computed(() => {
  if (props.locked && props.lockTip) return props.lockTip;
  return valueText.value || "";
});

const textClass = computed(() =>
  valueText.value ? "text-(--el-text-color-regular)" : "text-(--el-text-color-placeholder)"
);

const cellClass = computed(() => {
  if (props.dirty) return "bg-(--el-color-warning-light-9)";
  if (!props.editable) return "";
  return "cursor-text hover:bg-(--el-fill-color-light) hover:ring-1 hover:ring-(--el-border-color-lighter)";
});

function startEdit() {
  if (!props.editable || editing.value) return;
  draft.value = valueText.value;
  committed.value = false;
  editing.value = true;
  nextTick(() => {
    if (props.type === "select") selectRef.value?.focus();
    else inputRef.value?.focus();
  });
}

function commit() {
  if (!editing.value) return;
  committed.value = true;
  editing.value = false;
  const next = draft.value ?? "";
  if (next !== valueText.value) {
    emit("update:modelValue", next);
    emit("commit");
  }
}

function cancel() {
  if (!editing.value) return;
  if (committed.value) {
    committed.value = false;
    return;
  }
  editing.value = false;
}
</script>
