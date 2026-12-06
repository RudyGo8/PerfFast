<!-- 工作台统计分析：非首屏内容，由 AdminWorkbench 异步加载，避免阻塞核心数据渲染。 -->
<template>
  <WorkbenchSection :title="t('workbench.contractAnalysis')" :description="period">
    <div class="workbench-analysis">
      <div class="workbench-chart">
        <h4>{{ t("workbench.contractStatus") }}</h4>
        <WorkbenchRing :data="contractStatus" />
      </div>
      <div class="workbench-chart">
        <h4>{{ t("workbench.targetTypes") }}</h4>
        <WorkbenchRing :data="targetTypes" />
      </div>
      <div class="workbench-chart">
        <h4>{{ t("workbench.deptSigning") }}</h4>
        <FaHBarChart
          v-if="signing.length"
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
        <p v-else class="workbench-empty workbench-chart-empty">
          {{ t(stats.dept_signing == null ? "workbench.sourceUnavailable" : "workbench.noData") }}
        </p>
      </div>
    </div>
    <div class="workbench-trend">
      <h4>{{ t("workbench.signingTrend") }}</h4>
      <FaLineChart
        v-if="trend.length"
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
      <p v-else class="workbench-empty workbench-chart-empty">
        {{
          t(
            stats.signed_by_day == null
              ? "workbench.sourceUnavailable"
              : "workbench.noSigningHistory"
          )
        }}
      </p>
    </div>
  </WorkbenchSection>

  <WorkbenchSection :title="t('workbench.reviewStatus')" :description="period">
    <div class="workbench-chart">
      <WorkbenchRing :data="reviewStatus" />
    </div>
  </WorkbenchSection>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { WorkbenchAdminStats } from "@/api/module_perf/dashboard";
import { percentage } from "../workbench";
import WorkbenchRing from "./WorkbenchRing.vue";
import WorkbenchSection from "./WorkbenchSection.vue";

const props = defineProps<{ stats: WorkbenchAdminStats; period: string }>();
const { t, te } = useI18n();

const signing = computed(() => props.stats.dept_signing ?? []);
const contractStatus = computed(() =>
  props.stats.contract_status?.map((row) => ({
    ...row,
    name: t(`module_perf.contract.approvalStatus.${row.name}`, row.name),
  }))
);
const targetTypes = computed(() =>
  props.stats.target_types?.map((row) => ({
    ...row,
    name: te(`workbench.indicatorTypes.${row.name}`)
      ? t(`workbench.indicatorTypes.${row.name}`)
      : row.name || t("workbench.uncategorized"),
  }))
);
const reviewStatus = computed(() =>
  props.stats.score_status?.map((row) => ({
    ...row,
    name: t(`module_perf.scoreReview.stage.${row.name}`, row.name),
  }))
);
const trend = computed(() => {
  let total = 0;
  return (
    props.stats.signed_by_day?.map((row) => ({ name: row.name, value: (total += row.value) })) ?? []
  );
});
</script>
