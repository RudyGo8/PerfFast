<template>
  <div class="agent-chat" :class="{ 'is-compact': compact }" :style="accentStyle">
    <AgentThread
      v-if="channel.messages.length"
      :compact="compact"
      :collapse-details="collapseDetails"
      :scene="scene"
      @retry="store.retry(scene, $event.id)"
    />
    <div v-else class="agent-chat__messages is-empty">
      <div class="agent-chat__welcome">
        <AgentAvatar class="agent-chat__welcome-avatar" :scene="scene" />
        <h2>我们从哪里开始？</h2>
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
          :placeholder="
            placeholder || '输入业务问题，例如：总结当前页面的关键信息、有哪些需要关注的风险…'
          "
          @keydown.enter.exact="handleEnter"
        />
        <div class="agent-chat__composer-bar">
          <span class="agent-chat__composer-tip"
            >页面上下文会随问题发送，身份与数据权限由后端判定</span
          >
          <div class="agent-chat__composer-actions">
            <button
              v-if="channel.busy"
              type="button"
              class="agent-chat__btn agent-chat__btn--stop"
              aria-label="停止生成"
              @click="store.stop(scene)"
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
              aria-label="发送"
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
    scene?: AgentScene;
    placeholder?: string;
    /** 随问题发送的业务上下文（周期、部门、范围等），仍以服务端权限为准 */
    context?: Record<string, unknown>;
  }>(),
  {
    compact: false,
    collapseDetails: false,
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
async function ask(prompt: string) {
  if (channel.value.busy || !prompt) return;
  setAgentScene(props.scene);
  await store.send(props.scene, prompt, props.context);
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
  padding: 12px 32px 16px;
}

.agent-chat__composer-box {
  max-width: 960px;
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
  max-width: 960px;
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
  background: var(--insight-accent, var(--agent-scene-accent, var(--brand-orange-strong)));
}

.agent-chat.is-compact .agent-chat__btn--send.is-ready:hover {
  background: color-mix(
    in srgb,
    var(--insight-accent, var(--agent-scene-accent, var(--brand-orange-strong))) 82%,
    #000
  );
}
@media (width <= 640px) {
  .agent-chat__composer {
    padding: 8px 12px 12px;
  }

  .agent-chat__composer-tip,
  .agent-chat__hint {
    display: none;
  }

  .agent-chat__composer-bar {
    justify-content: flex-end;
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
