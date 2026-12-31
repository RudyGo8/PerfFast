<template>
  <div class="agent-ai-workspace" :class="{ 'is-docked': docked }">
    <div class="agent-ai-content"><slot /></div>
    <aside
      v-show="docked"
      :id="dockId"
      class="agent-ai-dock"
      :class="{ 'is-specialist': closeActive }"
      data-testid="agent-dock"
      :aria-label="$t('aiAgent.assistantLabel')"
    />
    <AgentLauncher
      :scene="scene"
      :target="target"
      :suspended="!!closeActive"
      @dock-change="onDockChange"
    />
  </div>
</template>
<script setup lang="ts">
import { computed, provide, ref, shallowRef, useId } from "vue";
import { agentDockKey } from "./dock";
import AgentLauncher from "./AgentLauncher.vue";
import type { AgentScene } from "./context";

withDefaults(defineProps<{ scene?: AgentScene }>(), { scene: "floating" });

const globalOpen = ref(false);
const closeActive = shallowRef<() => void>();
const docked = computed(() => globalOpen.value || !!closeActive.value);
const dockId = `agent-ai-dock-${useId()}`;
const target = `#${dockId}`;
provide(agentDockKey, { target, closeActive });

function onDockChange(open: boolean) {
  globalOpen.value = open;
  if (open) closeActive.value?.();
}
</script>
<style scoped>
/* 与 SopFast 一致：打开时在右侧分配助手空间，业务页自行响应式重排。 */
.agent-ai-workspace {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.agent-ai-content {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}

.agent-ai-dock {
  box-sizing: border-box;
  display: flex;
  flex: 0 0 452px;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  padding: 12px 12px 12px 0;
  overflow: hidden;
}

.agent-ai-dock.is-specialist {
  flex-basis: clamp(400px, 36%, 620px);
}

@media (width <= 760px) {
  .agent-ai-workspace.is-docked .agent-ai-content {
    display: none;
  }

  .agent-ai-dock,
  .agent-ai-dock.is-specialist {
    flex: 1;
    padding: 8px;
  }
}
</style>
