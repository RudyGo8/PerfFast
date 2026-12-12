<!--
  季度跟踪历史版本弹窗：按版本倒序列出快照，逐版展示相邻版本的字段差异。
  数据来自 GET /perf/strategy/tracking/{id}/history，版本行只读。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="title"
    width="860px"
    form-mode="detail"
    @close="visible = false"
  >
    <ElSkeleton v-if="loading" :rows="4" animated />
    <ElResult
      v-else-if="error"
      icon="warning"
      :title="t('module_perf.strategy.tracking.historyLoadFailed')"
      :image-size="60"
    >
      <template #extra>
        <ElButton type="primary" plain :icon="Refresh" @click="load">
          {{ t("common.retry") }}
        </ElButton>
      </template>
    </ElResult>
    <ElEmpty
      v-else-if="!versions.length"
      :image-size="50"
      :description="t('module_perf.strategy.tracking.historyEmpty')"
    />
    <ElTimeline v-else>
      <ElTimelineItem
        v-for="(version, index) in versions"
        :key="version.revision"
        :timestamp="version.updated_at || ''"
        :type="index === 0 ? 'primary' : 'info'"
      >
        <div class="flex flex-wrap items-center gap-2">
          <b class="text-sm">v{{ version.revision }}</b>
          <ElTag v-if="index === 0" size="small" type="primary">
            {{ t("module_perf.strategy.tracking.historyCurrent") }}
          </ElTag>
        </div>
        <div class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.strategy.tracking.historyOperator") }}：{{ operatorName(version) }}
        </div>
        <FaTable
          disable-row-drag
          height="auto"
          empty-height="auto"
          v-if="version.changes.length"
          :data="version.changes"
          row-key="field"
          class="mt-2"
        >
          <ElTableColumn :label="t('module_perf.strategy.tracking.historyField')" width="140">
            <template #default="{ row }">{{ fieldLabel(row.field) }}</template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.strategy.tracking.historyBefore')" min-width="220">
            <template #default="{ row }">
              <span class="whitespace-pre-wrap">{{ displayValue(row.field, row.before) }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.strategy.tracking.historyAfter')" min-width="220">
            <template #default="{ row }">
              <span class="whitespace-pre-wrap">{{ displayValue(row.field, row.after) }}</span>
            </template>
          </ElTableColumn>
        </FaTable>
        <div v-else class="mt-1 text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.strategy.tracking.historyInitial") }}
        </div>
      </ElTimelineItem>
    </ElTimeline>
  </FaDialog>
</template>

<script setup lang="ts">
import FaTable from "@/components/tables/fa-table/index.vue";
defineOptions({ name: "PerfStrategyTrackingHistory" });

import PerfStrategyAPI, {
  type PerfStrategyTrackingItem,
  type PerfStrategyTrackingVersion,
} from "@/api/module_perf/strategy";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { Refresh } from "@element-plus/icons-vue";

/** 差异表的字段名映射；未登记字段回退为原始字段名 */
const FIELD_LABEL_KEYS: Record<string, string> = {
  quarterly_target: "module_perf.strategy.tracking.quarterlyTarget",
  quarterly_actual: "module_perf.strategy.tracking.quarterlyActual",
  progress_grade: "module_perf.strategy.tracking.progressGrade",
  progress_percent: "module_perf.strategy.tracking.progressPercent",
  risk_status: "module_perf.strategy.tracking.riskStatus",
  risk_description: "module_perf.strategy.tracking.riskDescription",
  milestone_note: "module_perf.strategy.tracking.milestone",
  dept_id: "module_perf.strategy.tracking.dept",
  dept_name: "module_perf.strategy.tracking.deptName",
};

const { t } = useI18n();

const visible = ref(false);
const loading = ref(false);
const error = ref(false);
const title = ref("");
const trackingId = ref<number | null>(null);
const versions = ref<PerfStrategyTrackingVersion[]>([]);
let requestSeq = 0;

function open(row: PerfStrategyTrackingItem) {
  title.value = row.strategy_l1_name
    ? `${row.strategy_l1_name} · ${t("module_perf.strategy.tracking.historyTitle")}`
    : t("module_perf.strategy.tracking.historyTitle");
  if (row.id == null) return;
  trackingId.value = row.id;
  versions.value = [];
  error.value = false;
  visible.value = true;
  void load();
}

async function load() {
  const id = trackingId.value;
  if (id == null) return;
  const seq = ++requestSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfStrategyAPI.getTrackingHistory(id);
    if (seq !== requestSeq) return;
    versions.value = [...(res.data.data ?? [])].sort((a, b) => b.revision - a.revision);
  } catch {
    if (seq !== requestSeq) return;
    versions.value = [];
    error.value = true;
  } finally {
    if (seq === requestSeq) loading.value = false;
  }
}

function operatorName(version: PerfStrategyTrackingVersion): string | number {
  return version.updated_by_name || version.updated_by || "—";
}

function fieldLabel(field: string): string {
  const key = FIELD_LABEL_KEYS[field];
  return key ? t(key) : field;
}

function displayValue(field: string, value: string | number | null): string {
  if (value == null || value === "") return "—";
  if (field === "progress_grade") return t(`module_perf.strategy.status.${value}`);
  if (field === "risk_status") return t(`module_perf.strategy.risk.${value}`);
  return String(value);
}

defineExpose({ open });
</script>
