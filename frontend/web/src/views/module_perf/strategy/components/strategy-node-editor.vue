<!--
  战略三表维护弹窗：战略主题 / 一级策略 / 二级策略的新增与编辑。
  战略三表此前只有展示入口（导航P2「零后台维护入口」缺陷），本组件由战略地图页触发。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="dialogTitle"
    width="760px"
    :form-mode="mode === 'create' ? 'create' : 'update'"
    :confirm-loading="saving"
    @cancel="visible = false"
    @close="visible = false"
    @confirm="handleSubmit"
  >
    <FaForm
      ref="formRef"
      v-model="formData"
      :items="formItems"
      :rules="formRules"
      label-suffix=":"
      :label-width="150"
      label-position="right"
      :span="12"
      :gutter="16"
      :show-reset="false"
      :show-submit="false"
    />
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyNodeEditor" });

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyL1,
  type PerfStrategyL1Save,
  type PerfStrategyL2,
  type PerfStrategyL2Save,
  type PerfStrategyNode,
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategySave,
} from "@/api/module_perf/strategy";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { ElMessage } from "element-plus";
import { useStrategyFieldLabels } from "./strategy-labels";

type EditorLevel = "strategy" | "level1" | "level2";
type EditorMode = "create" | "edit";
type RecordNode = PerfStrategyNode | PerfStrategyL1 | PerfStrategyL2;

interface EditorParams {
  level: EditorLevel;
  mode: EditorMode;
  record?: RecordNode | null;
  parentId?: number | null;
}

interface EditorForm {
  name?: string;
  theme?: string;
  overview?: string;
  annual_target?: string;
  q1_target?: string;
  q2_target?: string;
  q3_target?: string;
  q4_target?: string;
  overall_progress?: PerfStrategyProgressGrade;
  risk_status?: PerfStrategyRiskStatus;
  measurement_dimension?: string;
  host_dept_ids?: number[];
  contract_dept_ids?: number[];
}

const emit = defineEmits<{ saved: [] }>();
const props = defineProps<{ deptOptions: PerfStrategyDeptOption[] }>();

const { t } = useI18n();
const labels = useStrategyFieldLabels();

const PROGRESS_OPTIONS = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
].map((value) => ({
  value,
  label: t(`module_perf.strategy.status.${value}`),
}));
const RISK_OPTIONS = ["normal", "attention", "warning", "risk", "severe", "closed"].map(
  (value) => ({ value, label: t(`module_perf.strategy.risk.${value}`) })
);

const visible = ref(false);
const saving = ref(false);
const level = ref<EditorLevel>("strategy");
const mode = ref<EditorMode>("create");
const record = ref<RecordNode | null>(null);
const parentId = ref<number | null>(null);
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formData = ref<EditorForm>({});

const levelLabel = computed(() => {
  const key =
    level.value === "strategy" ? "strategy" : level.value === "level1" ? "level1" : "level2";
  return t(`module_perf.strategy.level.${key}`);
});

const dialogTitle = computed(() => {
  const action = mode.value === "create" ? labels.value.createTitle : labels.value.editTitle;
  return `${levelLabel.value} · ${action}`;
});

const formRules = computed(() => ({
  name: [{ required: true, message: labels.value.name, trigger: "blur" }],
}));

const formItems = computed<FormItem[]>(() => {
  const deptSelect = (key: string, label: string): FormItem => ({
    key,
    label,
    type: "select",
    span: 24,
    props: {
      options: props.deptOptions,
      multiple: true,
      filterable: true,
      collapseTags: true,
      collapseTagsTooltip: true,
    },
  });
  const quarterItems: FormItem[] = (["q1", "q2", "q3", "q4"] as const).map((quarter) => ({
    key: `${quarter}_target`,
    label: `${labels.value.qTarget} ${quarter.toUpperCase()}`,
    type: "textarea",
    span: 12,
    props: { rows: 2, maxlength: 5000 },
  }));

  if (level.value === "strategy") {
    return [
      { key: "name", label: labels.value.name, type: "input", span: 12, props: { maxlength: 200 } },
      {
        key: "theme",
        label: labels.value.theme,
        type: "input",
        span: 12,
        props: { maxlength: 200 },
      },
      {
        key: "overview",
        label: t("module_perf.strategy.map.overview"),
        type: "textarea",
        span: 24,
        props: { rows: 3, maxlength: 5000 },
      },
    ];
  }
  if (level.value === "level1") {
    return [
      { key: "name", label: labels.value.name, type: "input", span: 24, props: { maxlength: 500 } },
      {
        key: "annual_target",
        label: t("module_perf.strategy.map.annualTarget"),
        type: "textarea",
        span: 24,
        props: { rows: 2, maxlength: 5000 },
      },
      ...quarterItems,
      {
        key: "overall_progress",
        label: t("module_perf.strategy.dashboard.overallProgress"),
        type: "select",
        span: 12,
        props: { options: PROGRESS_OPTIONS },
      },
      {
        key: "risk_status",
        label: t("module_perf.strategy.map.riskFilter"),
        type: "select",
        span: 12,
        props: { options: RISK_OPTIONS },
      },
    ];
  }
  return [
    { key: "name", label: labels.value.name, type: "input", span: 24, props: { maxlength: 500 } },
    {
      key: "measurement_dimension",
      label: t("module_perf.strategy.dashboard.dimension"),
      type: "input",
      span: 24,
      props: { maxlength: 200 },
    },
    {
      key: "annual_target",
      label: t("module_perf.strategy.map.annualTarget"),
      type: "textarea",
      span: 24,
      props: { rows: 2, maxlength: 5000 },
    },
    ...quarterItems,
    deptSelect("host_dept_ids", labels.value.hostDepts),
    deptSelect("contract_dept_ids", labels.value.contractDepts),
  ];
});

function open(params: EditorParams) {
  level.value = params.level;
  mode.value = params.mode;
  record.value = params.record ?? null;
  parentId.value = params.parentId ?? null;
  formData.value = buildForm(params);
  visible.value = true;
}

function buildForm(params: EditorParams): EditorForm {
  const row = (params.record ?? {}) as Record<string, any>;
  const depts = (row.depts ?? []) as { dept_id: number; relation: string }[];
  return {
    name: row.name ?? undefined,
    theme: row.theme ?? undefined,
    overview: row.overview ?? undefined,
    annual_target: row.annual_target ?? undefined,
    q1_target: row.q1_target ?? undefined,
    q2_target: row.q2_target ?? undefined,
    q3_target: row.q3_target ?? undefined,
    q4_target: row.q4_target ?? undefined,
    overall_progress: row.overall_progress ?? "not_started",
    risk_status: row.risk_status ?? "normal",
    measurement_dimension: row.measurement_dimension ?? undefined,
    host_dept_ids: depts.filter((item) => item.relation === "host").map((item) => item.dept_id),
    contract_dept_ids: depts
      .filter((item) => item.relation === "contract")
      .map((item) => item.dept_id),
  };
}

async function handleSubmit() {
  const form = formRef.value;
  const valid = await (form?.validate?.() ?? Promise.resolve(false)).catch(() => false);
  if (!valid) return;
  saving.value = true;
  try {
    if (level.value === "strategy") {
      const payload = formData.value as PerfStrategySave;
      if (mode.value === "create") await PerfStrategyAPI.createStrategy(payload);
      else await PerfStrategyAPI.updateStrategy(Number(record.value?.id), payload);
    } else if (level.value === "level1") {
      const payload: PerfStrategyL1Save = {
        ...formData.value,
        strategy_id: mode.value === "create" ? Number(parentId.value) : undefined,
      };
      if (mode.value === "create") await PerfStrategyAPI.createL1(payload);
      else await PerfStrategyAPI.updateL1(Number(record.value?.id), payload);
    } else {
      const payload: PerfStrategyL2Save = {
        ...formData.value,
        level1_id: mode.value === "create" ? Number(parentId.value) : undefined,
      };
      if (mode.value === "create") await PerfStrategyAPI.createL2(payload);
      else await PerfStrategyAPI.updateL2(Number(record.value?.id), payload);
    }
    ElMessage.success(labels.value.saveSuccess);
    visible.value = false;
    emit("saved");
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>
