<template>
  <footer class="fa-summary-bar" :class="{ 'is-sticky': sticky, 'is-inset': inset }">
    <slot />
    <div v-if="$slots.actions" class="fa-summary-bar__actions"><slot name="actions" /></div>
  </footer>
</template>

<script setup lang="ts">
defineOptions({ name: "FaSummaryBar" });
defineProps<{ sticky?: boolean; inset?: boolean }>();
</script>

<style scoped lang="scss">
.fa-summary-bar {
  display: flex;
  flex: none;
  flex-wrap: wrap;
  gap: 12px 24px;
  align-items: center;
  min-width: 0;
  padding: 14px 16px;
  font-size: var(--font-size-data);
  color: var(--el-text-color-primary);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--fa-card-radius, var(--el-border-radius-base));

  &.is-inset {
    border-width: 1px 0 0;
    border-radius: 0;
  }

  &.is-sticky {
    position: sticky;
    bottom: 0;
    z-index: 10;
    box-shadow: 0 -4px 14px var(--el-fill-color-light);
  }

  &__actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    align-items: center;
    margin-inline-start: auto;

    :deep(.el-button + .el-button) {
      margin-inline-start: 0;
    }
  }
}
</style>
