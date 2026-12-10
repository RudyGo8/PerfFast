<template>
  <FaCard :title="title" :heading="heading" :compact="compact" class="fa-distribution">
    <template v-if="$slots.actions" #actions><slot name="actions" /></template>
    <div class="fa-distribution-content">
      <div v-if="showTotal" class="fa-distribution-total">
        <span v-if="totalLabel" class="fa-stat-label">{{ totalLabel }}</span>
        <strong class="fa-stat-value">{{
          total === undefined && segments.length ? sum : (total ?? "—")
        }}</strong>
        <span v-if="description" class="fa-stat-caption">{{ description }}</span>
      </div>
      <div v-if="segments.length" class="fa-distribution-breakdown">
        <div class="fa-distribution-bar" aria-hidden="true">
          <span
            v-for="item in positiveSegments"
            :key="item.key"
            class="fa-distribution-segment"
            :class="item.colorClass"
            :style="{ width: `${item.percent}%`, '--fa-stat-tone': item.color }"
          />
        </div>
        <ul class="fa-distribution-legend">
          <li
            v-for="item in segments"
            :key="item.key"
            :class="item.colorClass"
            :style="{ '--fa-stat-tone': item.color }"
          >
            <i aria-hidden="true" />
            <span class="fa-stat-label">{{ item.label }}</span>
            <strong>{{ item.value }}</strong>
            <span class="fa-stat-caption">{{ percentFormatter.format(item.percent) }}%</span>
          </li>
        </ul>
      </div>
      <p v-else class="fa-stat-caption">{{ emptyText || $t("cards.empty") }}</p>
    </div>
  </FaCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import FaCard from "../fa-card/index.vue";
import type { DistributionItem } from "../card.types";

defineOptions({ name: "FaDistributionCard" });

const props = withDefaults(
  defineProps<{
    title: string;
    items: DistributionItem[];
    heading?: "h2" | "h3" | "h4";
    total?: number | null;
    totalLabel?: string;
    description?: string;
    compact?: boolean;
    showTotal?: boolean;
    emptyText?: string;
  }>(),
  { showTotal: true }
);

const sum = computed(() => props.items.reduce((total, item) => total + Math.max(0, item.value), 0));
const segments = computed(() =>
  props.items.map((item, index) => {
    const share = item.percent ?? (sum.value ? (item.value / sum.value) * 100 : 0);
    return {
      ...item,
      percent: Number.isFinite(share) ? Math.min(100, Math.max(0, share)) : 0,
      colorClass: item.tone ? `fa-card-tone-${item.tone}` : `fa-dist-shade-${index % 4}`,
    };
  })
);
const positiveSegments = computed(() => segments.value.filter((item) => item.percent > 0));
const percentFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 2 });
</script>

<style scoped>
.fa-distribution-content {
  display: flex;
  flex-wrap: wrap;
  gap: var(--fa-card-gap);
  align-items: center;
}

.fa-distribution-total {
  display: grid;
  flex: 0 1 auto;
  gap: 2px;
  min-width: 0;
}

.fa-distribution-breakdown {
  display: grid;
  flex: 1 1 220px;
  gap: 8px;
  min-width: 0;
}

.fa-distribution-bar {
  display: flex;
  height: 6px;
  overflow: hidden;
  background: var(--el-fill-color);
  border-radius: 3px;
}

.fa-distribution-segment {
  background-color: var(--fa-stat-tone);
}

.fa-dist-shade-1 {
  --fa-stat-tone: color-mix(in srgb, var(--brand-nav-color) 72%, var(--el-bg-color));
}

.fa-dist-shade-2 {
  --fa-stat-tone: color-mix(in srgb, var(--brand-nav-color) 50%, var(--el-bg-color));
}

.fa-dist-shade-3 {
  --fa-stat-tone: color-mix(in srgb, var(--brand-nav-color) 32%, var(--el-bg-color));
}

.fa-distribution-legend {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 144px), 1fr));
  gap: 6px 12px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.fa-distribution-legend li {
  display: grid;
  grid-template-columns: 8px minmax(0, max-content) auto auto;
  gap: 6px;
  align-items: baseline;
  justify-content: start;
  font-variant-numeric: tabular-nums;
}

.fa-distribution-legend i {
  width: 8px;
  height: 8px;
  background: var(--fa-stat-tone);
  border-radius: 2px;
}

.fa-distribution-legend strong {
  font-weight: var(--font-weight-semibold);
  color: var(--fa-stat-tone);
  color: color-mix(in srgb, var(--fa-stat-tone) 80%, var(--el-text-color-primary));
}
</style>
