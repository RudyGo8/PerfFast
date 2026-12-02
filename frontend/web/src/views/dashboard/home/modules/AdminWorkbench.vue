<template>
  <WorkbenchMetrics :items="metrics" />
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
          {{ t(stats?.dept_signing == null ? "workbench.sourceUnavailable" : "workbench.noData") }}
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
            stats?.signed_by_day == null
              ? "workbench.sourceUnavailable"
              : "workbench.noSigningHistory"
          )
        }}
      </p>
    </div>
  </WorkbenchSection>
  <WorkbenchSection :title="t('workbench.reviewAndProcess')">
    <div class="workbench-admin-bottom">
      <div class="workbench-chart">
        <h4>{{ t("workbench.reviewStatus") }}</h4>
        <WorkbenchRing :data="reviewStatus" />
      </div>
      <div class="workbench-chart">
        <h4>{{ t("workbench.cycle") }}</h4>
        <WorkbenchCycle :stages="data.workbench?.cycle" />
      </div>
      <div class="workbench-chart">
        <h4>{{ t("workbench.exceptions") }}</h4>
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
import WorkbenchSection from "./WorkbenchSection.vue";

const props = defineProps<{ data: PerfDashboard }>();
const { t, te } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();
const stats = computed(() => props.data.workbench?.admin);
const period = computed(() => props.data.welcome.period_name || t("workbench.noPeriod"));
const signing = computed(() => stats.value?.dept_signing ?? []);
const totals = computed(() =>
  signing.value.reduce(
    (sum, row) => ({ total: sum.total + row.total, signed: sum.signed + row.signed }),
    { total: 0, signed: 0 }
  )
);
const contractStatus = computed(() =>
  stats.value?.contract_status?.map((row) => ({
    ...row,
    name: t(`module_perf.contract.approvalStatus.${row.name}`, row.name),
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
const reviewStatus = computed(() =>
  stats.value?.score_status?.map((row) => ({
    ...row,
    name: t(`module_perf.scoreReview.stage.${row.name}`, row.name),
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
const metrics = computed(() => [
  {
    label: t("workbench.contractCount"),
    value: stats.value?.dept_signing ? totals.value.total : null,
    detail: stats.value?.dept_signing ? t("workbench.contractBasis") : sourceNote.value,
    icon: "ri:file-list-3-line",
  },
  {
    label: t("workbench.signed"),
    value: stats.value?.dept_signing ? totals.value.signed : null,
    detail: stats.value?.dept_signing
      ? t("workbench.signingRate", { rate: percentage(totals.value.signed, totals.value.total) })
      : sourceNote.value,
    icon: "ri:shake-hands-line",
    tone: "success" as const,
  },
  {
    label: t("workbench.pendingApproval"),
    value: stats.value?.pending_contract_approvals,
    detail:
      stats.value?.pending_contract_approvals == null
        ? sourceNote.value
        : t("workbench.contractApprovalBasis"),
    icon: "ri:task-line",
    tone: "warning" as const,
  },
  {
    label: t("workbench.overdue"),
    value: stats.value?.overdue_schedule,
    detail: stats.value?.overdue_schedule == null ? sourceNote.value : t("workbench.scheduleBasis"),
    icon: "ri:alert-line",
    tone: "danger" as const,
  },
]);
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
    value: stats.value?.score_status?.reduce(
      (sum, row) => sum + (row.name === "rejected" ? row.value : 0),
      0
    ),
    page: pages.value.get("ModulePerfScoreReview"),
    icon: "ri:information-line",
    tone: "info" as const,
  },
]);
</script>
