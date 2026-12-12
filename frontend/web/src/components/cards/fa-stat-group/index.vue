<template>
  <section class="fa-stat-group">
    <component :is="heading || 'h3'" v-if="title" class="fa-card-title">{{ title }}</component>
    <div class="fa-stat-group-items">
      <component
        :is="item.active === undefined ? 'div' : 'button'"
        v-for="item in items"
        :key="item.key"
        :type="item.active === undefined ? undefined : 'button'"
        :aria-pressed="item.active"
        :disabled="item.disabled"
        :class="item.tone && `fa-card-tone-${item.tone}`"
        class="fa-stat-group-item"
        @click="item.active !== undefined && !item.disabled && emit('select', item.key)"
      >
        <span class="fa-stat-label">{{ item.label }}</span>
        <strong class="fa-stat-value">{{ item.value ?? "—" }}</strong>
        <span v-if="item.description" class="fa-stat-caption">{{ item.description }}</span>
      </component>
    </div>
  </section>
</template>

<script setup lang="ts" generic="Key extends string">
import type { StatGroupItem } from "../card.types";

defineOptions({ name: "FaStatGroup" });

defineProps<{
  items: StatGroupItem<Key>[];
  title?: string;
  heading?: "h2" | "h3" | "h4";
}>();

const emit = defineEmits<{ select: [key: Key] }>();
</script>

<style scoped>
.fa-stat-group {
  min-width: 0;
}

.fa-card-title {
  margin-bottom: 8px;
}

/* 每项统计一张带品牌蓝光圈的小卡片，与 FaStatsCard 同一套光圈 */
.fa-stat-group-items {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(150px, 100%), 1fr));
  gap: var(--fa-card-gap);
}

.fa-stat-group-item {
  display: grid;
  gap: 2px;
  align-content: center;
  min-width: 0;
  min-height: var(--fa-stat-min-height);
  padding: var(--fa-stat-padding);
  text-align: start;
  background: var(--fa-card-halo-bg);
  border: 1px solid var(--fa-card-halo-border);
  border-radius: var(--fa-card-radius);
}

.fa-stat-group-item .fa-stat-value {
  font-size: var(--font-size-h1);
}

.fa-stat-group-item[class*="fa-card-tone-"] .fa-stat-value {
  color: color-mix(in srgb, var(--fa-stat-tone) 65%, var(--el-text-color-primary));
}

button.fa-stat-group-item {
  cursor: pointer;
}

button.fa-stat-group-item:hover:not(:disabled) {
  border-color: color-mix(in srgb, var(--fa-stat-tone) 70%, var(--fa-card-border));
}

button.fa-stat-group-item[aria-pressed="true"] {
  background: color-mix(in srgb, var(--fa-stat-tone) 8%, var(--default-box-color));
  border-color: var(--fa-stat-tone);
}

button.fa-stat-group-item[aria-pressed="true"] .fa-stat-label {
  font-weight: var(--font-weight-semibold);
  color: var(--brand-blue-ink);
}

button.fa-stat-group-item:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

button.fa-stat-group-item:disabled {
  cursor: default;
  opacity: 0.6;
}
</style>
