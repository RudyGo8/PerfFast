<!--
  一级策略 6 态风险徽章：地图详情、季度监控、仪表盘预警清单共用同一色标与圆角样式。
  未填报使用中性灰虚线，不计入 6 态风险。
-->
<template>
  <span v-if="state" class="strategy-risk-badge" :style="{ background: color, color: ink }">
    {{ label }}
  </span>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { strategyRiskColor, strategyRiskInk, type StrategyRiskState } from "./strategy-labels";

defineOptions({ name: "StrategyRiskBadge" });

const props = defineProps<{
  state: StrategyRiskState | null;
  label: string;
}>();

const color = computed(() => (props.state ? strategyRiskColor(props.state) : "transparent"));
const ink = computed(() => (props.state ? strategyRiskInk(props.state) : "inherit"));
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
</style>
