<!-- 战略仪表盘：战略 → 一级策略 → 二级策略三级分解，进度/风险全部来自接口真实数据 -->
<template>
  <div class="fa-full-height">
    <!-- 加载中 -->
    <FaDashboardSkeleton v-if="loading && !tree.length" />

    <!-- 请求失败 -->
    <ElCard v-else-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult icon="error" :title="t('module_perf.common.errorTitle')" :sub-title="error">
        <template #extra>
          <ElButton type="primary" @click="reload">{{ t("module_perf.common.retry") }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <!-- 真实空数据 -->
    <ElCard v-else-if="!loading && !tree.length" class="fa-card-xs mt-0" shadow="hover">
      <ElEmpty :image-size="120" :description="t('module_perf.strategy.dashboard.empty')" />
    </ElCard>

    <template v-else>
      <!-- 统计卡片 -->
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <ElCard v-for="item in statItems" :key="item.label" class="fa-card-xs mt-0" shadow="hover">
          <div class="flex items-center gap-4">
            <div
              class="flex h-11 w-11 items-center justify-center rounded-lg bg-(--el-fill-color-light)"
            >
              <ElIcon :size="22"><component :is="item.icon" /></ElIcon>
            </div>
            <ElStatistic :title="item.label" :value="item.value" />
          </div>
        </ElCard>
      </div>

      <!-- 筛选 -->
      <ElCard class="fa-card-xs mt-3" shadow="hover">
        <div class="flex flex-wrap items-center gap-x-6 gap-y-3">
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">{{
              t("module_perf.strategy.dashboard.level")
            }}</span>
            <ElSelect v-model="level" class="w-40 shrink-0" @change="applyFilters">
              <ElOption
                v-for="option in LEVEL_OPTIONS"
                :key="option.value"
                :value="option.value"
                :label="t(option.label)"
              />
            </ElSelect>
          </div>
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.strategy.dashboard.strategyOwner") }}
            </span>
            <ElSelect
              v-model="strategyOwner"
              class="w-40 shrink-0"
              clearable
              :placeholder="t('module_perf.strategy.dashboard.all')"
              @change="applyFilters"
            >
              <ElOption
                v-for="name in filterOptions.strategyOwners"
                :key="name"
                :value="name"
                :label="name"
              />
            </ElSelect>
          </div>
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.strategy.dashboard.level1Owner") }}
            </span>
            <ElSelect
              v-model="level1Owner"
              class="w-40 shrink-0"
              clearable
              :placeholder="t('module_perf.strategy.dashboard.all')"
              @change="applyFilters"
            >
              <ElOption
                v-for="name in filterOptions.level1Owners"
                :key="name"
                :value="name"
                :label="name"
              />
            </ElSelect>
          </div>
          <div class="flex items-center gap-2">
            <span class="whitespace-nowrap text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.strategy.dashboard.dept") }}
            </span>
            <ElSelect
              v-model="deptName"
              class="w-56 shrink-0"
              clearable
              filterable
              :disabled="level !== 'full'"
              :placeholder="
                level === 'full'
                  ? t('module_perf.strategy.dashboard.all')
                  : t('module_perf.strategy.dashboard.deptOnlyFull')
              "
              @change="applyFilters"
            >
              <ElOption
                v-for="name in filterOptions.depts"
                :key="name"
                :value="name"
                :label="name"
              />
            </ElSelect>
          </div>
          <ElButton :icon="Refresh" :loading="loading" class="ml-auto" @click="reload">
            {{ t("module_perf.strategy.dashboard.refresh") }}
          </ElButton>
        </div>
      </ElCard>

      <!-- 三级树 -->
      <ElCard v-loading="loading" class="fa-card-xs mt-3" shadow="hover">
        <ElEmpty
          v-if="!tree.length"
          :image-size="100"
          :description="t('module_perf.strategy.dashboard.emptyFiltered')"
        />
        <div v-else class="flex flex-col gap-3">
          <div
            v-for="strategy in tree"
            :key="strategy.id"
            class="rounded-lg border border-(--el-color-primary-light-7) bg-(--el-color-primary-light-9)"
          >
            <button
              type="button"
              class="flex w-full items-start gap-3 p-4 text-left"
              :disabled="!strategy.children.length"
              @click="toggleStrategy(strategy.id)"
            >
              <ElIcon
                v-if="strategy.children.length"
                class="mt-1 shrink-0 text-(--el-color-primary)"
              >
                <ArrowDown v-if="isStrategyExpanded(strategy.id)" />
                <ArrowRight v-else />
              </ElIcon>
              <div class="min-w-0 flex-1">
                <div class="mb-1 flex flex-wrap items-center gap-2">
                  <span class="text-base font-semibold">{{ strategy.name }}</span>
                  <ElTag :type="riskTagType(strategy.risk_status)" effect="light" size="small">
                    {{ t(`module_perf.strategy.risk.${strategy.risk_status}`) }}
                  </ElTag>
                  <span class="text-xs text-(--el-text-color-secondary)">
                    {{
                      t("module_perf.strategy.dashboard.l1Count", {
                        count: strategy.children.length,
                      })
                    }}
                  </span>
                </div>
                <div class="mb-2 text-sm text-(--el-text-color-secondary)">
                  {{ t("module_perf.strategy.dashboard.leader") }}：{{
                    strategy.leader_name || "—"
                  }}
                </div>
                <div class="max-w-xl">
                  <div
                    class="mb-1 flex items-center justify-between text-xs text-(--el-text-color-secondary)"
                  >
                    <span>{{ t(`module_perf.strategy.status.${strategy.progress_grade}`) }}</span>
                    <span>{{ strategy.progress_percent }}%</span>
                  </div>
                  <ElProgress
                    :percentage="Math.min(100, strategy.progress_percent)"
                    :stroke-width="8"
                    :show-text="false"
                    :color="progressColor(strategy.progress_grade)"
                  />
                </div>
              </div>
            </button>

            <div
              v-if="
                strategy.id != null &&
                expandedStrategies.has(strategy.id) &&
                strategy.children.length
              "
              class="border-t border-(--el-border-color-lighter) p-4"
            >
              <div class="grid grid-cols-1 gap-3 lg:grid-cols-2">
                <div
                  v-for="l1 in strategy.children"
                  :key="l1.id"
                  class="rounded-lg border border-(--el-border-color-lighter) bg-(--el-bg-color)"
                >
                  <button
                    type="button"
                    class="flex w-full items-start gap-2 p-3 text-left"
                    :disabled="!l1.children.length"
                    @click="toggleLevel1(l1.id)"
                  >
                    <ElIcon
                      v-if="l1.children.length"
                      class="mt-0.5 shrink-0 text-(--el-text-color-secondary)"
                    >
                      <ArrowDown v-if="isLevel1Expanded(l1.id)" />
                      <ArrowRight v-else />
                    </ElIcon>
                    <div class="min-w-0 flex-1">
                      <div class="mb-1 flex flex-wrap items-center gap-2">
                        <span class="text-sm font-medium">{{ l1.name }}</span>
                        <ElTag :type="riskTagType(l1.risk_status)" effect="light" size="small">
                          {{ t(`module_perf.strategy.risk.${l1.risk_status}`) }}
                        </ElTag>
                      </div>
                      <div
                        class="mb-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-(--el-text-color-secondary)"
                      >
                        <span
                          >{{ t("module_perf.strategy.dashboard.owner") }}：{{
                            l1.owner_name || "—"
                          }}</span
                        >
                        <span v-if="l1.latest_tracking">
                          {{ t("module_perf.strategy.dashboard.latestTracking") }}：
                          {{ quarterLabel(l1.latest_tracking.quarter) }}
                          {{ l1.latest_tracking.progress_percent }}%
                        </span>
                        <span v-else>{{ t("module_perf.strategy.dashboard.noTracking") }}</span>
                      </div>
                      <div
                        class="mb-1 flex items-center justify-between text-xs text-(--el-text-color-secondary)"
                      >
                        <span>{{ t("module_perf.strategy.dashboard.overallProgress") }}</span>
                        <span>{{ l1.progress_percent }}%</span>
                      </div>
                      <ElProgress
                        :percentage="Math.min(100, l1.progress_percent)"
                        :stroke-width="6"
                        :show-text="false"
                        :color="progressColor(l1.progress_grade)"
                      />
                    </div>
                  </button>

                  <div
                    v-if="l1.id != null && expandedLevel1.has(l1.id) && l1.children.length"
                    class="border-t border-(--el-border-color-lighter) p-3"
                  >
                    <div class="grid grid-cols-1 gap-2">
                      <div
                        v-for="l2 in l1.children"
                        :key="l2.id"
                        class="rounded-md border border-(--el-border-color-lighter) p-2.5"
                      >
                        <div class="mb-1 text-sm">{{ l2.name }}</div>
                        <div
                          class="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-(--el-text-color-secondary)"
                        >
                          <span
                            >{{ t("module_perf.strategy.dashboard.dept") }}：{{
                              l2.dept_name || "—"
                            }}</span
                          >
                          <span v-if="l2.measurement_dimension">
                            {{ t("module_perf.strategy.dashboard.dimension") }}：{{
                              l2.measurement_dimension
                            }}
                          </span>
                          <span class="text-(--el-text-color-placeholder)">
                            {{ t("module_perf.strategy.dashboard.l2Untracked") }}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </ElCard>

      <!-- 风险图例 -->
      <ElCard class="fa-card-xs mt-3" shadow="hover">
        <div class="flex flex-wrap items-center gap-3">
          <span class="text-sm text-(--el-text-color-secondary)">{{
            t("module_perf.strategy.dashboard.riskLegend")
          }}</span>
          <ElTag
            v-for="risk in RISK_STATUSES"
            :key="risk"
            :type="riskTagType(risk)"
            effect="light"
            size="small"
          >
            {{ t(`module_perf.strategy.risk.${risk}`) }}
          </ElTag>
        </div>
      </ElCard>
    </template>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfStrategyDashboard",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyNode,
  type PerfStrategyRiskStatus,
  type PerfStrategyStats,
  type PerfStrategyTreeLevel,
} from "@/api/module_perf/strategy";
import {
  ArrowDown,
  ArrowRight,
  Connection,
  Flag,
  Refresh,
  Share,
  User,
} from "@element-plus/icons-vue";
import { ElResult } from "element-plus";

const { t } = useI18n();

const LEVEL_OPTIONS: { value: PerfStrategyTreeLevel; label: string }[] = [
  { value: "strategy_only", label: "module_perf.strategy.dashboard.levelStrategyOnly" },
  { value: "strategy_level1", label: "module_perf.strategy.dashboard.levelStrategyL1" },
  { value: "full", label: "module_perf.strategy.dashboard.levelFull" },
];
const RISK_STATUSES: PerfStrategyRiskStatus[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];

const level = ref<PerfStrategyTreeLevel>("full");
const strategyOwner = ref("");
const level1Owner = ref("");
const deptName = ref("");

const tree = ref<PerfStrategyNode[]>([]);
const stats = ref<PerfStrategyStats>();
const loading = ref(false);
const error = ref<string>();

const expandedStrategies = ref(new Set<number>());
const expandedLevel1 = ref(new Set<number>());
/** 全量树只用于生成筛选项，避免筛选后下拉选项被自己裁掉 */
const allTree = ref<PerfStrategyNode[]>([]);

const filterOptions = computed(() => {
  const strategyOwners = new Set<string>();
  const level1Owners = new Set<string>();
  const depts = new Set<string>();
  allTree.value.forEach((strategy) => {
    if (strategy.leader_name) strategyOwners.add(strategy.leader_name);
    strategy.children.forEach((l1) => {
      if (l1.owner_name) level1Owners.add(l1.owner_name);
      l1.children.forEach((l2) => {
        if (l2.dept_name) depts.add(l2.dept_name);
      });
    });
  });
  return {
    strategyOwners: [...strategyOwners].sort(),
    level1Owners: [...level1Owners].sort(),
    depts: [...depts].sort(),
  };
});

const statItems = computed(() => [
  {
    label: t("module_perf.strategy.dashboard.statStrategy"),
    value: stats.value?.strategy_count ?? 0,
    icon: Flag,
  },
  {
    label: t("module_perf.strategy.dashboard.statL1"),
    value: stats.value?.level1_count ?? 0,
    icon: Share,
  },
  {
    label: t("module_perf.strategy.dashboard.statL2"),
    value: stats.value?.level2_count ?? 0,
    icon: Connection,
  },
  {
    label: t("module_perf.strategy.dashboard.statOwner"),
    value: stats.value?.owner_count ?? 0,
    icon: User,
  },
]);

function isStrategyExpanded(id?: number) {
  return id != null && expandedStrategies.value.has(id);
}

function isLevel1Expanded(id?: number) {
  return id != null && expandedLevel1.value.has(id);
}

function toggleStrategy(id?: number) {
  if (id == null) return;
  const next = new Set(expandedStrategies.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expandedStrategies.value = next;
}

function toggleLevel1(id?: number) {
  if (id == null) return;
  const next = new Set(expandedLevel1.value);
  if (next.has(id)) next.delete(id);
  else next.add(id);
  expandedLevel1.value = next;
}

function expandAll(nodes: PerfStrategyNode[]) {
  const strategies = new Set<number>();
  const level1 = new Set<number>();
  nodes.forEach((strategy) => {
    if (strategy.id != null) strategies.add(strategy.id);
    strategy.children.forEach((l1) => {
      if (l1.id != null) level1.add(l1.id);
    });
  });
  expandedStrategies.value = strategies;
  expandedLevel1.value = level1;
}

function progressColor(grade: string) {
  if (grade === "completed" || grade === "exceeded") return "#10b981";
  if (grade === "steady_progress" || grade === "final_stage") return "#2e5763";
  if (grade === "planning" || grade === "mid_execution") return "#f59e0b";
  return "#9ca3af";
}

function riskTagType(risk: PerfStrategyRiskStatus): "success" | "info" | "warning" | "danger" {
  if (risk === "normal" || risk === "closed") return "success";
  if (risk === "attention") return "info";
  if (risk === "warning") return "warning";
  return "danger";
}

function quarterLabel(quarter: string) {
  return t(`module_perf.strategy.tracking.${quarter}`);
}

async function loadTree() {
  const params = { level: level.value } as Record<string, string>;
  if (strategyOwner.value) params.strategy_owner = strategyOwner.value;
  if (level1Owner.value) params.level1_owner = level1Owner.value;
  if (deptName.value && level.value === "full") params.dept_name = deptName.value;
  const res = await PerfStrategyAPI.getTree(params);
  tree.value = res.data.data ?? [];
  expandAll(tree.value);
}

async function reload() {
  loading.value = true;
  error.value = undefined;
  try {
    const [treeRes, statsRes] = await Promise.all([
      PerfStrategyAPI.getTree({ level: "full" }),
      PerfStrategyAPI.getStats(),
    ]);
    allTree.value = treeRes.data.data ?? [];
    stats.value = statsRes.data.data;
    level.value = "full";
    strategyOwner.value = "";
    level1Owner.value = "";
    deptName.value = "";
    tree.value = allTree.value;
    expandAll(tree.value);
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    loading.value = false;
  }
}

async function applyFilters() {
  if (level.value !== "full") deptName.value = "";
  loading.value = true;
  error.value = undefined;
  try {
    await loadTree();
  } catch (err) {
    error.value = err instanceof Error ? err.message : t("module_perf.common.errorDesc");
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  void reload();
});
</script>
