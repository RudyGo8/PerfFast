<!--
  战略地图节点详情：先给结论（层级 / 状态 / 归属 / 战略概述），再按「目标计划、指标关联、承接关系」分栏。
  同一业务含义只展示一次：最新跟踪合并进度与风险，周期目标合并主数据与当季跟踪覆盖值，并标注来源。
  二级策略没有跟踪字段，只展示目标、指标与承接部门，不伪造进度。
-->
<template>
  <FaDrawer
    :model-value="modelValue"
    :title="t('module_perf.strategy.map.detailTitle')"
    :size="size"
    :resizable="false"
    drawer-class="strategy-detail-drawer"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <div v-if="node" class="detail-root">
      <header class="detail-head">
        <div class="detail-head__meta">
          <ElTag size="small" type="primary" effect="plain">{{ levelLabel }}</ElTag>
          <StrategyRiskBadge v-if="!annual && node.state" :state="node.state" :label="stateText" />
          <span class="detail-head__caliber">{{ period || "—" }} · {{ quarterLabel }}</span>
        </div>
        <h2 class="detail-head__title">{{ node.name }}</h2>

        <nav
          v-if="ancestorChain.length"
          class="detail-crumbs"
          :class="{ 'is-expanded': chainExpanded }"
          :aria-label="t('module_perf.strategy.map.chain')"
        >
          <template v-for="(item, index) in ancestorChain" :key="item.id">
            <span v-if="index" class="detail-crumbs__sep">/</span>
            <button
              type="button"
              class="detail-crumbs__item"
              :title="item.name"
              @click="emit('select-node', item)"
            >
              {{ item.name }}
            </button>
          </template>
          <button
            v-if="chainOverflow"
            type="button"
            class="detail-crumbs__toggle"
            @click="chainExpanded = !chainExpanded"
          >
            {{
              chainExpanded
                ? t("module_perf.strategy.map.collapse")
                : t("module_perf.strategy.map.expand")
            }}
            <ElIcon :size="12">
              <ArrowUp v-if="chainExpanded" />
              <ArrowDown v-else />
            </ElIcon>
          </button>
        </nav>
      </header>

      <section v-if="summaryRows.length || overview" class="detail-summary">
        <div v-for="row in summaryRows" :key="row.label" class="detail-summary__row">
          <span class="detail-summary__label">{{ row.label }}</span>
          <span class="detail-summary__value">{{ row.value }}</span>
        </div>
        <div v-if="overview" class="detail-summary__row detail-summary__row--overview">
          <span class="detail-summary__label">{{ overviewLabel }}</span>
          <p class="detail-overview" :class="{ 'is-expanded': overviewExpanded }">
            {{ overview }}
          </p>
          <button
            v-if="overviewLong"
            type="button"
            class="detail-overview__toggle"
            @click="overviewExpanded = !overviewExpanded"
          >
            {{
              overviewExpanded
                ? t("module_perf.strategy.map.overviewCollapse")
                : t("module_perf.strategy.map.overviewExpand")
            }}
            <ElIcon :size="12">
              <ArrowUp v-if="overviewExpanded" />
              <ArrowDown v-else />
            </ElIcon>
          </button>
        </div>
        <div v-if="showProgressBar" class="detail-progress">
          <ElProgress
            :percentage="progressPercent"
            :stroke-width="8"
            :show-text="false"
            :aria-label="progressText"
          />
        </div>
        <p v-if="node.state === 'not_reported' && !annual" class="detail-note">
          {{ t("module_perf.strategy.map.notReportedHint") }}
        </p>
      </section>

      <ElTabs v-model="activeTab" class="detail-tabs">
        <ElTabPane :label="t('module_perf.strategy.map.tabPlan')" name="plan">
          <div class="detail-pane">
            <template v-if="hasPlan">
              <section v-if="node.measurementDimension" class="detail-field">
                <h3>{{ t("module_perf.strategy.map.dimension") }}</h3>
                <p class="detail-text">{{ node.measurementDimension }}</p>
              </section>

              <section v-if="node.annualTarget" class="detail-field">
                <h3>{{ t("module_perf.strategy.map.annualTarget") }}</h3>
                <p class="detail-text detail-text--boxed">{{ node.annualTarget }}</p>
              </section>

              <section class="detail-field">
                <h3>{{ t("module_perf.strategy.map.quarterTargets") }}</h3>
                <ol class="quarter-timeline" :class="{ 'is-grid': node.level === 'level2' }">
                  <li
                    v-for="quarter in QUARTERS"
                    :key="quarter"
                    class="quarter-item"
                    :class="{ 'is-current': quarter === currentQuarter }"
                  >
                    <span class="quarter-item__marker">{{
                      t(`module_perf.strategy.tracking.${quarter}`)
                    }}</span>
                    <div class="quarter-item__body">
                      <div class="quarter-item__head">
                        <span class="quarter-item__label">
                          {{ t("module_perf.strategy.map.target") }}
                        </span>
                        <ElTag
                          v-if="quarter === currentQuarter"
                          size="small"
                          type="primary"
                          effect="plain"
                        >
                          {{ t("module_perf.strategy.map.currentQuarter") }}
                        </ElTag>
                      </div>
                      <p class="detail-text" :class="{ 'is-empty': !quarterTarget(quarter) }">
                        {{ quarterTarget(quarter) || "—" }}
                      </p>
                      <div v-if="quarterProgress(quarter)" class="quarter-item__sub">
                        <span>{{ t("module_perf.strategy.map.progressNote") }}</span>
                        <p class="detail-text">{{ quarterProgress(quarter) }}</p>
                      </div>
                      <div v-if="quarterActual(quarter)" class="quarter-item__sub">
                        <span>{{ t("module_perf.strategy.map.actual") }}</span>
                        <p class="detail-text">{{ quarterActual(quarter) }}</p>
                      </div>
                      <span v-if="quarterTargetSource(quarter)" class="quarter-item__source">
                        {{ t("module_perf.strategy.map.sourceTracking") }}
                      </span>
                    </div>
                  </li>
                </ol>

                <div v-if="yearTracking" class="detail-field detail-field--year">
                  <h3>{{ t("module_perf.strategy.map.yearTrackingTarget") }}</h3>
                  <p class="detail-text detail-text--boxed">
                    {{ yearTracking.quarterly_target || "—" }}
                  </p>
                  <div v-if="yearTracking.quarterly_actual" class="quarter-item__sub">
                    <span>{{ t("module_perf.strategy.map.actual") }}</span>
                    <p class="detail-text">{{ yearTracking.quarterly_actual }}</p>
                  </div>
                </div>
              </section>
            </template>
            <ElEmpty v-else :image-size="72" :description="planEmptyText" />
          </div>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.strategy.map.tabIndex')" name="index">
          <div class="detail-pane">
            <div v-if="indexRef" class="detail-index">
              <div class="detail-index__head">
                <span class="detail-index__name">{{ indexRef.name }}</span>
                <ElTag v-if="!indexRef.usable" size="small" type="danger" effect="plain">
                  {{ t("module_perf.strategy.tracking.associationUnusable") }}
                </ElTag>
              </div>
              <dl class="detail-index__meta">
                <template v-if="indexRef.code">
                  <dt>{{ t("module_perf.strategy.map.indexCode") }}</dt>
                  <dd>{{ indexRef.code }}</dd>
                </template>
                <dt>{{ t("module_perf.strategy.map.indexVersion") }}</dt>
                <dd>v{{ indexRef.version }}</dd>
                <dt>{{ t("module_perf.strategy.map.indexUuid") }}</dt>
                <dd class="detail-index__uuid">{{ indexRef.uuid }}</dd>
              </dl>
            </div>
            <ElEmpty
              v-else
              :image-size="72"
              :description="
                indexId
                  ? t('module_perf.strategy.map.indexIdUnavailable', { id: indexId })
                  : indexEmptyText
              "
            >
              <template #image>
                <ElIcon :size="44" class="detail-empty-icon"><Link /></ElIcon>
              </template>
            </ElEmpty>
          </div>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.strategy.map.tabRelation')" name="relation">
          <div class="detail-pane">
            <section class="detail-field">
              <h3>{{ t("module_perf.strategy.map.chain") }}</h3>
              <ol class="relation-timeline">
                <li
                  v-for="(item, index) in fullChain"
                  :key="item.id"
                  class="relation-timeline__item"
                  :class="{ 'is-current': item.id === node.id }"
                >
                  <span class="relation-timeline__index">{{ index + 1 }}</span>
                  <div class="relation-timeline__body">
                    <span class="relation-timeline__level">{{ levelLabelOf(item) }}</span>
                    <button
                      v-if="item.id !== node.id"
                      type="button"
                      class="relation-timeline__name"
                      @click="emit('select-node', item)"
                    >
                      {{ item.name }}
                    </button>
                    <span v-else class="relation-timeline__name">
                      {{ t("module_perf.strategy.map.currentNode") }}{{ levelLabelOf(item) }}
                    </span>
                  </div>
                </li>
              </ol>
            </section>

            <section v-if="node.level === 'level1' || node.level === 'level2'" class="detail-field">
              <h3>{{ t("module_perf.strategy.map.hostDepts") }}</h3>
              <div v-if="hostDepts.length" class="detail-tags">
                <ElTag
                  v-for="dept in hostDepts"
                  :key="dept.dept_id"
                  size="small"
                  effect="plain"
                  class="detail-tag"
                >
                  {{ dept.dept_name }}
                </ElTag>
              </div>
              <div v-else-if="fallbackHostDept" class="detail-tags">
                <ElTag size="small" effect="plain" class="detail-tag">
                  {{ fallbackHostDept }}
                </ElTag>
              </div>
              <p v-else-if="node.level === 'level2'" class="detail-text is-empty">
                {{ t("module_perf.strategy.map.detailDeptEmpty") }}
              </p>
              <p v-else class="detail-text is-empty">
                {{ t("module_perf.strategy.map.departmentNotMaintained") }}
              </p>
              <p v-if="fallbackHostDept" class="detail-note">
                {{ t("module_perf.strategy.map.primaryDeptSnapshot") }}
              </p>
              <p v-else-if="primaryDeptSnapshot" class="detail-note">
                {{ t("module_perf.strategy.map.primaryDeptSnapshot") }}：{{ primaryDeptSnapshot }}
              </p>
            </section>

            <section v-if="contractDepts.length" class="detail-field">
              <h3>{{ t("module_perf.strategy.map.contractDepts") }}</h3>
              <div class="detail-tags">
                <ElTag
                  v-for="dept in contractDepts"
                  :key="dept.dept_id"
                  size="small"
                  type="info"
                  effect="plain"
                  class="detail-tag"
                >
                  {{ dept.dept_name }}
                </ElTag>
              </div>
            </section>

            <!-- 公司层的下级数量已在摘要行展示，这里只保留战略/一级策略的下级数量。 -->
            <section
              v-if="node.level !== 'level2' && node.level !== 'company'"
              class="detail-field"
            >
              <h3>{{ t("module_perf.strategy.map.childrenCount") }}</h3>
              <p class="detail-text">{{ node.childrenCount }}</p>
            </section>
          </div>
        </ElTabPane>
      </ElTabs>
    </div>

    <template #footer>
      <div v-if="node" class="detail-actions">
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
      </div>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfStrategyMapDetail" });

import type { PerfStrategyL2 } from "@/api/module_perf/strategy";
import type { MapNodeData, MapQuarter } from "../graph";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import StrategyRiskBadge from "../../components/strategy-risk-badge.vue";
import { Aim, ArrowDown, ArrowUp, Link } from "@element-plus/icons-vue";

const props = defineProps<{
  modelValue: boolean;
  node: MapNodeData | null;
  chain: MapNodeData[];
  period: string;
  quarter: string;
  /** 全年模式：纯战略展示，不显示进度与 6 态风险 */
  annual?: boolean;
  size: string | number;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  locate: [];
  toggle: [];
  "select-node": [node: MapNodeData];
}>();

const { t } = useI18n();
const QUARTERS: MapQuarter[] = ["q1", "q2", "q3", "q4"];
const activeTab = ref("plan");
const chainExpanded = ref(false);
const overviewExpanded = ref(false);

watch(
  () => props.node?.id,
  () => {
    chainExpanded.value = false;
    overviewExpanded.value = false;
  }
);
watch(
  () => props.modelValue,
  (open) => {
    if (!open) return;
    activeTab.value = "plan";
    chainExpanded.value = false;
    overviewExpanded.value = false;
  }
);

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
const quarterLabel = computed(() =>
  props.quarter ? t(`module_perf.strategy.tracking.${props.quarter}`) : "—"
);
const currentQuarter = computed(() =>
  ["q1", "q2", "q3", "q4"].includes(props.quarter) ? props.quarter : ""
);
const level2Record = computed<PerfStrategyL2 | null>(() =>
  props.node?.level === "level2" ? (props.node.record as PerfStrategyL2) : null
);

/** 面包屑只放祖先，当前节点已经在标题里，避免重复战略标题。 */
const ancestorChain = computed(() =>
  props.chain.filter((item) => item.id !== props.node?.id && item.level !== "company")
);
const chainOverflow = computed(
  () =>
    ancestorChain.value.some((item) => item.name.length > 20) ||
    ancestorChain.value.reduce((total, item) => total + item.name.length, 0) > 32
);

/** 战略概述统一取所属战略主题，二级/一级策略复用同一份真实数据。 */
const overviewSource = computed(() => {
  if (!props.node) return null;
  if (props.node.level === "strategy") return props.node;
  return props.chain.find((item) => item.level === "strategy") ?? null;
});
const overview = computed(() => overviewSource.value?.overview || null);
const overviewLabel = computed(() =>
  props.node?.level === "strategy"
    ? t("module_perf.strategy.map.strategyOverview")
    : t("module_perf.strategy.map.parentOverview")
);
const overviewLong = computed(() => (overview.value?.length ?? 0) > 120);

const leaderName = computed(() => {
  const record = props.node?.record;
  if (!record || !("leader_name" in record)) return "";
  return record.leader_name || "";
});

const hostDepts = computed(
  () => props.node?.depts.filter((dept) => dept.relation === "host") ?? []
);
const contractDepts = computed(
  () => props.node?.depts.filter((dept) => dept.relation === "contract") ?? []
);

const summaryRows = computed<{ label: string; value: string }[]>(() => {
  const node = props.node;
  if (!node) return [];
  const rows: { label: string; value: string }[] = [];
  if (node.level === "company") {
    rows.push({
      label: t("module_perf.strategy.map.strategyCountLabel"),
      value: String(node.childrenCount),
    });
  }
  if (node.level === "strategy") {
    if (node.ownerName)
      rows.push({ label: t("module_perf.strategy.map.leader"), value: node.ownerName });
    if (!props.annual) {
      rows.push({ label: t("module_perf.strategy.map.progress"), value: progressText.value });
      if (node.state) {
        rows.push({ label: t("module_perf.strategy.map.riskStatus"), value: stateText.value });
      }
    }
    rows.push({
      label: t("module_perf.strategy.map.childrenCount"),
      value: String(node.childrenCount),
    });
  }
  if (node.level === "level1") {
    if (node.ownerName)
      rows.push({ label: t("module_perf.strategy.map.owner"), value: node.ownerName });
    if (leaderName.value && leaderName.value !== node.ownerName) {
      rows.push({ label: t("module_perf.strategy.map.supervisor"), value: leaderName.value });
    }
    if (!props.annual) {
      rows.push({ label: t("module_perf.strategy.map.progress"), value: progressText.value });
      if (node.state) {
        rows.push({ label: t("module_perf.strategy.map.riskStatus"), value: stateText.value });
      }
    }
    rows.push({
      label: t("module_perf.strategy.map.childrenCount"),
      value: String(node.childrenCount),
    });
  }
  if (node.level === "level2") {
    const hostText = hostDepts.value.map((dept) => dept.dept_name).join("、");
    const value = hostText || node.deptName;
    if (value) rows.push({ label: t("module_perf.strategy.map.hostDepts"), value });
    const code = level2Record.value?.index?.code;
    if (code) rows.push({ label: t("module_perf.strategy.map.indexCode"), value: code });
  }
  return rows;
});

/** 主题/一级策略的进度评价：未填报不伪造 0%，7 态进度与百分比一起展示。 */
const progressText = computed(() => {
  const node = props.node;
  if (!node || node.level === "level2" || node.level === "company") return "—";
  if (!node.reported || !node.progressGrade) {
    return t("module_perf.strategy.dashboard.not_reported");
  }
  return `${t(`module_perf.strategy.status.${node.progressGrade}`)} · ${node.progressPercent ?? 0}%`;
});
const progressPercent = computed(() => {
  const node = props.node;
  if (!node || node.level === "level2" || !node.reported) return 0;
  return Math.min(100, Math.max(0, node.progressPercent ?? 0));
});
const showProgressBar = computed(() => {
  const node = props.node;
  return (
    !props.annual && !!node && node.level !== "level2" && node.level !== "company" && node.reported
  );
});

/** 快照字段和承接部门表不是同一来源：没有承接表记录时用快照兜底，有冲突时单独标注。 */
const snapshotDept = computed(() => {
  if (props.node?.level !== "level2" || !level2Record.value) return "";
  return level2Record.value.dept_name?.trim() || "";
});
const fallbackHostDept = computed(() => (hostDepts.value.length ? "" : snapshotDept.value));
const primaryDeptSnapshot = computed(() => {
  const snapshot = snapshotDept.value;
  if (!snapshot || !hostDepts.value.length) return "";
  return hostDepts.value.some((dept) => dept.dept_name === snapshot) ? "" : snapshot;
});

const hasPlan = computed(() => {
  const node = props.node;
  if (!node || node.level === "company" || node.level === "strategy") return false;
  return !!(
    node.measurementDimension ||
    node.annualTarget ||
    Object.values(node.quarterTargets).some(Boolean) ||
    Object.values(node.progressDescs).some(Boolean) ||
    node.latestTracking?.quarterly_actual
  );
});
const planEmptyText = computed(() => {
  const level = props.node?.level;
  if (level === "strategy") return t("module_perf.strategy.map.planEmptyStrategy");
  if (level === "company") return t("module_perf.strategy.map.planEmptyCompany");
  return t("module_perf.strategy.map.planEmptyNode");
});

/** 当季目标以跟踪表覆盖值为准，并标注来源，其余季度取策略主数据。 */
function quarterTarget(quarter: MapQuarter) {
  const latest = props.node?.latestTracking;
  if (latest?.quarter === quarter && latest.quarterly_target) return latest.quarterly_target;
  return props.node?.quarterTargets[quarter] ?? null;
}
function quarterTargetSource(quarter: MapQuarter) {
  const latest = props.node?.latestTracking;
  return latest?.quarter === quarter && latest.quarterly_target ? "tracking" : null;
}
function quarterProgress(quarter: MapQuarter) {
  return props.node?.progressDescs[quarter] ?? null;
}
function quarterActual(quarter: MapQuarter) {
  const latest = props.node?.latestTracking;
  return latest?.quarter === quarter ? (latest.quarterly_actual ?? null) : null;
}
const yearTracking = computed(() => {
  const latest = props.node?.latestTracking;
  return latest?.quarter === "year" ? latest : null;
});

const indexRef = computed(() => level2Record.value?.index ?? null);
const indexId = computed(() => level2Record.value?.index_id ?? null);
const indexEmptyText = computed(() =>
  props.node?.level === "level2"
    ? t("module_perf.strategy.map.indexEmpty")
    : t("module_perf.strategy.map.indexEmptyOther")
);

const fullChain = computed(() => props.chain);

function levelLabelOf(item: MapNodeData) {
  return t(`module_perf.strategy.level.${item.level}`);
}
</script>

<style scoped>
/* 抽屉内容只用六级字号：H2 标题 / H3 分区 / Body 正文 / Data 标签 / Caption 辅助。 */
.detail-root {
  display: flex;
  flex-direction: column;
  gap: 20px;
  min-width: 0;
  overflow-x: clip;
}

.detail-head {
  display: flex;
  flex-direction: column;
  gap: 10px;
  min-width: 0;
}

.detail-head__meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.detail-head__caliber {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.detail-head__title {
  margin: 0;
  font-size: var(--font-size-h2);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.detail-crumbs {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: center;
  min-width: 0;
  font-size: var(--font-size-caption);
}

.detail-crumbs__sep {
  color: var(--el-text-color-placeholder);
}

.detail-crumbs__item {
  max-width: 200px;
  padding: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-primary);
  white-space: nowrap;
  cursor: pointer;
  background: transparent;
  border: none;
}

.detail-crumbs.is-expanded .detail-crumbs__item {
  max-width: none;
  overflow-wrap: anywhere;
  white-space: normal;
}

.detail-crumbs__item:hover {
  color: var(--el-color-primary);
}

.detail-crumbs__toggle {
  display: inline-flex;
  gap: 2px;
  align-items: center;
  padding: 0;
  font-size: var(--font-size-caption);
  color: var(--el-color-primary);
  cursor: pointer;
  background: transparent;
  border: none;
}

.detail-summary {
  padding: 4px 16px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.detail-summary__row {
  display: flex;
  gap: 20px;
  align-items: flex-start;
  justify-content: space-between;
  min-width: 0;
  padding: 12px 0;
}

.detail-summary__row + .detail-summary__row {
  border-top: 1px solid var(--el-border-color-lighter);
}

.detail-progress {
  padding: 0 0 12px;
}

/* 二级策略的 Q1–Q4 目标按 2×2 网格展示，不再用纵向时间线。 */
.quarter-timeline.is-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
  padding: 0;
}

.quarter-timeline.is-grid .quarter-item {
  display: block;
  padding: 10px;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.quarter-timeline.is-grid .quarter-item__marker {
  display: block;
  margin-bottom: 4px;
}

.detail-summary__row--overview {
  flex-wrap: wrap;
}

.detail-summary__label {
  flex-shrink: 0;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
}

.detail-summary__value {
  min-width: 0;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-medium);
  color: var(--el-text-color-primary);
  text-align: right;
  overflow-wrap: anywhere;
}

.detail-overview {
  display: -webkit-box;
  flex: 1 0 100%;
  margin: 0;
  overflow: hidden;
  -webkit-line-clamp: 3;
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
  -webkit-box-orient: vertical;
}

.detail-overview.is-expanded {
  display: block;
  overflow: visible;
}

.detail-overview__toggle {
  display: inline-flex;
  gap: 2px;
  align-items: center;
  padding: 0;
  font-size: var(--font-size-caption);
  color: var(--el-color-primary);
  cursor: pointer;
  background: transparent;
  border: none;
}

.detail-note {
  margin: 10px 0 0;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.detail-tabs {
  min-width: 0;
}

.detail-tabs :deep(.el-tabs__header) {
  margin-bottom: 14px;
}

.detail-tabs :deep(.el-tabs__item) {
  font-size: var(--font-size-body);
}

.detail-pane {
  display: flex;
  flex-direction: column;
  gap: 22px;
  min-width: 0;
}

.detail-field {
  min-width: 0;
}

.detail-field > h3 {
  margin: 0 0 10px;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.detail-field--year {
  margin-top: 20px;
}

.detail-text {
  margin: 0;
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.detail-text--boxed {
  padding: 10px 12px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.detail-text.is-empty {
  color: var(--el-text-color-placeholder);
}

.quarter-timeline {
  display: flex;
  flex-direction: column;
  padding: 0;
  margin: 0;
  list-style: none;
}

.quarter-item {
  position: relative;
  display: flex;
  gap: 14px;
  min-width: 0;
  padding-bottom: 18px;
}

.quarter-item::before {
  position: absolute;
  top: 28px;
  bottom: 0;
  left: 17px;
  width: 1px;
  content: "";
  background: var(--el-border-color-lighter);
}

.quarter-item:last-child {
  padding-bottom: 0;
}

.quarter-item:last-child::before {
  display: none;
}

.quarter-item__marker {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 36px;
  height: 24px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-regular);
  background: var(--el-fill-color);
  border-radius: 6px;
}

.quarter-item.is-current .quarter-item__marker {
  color: var(--vi-white);
  background: var(--el-color-primary);
}

/* 只有当前季度保留一张轻量卡片，其余季度直接排在时间线上，减少重复边框。 */
.quarter-item__body {
  flex: 1;
  min-width: 0;
  padding: 1px 0 0;
}

.quarter-item.is-current .quarter-item__body {
  padding: 12px 14px;
  background: color-mix(in srgb, var(--el-color-primary) 4%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-primary) 26%, var(--el-border-color-lighter));
  border-radius: 8px;
}

.quarter-item__head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-bottom: 4px;
}

.quarter-item__label {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.quarter-item__sub {
  margin-top: 8px;
}

.quarter-item__sub > span {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.quarter-item__sub > p {
  margin-top: 2px;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
}

.quarter-item__source {
  display: inline-block;
  margin-top: 6px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.detail-index {
  min-width: 0;
  padding: 14px 16px;
  background: var(--el-fill-color-light);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.detail-index__head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.detail-index__name {
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.detail-index__meta {
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr);
  gap: 8px 12px;
  margin: 12px 0 0;
  font-size: var(--font-size-data);
}

.detail-index__meta dt {
  color: var(--el-text-color-regular);
}

.detail-index__meta dd {
  margin: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.detail-index__uuid {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: var(--font-size-caption);
}

.relation-timeline {
  display: flex;
  flex-direction: column;
  padding: 0;
  margin: 0;
  list-style: none;
}

.relation-timeline__item {
  position: relative;
  display: flex;
  gap: 12px;
  min-width: 0;
  padding-bottom: 16px;
}

.relation-timeline__item::before {
  position: absolute;
  top: 26px;
  bottom: 0;
  left: 11px;
  width: 1px;
  content: "";
  background: var(--el-border-color-lighter);
}

.relation-timeline__item:last-child {
  padding-bottom: 0;
}

.relation-timeline__item:last-child::before {
  display: none;
}

.relation-timeline__index {
  display: inline-flex;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  width: 24px;
  height: 24px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-regular);
  border: 1px solid var(--el-border-color);
  border-radius: 50%;
}

.relation-timeline__item.is-current .relation-timeline__index {
  color: var(--vi-white);
  background: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.relation-timeline__body {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding-top: 2px;
}

.relation-timeline__level {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.relation-timeline__name {
  padding: 0;
  font-size: var(--font-size-body);
  color: var(--el-text-color-primary);
  text-align: left;
  overflow-wrap: anywhere;
  cursor: pointer;
  background: transparent;
  border: none;
}

button.relation-timeline__name:hover {
  color: var(--el-color-primary);
}

.relation-timeline__item.is-current .relation-timeline__name {
  font-weight: var(--font-weight-semibold);
}

.detail-tags {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  min-width: 0;
}

.detail-tags :deep(.el-tag) {
  max-width: 100%;
  height: auto;
  padding: 2px 8px;
  line-height: var(--line-height-caption);
  overflow-wrap: anywhere;
  white-space: normal;
}

.detail-empty-icon {
  color: var(--el-text-color-placeholder);
}

.detail-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

:global(.strategy-detail-drawer .core-overlay-drawer__title) {
  font-weight: var(--font-weight-semibold);
}

:global(.strategy-detail-drawer .el-drawer__body) {
  overflow-x: hidden;
}

@media (width <= 600px) {
  .detail-summary__row {
    flex-direction: column;
    gap: 4px;
  }

  .detail-summary__value {
    text-align: left;
  }

  .detail-index__meta {
    grid-template-columns: 1fr;
  }
}
</style>
