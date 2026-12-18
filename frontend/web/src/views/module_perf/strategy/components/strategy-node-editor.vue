<!--
  战略三表维护弹窗：战略主题 / 一级策略 / 二级策略的新增与编辑。
  由战略地图与策略管理页共用；人员与指标选项在首次打开时按角色权限加载，加载失败不阻断其它字段。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="dialogTitle"
    width="880px"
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
      scrollbar
    />
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyNodeEditor" });

import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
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
  type PerfStrategyUserOption,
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
  /** 直接上级：一级策略为所属战略，二级策略为上级一级策略 */
  parentId?: number | null;
  /** 二级策略独立新增时预填的所属战略（来自左侧树选中的战略） */
  strategyId?: number | null;
  /** 当前维护年度：战略新增默认年度与上级映射选项 */
  year?: number | null;
}

interface EditorForm {
  /** 一级策略所属战略；二级策略仅用于筛选上级一级策略 */
  strategy_id?: number;
  /** 二级策略所属一级策略 */
  level1_id?: number;
  code?: string;
  name?: string;
  theme?: string;
  overview?: string;
  year?: number;
  leader_id?: number;
  owner_id?: number;
  sort_order?: number;
  index_id?: number;
  measurement_dimension?: string;
  annual_target?: string;
  q1_target?: string;
  q2_target?: string;
  q3_target?: string;
  q4_target?: string;
  q1_progress_desc?: string;
  q2_progress_desc?: string;
  q3_progress_desc?: string;
  q4_progress_desc?: string;
  overall_progress?: PerfStrategyProgressGrade;
  risk_status?: PerfStrategyRiskStatus;
  status?: "active" | "inactive";
  host_dept_ids?: number[];
  contract_dept_ids?: number[];
}

const emit = defineEmits<{ saved: [] }>();
const props = defineProps<{ deptOptions: PerfStrategyDeptOption[] }>();

const { t } = useI18n();
const labels = useStrategyFieldLabels();
const QUARTERS = ["q1", "q2", "q3", "q4"] as const;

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
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formData = ref<EditorForm>({});

const userOptions = ref<PerfStrategyUserOption[]>([]);
const indexOptions = ref<PerfIndexItem[]>([]);
const usersLoading = ref(false);
const indexesLoading = ref(false);
let usersLoaded = false;
let indexesLoaded = false;
/** 当前年度完整战略 / 一级策略（上级映射下拉，不受列表筛选影响） */
const parentTree = ref<PerfStrategyNode[]>([]);

const levelLabel = computed(() => {
  const key =
    level.value === "strategy" ? "strategy" : level.value === "level1" ? "level1" : "level2";
  return t(`module_perf.strategy.level.${key}`);
});

const dialogTitle = computed(() => {
  const action = mode.value === "create" ? labels.value.createTitle : labels.value.editTitle;
  return `${levelLabel.value} · ${action}`;
});

const formRules = computed(() => {
  const rules: Record<string, { required: boolean; message: string; trigger: string }[]> = {
    name: [
      {
        required: true,
        message: t("module_perf.strategy.manage.nameRequired"),
        trigger: "blur",
      },
    ],
  };
  if (level.value !== "strategy") {
    rules.strategy_id = [
      {
        required: true,
        message: t("module_perf.strategy.manage.strategyRequired"),
        trigger: "change",
      },
    ];
  }
  if (level.value === "level2") {
    rules.level1_id = [
      {
        required: true,
        message: t("module_perf.strategy.manage.level1Required"),
        trigger: "change",
      },
    ];
  }
  return rules;
});

const optionLabel = (item: { name: string; code?: string | null }) =>
  item.code ? `${item.name}（${item.code}）` : item.name;

const strategySelectOptions = computed(() =>
  parentTree.value.flatMap((item) =>
    item.id == null ? [] : [{ value: item.id, label: optionLabel(item) }]
  )
);
const level1SelectOptions = computed(() => {
  const strategy = parentTree.value.find((item) => item.id === formData.value.strategy_id);
  return (strategy?.children ?? []).flatMap((item) =>
    item.id == null ? [] : [{ value: item.id, label: optionLabel(item) }]
  );
});

const userSelectOptions = computed(() =>
  userOptions.value.map((item) => ({
    value: item.value,
    label: item.dept_name ? `${item.label}（${item.dept_name}）` : item.label,
  }))
);
const indexSelectOptions = computed(() =>
  indexOptions.value.map((item) => ({
    value: item.id,
    label: item.code ? `${item.name}（${item.code}）` : item.name,
  }))
);

const formItems = computed<FormItem[]>(() => {
  const userSelect = (key: string, label: string): FormItem => ({
    key,
    label,
    type: "select",
    span: 12,
    props: {
      options: userSelectOptions.value,
      clearable: true,
      filterable: true,
      loading: usersLoading.value,
      placeholder: t("module_perf.strategy.manage.selectPlaceholder"),
    },
  });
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
      placeholder: t("module_perf.strategy.manage.selectPlaceholder"),
    },
  });
  const annualTargetItem: FormItem = {
    key: "annual_target",
    label: t("module_perf.strategy.manage.annualTarget"),
    type: "textarea",
    span: 24,
    props: { rows: 2, maxlength: 5000 },
  };
  const quarterTargetItems: FormItem[] = QUARTERS.map((quarter) => ({
    key: `${quarter}_target`,
    label: `${labels.value.qTarget} ${quarter.toUpperCase()}`,
    type: "textarea",
    span: 12,
    props: { rows: 2, maxlength: 5000 },
  }));
  const sortItem: FormItem = {
    key: "sort_order",
    label: t("module_perf.strategy.manage.sortOrder"),
    type: "number",
    span: 12,
    props: { min: 0, controlsPosition: "right" },
  };
  const statusItem: FormItem = {
    key: "status",
    label: t("module_perf.strategy.manage.status"),
    type: "select",
    span: 12,
    props: {
      options: [
        { value: "active", label: t("module_perf.strategy.manage.statusActive") },
        { value: "inactive", label: t("module_perf.strategy.manage.statusInactive") },
      ],
    },
  };
  const codeItem: FormItem = {
    key: "code",
    label: t("module_perf.strategy.management.code"),
    type: "input",
    span: 12,
    props: {
      maxlength: 50,
      placeholder:
        mode.value === "create"
          ? t("module_perf.strategy.management.codeAuto")
          : t("module_perf.strategy.manage.namePlaceholder"),
    },
  };
  const nameItem = (maxlength: number): FormItem => ({
    key: "name",
    label: labels.value.name,
    type: "input",
    span: 12,
    props: {
      maxlength,
      placeholder: t("module_perf.strategy.manage.namePlaceholder"),
    },
  });
  const strategyItem: FormItem = {
    key: "strategy_id",
    label: t("module_perf.strategy.manage.strategy"),
    type: "select",
    span: 12,
    props: {
      options: strategySelectOptions.value,
      filterable: true,
      placeholder: t("module_perf.strategy.manage.selectPlaceholder"),
      onChange: (value: number) => {
        if (level.value !== "level2") return;
        const children = parentTree.value.find((item) => item.id === value)?.children ?? [];
        if (!children.some((item) => item.id === formData.value.level1_id)) {
          formData.value.level1_id = undefined;
        }
      },
    },
  };
  const level1Item: FormItem = {
    key: "level1_id",
    label: t("module_perf.strategy.manage.parentLevel1"),
    type: "select",
    span: 12,
    props: {
      options: level1SelectOptions.value,
      filterable: true,
      disabled: formData.value.strategy_id == null,
      placeholder: t("module_perf.strategy.manage.selectPlaceholder"),
    },
  };

  if (level.value === "strategy") {
    return [
      nameItem(200),
      codeItem,
      {
        key: "year",
        label: t("module_perf.strategy.manage.year"),
        type: "number",
        span: 12,
        props: {
          min: 1000,
          max: 9999,
          controlsPosition: "right",
          disabled: mode.value === "edit",
        },
      },
      {
        key: "theme",
        label: labels.value.theme,
        type: "input",
        span: 12,
        props: { maxlength: 200 },
      },
      userSelect("leader_id", t("module_perf.strategy.manage.leader")),
      sortItem,
      statusItem,
      {
        key: "overview",
        label: t("module_perf.strategy.manage.overview"),
        type: "textarea",
        span: 24,
        props: { rows: 3, maxlength: 5000 },
      },
    ];
  }
  if (level.value === "level1") {
    return [
      strategyItem,
      nameItem(500),
      codeItem,
      {
        key: "measurement_dimension",
        label: t("module_perf.strategy.manage.dimension"),
        type: "textarea",
        span: 24,
        props: { rows: 2, maxlength: 5000 },
      },
      annualTargetItem,
      ...quarterTargetItems,
      ...QUARTERS.map(
        (quarter): FormItem => ({
          key: `${quarter}_progress_desc`,
          label: t("module_perf.strategy.manage.quarterProgress", {
            quarter: quarter.toUpperCase(),
          }),
          type: "textarea",
          span: 12,
          props: { rows: 2, maxlength: 5000 },
        })
      ),
      {
        key: "overall_progress",
        label: t("module_perf.strategy.dashboard.overallProgress"),
        type: "select",
        span: 12,
        props: { options: PROGRESS_OPTIONS },
      },
      {
        key: "risk_status",
        label: t("module_perf.strategy.manage.risk"),
        type: "select",
        span: 12,
        props: { options: RISK_OPTIONS },
      },
      userSelect("owner_id", t("module_perf.strategy.manage.level1Owner")),
      userSelect("leader_id", t("module_perf.strategy.manage.level1Leader")),
      sortItem,
      statusItem,
    ];
  }
  return [
    strategyItem,
    level1Item,
    nameItem(500),
    codeItem,
    {
      key: "index_id",
      label: t("module_perf.strategy.manage.index"),
      type: "select",
      span: 24,
      props: {
        options: indexSelectOptions.value,
        clearable: true,
        filterable: true,
        loading: indexesLoading.value,
        placeholder: t("module_perf.strategy.manage.indexNone"),
      },
    },
    {
      key: "measurement_dimension",
      label: t("module_perf.strategy.manage.dimension"),
      type: "input",
      span: 24,
      props: { maxlength: 200 },
    },
    annualTargetItem,
    ...quarterTargetItems,
    deptSelect("host_dept_ids", labels.value.hostDepts),
    deptSelect("contract_dept_ids", labels.value.contractDepts),
    sortItem,
    statusItem,
  ];
});

async function ensureUsers() {
  if (usersLoaded || usersLoading.value) return;
  usersLoading.value = true;
  try {
    const res = await PerfStrategyAPI.getUserOptions();
    userOptions.value = res.data.data;
    usersLoaded = true;
  } catch {
    // 无权限或加载失败时保留空选项，不阻断其它字段
  } finally {
    usersLoading.value = false;
  }
}

async function ensureIndexes() {
  if (indexesLoaded || indexesLoading.value) return;
  indexesLoading.value = true;
  try {
    // 二级策略只能绑定生效中的「战略指标」，与后端 _validate_strategy_index 同口径
    const res = await PerfIndexAPI.listIndex({
      index_type: "战略指标",
      usable: true,
      page_no: 1,
      page_size: 100,
    });
    indexOptions.value = res.data.data.items;
    indexesLoaded = true;
  } catch {
    // 无指标查询权限时保留空选项
  } finally {
    indexesLoading.value = false;
  }
}

async function loadParentTree(year?: number | null) {
  try {
    const res = await PerfStrategyAPI.getTree({
      year: year ?? undefined,
      level: "strategy_level1",
      include_inactive: true,
    });
    parentTree.value = res.data.data ?? [];
  } catch {
    parentTree.value = [];
  }
}

/** 由一级策略反查所属战略（上级映射下拉联动） */
function strategyOfLevel1(level1Id?: number | null) {
  if (level1Id == null) return undefined;
  return parentTree.value.find((item) =>
    (item.children ?? []).some((child) => child.id === level1Id)
  )?.id;
}

async function open(params: EditorParams) {
  level.value = params.level;
  mode.value = params.mode;
  record.value = params.record ?? null;
  if (params.level !== "strategy") {
    parentTree.value = [];
    await loadParentTree(params.year);
  }
  formData.value = buildForm(params);
  visible.value = true;
  if (params.level === "level2") void ensureIndexes();
  else void ensureUsers();
}

function buildForm(params: EditorParams): EditorForm {
  const row = (params.record ?? {}) as Record<string, any>;
  const depts = (row.depts ?? []) as { dept_id: number; relation: string }[];
  const isCreate = params.mode === "create";
  const strategyId =
    params.level === "level1"
      ? isCreate
        ? (params.parentId ?? undefined)
        : row.strategy_id
      : params.level === "level2"
        ? isCreate
          ? (params.strategyId ?? strategyOfLevel1(params.parentId))
          : strategyOfLevel1(row.level1_id)
        : undefined;
  const level1Id =
    params.level === "level2" ? (isCreate ? params.parentId : row.level1_id) : undefined;
  return {
    strategy_id: strategyId ?? undefined,
    level1_id: level1Id ?? undefined,
    code: row.code ?? undefined,
    name: row.name ?? undefined,
    theme: row.theme ?? undefined,
    overview: row.overview ?? undefined,
    year: params.level === "strategy" ? (row.year ?? params.year ?? undefined) : undefined,
    leader_id: row.leader_id ?? undefined,
    owner_id: row.owner_id ?? undefined,
    sort_order: row.sort_order ?? 0,
    index_id: row.index_id ?? undefined,
    measurement_dimension: row.measurement_dimension ?? undefined,
    annual_target: row.annual_target ?? undefined,
    q1_target: row.q1_target ?? undefined,
    q2_target: row.q2_target ?? undefined,
    q3_target: row.q3_target ?? undefined,
    q4_target: row.q4_target ?? undefined,
    q1_progress_desc: row.q1_progress_desc ?? undefined,
    q2_progress_desc: row.q2_progress_desc ?? undefined,
    q3_progress_desc: row.q3_progress_desc ?? undefined,
    q4_progress_desc: row.q4_progress_desc ?? undefined,
    overall_progress: row.overall_progress ?? "not_started",
    risk_status: row.risk_status ?? "normal",
    status: row.status === "inactive" ? "inactive" : "active",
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
        strategy_id: formData.value.strategy_id,
        owner_id: formData.value.owner_id ?? null,
        leader_id: formData.value.leader_id ?? null,
      };
      if (mode.value === "create") await PerfStrategyAPI.createL1(payload);
      else await PerfStrategyAPI.updateL1(Number(record.value?.id), payload);
    } else {
      const rest = { ...formData.value };
      delete rest.strategy_id;
      const payload: PerfStrategyL2Save = {
        ...rest,
        level1_id: rest.level1_id,
        index_id: rest.index_id ?? null,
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
