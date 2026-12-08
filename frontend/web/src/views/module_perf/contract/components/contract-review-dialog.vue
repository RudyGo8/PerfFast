<!--
  合约提交前 RulePack 审查结果（P7.3）。

  只展示服务端确定性规则结果：强制阻断来自现有提交校验，提示项不改变提交条件；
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
          <ElTag size="small" type="success" effect="plain">
            {{ t("module_perf.contractAi.passCount", { count: review.summary.pass ?? 0 }) }}
          </ElTag>
          <ElTag size="small" type="warning" effect="plain">
            {{ t("module_perf.contractAi.warnCount", { count: review.summary.warn ?? 0 }) }}
          </ElTag>
          <ElTag size="small" type="danger" effect="plain">
            {{ t("module_perf.contractAi.failCount", { count: review.summary.fail ?? 0 }) }}
          </ElTag>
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

        <ElTable :data="issues" size="small" border max-height="360">
          <ElTableColumn :label="t('module_perf.contractAi.result')" width="86">
            <template #default="{ row }">
              <ElTag size="small" :type="statusTag(row.status)">{{
                statusLabel(row.status)
              }}</ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.contractAi.rule')" min-width="150">
            <template #default="{ row }">
              <div class="text-xs">
                <b>{{ row.name }}</b>
                <div class="text-(--el-text-color-secondary)">{{ row.code }}</div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.contractAi.object')" min-width="150">
            <template #default="{ row }">
              <div class="text-xs">
                {{ row.object || "—" }}
                <div v-if="row.location" class="text-(--el-text-color-secondary)">
                  {{ row.location }}
                </div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.contractAi.facts')" min-width="220">
            <template #default="{ row }">
              <div class="text-xs whitespace-normal">
                <div v-for="fact in row.facts" :key="fact">{{ fact }}</div>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.contractAi.suggestion')" min-width="200">
            <template #default="{ row }">
              <span class="text-xs whitespace-normal">{{ row.suggestion }}</span>
            </template>
          </ElTableColumn>
        </ElTable>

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
        <ElTooltip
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
              {{ t("module_perf.contractAi.proceedSubmit") }}
            </ElButton>
          </span>
        </ElTooltip>
      </div>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type {
  ContractAiReview,
  ContractAiRule,
  ContractAiRuleStatus,
} from "@/api/module_perf/contract-ai";

defineOptions({ name: "PerfContractReviewDialog" });

const props = withDefaults(
  defineProps<{
    modelValue: boolean;
    review: ContractAiReview | null;
    loading?: boolean;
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
const overallLabel = computed(() => {
  const key = `module_perf.contractAi.overall.${props.review?.status ?? "pass"}`;
  return t(key);
});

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
  return t(`module_perf.contractAi.status.${status}`);
}
</script>
