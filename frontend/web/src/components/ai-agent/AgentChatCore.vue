<template>
  <div class="agent-chat" :class="{ 'is-floating': mode === 'floating' }">
    <header v-if="mode === 'page'" class="agent-chat__bar">
      <div class="agent-chat__title">
        <strong>{{ store.sessionTitle || "新会话" }}</strong>
        <span>{{ pageLabel }}</span>
      </div>
      <div class="agent-chat__actions">
        <ElButton text :icon="Plus" @click="store.newSession()">新会话</ElButton>
        <ElButton
          text
          :icon="Refresh"
          :loading="store.sessionsLoading"
          @click="store.loadSessions()"
          >刷新会话</ElButton
        >
      </div>
    </header>

    <div ref="scroller" class="agent-chat__messages" aria-live="polite">
      <div v-if="!store.messages.length" class="agent-chat__empty">
        <div class="agent-chat__empty-icon">AI</div>
        <h3>通用智能助手</h3>
        <p>基于页面上下文理解问题；回答只使用工具返回并经证据核验的事实。</p>
        <div class="agent-chat__prompts">
          <button
            v-for="prompt in quickPrompts"
            :key="prompt"
            type="button"
            @click="usePrompt(prompt)"
          >
            {{ prompt }}
          </button>
        </div>
      </div>

      <template v-for="message in store.messages" :key="message.id">
        <div v-if="message.role === 'user'" class="agent-chat__user">{{ message.content }}</div>
        <article v-else class="agent-chat__assistant">
          <AgentTrace :message="message" />
          <FaMarkdownRenderer
            v-if="message.content"
            :content="message.content"
            class="agent-chat__markdown"
          />
          <div v-else-if="message.pending" class="agent-chat__typing"><span /><span /><span /></div>
          <ElAlert
            v-if="message.error"
            type="warning"
            :closable="false"
            show-icon
            class="agent-chat__error"
          >
            <template #title>{{ message.error }}</template>
            <ElButton
              v-if="!message.pending && message.question"
              size="small"
              text
              type="primary"
              @click="store.retry(String(message.id || ''))"
            >
              重试
            </ElButton>
          </ElAlert>
          <AgentResultRenderer
            v-if="
              !message.pending &&
              (message.evidence?.length ||
                message.verification?.length ||
                message.knowledge?.length)
            "
            :evidence="message.evidence"
            :verification="message.verification"
            :knowledge="message.knowledge"
          />
        </article>
      </template>
    </div>

    <footer class="agent-chat__composer">
      <ElInput
        v-model="draft"
        type="textarea"
        :autosize="{ minRows: 2, maxRows: 5 }"
        resize="none"
        :disabled="store.busy"
        placeholder="输入问题；页面上下文会随请求发送，身份与数据权限由后端判定"
        @keydown.enter.exact.prevent="submit"
      />
      <div class="agent-chat__composer-actions">
        <span>Enter 发送 · Shift+Enter 换行</span>
        <div class="flex gap-2">
          <ElButton v-if="store.busy" @click="store.stop()">停止</ElButton>
          <ElButton v-else type="primary" :disabled="!draft.trim()" @click="submit">发送</ElButton>
        </div>
      </div>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { Plus, Refresh } from "@element-plus/icons-vue";

import { agentPageContext } from "./context";
import AgentResultRenderer from "./AgentResultRenderer.vue";
import AgentTrace from "./AgentTrace.vue";
import { useAgentStore } from "@stores";

defineOptions({ name: "AgentChatCore" });
const props = withDefaults(defineProps<{ mode?: "page" | "floating" }>(), { mode: "page" });

const store = useAgentStore();
const draft = ref("");
const scroller = ref<HTMLElement>();

const pageLabel = computed(() => {
  const context = agentPageContext as Record<string, any>;
  return [context.title, context.entity].filter(Boolean).join(" · ") || "通用问答";
});

const quickPrompts = computed(() => {
  const title = String((agentPageContext as Record<string, any>).title || "");
  return [
    title ? `总结「${title}」页面的关键信息` : "总结当前页面的关键信息",
    "列出需要关注的风险、异常或缺口",
    "解释这些数据的口径、来源与适用范围",
  ];
});

function usePrompt(prompt: string) {
  draft.value = prompt;
  void submit();
}

async function submit() {
  const text = draft.value.trim();
  if (!text || store.busy) return;
  draft.value = "";
  await store.send(text);
}

function scrollToBottom() {
  void nextTick(() => {
    const element = scroller.value;
    if (element) element.scrollTop = element.scrollHeight;
  });
}

watch(() => {
  const last = store.messages[store.messages.length - 1];
  return `${store.messages.length}:${last?.content?.length ?? 0}:${last?.pending ?? false}`;
}, scrollToBottom);

onMounted(() => {
  if (props.mode !== "floating" && !store.sessions.length) void store.loadSessions();
  scrollToBottom();
});
</script>

<style scoped>
.agent-chat {
  display: flex;
  flex-direction: column;
  width: 100%;
  height: 100%;
  min-height: 0;
  overflow: hidden;
  background: var(--el-bg-color);
}

.agent-chat__bar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.agent-chat__title {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.agent-chat__title strong {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 14px;
  white-space: nowrap;
}

.agent-chat__title span {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.agent-chat__actions {
  display: flex;
  flex: none;
  gap: 4px;
}

.agent-chat__messages {
  flex: 1;
  min-height: 0;
  padding: 16px;
  overflow-y: auto;
}

.agent-chat__empty {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  height: 100%;
  min-height: 240px;
  text-align: center;
}

.agent-chat__empty-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  margin-bottom: 10px;
  font-size: 14px;
  font-weight: 700;
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 50%;
}

.agent-chat__empty h3 {
  margin: 0 0 4px;
  font-size: 15px;
}

.agent-chat__empty p {
  max-width: 420px;
  margin: 0 0 14px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.agent-chat__prompts {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  max-width: 560px;
}

.agent-chat__prompts button {
  padding: 6px 10px;
  font-size: 12px;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-light);
  border-radius: 999px;
  transition:
    color 0.15s ease,
    border-color 0.15s ease;
}

.agent-chat__prompts button:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary-light-5);
}

.agent-chat__user {
  width: fit-content;
  max-width: 84%;
  padding: 9px 12px;
  margin: 0 0 14px auto;
  font-size: 13px;
  line-height: 1.6;
  color: var(--el-color-white);
  white-space: pre-wrap;
  background: var(--el-color-primary);
  border-radius: 12px 12px 3px;
}

.agent-chat__assistant {
  display: flex;
  flex-direction: column;
  gap: 8px;
  max-width: 96%;
  margin: 0 0 16px;
}

.agent-chat__markdown {
  font-size: 13px;
  line-height: 1.7;
  color: var(--el-text-color-primary);
}

.agent-chat__error {
  margin: 0;
}

.agent-chat__typing {
  display: flex;
  gap: 4px;
  padding: 4px 0;
}

.agent-chat__typing span {
  width: 6px;
  height: 6px;
  background: var(--el-color-primary);
  border-radius: 50%;
  animation: agent-typing 1.2s ease-in-out infinite;
}

.agent-chat__typing span:nth-child(2) {
  animation-delay: 0.15s;
}

.agent-chat__typing span:nth-child(3) {
  animation-delay: 0.3s;
}

@keyframes agent-typing {
  0%,
  100% {
    opacity: 0.3;
    transform: translateY(0);
  }

  50% {
    opacity: 1;
    transform: translateY(-3px);
  }
}

.agent-chat__composer {
  padding: 10px 14px 12px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.agent-chat__composer-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding-top: 6px;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.is-floating .agent-chat__messages {
  padding: 12px;
}

.is-floating .agent-chat__composer {
  padding: 8px 10px 10px;
}
</style>
