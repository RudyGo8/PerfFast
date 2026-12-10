<template>
  <FaCard :title="title" :heading="heading" :theme="theme" compact class="fa-stat-group">
    <div class="fa-stat-group-items">
      <component
        :is="item.active === undefined ? 'div' : 'button'"
        v-for="item in items"
        :key="item.key"
        :type="item.active === undefined ? undefined : 'button'"
        :aria-pressed="item.active"
        :disabled="item.disabled"
        :class="[item.theme && `fa-theme-${item.theme}`, item.tone && `fa-card-tone-${item.tone}`]"
        class="fa-stat-group-item"
        @click="item.active !== undefined && !item.disabled && emit('select', item.key)"
      >
        <span class="fa-stat-label">{{ item.label }}</span>
        <strong class="fa-stat-value">{{ item.value ?? "—" }}</strong>
        <span v-if="item.description" class="fa-stat-caption">{{ item.description }}</span>
      </component>
    </div>
  </FaCard>
</template>

<script setup lang="ts" generic="Key extends string">
import FaCard from "../fa-card/index.vue";
import type { CardTheme, StatGroupItem } from "../card.types";

defineOptions({ name: "FaStatGroup" });

defineProps<{
  items: StatGroupItem<Key>[];
  title?: string;
  heading?: "h2" | "h3" | "h4";
  theme?: CardTheme;
}>();

const emit = defineEmits<{ select: [key: Key] }>();
</script>

<style scoped>
.fa-stat-group {
  min-height: var(--fa-stat-compact-min-height);
}

.fa-stat-group-items {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 0;
}

.fa-stat-group-item {
  display: grid;
  flex: 1 1 106px;
  gap: 2px;
  align-content: center;
  min-width: 0;
  min-height: 54px;
  padding-inline: var(--fa-card-gap);
  text-align: start;
  border-inline-end: 1px solid var(--el-border-color-lighter);
}

.fa-stat-group-item:last-child {
  border-inline-end: none;
}

.fa-stat-group-item .fa-stat-value {
  font-size: var(--font-size-h1);
}

.fa-stat-group-item[class*="fa-theme-"] .fa-stat-value,
.fa-stat-group-item[class*="fa-card-tone-"] .fa-stat-value {
  color: color-mix(in srgb, var(--fa-stat-tone) 65%, var(--el-text-color-primary));
}

button.fa-stat-group-item {
  cursor: pointer;
}

button.fa-stat-group-item:hover:not(:disabled) {
  background: color-mix(in srgb, var(--fa-theme-main) 5%, transparent);
  border-radius: 4px;
}

button.fa-stat-group-item[aria-pressed="true"] {
  background: color-mix(in srgb, var(--fa-theme-main) 10%, transparent);
  border-radius: 4px;
}

button.fa-stat-group-item[aria-pressed="true"] .fa-stat-label {
  font-weight: var(--font-weight-semibold);
  color: var(--fa-theme-ink);
}

button.fa-stat-group-item:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}

button.fa-stat-group-item:disabled {
  cursor: default;
  opacity: 0.6;
}
</style>
