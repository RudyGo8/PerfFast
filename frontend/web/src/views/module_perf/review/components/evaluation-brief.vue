<!--
  P8.3 评价审核简报（按需生成，版本绑定缓存）。
  - 默认只做确定性统计与规则审查，不调用模型；
  - 开启 AI 风险分析时明确提示数据出境；AI 只补充风险描述，不改评分/审批；
  - 复用 P7 的缓存与规则协议，不新建一套审批状态。
-->
<template>
  <AgentDockDrawer
    :model-value="modelValue"
    :title="t('module_perf.evaluationAi.briefTitle')"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-loading="loading" class="flex flex-col gap-3 pb-4">
      <ElAlert
        v-if="!brief && !loading"
        type="info"
        :closable="false"
        show-icon
        :title="t('module_perf.evaluationAi.briefEmpty')"
      />
      <ElAlert
        v-if="semantic"
        type="warning"
        :closable="false"
        show-icon
        :title="t('module_perf.evaluationAi.semanticEgress')"
      />

      <div class="flex flex-wrap items-center gap-2">
        <ElButton type="primary" :loading="loading" @click="generate">
          {{
            brief
              ? t("module_perf.evaluationAi.refreshBrief")
              : t("module_perf.evaluationAi.generate")
          }}
        </ElButton>
        <ElSwitch v-model="semantic" />
        <span class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.evaluationAi.semanticToggle") }}
        </span>
        <ElTag v-if="brief?.cached" size="small" type="info" effect="plain">
          {{ t("module_perf.evaluationAi.cached") }}
        </ElTag>
        <ElTag v-if="brief?.rule_version" size="small" type="info">
          {{ brief.rule_version }}
        </ElTag>
      </div>

      <ElAlert v-if="brief?.error" type="error" :closable="false" show-icon :title="brief.error" />
      <ElAlert
        v-for="warning in brief?.warnings ?? []"
        :key="warning"
        type="info"
        :closable="false"
        show-icon
        :title="warning"
      />

      <template v-if="brief">
        <ElDescriptions :column="3" border size="small">
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.dept')">
            {{ brief.basic_info.dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.period')">
            {{ brief.basic_info.period_code || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.selfEvalStatus')">
            {{ brief.basic_info.self_eval_status || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.scoreStatus')">
            {{ brief.basic_info.score_review_status || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.contractVersion')">
            {{ brief.basic_info.contract_version_no ?? "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.evaluationAi.itemCount')">
            {{ brief.structure.count ?? 0 }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <FaCard>
          <template #header
            ><b class="text-sm">{{ t("module_perf.evaluationAi.scoreTitle") }}</b></template
          >
          <div class="grid grid-cols-2 gap-3">
            <div v-for="(value, key) in scoreCards" :key="key">
              <div class="text-xs text-(--el-text-color-secondary)">
                {{ t(`module_perf.evaluationAi.scores.${key}`) }}
              </div>
              <div class="mt-1 text-xl font-semibold text-(--el-color-primary)">
                {{ value || "—" }}
              </div>
            </div>
          </div>
          <div v-if="brief.diffs?.items?.length" class="mt-3">
            <FaTable
              disable-row-drag
              empty-height="auto"
              height="auto"
              :data="brief.diffs.items"
              size="small"
              border
              max-height="260"
            >
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.evaluationAi.indexName')"
                min-width="150"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="weight"
                :label="t('module_perf.evaluationAi.weightLabel')"
                width="80"
                align="right"
              />
              <ElTableColumn
                prop="self_score"
                :label="t('module_perf.evaluationAi.selfScore')"
                width="86"
                align="right"
              />
              <ElTableColumn
                prop="initial_score"
                :label="t('module_perf.evaluationAi.initialScore')"
                width="86"
                align="right"
              />
              <ElTableColumn
                prop="final_score"
                :label="t('module_perf.evaluationAi.finalScore')"
                width="86"
                align="right"
              />
              <ElTableColumn
                prop="initial_vs_final"
                :label="t('module_perf.evaluationAi.initialVsFinal')"
                width="110"
                align="right"
              />
              <ElTableColumn
                prop="adjustment_reason"
                :label="t('module_perf.evaluationAi.adjustReason')"
                min-width="160"
                show-overflow-tooltip
              />
            </FaTable>
          </div>
        </FaCard>

        <FaCard>
          <template #header
            ><b class="text-sm">{{ t("module_perf.evaluationAi.evidenceTitle") }}</b></template
          >
          <div class="flex flex-wrap gap-2 text-xs">
            <ElTag type="success" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.confirmed", {
                count: brief.evidence.confirmed ?? 0,
              })
            }}</ElTag>
            <ElTag type="warning" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.pending", {
                count: brief.evidence.pending ?? 0,
              })
            }}</ElTag>
            <ElTag type="danger" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.conflict", {
                count: brief.evidence.conflict ?? 0,
              })
            }}</ElTag>
            <ElTag type="info" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.none", {
                count: brief.evidence.none ?? 0,
              })
            }}</ElTag>
          </div>
        </FaCard>

        <FaCard>
          <template #header>
            <div class="flex flex-wrap items-center gap-2">
              <b class="text-sm">{{ t("module_perf.evaluationAi.reviewTitle") }}</b>
              <ElTag size="small" :type="reviewTagType">{{ brief.review.status || "—" }}</ElTag>
            </div>
          </template>
          <ElAlert
            v-if="brief.review.blocking?.length"
            type="error"
            :closable="false"
            show-icon
            :title="
              t('module_perf.evaluationAi.blockingHint', { count: brief.review.blocking.length })
            "
          />
          <ul v-if="brief.key_checks.length" class="mt-2 list-disc pl-5 text-sm leading-6">
            <li v-for="check in brief.key_checks" :key="check">{{ check }}</li>
          </ul>
          <ElEmpty
            v-else
            :image-size="50"
            :description="t('module_perf.evaluationAi.noKeyChecks')"
          />
        </FaCard>

        <FaCard v-if="brief.semantic_summary">
          <template #header
            ><b class="text-sm">{{ t("module_perf.evaluationAi.semanticTitle") }}</b></template
          >
          <div class="text-sm leading-6">{{ brief.semantic_summary }}</div>
        </FaCard>
      </template>
    </div>
  </AgentDockDrawer>
</template>

<script setup lang="ts">
import AgentDockDrawer from "@/components/ai-agent/AgentDockDrawer.vue";
import { computed, ref, watch } from "vue";
import PerfEvaluationAiAPI, { type EvaluationBrief } from "@/api/module_perf/evaluation-ai";

defineOptions({ name: "PerfEvaluationBrief" });

const props = defineProps<{ modelValue: boolean; periodCode: string; deptId?: number }>();
const emit = defineEmits<{ "update:modelValue": [boolean] }>();
const { t } = useI18n();

const brief = ref<EvaluationBrief | null>(null);
const loading = ref(false);
const semantic = ref(false);
const loadedKey = ref("");

const scoreCards = computed(() => ({
  self_weighted_score: brief.value?.scores.self_weighted_score,
  initial_weighted_score: brief.value?.scores.initial_weighted_score,
  final_score: brief.value?.scores.final_score,
  manual_vs_system: brief.value?.scores.manual_vs_system,
}));

const reviewTagType = computed(() => {
  const status = brief.value?.review.status;
  return status === "fail" ? "danger" : status === "warn" ? "warning" : "success";
});

async function generate() {
  if (!props.deptId) return;
  loading.value = true;
  try {
    const res = await PerfEvaluationAiAPI.brief({
      period_code: props.periodCode,
      dept_id: props.deptId,
      semantic: semantic.value,
      refresh: Boolean(brief.value),
      async: false,
    });
    brief.value = res.data.data;
  } catch {
    // 请求拦截器统一提示服务端原因
  } finally {
    loading.value = false;
  }
}

watch(
  () => props.modelValue,
  (visible) => {
    if (!visible || !props.deptId) return;
    const key = `${props.periodCode}:${props.deptId}`;
    if (key !== loadedKey.value) {
      loadedKey.value = key;
      brief.value = null;
    }
  }
);

watch([() => props.periodCode, () => props.deptId], () => {
  brief.value = null;
  loadedKey.value = "";
});
</script>
