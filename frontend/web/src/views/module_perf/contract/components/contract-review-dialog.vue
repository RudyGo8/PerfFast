<!--
  合约提交前 RulePack 审查结果（P7.3）。

  强制阻断来自服务端提交校验，驳回重提时额外提示乙方人工核对审批意见。
  语义审查（如开启）只补充建议，不覆盖规则结论。
-->
<template>
  <FaDialog
    :model-value="modelValue"
    :title="t('module_perf.contractAi.reviewTitle')"
    width="920px"
    form-mode="detail"
    @update:model-value="emit('update:modelValue', $event)"
    @close="emit('update:modelValue', false)"
  >
    <div v-loading="loading" class="min-h-32">
      <ElEmpty
        v-if="!loading && !review"
        :image-size="60"
        :description="t('module_perf.contractAi.reviewEmpty')"
      />
      <template v-else-if="review">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <ElTag :type="overallType" size="small">{{ overallLabel }}</ElTag>
          <ElTag size="small" type="info">{{ review.rule_version }}</ElTag>
          <ElTag v-if="review.cached" size="small" type="info" effect="plain">
            {{ t("module_perf.contractAi.cached") }}
          </ElTag>
        </div>

        <ElAlert
          v-if="blockingItems.length"
          class="mb-3"
          type="error"
          :closable="false"
          show-icon
          :title="t('module_perf.contractAi.blockingHint', { count: blockingItems.length })"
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

        <AiRuleList :items="reviewItems" />

        <div v-if="review.semantic.length" class="mt-4">
          <b class="text-sm">{{ t("module_perf.contractAi.semanticTitle") }}</b>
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
          {{ t("module_perf.contractAi.backToEdit") }}
        </ElButton>
        <FaInfoTip
          v-if="allowProceed"
          :disabled="!blockingItems.length"
          :content="t('module_perf.contractAi.blockingDisable')"
        >
          <span>
            <ElButton
              type="primary"
              :disabled="Boolean(blockingItems.length) || loading"
              @click="emit('proceed')"
            >
              {{
                t(
                  rejectNotice
                    ? "module_perf.contractAi.revisionSubmit"
                    : "module_perf.contractAi.proceedSubmit"
                )
              }}
            </ElButton>
          </span>
        </FaInfoTip>
      </div>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import { computed } from "vue";
import type { ContractAiReview, ContractAiRule } from "@/api/module_perf/contract-ai";

defineOptions({ name: "PerfContractReviewDialog" });

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    review: ContractAiReview | null;
    loading?: boolean;
    rejectNotice?: { role: string; operator?: string; comment: string } | null;
    /** 审批查看时只读：只保留「返回核对」，不提供提交动作 */
    allowProceed?: boolean;
  }>(),
  { loading: false, allowProceed: true }
);

const emit = defineEmits<{
  "update:modelValue": [boolean];
  proceed: [];
}>();

const { t } = useI18n();

// 自由文本意见由乙方核对。仅在重新提交时加入提示，不改写缓存中的审查结果。
const reviewItems = computed(() => {
  const notice = props.rejectNotice;
  const rules = props.review?.rules ?? [];
  if (!notice) return rules;
  return [
    {
      code: "rejection-follow-up",
      name: t("module_perf.contractAi.revisionCheck"),
      status: "warn" as const,
      object: [notice.role, notice.operator].filter(Boolean).join(" · "),
      facts: [notice.comment],
      suggestion: t("module_perf.contractAi.revisionHint"),
    },
    ...rules,
  ];
});

const overallStatus = computed(() => {
  const status = props.review?.status ?? "pass";
  return props.rejectNotice && status === "pass" ? "warn" : status;
});

const blockingItems = computed(() =>
  (props.review?.rules ?? []).filter(
    (rule: ContractAiRule) => rule.blocking && rule.status === "fail"
  )
);
const overallType = computed(() => {
  const status = overallStatus.value;
  return status === "fail" ? "danger" : status === "warn" ? "warning" : "success";
});
const overallLabel = computed(() => {
  const key = `module_perf.contractAi.overall.${overallStatus.value}`;
  return t(key);
});
</script>
