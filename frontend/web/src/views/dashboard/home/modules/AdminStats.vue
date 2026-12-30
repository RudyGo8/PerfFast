<!-- 工作台统计分析由 AdminWorkbench 异步加载。 -->
<template>
  <section class="workbench-block">
    <header class="workbench-section-head">
      <h3>{{ t("workbench.contractAnalysis") }}</h3>
      <p>{{ period }}</p>
    </header>

    <div class="workbench-donuts">
      <FaChartCard
        v-for="chart in distributions"
        :key="chart.title"
        compact
        :title="chart.title"
        :description="period"
        :empty="!chart.data.length"
        :empty-text="chart.emptyText"
        min-height="260px"
      >
        <FaRingChart :data="chart.data" />
      </FaChartCard>
    </div>

    <div class="workbench-panels">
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
      <FaChartCard
        compact
        :title="t('workbench.signingTrend')"
        :empty="!trend.length"
        :empty-text="
          t(
            stats.signed_by_day == null
              ? 'workbench.sourceUnavailable'
              : 'workbench.noSigningHistory'
          )
        "
        min-height="210px"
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
          height="210px"
        />
      </FaChartCard>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { WorkbenchAdminStats, WorkbenchCount } from "@/api/module_perf/dashboard";
import { percentage } from "../workbench";

const props = defineProps<{ stats: WorkbenchAdminStats; period: string }>();
const { t, te } = useI18n();

const signing = computed(() => props.stats.dept_signing ?? []);

function toDonut(
  rows: WorkbenchCount[] | null | undefined,
  label: (row: WorkbenchCount) => string
) {
  return (rows ?? [])
    .filter((row) => row.value > 0)
    .map((row) => ({
      name: label(row),
      value: row.value,
    }));
}

const contractDonut = computed(() =>
  toDonut(props.stats.contract_status, (row) =>
    t(`module_perf.contract.approvalStatus.${row.name}`, row.name)
  )
);
const targetTypeDonut = computed(() =>
  toDonut(props.stats.target_types, (row) =>
    te(`workbench.indicatorTypes.${row.name}`)
      ? t(`workbench.indicatorTypes.${row.name}`)
      : row.name || t("workbench.uncategorized")
  )
);
const reviewDonut = computed(() =>
  toDonut(props.stats.score_status, (row) => t(`module_perf.reviewStatus.${row.name}`, row.name))
);

const distributions = computed(() => [
  {
    title: t("workbench.contractStatus"),
    data: contractDonut.value,
    emptyText: distributionEmpty(props.stats.contract_status),
  },
  {
    title: t("workbench.targetTypes"),
    data: targetTypeDonut.value,
    emptyText: distributionEmpty(props.stats.target_types),
  },
  {
    title: t("workbench.reviewStatus"),
    data: reviewDonut.value,
    emptyText: distributionEmpty(props.stats.score_status),
  },
]);

function distributionEmpty(data?: unknown[] | null) {
  return t(data == null ? "workbench.sourceUnavailable" : "workbench.noData");
}

const trend = computed(() => {
  let total = 0;
  return (
    props.stats.signed_by_day?.map((row) => ({ name: row.name, value: (total += row.value) })) ?? []
  );
});
</script>
