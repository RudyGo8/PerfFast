<!--
  战略地图节点详情：展示承接链、执行口径与目标内容，并提供定位/展开/维护动作。
  二级策略没有跟踪字段，详情中只展示目标与承接部门，不伪造进度。
-->
<template>
  <FaDrawer
    :model-value="modelValue"
    :title="t('module_perf.strategy.map.detailTitle')"
    size="min(520px, 100vw)"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template v-if="node">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <ElTag size="small" type="primary" effect="plain">{{ levelLabel }}</ElTag>
        <ElTag v-if="node.state" size="small" :type="stateTagType" effect="light">
          {{ stateText }}
        </ElTag>
        <ElTag v-if="node.progressGrade" size="small" type="info" effect="plain">
          {{ t(`module_perf.strategy.status.${node.progressGrade}`) }}
        </ElTag>
      </div>

      <h2 class="mb-1 text-base font-semibold leading-relaxed">{{ node.name }}</h2>
      <p v-if="node.level !== 'company'" class="mb-3 text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.strategy.map.caliber") }}：{{ period || "—" }} ·
        {{ quarterLabel }}
      </p>

      <nav
        v-if="chain.length > 1"
        class="map-chain"
        :aria-label="t('module_perf.strategy.map.chain')"
      >
        <span class="map-chain__label">{{ t("module_perf.strategy.map.chain") }}</span>
        <template v-for="(item, index) in chain" :key="item.id">
          <span v-if="index" class="map-chain__arrow">/</span>
          <button
            type="button"
            class="map-chain__item"
            :class="{ 'is-current': item.id === node.id }"
            @click="emit('select-node', item)"
          >
            {{ item.name }}
          </button>
        </template>
      </nav>

      <ElDescriptions class="mt-3" :column="1" border>
        <ElDescriptionsItem
          v-if="node.level === 'company'"
          :label="t('module_perf.strategy.map.strategyCountLabel')"
        >
          {{ node.childrenCount }}
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.level === 'strategy' && node.ownerName"
          :label="t('module_perf.strategy.map.leader')"
        >
          {{ node.ownerName }}
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.level === 'level1' && node.ownerName"
          :label="t('module_perf.strategy.map.owner')"
        >
          {{ node.ownerName }}
        </ElDescriptionsItem>
        <ElDescriptionsItem v-if="node.deptName" :label="t('module_perf.strategy.map.dept')">
          {{ node.deptName }}
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.progressPercent !== null"
          :label="t('module_perf.strategy.map.progress')"
        >
          {{ node.progressPercent }}%
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.latestTracking"
          :label="t('module_perf.strategy.map.latestTracking')"
        >
          {{ quarterLabelOf(node.latestTracking.quarter) }} ·
          {{ t(`module_perf.strategy.status.${node.latestTracking.progress_grade}`) }} ·
          {{ node.latestTracking.progress_percent }}%
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.level !== 'level2' && node.level !== 'company'"
          :label="t('module_perf.strategy.map.childrenCount')"
        >
          {{ node.childrenCount }}
        </ElDescriptionsItem>
        <ElDescriptionsItem
          v-if="node.measurementDimension"
          :label="t('module_perf.strategy.map.dimension')"
        >
          {{ node.measurementDimension }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <ElAlert
        v-if="node.state === 'not_reported'"
        class="mt-3"
        type="info"
        :closable="false"
        show-icon
        :title="t('module_perf.strategy.map.notReportedHint')"
      />

      <template v-if="node.level === 'strategy'">
        <section class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.overview") }}</h3>
          <p>{{ node.overview || "—" }}</p>
        </section>
      </template>

      <template v-else-if="node.level === 'level1' || node.level === 'level2'">
        <section class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.annualTarget") }}</h3>
          <p>{{ node.annualTarget || "—" }}</p>
        </section>
        <section class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.quarterTargets") }}</h3>
          <div class="grid grid-cols-2 gap-2">
            <div v-for="quarter in QUARTERS" :key="quarter" class="map-detail-card">
              <span>{{
                t("module_perf.strategy.map.quarterTarget", {
                  quarter: t(`module_perf.strategy.tracking.${quarter}`),
                })
              }}</span>
              <p>{{ quarterTarget(quarter) || "—" }}</p>
            </div>
          </div>
        </section>
        <section v-if="node.level === 'level1'" class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.quarterProgressTitle") }}</h3>
          <div class="flex flex-col gap-2">
            <div v-for="quarter in QUARTERS" :key="quarter" class="map-detail-card">
              <span>{{ t(`module_perf.strategy.tracking.${quarter}`) }}</span>
              <p>{{ node.progressDescs[quarter] || "—" }}</p>
            </div>
          </div>
        </section>
        <section
          v-if="node.level === 'level1' && node.latestTracking?.quarterly_actual"
          class="map-detail-section"
        >
          <h3>{{ t("module_perf.strategy.tracking.quarterlyActual") }}</h3>
          <p>{{ node.latestTracking.quarterly_actual }}</p>
        </section>
        <section v-if="node.level === 'level2'" class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.index") }}</h3>
          <div class="map-detail-card">
            <template v-if="indexRef">
              <p>
                {{ indexRef.name }}
                <template v-if="indexRef.code">（{{ indexRef.code }}）</template>
              </p>
              <ElTag v-if="!indexRef.usable" size="small" type="danger" effect="plain" class="mt-1">
                {{ t("module_perf.strategy.tracking.associationUnusable") }}
              </ElTag>
            </template>
            <p v-else class="text-(--el-text-color-placeholder)">
              {{ t("module_perf.strategy.manage.indexNone") }}
            </p>
          </div>
        </section>
        <section v-if="node.depts.length" class="map-detail-section">
          <h3>{{ t("module_perf.strategy.map.hostDepts") }}</h3>
          <div class="flex flex-wrap gap-1.5">
            <ElTag
              v-for="dept in node.depts.filter((item) => item.relation === 'host')"
              :key="dept.dept_id"
              size="small"
              effect="plain"
            >
              {{ dept.dept_name }}
            </ElTag>
            <span
              v-if="!node.depts.some((item) => item.relation === 'host')"
              class="text-xs text-(--el-text-color-placeholder)"
            >
              {{ t("module_perf.strategy.map.detailDeptEmpty") }}
            </span>
          </div>
          <template v-if="node.depts.some((item) => item.relation === 'contract')">
            <h3 class="mt-3">{{ t("module_perf.strategy.map.contractDepts") }}</h3>
            <div class="flex flex-wrap gap-1.5">
              <ElTag
                v-for="dept in node.depts.filter((item) => item.relation === 'contract')"
                :key="dept.dept_id"
                size="small"
                type="info"
                effect="plain"
              >
                {{ dept.dept_name }}
              </ElTag>
            </div>
          </template>
        </section>
      </template>

      <div class="mt-5 flex flex-wrap items-center gap-2">
        <ElButton :icon="Aim" @click="emit('locate')">
          {{ t("module_perf.strategy.map.focusNode") }}
        </ElButton>
        <ElButton
          v-if="node.level === 'strategy' || node.level === 'level1'"
          :icon="node.collapsed ? ArrowDown : ArrowUp"
          :disabled="!node.childrenCount"
          @click="emit('toggle')"
        >
          {{
            node.collapsed
              ? t("module_perf.strategy.map.expand")
              : t("module_perf.strategy.map.collapse")
          }}
        </ElButton>
        <template v-if="canEdit && node.level !== 'company'">
          <ElButton type="primary" :icon="Edit" @click="emit('edit')">
            {{ t("common.edit") }}
          </ElButton>
          <ElButton v-if="node.level !== 'level2'" :icon="Plus" @click="emit('create')">
            {{ t("module_perf.strategy.map.createChild") }}
          </ElButton>
          <ElButton type="danger" plain :icon="Delete" @click="emit('delete')">
            {{ t("common.delete") }}
          </ElButton>
        </template>
      </div>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyMapDetail" });

import type { PerfStrategyL2 } from "@/api/module_perf/strategy";
import type { MapNodeData, MapQuarter } from "../graph";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { Aim, ArrowDown, ArrowUp, Delete, Edit, Plus } from "@element-plus/icons-vue";

const props = defineProps<{
  modelValue: boolean;
  node: MapNodeData | null;
  chain: MapNodeData[];
  period: string;
  quarter: string;
  canEdit: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  locate: [];
  toggle: [];
  edit: [];
  create: [];
  delete: [];
  "select-node": [node: MapNodeData];
}>();

const { t } = useI18n();
const QUARTERS: MapQuarter[] = ["q1", "q2", "q3", "q4"];

const indexRef = computed(() => {
  const node = props.node;
  if (!node || node.level !== "level2" || !node.record) return null;
  return (node.record as PerfStrategyL2).index ?? null;
});

const levelLabel = computed(() =>
  props.node ? t(`module_perf.strategy.level.${props.node.level}`) : ""
);
const stateText = computed(() =>
  props.node?.state === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : props.node?.state
      ? t(`module_perf.strategy.risk.${props.node.state}`)
      : ""
);
const stateTagType = computed<"success" | "info" | "warning" | "danger">(() => {
  const state = props.node?.state;
  if (state === "normal" || state === "closed") return "success";
  if (state === "severe") return "danger";
  if (state === "warning" || state === "risk") return "warning";
  return "info";
});
const quarterLabel = computed(() =>
  props.quarter ? t(`module_perf.strategy.tracking.${props.quarter}`) : "—"
);
function quarterLabelOf(quarter: string) {
  return t(`module_perf.strategy.tracking.${quarter}`);
}
/** 当前季度目标以跟踪表覆盖值为准，与仪表盘/季度跟踪同口径；其余季度取策略主数据。 */
function quarterTarget(quarter: MapQuarter) {
  const latest = props.node?.latestTracking;
  if (latest?.quarter === quarter && latest.quarterly_target) return latest.quarterly_target;
  return props.node?.quarterTargets[quarter] ?? null;
}
</script>

<style scoped>
.map-chain {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  padding: 8px 10px;
  font-size: 12px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.map-chain__label {
  margin-right: 4px;
  color: var(--el-text-color-secondary);
}

.map-chain__arrow {
  color: var(--el-text-color-placeholder);
}

.map-chain__item {
  padding: 0;
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: transparent;
  border: none;
}

.map-chain__item:hover {
  color: var(--el-color-primary);
}

.map-chain__item.is-current {
  font-weight: 600;
  color: var(--el-color-primary);
}

.map-detail-section {
  margin-top: 16px;
}

.map-detail-section h3 {
  margin-bottom: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--el-text-color-secondary);
}

.map-detail-section > p {
  padding: 10px 12px;
  font-size: 13px;
  line-height: 1.7;
  white-space: pre-wrap;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.map-detail-card {
  padding: 8px 10px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.map-detail-card > span {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.map-detail-card > p {
  margin-top: 4px;
  font-size: 12px;
  line-height: 1.6;
  white-space: pre-wrap;
}
</style>
