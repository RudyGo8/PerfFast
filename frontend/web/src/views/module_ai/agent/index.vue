<template>
  <div class="agent-page" :class="{ 'is-side-collapsed': sideCollapsed }">
    <aside class="agent-side" :aria-label="t('module_ai.agent.sessionHistory')">
      <div class="agent-side__head">
        <div class="agent-side__head-top">
          <strong class="agent-side__title">{{ t("module_ai.agent.sessionHistory") }}</strong>
          <button
            type="button"
            class="agent-side__collapse"
            :aria-label="t('module_ai.agent.collapseSidebar')"
            @click="sideCollapsed = true"
          >
            <svg viewBox="0 0 16 16" width="15" height="15" fill="none" aria-hidden="true">
              <rect
                x="1.75"
                y="2.25"
                width="12.5"
                height="11.5"
                rx="2"
                stroke="currentColor"
                stroke-width="1.3"
              />
              <line x1="6" y1="2.5" x2="6" y2="13.5" stroke="currentColor" stroke-width="1.3" />
            </svg>
          </button>
        </div>

        <ElButton
          class="agent-side__new"
          type="primary"
          :icon="Plus"
          @click="store.newSession('assistant')"
        >
          {{ t("module_ai.agent.newChat") }}
        </ElButton>

        <FaSearchBar
          bare
          :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
          :show-search="false"
          :show-reset="false"
          :show-expand="false"
        >
          <template #keyword>
            <ElInput
              v-model="keyword"
              class="agent-side__search"
              type="search"
              :placeholder="t('module_ai.agent.searchPlaceholder')"
              :prefix-icon="Search"
              clearable
            />
          </template>
        </FaSearchBar>
      </div>

      <div class="agent-side__scroll">
        <ElSkeleton v-if="store.sessionsLoading" class="agent-side__loading" :rows="4" animated />
        <template v-else>
          <div v-for="group in groupedSessions" :key="group.key" class="agent-side__group">
            <div class="agent-side__label">{{ group.label }}</div>
            <div
              v-for="session in group.items"
              :key="session.session_id"
              class="agent-session"
              :class="{ 'is-active': session.session_id === assistant.sessionId }"
            >
              <button
                type="button"
                class="agent-session__open"
                :aria-current="session.session_id === assistant.sessionId ? 'true' : undefined"
                @click="openSession(session.session_id)"
              >
                <span class="agent-session__icon">
                  <ElIcon><ChatRound /></ElIcon>
                </span>
                <span class="agent-session__body">
                  <span class="agent-session__title">{{
                    session.title || t("module_ai.agent.untitled")
                  }}</span>
                  <span class="agent-session__meta">
                    <span v-if="SCENE_LABELS[store.sceneOf(session)]" class="agent-session__scene">
                      {{ SCENE_LABELS[store.sceneOf(session)] }}
                    </span>
                    {{ formatSessionTime(session, group.key) }}
                  </span>
                </span>
              </button>
              <button
                type="button"
                class="agent-session__del"
                :aria-label="
                  t('module_ai.agent.deleteSessionAria', {
                    name: session.title || t('module_ai.agent.untitled'),
                  })
                "
                @click="removeSession(session)"
              >
                <ElIcon><Delete /></ElIcon>
              </button>
            </div>
          </div>
          <div v-if="!groupedSessions.length" class="agent-side__empty">
            {{ keyword.trim() ? t("module_ai.agent.noMatch") : t("module_ai.agent.noHistory") }}
          </div>
        </template>
      </div>

      <div class="agent-side__foot">{{ t("module_ai.agent.sideFoot") }}</div>
    </aside>

    <section class="agent-page__main">
      <header class="agent-head">
        <button
          type="button"
          class="agent-head__toggle"
          :aria-label="
            sideCollapsed
              ? t('module_ai.agent.expandSidebar')
              : t('module_ai.agent.collapseSidebar')
          "
          :aria-expanded="!sideCollapsed"
          @click="sideCollapsed = !sideCollapsed"
        >
          <ElIcon><Expand v-if="sideCollapsed" /><Fold v-else /></ElIcon>
        </button>
        <div class="agent-head__titles">
          <span class="agent-head__avatar" aria-hidden="true"
            ><AgentAvatar scene="assistant" :state="store.runStateOf('assistant')"
          /></span>
          <h1>{{ t("module_ai.agent.title") }}</h1>
          <span class="agent-head__sep">·</span>
          <p>{{ t("module_ai.agent.subtitle") }}</p>
        </div>
        <ElButton
          v-hasPerm="'module_ai:memory:query'"
          class="agent-head__memory"
          text
          @click="memoryVisible = true"
        >
          {{ t("module_ai.agent.memory") }}
        </ElButton>
      </header>

      <AgentChatCore />
    </section>

    <MemoryDrawer v-model="memoryVisible" />
  </div>
</template>

<script setup lang="ts">
import { computed, onActivated, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { ChatRound, Delete, Expand, Fold, Plus, Search } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";

import AgentChatCore from "@/components/ai-agent/AgentChatCore.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import MemoryDrawer from "@/components/ai-agent/MemoryDrawer.vue";
import type { AgentSession } from "@/api/module_ai/agent";
import { setAgentScene } from "@/components/ai-agent/context";
import { useAgentStore } from "@stores";

defineOptions({ name: "AiAgent" });

const { t } = useI18n();

// 完整问答页是独立场景：每次进入（含 KeepAlive 恢复）都按问答页归类。
onMounted(() => setAgentScene("assistant"));
onActivated(() => setAgentScene("assistant"));

// 会话场景标签：页面/工作台等入口产生的会话与问答页共用同一列表，只做归类提示。
const SCENE_LABELS: Record<string, string> = {
  assistant: t("module_ai.agent.scene.assistant"),
  floating: t("module_ai.agent.scene.floating"),
  embedded: t("module_ai.agent.scene.embedded"),
  strategy: t("module_ai.agent.scene.strategy"),
  data: t("module_ai.agent.scene.data"),
  workbench: t("module_ai.agent.scene.workbench"),
  index: t("module_ai.agent.scene.index"),
  contract: t("module_ai.agent.scene.contract"),
  evaluation: t("module_ai.agent.scene.evaluation"),
};

const store = useAgentStore();
// 问答页是独立入口：会话列表、运行态与消息都只取 assistant 频道。
const assistant = computed(() => store.channel("assistant"));
const assistantSessions = computed(() => store.sessionsFor("assistant"));
const route = useRoute();
const router = useRouter();

const keyword = ref("");
const sideCollapsed = ref(false);
const memoryVisible = ref(false);

type SessionPeriodKey = "today" | "yesterday" | "last7Days" | "last30Days" | "older";

interface SessionGroup {
  key: SessionPeriodKey;
  label: string;
  items: AgentSession[];
}

const PERIODS: Array<{ key: SessionPeriodKey; label: string }> = [
  { key: "today", label: t("module_ai.agent.period.today") },
  { key: "yesterday", label: t("module_ai.agent.period.yesterday") },
  { key: "last7Days", label: t("module_ai.agent.period.last7Days") },
  { key: "last30Days", label: t("module_ai.agent.period.last30Days") },
  { key: "older", label: t("module_ai.agent.period.older") },
];

function sessionTime(session: AgentSession): string {
  return session.last_active_time || session.created_time || "";
}

function resolvePeriod(iso: string, todayStart: number): SessionPeriodKey {
  const time = new Date(iso).getTime();
  if (!iso || Number.isNaN(time)) return "older";
  const dayMs = 86_400_000;
  if (time >= todayStart) return "today";
  if (time >= todayStart - dayMs) return "yesterday";
  if (time >= todayStart - 7 * dayMs) return "last7Days";
  if (time >= todayStart - 30 * dayMs) return "last30Days";
  return "older";
}

// 按最近活跃时间分组；与 SopFast 一致，标题过滤在分组前完成。
const groupedSessions = computed<SessionGroup[]>(() => {
  const search = keyword.value.trim().toLowerCase();
  const filtered = search
    ? assistantSessions.value.filter((item) =>
        (item.title || t("module_ai.agent.untitled")).toLowerCase().includes(search)
      )
    : assistantSessions.value;
  if (!filtered.length) return [];
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const buckets: Record<SessionPeriodKey, AgentSession[]> = {
    today: [],
    yesterday: [],
    last7Days: [],
    last30Days: [],
    older: [],
  };
  for (const session of filtered)
    buckets[resolvePeriod(sessionTime(session), todayStart)].push(session);
  return PERIODS.filter(({ key }) => buckets[key].length).map(({ key, label }) => ({
    key,
    label,
    items: buckets[key],
  }));
});

function formatSessionTime(session: AgentSession, period: SessionPeriodKey): string {
  const iso = sessionTime(session);
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  if (period === "today") {
    return `${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
  }
  const month = date.getMonth() + 1;
  const day = date.getDate();
  if (period === "older" && date.getFullYear() !== new Date().getFullYear()) {
    return t("module_ai.agent.dateFull", { year: date.getFullYear(), month, day });
  }
  return t("module_ai.agent.dateShort", { month, day });
}

async function openSession(sessionId: string) {
  await store.openSession("assistant", sessionId);
  if (assistant.value.sessionId === sessionId && route.query.session_id !== sessionId) {
    await router.replace({ path: route.path, query: { ...route.query, session_id: sessionId } });
  }
}

async function removeSession(session: AgentSession) {
  try {
    await ElMessageBox.confirm(
      t("module_ai.agent.deleteConfirm", {
        name: session.title || t("module_ai.agent.untitled"),
      }),
      t("module_ai.agent.deleteTitle"),
      {
        type: "warning",
        confirmButtonText: t("common.delete"),
        cancelButtonText: t("common.cancel"),
      }
    );
  } catch {
    return;
  }
  await store.removeSession(session.session_id);
  ElMessage.success(t("module_ai.agent.deleted"));
}

onMounted(async () => {
  await store.loadSessions();
  const sessionId = typeof route.query.session_id === "string" ? route.query.session_id : "";
  if (sessionId && sessionId !== assistant.value.sessionId)
    await store.openSession("assistant", sessionId);
});
</script>

<style scoped>
.agent-page {
  --agent-side-width: clamp(236px, 16vw, 272px);

  display: flex;
  width: 100%;
  min-width: 0;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: var(--el-bg-color-page);
}

.agent-side {
  display: flex;
  flex: none;
  flex-direction: column;
  width: var(--agent-side-width);
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  background: var(--el-fill-color-lighter);
  border-right: 1px solid var(--el-border-color-lighter);
}

.agent-page.is-side-collapsed .agent-side {
  display: none;
}

.agent-side__head {
  flex: none;
  padding: 14px 14px 10px;
}

.agent-side__head-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 2px;
}

.agent-side__title {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-bold);
  color: var(--el-text-color-primary);
}

.agent-side__collapse {
  display: grid;
  place-items: center;
  width: 28px;
  height: 28px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 7px;
}

.agent-side__collapse:hover {
  color: var(--el-text-color-primary);
  background: var(--el-fill-color);
}

.agent-side__new {
  width: 100%;
  margin: 12px 0 10px;
}

.agent-side__search :deep(.el-input__wrapper) {
  background: var(--el-bg-color);
  border-radius: 8px;
  box-shadow: 0 0 0 1px var(--el-border-color-lighter) inset;
}

.agent-side__scroll {
  flex: 1;
  min-height: 0;
  padding-bottom: 8px;
  overflow-y: auto;
  overscroll-behavior: contain;
}

.agent-side__loading {
  padding: 8px 14px;
}

.agent-side__label {
  padding: 8px 16px 6px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-placeholder);
}

.agent-session {
  position: relative;
  margin: 0 10px 4px;
  border-radius: 9px;
  transition: background-color 0.15s ease;
}

.agent-session:hover {
  background: var(--el-fill-color);
}

.agent-session.is-active {
  background: var(--el-fill-color-light);
}

.agent-session__open {
  display: flex;
  gap: 9px;
  align-items: flex-start;
  width: 100%;
  padding: 10px 30px 10px 10px;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.agent-session__icon {
  display: grid;
  flex: none;
  place-items: center;
  width: 18px;
  margin-top: 2px;
  font-size: var(--font-size-body);
  color: var(--el-text-color-secondary);
}

.agent-session.is-active .agent-session__icon,
.agent-session.is-active .agent-session__title {
  color: var(--brand-orange-ink);
}

.agent-session__body {
  display: block;
  flex: 1;
  min-width: 0;
}

.agent-session__title {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-medium);
  line-height: 1.4;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.agent-session__meta {
  display: block;
  margin-top: 3px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.agent-session__scene {
  padding: 0 5px;
  margin-right: 4px;
  font-size: var(--font-size-caption);
  color: var(--brand-orange-ink);
  background: var(--brand-orange-soft);
  border-radius: 4px;
}

.agent-session__del {
  position: absolute;
  top: 9px;
  right: 6px;
  display: grid;
  place-items: center;
  padding: 5px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
  opacity: 0;
  transition:
    opacity 0.15s ease,
    color 0.15s ease,
    background-color 0.15s ease;
}

.agent-session:hover .agent-session__del,
.agent-session:focus-within .agent-session__del {
  opacity: 1;
}

.agent-session__del:hover {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}

.agent-side__empty {
  padding: 32px 16px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  text-align: center;
}

.agent-side__foot {
  flex: none;
  padding: 11px 16px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
  border-top: 1px solid var(--el-border-color-lighter);
}

.agent-page__main {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  background: var(--el-bg-color);
}

.agent-head {
  display: flex;
  flex: none;
  gap: 10px;
  align-items: center;
  height: 54px;
  padding: 0 20px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.agent-head__toggle {
  display: grid;
  flex: none;
  place-items: center;
  width: 32px;
  height: 32px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
}

.agent-head__toggle:hover {
  color: var(--el-text-color-primary);
  background: var(--el-fill-color);
}

.agent-head__memory {
  flex: none;
  margin-left: auto;
}

.agent-head__titles {
  display: flex;
  gap: 8px;
  align-items: baseline;
  min-width: 0;
  overflow: hidden;
}

.agent-head__avatar {
  display: block;
  flex: none;
  align-self: center;
  width: 30px;
  height: 30px;
}

.agent-head__titles h1 {
  flex: none;
  margin: 0;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.agent-head__sep {
  flex: none;
  color: var(--el-text-color-placeholder);
}

.agent-head__titles p {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

@media (width < 900px) {
  .agent-page {
    --agent-side-width: 200px;
  }
}

@media (width < 640px) {
  .agent-side {
    display: none;
  }
}
</style>
