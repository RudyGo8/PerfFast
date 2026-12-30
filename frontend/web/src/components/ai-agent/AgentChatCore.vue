<template>
  <div class="agent-chat" :class="{ 'is-compact': compact }" :style="accentStyle">
    <AgentThread
      v-if="channel.messages.length"
      :compact="compact"
      :collapse-details="collapseDetails"
      :focus-artifacts="focusArtifacts"
      :scene="scene"
      @retry="store.retry(scene, $event.id)"
    />
    <div v-else class="agent-chat__messages is-empty">
      <div class="agent-chat__welcome">
        <AgentAvatar
          :size="scene === 'assistant' ? undefined : 30"
          class="agent-chat__welcome-avatar"
          :scene="scene"
        />
        <h2>{{ $t("aiAgent.chat.welcome") }}</h2>
        <!-- 快捷提问由后端按当前身份权限与页面场景生成，只展示可执行的能力。 -->
        <div v-if="channel.suggestions.length" class="agent-chat__suggestions">
          <button
            v-for="item in channel.suggestions"
            :key="item.id"
            type="button"
            class="agent-chat__suggestion"
            :disabled="channel.busy"
            @click="ask(item.prompt)"
          >
            {{ item.label }}
          </button>
        </div>
      </div>
    </div>

    <footer class="agent-chat__composer" :class="{ 'is-empty': !channel.messages.length }">
      <div class="agent-chat__composer-box">
        <ElInput
          v-model="draft"
          type="textarea"
          :autosize="compact ? { minRows: 1, maxRows: 4 } : { minRows: 2, maxRows: 6 }"
          resize="none"
          :disabled="channel.busy"
          :placeholder="placeholder || $t('aiAgent.chat.placeholder')"
          @keydown.enter.exact="handleEnter"
        />
        <div class="agent-chat__composer-bar">
          <div class="agent-chat__composer-actions">
            <button
              v-if="channel.busy"
              type="button"
              class="agent-chat__btn agent-chat__btn--stop"
              :aria-label="$t('aiAgent.chat.stop')"
              :title="$t('aiAgent.chat.stop')"
              @click="store.stop(scene)"
            >
              <ElIcon><Close /></ElIcon>
            </button>
            <button
              v-else
              type="button"
              class="agent-chat__btn agent-chat__btn--send"
              :class="{ 'is-ready': draft.trim() }"
              :disabled="!draft.trim()"
              :aria-label="$t('aiAgent.chat.send')"
              :title="$t('aiAgent.chat.send')"
              @click="submit"
            >
              <ElIcon><Promotion /></ElIcon>
            </button>
          </div>
        </div>
      </div>
    </footer>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { Close, Promotion } from "@element-plus/icons-vue";

import AgentAvatar from "./AgentAvatar.vue";
import AgentThread from "./AgentThread.vue";
import { agentPageContext, setAgentScene, type AgentScene } from "./context";
import { sceneAccentStyle } from "./scenes";
import { useAgentStore } from "@stores";

defineOptions({ name: "AgentChatCore" });

const props = withDefaults(
  defineProps<{
    /** 嵌入抽屉等窄容器：收起欢迎区与提示文案，只保留一问一答和输入框 */
    compact?: boolean;
    /** 完整证据默认折叠，回答正文优先 */
    collapseDetails?: boolean;
    /** 按问题筛选结构化产物，避免卡片/表格/图表堆叠 */
    focusArtifacts?: boolean;
    scene?: AgentScene;
    placeholder?: string;
    /** 随问题发送的业务上下文（周期、部门、范围等），仍以服务端权限为准 */
    context?: Record<string, unknown>;
  }>(),
  {
    compact: false,
    collapseDetails: false,
    focusArtifacts: false,
    scene: "assistant",
    placeholder: "",
    context: undefined,
  }
);

const store = useAgentStore();
// 每个入口只消费自己的会话频道；切换入口不继承其他入口的聊天记录。
const channel = computed(() => store.channel(props.scene));
const draft = ref("");
const accentStyle = computed(() => sceneAccentStyle(props.scene));

function handleEnter(event: Event) {
  if (!(event instanceof KeyboardEvent)) return;
  if (event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  void submit();
}

async function submit() {
  const text = draft.value.trim();
  if (!text || channel.value.busy) return;
  draft.value = "";
  // 发送前按当前入口声明场景，避免上一个入口的全局场景串到这次会话。
  setAgentScene(props.scene);
  await store.send(props.scene, text, props.context);
}

/** 快捷提问与手动输入走同一条 SSE 链路，不额外增加模型调用。 */
async function ask(prompt: string, extraContext: Record<string, unknown> = {}) {
  if (channel.value.busy || !prompt) return;
  setAgentScene(props.scene);
  await store.send(props.scene, prompt, { ...props.context, ...extraContext });
}

defineExpose({ ask });

// 页面切换或筛选变化后重新取当前身份可用的快捷提问；相同页面由 store 去重。
// 紧凑模式没有欢迎区，不展示后端快捷提问，也不再额外发请求。
watch(
  () => `${agentPageContext.path ?? ""}|${JSON.stringify(agentPageContext.filters ?? {})}`,
  () => {
    if (!props.compact) void store.loadSuggestions(props.scene);
  }
);

onMounted(() => {
  if (!props.compact) void store.loadSuggestions(props.scene);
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
  max-width: 960px;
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

.agent-chat__composer {
  flex: none;
  padding: 12px 32px 20px;
}

/* ChatGPT 风格输入框：默认 80px、16px 圆角，高度随内容自适应 */
.agent-chat__composer-box {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  max-width: 960px;
  min-height: 80px;
  padding: 14px 58px 14px 16px;
  margin: 0 auto;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 16px;
  box-shadow: 0 4px 16px rgb(0 0 0 / 6%);
  transition:
    border-color 0.15s ease,
    box-shadow 0.15s ease;
}

.agent-chat__composer-box:focus-within {
  border-color: var(--brand-orange);
  box-shadow: 0 4px 20px rgb(0 0 0 / 9%);
}

.agent-chat__composer-box :deep(.el-textarea__inner) {
  padding: 0;
  font-size: var(--font-size-data);
  line-height: 1.7;
  background: transparent;
  border: 0;
  box-shadow: none;
}

/* 发送按钮贴住输入框右下角，输入框长高时位置不变 */
.agent-chat__composer-bar {
  position: absolute;
  right: 12px;
  bottom: 12px;
  display: flex;
}

.agent-chat__composer-actions {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
}

/* 品牌橙色圆形按钮：只放图标，未输入时降低不透明度 */
.agent-chat__btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 36px;
  color: var(--el-color-white);
  cursor: pointer;
  background: var(--brand-orange-strong);
  border: 0;
  border-radius: 50%;
  transition:
    background-color 0.15s ease,
    opacity 0.15s ease;
}

.agent-chat__btn:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.agent-chat__btn--send.is-ready:hover {
  background: var(--brand-orange-hover);
}

.agent-chat__btn--stop {
  background: var(--el-color-danger);
}

.agent-chat__btn--stop:hover {
  background: var(--el-color-danger-dark-2);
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
  max-width: none;
  min-height: 0;
  padding: 6px 8px 6px 12px;
  border-radius: 12px;
}

.agent-chat.is-compact .agent-chat__composer-box :deep(.el-textarea__inner) {
  padding: 4px 44px 4px 2px;
  line-height: 1.6;
}

/* 抽屉保持单行高度：按钮贴右下角，不参与换行 */
.agent-chat.is-compact .agent-chat__composer-bar {
  right: 8px;
  bottom: 6px;
}

/* 抽屉沿用原有配色，只把按钮收成圆形图标 */
.agent-chat.is-compact .agent-chat__btn {
  width: 32px;
  height: 32px;
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
}

.agent-chat.is-compact .agent-chat__btn--send.is-ready {
  color: var(--el-color-white);
  background: var(--insight-accent, var(--agent-scene-accent, var(--brand-orange-strong)));
}

.agent-chat.is-compact .agent-chat__btn--send.is-ready:hover {
  background: color-mix(
    in srgb,
    var(--insight-accent, var(--agent-scene-accent, var(--brand-orange-strong))) 82%,
    var(--vi-black)
  );
}

.agent-chat.is-compact .agent-chat__btn--stop {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}
@media (width <= 640px) {
  .agent-chat__composer {
    padding: 8px 12px 12px;
  }

  .agent-chat__messages.is-empty {
    flex: 1;
    justify-content: safe center;
    padding: 16px;
    overflow: auto;
  }

  .agent-chat__composer.is-empty {
    flex: none;
  }
}
</style>
