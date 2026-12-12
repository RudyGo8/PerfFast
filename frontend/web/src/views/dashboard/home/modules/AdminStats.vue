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
import { getCssVar } from "@utils";
import type { WorkbenchAdminStats, WorkbenchCount } from "@/api/module_perf/dashboard";
import { percentage } from "../workbench";

const props = defineProps<{ stats: WorkbenchAdminStats; period: string }>();
const { t, te } = useI18n();

const signing = computed(() => props.stats.dept_signing ?? []);

/** 合同审批状态：草稿中性、审批中琥珀、已通过绿、已退回红。 */
const CONTRACT_STATUS_COLORS: Record<string, string> = {
  draft: getCssVar("--el-color-info-light-3"),
  pending_review: getCssVar("--el-color-warning-light-5"),
  pending_emt: getCssVar("--el-color-warning"),
  pending_coo: getCssVar("--el-color-warning-dark-2"),
  pending_ceo: getCssVar("--el-color-warning-dark-2"),
  ceo_approved: getCssVar("--el-color-success"),
  rejected: getCssVar("--el-color-danger"),
};

/**
 * 指标类型沿用指标库的四类语义色（战略紫 / 财务绿 / 业务蓝 / 团队橙）。
 * 按关键字匹配，兼容「财务指标 / 财务管理指标」这类不同库里的写法。
 */
function indexTypeColor(name: string) {
  if (name.includes("战略")) return "#7c3aed";
  if (name.includes("财务")) return "#059669";
  if (name.includes("业务")) return "#2563eb";
  if (name.includes("团队")) return "#d97706";
  return undefined;
}

/** 绩效评审状态：草稿中性、提交蓝、评审中琥珀、通过绿、定稿深绿、退回红。 */
const REVIEW_STATUS_COLORS: Record<string, string> = {
  draft: getCssVar("--el-color-info-light-3"),
  submitted: "#8fb8de",
  reviewing: getCssVar("--el-color-warning"),
  approved: getCssVar("--el-color-success-light-3"),
  finalized: getCssVar("--el-color-success"),
  rejected: getCssVar("--el-color-danger"),
};

/** 未命中的状态名按顺序取中性色，保证环形图不会出现整圈同色。 */
const FALLBACK_COLORS = ["#c8c9cc", "#a8b0bd", "#8c94a3", "#707a8c"] as const;

function fallbackColor(index: number) {
  return FALLBACK_COLORS[index % FALLBACK_COLORS.length] ?? FALLBACK_COLORS[0];
}

function toDonut(
  rows: WorkbenchCount[] | null | undefined,
  label: (row: WorkbenchCount) => string,
  colorOf: (row: WorkbenchCount) => string | undefined
) {
  let unknown = 0;
  return (rows ?? [])
    .filter((row) => row.value > 0)
    .map((row) => ({
      name: label(row),
      value: row.value,
      itemStyle: { color: colorOf(row) ?? fallbackColor(unknown++) },
    }));
}

const contractDonut = computed(() =>
  toDonut(
    props.stats.contract_status,
    (row) => t(`module_perf.contract.approvalStatus.${row.name}`, row.name),
    (row) => CONTRACT_STATUS_COLORS[row.name]
  )
);
const targetTypeDonut = computed(() =>
  toDonut(
    props.stats.target_types,
    (row) =>
      te(`workbench.indicatorTypes.${row.name}`)
        ? t(`workbench.indicatorTypes.${row.name}`)
        : row.name || t("workbench.uncategorized"),
    (row) => indexTypeColor(row.name)
  )
);
const reviewDonut = computed(() =>
  toDonut(
    props.stats.score_status,
    (row) => t(`module_perf.reviewStatus.${row.name}`, row.name),
    (row) => REVIEW_STATUS_COLORS[row.name]
  )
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
