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
          <ElTag size="small" type="success" effect="plain">
            {{ t("module_perf.evaluationAi.passCount", { count: review.summary.pass ?? 0 }) }}
          </ElTag>
          <ElTag size="small" type="warning" effect="plain">
            {{ t("module_perf.evaluationAi.warnCount", { count: review.summary.warn ?? 0 }) }}
          </ElTag>
          <ElTag size="small" type="danger" effect="plain">
            {{ t("module_perf.evaluationAi.failCount", { count: review.summary.fail ?? 0 }) }}
          </ElTag>
          <ElTag size="small" type="info" effect="plain">
            {{
              t("module_perf.evaluationAi.unassessedCount", {
                count: review.summary.unassessed ?? 0,
              })
            }}
          </ElTag>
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

        <ElTable :data="issues" size="small" border max-height="380">
          <ElTableColumn :label="t('module_perf.evaluationAi.result')" width="86">
            <template #default="{ row }">
              <ElTag size="small" :type="statusTag(row.status)">{{
                statusLabel(row.status)
              }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.evaluationAi.rule')" min-width="160">
            <template #default="{ row }">
              <div class="text-xs">
                <b>{{ row.name }}</b>
                <div class="text-(--el-text-color-secondary)">{{ row.code }}</div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.evaluationAi.object')" min-width="150">
            <template #default="{ row }">
              <div class="text-xs">
                {{ row.object || "—" }}
                <div v-if="row.location" class="text-(--el-text-color-secondary)">
                  {{ row.location }}
                </div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.evaluationAi.facts')" min-width="240">
            <template #default="{ row }">
              <div class="text-xs whitespace-normal">
                <div v-for="fact in row.facts" :key="fact">{{ fact }}</div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.evaluationAi.suggestion')" min-width="200">
            <template #default="{ row }">
              <span class="text-xs whitespace-normal">{{ row.suggestion }}</span>
            </template>
          </ElTableColumn>
        </ElTable>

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
import { computed } from "vue";
import type { ContractAiRule, ContractAiRuleStatus } from "@/api/module_perf/contract-ai";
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

const issues = computed(() => (props.review?.rules ?? []).filter((rule) => rule.status !== "pass"));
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

function statusTag(status: ContractAiRuleStatus): "success" | "warning" | "danger" | "info" {
  return status === "fail"
    ? "danger"
    : status === "warn"
      ? "warning"
      : status === "unassessed"
        ? "info"
        : "success";
}

function statusLabel(status: ContractAiRuleStatus) {
  return t(`module_perf.evaluationAi.status.${status}`);
}
</script>
