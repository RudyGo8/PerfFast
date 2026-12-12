<!--
  季度进展一键导入识别（P4.3 1211 文档）：
  上传 Excel/CSV 后按表头模糊映射，只匹配当前年度/季度已存在的一级策略，
  预览「原值 → 识别新值」，勾选后走既有批量 UPSERT；不新增或篡改任何主数据。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="t('module_perf.strategy.tracking.importTitle')"
    width="920px"
    append-to-body
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div class="import-panel">
      <div class="import-panel__head">
        <FaExcelImport accept=".xlsx,.xls,.csv" @import-success="onParsed" @import-error="onError">
          {{ t("module_perf.strategy.tracking.importUpload") }}
        </FaExcelImport>
        <span class="import-panel__hint">{{ t("module_perf.strategy.tracking.importHint") }}</span>
      </div>

      <ElAlert v-if="parseError" type="error" :closable="false" show-icon :title="parseError" />

      <template v-if="preview.length">
        <div class="import-panel__summary">
          <span>{{
            t("module_perf.strategy.tracking.importMatched", { count: matchedCount })
          }}</span>
          <span>{{
            t("module_perf.strategy.tracking.importSkipped", {
              count: preview.length - matchedCount,
            })
          }}</span>
          <span>{{
            t("module_perf.strategy.tracking.importSelected", { count: selectedCount })
          }}</span>
        </div>
        <FaTable
          disable-row-drag
          height="auto"
          empty-height="auto"
          :data="preview"
          row-key="key"
          max-height="380"
          @selection-change="onSelectionChange"
        >
          <ElTableColumn type="selection" width="44" :selectable="(row) => row.matched" />
          <ElTableColumn
            prop="name"
            :label="t('module_perf.strategy.tracking.importColStrategy')"
            min-width="180"
            show-overflow-tooltip
          />
          <ElTableColumn
            :label="t('module_perf.strategy.tracking.importColActual')"
            min-width="220"
          >
            <template #default="{ row }">
              <div class="import-cell">
                <span class="import-cell__before">{{ row.before.actual || "—" }}</span>
                <span class="import-cell__arrow">→</span>
                <span class="import-cell__after">{{ row.actual || "—" }}</span>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.strategy.tracking.importColProgress')" width="150">
            <template #default="{ row }">
              <div class="import-cell">
                <span class="import-cell__before">{{ row.before.gradeLabel }}</span>
                <span class="import-cell__arrow">→</span>
                <span class="import-cell__after">{{ row.gradeLabel }}</span>
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.strategy.tracking.riskEvaluation')" width="150">
            <template #default="{ row }">
              <div class="import-cell">
                <span class="import-cell__before">{{ row.before.riskLabel }}</span>
                <span class="import-cell__arrow">→</span>
                <StrategyRiskBadge :state="row.risk" :label="row.riskLabel" />
              </div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="t('module_perf.strategy.tracking.importColStatus')" width="110">
            <template #default="{ row }">
              <ElTag size="small" :type="row.matched ? 'success' : 'info'" effect="plain">
                {{
                  row.matched
                    ? t("module_perf.strategy.tracking.importStatusMatched")
                    : t("module_perf.strategy.tracking.importStatusSkipped")
                }}
              </ElTag>
            </template>
          </ElTableColumn>
        </FaTable>
      </template>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!selectedCount" @click="commit">
        {{ t("module_perf.strategy.tracking.importCommit") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import { ElMessage } from "element-plus";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyRiskStatus,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
} from "@/api/module_perf/strategy";
import FaExcelImport from "@/components/forms/fa-excel-import/index.vue";
import StrategyRiskBadge from "./strategy-risk-badge.vue";

defineOptions({ name: "PerfStrategyTrackingImport" });

const props = defineProps<{
  rows: PerfStrategyTrackingItem[];
  period: string;
  quarter: PerfTrackingQuarter | "";
}>();

const emit = defineEmits<{ imported: [count: number] }>();

const GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];
const RISKS: PerfStrategyRiskStatus[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];

interface PreviewRow {
  key: string;
  row: PerfStrategyTrackingItem | null;
  name: string;
  actual: string;
  grade: PerfStrategyProgressGrade;
  percent: number;
  risk: PerfStrategyRiskStatus;
  riskDescription: string;
  matched: boolean;
}

const { t } = useI18n();
const visible = ref(false);
const saving = ref(false);
const parseError = ref("");
const preview = ref<PreviewRow[]>([]);
const selected = ref<PreviewRow[]>([]);

const gradeLabel = (value: PerfStrategyProgressGrade) => t(`module_perf.strategy.status.${value}`);
const riskLabel = (value: PerfStrategyRiskStatus) => t(`module_perf.strategy.risk.${value}`);
const matchedCount = computed(() => preview.value.filter((item) => item.matched).length);
const selectedCount = computed(() => selected.value.length);

const HEADER_ALIASES: Record<string, string[]> = {
  name: ["一级策略", "一级策略名称", "策略名称", "一级策略编号"],
  actual: ["本季度达成情况", "达成情况", "季度进展", "进展"],
  percent: ["完成进度", "进度百分比", "进度"],
  grade: ["进度评价", "进度等级", "进度档位"],
  risk: ["风险状态评价", "风险状态", "风险等级"],
  riskDescription: ["风险应对说明", "风险应对", "应对措施"],
};

function pick(raw: Record<string, unknown>, field: keyof typeof HEADER_ALIASES): string {
  const aliases = HEADER_ALIASES[field]!;
  for (const [key, value] of Object.entries(raw)) {
    const header = key.trim();
    if (aliases.some((alias) => header === alias || header.includes(alias))) {
      return String(value ?? "").trim();
    }
  }
  return "";
}

function toGrade(value: string, current: PerfStrategyProgressGrade): PerfStrategyProgressGrade {
  if (!value) return current;
  const raw = value.toLowerCase();
  if ((GRADES as string[]).includes(raw)) return raw as PerfStrategyProgressGrade;
  return GRADES.find((grade) => gradeLabel(grade) === value) ?? current;
}
function toRisk(value: string, current: PerfStrategyRiskStatus): PerfStrategyRiskStatus {
  if (!value) return current;
  const raw = value.toLowerCase();
  if ((RISKS as string[]).includes(raw)) return raw as PerfStrategyRiskStatus;
  return RISKS.find((risk) => riskLabel(risk) === value) ?? current;
}
function toPercent(value: string, fallback: number): number {
  const parsed = Number(value.replace("%", "").trim());
  return Number.isFinite(parsed) ? Math.min(100, Math.max(0, Math.round(parsed))) : fallback;
}

function onParsed(rawRows: Array<Record<string, unknown>>) {
  parseError.value = "";
  const byName = new Map(props.rows.map((row) => [row.strategy_l1_name.trim(), row]));
  const byId = new Map(props.rows.map((row) => [String(row.strategy_l1_id), row]));
  preview.value = rawRows
    .map((raw, index) => {
      const name = pick(raw, "name");
      if (!name) return null;
      const row = byName.get(name) ?? byId.get(name) ?? null;
      const base = row ?? null;
      return {
        key: `${index}-${name}`,
        row: base,
        name,
        actual: pick(raw, "actual") || (base?.quarterly_actual ?? ""),
        grade: toGrade(pick(raw, "grade"), base?.progress_grade ?? "not_started"),
        percent: toPercent(pick(raw, "percent"), base?.progress_percent ?? 0),
        risk: toRisk(pick(raw, "risk"), base?.risk_status ?? "normal"),
        riskDescription: pick(raw, "riskDescription") || (base?.risk_description ?? ""),
        matched: !!base,
      } satisfies PreviewRow;
    })
    .filter((item): item is PreviewRow => !!item);
  if (!preview.value.length) {
    parseError.value = t("module_perf.strategy.tracking.importEmpty");
  }
}

function onError(error: Error) {
  parseError.value = error.message || t("module_perf.strategy.tracking.importParseFailed");
}

function onSelectionChange(rows: PreviewRow[]) {
  selected.value = rows;
}

function open() {
  preview.value = [];
  selected.value = [];
  parseError.value = "";
  visible.value = true;
}

async function commit() {
  const period = props.period;
  const quarter = props.quarter;
  if (!period || !quarter) return;
  saving.value = true;
  try {
    await PerfStrategyAPI.saveTracking(
      selected.value
        .filter((item) => item.row)
        .map((item) => {
          const row = item.row!;
          return {
            expected_revision: row.revision ?? 0,
            strategy_l1_id: row.strategy_l1_id,
            period,
            quarter,
            quarterly_target: row.quarterly_target ?? undefined,
            quarterly_actual: item.actual,
            progress_grade: item.grade,
            progress_percent: item.percent,
            risk_status: item.risk,
            risk_description: item.riskDescription,
            milestone_note: row.milestone_note ?? undefined,
            dept_id: row.dept_id ?? undefined,
            dept_name: row.dept_name ?? undefined,
          };
        })
    );
    ElMessage.success(
      t("module_perf.strategy.tracking.importDone", { count: selected.value.length })
    );
    visible.value = false;
    emit("imported", selected.value.length);
  } finally {
    saving.value = false;
  }
}

defineExpose({ open });
</script>

<style scoped>
.import-panel {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.import-panel__head {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
}

.import-panel__hint {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.import-panel__summary {
  display: flex;
  flex-wrap: wrap;
  gap: 16px;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
}

.import-cell {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  font-size: var(--font-size-data);
}

.import-cell__before {
  color: var(--el-text-color-placeholder);
  overflow-wrap: anywhere;
  text-decoration: line-through;
}

.import-cell__arrow {
  color: var(--el-text-color-placeholder);
}

.import-cell__after {
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}
</style>
