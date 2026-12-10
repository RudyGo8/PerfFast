<!--
  工作台环形占比卡：环心显示总数，图例在下方，空数据时用紧凑空状态占位。
  由 workbench 的「经营分析」区复用，不作为全局公共组件。
-->
<template>
  <FaChartCard
    :title="title"
    :description="description"
    :loading="loading"
    :empty="!items.length"
    :empty-text="emptyText"
    min-height="164px"
    compact
    class="workbench-donut"
  >
    <div class="donut-ring">
      <FaECharts :options="option" height="100%" inherit-theme not-merge />
      <div class="donut-center">
        <strong>{{ total }}</strong>
      </div>
    </div>
    <ul class="donut-legend">
      <li v-for="item in items" :key="item.name">
        <i class="donut-dot" :style="{ background: item.color }"></i>
        <span class="donut-name">{{ item.name }}</span>
        <span class="donut-value">{{ item.value }}</span>
      </li>
    </ul>
  </FaChartCard>
</template>

<script setup lang="ts">
import { computed } from "vue";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import type { EChartsOption } from "@/plugins/echarts";

defineOptions({ name: "WorkbenchDonut" });

interface DonutItem {
  name: string;
  value: number;
  color: string;
}

const props = withDefaults(
  defineProps<{
    title: string;
    description?: string;
    items: DonutItem[];
    emptyText?: string;
    loading?: boolean;
    height?: string;
  }>(),
  { height: "132px" }
);

const total = computed(() => props.items.reduce((sum, item) => sum + item.value, 0));

const option = computed<EChartsOption>(() => ({
  tooltip: { trigger: "item", formatter: "{b}: {c} ({d}%)" },
  series: [
    {
      type: "pie",
      center: ["50%", "50%"],
      radius: ["62%", "86%"],
      avoidLabelOverlap: false,
      label: { show: false },
      labelLine: { show: false },
      // 透明描边让相邻扇区之间透出卡片底色，深浅主题都不用换色
      itemStyle: { borderWidth: 2, borderRadius: 4, borderColor: "transparent" },
      data: props.items.map((item) => ({
        name: item.name,
        value: item.value,
        itemStyle: { color: item.color },
      })),
    },
  ],
}));
</script>

<style scoped>
.donut-ring {
  position: relative;
  min-width: 0;
  height: v-bind(height);
}

.donut-center {
  position: absolute;
  inset: 50% auto auto 50%;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.donut-center strong {
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-bold);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-h1);
  color: var(--el-text-color-primary);
}

.donut-legend {
  display: grid;
  gap: 4px;
  padding: 0;
  margin: 8px 0 0;
  list-style: none;
}

.donut-legend li {
  display: grid;
  grid-template-columns: 8px minmax(0, 1fr) auto;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.donut-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
}

.donut-name {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.donut-value {
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
}
</style>
