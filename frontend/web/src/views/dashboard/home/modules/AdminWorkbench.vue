<template>
  <div class="workbench-kpis">
    <FaStatsCard
      v-for="card in kpiCards"
      :key="card.key"
      layout="kpi"
      :title="card.label"
      :value="card.value === null ? null : card.text"
      :description="card.desc"
      :tone="card.tone"
      :icon="card.icon"
      :clickable="Boolean(card.page)"
      @activate="card.page && openPage(card.page)"
    />
  </div>

  <PerfInsightAiDrawer
    ref="assistantPanel"
    v-model="insightVisible"
    variant="insight"
    :period-code="data.welcome.period_code"
    :period-name="data.welcome.period_name"
    :signing-rate="signingRate"
    :brief-text="data.brief"
    :brief-only="!canAnalyze"
    :agent-context="agentContext"
    @refresh="emit('refresh')"
  />

  <div class="workbench-split">
    <WorkbenchTodos
      :title="t('workbench.taskCenter')"
      :todos="data.todos"
      :pending-approval="pendingReview"
    />
    <div class="workbench-split__side">
      <FaCard
        as="button"
        type="button"
        class="workbench-brief"
        compact
        @click="insightVisible = true"
      >
        <div class="workbench-brief__head">
          <span class="workbench-brief__icon"
            ><AgentAvatar :state="assistantPanel?.avatarState" scene="workbench"
          /></span>
          <h3>{{ t("workbench.analysisTitle") }}</h3>
        </div>
        <p class="workbench-brief__desc">{{ t("workbench.aiBriefDesc") }}</p>
      </FaCard>
      <WorkbenchSection :title="t('workbench.quickLinks')" icon="ri:grid-line">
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
      </WorkbenchSection>
    </div>
  </div>

  <WorkbenchSection :title="t('workbench.cycle')" icon="ri:git-commit-line">
    <WorkbenchCycle :stages="data.workbench?.cycle" />
  </WorkbenchSection>

  <AdminStats v-if="stats" :stats="stats" :period="period" />
</template>

<script setup lang="ts">
import { computed, defineAsyncComponent, ref } from "vue";
import { useI18n } from "vue-i18n";
import type { PerfDashboard } from "@/api/module_perf/dashboard";
import type { AppRouteRecord } from "@/types/router";
import { formatMenuTitle } from "@/utils/navigation";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { useWorkbenchNavigation } from "../workbench";
import WorkbenchCycle from "./WorkbenchCycle.vue";
import WorkbenchSection from "./WorkbenchSection.vue";
import WorkbenchTodos from "./WorkbenchTodos.vue";

// 统计分析图表推迟到核心区块之后加载，避免首屏被图表初始化阻塞。
const AdminStats = defineAsyncComponent(() => import("./AdminStats.vue"));

const props = defineProps<{ data: PerfDashboard; canAnalyze: boolean }>();
const emit = defineEmits<{ refresh: [] }>();
const assistantPanel = ref<InstanceType<typeof PerfInsightAiDrawer> | null>(null);
const insightVisible = ref(false);
const { t } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();

const stats = computed(() => props.data.workbench?.admin ?? null);
const period = computed(() => props.data.welcome.period_name || t("workbench.noPeriod"));

const signingTotals = computed(() =>
  (stats.value?.dept_signing ?? []).reduce(
    (sum, row) => ({ total: sum.total + row.total, signed: sum.signed + row.signed }),
    { total: 0, signed: 0 }
  )
);

/** 服务端 KPI 缺 signing_rate 时按部门签约进度回退，保留一位小数。 */
function signingFallback(): number | null {
  return signingTotals.value.total
    ? Math.round((signingTotals.value.signed * 1000) / signingTotals.value.total) / 10
    : null;
}

/** KPI 以服务端口径为准；旧数据缺少对应 key 时回退到工作台统计，避免显示假值。 */
function kpiValue(key: string, fallback: number | null): { text: string; value: number | null } {
  const item = props.data.kpis.find((row) => row.key === key);
  const value = item ? item.value : fallback;
  if (value == null) return { text: "—", value: null };
  const percent = (item?.unit ?? "") === "%";
  const rounded = percent ? Number(value.toFixed(1)) : Math.round(value);
  return { text: percent ? `${rounded}%` : `${rounded}`, value };
}

const pendingReview = computed(() => kpiValue("pending_review", null).value ?? 0);
const overdue = computed(
  () => kpiValue("overdue", stats.value?.overdue_schedule ?? null).value ?? 0
);

/** 评价完成率：与智析概览同源，分母是本周期纳入统计的部门数。 */
const evaluation = computed(() => {
  const total = stats.value?.evaluation_total ?? null;
  const effective = stats.value?.evaluation_effective ?? null;
  return {
    total,
    effective,
    rate: total ? Math.round(((effective ?? 0) * 1000) / total) / 10 : null,
  };
});

const kpiCards = computed(() => [
  {
    key: "my_todos",
    label: t("workbench.myTodos"),
    icon: "ri:inbox-unarchive-line",
    tone: "warning" as const,
    ...kpiValue("my_todos", props.data.todos.total),
    desc: t("workbench.todoPendingApproval", { count: pendingReview.value }),
    page: pages.value.get("ModulePerfWorkflowInbox"),
  },
  {
    key: "overdue",
    label: t("workbench.overdueTasks"),
    icon: "ri:error-warning-line",
    tone: "danger" as const,
    ...kpiValue("overdue", stats.value?.overdue_schedule ?? null),
    desc: period.value,
    page: pages.value.get("ModulePerfAssessmentSchedule"),
  },
  {
    key: "signing_rate",
    label: t("workbench.contractSigningRate"),
    icon: "ri:file-chart-line",
    tone: "success" as const,
    ...kpiValue("signing_rate", signingFallback()),
    desc: signingTotals.value.total
      ? `${t("workbench.signed")} ${signingTotals.value.signed} / ${signingTotals.value.total}`
      : t("workbench.contractBasis"),
    page: pages.value.get("ModulePerfContractSummary"),
  },
  {
    key: "evaluation_rate",
    label: t("workbench.evaluationRate"),
    icon: "ri:bar-chart-2-line",
    tone: "primary" as const,
    ...kpiValue("evaluation_rate", evaluation.value.rate),
    desc: evaluation.value.total
      ? `${t("workbench.evaluationEffective")} ${evaluation.value.effective ?? 0} / ${evaluation.value.total}`
      : t("workbench.evaluationNoData"),
    page: pages.value.get("ModulePerfPerfSummary"),
  },
]);

/** 抽屉里追问时随问题发送的业务上下文；授权仍由后端按登录会话判定。 */
const agentContext = computed<Record<string, unknown>>(() => ({
  page: "workbench",
  // 工作台洞察按独立场景归类，不并入其他页面的会话上下文。
  scene: "workbench",
  period_code: props.data.welcome.period_code,
  period_name: props.data.welcome.period_name,
  audience: props.data.workbench?.audience ?? "admin",
  departments: props.data.workbench?.departments ?? [],
  my_todos: props.data.todos.total,
  pending_review: pendingReview.value,
  overdue: overdue.value,
}));

/** 智能简报指标卡与工作台 KPI 同源，保证契约签约率两处口径一致。 */
const signingRate = computed(() => {
  const value = kpiValue("signing_rate", signingFallback()).value;
  return value == null ? null : Number(value.toFixed(1));
});

// 快捷入口按固定优先级取当前身份可访问的 4 个页面，权限由菜单路由过滤，不在前端硬编码角色。
const SHORTCUT_NAMES = [
  "ModulePerfContractTarget",
  "ModulePerfContractApproval",
  "ModulePerfIndexLibrary",
  "ModulePerfQuarterlyTracking",
];

function pageTitle(page: AppRouteRecord): string {
  return formatMenuTitle(String(page.meta.title || page.name || ""));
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
</script>
