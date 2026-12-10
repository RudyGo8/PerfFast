<template>
  <FaCard
    :title="title"
    :description="description"
    :heading="heading"
    :compact="compact"
    :aria-busy="loading || undefined"
    class="fa-chart-card"
  >
    <template v-if="$slots.title" #title><slot name="title" /></template>
    <template v-if="$slots.actions" #actions><slot name="actions" /></template>
    <div class="fa-chart-body" :style="{ minHeight }">
      <div v-if="loading" class="fa-chart-state">
        <slot name="loading"><ElSkeleton :rows="3" animated /></slot>
      </div>
      <div v-else-if="error" class="fa-chart-state">
        <slot name="error">
          <ElAlert
            :title="typeof error === 'string' ? error : $t('cards.error')"
            type="error"
            :closable="false"
            show-icon
          />
        </slot>
      </div>
      <div v-else-if="empty" class="fa-chart-state">
        <slot name="empty">
          <ElEmpty :image-size="40" :description="emptyText || $t('cards.empty')" />
        </slot>
      </div>
      <slot v-else />
    </div>
  </FaCard>
</template>

<script setup lang="ts">
import FaCard from "../fa-card/index.vue";

defineOptions({ name: "FaChartCard" });

withDefaults(
  defineProps<{
    title?: string;
    description?: string;
    heading?: "h2" | "h3" | "h4";
    compact?: boolean;
    loading?: boolean;
    error?: string | boolean;
    empty?: boolean;
    emptyText?: string;
    minHeight?: string;
  }>(),
  { minHeight: "168px" }
);
</script>

<style scoped>
.fa-chart-body {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.fa-chart-state {
  display: grid;
  flex: 1;
  align-items: center;
  min-width: 0;
}

.fa-chart-state :deep(.el-empty) {
  padding: 8px 0;
}
</style>
