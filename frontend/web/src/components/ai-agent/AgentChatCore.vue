<template>
  <div class="agent-chat" :class="{ 'is-compact': compact }">
    <div
      ref="scroller"
      class="agent-chat__messages"
      :class="{ 'is-empty': !store.messages.length }"
      aria-live="polite"
    >
      <div v-if="!store.messages.length" class="agent-chat__welcome">
        <AgentAvatar class="agent-chat__welcome-avatar" scene="assistant" />
        <h2>我们从哪里开始？</h2>
        <!-- 快捷提问由后端按当前身份权限与页面场景生成，只展示可执行的能力。 -->
        <div v-if="store.suggestions.length" class="agent-chat__suggestions">
          <button
            v-for="item in store.suggestions"
            :key="item.id"
            type="button"
            class="agent-chat__suggestion"
            :disabled="store.busy"
            @click="ask(item.prompt)"
          >
            {{ item.label }}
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
          <div v-if="!message.pending && message.content" class="agent-chat__message-actions">
            <span title="复制回答"><FaCopyButton :text="message.content" /></span>
          </div>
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
              (message.artifacts?.length ||
                message.evidence?.length ||
                message.verification?.length ||
                message.knowledge?.length)
            "
            :evidence="message.evidence"
            :verification="message.verification"
            :knowledge="message.knowledge"
            :artifacts="message.artifacts"
          />
        </article>
      </template>
    </div>

    <footer class="agent-chat__composer" :class="{ 'is-empty': !store.messages.length }">
      <div class="agent-chat__composer-box">
        <ElInput
          v-model="draft"
          type="textarea"
          :autosize="compact ? { minRows: 1, maxRows: 4 } : { minRows: 2, maxRows: 6 }"
          resize="none"
          :disabled="store.busy"
          :placeholder="
            placeholder || '输入业务问题，例如：总结当前页面的关键信息、有哪些需要关注的风险…'
          "
          @keydown.enter.exact.prevent="submit"
        />
        <div class="agent-chat__composer-bar">
          <span class="agent-chat__composer-tip"
            >页面上下文会随问题发送，身份与数据权限由后端判定</span
          >
          <div class="agent-chat__composer-actions">
            <button
              v-if="store.busy"
              type="button"
              class="agent-chat__btn agent-chat__btn--stop"
              @click="store.stop()"
            >
              <ElIcon><Close /></ElIcon>
              <span>停止</span>
            </button>
            <button
              v-else
              type="button"
              class="agent-chat__btn agent-chat__btn--send"
              :class="{ 'is-ready': draft.trim() }"
              :disabled="!draft.trim()"
              @click="submit"
            >
              <ElIcon><Promotion /></ElIcon>
              <span>发送</span>
            </button>
          </div>
        </div>
      </div>
      <p class="agent-chat__hint">
        Enter 发送 · Shift + Enter 换行 · 关键业务结论请结合回答依据核对
      </p>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { nextTick, onMounted, ref, watch } from "vue";
import { Close, Promotion } from "@element-plus/icons-vue";

import AgentAvatar from "./AgentAvatar.vue";
import AgentResultRenderer from "./AgentResultRenderer.vue";
import AgentTrace from "./AgentTrace.vue";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import { agentPageContext } from "./context";
import { useAgentStore } from "@stores";

defineOptions({ name: "AgentChatCore" });

const props = withDefaults(
  defineProps<{
    /** 嵌入抽屉等窄容器：收起欢迎区与提示文案，只保留一问一答和输入框 */
    compact?: boolean;
    placeholder?: string;
    /** 随问题发送的业务上下文（周期、部门、范围等），仍以服务端权限为准 */
    context?: Record<string, unknown>;
  }>(),
  { compact: false, placeholder: "", context: undefined }
);

const store = useAgentStore();
const draft = ref("");
const scroller = ref<HTMLElement>();

async function submit() {
  const text = draft.value.trim();
  if (!text || store.busy) return;
  draft.value = "";
  await store.send(text, props.context);
}

/** 快捷提问与手动输入走同一条 SSE 链路，不额外增加模型调用。 */
async function ask(prompt: string) {
  if (store.busy || !prompt) return;
  await store.send(prompt, props.context);
}

defineExpose({ ask });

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

// 页面切换或筛选变化后重新取当前身份可用的快捷提问；相同页面由 store 去重。
// 紧凑模式没有欢迎区，不展示后端快捷提问，也不再额外发请求。
watch(
  () => `${agentPageContext.path ?? ""}|${JSON.stringify(agentPageContext.filters ?? {})}`,
  () => {
    if (!props.compact) void store.loadSuggestions();
  }
);

onMounted(() => {
  if (!store.sessions.length) void store.loadSessions();
  if (!props.compact) void store.loadSuggestions();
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

.agent-chat__messages {
  flex: 1;
  min-height: 0;
  padding: 24px 32px 16px;
  overflow-y: auto;
  scrollbar-gutter: stable both-edges;
  overscroll-behavior: contain;
}

/* 与 SopFast 一致：空态消息区收缩到内容高度，输入区撑满剩余空间。 */
.agent-chat__messages.is-empty {
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  justify-content: flex-end;
  padding-top: clamp(32px, 14vh, 140px);
  padding-bottom: clamp(16px, 2.2vh, 24px);
  overflow: visible;
}

.agent-chat__composer.is-empty {
  flex: 1;
  padding-top: 0;
}

.agent-chat__welcome {
  width: 100%;
  max-width: 920px;
  margin: 0 auto;
  text-align: center;
}

.agent-chat__welcome-avatar {
  width: 64px;
  height: 64px;
  margin: 0 auto clamp(12px, 2vh, 18px);
}

.agent-chat__welcome h2 {
  margin: 0;
  font-size: clamp(20px, 2.2cqi, 26px);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
  letter-spacing: -0.3px;
}

.agent-chat__suggestions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: center;
  max-width: 640px;
  margin: 18px auto 0;
}

.agent-chat__suggestion {
  padding: 7px 14px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 999px;
  transition:
    color 0.15s ease,
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.agent-chat__suggestion:hover:not(:disabled) {
  color: var(--brand-orange-ink);
  background: var(--brand-orange-soft);
  border-color: var(--brand-orange);
}

.agent-chat__suggestion:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.agent-chat__user {
  width: fit-content;
  max-width: 84%;
  padding: 9px 12px;
  margin: 0 0 14px auto;
  font-size: var(--font-size-data);
  line-height: 1.6;
  color: var(--el-color-white);
  white-space: pre-wrap;
  background: var(--brand-orange-strong);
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
  font-size: var(--font-size-data);
  line-height: 1.7;
  color: var(--el-text-color-primary);
}

.agent-chat__message-actions {
  display: flex;
  justify-content: flex-end;
  margin-top: -4px;
}

.agent-chat__message-actions :deep(.el-button) {
  padding: 2px;
  color: var(--el-text-color-placeholder);
}

.agent-chat__message-actions :deep(.el-button:hover) {
  color: var(--brand-orange-ink);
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
  background: var(--brand-orange);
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
  flex: none;
  padding: 12px 32px 16px;
}

.agent-chat__composer-box {
  max-width: 920px;
  padding: 8px 10px 8px 12px;
  margin: 0 auto;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 14px;
  box-shadow: 0 4px 16px rgb(15 23 42 / 6%);
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.agent-chat__composer-box:focus-within {
  border-color: var(--brand-orange);
  box-shadow: 0 4px 20px rgb(15 23 42 / 9%);
}

.agent-chat__composer-box :deep(.el-textarea__inner) {
  padding: 4px 2px;
  font-size: var(--font-size-data);
  line-height: 1.7;
  background: transparent;
  border: 0;
  box-shadow: none;
}

.agent-chat__composer-bar {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding-top: 4px;
}

.agent-chat__composer-tip {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
  white-space: nowrap;
}

.agent-chat__composer-actions {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
}

.agent-chat__btn {
  display: inline-flex;
  gap: 5px;
  align-items: center;
  padding: 7px 14px;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid transparent;
  border-radius: 9px;
  transition:
    color 0.15s ease,
    background-color 0.15s ease;
}

.agent-chat__btn--send:disabled {
  cursor: not-allowed;
  opacity: 0.55;
}

.agent-chat__btn--send.is-ready {
  color: var(--el-color-white);
  background: var(--brand-orange-strong);
}

.agent-chat__btn--send.is-ready:hover {
  background: var(--brand-orange-hover);
}

.agent-chat__btn--stop {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}

.agent-chat__hint {
  max-width: 920px;
  margin: 8px auto 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
  text-align: center;
}

/* 紧凑模式：嵌入抽屉底部，无消息时只留输入框，有消息时在上方滚动展示问答。 */
.agent-chat.is-compact .agent-chat__messages {
  padding: 12px 20px 8px;
}

.agent-chat.is-compact .agent-chat__messages.is-empty {
  display: none;
}

.agent-chat.is-compact .agent-chat__welcome {
  display: none;
}

.agent-chat.is-compact .agent-chat__composer {
  padding: 10px 20px 14px;
}

.agent-chat.is-compact .agent-chat__composer-box {
  position: relative;
  max-width: none;
  padding: 6px 8px 6px 12px;
  border-radius: 12px;
}

.agent-chat.is-compact .agent-chat__composer-box :deep(.el-textarea__inner) {
  padding: 4px 44px 4px 2px;
  line-height: 1.6;
}

/* 发送按钮贴到输入框右下角，抽屉底部保持单行高度 */
.agent-chat.is-compact .agent-chat__composer-bar {
  position: absolute;
  right: 8px;
  bottom: 6px;
  padding: 0;
}

.agent-chat.is-compact .agent-chat__composer-tip,
.agent-chat.is-compact .agent-chat__hint {
  display: none;
}

/* 抽屉里只保留图标按钮，输入框才能保持单行高度。 */
.agent-chat.is-compact .agent-chat__btn {
  padding: 8px;
  border-radius: 999px;
}

.agent-chat.is-compact .agent-chat__btn span {
  display: none;
}

.agent-chat.is-compact .agent-chat__btn--send.is-ready {
  background: var(--insight-accent, var(--brand-orange-strong));
}

.agent-chat.is-compact .agent-chat__btn--send.is-ready:hover {
  background: color-mix(in srgb, var(--insight-accent, var(--brand-orange-strong)) 82%, #000);
}
</style>
