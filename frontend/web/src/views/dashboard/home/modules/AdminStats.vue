<!-- 工作台统计分析由 AdminWorkbench 异步加载。 -->
<template>
  <WorkbenchSection :title="t('workbench.contractAnalysis')" :description="period">
    <div class="workbench-analysis">
      <FaDistributionCard
        compact
        :title="t('workbench.contractStatus')"
        :items="contractStatus || []"
        :empty-text="distributionEmpty(contractStatus)"
      />
      <FaDistributionCard
        compact
        :title="t('workbench.targetTypes')"
        :items="targetTypes || []"
        :empty-text="distributionEmpty(targetTypes)"
      />
      <FaChartCard
        compact
        :title="t('workbench.deptSigning')"
        :empty="!signing.length"
        :empty-text="
          t(stats.dept_signing == null ? 'workbench.sourceUnavailable' : 'workbench.noData')
        "
      >
        <FaHBarChart
          :data="signing.map((row) => (row.signed / row.total) * 100)"
          :x-axis-data="
            signing.map(
              (row) =>
                `${row.name || t('workbench.department')} (${percentage(row.signed, row.total)})`
            )
          "
          :height="`${Math.max(168, signing.length * 22 + 42)}px`"
          bar-width="10"
          percent-axis
        />
      </FaChartCard>
    </div>
    <FaChartCard
      class="mt-3"
      :title="t('workbench.signingTrend')"
      :empty="!trend.length"
      :empty-text="
        t(
          stats.signed_by_day == null ? 'workbench.sourceUnavailable' : 'workbench.noSigningHistory'
        )
      "
      min-height="174px"
    >
      <FaLineChart
        :data="[
          {
            name: t('workbench.signed'),
            data: trend.map((row) => row.value),
            showAreaColor: true,
            symbol: 'circle',
            smooth: false,
          },
        ]"
        :x-axis-data="trend.map((row) => row.name)"
        height="174px"
      />
    </FaChartCard>
  </WorkbenchSection>

  <FaDistributionCard
    :title="t('workbench.reviewStatus')"
    :description="period"
    :items="reviewStatus || []"
    :empty-text="distributionEmpty(reviewStatus)"
  />
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { WorkbenchAdminStats } from "@/api/module_perf/dashboard";
import type { ContractApprovalStatus } from "@/api/module_perf/contract";
import { INDEX_TYPE_THEMES, type CardTone } from "@/components/cards/card.types";
import { CONTRACT_STATUS_META } from "@/views/module_perf/contract/components/contract-meta";
import { percentage } from "../workbench";
import WorkbenchSection from "./WorkbenchSection.vue";

const props = defineProps<{ stats: WorkbenchAdminStats; period: string }>();
const { t, te } = useI18n();

/** 评价阶段是业务状态：按状态色区分，不用分类色 */
const REVIEW_STAGE_TONES: Record<string, CardTone> = {
  pending_emt: "warning",
  pending_coo: "warning",
  finalized: "success",
  rejected: "danger",
};
const contractStatusTone = (name: string): CardTone | undefined => {
  const type = CONTRACT_STATUS_META[name as ContractApprovalStatus]?.type;
  return type === "primary" ? undefined : type;
};

const signing = computed(() => props.stats.dept_signing ?? []);
const contractStatus = computed(() =>
  props.stats.contract_status?.map((row) => ({
    key: row.name,
    value: row.value,
    label: t(`module_perf.contract.approvalStatus.${row.name}`, row.name),
    tone: contractStatusTone(row.name),
  }))
);
const targetTypes = computed(() =>
  props.stats.target_types?.map((row) => ({
    key: row.name,
    value: row.value,
    label: te(`workbench.indicatorTypes.${row.name}`)
      ? t(`workbench.indicatorTypes.${row.name}`)
      : row.name || t("workbench.uncategorized"),
    theme: INDEX_TYPE_THEMES[row.name],
  }))
);
const reviewStatus = computed(() =>
  props.stats.score_status?.map((row) => ({
    key: row.name,
    value: row.value,
    label: t(`module_perf.scoreReview.stage.${row.name}`, row.name),
    tone: REVIEW_STAGE_TONES[row.name],
  }))
);
function distributionEmpty(data?: unknown[]) {
  return t(data == null ? "workbench.sourceUnavailable" : "workbench.noData");
}

const trend = computed(() => {
  let total = 0;
  return (
    props.stats.signed_by_day?.map((row) => ({ name: row.name, value: (total += row.value) })) ?? []
  );
});
</script>
