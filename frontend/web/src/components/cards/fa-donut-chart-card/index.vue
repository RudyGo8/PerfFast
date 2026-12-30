<!-- 环型图卡片 -->
<template>
  <div class="fa-card overflow-hidden" :style="{ height: `${height}rem` }">
    <div class="flex box-border h-full p-5 pr-2">
      <div class="flex w-full items-start gap-5">
        <div class="flex justify-between h-full flex-1 flex-col">
          <p class="m-0 text-xl font-medium leading-tight text-g-900">
            {{ title }}
          </p>
          <div>
            <p class="m-0 mt-2.5 text-xl font-medium leading-tight text-g-900">
              {{ formatNumber(value) }}
            </p>
            <div
              class="mt-1.5 text-xs font-medium"
              :class="percentage > 0 ? 'text-success' : 'text-danger'"
            >
              {{ percentage > 0 ? "+" : "" }}{{ percentage }}%
              <span v-if="percentageLabel">{{ percentageLabel }}</span>
            </div>
          </div>
          <div class="mt-2 flex gap-4 text-xs text-g-600">
            <div v-if="currentValue" class="flex items-center justify-center">
              <div class="size-2 bg-theme rounded mr-2"></div>
              {{ currentValue }}
            </div>
            <div v-if="previousValue" class="flex items-center justify-center">
              <div class="size-2 bg-g-400 rounded mr-2"></div>
              {{ previousValue }}
            </div>
          </div>
        </div>
        <div class="flex items-center h-full max-w-40 flex-1">
          <FaRingChart
            height="7.5rem"
            :data="chartData"
            :radius="radius"
            :show-legend="false"
            :show-tooltip="false"
          />
        </div>
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { getCssVar } from "@utils";
import { useChartOps } from "@/hooks/core/useChart";

defineOptions({ name: "FaDonutChartCard" });

interface Props {
  /** 数值 */
  value: number;
  /** 标题 */
  title: string;
  /** 百分比 */
  percentage: number;
  /** 百分比标签 */
  percentageLabel?: string;
  /** 当前年份 */
  currentValue?: string;
  /** 去年年份 */
  previousValue?: string;
  /** 高度 */
  height?: number;
  /** 颜色 */
  color?: string;
  /** 半径 */
  radius?: [string, string];
  /** 数据 */
  data: [number, number];
}

const props = withDefaults(defineProps<Props>(), {
  height: 9,
  data: () => [0, 0],
});

const formatNumber = (num: number) => {
  return num.toLocaleString();
};

const chartData = computed(() => [
  {
    name: props.currentValue ?? "",
    value: props.data[0],
    itemStyle: { color: props.color || useChartOps().themeColor },
  },
  {
    name: props.previousValue ?? "",
    value: props.data[1],
    itemStyle: { color: getCssVar("--vi-border-soft").trim() },
  },
]);
</script>
