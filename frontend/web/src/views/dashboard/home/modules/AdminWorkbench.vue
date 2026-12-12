<template>
  <header class="workbench-page-head">
    <div>
      <h2>{{ t("workbench.title") }}</h2>
      <p>{{ periodLine }}</p>
    </div>
  </header>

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
    v-model="insightVisible"
    :period-code="data.welcome.period_code"
    :brief-only="!canAnalyze"
    @refresh-brief="emit('refresh')"
  >
    <template #brief>
      <p class="mb-4 leading-relaxed">{{ data.brief || t("module_perf.insightAi.empty") }}</p>
      <ElButton
        v-if="checkPerm('module_ai:agent:query')"
        :disabled="briefRunning"
        @click="generateBrief"
      >
        {{ t("workbench.askBrief") }}
      </ElButton>
    </template>
  </PerfInsightAiDrawer>

  <div class="workbench-split">
    <WorkbenchTodos :title="t('workbench.myTodos')" :todos="data.todos" />
    <div class="workbench-split__side">
      <FaCard as="section" class="workbench-brief" compact>
        <div class="workbench-brief__head">
          <span class="workbench-brief__icon"><FaSvgIcon icon="ri:sparkling-2-line" /></span>
          <h3>{{ t("workbench.analysisTitle") }}</h3>
        </div>
        <p class="workbench-brief__desc">{{ t("workbench.aiBriefDesc") }}</p>
        <ElButton link class="workbench-brief__action" @click="insightVisible = true">
          {{ t("workbench.openAnalysis") }}
          <FaSvgIcon icon="ri:arrow-right-line" />
        </ElButton>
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
import { computed, defineAsyncComponent, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { PerfDashboard } from "@/api/module_perf/dashboard";
import type { AppRouteRecord } from "@/types/router";
import { checkPerm } from "@/utils/checkPerm";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { useAgentStore } from "@stores";
import { requestAgentOpen } from "@/components/ai-agent/open";
import { getDataRevision } from "@/utils/data-revision";
import { useWorkbenchNavigation } from "../workbench";
import WorkbenchCycle from "./WorkbenchCycle.vue";
import WorkbenchSection from "./WorkbenchSection.vue";
import WorkbenchTodos from "./WorkbenchTodos.vue";

// 统计分析图表推迟到核心区块之后加载，避免首屏被图表初始化阻塞。
const AdminStats = defineAsyncComponent(() => import("./AdminStats.vue"));

const props = defineProps<{ data: PerfDashboard; canAnalyze: boolean }>();
const emit = defineEmits<{ refresh: [] }>();
const insightVisible = ref(false);
const { t, te } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();
const store = useAgentStore();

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

const todoCountLabel = computed(() =>
  t("workbench.todoCount", {
    shown: props.data.todos.items.length,
    total: props.data.todos.total,
  })
);

const kpiCards = computed(() => [
  {
    key: "my_todos",
    label: t("workbench.myTodos"),
    icon: "ri:inbox-unarchive-line",
    tone: "warning" as const,
    ...kpiValue("my_todos", props.data.todos.total),
    desc: todoCountLabel.value,
    page: pages.value.get("ModulePerfWorkflowInbox"),
  },
  {
    key: "pending_review",
    label: t("workbench.pendingReview"),
    icon: "ri:task-line",
    tone: "warning" as const,
    ...kpiValue("pending_review", null),
    desc: period.value,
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
    ...kpiValue(
      "signing_rate",
      signingTotals.value.total
        ? Math.round((signingTotals.value.signed * 1000) / signingTotals.value.total) / 10
        : null
    ),
    desc: signingTotals.value.total
      ? `${t("workbench.signed")} ${signingTotals.value.signed} / ${signingTotals.value.total}`
      : t("workbench.contractBasis"),
    page: pages.value.get("ModulePerfContractSummary"),
  },
]);

const pendingReview = computed(() => kpiValue("pending_review", null).value ?? 0);
const overdue = computed(
  () => kpiValue("overdue", stats.value?.overdue_schedule ?? null).value ?? 0
);

/* 简报缓存键：考核周期 + 数据范围；业务身份切换由 store 清空简报，无需再进键。 */
const briefKey = computed(
  () => `${props.data.welcome.period_code}|${props.data.workbench?.audience ?? "admin"}`
);
const briefRunning = computed(() => store.busy);
// 只有成功拿到回答才写入缓存（修订号取完成时刻，含本次会话创建），失败或取消不命中。
let pendingBriefKey: string | null = null;

function briefContext(): Record<string, unknown> {
  return {
    page: "workbench",
    // 工作台简报属于独立场景：即使从悬浮助手打开，也按工作台会话归类。
    scene: "workbench",
    period_code: props.data.welcome.period_code,
    period_name: props.data.welcome.period_name,
    audience: props.data.workbench?.audience ?? "admin",
    departments: props.data.workbench?.departments ?? [],
    my_todos: props.data.todos.total,
    pending_review: pendingReview.value,
    overdue: overdue.value,
  };
}

function generateBrief() {
  insightVisible.value = false;
  // 分析进行中：只展开窗口，避免重复点击产生并发分析任务。
  if (store.busy) {
    requestAgentOpen();
    return;
  }
  const cached = store.brief;
  // 同一身份、同一周期且数据未变：直接查看上次结果，不重复调用模型。
  if (cached && cached.key === briefKey.value && cached.revision === getDataRevision()) {
    requestAgentOpen();
    return;
  }
  pendingBriefKey = briefKey.value;
  requestAgentOpen({ prompt: "生成工作台简报", context: briefContext() });
}

watch(
  () => store.busy,
  (busy, wasBusy) => {
    if (busy || !wasBusy || !pendingBriefKey) return;
    const last = store.messages[store.messages.length - 1];
    if (
      last?.role === "assistant" &&
      !last.error &&
      last.evidence?.length &&
      last.content?.trim()
    ) {
      store.setBrief(pendingBriefKey, getDataRevision());
    }
    pendingBriefKey = null;
  }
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
</script>
