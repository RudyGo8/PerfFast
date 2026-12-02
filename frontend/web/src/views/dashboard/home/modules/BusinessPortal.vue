<template>
  <div class="business-portal">
    <WorkbenchSection :title="t('workbench.shortcuts')" icon="ri:grid-line">
      <div v-if="shortcuts.length" class="shortcut-grid">
        <button
          v-for="item in shortcuts"
          :key="String(item.page.name)"
          type="button"
          class="shortcut-card"
          :class="`tone-${item.tone}`"
          @click="openPage(item.page)"
        >
          <span class="shortcut-icon"><FaSvgIcon :icon="item.page.meta.icon || item.icon" /></span>
          <strong class="shortcut-name">{{ pageTitle(item.page) }}</strong>
          <span class="shortcut-arrow" aria-hidden="true"
            ><FaSvgIcon icon="ri:arrow-right-line"
          /></span>
        </button>
      </div>
      <p v-else class="workbench-empty">{{ t("workbench.noShortcuts") }}</p>
    </WorkbenchSection>

    <div class="portal-columns">
      <WorkbenchSection :title="t('workbench.recent')" icon="ri:time-line">
        <template #action>
          <ElButton v-if="recent.length" link @click="visits.clearVisits(ownerId)">
            {{ t("workbench.clearRecent") }}
          </ElButton>
        </template>
        <div v-if="recent.length" class="recent-list">
          <button
            v-for="{ visit, page } in recent"
            :key="visit.name"
            type="button"
            class="recent-link"
            @click="openPage(page)"
          >
            <span class="recent-icon"
              ><FaSvgIcon :icon="page.meta.icon || 'ri:history-line'"
            /></span>
            <span class="recent-copy">
              <strong>{{ pageTitle(page) }}</strong>
              <time :datetime="new Date(visit.visitedAt).toISOString()">{{
                formatVisitTime(visit.visitedAt)
              }}</time>
            </span>
            <FaSvgIcon icon="ri:arrow-right-s-line" />
          </button>
        </div>
        <div v-else class="workbench-empty workbench-recent-empty">
          <FaSvgIcon icon="ri:history-line" />
          <span>{{ t("workbench.noRecent") }}</span>
        </div>
      </WorkbenchSection>
      <div class="portal-stack">
        <slot />
        <template v-if="data">
          <WorkbenchTodos :title="t('workbench.myTodos')" :todos="data.todos" />
          <WorkbenchSection
            :title="t('workbench.myOverview')"
            icon="ri:stack-line"
            :description="data.welcome.period_name || t('workbench.noPeriod')"
          >
            <template #action>
              <ElButton v-if="myContracts" link type="primary" @click="openPage(myContracts)">
                {{ t("workbench.viewDetails") }}
              </ElButton>
            </template>
            <WorkbenchMetrics :items="metrics" />
          </WorkbenchSection>
        </template>
      </div>
    </div>

    <template v-if="data">
      <div class="portal-columns">
        <WorkbenchSection :title="t('workbench.myContracts')" icon="ri:file-list-3-line">
          <template #action>
            <ElButton v-if="myContracts" link type="primary" @click="openPage(myContracts)">
              {{ t("workbench.viewDetails") }}
            </ElButton>
          </template>
          <ul v-if="contractItems.length" class="workbench-list">
            <li v-for="item in contractItems" :key="item.id">
              <FaSvgIcon icon="ri:file-text-line" aria-hidden="true" />
              <span class="contract-copy">
                <strong>{{ item.dept_name }}</strong>
                <small
                  >{{ approvalText(item.approval_status) }} ·
                  {{ signText(item.sign_status) }}</small
                >
              </span>
              <time v-if="contractDate(item)" :datetime="contractDate(item)">
                {{ contractDate(item) }}
              </time>
            </li>
          </ul>
          <p v-else class="workbench-empty">
            {{
              t(
                personal?.contract_items == null ? "workbench.sourceUnavailable" : "workbench.noData"
              )
            }}
          </p>
        </WorkbenchSection>
        <WorkbenchSection :title="t('module_perf.period.scheduleTitle')" icon="ri:calendar-line">
          <WorkbenchSchedule :items="personal?.upcoming_schedule" />
        </WorkbenchSection>
      </div>

      <WorkbenchSection :title="t('workbench.cycle')" icon="ri:git-commit-line">
        <WorkbenchCycle :stages="data.workbench?.cycle" />
      </WorkbenchSection>
      <div class="portal-columns">
        <WorkbenchSection :title="t('workbench.attainment')" icon="ri:donut-chart-line">
          <WorkbenchRing :data="attainment" />
        </WorkbenchSection>
        <WorkbenchSection :title="t('workbench.attainmentTrend')" icon="ri:line-chart-line">
          <FaLineChart
            v-if="history.length > 1"
            :data="[
              {
                name: t('workbench.attainmentRate'),
                data: history.map((point) => point.value),
                showAreaColor: true,
                symbol: 'circle',
                smooth: false,
              },
            ]"
            :x-axis-data="history.map((point) => point.name)"
            height="168px"
            percent-axis
          />
          <p v-else class="workbench-empty workbench-chart-empty">
            {{
              t(
                personal?.attainment_history == null
                  ? "workbench.sourceUnavailable"
                  : "workbench.noAttainmentHistory"
              )
            }}
          </p>
        </WorkbenchSection>
      </div>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRecentVisitsStore, useUserStore } from "@stores";
import type {
  PerfDashboard,
  WorkbenchContractItem,
} from "@/api/module_perf/dashboard";
import type { AppRouteRecord } from "@/types/router";
import { checkPerm } from "@/utils/checkPerm";
import { formatMenuTitle } from "@/utils/navigation";
import { useWorkbenchNavigation } from "../workbench";
import WorkbenchCycle from "./WorkbenchCycle.vue";
import WorkbenchMetrics from "./WorkbenchMetrics.vue";
import WorkbenchRing from "./WorkbenchRing.vue";
import WorkbenchSchedule from "./WorkbenchSchedule.vue";
import WorkbenchSection from "./WorkbenchSection.vue";
import WorkbenchTodos from "./WorkbenchTodos.vue";

const props = defineProps<{ data?: PerfDashboard }>();
const { t, locale } = useI18n();
const { pages, openPage } = useWorkbenchNavigation();
const user = useUserStore();
const visits = useRecentVisitsStore();
const ownerId = computed(() => String(user.basicInfo.id ?? user.basicInfo.user_id ?? ""));
const personal = computed(() => props.data?.workbench?.personal);
const history = computed(() => personal.value?.attainment_history ?? []);
const myContracts = computed(() => pages.value.get("ModulePerfMyContract"));

const definitions = [
  {
    name: "ModulePerfContractTarget",
    perm: "contract",
    tone: "workspace",
    icon: "ri:file-edit-line",
    label: "contractTarget",
  },
  {
    name: "ModulePerfSelfEvaluation",
    perm: "review",
    tone: "report",
    icon: "ri:task-line",
    label: "selfEvaluation",
  },
  {
    name: "ModulePerfIndexLibrary",
    perm: "index",
    tone: "market",
    icon: "ri:stack-line",
    label: "indexLibrary",
  },
  {
    name: "ModulePerfStrategyMap",
    perm: "strategy",
    tone: "forecast",
    icon: "ri:focus-2-line",
    label: "strategyMap",
  },
  {
    name: "ModulePerfQuarterlyTracking",
    perm: "strategy",
    tone: "inventory",
    icon: "ri:bar-chart-2-line",
    label: "tracking",
  },
  {
    name: "ModulePerfMyContract",
    perm: "contract",
    tone: "chat",
    icon: "ri:file-list-3-line",
    label: "myContracts",
  },
  {
    name: "ModulePerfPendingSign",
    perm: "contract",
    tone: "workspace",
    icon: "ri:quill-pen-line",
    label: "pendingSign",
  },
  {
    name: "ModulePerfDataCollection",
    perm: "demand",
    tone: "inventory",
    icon: "ri:database-2-line",
    label: "dataCollection",
  },
];

const shortcuts = computed(() =>
  definitions.flatMap((item) => {
    const page = pages.value.get(item.name);
    return page && checkPerm(`module_perf:${item.perm}:query`) ? [{ ...item, page }] : [];
  })
);
const pageTitle = (page: AppRouteRecord) => {
  const shortcut = definitions.find((item) => item.name === page.name);
  return shortcut ? t(`workbench.${shortcut.label}`) : formatMenuTitle(page.meta.title);
};
const recent = computed(() =>
  (visits.visitsByUser[ownerId.value] ?? [])
    .flatMap((visit) => {
      const page = pages.value.get(visit.name);
      return page?.path === visit.path && Number.isFinite(visit.visitedAt) ? [{ page, visit }] : [];
    })
    .slice(0, 3)
);
const formatVisitTime = (time: number) =>
  new Date(time).toLocaleString(locale.value === "en" ? "en-GB" : "zh-CN", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });

const contractItems = computed(() => personal.value?.contract_items ?? []);
const approvalText = (status: string) =>
  t(`module_perf.contract.approvalStatus.${status}`, status);
const signText = (status: string) => t(`module_perf.contract.signStatus.${status}`, status);
const contractDate = (item: WorkbenchContractItem) =>
  (item.signed_time ?? item.updated_time)?.slice(0, 10);

const attainment = computed(() =>
  personal.value?.attainment?.map((row) => ({
    ...row,
    name: t(`module_perf.progressGrade.${row.name}`, row.name),
  }))
);
const sourceNote = computed(() =>
  t(props.data?.welcome.period_code ? "workbench.sourceUnavailable" : "workbench.noPeriod")
);
const metrics = computed(() =>
  [
    {
      label: t("workbench.myContracts"),
      value: personal.value?.contracts,
      icon: "ri:file-list-3-line",
    },
    {
      label: t("workbench.pendingMySignature"),
      value: personal.value?.pending_sign,
      icon: "ri:quill-pen-line",
      tone: "warning" as const,
    },
    {
      label: t("workbench.pendingEvaluation"),
      value: personal.value?.pending_evaluation,
      icon: "ri:task-line",
      tone: "info" as const,
    },
  ].map((item) => ({ ...item, detail: item.value == null ? sourceNote.value : undefined }))
);
</script>

<style scoped>
.shortcut-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: clamp(8px, 0.9vw, 16px);
}

.shortcut-card {
  --shortcut-accent: #e95a3c;

  position: relative;
  display: flex;
  gap: clamp(8px, 0.8vw, 14px);
  align-items: center;
  min-width: 0;
  min-height: 84px;
  padding: clamp(12px, 1.1vw, 18px) clamp(12px, 1.2vw, 20px);
  overflow: hidden;
  font: inherit;
  text-align: left;
  background: var(--el-fill-color-blank);
  border: 1px solid var(--el-border-color-light);
  border-radius: 12px;
  transition:
    border-color 0.18s ease,
    box-shadow 0.18s ease,
    transform 0.18s ease;
}

.shortcut-card::after {
  position: absolute;
  right: -18%;
  bottom: -52px;
  left: -18%;
  height: 96px;
  pointer-events: none;
  content: "";
  background:
    radial-gradient(
      ellipse at 18% 100%,
      color-mix(in srgb, var(--shortcut-accent) 11%, transparent),
      transparent 62%
    ),
    linear-gradient(
      115deg,
      color-mix(in srgb, var(--shortcut-accent) 2%, transparent) 20%,
      color-mix(in srgb, var(--shortcut-accent) 8%, transparent) 82%
    );
  border-radius: 50% 50% 0 0;
}

.shortcut-card > * {
  position: relative;
  z-index: 1;
}

.shortcut-card:hover {
  border-color: color-mix(in srgb, var(--shortcut-accent) 42%, var(--el-border-color));
  box-shadow: 0 6px 16px color-mix(in srgb, var(--shortcut-accent) 12%, transparent);
  transform: translateY(-2px);
}

.shortcut-card:focus-visible {
  outline-color: var(--shortcut-accent);
}

.tone-workspace {
  --shortcut-accent: #e95a3c;
}

.tone-forecast {
  --shortcut-accent: #f59a15;
}

.tone-inventory {
  --shortcut-accent: #2f8de4;
}

.tone-market {
  --shortcut-accent: #7265e8;
}

.tone-report {
  --shortcut-accent: #e74e63;
}

.tone-chat {
  --shortcut-accent: #16a78a;
}

.shortcut-icon {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: clamp(32px, 3vw, 48px);
  height: clamp(32px, 3vw, 48px);
  font-size: clamp(16px, 1.5vw, 24px);
  color: var(--shortcut-accent);
  background: color-mix(in srgb, var(--shortcut-accent) 12%, var(--el-fill-color-blank));
  border-radius: clamp(8px, 0.75vw, 12px);
}

.shortcut-name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  line-height: 1.4;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.shortcut-arrow {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: clamp(22px, 1.8vw, 30px);
  height: clamp(22px, 1.8vw, 30px);
  font-size: clamp(12px, 0.95vw, 15px);
  color: var(--shortcut-accent);
  background: color-mix(in srgb, var(--shortcut-accent) 7%, var(--el-fill-color-blank));
  border: 1px solid color-mix(in srgb, var(--shortcut-accent) 18%, transparent);
  border-radius: 50%;
}

.recent-icon {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 36px;
  height: 36px;
  font-size: 18px;
  color: var(--theme-color);
  background: color-mix(in srgb, var(--theme-color) 8%, var(--el-bg-color));
  border-radius: 9px;
}

.recent-copy strong {
  font-size: 14px;
  font-weight: 500;
  color: var(--el-text-color-primary);
}

.recent-list {
  display: grid;
}

.recent-link {
  display: flex;
  gap: 12px;
  align-items: center;
  width: 100%;
  padding: 12px 8px;
  font: inherit;
  text-align: left;
  background: transparent;
  border: 0;
  border-bottom: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
  transition: background-color 0.15s ease;
}

.recent-link:last-child {
  border-bottom: 0;
}

.recent-link:hover {
  background: var(--el-fill-color-light);
}

.recent-copy {
  display: grid;
  flex: 1;
  gap: 6px;
  min-width: 0;
}

.recent-copy strong {
  overflow-wrap: anywhere;
}

.recent-copy time,
.recent-link > :last-child {
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.recent-link,
.shortcut-card {
  cursor: pointer;
}

.contract-copy {
  display: grid;
  flex: 1;
  gap: 2px;
  min-width: 0;
}

.contract-copy strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 14px;
  font-weight: 500;
  white-space: nowrap;
}

.contract-copy small {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

@media (width < 1350px) {
  .shortcut-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width < 560px) {
  .shortcut-grid {
    grid-template-columns: minmax(0, 1fr);
  }
}
</style>
