<template>
  <FaCard
    :as="clickable ? 'button' : 'article'"
    :type="clickable ? 'button' : undefined"
    :disabled="clickable && (disabled || loading) ? true : undefined"
    :aria-busy="loading || undefined"
    :class="[boxStyle, theme && `fa-theme-${theme}`, tone && `fa-card-tone-${tone}`]"
    :compact="compact"
    class="fa-stats-card"
    @click="clickable && emit('activate', $event)"
  >
    <div class="fa-stats-copy">
      <div v-if="title" class="fa-stat-label" :style="{ color: textColor }">{{ title }}</div>
      <div class="fa-stat-value">
        <ElSkeleton v-if="loading" :rows="0" animated />
        <slot v-else name="value" :value="displayValue">{{ displayValue }}</slot>
        <span v-if="!loading && hasValue && unit" class="fa-stat-caption">{{ unit }}</span>
      </div>
      <div v-if="description || trend || $slots.footer" class="fa-stats-caption fa-stat-caption">
        <slot name="footer">
          <span v-if="description" :style="{ color: textColor }">{{ description }}</span>
          <span
            v-if="trend"
            :class="trend.tone && `fa-card-tone-${trend.tone}`"
            class="fa-stat-trend"
          >
            {{ trend.label }}
          </span>
        </slot>
      </div>
    </div>
    <span v-if="icon || $slots.icon" class="fa-stats-icon" :class="iconStyle" aria-hidden="true">
      <slot name="icon"><FaSvgIcon v-if="icon" :icon="icon" /></slot>
    </span>
    <FaSvgIcon v-if="showArrow" icon="ri:arrow-right-s-line" aria-hidden="true" />
  </FaCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import FaCard from "../fa-card/index.vue";
import type { CardTheme, CardTone, CardValue } from "../card.types";

defineOptions({ name: "FaStatsCard" });

const props = withDefaults(
  defineProps<{
    title?: string;
    value?: CardValue;
    count?: number;
    unit?: string;
    icon?: string;
    description?: string;
    theme?: CardTheme;
    tone?: CardTone;
    trend?: { label: string; tone?: CardTone };
    compact?: boolean;
    loading?: boolean;
    clickable?: boolean;
    disabled?: boolean;
    // Keep the existing presentation props for callers of FaStatsCard.
    decimals?: number;
    separator?: string;
    boxStyle?: string;
    iconStyle?: string;
    textColor?: string;
    showArrow?: boolean;
    iconSize?: number;
    iconBgRadius?: number;
  }>(),
  { decimals: 0, separator: "," }
);

const emit = defineEmits<{ activate: [event: MouseEvent] }>();
const value = computed(() => (props.value === undefined ? props.count : props.value));
const hasValue = computed(
  () =>
    value.value != null &&
    value.value !== "" &&
    (typeof value.value !== "number" || Number.isFinite(value.value))
);
const displayValue = computed(() => {
  if (!hasValue.value) return "—";
  if (props.value === undefined && typeof value.value === "number") {
    const [integer = "", fraction] = value.value.toFixed(props.decimals).split(".");
    const formatted = integer.replace(/\B(?=(\d{3})+(?!\d))/g, () => props.separator);
    return fraction ? `${formatted}.${fraction}` : formatted;
  }
  return value.value;
});
</script>

<style scoped>
.fa-stats-card {
  display: flex;
  gap: var(--fa-card-gap);
  align-items: flex-start;
  justify-content: space-between;
  min-height: var(--fa-stat-min-height);
  text-align: start;
}

.fa-stats-card.fa-card-compact {
  align-items: center;
  min-height: var(--fa-stat-compact-min-height);
}

button.fa-stats-card {
  width: 100%;
  cursor: pointer;
}

button.fa-stats-card:disabled {
  cursor: default;
}

button.fa-stats-card:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.fa-stats-copy {
  display: grid;
  flex: 1;
  gap: 4px;
  min-width: 0;
}

.fa-stat-value > .fa-stat-caption {
  margin-inline-start: 4px;
}

.fa-stats-caption {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
}

.fa-stat-trend {
  color: var(--fa-stat-tone);
}

.fa-stats-icon {
  display: grid;
  flex: 0 0 40px;
  place-items: center;
  height: 40px;
  font-size: 20px;
  color: var(--fa-stat-tone);
  background: color-mix(in srgb, var(--fa-stat-tone) 10%, transparent);
  border-radius: var(--fa-card-radius);
}

/* 主题卡片已是浅色背景：图标底改用表面色，形成白底色块 */
.fa-stats-card[class*="fa-theme-"] .fa-stats-icon {
  background: var(--default-box-color);
}

.fa-card-compact .fa-stat-value {
  font-size: var(--font-size-h1);
}

.fa-card-compact .fa-stats-icon {
  flex-basis: 32px;
  height: 32px;
}
</style>
