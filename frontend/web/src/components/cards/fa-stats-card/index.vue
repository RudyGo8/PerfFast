<template>
  <FaCard
    :as="clickable ? 'button' : 'article'"
    :type="clickable ? 'button' : undefined"
    :disabled="clickable && (disabled || loading) ? true : undefined"
    :aria-busy="loading || undefined"
    :class="[
      boxStyle,
      tone && `fa-card-tone-${tone}`,
      `is-${layout}`,
      { 'is-plain': plain, 'has-halo': halo && !plain },
    ]"
    :compact="compact"
    class="fa-stats-card"
    @click="clickable && emit('activate', $event)"
  >
    <div class="fa-stats-copy">
      <div v-if="title" class="fa-stat-label" :style="{ color: textColor }">{{ title }}</div>
      <div class="fa-stat-value" :class="{ 'is-empty': !hasValue }">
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
import type { CardTone, CardValue } from "../card.types";

defineOptions({ name: "FaStatsCard" });

const props = withDefaults(
  defineProps<{
    title?: string;
    value?: CardValue;
    count?: number;
    unit?: string;
    icon?: string;
    description?: string;
    tone?: CardTone;
    /** 展示变体：default 横排；hero 数值在上（首页统计）；kpi 彩色数值 + 浅色图标（工作台） */
    layout?: "default" | "hero" | "kpi";
    /** 去掉卡片底色与边框，用于已经处在卡片内部的统计区 */
    plain?: boolean;
    /** 品牌蓝光圈（浅蓝底 + 蓝灰描边）；首页统计卡传 false 保持原有外观 */
    halo?: boolean;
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
  { decimals: 0, separator: ",", layout: "default", halo: true }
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

/* 统计卡统一带品牌蓝光圈：浅蓝底 + 蓝灰描边；plain（已处在卡片内部）与 halo=false 除外 */
.fa-stats-card.has-halo {
  background: var(--fa-card-halo-bg);

  --fa-card-surface-border: var(--fa-card-halo-border);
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

button.fa-stats-card:hover:not(:disabled) {
  background: var(--el-fill-color-light);
}

button.fa-stats-card.has-halo:hover:not(:disabled) {
  background: var(--fa-card-halo-bg-hover);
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

.fa-card-compact .fa-stat-value {
  font-size: var(--font-size-h1);
}

.fa-card-compact .fa-stats-icon {
  flex-basis: 32px;
  height: 32px;
}

/* 首页统计卡：数值占主位，图标落在右上，标题与说明贴底。 */
.fa-stats-card.is-hero {
  display: grid;
  grid-template-rows: auto auto auto;
  grid-template-columns: minmax(0, 1fr) auto;
  row-gap: 2px;
  align-content: space-between;
  align-items: start;
  min-height: 144px;

  --fa-card-padding: 20px 24px;
}

.is-hero .fa-stats-copy {
  display: contents;
}

.is-hero .fa-stat-value {
  grid-area: 1 / 1;
  font-size: var(--fa-stat-size);
  font-weight: var(--font-weight-bold);
}

.is-hero .fa-stat-label {
  grid-area: 2 / 1;
  font-size: var(--font-size-body);
}

.is-hero .fa-stats-caption {
  grid-area: 3 / 1;
}

.is-hero .fa-stats-icon {
  flex: none;
  grid-area: 1 / 2;
  width: 48px;
  height: 48px;
  font-size: 24px;
  border-radius: 12px;
}

/* 工作台 KPI 卡：浅色小图标 + 核心数字 + 底部辅助色带。
   数字与色带是卡片主体，统一用性能蓝；图标芯片保留调用方的语义色或分类色。 */
.fa-stats-card.is-kpi {
  display: grid;
  grid-template-rows: auto 1fr auto;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 6px 8px;
  align-content: start;
  min-height: 136px;

  --fa-card-padding: 16px;
}

.is-kpi .fa-stats-copy {
  display: contents;
}

.is-kpi .fa-stat-label {
  grid-area: 1 / 2;
  align-self: center;
  font-weight: var(--font-weight-medium);
}

.is-kpi .fa-stats-icon {
  flex: none;
  grid-area: 1 / 1;
  width: 26px;
  height: 26px;
  font-size: 15px;
  /* 允许调用方传入更浅的容器底色，缺省仍按主色 13% 混合 */
  background: var(--fa-stat-soft, color-mix(in srgb, var(--fa-stat-tone) 13%, transparent));
  border-radius: 7px;
}

.is-kpi .fa-stat-value {
  grid-area: 2 / 1 / auto / -1;
  align-self: center;
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-bold);
  color: var(--brand-blue-ink);
}

/* 缺值保持中性色，避免把占位符当成预警色读。 */
.is-kpi .fa-stat-value.is-empty {
  color: var(--el-text-color-placeholder);
}

.is-kpi .fa-stats-caption {
  grid-area: 3 / 1 / auto / -1;
  align-self: end;
  padding: 6px 10px;
  background: var(--brand-blue-soft);
  border-radius: 6px;
}

/* 业务页 KPI 与评价页统计卡共用尺寸。 */
.fa-stats-card.is-kpi.fa-card-compact {
  row-gap: 4px;
  min-height: var(--fa-stat-min-height);

  --fa-card-padding: var(--fa-stat-padding);
}

.fa-stats-card.is-kpi.fa-card-compact .fa-stat-value {
  font-weight: var(--font-weight-semibold);
}

.fa-stats-card.is-kpi.fa-card-compact .fa-stats-caption {
  padding: 3px 8px;
}

/* 已处于卡片内部时去掉自身底色与边框，避免叠框。 */
.fa-stats-card.is-plain {
  min-height: 0;

  --fa-card-padding: 0;

  background: none !important;
  border: 0 !important;
  box-shadow: none !important;
}
</style>
