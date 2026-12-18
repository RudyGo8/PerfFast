<!--
  自主新增非库指标弹窗：目标制定与合约审核共用。

  6 项必填（类型/名称/定义与公式/属性/目标值/取数源），支持 AI 智能填充；
  保存后来源记为 manual，合约终审通过后自动沉淀至待确认指标库。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="t('module_perf.contractTarget.addTarget')"
    width="560px"
    append-to-body
    destroy-on-close
  >
    <PerfAiDraftAssist
      ref="assistRef"
      scene="contract"
      preview
      :title="t('module_perf.contractTarget.manualAiTitle')"
      :hint="t('module_perf.contractTarget.manualAiHint')"
      :placeholder="t('module_perf.contractTarget.manualAiPlaceholder')"
      :generate-label="t('module_perf.contractTarget.manualAiGenerate')"
      :values="form"
      :initial-values="initialValues"
      :fields="aiFields"
      :generate="generateDraft"
      @adopt="applyAiField"
      @undo="applyAiField"
    />
    <ElForm ref="formRef" :model="form" :rules="rules" label-width="96px" @submit.prevent>
      <ElFormItem :label="t('module_perf.contractTarget.col.type')" prop="index_type">
        <ElSelect v-model="form.index_type" class="w-full">
          <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
        </ElSelect>
      </ElFormItem>
      <ElFormItem :label="t('module_perf.contractTarget.col.index')" prop="index_name">
        <ElInput v-model="form.index_name" maxlength="100" clearable />
      </ElFormItem>
      <ElFormItem :label="t('module_perf.contractTarget.col.dimension')" prop="measure_dimension">
        <ElInput v-model="form.measure_dimension" type="textarea" :rows="2" maxlength="500" />
      </ElFormItem>
      <ElFormItem :label="t('module_perf.contractTarget.col.attribute')" prop="attribute">
        <ElSelect v-model="form.attribute" class="w-full">
          <ElOption
            v-for="value in ATTRIBUTE_VALUES"
            :key="value"
            :label="t(`module_perf.contractTarget.attribute.${value}`)"
            :value="value"
          />
        </ElSelect>
      </ElFormItem>
      <ElFormItem :label="t('module_perf.contractTarget.col.target')" prop="annual_target">
        <ElInput v-model="form.annual_target" maxlength="200" clearable />
      </ElFormItem>
      <ElFormItem :label="t('module_perf.contractTarget.col.dataSource')" prop="data_source_dept">
        <ElSelect
          v-model="form.data_source_dept"
          class="w-full"
          filterable
          allow-create
          clearable
          :placeholder="t('module_perf.contractTarget.dataSourcePlaceholder')"
        >
          <ElOption
            v-for="item in sourceDeptOptions"
            :key="item.value"
            :label="item.label"
            :value="item.value"
          />
        </ElSelect>
      </ElFormItem>
    </ElForm>
    <div class="text-xs text-(--el-text-color-secondary)">
      {{ t("module_perf.contractTarget.manualHint") }}
    </div>
    <template #footer>
      <ElButton @click="visible = false">{{ t("module_perf.contractTarget.cancel") }}</ElButton>
      <ElButton type="primary" @click="confirmManual">{{
        t("module_perf.contractTarget.confirm")
      }}</ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractTargetManualDialog", inheritAttrs: false });

import { computed, nextTick, ref, watch } from "vue";
import type { FormInstance, FormRules } from "element-plus";
import PerfAiDraftAssist from "@/views/module_perf/components/ai-draft-assist.vue";
import type {
  AiDraftAssistField,
  AiDraftAssistResult,
} from "@/views/module_perf/components/ai-draft-assist";
import PerfContractAiAPI from "@/api/module_perf/contract-ai";
import type { PerfContractTargetItem } from "@/api/module_perf/contract";
import { attributes, type ManualTargetForm } from "./advisor";

const props = withDefaults(
  defineProps<{
    typeOptions: string[];
    sourceDeptOptions: Array<{ label: string; value: string }>;
    contractId?: number;
    deptId?: number;
    periodId?: number;
    /** 当前指标行：作为 AI 填充的上下文（指标名称去重、分类缺口与权重合计） */
    targets?: PerfContractTargetItem[];
  }>(),
  { targets: () => [] }
);

const emit = defineEmits<{
  confirm: [form: ManualTargetForm];
}>();

const { t } = useI18n();
const visible = defineModel<boolean>({ default: false });
const ATTRIBUTE_VALUES = attributes;
const formRef = ref<FormInstance | null>(null);
const assistRef = ref<InstanceType<typeof PerfAiDraftAssist> | null>(null);
const initialValues = ref<Record<string, unknown>>({});

const emptyForm = (): ManualTargetForm => ({
  index_type: "",
  index_name: "",
  measure_dimension: "",
  attribute: "权重指标",
  annual_target: "",
  data_source_dept: "",
});
const form = ref<ManualTargetForm>(emptyForm());

const rules = computed<FormRules>(() => {
  const required = {
    type: "string" as const,
    required: true,
    whitespace: true,
    message: t("module_perf.contractTarget.fieldRequired"),
    trigger: ["change", "blur"],
  };
  return {
    index_type: [required],
    index_name: [required],
    measure_dimension: [required],
    attribute: [required],
    annual_target: [required],
    data_source_dept: [required],
  };
});

const aiFields = computed<AiDraftAssistField[]>(() => [
  { key: "index_type", label: t("module_perf.contractTarget.col.type") },
  { key: "index_name", label: t("module_perf.contractTarget.col.index") },
  { key: "measure_dimension", label: t("module_perf.contractTarget.col.dimension") },
  {
    key: "attribute",
    label: t("module_perf.contractTarget.col.attribute"),
    format: (value) => t(`module_perf.contractTarget.attribute.${String(value)}`),
  },
  { key: "annual_target", label: t("module_perf.contractTarget.col.target") },
  { key: "data_source_dept", label: t("module_perf.contractTarget.col.dataSource") },
]);

const aiTargets = computed(() =>
  props.targets.map((row, index) => ({
    seq: index + 1,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: row.index_name ?? "",
    index_type: row.index_type ?? "",
    attribute: row.attribute ?? "",
    measure_dimension: row.measure_dimension ?? "",
    annual_target: row.annual_target ?? "",
    weight: row.weight == null ? "" : String(row.weight),
    cap_score: row.cap_score == null ? "" : String(row.cap_score),
    strategy_level2_id: row.strategy_level2_id ?? "",
    index_library_id: row.index_library_id ?? "",
    index_library_uuid: row.index_library_uuid ?? "",
    index_snapshot: row.index_snapshot ?? {},
  }))
);

watch(visible, (open) => {
  if (!open) return;
  form.value = emptyForm();
  form.value.index_type =
    props.typeOptions.length === 1 ? (props.typeOptions[0] ?? "") : "业务指标";
  initialValues.value = { ...form.value };
  void nextTick(() => assistRef.value?.reset());
});

function applyAiField(key: string, value: unknown): void {
  (form.value as unknown as Record<string, unknown>)[key] = value ?? "";
}

async function generateDraft(description: string): Promise<AiDraftAssistResult> {
  const res = await PerfContractAiAPI.fillDraft({
    description,
    dept_id: props.deptId,
    period_id: props.periodId,
    contract_id: props.contractId,
    targets: aiTargets.value,
    allowed_types: props.typeOptions,
  });
  return res.data.data;
}

async function confirmManual(): Promise<void> {
  const valid = await Promise.resolve(formRef.value?.validate()).catch(() => false);
  if (!valid) return;
  emit("confirm", { ...form.value });
  visible.value = false;
}
</script>
