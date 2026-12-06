<template>
  <header class="workbench-page-head">
    <div>
      <h2>{{ t("workbench.title") }}</h2>
      <p>{{ periodLine }}</p>
    </div>
  </header>

  <div class="workbench-kpis">
    <button
      v-for="card in kpiCards"
      :key="card.key"
      type="button"
      class="workbench-kpi"
      :class="`tone-${card.tone}`"
      :disabled="!card.page"
      @click="card.page && openPage(card.page)"
    >
      <span class="workbench-kpi__label">{{ card.label }}</span>
      <strong class="workbench-kpi__value">{{ card.text }}</strong>
      <span class="workbench-kpi__icon"><FaSvgIcon :icon="card.icon" /></span>
    </button>
  </div>

  <section class="workbench-section workbench-insight">
    <header class="workbench-heading">
      <h3><FaSvgIcon icon="ri:sparkling-2-line" />{{ t("workbench.aiInsight") }}</h3>
      <ElButton link type="primary" @click="openAssistant">
        {{ t("workbench.viewAnalysis") }}
      </ElButton>
    </header>
    <p class="workbench-insight__text">{{ insightText }}</p>
    <ul v-if="suggestions.length" class="workbench-insight__list">
      <li v-for="item in suggestions" :key="item.label">
        <span class="workbench-insight__label">
          <FaSvgIcon :icon="item.icon" />
          {{ item.label }}
        </span>
        <ElTag size="small" :type="item.tone">{{ item.value }}</ElTag>
        <ElButton v-if="item.page" link type="primary" @click="openPage(item.page)">
          {{ t("workbench.handleNow") }}
        </ElButton>
      </li>
    </ul>
  </section>

  <div class="workbench-split">
    <WorkbenchTodos :title="t('workbench.myTodos')" :todos="data.todos" />
    <section class="workbench-section workbench-shortcuts">
      <header class="workbench-heading">
        <h3><FaSvgIcon icon="ri:grid-line" />{{ t("workbench.quickLinks") }}</h3>
      </header>
      <div v-if="shortcuts.length" class="workbench-shortcut-grid">
        <button
          v-for="item in shortcuts"
          :key="item.title"
          type="button"
          class="workbench-shortcut"
          @click="openPage(item.page)"
        >
          <FaSvgIcon :icon="item.icon" />
          <span>{{ item.title }}</span>
        </button>
      </div>
      <p v-else class="workbench-empty">{{ t("workbench.noShortcuts") }}</p>
    </section>
  </div>

  <WorkbenchSection :title="t('workbench.cycle')" icon="ri:git-commit-line">
    <WorkbenchCycle :stages="data.workbench?.cycle" />
  </WorkbenchSection>

  <AdminStats v-if="stats" :stats="stats" :period="period" />
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent } from "vue";
import { useI18n } from "vue-i18n";
import type { PerfDashboard } from "@/api/module_perf/dashboard";
import type { AppRouteRecord } from "@/types/router";
import { requestAgentOpen } from "@/components/ai-agent/open";
import { percentage, useWorkbenchNavigation } from "../workbench";
import WorkbenchCycle from "./WorkbenchCycle.vue";
import WorkbenchSection from "./WorkbenchSection.vue";
import WorkbenchTodos from "./WorkbenchTodos.vue";

// 统计分析图表推迟到核心区块之后加载，避免首屏被图表初始化阻塞。
const AdminStats = defineAsyncComponent(() => import("./AdminStats.vue"));

const props = defineProps<{ data: PerfDashboard }>();
const { t, te } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();

const stats = computed(() => props.data.workbench?.admin ?? null);
const period = computed(() => props.data.welcome.period_name || t("workbench.noPeriod"));
const periodLine = computed(() => `${period.value} · ${t("workbench.currentPeriod")}`);

const signingTotals = computed(() =>
  (stats.value?.dept_signing ?? []).reduce(
    (sum, row) => ({ total: sum.total + row.total, signed: sum.signed + row.signed }),
    { total: 0, signed: 0 }
  )
);

/** KPI 以服务端口径为准；旧数据缺少对应 key 时回退到工作台统计，避免显示假值。 */
function kpiValue(key: string, fallback: number | null): { text: string; value: number | null } {
  const item = props.data.kpis.find((row) => row.key === key);
  const value = item ? item.value : fallback;
  if (value == null) return { text: "—", value: null };
  const percent = (item?.unit ?? "") === "%";
  const rounded = percent ? Number(value.toFixed(1)) : Math.round(value);
  return { text: percent ? `${rounded}%` : `${rounded}`, value };
}

const kpiCards = computed(() => [
  {
    key: "my_todos",
    label: t("workbench.myTodos"),
    icon: "ri:inbox-unarchive-line",
    tone: "warning" as const,
    ...kpiValue("my_todos", props.data.todos.total),
    page: pages.value.get("ModulePerfWorkflowInbox"),
  },
  {
    key: "pending_review",
    label: t("workbench.pendingReview"),
    icon: "ri:task-line",
    tone: "warning" as const,
    ...kpiValue("pending_review", null),
    page: pages.value.get("ModulePerfWorkflowInbox"),
  },
  {
    key: "overdue",
    label: t("workbench.overdueTasks"),
    icon: "ri:error-warning-line",
    tone: "danger" as const,
    ...kpiValue("overdue", stats.value?.overdue_schedule ?? null),
    page: pages.value.get("ModulePerfAssessmentSchedule"),
  },
  {
    key: "signing_rate",
    label: t("workbench.contractSigningRate"),
    icon: "ri:file-chart-line",
    tone: "success" as const,
    ...kpiValue(
      "signing_rate",
      signingTotals.value.total
        ? Math.round((signingTotals.value.signed * 1000) / signingTotals.value.total) / 10
        : null
    ),
    page: pages.value.get("ModulePerfContractSummary"),
  },
]);

const pendingReview = computed(() => kpiValue("pending_review", null).value ?? 0);
const overdue = computed(
  () => kpiValue("overdue", stats.value?.overdue_schedule ?? null).value ?? 0
);

/** 默认洞察只做确定性汇总，不调用模型；详细分析由用户点击后交给右侧助手。 */
const insightText = computed(() => {
  const parts: string[] = [];
  if (stats.value?.dept_signing) {
    parts.push(
      t("workbench.insightContracts", {
        count: signingTotals.value.total,
        rate: percentage(signingTotals.value.signed, signingTotals.value.total),
      })
    );
  }
  if (pendingReview.value > 0) {
    parts.push(t("workbench.insightPending", { count: pendingReview.value }));
  }
  if (overdue.value > 0) {
    parts.push(t("workbench.insightOverdue", { count: overdue.value }));
  }
  if (props.data.todos.total > 0) {
    parts.push(
      t("workbench.insightTodos", {
        total: props.data.todos.total,
        approval: pendingReview.value,
      })
    );
  }
  return parts.length ? parts.join("") : t("workbench.insightNormal");
});

const suggestions = computed(() =>
  [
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
  ].filter((item) => (item.value ?? 0) > 0)
);

// 快捷入口按固定优先级取当前身份可访问的 4 个页面，权限由菜单路由过滤，不在前端硬编码角色。
const SHORTCUT_NAMES = [
  "ModulePerfContractTarget",
  "ModulePerfContractApproval",
  "ModulePerfIndexLibrary",
  "ModulePerfQuarterlyTracking",
];

function pageTitle(page: AppRouteRecord): string {
  const title = String(page.meta.title || page.name || "");
  return te(title) ? t(title) : title;
}

const shortcuts = computed(() =>
  SHORTCUT_NAMES.map((name) => pages.value.get(name))
    .filter((page): page is AppRouteRecord => Boolean(page))
    .map((page) => ({
      title: pageTitle(page),
      page,
      icon: page.meta.icon || "ri:apps-2-line",
    }))
);

function openAssistant() {
  requestAgentOpen();
}
</script>
