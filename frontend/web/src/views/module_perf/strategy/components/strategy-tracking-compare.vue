<!--
  历史对比抽屉（P4.3 1211 文档）：按 Q1–Q4 纵向对比季度目标、达成情况、进度、6 态风险与更新留痕。
  数据按单个一级策略逐季度取列表接口（l1_id 过滤），只读；版本留痕由父页面打开历史弹窗。
-->
<template>
  <FaDrawer v-model="visible" :title="title" size="720px" append-to-body>
    <div v-if="loading" class="compare-loading">
      <ElSkeleton :rows="6" animated />
    </div>
    <FaTable
      disable-row-drag
      height="auto"
      empty-height="auto"
      v-else
      :data="rows"
      class="compare-table"
    >
      <ElTableColumn
        prop="quarterLabel"
        :label="t('module_perf.strategy.tracking.compareQuarter')"
        width="70"
      />
      <ElTableColumn :label="t('module_perf.strategy.tracking.quarterlyTarget')" min-width="140">
        <template #default="{ row }">
          <span class="compare-cell" :title="row.quarterly_target || ''">
            {{ row.quarterly_target || "—" }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="t('module_perf.strategy.tracking.quarterlyActual')" min-width="180">
        <template #default="{ row }">
          <span class="compare-cell" :title="row.quarterly_actual || ''">
            {{ row.quarterly_actual || "—" }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="t('module_perf.strategy.tracking.progressGrade')" width="120">
        <template #default="{ row }">
          <span v-if="!row.recorded" class="compare-muted">
            {{ t("module_perf.strategy.tracking.recordedNo") }}
          </span>
          <span v-else>
            {{ t(`module_perf.strategy.status.${row.progress_grade}`) }}
            {{ row.progress_percent }}%
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn :label="t('module_perf.strategy.tracking.riskEvaluation')" width="120">
        <template #default="{ row }">
          <span v-if="!row.recorded" class="compare-muted">
            {{ t("module_perf.strategy.tracking.recordedNo") }}
          </span>
          <StrategyRiskBadge
            v-else
            :state="row.risk_status"
            :label="t(`module_perf.strategy.risk.${row.risk_status}`)"
          />
        </template>
      </ElTableColumn>
      <ElTableColumn :label="t('module_perf.strategy.tracking.historyOperator')" width="150">
        <template #default="{ row }">
          <div v-if="row.updated_time" class="compare-meta">
            <span>{{ row.updated_time }}</span>
            <span v-if="row.updated_by_name">{{ row.updated_by_name }}</span>
          </div>
          <span v-else class="compare-muted">—</span>
        </template>
      </ElTableColumn>
    </FaTable>
    <FaTable
      disable-row-drag
      height="auto"
      empty-height="auto"
      v-if="active?.risk_description"
      :data="[active]"
      class="compare-risk"
    >
      <ElTableColumn
        prop="risk_description"
        :label="t('module_perf.strategy.tracking.riskDescription')"
        min-width="200"
        show-overflow-tooltip
      />
    </FaTable>

    <template #footer>
      <ElButton @click="emit('history', active!)" :disabled="!active?.recorded">
        {{ t("module_perf.strategy.tracking.historyTitle") }}
      </ElButton>
      <ElButton type="primary" @click="visible = false">
        {{ t("common.close") }}
      </ElButton>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import PerfStrategyAPI, {
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import StrategyRiskBadge from "./strategy-risk-badge.vue";

defineOptions({ name: "PerfStrategyTrackingCompare" });

const emit = defineEmits<{ history: [row: PerfStrategyTrackingItem] }>();

const QUARTERS: PerfTrackingQuarter[] = ["q1", "q2", "q3", "q4"];

type CompareRow = PerfStrategyTrackingItem & { quarterLabel: string };

const { t } = useI18n();
const visible = ref(false);
const loading = ref(false);
const rows = ref<CompareRow[]>([]);
const activeQuarter = ref<PerfTrackingQuarter | "">("");
const title = ref("");
const active = computed(
  () => rows.value.find((row) => row.quarter === activeQuarter.value) ?? null
);

async function open(row: PerfStrategyTrackingItem, period: string) {
  title.value = `${row.strategy_l1_name} · ${t("module_perf.strategy.tracking.historyCompare")}`;
  activeQuarter.value = row.quarter;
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
    rows.value = results
      .filter((item): item is PerfStrategyTrackingItem => !!item)
      .map((item) => ({ ...item, quarterLabel: item.quarter.toUpperCase() }));
  } finally {
    loading.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.compare-loading {
  padding: 8px 0;
}

.compare-cell {
  display: block;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.compare-muted {
  font-size: var(--font-size-data);
  color: var(--el-text-color-placeholder);
}

.compare-meta {
  display: flex;
  flex-direction: column;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.compare-risk {
  margin-top: 12px;
}
</style>
