<!-- 环形图 -->
<template>
  <div class="fa-ring-chart relative w-full" :style="{ height }" v-loading="loading">
    <div ref="chartRef" class="h-full w-full"></div>
    <div
      v-if="!isEmpty && center.text"
      class="fa-ring-center"
      :style="{ left: position[0], top: position[1] }"
    >
      <strong class="fa-stat-value">{{ center.text }}</strong>
      <span v-if="center.caption" class="fa-stat-caption">{{ center.caption }}</span>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import type { EChartsOption } from "@/plugins/echarts";
import { getCssVar } from "@utils";
import { useChartOps, useChartComponent } from "@/hooks/core/useChart";
import type { RingChartProps } from "@/types/component/chart";

const { t } = useI18n();
defineOptions({ name: "FaRingChart" });

const emit = defineEmits<{ sliceHover: [index: number | null] }>();

const props = withDefaults(defineProps<RingChartProps>(), {
  // 基础配置
  height: "260px",
  loading: false,
  isEmpty: false,
  colors: () => useChartOps().colors,

  // 数据配置
  data: () => [],
  radius: () => ["50%", "80%"],
  borderRadius: 10,
  centerText: "",
  showLabel: false,

  // 交互配置
  showTooltip: true,
  showLegend: true,
  legendPosition: "bottom",
});

const position = computed(() => {
  if (!props.showLegend) return ["50%", "50%"];
  switch (props.legendPosition) {
    case "left":
      return ["60%", "50%"];
    case "right":
      return ["40%", "50%"];
    case "top":
      return ["50%", "60%"];
    default:
      return ["50%", "40%"];
  }
});

const hovered = ref<number | null>(null);
function setHover(index: number | null) {
  hovered.value = index;
  emit("sliceHover", index);
}
watch(
  () => props.data,
  () => {
    if (hovered.value !== null) setHover(null);
  }
);

const center = computed(() => {
  const item = hovered.value === null ? undefined : props.data[hovered.value];
  if (!props.hoverCenter || !item) return { text: props.centerText, caption: props.centerCaption };
  const total = props.data.reduce((sum, slice) => sum + slice.value, 0);
  return {
    text: total ? `${Math.round((item.value / total) * 100)}%` : "—",
    caption: [item.name, "·", item.value, props.valueUnit].join(" ").trim(),
  };
});

const { chartRef, isEmpty, getAnimationConfig, getTooltipStyle, getLegendStyle } =
  useChartComponent({
    props,
    chartOptions: {
      onInit(chart) {
        chart.on("mouseover", "series.pie", ({ dataIndex }) => setHover(dataIndex));
        chart.on("mouseout", "series.pie", () => setHover(null));
      },
    },
    checkEmpty: () => !props.data?.length || props.data.every((item) => item.value === 0),
    watchSources: [
      () => props.data,
      () => props.colors,
      () => props.radius,
      () => props.showLegend,
      () => props.legendPosition,
      () => props.hoverCenter,
      () => props.showTooltip,
    ],
    generateOptions: (): EChartsOption => {
      return {
        tooltip:
          props.showTooltip && !props.hoverCenter
            ? getTooltipStyle("item", {
                formatter: "{b}: {c} ({d}%)",
              })
            : { show: false },
        legend: props.showLegend
          ? getLegendStyle(props.legendPosition, { type: "scroll" })
          : undefined,
        series: [
          {
            name: t("shared.misc.ring.dataShare"),
            type: "pie",
            radius: props.radius,
            center: position.value,
            avoidLabelOverlap: false,
            itemStyle: {
              borderRadius: props.borderRadius,
              borderColor: getCssVar("--vi-surface").trim(),
              borderWidth: 0,
            },
            label: {
              show: props.showLabel,
              formatter: "{b}\n{d}%",
              position: "outside",
              color: getCssVar("--vi-ink-3").trim(),
              fontSize: 12,
            },
            emphasis: {
              label: {
                show: false,
                fontSize: 14,
                fontWeight: "bold",
              },
            },
            labelLine: {
              show: props.showLabel,
              length: 15,
              length2: 25,
              smooth: true,
            },
            data: props.data,
            color: props.colors,
            ...getAnimationConfig(),
            animationType: "expansion",
          },
        ],
      };
    },
  });
</script>

<style scoped>
.fa-ring-chart {
  container-type: size;
}

.fa-ring-center {
  position: absolute;
  display: grid;
  gap: 4px;
  justify-items: center;
  max-width: 52cqmin;
  text-align: center;
  pointer-events: none;
  transform: translate(-50%, -50%);
}

.fa-ring-center .fa-stat-value {
  font-size: min(var(--fa-stat-size), 14.3cqmin);
  font-weight: var(--font-weight-bold);
}

.fa-ring-center .fa-stat-caption {
  color: var(--el-text-color-regular);
}
</style>
