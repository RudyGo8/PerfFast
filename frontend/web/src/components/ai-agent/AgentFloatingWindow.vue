<template>
  <Teleport :to="target">
    <section
      v-if="visible"
      class="agent-ai-window agent-ai-compact"
      :style="sceneAccentStyle(scene)"
      data-testid="agent-floating"
      role="dialog"
      aria-modal="false"
      aria-labelledby="agent-ai-title"
      @keydown.esc="emit('minimize')"
    >
      <header class="ai-head">
        <span class="ai-head__avatar" aria-hidden="true"
          ><AgentAvatar :scene="scene" :state="store.stateForScene(scene)"
        /></span>
        <h2 id="agent-ai-title">{{ sceneMeta(scene).panelTitle }}</h2>
        <span class="ai-page">当前页面</span>
        <div class="ai-controls">
          <button type="button" aria-label="最小化" title="最小化" @click="emit('minimize')">
            <Minus />
          </button>
          <button type="button" aria-label="关闭" title="关闭" @click="emit('close')">
            <Close />
          </button>
        </div>
      </header>
      <div class="ai-scope">
        <strong>{{ scopeTitle }}</strong>
        <span v-if="scopeEntity">{{ scopeEntity }}</span>
        <span v-if="filterSummary">{{ filterSummary }}</span>
      </div>
      <nav class="ai-tabs" aria-label="分析内容">
        <button type="button" :aria-pressed="!showEvidence" @click="showEvidence = false">
          分析结果
        </button>
        <button type="button" :aria-pressed="showEvidence" @click="showEvidence = true">
          分析依据
        </button>
        <button
          v-if="hasConversation"
          type="button"
          class="ai-handoff"
          data-testid="open-full-assistant"
          title="在完整助手中继续"
          aria-label="在完整助手中继续"
          @click="openFullAssistant"
        >
          <span class="ai-handoff__avatar" aria-hidden="true"
            ><AgentAvatar scene="assistant"
          /></span>
          完整助手
        </button>
      </nav>
      <AgentThread v-if="!showEvidence && messages.length" compact :scene="scene" @retry="retry" />
      <div v-else class="ai-body" :aria-busy="busy">
        <template v-if="showEvidence">
          <AgentTrace v-if="traceMessage" :message="traceMessage" />
          <AgentResultRenderer
            v-if="evidenceMessage"
            compact
            evidence-only
            :pending="evidenceMessage.pending"
            :evidence="evidenceMessage.evidence"
            :verification="evidenceMessage.verification"
            :knowledge="evidenceMessage.knowledge"
            :artifacts="evidenceMessage.artifacts"
          />
          <p v-if="!traceMessage && !evidenceMessage" class="ai-notice">
            {{ busy ? "正在核验分析依据…" : "暂无实际分析依据。证据不足时无法确认业务结论。" }}
          </p>
        </template>
        <template v-else>
          <div v-if="!messages.length" class="ai-intro">
            <h3>从当前业务开始</h3>
            <button
              v-for="item in quickPrompts"
              :key="item.id"
              type="button"
              class="ai-question"
              :disabled="busy"
              @click="analyze(item.prompt)"
            >
              {{ item.label }} <span aria-hidden="true">↗</span>
            </button>
            <button
              v-if="!busy"
              type="button"
              class="ai-primary ai-start"
              data-testid="start-analysis"
              @click="analyze()"
            >
              开始分析
            </button>
            <p v-else role="status" class="ai-status">正在分析当前业务数据…</p>
          </div>
        </template>
      </div>
      <footer class="ai-composer">
        <form @submit.prevent="sendFollowup">
          <input
            ref="inputRef"
            v-model="input"
            aria-label="继续追问"
            placeholder="继续询问当前页面的信息…"
            maxlength="6000"
            :disabled="busy"
          />
          <button
            v-if="busy"
            type="button"
            class="ai-primary"
            aria-label="停止生成"
            @click="emitStop"
          >
            <Close />
          </button>
          <button
            v-else
            type="submit"
            class="ai-primary"
            aria-label="发送"
            :disabled="!input.trim()"
          >
            <Promotion />
          </button>
        </form>
        <div class="ai-footnote">
          <span>结论请结合实际分析依据核对</span>
          <button v-if="messages.length" type="button" :disabled="busy" @click="reanalyze">
            重新分析
          </button>
        </div>
      </footer>
    </section>
  </Teleport>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Minus, Close, Promotion } from "@element-plus/icons-vue";
import { useRouter } from "vue-router";

import AgentThread from "./AgentThread.vue";
import AgentAvatar from "./AgentAvatar.vue";
import AgentResultRenderer from "./AgentResultRenderer.vue";
import AgentTrace from "./AgentTrace.vue";
import { agentPageContext, type AgentScene } from "./context";
import { sceneAccentStyle, sceneMeta } from "./scenes";
import { useAgentStore } from "@stores";
import type { AgentChatMessage } from "@stores";

const props = withDefaults(
  defineProps<{ visible: boolean; target?: string; scene?: AgentScene }>(),
  { target: "body", scene: "floating" }
);
const emit = defineEmits<{ minimize: []; close: [] }>();
const store = useAgentStore();
const router = useRouter();
const input = ref("");
const showEvidence = ref(false);
const inputRef = ref<HTMLInputElement>();

// 悬浮入口只消费自己的会话频道：切页、最小化、恢复都沿用同一份记录。
const channel = computed(() => store.channel(props.scene));
const messages = computed(() => channel.value.messages);
const busy = computed(() => channel.value.busy);
const lastAssistant = computed<AgentChatMessage | undefined>(() =>
  [...messages.value].reverse().find((message) => message.role === "assistant")
);
const traceMessage = computed(() => {
  const message = lastAssistant.value;
  if (!message) return null;
  return message.pending || message.trace || (message.steps ?? []).length ? message : null;
});
const evidenceMessage = computed(() => {
  const message = lastAssistant.value;
  if (!message) return null;
  return message.artifacts?.length ||
    message.evidence?.length ||
    message.verification?.length ||
    message.knowledge?.length
    ? message
    : null;
});
const hasConversation = computed(() =>
  messages.value.some(
    (message) => message.role === "assistant" && (message.content || message.trace)
  )
);
const context = computed(() => agentPageContext as Record<string, any>);
const scopeTitle = computed(() => String(context.value.title || context.value.page || "当前页面"));
const scopeEntity = computed(() => String(context.value.entity || ""));
const filterSummary = computed(() => {
  const filters = context.value.filters as Record<string, string> | undefined;
  if (!filters) return "";
  return Object.entries(filters)
    .slice(0, 3)
    .map(([key, value]) => `${key}: ${value}`)
    .join(" · ");
});
// 优先使用后端按当前身份与页面生成的快捷提问；不可用时退回通用引导。
const quickPrompts = computed(() => {
  if (channel.value.suggestions.length) {
    return channel.value.suggestions.map((item) => ({
      id: item.id,
      label: item.label,
      prompt: item.prompt,
    }));
  }
  const title = String(context.value.title || "");
  return [
    {
      id: "summary",
      label: title ? `总结「${title}」页面的关键信息` : "总结当前页面的关键信息",
      prompt: "请总结当前页面的关键信息，并说明数据来源与统计口径。",
    },
    {
      id: "risk",
      label: "列出需要关注的风险、异常或缺口",
      prompt: "列出当前页面需要关注的风险、异常或数据缺口，并说明依据。",
    },
    {
      id: "source",
      label: "解释这些数据的口径、来源与适用范围",
      prompt: "解释当前页面数据的统计口径、来源与适用范围。",
    },
  ];
});

function analyze(question = "请分析当前页面最值得关注的业务变化及其依据。") {
  if (busy.value) return;
  showEvidence.value = false;
  void store.send(props.scene, question, { scene: props.scene });
}

function sendFollowup() {
  const text = input.value.trim();
  if (!text || busy.value) return;
  input.value = "";
  analyze(text);
}

function retry(message: AgentChatMessage) {
  if (busy.value) return;
  showEvidence.value = false;
  void store.retry(props.scene, message.id);
}

function reanalyze() {
  if (busy.value) return;
  const failed = [...messages.value]
    .reverse()
    .find((message) => message.role === "assistant" && message.error && message.question);
  if (failed) {
    retry(failed);
    return;
  }
  const lastHuman = [...messages.value].reverse().find((message) => message.role === "user");
  if (!lastHuman) {
    analyze();
    return;
  }
  showEvidence.value = false;
  void store.send(props.scene, lastHuman.content);
}

function emitStop() {
  store.stop(props.scene);
}

let handingOff = false;
// 只有用户主动点击才转交：带必要问答与当前范围，不复制原始聊天历史。
function openFullAssistant() {
  handingOff = true;
  const handoff = store.handoffTo(props.scene, "assistant");
  void router.push({ name: "AiAgent", query: handoff ? { handoff: "1" } : {} });
}

// 离开页面只中断进行中的请求；会话标识保留在浏览器存储中，刷新后才能恢复同一会话。
function leave() {
  store.stop(props.scene);
  input.value = "";
  emit("close");
}

watch(
  () => props.visible,
  async (visible) => {
    window.removeEventListener("pagehide", leave);
    if (visible) {
      window.addEventListener("pagehide", leave);
      // 每次展开都按当前页面刷新快捷提问；同一页面由 store 去重。
      void store.loadSuggestions(props.scene);
      await nextTick();
      inputRef.value?.focus({ preventScroll: true });
    }
  },
  { immediate: true }
);

onBeforeUnmount(() => {
  if (!handingOff && props.visible) store.stop(props.scene);
  window.removeEventListener("pagehide", leave);
});
</script>
<style scoped>
.agent-ai-window {
  --agent-primary: var(--agent-scene-accent, var(--brand-orange));
  --agent-primary-soft: color-mix(in srgb, var(--agent-primary) 5%, var(--el-bg-color, white));
  --ai-pad: 12px;

  position: relative;
  box-sizing: border-box;
  display: flex;
  flex: 1;
  flex-direction: column;
  width: 100%;
  min-height: 0;
  overflow: hidden;
  font-family: var(--brand-font);
  font-size: var(--font-size-data, 13px);
  color: var(--el-text-color-primary);
  background: var(--el-bg-color, white);
  border: 1px solid var(--brand-border);
  border-radius: 12px;
  box-shadow: 0 6px 20px rgb(0 0 0 / 8%);
}

:global(html.dark .agent-ai-window) {
  border-color: color-mix(in srgb, #66cadb 18%, var(--el-border-color));
  box-shadow: 0 6px 20px rgb(0 0 0 / 24%);
}

button {
  font: inherit;
  cursor: pointer;
}

button:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

button:focus-visible,
input:focus-visible {
  outline: 2px solid var(--brand-orange);
  outline-offset: 2px;
}

.ai-head {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
  align-items: center;
  padding: 10px var(--ai-pad) 6px;
}

.ai-head h2 {
  margin: 0;
  font-size: var(--ai-font-title);
  font-weight: var(--font-weight-semibold);
}

.ai-head__avatar {
  display: block;
  flex: none;
  width: 28px;
  height: 28px;
}

.ai-page {
  padding: 2px 6px;
  font-size: var(--ai-font-meta);
  font-weight: var(--font-weight-regular);
  color: var(--brand-orange);
  background: color-mix(in srgb, var(--brand-orange) 10%, transparent);
  border-radius: 10px;
}

.ai-controls {
  display: flex;
  gap: 2px;
  margin-left: auto;
}

.ai-controls button {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  padding: 4px;
  color: inherit;
  background: transparent;
  border: 0;
  border-radius: 6px;
}

.ai-controls button:hover {
  background: var(--el-fill-color-light);
}

.ai-scope {
  display: flex;
  flex-shrink: 0;
  flex-wrap: wrap;
  gap: 2px 6px;
  padding: 4px 8px;
  margin: 0 var(--ai-pad);
  font-size: var(--ai-font-meta);
  font-weight: var(--font-weight-regular);
  background: var(--agent-primary-soft);
  border-radius: 8px;
}

.ai-scope span:last-child {
  width: 100%;
  color: var(--el-text-color-regular);
}

.ai-tabs {
  display: flex;
  flex-shrink: 0;
  gap: 4px;
  padding: 6px var(--ai-pad) 4px;
}

.ai-tabs button {
  flex: 1;
  min-width: 0;
  padding: 4px 6px;
  font-size: var(--ai-font-table-body);
  font-weight: var(--font-weight-medium);
  color: inherit;
  background: var(--el-fill-color-light);
  border: 0;
  border-radius: 8px;
}

.ai-tabs button[aria-pressed="true"] {
  color: var(--brand-orange);
  background: color-mix(in srgb, var(--brand-orange) 10%, transparent);
}

.ai-tabs .ai-handoff {
  display: inline-flex;
  flex: 0 0 auto;
  gap: 4px;
  align-items: center;
  padding-inline: 6px;
  white-space: nowrap;
}

.ai-handoff__avatar {
  display: block;
  flex: none;
  width: 16px;
  height: 16px;
}

.ai-body {
  flex: 1;
  min-height: 0;
  padding: 0 var(--ai-pad) 12px;
  overflow: auto;
  overscroll-behavior: contain;
  overflow-wrap: anywhere;
}

.ai-intro h3 {
  margin: 6px 0 4px;
  font-size: var(--ai-font-title);
  font-weight: var(--font-weight-medium);
}

.ai-question {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  min-height: 32px;
  padding: 6px 10px;
  margin: 6px 0;
  font-size: var(--font-size-caption, 12px);
  font-weight: var(--font-weight-regular);
  color: inherit;
  text-align: left;
  background: transparent;
  border: 1px solid var(--brand-border);
  border-radius: 8px;
}

.ai-question:hover {
  border-color: var(--brand-orange);
}

.ai-question span {
  color: var(--brand-orange);
}

.ai-primary {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 32px;
  height: 32px;
  padding: 0;
  font-size: var(--font-size-caption, 12px);
  font-weight: var(--font-weight-medium);
  color: white;
  background: var(--brand-orange);
  border: 0;
  border-radius: 8px;
}

.ai-start {
  width: 100%;
  margin-top: 10px;
}

.ai-status,
.ai-notice {
  padding: 8px 10px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.ai-composer {
  flex-shrink: 0;
  padding: 8px var(--ai-pad) 10px;
  border-top: 1px solid var(--brand-border);
}

.ai-composer form {
  display: flex;
  gap: 6px;
  align-items: center;
  padding: 4px;
  border: 1px solid var(--brand-border);
  border-radius: 10px;
}

.ai-composer form:focus-within {
  border-color: var(--brand-orange);
}

.ai-composer input {
  width: 100%;
  min-width: 0;
  padding: 0 6px;
  font: inherit;
  font-size: var(--font-size-caption, 12px);
  color: inherit;
  outline: none;
  background: transparent;
  border: 0;
}

.ai-footnote {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 6px;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}

.ai-footnote button {
  padding: 0;
  font-size: var(--ai-font-meta);
  font-weight: var(--font-weight-medium);
  color: var(--brand-orange);
  background: none;
  border: 0;
}

.ai-body :deep(.agent-result) {
  padding: 10px;
}

.ai-body :deep(.agent-metrics) {
  grid-template-columns: minmax(0, 1fr);
}

.ai-body :deep(.agent-result__head h4) {
  font-size: var(--font-size-data, 13px);
}

.ai-body :deep(.agent-result__hint) {
  display: none;
}

@media (width <= 1100px) {
  .ai-body {
    /* 窄屏保留一小段滚动区，长回复不参与下方停靠栏的最小高度计算。 */
    min-height: 2lh;
    contain: size;
  }
}

@media (width < 600px) {
  .ai-head {
    gap: 6px;
    padding: 10px 12px 6px;
  }

  .ai-page {
    display: none;
  }
}
</style>
