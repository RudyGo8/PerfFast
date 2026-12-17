<!--
  更新季度进展弹窗（P4.3 1215 评审修改版）：
  顶部只读回显主数据；录入本季度达成情况、进度百分比（0–200%，自动匹配 7 态进度评价）、
  5 态风险状态评价；风险状态为进度风险 / 进度严重滞后 / 暂停推进时必填应对或暂停原因说明。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="title"
    width="640px"
    append-to-body
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div v-if="row" class="update-form">
      <dl class="update-form__readonly">
        <div class="is-full">
          <dt>{{ label("objective") }}：</dt>
          <dd>{{ row.strategy_l1_name }}</dd>
        </div>
        <div>
          <dt>{{ label("strategy") }}：</dt>
          <dd>{{ row.strategy_name || "—" }}</dd>
        </div>
        <div>
          <dt>{{ label("owner") }}：</dt>
          <dd>{{ row.owner_name || "—" }}</dd>
        </div>
        <div class="is-full">
          <dt>{{ label("annualTarget") }}：</dt>
          <dd>{{ row.strategy_target || "—" }}</dd>
        </div>
        <div class="is-full">
          <dt>{{ label("quarterlyTarget") }}（{{ quarterText }}）：</dt>
          <dd class="is-target">{{ row.quarterly_target || "—" }}</dd>
        </div>
      </dl>

      <FaForm
        :model-value="form"
        :items="formItems"
        label-position="top"
        :span="8"
        :gutter="12"
        :show-reset="false"
        :show-submit="false"
      >
        <template #progress_percent>
          <ElInputNumber
            :model-value="form.progress_percent"
            :min="0"
            :max="200"
            :controls="false"
            class="w-full"
            @update:model-value="onPercentInput"
          />
        </template>
      </FaForm>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" :loading="saving" @click="submit">
        {{ label("saveUpdate") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaForm, { type FormItem } from "@/components/forms/fa-form/index.vue";
import { computed, reactive, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElMessage } from "element-plus";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
  type PerfTrackingRiskStatus,
} from "@/api/module_perf/strategy";
import {
  TRACKING_PROGRESS_GRADES,
  TRACKING_RISK_STATUSES,
  TRACKING_RISKY_STATUSES,
  trackingGradeFromPercent,
} from "./strategy-labels";

defineOptions({ name: "PerfStrategyTrackingDialog" });

const props = defineProps<{
  period: string;
  quarter: PerfTrackingQuarter | "";
}>();

const emit = defineEmits<{ saved: [] }>();

const { t } = useI18n();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.tracking.${key}`, params ?? {});

const visible = ref(false);
const saving = ref(false);
const row = ref<PerfStrategyTrackingItem | null>(null);
const form = reactive({
  quarterly_actual: "",
  progress_percent: 0 as number | undefined,
  progress_grade: "not_started" as PerfStrategyProgressGrade,
  risk_status: "normal" as PerfTrackingRiskStatus,
  risk_description: "",
});

const quarterText = computed(() => (props.quarter ? props.quarter.toUpperCase() : "—"));
const title = computed(() =>
  label("updateTitle", {
    period: (props.period || "").replace(/年度$/, " 年度"),
    quarter: quarterText.value,
  })
);
const riskRequired = computed(() => TRACKING_RISKY_STATUSES.has(form.risk_status));
const formItems = computed<FormItem[]>(() => [
  {
    key: "quarterly_actual",
    label: `${label("quarterlyActual")} *`,
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 3,
      maxlength: 5000,
      placeholder: label("actualPlaceholder"),
    },
  },
  { key: "progress_percent", label: `${label("progressPercent")} *`, span: 5 },
  {
    key: "progress_grade",
    label: `${label("progressGrade")} *`,
    type: "select",
    span: 11,
    props: {
      options: TRACKING_PROGRESS_GRADES.map((value) => ({
        value,
        label: t(`module_perf.strategy.trackingProgressRange.${value}`),
      })),
    },
  },
  {
    key: "risk_status",
    label: `${label("riskEvaluation")} *`,
    type: "select",
    span: 8,
    props: {
      options: TRACKING_RISK_STATUSES.map((value) => ({
        value,
        label: t(`module_perf.strategy.trackingRisk.${value}`),
      })),
    },
  },
  {
    key: "risk_description",
    label: label("riskNote"),
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 2,
      maxlength: 5000,
      placeholder: label("riskPlaceholder"),
    },
  },
]);

function open(target: PerfStrategyTrackingItem) {
  row.value = target;
  form.quarterly_actual = target.quarterly_actual ?? "";
  form.progress_percent = Math.min(200, Math.max(0, target.progress_percent ?? 0));
  form.progress_grade = target.progress_grade;
  form.risk_status = target.risk_status;
  form.risk_description = target.risk_description ?? "";
  visible.value = true;
}

/** 录入百分比自动匹配推荐档位（手工仍可在下拉里微调）。 */
function onPercentInput(value: number | undefined) {
  form.progress_percent = value;
  if (value == null || Number.isNaN(Number(value))) return;
  form.progress_grade = trackingGradeFromPercent(Number(value));
}

async function submit() {
  const current = row.value;
  if (!current || !props.period || !props.quarter) return;
  if (!form.quarterly_actual.trim() || form.progress_percent == null) {
    ElMessage.warning(label("updateRequired"));
    return;
  }
  if (riskRequired.value && !form.risk_description.trim()) {
    ElMessage.warning(label("riskMitigationRequired"));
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
    ElMessage.success(
      label("updateSaved", { name: current.strategy_l1_name, quarter: quarterText.value })
    );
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
}

.update-form__readonly {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px var(--fa-card-gap);
  padding: 12px 14px;
  margin: 0 16px;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--fa-card-radius);
}

.update-form__readonly div {
  min-width: 0;
}

.update-form__readonly .is-full {
  grid-column: 1 / -1;
}

.update-form__readonly dt {
  display: inline;
  color: var(--el-text-color-secondary);
}

.update-form__readonly dd {
  display: inline;
  margin: 0;
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.update-form__readonly dd.is-target {
  color: var(--el-color-warning-dark-2);
}
</style>
