<!--
  P8.3 评价 RulePack 审查结果（只读）。
  - 强制阻断只对应现有提交/初审/校正会拒绝的条件；
  - 提示与未评估项不改变审批按钮或审批状态。
-->
<template>
  <FaDialog
    :model-value="modelValue"
    :title="t('module_perf.evaluationAi.reviewTitle')"
    width="920px"
    form-mode="detail"
    @update:model-value="emit('update:modelValue', $event)"
    @close="emit('update:modelValue', false)"
  >
    <div v-loading="loading" class="min-h-32">
      <ElEmpty
        v-if="!loading && !review"
        :image-size="60"
        :description="t('module_perf.evaluationAi.reviewEmpty')"
      />
      <template v-else-if="review">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <ElTag :type="overallType" size="small">{{ overallLabel }}</ElTag>
          <ElTag size="small" type="info">{{ review.rule_version }}</ElTag>
          <ElTag v-if="review.cached" size="small" type="info" effect="plain">
            {{ t("module_perf.evaluationAi.cached") }}
          </ElTag>
        </div>

        <ElAlert
          v-if="blockingItems.length"
          class="mb-3"
          type="error"
          :closable="false"
          show-icon
          :title="t('module_perf.evaluationAi.blockingHint', { count: blockingItems.length })"
        />
        <ElAlert
          v-for="warning in review.warnings"
          :key="warning"
          class="mb-2"
          type="info"
          :closable="false"
          show-icon
          :title="warning"
        />

        <AiRuleList :items="review.rules" />

        <div v-if="review.semantic.length" class="mt-4">
          <b class="text-sm">{{ t("module_perf.evaluationAi.semanticTitle") }}</b>
          <div v-for="issue in review.semantic" :key="issue.code" class="mt-2 text-xs">
            <ElTag size="small" type="warning" effect="plain">{{ issue.category }}</ElTag>
            <span class="ml-2">{{ issue.detail }}</span>
            <div v-if="issue.suggestion" class="mt-1 text-(--el-text-color-secondary)">
              {{ issue.suggestion }}
            </div>
          </div>
        </div>
      </template>
    </div>

    <template #footer>
      <div class="flex justify-end gap-2">
        <ElButton @click="emit('update:modelValue', false)">
          {{ t("module_perf.evaluationAi.close") }}
        </ElButton>
      </div>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import { computed } from "vue";
import type { ContractAiRule } from "@/api/module_perf/contract-ai";
import type { EvaluationReview } from "@/api/module_perf/evaluation-ai";

defineOptions({ name: "PerfEvaluationReviewDialog" });

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    review: EvaluationReview | null;
    loading?: boolean;
  }>(),
  { loading: false }
);

const emit = defineEmits<{ "update:modelValue": [boolean] }>();
const { t } = useI18n();

const blockingItems = computed(() =>
  (props.review?.rules ?? []).filter(
    (rule: ContractAiRule) => rule.blocking && rule.status === "fail"
  )
);
const overallType = computed(() => {
  const status = props.review?.status;
  return status === "fail" ? "danger" : status === "warn" ? "warning" : "success";
});
const overallLabel = computed(() =>
  t(`module_perf.evaluationAi.overall.${props.review?.status ?? "pass"}`)
);
</script>
