<template>
  <div
    ref="scroller"
    class="agent-chat__messages"
    :class="{ 'is-compact': compact, 'agent-ai-compact': compact }"
    :aria-label="$t('aiAgent.thread.conversationAria')"
    @scroll.passive="trackScroll"
    @wheel.passive="onWheel"
    @click.capture="pauseForDetails"
  >
    <div ref="thread" class="agent-thread">
      <template v-for="message in messages" :key="message.id">
        <div v-if="message.role === 'user'" class="agent-thread__question">
          <div class="agent-chat__user">
            <ElIcon class="agent-thread__sender" aria-hidden="true"><User /></ElIcon>
            <span>{{ message.content }}</span>
            <div
              v-if="message.question && message === messages.at(-1)"
              class="agent-thread__resend"
            >
              {{ $t("aiAgent.thread.incomplete") }}
              <ElButton size="small" text :disabled="busy" @click="emit('retry', message)">{{
                $t("aiAgent.thread.retry")
              }}</ElButton>
            </div>
          </div>
        </div>
        <article v-else class="agent-chat__assistant">
          <div class="agent-thread__answer">
            <AgentTrace :message="message" :focus-artifacts="focusArtifacts">
              <template #avatar>
                <AgentAvatar
                  :size="scene === 'floating' || scene === 'assistant' ? 32 : 30"
                  class="agent-thread__avatar"
                  :scene="scene"
                  :agent="messageAgent(message)"
                  :state="message.state"
                />
              </template>
              <template #default="{ body }">
                <FaMarkdownRenderer v-if="body" :content="body" class="agent-chat__markdown" />
              </template>
              <template #result
                ><AgentResultRenderer
                  v-if="
                    message.artifacts?.length ||
                    message.evidence?.length ||
                    message.verification?.length ||
                    message.knowledge?.length
                  "
                  :compact="compact"
                  :collapse-details="collapseDetails"
                  :focus-artifacts="focusArtifacts"
                  :question="message.question"
                  :pending="message.pending"
                  :evidence="message.evidence"
                  :verification="message.verification"
                  :knowledge="message.knowledge"
                  :artifacts="message.artifacts"
                /> </template
            ></AgentTrace>
            <div v-if="!message.pending" class="agent-chat__message-actions">
              <span v-if="message.content" :title="$t('aiAgent.thread.copyAnswer')"
                ><FaCopyButton :text="message.content"
                  ><ElIcon :aria-label="$t('aiAgent.thread.copyAnswer')"
                    ><DocumentCopy /></ElIcon></FaCopyButton
              ></span>
              <span v-if="message.error" role="status" :class="{ 'is-error': !message.stopped }">{{
                message.error
              }}</span>
              <ElButton
                v-if="message.error && message.question"
                data-testid="retry-analysis"
                size="small"
                :disabled="busy"
                text
                @click="emit('retry', message)"
                >{{ $t("aiAgent.thread.retry") }}</ElButton
              >
            </div>
          </div>
        </article>
      </template>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useAgentStore, type AgentChatMessage } from "@stores";
import { User, DocumentCopy } from "@element-plus/icons-vue";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import FaMarkdownRenderer from "@/components/display/fa-markdown-renderer/index.vue";
import AgentAvatar from "./AgentAvatar.vue";
import AgentTrace from "./AgentTrace.vue";
import AgentResultRenderer from "./AgentResultRenderer.vue";
import type { AgentScene } from "./context";
import { resolveRunIdentity } from "./identity";

const props = defineProps<{
  scene: AgentScene;
  compact?: boolean;
  collapseDetails?: boolean;
  focusArtifacts?: boolean;
}>();
const emit = defineEmits<{ retry: [message: AgentChatMessage] }>();
const store = useAgentStore();
// 对话记录按入口场景隔离：这里只读写本入口自己的频道。
const channel = computed(() => store.channel(props.scene));
const messages = computed(() => channel.value.messages);
const busy = computed(() => channel.value.busy);
// 回答头像按真实执行主体取，不把专业 Agent 的回答统一归给智汇；完成状态由 Trace 展示。
function messageIdentity(message: AgentChatMessage) {
  return resolveRunIdentity({
    agents: message.trace?.agents,
    tasks: message.tasks,
    steps: message.steps,
  });
}

function messageAgent(message: AgentChatMessage) {
  return messageIdentity(message).primary;
}
const scroller = ref<HTMLElement>();
const thread = ref<HTMLElement>();
let follow = true;
let autoTop = -1;
let observer: ResizeObserver | undefined;
function pauseForDetails(event: MouseEvent) {
  if (event.target instanceof Element && event.target.closest("summary")) follow = false;
}
function onWheel(event: WheelEvent) {
  if (
    event.deltaY < 0 &&
    scroller.value &&
    scroller.value.scrollHeight > scroller.value.clientHeight
  )
    follow = false;
  else if (event.deltaY > 0) trackScroll();
}
function trackScroll() {
  const el = scroller.value;
  if (el && el.scrollTop !== autoTop)
    follow = el.scrollHeight - el.scrollTop - el.clientHeight <= 4;
}
function scrollToEnd() {
  const el = scroller.value;
  if (!el || !follow) return;
  // 长表格和图表不应把本轮结论推离视口。正文很长时仍跟随最后一行。
  const answer = thread.value?.lastElementChild;
  const result = answer?.querySelector(".agent-result");
  if (answer && result) {
    const origin = el.getBoundingClientRect().top - el.scrollTop;
    const start = answer.getBoundingClientRect().top - origin - 12;
    const bodyEnd = result.getBoundingClientRect().top - origin;
    const preview = Math.min(el.clientHeight / 3, 160);
    el.scrollTop = Math.max(0, start, bodyEnd - el.clientHeight + preview);
  } else el.scrollTop = el.scrollHeight;
  autoTop = el.scrollTop;
}
// 同时覆盖 Markdown、表格异步布局和输入框高度变化，避免每个 token 读取布局。
onMounted(() => {
  observer = new ResizeObserver(scrollToEnd);
  observer.observe(thread.value!);
  observer.observe(scroller.value!);
  scrollToEnd();
});
onBeforeUnmount(() => observer?.disconnect());
// 最后一帧可能只更新状态，不改变内容高度。
watch(() => messages.value.at(-1)?.pending, scrollToEnd, { flush: "post" });
watch(
  () => messages.value.at(-1)?.id,
  () => {
    follow = true;
    scrollToEnd();
  },
  { flush: "post" }
);
</script>

<style scoped>
.agent-chat__messages {
  --avatar-size: 32px;

  flex: 1 1 auto;
  min-height: 0;
  padding: 24px 32px 16px;
  overflow: auto;
  overflow-anchor: none;
  scrollbar-gutter: stable both-edges;
  overscroll-behavior: contain;
}

.agent-chat__messages.is-compact {
  padding: 16px;
  scrollbar-gutter: auto;
}

.agent-thread {
  max-width: 960px;
  margin-inline: auto;
  container-type: inline-size;
  font-size: var(--ai-font-body);
  line-height: var(--ai-line-body);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.agent-thread__question,
.agent-chat__assistant {
  display: flex;
  gap: 12px;
  align-items: flex-start;
}

.is-compact .agent-thread__question,
.is-compact .agent-chat__assistant {
  gap: 8px;
}

.agent-thread__question {
  justify-content: flex-end;
  margin-bottom: 18px;
}

.agent-thread__avatar {
  flex: none;
  width: var(--avatar-size);
  height: var(--avatar-size);
}

.agent-chat__user {
  display: grid;
  grid-template-columns: 18px minmax(0, 1fr);
  column-gap: 10px;
  max-width: 90%;
  padding: 9px 13px;
  white-space: pre-wrap;
  background: color-mix(in srgb, var(--brand-orange) 9%, var(--el-bg-color));
  border: 1px solid color-mix(in srgb, var(--brand-orange) 15%, transparent);
  border-radius: 12px;
}

.agent-thread__sender {
  margin-top: 3px;
  font-size: 17px;
  color: var(--brand-orange);
}

.agent-thread__resend {
  grid-column: 2;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.agent-chat__assistant:not(:last-child) {
  margin-bottom: 26px;
}

.is-compact .agent-thread__question {
  margin-bottom: 20px;
}

.is-compact .agent-chat__assistant:not(:last-child) {
  margin-bottom: 16px;
}

.agent-thread__answer {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
  min-width: 0;
}

@container (width >= 370px) {
  .agent-thread__answer > :not(.agent-byline) {
    margin-inline-start: 24px;
  }
}

.agent-chat__markdown.markdown-content {
  font-size: var(--ai-font-body);
  line-height: var(--ai-line-body);
  color: inherit;
}

.agent-chat__markdown :deep(:is(p, li)) {
  font-size: inherit;
  line-height: var(--ai-line-body);
}

.agent-chat__markdown :deep(:is(pre, table)) {
  display: block;
  max-width: 100%;
  overflow-x: auto;
  overflow-wrap: normal;
}

.agent-chat__markdown :deep(pre.hljs) {
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.agent-chat__markdown :deep(:is(th, td)) {
  min-width: 6em;
  overflow-wrap: anywhere;
}

.agent-chat__message-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.agent-chat__message-actions :deep(.el-button) {
  padding: 4px;
  font-size: 16px;
  color: var(--el-text-color-regular);
}

.agent-chat__message-actions :deep(.el-button:hover) {
  color: var(--brand-orange-ink);
}

.is-error {
  color: var(--el-color-danger);
}
@media (width <= 640px) {
  .agent-chat__messages {
    padding: 14px 12px;
    scrollbar-gutter: auto;
  }
}
</style>
