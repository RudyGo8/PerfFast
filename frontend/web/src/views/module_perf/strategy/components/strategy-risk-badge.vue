<!--
  一级策略风险徽章：
  - 默认 6 态色标（P4.1/P4.2 原型），未填报使用中性灰；
  - palette="tracking" 时使用 P4.3 1215 的 5 态色标。
-->
<template>
  <span
    v-if="state"
    class="strategy-risk-badge"
    :class="{ 'is-tracking': palette === 'tracking' }"
    :style="{ background: color, color: ink }"
  >
    {{ label }}
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import {
  strategyRiskColor,
  strategyRiskInk,
  TRACKING_RISK_STYLE,
  type StrategyRiskState,
} from "./strategy-labels";
import type { PerfTrackingRiskStatus } from "@/api/module_perf/strategy";

defineOptions({ name: "StrategyRiskBadge" });

const props = withDefaults(
  defineProps<{
    state: StrategyRiskState | PerfTrackingRiskStatus | null;
    label: string;
    palette?: "map" | "tracking";
  }>(),
  { palette: "map" }
);

const trackingStyle = computed(() =>
  props.palette === "tracking" && props.state && props.state in TRACKING_RISK_STYLE
    ? TRACKING_RISK_STYLE[props.state as PerfTrackingRiskStatus]
    : null
);
const color = computed(() => {
  if (!props.state) return "transparent";
  if (trackingStyle.value) return trackingStyle.value.bg;
  return strategyRiskColor(props.state as StrategyRiskState);
});
const ink = computed(() => {
  if (!props.state) return "inherit";
  if (trackingStyle.value) return trackingStyle.value.tc;
  return strategyRiskInk(props.state as StrategyRiskState);
});
</script>

<style scoped>
.strategy-risk-badge {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: 18px;
  white-space: nowrap;
  border-radius: 999px;
}

.strategy-risk-badge.is-tracking {
  padding: 1px 10px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-caption);
}
</style>
