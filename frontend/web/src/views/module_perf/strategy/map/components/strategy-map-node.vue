<!--
  战略地图节点：公司 / 战略 / 一级策略 / 二级策略四种视觉层级。
  战略主题展示进度条，一级策略展示进度与风险，二级策略仅展示名称与承接部门。
-->
<template>
  <div
    class="map-node"
    :class="[
      `is-${data.level}`,
      data.state ? `state-${data.state}` : '',
      {
        'is-dimmed': dimmed,
        'is-chain': chain,
        'is-matched': matched,
        'is-active': active || selected,
      },
    ]"
    :style="{ width: `${data.width}px`, height: `${data.height}px` }"
  >
    <Handle type="target" :position="Position.Left" class="map-node__handle" />
    <Handle type="source" :position="Position.Right" class="map-node__handle" />

    <FaInfoTip
      v-if="data.level !== 'company'"
      :content="data.name"
      placement="top"
      :show-after="400"
      :disabled="!data.name"
    >
      <div class="map-node__title">{{ data.name }}</div>
    </FaInfoTip>
    <div v-else class="map-node__title">{{ data.name }}</div>

    <div class="map-node__meta">
      <template v-if="data.level === 'company'">
        <span class="map-node__count">{{
          t("module_perf.strategy.map.strategyCount", { count: data.childrenCount }) +
          " · " +
          periodLabel
        }}</span>
      </template>
      <template v-else-if="data.level === 'level2'">
        <span class="map-node__dept" :title="data.deptName"
          >{{ t("module_perf.strategy.map.dept") }} · {{ data.deptName || "—" }}</span
        >
      </template>
      <template v-else>
        <span class="map-node__owner" :title="data.ownerName"
          >{{ t("module_perf.strategy.management.colOwner") }} · {{ data.ownerName || "—" }}</span
        >
        <span v-if="showPercent" class="map-node__percent">{{ data.progressPercent }}%</span>
        <span v-if="showState" class="map-node__state">{{ stateLabel }}</span>
      </template>
    </div>
    <div v-if="data.level === 'strategy' && !annual" class="map-node__progress">
      <div class="map-node__bar" aria-hidden="true">
        <span :style="{ width: Math.min(100, Math.max(0, data.progressPercent ?? 0)) + '%' }" />
      </div>
      {{
        data.reported
          ? data.progressPercent + "%"
          : t("module_perf.strategy.dashboard.not_reported")
      }}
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
      <ElIcon :size="10">
        <ArrowDown v-if="!data.collapsed" />
        <ArrowRight v-else />
      </ElIcon>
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
  periodLabel: string;
  selected?: boolean;
  /** 选中/筛选等交互态由地图页按节点传入，避免重建整张节点数据对象 */
  active?: boolean;
  dimmed?: boolean;
  chain?: boolean;
  matched?: boolean;
  /** 全年模式：纯战略展示，不显示进度与风险状态 */
  annual?: boolean;
}>();

const active = computed(() => props.active === true);
const dimmed = computed(() => props.dimmed === true);
const chain = computed(() => props.chain === true);
const matched = computed(() => props.matched === true);

const emit = defineEmits<{ toggle: [] }>();
const { t } = useI18n();

const stateLabel = computed(() =>
  props.data.state === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : t(`module_perf.strategy.risk.${props.data.state}`)
);
const hasToggle = computed(
  () =>
    props.data.level !== "level2" && props.data.level !== "company" && props.data.childrenCount > 0
);
// 一级策略展示进度百分比，战略主题只保留微进度条；二级策略不展示进度。
const showPercent = computed(
  () => props.data.level === "level1" && props.data.reported && !props.annual
);
const showState = computed(
  () => props.data.level === "level1" && !!props.data.state && !props.annual
);
</script>

<style scoped>
/* 节点内部只用六级字号里的 Body / Data / Caption 三档。 */
.map-node {
  --level-accent: var(--map-accent-l2, var(--el-border-color-darker));
  --state-color: var(--el-text-color-placeholder);

  position: relative;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  gap: 6px;
  justify-content: center;
  padding: 9px 14px;
  overflow: visible;
  font-family: var(--brand-font);
  cursor: pointer;
  user-select: none;
  background: var(--map-node-bg, var(--el-bg-color));
  border: 1px solid var(--el-border-color);
  border-radius: 8px;
  transition:
    opacity 0.18s ease,
    border-color 0.18s ease,
    background-color 0.18s ease;
}

.map-node::before {
  position: absolute;
  top: 0;
  bottom: 0;
  left: 0;
  width: 3px;
  content: "";
  background: var(--level-accent);
  border-radius: 0 2px 2px 0;
}

.map-node:hover {
  border-color: var(--el-border-color-darker);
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

/* 层级：战略主题青色，一级策略白底，二级策略绿色。 */
.map-node.is-strategy {
  --level-accent: var(--map-accent-strategy, var(--brand-blue-ink));
}

.map-node.is-level1 {
  --level-accent: var(--map-accent-l1, var(--vi-brand-teal));
}

.map-node.is-level2 {
  background: var(--map-level2-bg, var(--vi-surface));
}

/* 风险只染状态标签，不改变层级色条和节点底色；色值由页面统一注入。 */
.map-node.state-normal {
  --state-color: var(--map-state-normal, var(--vi-risk-normal));
}

.map-node.state-attention {
  --state-color: var(--map-state-attention, var(--vi-risk-attention));
}

.map-node.state-warning {
  --state-color: var(--map-state-warning, var(--vi-risk-warning));
}

.map-node.state-risk {
  --state-color: var(--map-state-risk, var(--vi-risk-risk));
}

.map-node.state-severe {
  --state-color: var(--map-state-severe, var(--vi-risk-severe));
}

.map-node.state-closed {
  --state-color: var(--map-state-closed, var(--vi-risk-closed));
}

.map-node.state-not_reported {
  --state-color: var(--map-state-not_reported, var(--el-text-color-placeholder));
}

.map-node.is-dimmed {
  opacity: 0.22;
}

.map-node.is-active {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.map-node.is-matched:not(.is-active),
.map-node.is-chain:not(.is-active) {
  border-color: var(--el-color-primary-light-5);
}

/* 公司根节点：深蓝渐变；深浅主题都保持深色底。 */
.map-node.is-company {
  --level-accent: var(--map-company-accent, var(--brand-orange));

  justify-content: center;
  padding: 14px 16px 14px 20px;
  color: var(--vi-white);
  background: var(--map-company-bg);
  border-color: var(--map-company-border, rgb(255 255 255 / 9%));
}

.map-node.is-company::before,
.map-node.is-level1::before {
  display: none;
}

.map-node.is-company:hover {
  border-color: color-mix(
    in srgb,
    var(--map-company-accent, var(--brand-orange)) 42%,
    var(--map-company-border)
  );
}

.map-node__state {
  flex-shrink: 0;
  padding: 1px 7px;
  font-size: var(--font-size-caption);
  font-weight: 600;
  line-height: 15px;
  color: var(--vi-risk-ink);
  background: var(--state-color);
  border-radius: 999px;
}

.state-severe .map-node__state,
.state-risk .map-node__state,
.state-closed .map-node__state {
  color: var(--vi-white);
}

.map-node__progress {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: var(--font-size-caption);
}

.map-node__title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  font-size: var(--font-size-data);
  font-weight: 500;
  line-height: 17px;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.is-strategy .map-node__title,
.is-company .map-node__title {
  font-weight: 600;
}

.is-company .map-node__title {
  font-size: var(--font-size-body);
  line-height: 20px;
  color: var(--vi-white);
}

.is-level2 .map-node__title {
  font-size: var(--font-size-caption);
  font-weight: 500;
  line-height: 16px;
}

.is-level2 .map-node__meta {
  color: var(--el-text-color-regular);
}

.map-node__meta {
  display: flex;
  gap: 6px;
  align-items: center;
  min-height: 17px;
  overflow: hidden;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

.is-company .map-node__meta {
  min-height: 18px;
  color: rgb(255 255 255 / 72%);
}

.map-node__owner,
.map-node__dept,
.map-node__count {
  overflow: hidden;
  text-overflow: ellipsis;
}

.map-node__percent {
  flex-shrink: 0;
  margin-left: auto;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-primary);
}

.map-node__bar {
  flex: 1;
  height: 5px;
  overflow: hidden;
  background: var(--el-fill-color);
  border-radius: 999px;
}

.map-node__bar > span {
  display: block;
  height: 100%;
  background: var(--map-progress);
  border-radius: 999px;
  transition: width 0.3s ease;
}

.map-node__toggle {
  position: absolute;
  top: 50%;
  right: -10px;
  z-index: 2;
  display: inline-flex;
  gap: 1px;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0;
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
  line-height: 1;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 999px;
  transform: translateY(-50%);
}

.map-node__toggle:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}
</style>
