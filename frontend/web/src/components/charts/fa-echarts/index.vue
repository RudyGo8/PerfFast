<!--
 * 基于 ECharts 的 Vue3 图表组件
 * 版权所有 © 2021-present 有来开源组织
 *
 * 开源协议：https://opensource.org/licenses/MIT
 * 项目地址：https://gitee.com/youlaiorg/vue3-element-admin
 * 参考：https://echarts.apache.org/handbook/zh/basics/import/#%E6%8C%89%E9%9C%80%E5%BC%95%E5%85%A5-echarts-%E5%9B%BE%E8%A1%A8%E5%92%8C%E7%BB%84%E4%BB%B6
 *
 * 在使用时，请保留此注释，感谢您对开源的支持！
-->

<template>
  <div ref="chartRef" :style="{ width, height }"></div>
</template>

<script setup lang="ts">
// 引入 echarts 核心模块，核心模块提供了 echarts 使用必须要的接口。
import * as echarts from "echarts/core";
import type {
  EChartsOption,
  XAXisComponentOption,
  YAXisComponentOption,
  TooltipComponentOption,
} from "echarts";
// 引入柱状、折线和饼图常用图表
import { BarChart, CustomChart, GaugeChart, LineChart, PieChart, RadarChart } from "echarts/charts";
// 引入标题，提示框，直角坐标系，数据集，内置数据转换器组件，
import {
  DataZoomComponent,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
} from "echarts/components";
// 引入 Canvas 渲染器，注意引入 CanvasRenderer 或者 SVGRenderer 是必须的一步
import { CanvasRenderer } from "echarts/renderers";

import { ref, watch, onMounted, onActivated, onDeactivated, onBeforeUnmount } from "vue";

defineOptions({ name: "FaECharts" });

// 按需注册组件
echarts.use([
  RadarChart,
  CanvasRenderer,
  BarChart,
  LineChart,
  PieChart,
  CustomChart,
  GaugeChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  DataZoomComponent,
]);

interface Props {
  options: echarts.EChartsCoreOption;
  width?: string;
  height?: string;
  notMerge?: boolean;
  replaceMerge?: string[];
  /** 让图表文字与坐标轴继承所在页面的字体及明暗主题。 */
  inheritTheme?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  width: "100%",
  height: "100%",
  notMerge: false,
  inheritTheme: false,
});

const chartRef = ref<HTMLDivElement | null>(null);
let chartInstance: echarts.ECharts | null = null;
let observer: ResizeObserver | undefined;
let themeObserver: MutationObserver | undefined;
let visibilityObserver: IntersectionObserver | undefined;
let visibleOnce = false;
let active = false;
let dirty = true;
let appliedTheme = "";
const themeKey = () =>
  props.inheritTheme
    ? `${document.documentElement.className}|${document.documentElement.getAttribute("style") || ""}`
    : "";
let observedWidth = 0;
let observedHeight = 0;

function themedOptions() {
  let options = props.options as EChartsOption;
  // 单绘图区、底部横向图例共用紧凑布局；侧边图例和多绘图区保留专用配置。
  if (
    options.grid &&
    !Array.isArray(options.grid) &&
    options.xAxis &&
    options.yAxis &&
    options.legend &&
    !Array.isArray(options.legend) &&
    options.legend.bottom != null &&
    options.legend.orient !== "vertical"
  ) {
    options = {
      ...options,
      grid: {
        left: 58,
        right: 22,
        top: 26,
        containLabel: false,
        ...options.grid,
        bottom: 58,
        outerBoundsMode: options.grid.outerBoundsMode ?? "auto",
      },
      legend: {
        ...options.legend,
        bottom: 0,
        padding: 5,
        type: "scroll",
        itemGap: 10,
        itemWidth: 14,
        itemHeight: 7,
      },
    };
  }
  if (!props.inheritTheme || !chartRef.value) return options;
  const style = getComputedStyle(chartRef.value);
  const read = (name: string) => style.getPropertyValue(name).trim();
  const muted = read("--el-text-color-secondary") || read("--vi-ink-3");
  const border = read("--el-border-color-lighter") || read("--vi-border-soft");
  const text = {
    fontFamily: style.fontFamily,
    fontSize: 12,
    fontWeight: 400,
    color: read("--el-text-color-primary") || read("--vi-ink-1"),
  };
  const axisTheme = (axis: XAXisComponentOption | YAXisComponentOption) => ({
    ...axis,
    axisLabel: {
      ...axis.axisLabel,
      ...text,
      color: read("--vi-ink-4") || muted,
      margin: axis.type === "category" ? 12 : 8,
    },
    axisTick: { ...axis.axisTick, show: false },
    nameTextStyle: { ...axis.nameTextStyle, ...text, color: muted },
    axisLine: { ...axis.axisLine, lineStyle: { ...axis.axisLine?.lineStyle, color: border } },
    splitLine: {
      ...axis.splitLine,
      lineStyle: { ...axis.splitLine?.lineStyle, color: border, type: "dashed" as const },
    },
  });
  const axes = (
    value:
      | XAXisComponentOption
      | YAXisComponentOption
      | (XAXisComponentOption | YAXisComponentOption)[]
  ) => (Array.isArray(value) ? value.map(axisTheme) : axisTheme(value));
  const tooltipTheme = (tooltip: TooltipComponentOption) => ({
    ...tooltip,
    backgroundColor: read("--el-bg-color") || read("--vi-surface"),
    borderColor: border,
    textStyle: { ...tooltip.textStyle, ...text },
  });
  return {
    color: [1, 2, 3, 4, 5].map((i) => read(`--brand-chart-${i}`)),
    ...options,
    textStyle: { ...options.textStyle, ...text },
    ...(options.xAxis ? { xAxis: axes(options.xAxis) } : {}),
    ...(options.yAxis ? { yAxis: axes(options.yAxis) } : {}),
    ...(options.legend
      ? {
          legend: Array.isArray(options.legend)
            ? options.legend.map((legend) => ({
                ...legend,
                textStyle: { ...legend.textStyle, ...text, color: muted },
              }))
            : {
                ...options.legend,
                textStyle: { ...options.legend.textStyle, ...text, color: muted },
              },
        }
      : {}),
    ...(options.tooltip
      ? {
          tooltip: Array.isArray(options.tooltip)
            ? options.tooltip.map(tooltipTheme)
            : tooltipTheme(options.tooltip),
        }
      : {}),
  };
}

function render() {
  if (!active || !chartRef.value || (!dirty && chartInstance)) return;
  if (!chartInstance) {
    if (!chartRef.value.clientWidth || !chartRef.value.clientHeight) return;
    chartInstance = echarts.init(chartRef.value);
  }
  const options = themedOptions();
  if (props.replaceMerge)
    chartInstance.setOption(options, {
      notMerge: props.notMerge,
      replaceMerge: props.replaceMerge,
    });
  else chartInstance.setOption(options, props.notMerge);
  dirty = false;
  appliedTheme = themeKey();
}

function activate() {
  if (active || !chartRef.value) return;
  active = true;
  visibleOnce = true;
  if (themeKey() !== appliedTheme) dirty = true;
  render();
  chartInstance?.resize();
  observedWidth = chartRef.value.clientWidth;
  observedHeight = chartRef.value.clientHeight;
  if (typeof ResizeObserver !== "undefined") {
    observer ??= new ResizeObserver((entries) => {
      if (!active || !entries[0]) return;
      const width = Math.round(entries[0].contentRect.width);
      const height = Math.round(entries[0].contentRect.height);
      if (width === observedWidth && height === observedHeight) return;
      observedWidth = width;
      observedHeight = height;
      if (!width || !height) return;
      if (chartInstance) chartInstance.resize();
      else render();
    });
    observer.observe(chartRef.value);
  }
  if (props.inheritTheme && typeof MutationObserver !== "undefined") {
    themeObserver ??= new MutationObserver(() => {
      dirty = true;
      render();
    });
    themeObserver.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["class", "style"],
    });
  }
}

/** 首屏外/隐藏容器里的图表延后到进入视口再初始化，避免和首屏渲染抢主线程 */
function activateWhenVisible() {
  if (active || visibleOnce || visibilityObserver || !chartRef.value) return;
  if (typeof IntersectionObserver === "undefined") {
    activate();
    return;
  }
  const observer = new IntersectionObserver(
    (entries) => {
      if (visibilityObserver !== observer || !entries.some((entry) => entry.isIntersecting)) return;
      observer.disconnect();
      visibilityObserver = undefined;
      activate();
    },
    // 严格按视口判断：首屏外图表不初始化，滚动到可见时再渲染
    { rootMargin: "0px" }
  );
  visibilityObserver = observer;
  observer.observe(chartRef.value);
}

watch(
  () => [props.options, props.inheritTheme, props.notMerge, props.replaceMerge],
  () => {
    dirty = true;
    render();
  },
  { deep: true }
);
onMounted(activateWhenVisible);
onActivated(() => {
  if (visibleOnce) activate();
  else activateWhenVisible();
});
function disconnectObservers() {
  active = false;
  observer?.disconnect();
  themeObserver?.disconnect();
  visibilityObserver?.disconnect();
  visibilityObserver = undefined;
}

onDeactivated(disconnectObservers);
onBeforeUnmount(() => {
  disconnectObservers();
  chartInstance?.dispose();
  chartInstance = null;
});
</script>
