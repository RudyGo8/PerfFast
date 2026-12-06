<!--
  战略地图节点：公司 / 战略 / 一级策略 / 二级策略四种视觉层级。
  节点尺寸由布局常量决定，组件内只负责固定尺寸内的信息层级与风险状态表达。
-->
<template>
  <div
    class="map-node"
    :class="[
      `is-${data.level}`,
      data.state ? `state-${data.state}` : '',
      {
        'is-dimmed': data.dimmed,
        'is-chain': data.chain,
        'is-matched': data.matched,
        'is-active': data.active || selected,
      },
    ]"
    :style="{ width: `${data.width}px`, height: `${data.height}px` }"
  >
    <Handle type="target" :position="Position.Left" class="map-node__handle" />
    <Handle type="source" :position="Position.Right" class="map-node__handle" />

    <div class="map-node__head">
      <span class="map-node__level">{{ levelLabel }}</span>
      <span v-if="data.state" class="map-node__state">
        <i class="map-node__state-dot" />
        {{ stateLabel }}
      </span>
    </div>

    <div class="map-node__title" :title="data.name">{{ data.name }}</div>

    <div class="map-node__meta">
      <template v-if="data.level === 'company'">
        <span>{{
          t("module_perf.strategy.map.strategyCount", { count: data.childrenCount })
        }}</span>
      </template>
      <template v-else-if="data.level === 'level2'">
        <span class="map-node__dept">{{ data.deptName || "—" }}</span>
      </template>
      <template v-else>
        <span class="map-node__owner">{{ data.ownerName || "—" }}</span>
        <span v-if="data.reported" class="map-node__percent">{{ data.progressPercent }}%</span>
        <span v-else class="map-node__untracked">{{
          t("module_perf.strategy.dashboard.not_reported")
        }}</span>
      </template>
    </div>

    <div v-if="showProgress" class="map-node__bar">
      <span
        :style="{
          width: `${Math.min(100, Math.max(0, data.progressPercent ?? 0))}%`,
          backgroundColor: progressColor,
        }"
      />
    </div>

    <button
      v-if="hasToggle"
      type="button"
      class="map-node__toggle"
      data-map-toggle
      :title="
        data.collapsed
          ? t('module_perf.strategy.map.expand')
          : t('module_perf.strategy.map.collapse')
      "
      @click.stop="emit('toggle')"
      @pointerdown.stop
    >
      <ElIcon :size="11">
        <ArrowDown v-if="!data.collapsed" />
        <ArrowRight v-else />
      </ElIcon>
      <span>{{ data.childrenCount }}</span>
    </button>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyMapNode" });

import type { MapNodeData } from "../graph";
import { Handle, Position } from "@vue-flow/core";
import { ArrowDown, ArrowRight } from "@element-plus/icons-vue";

const props = defineProps<{
  data: MapNodeData;
  selected?: boolean;
}>();

const emit = defineEmits<{ toggle: [] }>();
const { t } = useI18n();

const levelLabel = computed(() => t(`module_perf.strategy.level.${props.data.level}`));
const stateLabel = computed(() =>
  props.data.state === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : t(`module_perf.strategy.risk.${props.data.state}`)
);
const hasToggle = computed(
  () =>
    props.data.level !== "level2" && props.data.level !== "company" && props.data.childrenCount > 0
);
const showProgress = computed(
  () => props.data.reported && props.data.level !== "company" && props.data.level !== "level2"
);
const progressColor = computed(() => {
  const grade = props.data.progressGrade;
  if (grade === "completed" || grade === "exceeded") return "var(--el-color-success)";
  if (grade === "steady_progress" || grade === "final_stage") return "var(--el-color-primary)";
  if (grade === "planning" || grade === "mid_execution") return "var(--el-color-warning)";
  return "var(--el-text-color-placeholder)";
});
</script>

<style scoped>
.map-node {
  position: relative;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  overflow: visible;
  cursor: pointer;
  user-select: none;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 10px;
  box-shadow: var(--el-box-shadow-lighter);
  transition:
    opacity 0.18s ease,
    box-shadow 0.18s ease,
    border-color 0.18s ease;
}

.map-node:hover {
  box-shadow: var(--el-box-shadow-light);
}

.map-node__handle {
  width: 1px;
  min-width: 0;
  height: 1px;
  min-height: 0;
  pointer-events: none;
  background: transparent;
  border: 0;
  opacity: 0;
}

.map-node.is-company {
  padding-left: 16px;
  color: #fff;
  background: linear-gradient(135deg, #2e5763 0%, #1b3942 100%);
  border-color: transparent;
  box-shadow: 0 10px 24px rgb(46 87 99 / 26%);
}

.map-node.is-company::before {
  position: absolute;
  top: 14px;
  bottom: 14px;
  left: 8px;
  width: 3px;
  content: "";
  background: #df603b;
  border-radius: 2px;
}

.map-node.is-strategy {
  background: linear-gradient(180deg, var(--el-bg-color) 0%, var(--el-fill-color-extra-light) 100%);
  border-left: 3px solid #df603b;
}

.map-node.is-level1 {
  border-left: 3px solid #2e5763;
}

.map-node.is-level2 {
  background: var(--el-fill-color-light);
  border-left: 3px solid var(--el-border-color-darker);
}

.map-node.state-attention {
  border-left-color: var(--el-color-info);
}

.map-node.state-warning {
  border-left-color: var(--el-color-warning);
}

.map-node.state-risk {
  border-left-color: #f97316;
}

.map-node.state-severe {
  border-left-color: var(--el-color-danger);
  box-shadow:
    0 0 0 1px var(--el-color-danger-light-7),
    0 0 20px var(--el-color-danger-light-7);
}

.map-node.is-dimmed {
  opacity: 0.2;
}

.map-node.is-active {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
  box-shadow: var(--el-box-shadow);
}

.map-node.is-matched:not(.is-active) {
  border-color: var(--el-color-primary-light-5);
}

.map-node.is-chain:not(.is-active) {
  border-color: var(--el-color-primary-light-5);
}

.map-node__head {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  min-height: 18px;
}

.map-node__level {
  padding: 0 6px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
  background: var(--el-fill-color-light);
  border-radius: 4px;
}

.is-company .map-node__level {
  color: rgb(255 255 255 / 82%);
  background: rgb(255 255 255 / 14%);
}

.map-node__state {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.map-node__state-dot {
  width: 6px;
  height: 6px;
  background: var(--el-text-color-placeholder);
  border-radius: 50%;
}

.state-normal .map-node__state-dot {
  background: var(--el-color-success);
}

.state-attention .map-node__state-dot {
  background: var(--el-color-info);
}

.state-warning .map-node__state-dot {
  background: var(--el-color-warning);
}

.state-risk .map-node__state-dot {
  background: #f97316;
}

.state-severe .map-node__state-dot {
  background: var(--el-color-danger);
  animation: map-risk-pulse 1.6s ease-in-out infinite;
}

.state-closed .map-node__state-dot {
  background: var(--el-text-color-disabled);
}

.state-not_reported .map-node__state-dot {
  background: transparent;
  border: 1px dashed var(--el-text-color-placeholder);
}

.state-attention .map-node__state {
  color: var(--el-color-info);
}

.state-warning .map-node__state {
  color: var(--el-color-warning);
}

.state-risk .map-node__state {
  color: #f97316;
}

.state-severe .map-node__state {
  color: var(--el-color-danger);
}

.map-node__title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: 13px;
  font-weight: 600;
  line-height: 18px;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  -webkit-box-orient: vertical;
}

.is-company .map-node__title,
.is-strategy .map-node__title {
  font-size: 14px;
  line-height: 19px;
}

.is-level2 .map-node__title {
  font-size: 12px;
  font-weight: 500;
  line-height: 16px;
}

.is-company .map-node__title {
  color: #fff;
}

.map-node__meta {
  display: flex;
  gap: 6px;
  align-items: center;
  min-height: 15px;
  overflow: hidden;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.is-company .map-node__meta {
  color: rgb(255 255 255 / 78%);
}

.map-node__owner,
.map-node__dept {
  overflow: hidden;
  text-overflow: ellipsis;
}

.map-node__percent {
  flex-shrink: 0;
  margin-left: auto;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.map-node__untracked {
  flex-shrink: 0;
  margin-left: auto;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.map-node__bar {
  height: 3px;
  margin-top: auto;
  overflow: hidden;
  background: var(--el-fill-color-darker);
  border-radius: 2px;
}

.map-node__bar > span {
  display: block;
  height: 100%;
  border-radius: 2px;
  transition: width 0.3s ease;
}

.map-node__toggle {
  position: absolute;
  top: 50%;
  right: -17px;
  z-index: 2;
  display: inline-flex;
  gap: 1px;
  align-items: center;
  justify-content: center;
  height: 22px;
  padding: 0 5px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 999px;
  box-shadow: var(--el-box-shadow-lighter);
  transform: translateY(-50%);
}

.map-node__toggle:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

@keyframes map-risk-pulse {
  0%,
  100% {
    box-shadow: 0 0 0 0 var(--el-color-danger-light-5);
  }

  50% {
    box-shadow: 0 0 0 4px transparent;
  }
}

@media (prefers-reduced-motion: reduce) {
  .state-severe .map-node__state-dot {
    animation: none;
  }
}
</style>
