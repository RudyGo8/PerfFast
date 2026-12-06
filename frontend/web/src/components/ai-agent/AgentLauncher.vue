<template>
  <Teleport to="body">
    <button
      v-if="allowed && !pageHidden"
      class="agent-launcher"
      type="button"
      aria-label="打开 AI 助手"
      :aria-expanded="open"
      data-testid="agent-launcher"
      @click="open = !open"
    >
      <ElIcon :size="20"><ChatDotRound /></ElIcon>
      <span class="agent-launcher__tip">AI 助手</span>
    </button>

    <section
      v-if="open && allowed"
      class="agent-floating"
      :class="{ 'is-minimized': minimized }"
      data-testid="agent-floating"
    >
      <header class="agent-floating__head">
        <div>
          <strong>AI 助手</strong>
          <span>{{ store.sessionTitle || "新会话" }}</span>
        </div>
        <div class="agent-floating__actions">
          <ElButton text circle aria-label="新建会话" @click="store.newSession()">
            <ElIcon><Plus /></ElIcon>
          </ElButton>
          <ElButton text circle aria-label="最小化" @click="minimized = !minimized">
            <ElIcon><Minus /></ElIcon>
          </ElButton>
          <ElButton text circle aria-label="关闭" @click="open = false">
            <ElIcon><Close /></ElIcon>
          </ElButton>
        </div>
      </header>
      <AgentChatCore v-show="!minimized" mode="floating" class="agent-floating__body" />
    </section>
  </Teleport>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { ChatDotRound, Close, Minus, Plus } from "@element-plus/icons-vue";

import AgentChatCore from "./AgentChatCore.vue";
import { useRouteAgentContext } from "./context";
import { checkPerm } from "@/utils/checkPerm";
import { useAgentStore } from "@stores";

defineOptions({ name: "AgentLauncher" });

const route = useRoute();
const store = useAgentStore();
const open = ref(false);
const minimized = ref(false);
const viewportWidth = ref(window.innerWidth);

useRouteAgentContext();

const allowed = computed(() => checkPerm("module_ai:agent:query"));
// 问答页面本身已有完整会话，不再显示重复入口。
const pageHidden = computed(() => route.name === "AiAgent");

function onResize() {
  viewportWidth.value = window.innerWidth;
  if (viewportWidth.value < 720) minimized.value = false;
}

onMounted(() => window.addEventListener("resize", onResize));
onBeforeUnmount(() => window.removeEventListener("resize", onResize));
</script>

<style scoped>
.agent-launcher {
  position: fixed;
  right: 20px;
  bottom: 28px;
  z-index: 2100;
  display: grid;
  place-items: center;
  width: 46px;
  height: 46px;
  color: var(--el-color-white);
  cursor: pointer;
  background: var(--el-color-primary);
  border: 0;
  border-radius: 50%;
  box-shadow: 0 8px 22px var(--el-color-primary-light-5);
  transition:
    transform 0.18s ease,
    box-shadow 0.18s ease;
}

.agent-launcher:hover {
  box-shadow: 0 10px 26px var(--el-color-primary-light-3);
  transform: translateY(-2px);
}

.agent-launcher:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 3px;
}

.agent-launcher__tip {
  position: absolute;
  right: calc(100% + 10px);
  padding: 5px 9px;
  font-size: 12px;
  color: var(--el-text-color-primary);
  white-space: nowrap;
  pointer-events: none;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 6px;
  opacity: 0;
  transition: opacity 0.15s ease;
}

.agent-launcher:hover .agent-launcher__tip,
.agent-launcher:focus-visible .agent-launcher__tip {
  opacity: 1;
}

.agent-floating {
  position: fixed;
  right: 20px;
  bottom: 86px;
  z-index: 2100;
  display: flex;
  flex-direction: column;
  width: min(430px, calc(100vw - 32px));
  height: min(640px, calc(100vh - 120px));
  overflow: hidden;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: 14px;
  box-shadow: 0 18px 48px rgb(0 0 0 / 16%);
}

.agent-floating.is-minimized {
  height: auto;
}

.agent-floating__head {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.agent-floating__head > div:first-child {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.agent-floating__head strong {
  font-size: 13px;
}

.agent-floating__head span {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.agent-floating__actions {
  display: flex;
  flex: none;
  gap: 2px;
}

.agent-floating__body {
  flex: 1;
  min-height: 0;
}

@media (width < 480px) {
  .agent-launcher {
    right: 12px;
    bottom: 18px;
  }

  .agent-floating {
    right: 8px;
    bottom: 74px;
    width: calc(100vw - 16px);
    height: min(560px, calc(100vh - 100px));
  }
}
</style>
