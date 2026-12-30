<!--
  历史季度对比抽屉（P4.3 1215 评审修改版）：
  纵向展示该一级策略 Q1–Q4 的季度目标、达成情况、7 态进度评价、5 态风险状态评价及风险应对记录。
  数据按单个一级策略逐季度取列表接口（l1_id 过滤），只读。
-->
<template>
  <FaDrawer v-model="visible" :title="title" size="600px" append-to-body>
    <template v-if="subTitle">
      <div class="compare-sub">{{ subTitle }}</div>
      <div v-if="loading" class="compare-loading">
        <ElSkeleton :rows="6" animated />
      </div>
      <template v-else>
        <div v-for="row in rows" :key="row.quarter" class="q-compare-card">
          <div class="q-compare-head">
            <strong class="q-compare-quarter"
              >{{ row.quarter.toUpperCase() }} {{ t("module_perf.strategy.map.quarter") }}</strong
            >
            <div class="q-compare-pills">
              <span
                class="progress-label"
                :style="{
                  color: row.recorded ? progressColor(row.progress_grade) : 'var(--vi-ink-4)',
                }"
              >
                {{
                  row.recorded
                    ? `${t(`module_perf.strategy.trackingProgress.${row.progress_grade}`)} · ${row.progress_percent}%`
                    : label("recordedNo")
                }}
              </span>
              <StrategyRiskBadge
                v-if="row.recorded"
                palette="tracking"
                :state="row.risk_status"
                :label="riskLabel(row.risk_status)"
              />
              <span v-else class="risk-unreported">{{ label("recordedNo") }}</span>
            </div>
          </div>
          <div class="bar-bg">
            <div
              class="bar-fg"
              :style="{
                width: `${row.recorded ? Math.min(row.progress_percent, 100) : 0}%`,
                background: row.recorded ? progressColor(row.progress_grade) : 'transparent',
              }"
            />
          </div>
          <div class="q-compare-target">
            {{ label("compareTarget", { target: row.quarterly_target || "—" }) }}
          </div>
          <div v-if="row.recorded && row.quarterly_actual" class="q-compare-actual">
            {{ label("compareActual", { actual: row.quarterly_actual }) }}
          </div>
          <div v-else class="muted-italic">{{ label("compareNoActual") }}</div>
          <div v-if="row.risk_description && row.risk_description !== '无'" class="q-compare-note">
            {{ label("compareRiskNote", { note: row.risk_description }) }}
          </div>
          <div v-if="row.recorded && row.updated_time" class="q-compare-meta">
            {{
              label("compareMeta", {
                name: row.updated_by_name || "—",
                time: formatTime(row.updated_time),
              })
            }}
          </div>
        </div>
      </template>
    </template>
    <template #footer>
      <ElButton type="primary" @click="visible = false">{{ t("common.close") }}</ElButton>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { ref } from "vue";
import { useI18n } from "vue-i18n";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
  type PerfTrackingRiskStatus,
} from "@/api/module_perf/strategy";
import { TRACKING_PROGRESS_COLORS } from "./strategy-labels";
import StrategyRiskBadge from "./strategy-risk-badge.vue";

defineOptions({ name: "PerfStrategyTrackingCompare" });

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4"];

const { t } = useI18n();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.tracking.${key}`, params ?? {});

const visible = ref(false);
const loading = ref(false);
const title = ref("");
const subTitle = ref("");
const rows = ref<PerfStrategyTrackingItem[]>([]);

const progressColor = (grade: PerfStrategyProgressGrade) =>
  TRACKING_PROGRESS_COLORS[grade] ?? TRACKING_PROGRESS_COLORS.not_started;
const riskLabel = (risk: PerfTrackingRiskStatus) => t(`module_perf.strategy.trackingRisk.${risk}`);
const formatTime = (value: string) => value.replace("T", " ").slice(0, 16);

async function open(row: PerfStrategyTrackingItem, period: string) {
  title.value = row.strategy_l1_name || label("compareTitle");
  subTitle.value = label("compareSub", {
    year: period.replace(/年度$/, ""),
    strategy: row.strategy_name || "—",
    chief: row.owner_name || "—",
  });
  rows.value = [];
  visible.value = true;
  loading.value = true;
  try {
    const results = await Promise.all(
      QUARTERS.map((quarter) =>
        PerfStrategyAPI.listTracking({
          period,
          quarter,
          l1_id: row.strategy_l1_id,
          page_no: 1,
          page_size: 1,
        }).then((res) => res.data.data?.items?.[0] ?? null)
      )
    );
    rows.value = results.filter((item): item is PerfStrategyTrackingItem => !!item);
  } finally {
    loading.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.compare-sub {
  margin-bottom: var(--fa-card-gap);
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.compare-loading {
  padding: 8px 0;
}

.q-compare-card {
  padding: 12px 14px;
  margin-bottom: 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--fa-card-radius);
}

.q-compare-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
}

.q-compare-quarter {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-data);
  color: var(--el-text-color-primary);
}

.q-compare-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.progress-label {
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-semibold);
  font-variant-numeric: tabular-nums;
  line-height: var(--line-height-caption);
}

.risk-unreported {
  padding: 1px 10px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-placeholder);
  background: var(--el-fill-color-light);
  border-radius: 999px;
}

.bar-bg {
  height: 6px;
  margin: 6px 0 8px;
  overflow: hidden;
  background: var(--el-fill-color-darker);
  border-radius: 999px;
}

.bar-fg {
  height: 100%;
  border-radius: 999px;
}

.q-compare-target {
  margin-bottom: 4px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  overflow-wrap: anywhere;
}

.q-compare-actual {
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-regular);
  overflow-wrap: anywhere;
}

.muted-italic {
  font-size: var(--font-size-caption);
  font-style: italic;
  line-height: var(--line-height-caption);
  color: var(--el-text-color-placeholder);
}

.q-compare-note {
  padding: 6px 8px;
  margin-top: 6px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-color-warning-dark-2);
  overflow-wrap: anywhere;
  background: var(--el-color-warning-light-9);
  border-radius: var(--el-border-radius-small);
}

.q-compare-meta {
  margin-top: 6px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-placeholder);
}
</style>
