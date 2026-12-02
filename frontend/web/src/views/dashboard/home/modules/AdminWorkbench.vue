<template>
  <WorkbenchMetrics :items="metrics" />
  <WorkbenchSection :title="t('workbench.contractAnalysis')" :description="period">
    <div class="workbench-analysis">
      <div class="workbench-chart">
        <h4>{{ label("assessmentOrgTypes", "考核组织类型") }}</h4>
        <WorkbenchRing :data="deptTypes" />
      </div>
      <div class="workbench-chart">
        <h4>{{ label("indicatorTypesDistribution", "指标类型") }}</h4>
        <WorkbenchRing :data="targetTypes" />
      </div>
      <div class="workbench-chart">
        <h4>{{ label("deptSystems", "体系部门分布") }}</h4>
        <FaHBarChart
          v-if="deptSystems.length"
          :data="deptSystems.map((row) => row.value)"
          :x-axis-data="deptSystems.map((row) => row.name)"
          :height="`${Math.max(168, deptSystems.length * 26 + 42)}px`"
          bar-width="10"
        />
        <p v-else class="workbench-empty workbench-chart-empty">
          {{ t(stats?.dept_systems == null ? "workbench.sourceUnavailable" : "workbench.noData") }}
        </p>
      </div>
    </div>
  </WorkbenchSection>
  <WorkbenchSection :title="t('workbench.reviewAndProcess')" :description="period">
    <div class="workbench-two-columns">
      <div class="workbench-chart">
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
              stats?.signed_by_day == null
                ? "workbench.sourceUnavailable"
                : "workbench.noSigningHistory"
            )
          }}
        </p>
      </div>
      <div class="workbench-chart">
        <h4>{{ t("workbench.cycle") }}</h4>
        <WorkbenchCycle :stages="data.workbench?.cycle" />
      </div>
    </div>
  </WorkbenchSection>
  <WorkbenchSection :title="t('workbench.exceptions')">
    <div class="workbench-two-columns">
      <div class="workbench-chart">
        <h4>{{ label("upcomingSchedule", "近期排期") }}</h4>
        <WorkbenchSchedule :items="stats?.upcoming_schedule" />
      </div>
      <div class="workbench-chart">
        <h4>{{ label("abnormalTodos", "异常待办") }}</h4>
        <ul class="workbench-list">
          <li v-for="item in exceptions" :key="item.label">
            <FaSvgIcon :icon="item.icon" aria-hidden="true" />
            <ElButton v-if="item.page" type="primary" link @click="openPage(item.page)">
              {{ item.label }}
            </ElButton>
            <span v-else>{{ item.label }}</span>
            <ElTag size="small" :type="item.value ? item.tone : 'info'">{{
              item.value ?? "—"
            }}</ElTag>
          </li>
        </ul>
      </div>
    </div>
  </WorkbenchSection>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { PerfDashboard } from "@/api/module_perf/dashboard";
import { percentage, useWorkbenchNavigation } from "../workbench";
import WorkbenchCycle from "./WorkbenchCycle.vue";
import WorkbenchMetrics from "./WorkbenchMetrics.vue";
import WorkbenchRing from "./WorkbenchRing.vue";
import WorkbenchSchedule from "./WorkbenchSchedule.vue";
import WorkbenchSection from "./WorkbenchSection.vue";

const props = defineProps<{ data: PerfDashboard }>();
const { t, te } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();
const stats = computed(() => props.data.workbench?.admin);
const summary = computed(() => stats.value?.summary);
const period = computed(() => props.data.welcome.period_name || t("workbench.noPeriod"));
const label = (key: string, fallback: string) =>
  te(`workbench.${key}`) ? t(`workbench.${key}`) : fallback;

const deptTypes = computed(() =>
  stats.value?.dept_types?.map((row) => ({
    ...row,
    name: row.name || label("uncategorized", "未分类"),
  }))
);
const targetTypes = computed(() =>
  stats.value?.target_types?.map((row) => ({
    ...row,
    name: te(`workbench.indicatorTypes.${row.name}`)
      ? t(`workbench.indicatorTypes.${row.name}`)
      : row.name || t("workbench.uncategorized"),
  }))
);
const deptSystems = computed(() =>
  (stats.value?.dept_systems ?? []).map((row) => ({
    ...row,
    name: row.name || label("uncategorized", "未分类"),
  }))
);
const trend = computed(() => {
  let total = 0;
  return (
    stats.value?.signed_by_day?.map((row) => ({ name: row.name, value: (total += row.value) })) ??
    []
  );
});
const sourceNote = computed(() =>
  t(props.data.welcome.period_code ? "workbench.sourceUnavailable" : "workbench.noPeriod")
);
const metricDetail = (available: boolean, basis: string, fallback: string) =>
  available ? label(basis, fallback) : sourceNote.value;
const metrics = computed(() => {
  const value = summary.value;
  const departments = value?.assessment_departments ?? null;
  const contracts = value?.contracts ?? null;
  return [
    {
      label: label("assessmentDepartments", "考核部门"),
      value: departments,
      detail: metricDetail(departments != null, "assessmentDeptBasis", "当前考核部门主数据"),
      icon: "ri:building-2-line",
    },
    {
      label: label("contractTargets", "合约指标明细"),
      value: value?.contract_targets ?? null,
      detail: metricDetail(value?.contract_targets != null, "contractTargetBasis", "当前周期合约目标行"),
      icon: "ri:file-list-3-line",
      tone: "info" as const,
    },
    {
      label: label("signingRate", "合约签署率"),
      value: contracts ? percentage(value?.signed_contracts ?? 0, contracts) : null,
      detail: contracts
        ? `${value?.signed_contracts ?? 0}/${contracts} · ${label("signingRateBasis", "已双签 / 本周期合约")}`
        : sourceNote.value,
      icon: "ri:shake-hands-line",
      tone: "success" as const,
    },
    {
      label: label("assessmentCompletion", "考核完成率"),
      value: departments ? percentage(value?.completed_assessments ?? 0, departments) : null,
      detail: departments
        ? `${value?.completed_assessments ?? 0}/${departments} · ${label("assessmentCompletionBasis", "已完成考核 / 考核部门")}`
        : sourceNote.value,
      icon: "ri:progress-3-line",
      tone: "warning" as const,
    },
  ];
});
const exceptions = computed(() => [
  {
    label: t("workbench.contractApprovalBasis"),
    value: stats.value?.pending_contract_approvals,
    page: pages.value.get("ModulePerfContractApproval"),
    icon: "ri:file-list-3-line",
    tone: "warning" as const,
  },
  {
    label: t("workbench.scheduleBasis"),
    value: stats.value?.overdue_schedule,
    page: pages.value.get("ModulePerfAssessmentSchedule"),
    icon: "ri:alert-line",
    tone: "danger" as const,
  },
  {
    label: t("workbench.rejectedReviews"),
    value: stats.value?.rejected_reviews,
    page: pages.value.get("ModulePerfScoreReview"),
    icon: "ri:information-line",
    tone: "info" as const,
  },
]);
</script>
