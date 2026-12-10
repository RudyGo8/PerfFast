<!--
  战略地图节点：公司 / 战略 / 一级策略 / 二级策略四种视觉层级。
  层级用左侧色条 + 顶部层级文字表达，风险只用右上角状态点与边框着色，
  避免风险色覆盖层级色。尺寸由布局常量决定，组件只负责固定尺寸内的信息层级。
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

    <div class="map-node__head">
      <span class="map-node__level">{{ levelLabel }}</span>
      <span v-if="data.state" class="map-node__state">
        <i class="map-node__state-dot" />
        {{ stateLabel }}
      </span>
    </div>

    <ElTooltip
      v-if="data.level !== 'company'"
      :content="data.name"
      placement="top"
      :show-after="400"
      :disabled="!data.name"
    >
      <div class="map-node__title">{{ data.name }}</div>
    </ElTooltip>
    <div v-else class="map-node__title">{{ data.name }}</div>

    <div class="map-node__meta">
      <template v-if="data.level === 'company'">
        <span class="map-node__count">{{
          t("module_perf.strategy.map.strategyCount", { count: data.childrenCount })
        }}</span>
      </template>
      <template v-else-if="data.level === 'level2'">
        <span class="map-node__dept" :title="data.deptName">{{ data.deptName || "—" }}</span>
      </template>
      <template v-else>
        <span class="map-node__owner" :title="data.ownerName">{{ data.ownerName || "—" }}</span>
        <span v-if="data.reported" class="map-node__percent">{{ data.progressPercent }}%</span>
        <span v-else class="map-node__untracked">{{
          t("module_perf.strategy.dashboard.not_reported")
        }}</span>
      </template>
    </div>

    <div v-if="showProgress" class="map-node__bar" aria-hidden="true">
      <span :style="{ width: `${Math.min(100, Math.max(0, data.progressPercent ?? 0))}%` }" />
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
  /** 选中/筛选等交互态由地图页按节点传入，避免重建整张节点数据对象 */
  active?: boolean;
  dimmed?: boolean;
  chain?: boolean;
  matched?: boolean;
}>();

const active = computed(() => props.active === true);
const dimmed = computed(() => props.dimmed === true);
const chain = computed(() => props.chain === true);
const matched = computed(() => props.matched === true);

const emit = defineEmits<{ toggle: [] }>();
const { t } = useI18n();

const levelLabel = computed(() =>
  props.data.level === "company"
    ? t("module_perf.strategy.map.companyEyebrow")
    : t(`module_perf.strategy.level.${props.data.level}`)
);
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
  gap: 3px;
  padding: 12px 14px 12px 16px;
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
  top: 12px;
  bottom: 12px;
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

/* 层级：战略主题品牌橙，一级策略石板蓝灰，二级策略中性浅灰。 */
.map-node.is-strategy {
  --level-accent: var(--map-accent-strategy, var(--fa-theme-brand));
}

.map-node.is-level1 {
  --level-accent: var(--map-accent-l1, #475569);
}

.map-node.is-level2 {
  background: var(--map-level2-bg, #f5f7fa);
}

/* 风险只染状态点与文字，不改变层级色条和节点底色。 */
.map-node.state-normal {
  --state-color: var(--el-color-success);
}

.map-node.state-attention {
  --state-color: var(--el-color-info);
}

.map-node.state-warning {
  --state-color: var(--el-color-warning);
}

.map-node.state-risk {
  --state-color: var(--map-risk, #f97316);
}

.map-node.state-severe {
  --state-color: var(--el-color-danger);
}

.map-node.state-closed {
  --state-color: var(--el-text-color-disabled);
}

.map-node.state-not_reported {
  --state-color: var(--el-text-color-placeholder);
}

.map-node.is-dimmed {
  opacity: 0.16;
}

.map-node.is-active {
  outline: 2px solid var(--el-color-primary);
  outline-offset: 2px;
}

.map-node.is-matched:not(.is-active),
.map-node.is-chain:not(.is-active) {
  border-color: var(--el-color-primary-light-5);
}

/* 公司根节点：石墨深灰 + 品牌橙侧标；深浅主题都保持深色底。 */
.map-node.is-company {
  --level-accent: var(--map-company-accent, var(--brand-orange));

  justify-content: center;
  padding: 14px 16px 14px 20px;
  color: #fff;
  background: var(--map-company-bg, #2b2f34);
  border-color: var(--map-company-border, rgb(255 255 255 / 9%));
}

.map-node.is-company::before {
  top: 14px;
  bottom: 14px;
  width: 4px;
}

.map-node.is-company:hover {
  border-color: color-mix(
    in srgb,
    var(--map-company-accent, var(--brand-orange)) 42%,
    var(--map-company-border)
  );
}

.map-node__head {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  min-height: 16px;
}

.map-node__level {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  color: var(--level-accent);
  white-space: nowrap;
}

.is-company .map-node__level {
  color: rgb(255 255 255 / 70%);
  letter-spacing: 0.04em;
}

.map-node__state {
  display: inline-flex;
  flex-shrink: 0;
  gap: 4px;
  align-items: center;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

.map-node__state-dot {
  width: 6px;
  height: 6px;
  background: var(--state-color);
  border-radius: 50%;
}

.state-not_reported .map-node__state-dot {
  background: transparent;
  border: 1px dashed var(--state-color);
}

.map-node__title {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  line-height: 18px;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.is-company .map-node__title {
  font-size: var(--font-size-body);
  line-height: 20px;
  color: #fff;
}

.is-level2 .map-node__title {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  line-height: 16px;
}

.is-level2 .map-node__level {
  color: var(--el-text-color-regular);
}

.is-level2 .map-node__meta {
  color: var(--el-text-color-regular);
}

.map-node__meta {
  display: flex;
  gap: 6px;
  align-items: center;
  min-height: 16px;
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

.map-node__untracked {
  flex-shrink: 0;
  margin-left: auto;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.map-node__bar {
  height: 4px;
  margin-top: auto;
  overflow: hidden;
  background: var(--el-fill-color);
  border-radius: 999px;
}

.map-node__bar > span {
  display: block;
  height: 100%;
  background: var(--map-progress, var(--fa-theme-brand));
  border-radius: 999px;
  transition: width 0.3s ease;
}

.map-node__toggle {
  position: absolute;
  top: 50%;
  right: -14px;
  z-index: 2;
  display: inline-flex;
  gap: 1px;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 20px;
  padding: 0 5px;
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

@keyframes map-risk-pulse {
  0%,
  100% {
    box-shadow: 0 0 0 0 color-mix(in srgb, var(--state-color) 45%, transparent);
  }

  50% {
    box-shadow: 0 0 0 4px transparent;
  }
}

.state-severe .map-node__state-dot {
  animation: map-risk-pulse 1.6s ease-in-out infinite;
}

@media (prefers-reduced-motion: reduce) {
  .state-severe .map-node__state-dot {
    animation: none;
  }
}
</style>
