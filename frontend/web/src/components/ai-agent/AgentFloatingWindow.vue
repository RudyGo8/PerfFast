<template>
  <Teleport :to="target">
    <section
      v-if="visible"
      class="agent-ai-window agent-ai-compact"
      ref="panel"
      :class="{ 'is-free': position }"
      :style="[sceneAccentStyle(scene), position]"
      data-testid="agent-floating"
      role="dialog"
      aria-modal="false"
      aria-labelledby="agent-ai-title"
      @keydown.esc="emit('minimize')"
    >
      <div class="ai-resize" @pointerdown="beginMove($event, true)" />
      <header class="ai-head" @pointerdown="beginMove($event, false)">
        <span class="ai-head__avatar" aria-hidden="true"
          ><AgentAvatar :size="32" :scene="scene" :state="store.stateForScene(scene)"
        /></span>
        <div class="ai-title">
          <h2 id="agent-ai-title">{{ sceneMeta(scene).panelTitle }}</h2>
          <div class="ai-scope" :title="scope">
            <ElIcon><Monitor /></ElIcon><span>当前页面：{{ scope }}</span>
          </div>
        </div>
        <div class="ai-controls">
          <button
            type="button"
            data-testid="open-full-assistant"
            title="在完整助手中继续"
            aria-label="在完整助手中继续"
            @click="openFullAssistant"
          >
            <FullScreen />
          </button>
          <button type="button" aria-label="最小化" title="最小化" @click="emit('minimize')">
            <Minus />
          </button>
          <button type="button" aria-label="关闭" title="关闭" @click="emit('close')">
            <Close />
          </button>
        </div>
      </header>
      <AgentThread v-if="messages.length" compact :scene="scene" @retry="retry" />
      <div v-else class="ai-body" :aria-busy="busy">
        <div class="ai-intro">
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
      </div>
      <footer class="ai-composer">
        <form @submit.prevent="sendFollowup">
          <ElInput
            ref="inputRef"
            v-model="input"
            type="textarea"
            resize="none"
            :autosize="{ minRows: 1, maxRows: 5 }"
            aria-label="继续追问"
            placeholder="继续提问，或输入业务指令…"
            maxlength="6000"
            :disabled="busy"
            @keydown.enter.exact="onEnter"
          />
          <div class="ai-tools">
            <button
              v-if="messages.length"
              type="button"
              class="ai-again"
              title="重新分析"
              aria-label="重新分析"
              :disabled="busy"
              @click="reanalyze"
            >
              <Refresh />
            </button>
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
          </div>
        </form>
      </footer>
    </section>
  </Teleport>
</template>
<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Minus, Close, Promotion, FullScreen, Monitor, Refresh } from "@element-plus/icons-vue";
import { useRouter } from "vue-router";

import AgentThread from "./AgentThread.vue";
import AgentAvatar from "./AgentAvatar.vue";
import type { InputInstance } from "element-plus";
import { useEventListener } from "@vueuse/core";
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
const inputRef = ref<InputInstance>();
const panel = ref<HTMLElement>();
const position = ref<{ left: string; top: string; width: string; height: string }>();
function place(x: number, y: number, w: number, h: number) {
  const width = Math.min(innerWidth - 16, Math.max(300, w));
  const height = Math.min(innerHeight - 16, Math.max(320, h));
  position.value = {
    left: Math.max(8, Math.min(x, innerWidth - width - 8)) + "px",
    top: Math.max(8, Math.min(y, innerHeight - height - 8)) + "px",
    width: width + "px",
    height: height + "px",
  };
}
function beginMove(event: PointerEvent, resize: boolean) {
  if (event.button !== 0 || (event.target as Element).closest("button") || !panel.value) return;
  const handle = event.currentTarget as HTMLElement;
  const box = panel.value.getBoundingClientRect();
  handle.setPointerCapture(event.pointerId);
  handle.onpointermove = (e) => {
    const dx = e.clientX - event.clientX,
      dy = e.clientY - event.clientY;
    if (resize) {
      const left = Math.max(8, Math.min(box.right - 300, box.left + dx));
      place(left, box.top, box.right - left, box.height);
    } else place(box.left + dx, box.top + dy, box.width, box.height);
  };
  handle.onlostpointercapture = () => {
    handle.onpointermove = null;
  };
}
useEventListener("resize", () => {
  const box = panel.value?.getBoundingClientRect();
  if (position.value && box) place(box.left, box.top, box.width, box.height);
});
function onEnter(event: Event) {
  if (!(event instanceof KeyboardEvent)) return;
  if (event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  sendFollowup();
}
// 悬浮入口只消费自己的会话频道：切页、最小化、恢复都沿用同一份记录。
const channel = computed(() => store.channel(props.scene));
const messages = computed(() => channel.value.messages);
const busy = computed(() => channel.value.busy);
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
const scope = computed(() =>
  [scopeTitle.value, scopeEntity.value, filterSummary.value].filter(Boolean).join(" · ")
);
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
  void store.send(props.scene, lastHuman.content);
}

function emitStop() {
  store.stop(props.scene);
}

let handingOff = false;
// 只有用户主动点击才转交：带必要问答与当前范围，不复制原始聊天历史。
function openFullAssistant() {
  handingOff = true;
  const handoff = messages.value.length && store.handoffTo(props.scene, "assistant");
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
      const box = panel.value?.getBoundingClientRect();
      if (position.value && box) place(box.left, box.top, box.width, box.height);
      inputRef.value?.textarea?.focus({ preventScroll: true });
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
  padding: 12px 16px;
  touch-action: none;
  cursor: move;
  user-select: none;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.ai-head__avatar {
  display: flex;
}

.ai-head h2 {
  margin: 0;
  font-size: 16px;
  font-weight: var(--font-weight-semibold);
  line-height: 1.35;
}

.agent-ai-window.is-free {
  position: fixed;
  z-index: 2000;
  flex: none;
  max-width: calc(100vw - 16px);
  max-height: calc(100dvh - 16px);
}

.ai-resize {
  position: absolute;
  inset: 0 auto 0 0;
  z-index: 1;
  width: 6px;
  touch-action: none;
  cursor: ew-resize;
}

.ai-title {
  min-width: 0;
}

.ai-scope {
  display: flex;
  gap: 5px;
  align-items: center;
  margin-top: 3px;
  font-size: 12px;
  line-height: 1.4;
  color: var(--el-text-color-regular);
}

.ai-scope span {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.ai-controls {
  display: flex;
  gap: 2px;
  margin-left: auto;
}

.ai-controls button {
  display: grid;
  place-items: center;
  width: 30px;
  height: 30px;
  padding: 6px;
  color: inherit;
  background: transparent;
  border: 0;
  border-radius: 6px;
}

.ai-controls button:hover {
  background: var(--el-fill-color-light);
}

.ai-body {
  flex: 1;
  min-height: 0;
  padding: 14px var(--ai-pad);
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
  padding: 10px;
  margin: 6px 0;
  font-size: 14px;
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
  font-size: 14px;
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
  border-top: 1px solid var(--el-border-color-lighter);
}

.ai-composer form {
  padding: 8px 10px;
  border: 1px solid var(--el-border-color);
  border-radius: 10px;
}

.ai-composer form:focus-within {
  border-color: var(--brand-orange);
}

.ai-composer :deep(textarea.el-textarea__inner) {
  padding: 0;
  font-size: 14px;
  background: transparent;
  box-shadow: none;
}

.ai-tools {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-top: 6px;
}

.ai-tools button {
  display: grid;
  place-items: center;
  width: 34px;
  height: 28px;
}

.ai-tools .ai-primary {
  margin-left: auto;
}

.ai-again {
  color: var(--el-text-color-regular);
  background: none;
  border: none;
}

.ai-tools svg {
  width: 18px;
}
</style>
