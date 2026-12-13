<template>
  <div
    ref="scroller"
    class="agent-chat__messages"
    :class="{ 'is-compact': compact, 'agent-ai-compact': compact }"
    aria-label="对话"
    @scroll.passive="trackScroll"
    @wheel.passive="onWheel"
    @click.capture="pauseForDetails"
  >
    <div ref="thread" class="agent-thread">
      <template v-for="message in messages" :key="message.id">
        <div v-if="message.role === 'user'" class="agent-thread__question">
          <div class="agent-chat__user">
            {{ message.content }}
            <div
              v-if="message.question && message === messages.at(-1)"
              class="agent-thread__resend"
            >
              未收到完整回答
              <ElButton size="small" text :disabled="busy" @click="emit('retry', message)"
                >重试</ElButton
              >
            </div>
          </div>
          <ElAvatar class="agent-thread__avatar" :size="30" :src="user.info.avatar || undefined">
            {{ initial }}
          </ElAvatar>
        </div>
        <article v-else class="agent-chat__assistant">
          <AgentAvatar class="agent-thread__avatar" :scene="scene" :state="message.state" />
          <div class="agent-thread__answer">
            <AgentTrace :message="message" />
            <FaMarkdownRenderer
              v-if="message.content"
              :content="message.content"
              class="agent-chat__markdown"
            />
            <AgentResultRenderer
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
            />
            <div v-if="!message.pending" class="agent-chat__message-actions">
              <!-- 默认只展示入口视角的完成状态，执行智能体身份放在 Trace 里。 -->
              <span v-if="message.content && !message.error" class="agent-chat__done">{{
                doneLabel
              }}</span>
              <span v-if="message.content" title="复制回答"
                ><FaCopyButton :text="message.content"
              /></span>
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
                >重试</ElButton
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
import { useAgentStore, useUserStore, type AgentChatMessage } from "@stores";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import FaMarkdownRenderer from "@/components/display/fa-markdown-renderer/index.vue";
import AgentAvatar from "./AgentAvatar.vue";
import AgentTrace from "./AgentTrace.vue";
import AgentResultRenderer from "./AgentResultRenderer.vue";
import type { AgentScene } from "./context";
import { sceneMeta } from "./scenes";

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
const doneLabel = computed(() => sceneMeta(props.scene).doneLabel);
const user = useUserStore();
const initial = computed(
  () => Array.from((user.info.name || user.info.username || "我").trim())[0]
);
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
  // 产物在正文之后。跟随正文末行，防止长表格把正在生成的回答挤出视口。
  const result = thread.value?.lastElementChild?.querySelector(".agent-result");
  if (result) {
    const top = result.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop;
    el.scrollTop = Math.max(0, top - el.clientHeight + Math.min(el.clientHeight / 3, 160));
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
  --avatar-size: 30px;

  flex: 1 1 auto;
  min-height: 0;
  padding: 24px 32px 16px;
  overflow: auto;
  overflow-anchor: none;
  scrollbar-gutter: stable both-edges;
  overscroll-behavior: contain;
}

.agent-chat__messages.is-compact {
  --avatar-size: 30px;

  padding: 10px 12px;
  scrollbar-gutter: auto;
}

.agent-thread {
  max-width: 960px;
  margin-inline: auto;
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

.el-avatar.agent-thread__avatar {
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-dark);
}

.agent-chat__user {
  max-width: 84%;
  padding: 6px 13px;
  white-space: pre-wrap;
  background: var(--el-fill-color-light);
  border-radius: 14px 4px 14px 14px;
}

.agent-thread__resend {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.agent-chat__assistant:not(:last-child) {
  margin-bottom: 26px;
}

.is-compact .agent-thread__question {
  margin-bottom: 12px;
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

.agent-chat__done {
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-placeholder);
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
