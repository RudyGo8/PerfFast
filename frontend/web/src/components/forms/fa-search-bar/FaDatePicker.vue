<!-- 封装日期选择器，支持所有 ElDatePicker 类型，带快捷选项 -->
<template>
  <div class="custom-date-picker">
    <ElDatePicker
      :model-value="modelValue"
      :type="pickerType"
      :format="pickerFormat"
      :value-format="pickerFormat"
      :range-separator="rangeSeparator"
      :start-placeholder="startPlaceholder"
      :end-placeholder="endPlaceholder"
      :shortcuts="isRangeType ? shortcuts : undefined"
      v-bind="$attrs"
      @update:model-value="(val) => emit('update:model-value', val)"
    />
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { $t } from "@/locales";

type DatePickerType =
  | "year"
  | "month"
  | "date"
  | "dates"
  | "week"
  | "datetime"
  | "datetimerange"
  | "daterange"
  | "monthrange";

defineOptions({ name: "FaDatePicker" });

const { t } = useI18n();

interface Props {
  modelValue?: any;
  type?: DatePickerType;
  format?: string;
  rangeSeparator?: string;
  startPlaceholder?: string;
  endPlaceholder?: string;
}

const props = withDefaults(defineProps<Props>(), {
  type: "datetimerange",
  rangeSeparator: $t("shared.forms.rangeTo"),
  startPlaceholder: $t("shared.forms.startDate"),
  endPlaceholder: $t("shared.forms.endDate"),
});

interface Emits {
  (e: "update:model-value", value: any): void;
}

const emit = defineEmits<Emits>();

/** 是否为范围选择模式 */
const isRangeType = computed(() => {
  return ["datetimerange", "daterange", "monthrange"].includes(props.type);
});

/** 根据 type 推导默认格式 */
const pickerFormat = computed(() => {
  if (props.format) return props.format;
  switch (props.type) {
    case "datetime":
    case "datetimerange":
      return "YYYY-MM-DD HH:mm:ss";
    case "date":
    case "daterange":
      return "YYYY-MM-DD";
    case "month":
    case "monthrange":
      return "YYYY-MM";
    case "year":
      return "YYYY";
    case "week":
      return "YYYY-wo";
    default:
      return "YYYY-MM-DD";
  }
});

const pickerType = computed(() => props.type);

/** 快捷选项（仅范围选择器展示） */
const shortcuts = [
  {
    text: t("shared.forms.shortcutLastDay"),
    value: () => {
      const end = new Date();
      const start = new Date();
      start.setTime(start.getTime() - 3600 * 1000 * 24);
      return [start, end];
    },
  },
  {
    text: t("shared.forms.shortcutLast3Days"),
    value: () => {
      const end = new Date();
      const start = new Date();
      start.setTime(start.getTime() - 3600 * 1000 * 24 * 3);
      return [start, end];
    },
  },
  {
    text: t("shared.forms.shortcutLastWeek"),
    value: () => {
      const end = new Date();
      const start = new Date();
      start.setTime(start.getTime() - 3600 * 1000 * 24 * 7);
      return [start, end];
    },
  },
  {
    text: t("shared.forms.shortcutLastMonth"),
    value: () => {
      const end = new Date();
      const start = new Date();
      start.setTime(start.getTime() - 3600 * 1000 * 24 * 30);
      return [start, end];
    },
  },
  {
    text: t("shared.forms.shortcutLast3Months"),
    value: () => {
      const end = new Date();
      const start = new Date();
      start.setTime(start.getTime() - 3600 * 1000 * 24 * 90);
      return [start, end];
    },
  },
];
</script>

<style lang="scss" scoped>
.custom-date-picker {
  width: 100%;
}
</style>
