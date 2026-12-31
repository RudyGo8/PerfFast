<template>
  <Teleport defer :to="dock?.target ?? 'body'" :disabled="!dock">
    <section
      v-if="modelValue"
      ref="panel"
      class="agent-drawer"
      role="complementary"
      :aria-labelledby="titleId"
      tabindex="-1"
      data-testid="agent-specialist"
      @keydown.esc.stop="close"
    >
      <div class="agent-drawer__head">
        <slot name="header" :title-id="titleId" title-class="agent-drawer__title">
          <h2 :id="titleId" class="agent-drawer__title">{{ title }}</h2>
        </slot>
        <button
          type="button"
          v-if="showClose"
          class="agent-drawer__close"
          :aria-label="$t('common.close')"
          :title="$t('common.close')"
          @click="close"
        >
          <FaSvgIcon icon="ri:close-line" />
        </button>
      </div>
      <div class="agent-drawer__body" :class="{ 'is-split': split }">
        <slot />
      </div>
    </section>
  </Teleport>
</template>

<script setup lang="ts">
import { inject, nextTick, onBeforeUnmount, onDeactivated, ref, useId, watch } from "vue";
import { agentDockKey } from "./dock";

const props = withDefaults(
  defineProps<{ modelValue: boolean; title?: string; showClose?: boolean; split?: boolean }>(),
  { showClose: true }
);
const emit = defineEmits<{ "update:modelValue": [boolean] }>();
const dock = inject(agentDockKey, null);
const titleId = useId();
const panel = ref<HTMLElement>();
let trigger: HTMLElement | null = null;

function close() {
  emit("update:modelValue", false);
}

function release() {
  if (dock?.closeActive.value === close) dock.closeActive.value = undefined;
}

watch(
  () => props.modelValue,
  async (visible) => {
    if (!visible) {
      release();
      const restore = panel.value?.contains(document.activeElement);
      await nextTick();
      if (restore && !dock?.closeActive.value) trigger?.focus({ preventScroll: true });
      return;
    }
    trigger = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (dock) {
      dock.closeActive.value?.();
      dock.closeActive.value = close;
    }
    await nextTick();
    panel.value?.focus({ preventScroll: true });
  },
  { immediate: true }
);

onDeactivated(() => {
  if (props.modelValue) close();
  release();
});
onBeforeUnmount(release);
</script>

<style scoped>
.agent-drawer {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
  outline: none;
  background: var(--el-bg-color);
  border: 1px solid var(--brand-border);
  border-radius: 12px;
  box-shadow: 0 6px 20px rgb(0 0 0 / 8%);
}

.agent-drawer__head {
  display: flex;
  flex: none;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 12px 16px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.agent-drawer__head :deep(.agent-drawer__title) {
  margin: 0;
  font-size: 16px;
  font-weight: var(--font-weight-semibold);
}

.agent-drawer__close {
  display: grid;
  flex: none;
  place-items: center;
  width: 30px;
  height: 30px;
  font-size: 18px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-radius: 6px;
}

.agent-drawer__close:hover {
  background: var(--el-fill-color-light);
}

.agent-drawer__body {
  flex: 1;
  min-height: 0;
  padding: 16px;
  overflow: auto;
  overscroll-behavior: contain;
}

.agent-drawer__body.is-split {
  display: flex;
  flex-direction: column;
  padding: 0;
  overflow: hidden;
}
</style>
