<template>
  <div class="agent-page">
    <aside class="agent-page__sessions" aria-label="会话列表">
      <header class="agent-page__sessions-head">
        <strong>会话</strong>
        <ElButton text :icon="Plus" @click="store.newSession()">新建</ElButton>
      </header>
      <div v-if="store.sessionsLoading" class="agent-page__sessions-loading">
        <ElSkeleton :rows="4" animated />
      </div>
      <div v-else class="agent-page__sessions-list">
        <button
          v-for="session in store.sessions"
          :key="session.session_id"
          type="button"
          class="agent-session"
          :class="{ 'is-active': session.session_id === store.activeSessionId }"
          @click="openSession(session.session_id)"
        >
          <span class="agent-session__title">{{ session.title || "未命名会话" }}</span>
          <span class="agent-session__meta">
            {{ session.message_count }} 条 · {{ formatTime(session.last_active_time) }}
          </span>
        </button>
        <ElEmpty
          v-if="!store.sessions.length"
          description="还没有会话，直接提问即可创建"
          :image-size="60"
        />
      </div>
    </aside>

    <section class="agent-page__main">
      <AgentChatCore mode="page" />
    </section>
  </div>
</template>

<script setup lang="ts">
import { onMounted } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Plus } from "@element-plus/icons-vue";

import AgentChatCore from "@/components/ai-agent/AgentChatCore.vue";
import { useAgentStore } from "@stores";

defineOptions({ name: "AiAgent" });

const store = useAgentStore();
const route = useRoute();
const router = useRouter();

function formatTime(value?: string) {
  if (!value) return "—";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : date.toLocaleString("zh-CN", { hour12: false });
}

async function openSession(sessionId: string) {
  await store.openSession(sessionId);
  if (route.query.session_id !== sessionId) {
    await router.replace({ path: route.path, query: { ...route.query, session_id: sessionId } });
  }
}

onMounted(async () => {
  await store.loadSessions();
  const sessionId = typeof route.query.session_id === "string" ? route.query.session_id : "";
  if (sessionId) await store.openSession(sessionId);
});
</script>

<style scoped>
.agent-page {
  display: flex;
  width: 100%;
  min-width: 0;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: var(--el-bg-color-page);
}

.agent-page__sessions {
  display: flex;
  flex: none;
  flex-direction: column;
  width: 264px;
  min-height: 0;
  background: var(--el-bg-color);
  border-right: 1px solid var(--el-border-color-lighter);
}

.agent-page__sessions-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 12px 14px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.agent-page__sessions-head strong {
  font-size: 14px;
}

.agent-page__sessions-loading {
  padding: 12px;
}

.agent-page__sessions-list {
  flex: 1;
  min-height: 0;
  padding: 8px;
  overflow-y: auto;
}

.agent-session {
  display: flex;
  flex-direction: column;
  gap: 3px;
  width: 100%;
  padding: 9px 10px;
  margin-bottom: 4px;
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 8px;
}

.agent-session:hover {
  background: var(--el-fill-color-light);
}

.agent-session.is-active {
  background: color-mix(in srgb, var(--el-color-primary) 14%, var(--el-bg-color));
  border-color: color-mix(in srgb, var(--el-color-primary) 35%, var(--el-border-color));
}

.agent-session__title {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 13px;
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.agent-session__meta {
  font-size: 11px;
  color: var(--el-text-color-secondary);
}

.agent-page__main {
  flex: 1;
  min-width: 0;
  min-height: 0;
}

@media (width < 900px) {
  .agent-page__sessions {
    width: 200px;
  }
}

@media (width < 640px) {
  .agent-page__sessions {
    display: none;
  }
}
</style>
