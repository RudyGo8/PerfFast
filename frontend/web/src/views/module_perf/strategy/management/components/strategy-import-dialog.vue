<!--
  一键导入年度策略（P4 1211 文档）：下载标准三 Sheet 模板 → 上传解析 → 校验预览 → 确认写入三张主表。
  解析在前端完成（xlsx，见 ../import-workbook）；校验与写入都走后端：
  预览调用 /import/check，确认调用 /import（单事务）。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="label('importTitle')"
    width="960px"
    :close-on-click-modal="false"
  >
    <div class="import-panel">
      <ElAlert type="info" :title="label('importGuide')" :closable="false" />

      <div class="import-panel__head">
        <ElButton :icon="Download" :disabled="!year" @click="downloadTemplate">
          {{ label("importTemplate") }}
        </ElButton>
        <ElUpload
          :auto-upload="false"
          :show-file-list="false"
          accept=".xlsx,.xls"
          :disabled="!year || checking"
          :on-change="onFileChange"
        >
          <ElButton type="primary" plain :icon="Upload" :loading="checking" :disabled="!year">
            {{ label("importUpload") }}
          </ElButton>
        </ElUpload>
        <span class="import-panel__hint">{{ label("importUploadHint") }}</span>
      </div>

      <ElAlert v-if="parseError" type="error" :title="parseError" :closable="false" show-icon />

      <template v-if="check">
        <div class="import-panel__summary">
          <span v-for="sheet in SHEETS" :key="sheet.key">{{ sheetSummary(sheet) }}</span>
          <ElTag :type="check.valid ? 'success' : 'danger'" effect="plain">
            {{ check.valid ? label("importValid") : label("importInvalid") }}
          </ElTag>
        </div>

        <ElTabs v-model="activeSheet">
          <ElTabPane
            v-for="sheet in SHEETS"
            :key="sheet.key"
            :name="sheet.key"
            :label="sheetSummary(sheet)"
          >
            <FaTable
              disable-row-drag
              height="auto"
              empty-height="auto"
              :data="rowsOf(sheet.key)"
              max-height="360"
            >
              <ElTableColumn prop="row" :label="label('importColRow')" width="70" />
              <ElTableColumn
                prop="code"
                :label="label('importColCode')"
                width="130"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="name"
                :label="label('importColName')"
                min-width="220"
                show-overflow-tooltip
              />
              <ElTableColumn :label="label('importColStatus')" width="100">
                <template #default="{ row }">
                  <ElTag size="small" :type="actionTag(row.action)" effect="plain">
                    {{ actionLabel(row.action) }}
                  </ElTag>
                </template>
              </ElTableColumn>
              <ElTableColumn
                prop="message"
                :label="label('importColMessage')"
                min-width="240"
                show-overflow-tooltip
              />
            </FaTable>
          </ElTabPane>
        </ElTabs>
      </template>
    </div>

    <template #footer>
      <ElButton @click="visible = false">{{ t("common.cancel") }}</ElButton>
      <ElButton type="primary" :loading="saving" :disabled="!check?.valid" @click="commit">
        {{ label("importConfirm") }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import FaTable from "@/components/tables/fa-table/index.vue";
import * as XLSX from "xlsx";
import { Download, Upload } from "@element-plus/icons-vue";
import { ElMessage, type UploadFile } from "element-plus";
import PerfStrategyAPI, {
  type StrategyImportCheck,
  type StrategyImportPayload,
  type StrategyImportRowResult,
  type StrategyImportSheet,
} from "@/api/module_perf/strategy";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import {
  IMPORT_SHEETS as SHEETS,
  buildTemplate,
  parseWorkbook,
  type SheetDef,
} from "../import-workbook";

defineOptions({ name: "PerfStrategyImportDialog" });

const props = defineProps<{ modelValue: boolean; year: number | null }>();
const emit = defineEmits<{ "update:modelValue": [value: boolean]; imported: [] }>();

const ACTION_TAGS = { create: "success", update: "primary", error: "danger" } as const;

const { t } = useI18n();
const label = (key: string, params?: Record<string, unknown>) =>
  t(`module_perf.strategy.management.${key}`, params ?? {});

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit("update:modelValue", value),
});
const checking = ref(false);
const saving = ref(false);
const parseError = ref("");
const payload = ref<StrategyImportPayload>();
const check = ref<StrategyImportCheck>();
const activeSheet = ref<StrategyImportSheet>("strategy");
/** 前端解析阶段发现的行级问题（按 页签:行号 定位），与后端校验结果合并展示 */
const localErrors = new Map<string, string>();

watch(visible, (open) => {
  if (!open) return;
  parseError.value = "";
  payload.value = undefined;
  check.value = undefined;
  localErrors.clear();
  activeSheet.value = "strategy";
});

const rowsOf = (sheet: StrategyImportSheet) =>
  (check.value?.rows ?? []).filter((row) => row.sheet === sheet);

function actionTag(action: StrategyImportRowResult["action"]) {
  return ACTION_TAGS[action];
}

function actionLabel(action: StrategyImportRowResult["action"]) {
  return label(`importAction${action[0]!.toUpperCase()}${action.slice(1)}`);
}

function sheetSummary(sheet: SheetDef) {
  const rows = rowsOf(sheet.key);
  const count = (action: StrategyImportRowResult["action"]) =>
    rows.filter((row) => row.action === action).length;
  return label("importSheetSummary", {
    sheet: sheet.name,
    created: count("create"),
    updated: count("update"),
    errors: count("error"),
  });
}

function downloadTemplate() {
  XLSX.writeFile(buildTemplate(), label("importTemplateFile", { year: props.year }));
}

async function onFileChange(file: UploadFile) {
  if (!file.raw || !props.year) return;
  parseError.value = "";
  payload.value = undefined;
  check.value = undefined;
  localErrors.clear();
  checking.value = true;
  try {
    const workbook = XLSX.read(await file.raw.arrayBuffer(), { type: "array" });
    const parsed = parseWorkbook(workbook, props.year, label("importYearInvalid"), localErrors);
    if (!parsed.strategies.length && !parsed.level1.length && !parsed.level2.length) {
      parseError.value = label("importEmpty");
      return;
    }
    payload.value = parsed;
    const res = await PerfStrategyAPI.checkImport(parsed);
    const rows = res.data.data.rows.map((row) => {
      const message = localErrors.get(`${row.sheet}:${row.row}`);
      return message ? { ...row, action: "error" as const, message } : row;
    });
    check.value = { ...res.data.data, rows, valid: rows.every((row) => row.action !== "error") };
  } catch (error) {
    parseError.value = (error as Error).message || label("importParseError");
  } finally {
    checking.value = false;
  }
}

async function commit() {
  if (!payload.value) return;
  saving.value = true;
  try {
    const res = await PerfStrategyAPI.importStrategy(payload.value);
    const { created, updated } = res.data.data;
    ElMessage.success(
      label("importSuccess", {
        created: created.strategy + created.level1 + created.level2,
        updated: updated.strategy + updated.level1 + updated.level2,
      })
    );
    visible.value = false;
    emit("imported");
  } finally {
    saving.value = false;
  }
}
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
  align-items: center;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
}
</style>
