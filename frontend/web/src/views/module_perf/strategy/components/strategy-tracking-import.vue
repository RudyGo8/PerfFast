<!--
  季度进展一键导入识别（P4.3 1215 评审修改版）：
  上传 Excel / CSV 后按表头模糊映射，匹配当前年度 / 季度已有的一级策略；
  按 7 态进度评价（缺省按百分比区间自动匹配）与 5 态风险状态识别，预览「旧值 → 新值」后勾选覆盖写入。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="label('importTitle')"
    width="920px"
    append-to-body
    destroy-on-close
    :close-on-click-modal="false"
  >
    <div class="import-panel">
      <ElUpload
        drag
        class="upload-upload"
        :auto-upload="false"
        :show-file-list="false"
        accept=".xlsx,.xls,.csv"
        :on-change="onFileChange"
      >
        <div class="upload-zone">
          <div class="upload-zone__icon">📄</div>
          <div class="upload-zone__title">{{ label("importUploadTitle") }}</div>
          <div class="upload-zone__hint">{{ label("importUploadHint") }}</div>
        </div>
      </ElUpload>

      <ElAlert v-if="parseError" type="error" :closable="false" show-icon :title="parseError" />

      <template v-if="preview.length">
        <div class="import-preview__head">
          <strong>{{ label("importPreviewTitle", { count: matchedCount }) }}</strong>
          <span v-if="fileName" class="tag tag-blue">{{ fileName }}</span>
        </div>
        <FaTable
          disable-row-drag
          height="auto"
          empty-height="auto"
          :data="preview"
          row-key="key"
          max-height="380"
        >
          <ElTableColumn :label="label('importColSelect')" width="46" align="center">
            <template #default="{ row }">
              <ElCheckbox v-model="row.checked" :disabled="!row.matched" />
            </template>
          </ElTableColumn>
          <ElTableColumn
            prop="name"
            :label="label('importColStrategy')"
            min-width="170"
            show-overflow-tooltip
          >
            <template #default="{ row }">
              <span class="cell-name">{{ row.name }}</span>
              <ElTag v-if="!row.matched" size="small" type="info" effect="plain" class="ms-2">
                {{ label("importColSkipped") }}
              </ElTag>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="label('importColActual')" min-width="260">
            <template #default="{ row }">
              <div class="import-cell__before">{{ row.beforeActual || "—" }}</div>
              <div class="import-cell__after">{{ row.actual || "—" }}</div>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="label('importColProgress')" width="170">
            <template #default="{ row }">
              <span class="progress-label" :style="{ color: progressColor(row.grade) }">
                {{ t(`module_perf.strategy.trackingProgress.${row.grade}`) }}
              </span>
              <span class="progress-pct">({{ row.percent }}%)</span>
            </template>
          </ElTableColumn>
          <ElTableColumn :label="label('importColRisk')" width="130">
            <template #default="{ row }">
              <StrategyRiskBadge
                palette="tracking"
                :state="row.risk"
                :label="riskLabel(row.risk)"
              />
            </template>
          </ElTableColumn>
        </FaTable>
      </template>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!selectedCount" @click="commit">
        {{ label("importCommit") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaTable from "@/components/tables/fa-table/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { computed, ref } from "vue";
import { useI18n } from "vue-i18n";
import * as XLSX from "xlsx";
import { ElMessage, type UploadFile } from "element-plus";
import PerfStrategyAPI, {
  type PerfStrategyProgressGrade,
  type PerfStrategyTrackingItem,
  type PerfTrackingQuarter,
  type PerfTrackingRiskStatus,
} from "@/api/module_perf/strategy";
import {
  TRACKING_PROGRESS_COLORS,
  TRACKING_PROGRESS_GRADES,
  TRACKING_RISKY_STATUSES,
  TRACKING_RISK_STATUSES,
  trackingGradeFromPercent,
} from "./strategy-labels";
import StrategyRiskBadge from "./strategy-risk-badge.vue";

defineOptions({ name: "PerfStrategyTrackingImport" });

const props = defineProps<{
  rows: PerfStrategyTrackingItem[];
  period: string;
  quarter: PerfTrackingQuarter | "";
}>();

const emit = defineEmits<{ imported: [count: number] }>();

const { t } = useI18n();
const label = (key: string, params?: Record<string, string | number>) =>
  t(`module_perf.strategy.tracking.${key}`, params ?? {});

interface PreviewRow {
  key: string;
  row: PerfStrategyTrackingItem | null;
  name: string;
  beforeActual: string;
  actual: string;
  grade: PerfStrategyProgressGrade;
  percent: number;
  risk: PerfTrackingRiskStatus;
  riskDescription: string;
  matched: boolean;
  checked: boolean;
}

const visible = ref(false);
const saving = ref(false);
const parseError = ref("");
const fileName = ref("");
const preview = ref<PreviewRow[]>([]);

const progressColor = (grade: PerfStrategyProgressGrade) =>
  TRACKING_PROGRESS_COLORS[grade] ?? TRACKING_PROGRESS_COLORS.not_started;
const riskLabel = (risk: PerfTrackingRiskStatus) => t(`module_perf.strategy.trackingRisk.${risk}`);

const matchedCount = computed(() => preview.value.filter((item) => item.matched).length);
const selectedCount = computed(
  () => preview.value.filter((item) => item.matched && item.checked).length
);

const HEADER_ALIASES: Record<string, string[]> = {
  name: ["一级策略", "一级策略名称", "策略名称", "一级策略编号"],
  actual: ["本季度达成情况", "达成情况", "季度进展", "进展"],
  percent: ["完成进度", "进度百分比", "进度"],
  grade: ["进度评价", "进度等级", "进度档位"],
  risk: ["风险状态评价", "风险状态", "风险等级"],
  riskDescription: ["风险应对说明", "风险应对", "应对措施", "暂停原因说明"],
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
  if ((TRACKING_PROGRESS_GRADES as string[]).includes(raw)) return raw as PerfStrategyProgressGrade;
  return (
    TRACKING_PROGRESS_GRADES.find(
      (grade) =>
        t(`module_perf.strategy.trackingProgress.${grade}`) === value ||
        t(`module_perf.strategy.trackingProgressRange.${grade}`) === value
    ) ?? current
  );
}
function toRisk(value: string, current: PerfTrackingRiskStatus): PerfTrackingRiskStatus {
  if (!value) return current;
  const raw = value.toLowerCase();
  if ((TRACKING_RISK_STATUSES as string[]).includes(raw)) return raw as PerfTrackingRiskStatus;
  return TRACKING_RISK_STATUSES.find((risk) => riskLabel(risk) === value) ?? current;
}
function toPercent(value: string, fallback: number): number {
  if (!value) return fallback;
  const parsed = Number(value.replace("%", "").trim());
  return Number.isFinite(parsed) ? Math.min(200, Math.max(0, Math.round(parsed))) : fallback;
}

function buildPreview(rawRows: Array<Record<string, unknown>>) {
  parseError.value = "";
  const byName = new Map(props.rows.map((row) => [row.strategy_l1_name.trim(), row]));
  const byId = new Map(props.rows.map((row) => [String(row.strategy_l1_id), row]));
  preview.value = rawRows
    .map((raw, index) => {
      const name = pick(raw, "name");
      if (!name) return null;
      const row = byName.get(name) ?? byId.get(name) ?? null;
      const percentText = pick(raw, "percent");
      const percent = toPercent(percentText, row?.progress_percent ?? 0);
      const rawGrade = pick(raw, "grade");
      const grade = rawGrade
        ? toGrade(rawGrade, row?.progress_grade ?? "not_started")
        : percentText
          ? trackingGradeFromPercent(percent)
          : (row?.progress_grade ?? "not_started");
      return {
        key: `${index}-${name}`,
        row,
        name,
        beforeActual: row?.quarterly_actual ?? "",
        actual: pick(raw, "actual") || (row?.quarterly_actual ?? ""),
        grade,
        percent,
        risk: toRisk(pick(raw, "risk"), row?.risk_status ?? "normal"),
        riskDescription: pick(raw, "riskDescription") || (row?.risk_description ?? ""),
        matched: !!row,
        checked: !!row,
      } satisfies PreviewRow;
    })
    .filter((item): item is PreviewRow => !!item);
  if (!preview.value.length) parseError.value = label("importEmpty");
}

async function onFileChange(file: UploadFile) {
  if (!file.raw) return;
  fileName.value = file.name;
  parseError.value = "";
  preview.value = [];
  try {
    const workbook = XLSX.read(await file.raw.arrayBuffer(), { type: "array" });
    const sheetName = workbook.SheetNames[0];
    const sheet = sheetName ? workbook.Sheets[sheetName] : undefined;
    const rawRows = sheet
      ? (XLSX.utils.sheet_to_json(sheet) as Array<Record<string, unknown>>)
      : [];
    buildPreview(rawRows);
  } catch {
    parseError.value = label("importParseFailed");
  }
}

function open() {
  preview.value = [];
  fileName.value = "";
  parseError.value = "";
  visible.value = true;
}

async function commit() {
  const period = props.period;
  const quarter = props.quarter;
  if (!period || !quarter) return;
  const picked = preview.value.filter((item) => item.matched && item.checked && item.row);
  if (!picked.length) return;
  if (
    picked.some(
      (item) =>
        TRACKING_RISKY_STATUSES.has(item.risk) &&
        (!item.riskDescription.trim() || item.riskDescription.trim() === "无")
    )
  ) {
    ElMessage.warning(label("importRiskRequired"));
    return;
  }
  saving.value = true;
  try {
    await PerfStrategyAPI.saveTracking(
      picked.map((item) => {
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
      label("importDone", { count: picked.length, quarter: quarter.toUpperCase() })
    );
    visible.value = false;
    emit("imported", picked.length);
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
  gap: var(--fa-card-gap);
}

.upload-upload {
  width: 100%;
}

.upload-upload :deep(.el-upload),
.upload-upload :deep(.el-upload-dragger) {
  width: 100%;
}

.upload-upload :deep(.el-upload-dragger) {
  padding: 24px 20px;
  background: var(--el-fill-color-lighter);
  border: 2px dashed var(--el-border-color);
  border-radius: var(--fa-card-radius);
}

.upload-upload :deep(.el-upload-dragger:hover) {
  background: var(--el-fill-color-light);
  border-color: var(--el-color-primary);
}

.upload-zone__icon {
  margin-bottom: 6px;
  font-size: var(--font-size-h1);
  line-height: 1;
}

.upload-zone__title {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-body);
  color: var(--el-text-color-primary);
}

.upload-zone__hint {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
}

.import-preview__head {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-primary);
}

.import-preview__head strong {
  font-weight: var(--font-weight-semibold);
}

.tag {
  display: inline-flex;
  align-items: center;
  padding: 1px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-caption);
  white-space: nowrap;
  border-radius: var(--el-border-radius-small);
}

.tag-blue {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.cell-name {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.import-cell__before {
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-placeholder);
  overflow-wrap: anywhere;
  text-decoration: line-through;
}

.import-cell__after {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-medium);
  line-height: var(--line-height-data);
  color: var(--el-color-success-dark-2);
  overflow-wrap: anywhere;
}

.progress-label {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
}

.progress-pct {
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
}
</style>
