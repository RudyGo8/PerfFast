<template>
  <div class="agent-ai-workspace" :class="{ 'is-docked': docked }">
    <div class="agent-ai-content"><slot /></div>
    <aside
      v-show="docked"
      :id="dockId"
      class="agent-ai-dock"
      data-testid="agent-dock"
      :aria-label="$t('aiAgent.assistantLabel')"
    />
    <AgentLauncher :scene="scene" :target="`#${dockId}`" @dock-change="docked = $event" />
  </div>
</template>
<script setup lang="ts">
import { ref, useId } from "vue";
import AgentLauncher from "./AgentLauncher.vue";
import type { AgentScene } from "./context";

withDefaults(defineProps<{ scene?: AgentScene }>(), { scene: "floating" });

const docked = ref(false);
const dockId = `agent-ai-dock-${useId()}`;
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

@media (width <= 1100px) {
  .agent-ai-workspace.is-docked {
    flex-direction: column;
  }

  .agent-ai-dock {
    flex: 0 0 52%;
    width: 100%;
    min-height: 0;
    padding-inline: 8px;
    border-top: 1px solid var(--brand-border);
  }
}

.agent-ai-dock:has(:deep(.is-free)) {
  flex-basis: 0;
  padding: 0;
  border: none;
}
@media (width <= 600px) {
  .agent-ai-dock {
    flex-basis: 90%;
    padding: 8px;
  }
}
</style>
