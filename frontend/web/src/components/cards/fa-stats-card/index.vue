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
      { 'is-plain': plain, 'is-classic': classic, 'has-halo': classic && halo && !plain },
    ]"
    :compact="compact"
    class="fa-stats-card"
    @click="clickable && emit('activate', $event)"
  >
    <div class="fa-stats-copy">
      <div v-if="title || $slots.label" class="fa-stat-label" :style="{ color: textColor }">
        <slot name="label">{{ title }}</slot>
        <FaInfoTip v-if="tip" :content="tip" class="ms-1" />
      </div>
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
import FaInfoTip from "../../display/fa-info-tip/index.vue";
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
    /** 统计口径，独立于常驻的数值说明。 */
    tip?: string;
    tone?: CardTone;
    /** 展示变体：default 横排；hero 数值在上（首页统计）；kpi 彩色数值 + 浅色图标（工作台） */
    layout?: "default" | "hero" | "kpi";
    /** 去掉卡片底色与边框，用于已经处在卡片内部的统计区 */
    plain?: boolean;
    /** 首页与工作台沿用升级前的外观：品牌蓝光圈、语义色图标、性能蓝数值 */
    classic?: boolean;
    /** 经典外观的品牌蓝光圈（浅蓝底 + 蓝灰描边）；首页统计卡传 false */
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
/* 卡片主体白底浅灰边框（FaCard 表面），悬停描边跟随强调色。 */
.fa-stats-card {
  display: flex;
  gap: var(--fa-card-gap);
  align-items: flex-start;
  justify-content: space-between;
  min-height: var(--fa-stat-min-height);
  text-align: start;
}

.fa-stats-card:hover {
  --fa-card-surface-border: color-mix(in srgb, var(--fa-stat-tone) 45%, var(--fa-card-border));
}

.fa-stats-card.fa-card-compact {
  min-height: var(--fa-stat-compact-min-height);
}

.fa-stats-card.fa-card-compact:has(> .fa-stats-icon) {
  align-items: center;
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

.fa-stats-copy {
  display: grid;
  flex: 1;
  gap: 4px;
  min-width: 0;
}

.fa-stat-value > .fa-stat-caption {
  margin-inline-start: 4px;
}

/* 核心数值与图标、底部信息条同色系；缺值保持中性色，避免把占位符当成预警色读。 */
.fa-stats-card .fa-stat-value {
  color: var(--fa-stat-tone);
}

.fa-stats-card .fa-stat-value.is-empty {
  color: var(--el-text-color-placeholder);
}

/* 底部信息条：强调色低饱和度浅底，左侧说明、右侧数值两端对齐。 */
.fa-stats-caption {
  display: flex;
  flex-wrap: wrap;
  gap: 2px 8px;
  align-items: center;
  justify-content: space-between;
  padding: 6px 10px;
  background: color-mix(in srgb, var(--fa-stat-tone) 9%, transparent);
  border-radius: 6px;
}

.fa-stat-trend {
  font-weight: var(--font-weight-semibold);
  color: var(--fa-stat-tone);
}

.fa-stats-icon {
  display: grid;
  flex: 0 0 40px;
  place-items: center;
  height: 40px;
  font-size: var(--font-size-h2);
  color: var(--fa-stat-tone);
  background: color-mix(in srgb, var(--fa-stat-tone) 13%, transparent);
  border-radius: var(--fa-card-radius);
}

/* 业务页与工作台统计数值统一 H2（20px）；首页 hero 保留经典大号。 */
.fa-stats-card:not(.is-hero) .fa-stat-value {
  font-size: var(--font-size-h2);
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
  font-size: var(--font-size-h1);
  border-radius: 12px;
}

/* 工作台 KPI 卡：浅色小图标 + 彩色核心数字 + 底部同色系信息条。 */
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
  font-size: var(--font-size-h3);
  border-radius: 7px;
}

.is-kpi .fa-stat-value {
  grid-area: 2 / 1 / auto / -1;
  align-self: center;
  font-weight: var(--font-weight-bold);
}

.is-kpi .fa-stats-caption {
  grid-area: 3 / 1 / auto / -1;
  align-self: end;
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

/* ── 经典外观（首页 / 工作台）：品牌蓝光圈 + 语义色图标 + 性能蓝数值，不跟随业务页配色变体 ── */
.fa-stats-card.is-classic {
  --fa-stat-tone: var(--brand-blue-ink);
}

.fa-stats-card.is-classic.fa-card-tone-primary {
  --fa-stat-tone: var(--fa-stat-classic-primary, var(--brand-blue-ink));
}

.fa-stats-card.is-classic.fa-card-tone-emphasis {
  --fa-stat-tone: var(--brand-orange);
}

.fa-stats-card.is-classic.fa-card-tone-success {
  --fa-stat-tone: var(--el-color-success);
}

.fa-stats-card.is-classic.fa-card-tone-warning {
  --fa-stat-tone: var(--el-color-warning);
}

.fa-stats-card.is-classic.fa-card-tone-danger {
  --fa-stat-tone: var(--el-color-danger);
}

.fa-stats-card.is-classic.fa-card-tone-info {
  --fa-stat-tone: var(--el-color-info);
}

.fa-stats-card.is-classic:hover {
  --fa-card-surface-border: var(--fa-card-border);
}

.fa-stats-card.is-classic.has-halo {
  background: var(--fa-card-halo-bg);

  --fa-card-surface-border: var(--fa-card-halo-border);
}

button.fa-stats-card.is-classic.has-halo:hover:not(:disabled) {
  background: var(--fa-card-halo-bg-hover);
}

.fa-stats-card.is-classic .fa-stat-value {
  color: var(--el-text-color-primary);
}

.fa-stats-card.is-classic.is-kpi .fa-stat-value {
  color: var(--brand-blue-ink);
}

.fa-stats-card.is-classic .fa-stat-value.is-empty {
  color: var(--el-text-color-placeholder);
}

.fa-stats-card.is-classic .fa-stats-caption {
  padding: 0;
  background: none;
}

.fa-stats-card.is-classic.is-kpi .fa-stats-caption {
  padding: 6px 10px;
  background: var(--brand-blue-soft);
}

.fa-stats-card.is-classic.is-kpi.fa-card-compact .fa-stats-caption {
  padding: 3px 8px;
}

.fa-stats-card.is-classic .fa-stats-icon {
  background: color-mix(in srgb, var(--fa-stat-tone) 10%, transparent);
}
</style>
