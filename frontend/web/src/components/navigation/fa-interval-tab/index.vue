<template>
  <ElForm
    ref="formRef"
    :model="crontabValueObj"
    label-width="100px"
    label-suffix=":"
    :inline="true"
    class="interval-tab-form"
  >
    <ElFormItem :label="t('shared.navigation.interval.second')" prop="second" class="form-item">
      <ElSelect
        v-model="crontabValueObj.second"
        :placeholder="t('shared.navigation.interval.second')"
        clearable
      >
        <ElOption :label="t('shared.navigation.interval.everySecond')" value="*">*</ElOption>
        <ElOption
          v-for="second in seconds"
          :key="second"
          :label="second"
          :value="second.toString()"
        >
          {{ second }}
        </ElOption>
      </ElSelect>
    </ElFormItem>
    <ElFormItem :label="t('shared.navigation.interval.minute')" prop="min" class="form-item">
      <ElSelect
        v-model="crontabValueObj.min"
        :placeholder="t('shared.navigation.interval.minute')"
        clearable
      >
        <ElOption :label="t('shared.navigation.interval.everyMinute')" value="*">*</ElOption>
        <ElOption v-for="min in minutes" :key="min" :label="min" :value="min.toString()">
          {{ min }}
        </ElOption>
      </ElSelect>
    </ElFormItem>
    <ElFormItem :label="t('shared.navigation.interval.hour')" prop="hour" class="form-item">
      <ElSelect
        v-model="crontabValueObj.hour"
        :placeholder="t('shared.navigation.interval.hour')"
        clearable
      >
        <ElOption :label="t('shared.navigation.interval.everyHour')" value="*">*</ElOption>
        <ElOption v-for="hour in hours" :key="hour" :label="hour" :value="hour.toString()">
          {{ hour }}
        </ElOption>
      </ElSelect>
    </ElFormItem>
    <ElFormItem :label="t('shared.navigation.interval.day')" prop="day" class="form-item">
      <ElSelect
        v-model="crontabValueObj.day"
        :placeholder="t('shared.navigation.interval.day')"
        clearable
      >
        <ElOption :label="t('shared.navigation.interval.everyDay')" value="*">*</ElOption>
        <ElOption v-for="day in days" :key="day" :label="day" :value="day">{{ day }}</ElOption>
      </ElSelect>
    </ElFormItem>
    <ElFormItem :label="t('shared.navigation.interval.week')" prop="week" class="form-item">
      <ElSelect
        v-model="crontabValueObj.week"
        :placeholder="t('shared.navigation.interval.week')"
        clearable
      >
        <ElOption :label="t('shared.navigation.interval.everyWeek')" value="*">*</ElOption>
        <ElOption
          v-for="week in weekOptions"
          :key="week.value"
          :label="week.label"
          :value="week.value"
        >
          {{ week.label }}
        </ElOption>
      </ElSelect>
    </ElFormItem>

    <div class="form-actions">
      <ElButton @click="emit('cancel')">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" @click="handleConfirm">{{
        t("shared.navigation.interval.confirm")
      }}</ElButton>
    </div>
  </ElForm>
</template>

<script lang="ts" setup>
defineOptions({ name: "FaIntervalTab" });

const { t } = useI18n();

// 定义接口，增强类型安全
interface CrontabValue {
  second: string;
  min: string;
  hour: string;
  day: string;
  week: string;
}

interface WeekOption {
  value: string;
  label: string;
}

// 定义props
interface Props {
  cronValue?: string;
}

const props = withDefaults(defineProps<Props>(), {});

// 定义emits
interface Emits {
  (e: "confirm", value: string): void;
  (e: "cancel"): void;
}

const emit = defineEmits<Emits>();

const formRef = ref();

// 响应式数据
const crontabValueObj = ref<CrontabValue>({
  second: "*",
  min: "*",
  hour: "*",
  day: "*",
  week: "*",
});

// 常量定义，避免魔法数字
const MAX_SECONDS = 60;
const MAX_MINUTES = 60;
const MAX_HOURS = 24;
const MAX_DAYS = 31;

// 生成选择器选项
const seconds = ref(Array.from({ length: MAX_SECONDS }, (_, i) => i));
const minutes = ref(Array.from({ length: MAX_MINUTES }, (_, i) => i));
const hours = ref(Array.from({ length: MAX_HOURS }, (_, i) => i));
const days = ref(Array.from({ length: MAX_DAYS }, (_, i) => i + 1));
const weekOptions: WeekOption[] = [
  { value: "1", label: t("shared.navigation.interval.weekMon") },
  { value: "2", label: t("shared.navigation.interval.weekTue") },
  { value: "3", label: t("shared.navigation.interval.weekWed") },
  { value: "4", label: t("shared.navigation.interval.weekThu") },
  { value: "5", label: t("shared.navigation.interval.weekFri") },
  { value: "6", label: t("shared.navigation.interval.weekSat") },
  { value: "7", label: t("shared.navigation.interval.weekSun") },
];

// 初始化时设置cron值
onMounted(() => {
  if (props.cronValue) {
    setCron(props.cronValue);
  }
});

// 处理确认
const handleConfirm = () => {
  // 简单验证
  const obj = crontabValueObj.value;
  if (!obj.second || !obj.min || !obj.hour || !obj.day || !obj.week) {
    ElMessage.warning(t("shared.navigation.interval.msgIncomplete"));
    return;
  }

  const cronStr = `${obj.second} ${obj.min} ${obj.hour} ${obj.day} ${obj.week}`;
  emit("confirm", cronStr);
};

// 设置cron表达式的值
const setCron = (cronStr: string) => {
  if (!cronStr) return;
  const parts = cronStr.split(" ");
  if (parts.length !== 5) {
    ElMessage.warning(t("shared.navigation.interval.msgInvalidCron"));
    return;
  }

  const [second, min, hour, day, week] = parts;
  crontabValueObj.value = {
    second: second || "*",
    min: min || "*",
    hour: hour || "*",
    day: day || "*",
    week: week || "*",
  };
};

// 暴露方法给父组件
defineExpose({ setCron });
</script>

<style lang="scss" scoped>
.interval-tab-form {
  flex-wrap: wrap;
  gap: 16px 8px;
  width: 100%;
}

.form-item {
  width: calc(20% - 8px);
  min-width: 120px;
}

.form-actions {
  display: flex;
  gap: 8px;
  justify-content: flex-end;
  width: 100%;
  margin-top: 16px;
}

// 响应式调整
@media (width <= 768px) {
  .form-item {
    width: calc(33.33% - 8px);
  }
}

@media (width <= 480px) {
  .form-item {
    width: calc(50% - 8px);
  }
}
</style>
