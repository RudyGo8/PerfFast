<!--
  更新进展弹窗（P4.3 1211 文档）：顶部只读回显主数据，下面只编辑本季度结果。
  风险状态为关注/预警/风险/严重时，风险应对说明必填；保存走既有 UPSERT 接口。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="t('module_perf.strategy.tracking.updateTitle')"
    width="640px"
    append-to-body
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div v-if="row" class="update-form">
      <dl class="update-form__readonly">
        <div>
          <dt>{{ t("module_perf.strategy.tracking.objective") }}</dt>
          <dd>{{ row.strategy_l1_name }}</dd>
        </div>
        <div>
          <dt>{{ t("module_perf.strategy.tracking.strategy") }}</dt>
          <dd>{{ row.strategy_name || "—" }}</dd>
        </div>
        <div>
          <dt>{{ t("module_perf.strategy.tracking.owner") }}</dt>
          <dd>{{ row.owner_name || "—" }}</dd>
        </div>
        <div>
          <dt>{{ t("module_perf.strategy.tracking.annualTarget") }}</dt>
          <dd>{{ row.strategy_target || "—" }}</dd>
        </div>
        <div class="is-wide">
          <dt>{{ t("module_perf.strategy.tracking.quarterlyTarget") }}</dt>
          <dd>{{ row.quarterly_target || "—" }}</dd>
        </div>
      </dl>

      <ElForm label-position="top" class="update-form__form">
        <ElFormItem :label="t('module_perf.strategy.tracking.quarterlyActual')">
          <ElInput
            v-model="form.quarterly_actual"
            type="textarea"
            :rows="3"
            maxlength="5000"
            show-word-limit
            :placeholder="t('module_perf.strategy.tracking.actualPlaceholder')"
          />
        </ElFormItem>
        <div class="update-form__grid">
          <ElFormItem :label="t('module_perf.strategy.tracking.progressPercent')">
            <ElInputNumber
              v-model="form.progress_percent"
              :min="0"
              :max="100"
              :step="5"
              controls-position="right"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.strategy.tracking.progressGrade')">
            <ElSelect v-model="form.progress_grade" class="w-full" @change="onGradeChange">
              <ElOption
                v-for="item in gradeOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </ElFormItem>
          <ElFormItem :label="t('module_perf.strategy.tracking.riskEvaluation')">
            <ElSelect v-model="form.risk_status" class="w-full">
              <ElOption
                v-for="item in riskOptions"
                :key="item.value"
                :label="item.label"
                :value="item.value"
              />
            </ElSelect>
          </ElFormItem>
        </div>
        <ElFormItem
          :label="t('module_perf.strategy.tracking.riskDescription')"
          :required="riskRequired"
        >
          <ElInput
            v-model="form.risk_description"
            type="textarea"
            :rows="2"
            maxlength="5000"
            :placeholder="t('module_perf.strategy.tracking.riskPlaceholder')"
          />
          <p v-if="riskRequired" class="update-form__hint">
            {{ t("module_perf.strategy.tracking.riskMitigationRequired") }}
          </p>
        </ElFormItem>
      </ElForm>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">
        {{ t("common.confirm") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { computed, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElMessage } from "element-plus";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";

defineOptions({ name: "PerfStrategyTrackingDialog" });

const props = defineProps<{
  period: string;
  quarter: PerfTrackingQuarter | "";
}>();

const emit = defineEmits<{ saved: [] }>();

const { t } = useI18n();
const visible = ref(false);
const saving = ref(false);
const row = ref<PerfStrategyTrackingItem | null>(null);
const form = reactive({
  quarterly_actual: "",
  progress_percent: 0,
  progress_grade: "not_started" as PerfStrategyProgressGrade,
  risk_status: "normal" as PerfStrategyRiskStatus,
  risk_description: "",
});

const GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
const RISKS: PerfStrategyRiskStatus[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];
/** 与后端 PROGRESS_GRADE_PERCENT 对齐：改档位时同步百分比，用户仍可单独改。 */
const GRADE_PERCENT: Record<PerfStrategyProgressGrade, number> = {
  not_started: 0,
  planning: 15,
  mid_execution: 35,
  steady_progress: 60,
  final_stage: 85,
  completed: 100,
  exceeded: 100,
};
const RISKY = new Set<PerfStrategyRiskStatus>(["attention", "warning", "risk", "severe"]);

const gradeOptions = computed(() =>
  GRADES.map((value) => ({
    value,
    label: t(`module_perf.strategy.status.${value}`),
  }))
);
const riskOptions = computed(() =>
  RISKS.map((value) => ({ value, label: t(`module_perf.strategy.risk.${value}`) }))
);
const riskRequired = computed(() => RISKY.has(form.risk_status));

function open(target: PerfStrategyTrackingItem) {
  row.value = target;
  form.quarterly_actual = target.quarterly_actual ?? "";
  form.progress_percent = Math.min(100, Math.max(0, target.progress_percent ?? 0));
  form.progress_grade = target.progress_grade;
  form.risk_status = target.risk_status;
  form.risk_description = target.risk_description ?? "";
  visible.value = true;
}

function onGradeChange(value: PerfStrategyProgressGrade) {
  form.progress_percent = Math.min(100, GRADE_PERCENT[value] ?? form.progress_percent);
}

async function submit() {
  const current = row.value;
  if (!current || !props.period || !props.quarter) return;
  if (riskRequired.value && !form.risk_description.trim()) {
    ElMessage.warning(t("module_perf.strategy.tracking.riskMitigationRequired"));
    return;
  }
  saving.value = true;
  try {
    await PerfStrategyAPI.saveTracking([
      {
        expected_revision: current.revision ?? 0,
        strategy_l1_id: current.strategy_l1_id,
        period: props.period,
        quarter: props.quarter,
        quarterly_target: current.quarterly_target ?? undefined,
        quarterly_actual: form.quarterly_actual,
        progress_grade: form.progress_grade,
        progress_percent: form.progress_percent,
        risk_status: form.risk_status,
        risk_description: form.risk_description,
        milestone_note: current.milestone_note ?? undefined,
        dept_id: current.dept_id ?? undefined,
        dept_name: current.dept_name ?? undefined,
      },
    ]);
    ElMessage.success(t("module_perf.strategy.tracking.saved", { count: 1 }));
    visible.value = false;
    emit("saved");
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.update-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
}

.update-form__readonly {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px 16px;
  padding: 12px 14px;
  margin: 0;
  font-size: var(--font-size-data);
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.update-form__readonly div {
  min-width: 0;
}

.update-form__readonly .is-wide {
  grid-column: 1 / -1;
}

.update-form__readonly dt {
  color: var(--el-text-color-secondary);
}

.update-form__readonly dd {
  margin: 2px 0 0;
  line-height: 1.5;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.update-form__grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 0 12px;
}

.update-form__form :deep(.el-form-item) {
  margin-bottom: 14px;
}

.update-form__hint {
  margin: 4px 0 0;
  font-size: var(--font-size-caption);
  color: var(--el-color-warning);
}
</style>
