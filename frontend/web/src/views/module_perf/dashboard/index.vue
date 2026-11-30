<!-- 绩效工作台：欢迎区 / KPI / 快捷入口 / 业务待办 / 绩效流程，数据全部来自 /perf/dashboard -->
<template>
  <div class="fa-full-height gap-4">
    <!-- 加载中 -->
    <FaDashboardSkeleton v-if="loading" />

    <!-- 请求失败 -->
    <ElCard v-else-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult icon="error" :title="t('module_perf.dashboard.errorTitle')" :sub-title="error">
        <template #extra>
          <ElButton type="primary" @click="loadDashboard">
            {{ t("module_perf.dashboard.retry") }}
          </ElButton>
        </template>
      </ElResult>
    </ElCard>

    <template v-else>
      <!-- 1. 欢迎区 -->
      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <div class="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div>
            <h2 class="m-0 mb-3 text-2xl font-semibold">
              {{ greeting }}，{{ welcome?.name || "—" }}
            </h2>
            <div class="flex flex-wrap items-center gap-3">
              <ElTag
                v-for="role in welcome?.role_names ?? []"
                :key="role"
                type="primary"
                size="small"
                effect="plain"
              >
                {{ role }}
              </ElTag>
              <ElTag v-if="!welcome?.role_names?.length" type="info" size="small" effect="plain">
                {{ t("module_perf.dashboard.noRole") }}
              </ElTag>
              <span class="flex items-center gap-1 text-sm text-(--el-text-color-secondary)">
                <FaSvgIcon icon="ri:building-line" />
                {{ welcome?.dept_name || t("module_perf.dashboard.noDept") }}
              </span>
            </div>
          </div>

          <div class="flex items-center gap-3 rounded-lg bg-(--el-fill-color-light) px-4 py-3">
            <FaSvgIcon icon="ri:calendar-line" class="text-2xl text-theme" />
            <div>
              <div class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.dashboard.currentPeriod") }}
              </div>
              <div class="flex flex-wrap items-center gap-2">
                <span class="font-medium">
                  {{ welcome?.period_name || t("module_perf.dashboard.noPeriod") }}
                </span>
                <ElTag v-if="welcome?.period_code" size="small" type="info">
                  {{ welcome.period_code }}
                </ElTag>
              </div>
            </div>
          </div>
        </div>
      </ElCard>

      <!-- 2. KPI 卡 ×4 -->
      <div>
        <ElCard v-if="!kpis.length" class="fa-card-xs mt-0" shadow="hover">
          <ElEmpty :image-size="80" :description="t('module_perf.dashboard.kpiEmpty')" />
        </ElCard>
        <ElRow v-else :gutter="20">
          <ElCol v-for="kpi in kpis" :key="kpi.key" :xs="24" :sm="12" :lg="6" class="mb-5">
            <ElTooltip :content="kpiTip(kpi)" :disabled="kpi.state === 'ok'" placement="top">
              <ElCard
                class="fa-card-xs min-h-32"
                :class="kpi.state === 'not_implemented' ? 'opacity-60' : ''"
                shadow="hover"
              >
                <div class="flex min-h-24 flex-col justify-between gap-4">
                  <div class="flex items-start justify-between gap-2">
                    <span class="text-sm text-(--el-text-color-secondary)">{{ kpi.label }}</span>
                    <FaSvgIcon
                      :icon="kpiIcon(kpi.key)"
                      class="shrink-0 text-xl"
                      :class="
                        kpi.state === 'ok' ? 'text-theme' : 'text-(--el-text-color-placeholder)'
                      "
                    />
                  </div>
                  <div v-if="kpi.state === 'ok'" class="flex items-baseline gap-1">
                    <FaCountTo
                      :target="kpi.value ?? 0"
                      :duration="1200"
                      class="text-3xl font-semibold leading-none"
                    />
                    <span v-if="kpi.unit" class="text-sm text-(--el-text-color-secondary)">
                      {{ kpi.unit }}
                    </span>
                  </div>
                  <div v-else class="text-xl font-medium text-(--el-text-color-placeholder)">
                    {{ t("module_perf.dashboard.kpiNotImplemented") }}
                  </div>
                </div>
              </ElCard>
            </ElTooltip>
          </ElCol>
        </ElRow>
      </div>

      <!-- 3. 快捷入口 -->
      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <template #header>
          <b>{{ t("module_perf.dashboard.quickLinks") }}</b>
        </template>
        <ElEmpty
          v-if="!quickLinks.length"
          :image-size="80"
          :description="t('module_perf.dashboard.quickLinksEmpty')"
        />
        <ElRow v-else :gutter="12">
          <ElCol
            v-for="link in quickLinks"
            :key="link.path"
            :xs="12"
            :sm="8"
            :md="6"
            :lg="6"
            class="mb-3"
          >
            <div
              class="flex cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-(--el-border-color-lighter) px-2 py-5 transition-colors hover:border-(--el-color-primary) hover:text-(--el-color-primary)"
              role="button"
              tabindex="0"
              @click="go(link.path)"
              @keydown.enter="go(link.path)"
            >
              <div
                class="size-10 flex items-center justify-center rounded-lg bg-(--el-fill-color-light) text-xl"
              >
                <FaSvgIcon :icon="quickLinkIcon(link.path)" />
              </div>
              <span class="text-sm">{{ link.title }}</span>
            </div>
          </ElCol>
        </ElRow>
      </ElCard>

      <!-- 4. 业务待办 -->
      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <template #header>
          <div class="flex items-center justify-between">
            <b>{{ t("module_perf.dashboard.todos") }}</b>
            <ElTag v-if="todos.total" size="small" type="info" round>
              {{ t("module_perf.dashboard.todoTotal", { total: todos.total }) }}
            </ElTag>
          </div>
        </template>

        <ElEmpty
          v-if="!displayTodos.length"
          :image-size="80"
          :description="t('module_perf.dashboard.todosEmpty')"
        />
        <template v-else>
          <div class="flex flex-col">
            <div
              v-for="(item, index) in displayTodos"
              :key="`${item.type}-${item.biz_id}-${index}`"
              class="flex cursor-pointer items-center gap-3 border-b border-(--el-border-color-lighter) px-2 py-3 transition-colors last:border-b-0 hover:bg-(--el-fill-color-light)"
              role="button"
              tabindex="0"
              @click="go(item.path)"
              @keydown.enter="go(item.path)"
            >
              <FaSvgIcon icon="ri:task-line" class="shrink-0 text-lg text-theme" />
              <div class="min-w-0 flex-1">
                <div class="truncate text-sm font-medium">{{ item.title }}</div>
                <div
                  class="mt-1 flex flex-wrap items-center gap-2 text-xs text-(--el-text-color-secondary)"
                >
                  <ElTag size="small" type="info">{{ todoTypeLabel(item.type) }}</ElTag>
                  <span v-if="item.deadline">
                    {{
                      t("module_perf.dashboard.todoDeadline", {
                        time: formatDeadline(item.deadline),
                      })
                    }}
                  </span>
                </div>
              </div>
              <FaSvgIcon
                icon="ri:arrow-right-s-line"
                class="shrink-0 text-lg text-(--el-text-color-placeholder)"
              />
            </div>
          </div>

          <div
            v-if="allTodosLoading"
            class="py-3 text-center text-sm text-(--el-text-color-secondary)"
          >
            {{ t("module_perf.dashboard.loadingMore") }}
          </div>
          <div
            v-else-if="allTodosError"
            class="flex items-center justify-between gap-3 py-2 text-sm text-danger"
          >
            <span>{{ allTodosError }}</span>
            <ElButton link type="primary" @click="loadAllTodos">
              {{ t("module_perf.dashboard.retry") }}
            </ElButton>
          </div>

          <div
            v-if="todos.total > DASHBOARD_TODO_LIMIT"
            class="mt-3 border-t border-(--el-border-color-lighter) pt-3 text-center"
          >
            <ElButton link type="primary" :loading="allTodosLoading" @click="toggleAllTodos">
              {{
                showAllTodos
                  ? t("module_perf.dashboard.collapse")
                  : t("module_perf.dashboard.viewAll", { total: todos.total })
              }}
            </ElButton>
            <div
              v-if="showAllTodos && todos.total > ALL_TODOS_LIMIT"
              class="mt-1 text-xs text-(--el-text-color-secondary)"
            >
              {{ t("module_perf.dashboard.limitedHint", { limit: ALL_TODOS_LIMIT }) }}
            </div>
          </div>
        </template>
      </ElCard>

      <!-- 5. 绩效流程 -->
      <ElCard class="fa-card-xs mt-0" shadow="hover">
        <template #header>
          <b>{{ t("module_perf.dashboard.process") }}</b>
        </template>
        <ElEmpty
          v-if="!process.length"
          :image-size="80"
          :description="t('module_perf.dashboard.processEmpty')"
        />
        <div v-else class="overflow-x-auto">
          <ElSteps :active="activeStep" finish-status="success" align-center class="min-w-180">
            <ElStep
              v-for="stage in process"
              :key="stage.code"
              :title="stage.name"
              :description="processStatusLabel(stage.status)"
              :status="stepStatus(stage.status)"
            />
          </ElSteps>
        </div>
      </ElCard>
    </template>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfDashboard",
  inheritAttrs: false,
});

import PerfDashboardAPI, {
  type PerfDashboard,
  type PerfDashboardKpi,
  type PerfDashboardProcessStatus,
  type PerfDashboardTodoItem,
  type PerfDashboardTodos,
} from "@/api/module_perf/dashboard";
import { ElMessage, ElResult } from "element-plus";

const { t } = useI18n();
const router = useRouter();

/** 工作台待办只展示前 5 条，与后端 `DASHBOARD_TODO_LIMIT` 保持一致 */
const DASHBOARD_TODO_LIMIT = 5;
const ALL_TODOS_LIMIT = 20;

const QUICK_LINK_ICONS: Record<string, string> = {
  "/contract/my": "ri:file-text-line",
  "/review/self": "ri:user-star-line",
  "/review/score": "ri:award-line",
  "/strategy/tracking": "ri:line-chart-line",
  "/ops/data-collection": "ri:database-2-line",
  "/ops/editor-auth": "ri:shield-keyhole-line",
  "/index/library": "ri:book-open-line",
  "/strategy/map": "ri:road-map-line",
};

const KPI_ICONS: Record<string, string> = {
  pending_review: "ri:file-list-3-line",
  my_todos: "ri:todo-line",
  contract_count: "ri:file-text-line",
  pending_score: "ri:star-line",
};

/** 未实现 KPI 的数据源依赖阶段，用于 tooltip 说明 */
const KPI_STAGES: Record<string, string> = {
  contract_count: "P3",
  pending_score: "P4",
};

const TODO_TYPE_KEYS: Record<string, string> = {
  contract: "todoTypeContract",
  index_change: "todoTypeIndexChange",
  review: "todoTypeReview",
};

const PROCESS_STATUS_KEYS: Record<PerfDashboardProcessStatus, string> = {
  done: "processDone",
  current: "processCurrent",
  pending: "processPending",
};

type StepStatus = "success" | "process" | "wait";

const PROCESS_STEP_STATUS: Record<PerfDashboardProcessStatus, StepStatus> = {
  done: "success",
  current: "process",
  pending: "wait",
};

const dashboard = ref<PerfDashboard>();
const loading = ref(true);
const error = ref<string>();

const showAllTodos = ref(false);
const allTodos = ref<PerfDashboardTodoItem[]>([]);
const allTodosLoading = ref(false);
const allTodosError = ref<string>();

const welcome = computed(() => dashboard.value?.welcome);
const kpis = computed(() => (dashboard.value?.kpis ?? []).slice(0, 4));
const quickLinks = computed(() => dashboard.value?.quick_links ?? []);
const todos = computed<PerfDashboardTodos>(() => dashboard.value?.todos ?? { total: 0, items: [] });
const process = computed(() => dashboard.value?.process ?? []);

const greeting = computed(() => {
  const hour = new Date().getHours();
  if (hour < 12) return t("module_perf.dashboard.greetingMorning");
  if (hour < 18) return t("module_perf.dashboard.greetingAfternoon");
  return t("module_perf.dashboard.greetingEvening");
});

const displayTodos = computed(() =>
  showAllTodos.value && allTodos.value.length
    ? allTodos.value
    : todos.value.items.slice(0, DASHBOARD_TODO_LIMIT)
);

const activeStep = computed(() => {
  const currentIndex = process.value.findIndex((stage) => stage.status === "current");
  if (currentIndex >= 0) return currentIndex;
  return process.value.filter((stage) => stage.status === "done").length;
});

function toErrorMessage(err: unknown): string {
  return err instanceof Error && err.message ? err.message : t("module_perf.dashboard.errorDesc");
}

async function loadDashboard() {
  loading.value = true;
  error.value = undefined;
  try {
    const res = await PerfDashboardAPI.getDashboard();
    dashboard.value = res.data.data;
    showAllTodos.value = false;
    allTodos.value = [];
    allTodosError.value = undefined;
  } catch (err) {
    error.value = toErrorMessage(err);
  } finally {
    loading.value = false;
  }
}

async function loadAllTodos() {
  allTodosLoading.value = true;
  allTodosError.value = undefined;
  try {
    const res = await PerfDashboardAPI.getTodos(ALL_TODOS_LIMIT);
    allTodos.value = res.data.data.items ?? [];
  } catch (err) {
    allTodosError.value = toErrorMessage(err);
  } finally {
    allTodosLoading.value = false;
  }
}

async function toggleAllTodos() {
  if (showAllTodos.value) {
    showAllTodos.value = false;
    return;
  }
  showAllTodos.value = true;
  if (!allTodos.value.length) await loadAllTodos();
}

function go(path: string) {
  if (!path) return;
  router.push(path).catch(() => {
    ElMessage.warning(t("module_perf.dashboard.routeNotFound", { path }));
  });
}

function kpiIcon(key: string) {
  return KPI_ICONS[key] ?? "ri:bar-chart-box-line";
}

function kpiTip(kpi: PerfDashboardKpi) {
  return t("module_perf.dashboard.kpiNotImplementedTip", {
    stage: KPI_STAGES[kpi.key] ?? "P3/P4",
  });
}

function quickLinkIcon(path: string) {
  return QUICK_LINK_ICONS[path] ?? "ri:apps-2-line";
}

function todoTypeLabel(type: string) {
  const key = TODO_TYPE_KEYS[type];
  return key ? t(`module_perf.dashboard.${key}`) : type;
}

function formatDeadline(value: string) {
  return value.replace("T", " ").slice(0, 16);
}

function processStatusLabel(status: PerfDashboardProcessStatus) {
  return t(`module_perf.dashboard.${PROCESS_STATUS_KEYS[status]}`);
}

function stepStatus(status: PerfDashboardProcessStatus): StepStatus {
  return PROCESS_STEP_STATUS[status];
}

onMounted(() => {
  void loadDashboard();
});
</script>
