<!--
  指标批量诊断：按筛选范围或勾选行批量计算健康度。
  规则计算，无模型调用；小批量同步返回，大批量由后端进入持久任务队列并可取消/重试。
-->
<template>
  <FaDialog
    v-model="visible"
    :title="t('module_perf.index.ai.batchTitle')"
    width="960px"
    @close="reset"
  >
    <ElAlert
      :title="t('module_perf.index.ai.batchHint')"
      type="info"
      :closable="false"
      show-icon
      class="mb-3"
    />

    <FaSearchBar
      bare
      :items="[
        { key: 'index_type', label: t('module_perf.index.ai.batchFilterType') },
        { key: 'category', label: t('module_perf.index.ai.batchFilterCategory') },
        { key: 'dept_id', label: t('module_perf.index.ai.batchFilterDept') },
        { key: 'status', label: t('module_perf.index.ai.batchFilterStatus') },
        { key: 'limit', label: t('module_perf.index.ai.batchLimit') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #index_type>
        <ElSelect
          v-model="filters.index_type"
          :placeholder="t('module_perf.index.ai.batchFilterType')"
          clearable
        >
          <ElOption
            v-for="option in typeOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
      </template>
      <template #category>
        <ElSelect
          v-model="filters.category"
          :placeholder="t('module_perf.index.ai.batchFilterCategory')"
          clearable
          filterable
        >
          <ElOption
            v-for="option in categoryOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
      </template>
      <template #dept_id>
        <ElSelect
          v-model="filters.dept_id"
          :placeholder="t('module_perf.index.ai.batchFilterDept')"
          clearable
          filterable
        >
          <ElOption
            v-for="option in deptOptions"
            :key="option.value"
            :label="option.label"
            :value="option.value"
          />
        </ElSelect>
      </template>
      <template #status>
        <ElSelect
          v-model="filters.status"
          :placeholder="t('module_perf.index.ai.batchFilterStatus')"
          clearable
        >
          <ElOption :label="t('module_perf.index.library.effective')" :value="0" />
          <ElOption :label="t('module_perf.index.library.deprecated')" :value="1" />
        </ElSelect>
      </template>
      <template #limit>
        <ElInputNumber v-model="filters.limit" :min="1" :max="200" />
      </template>
      <template #actions>
        <ElButton :loading="loading" @click="loadCandidates">
          {{ t("module_perf.index.ai.batchRefresh") }}
        </ElButton>
      </template>
    </FaSearchBar>
    <div class="batch-candidates">
      <FaTable
        :data="candidates"
        :columns="candidateColumns"
        size="small"
        border
        height="260"
        row-key="id"
        disable-row-drag
        @selection-change="onSelectionChange"
      >
        <template #status="{ row }">
          <ElTag size="small" :type="row.status === 0 ? 'success' : 'danger'">
            {{
              row.status === 0
                ? t("module_perf.index.library.effective")
                : t("module_perf.index.library.deprecated")
            }}
          </ElTag>
        </template>
      </FaTable>
      <div class="batch-candidates__hint">
        {{ t("module_perf.index.ai.batchSelectHint") }} ·
        {{ t("module_perf.index.ai.batchSelected", { count: selected.length }) }}
      </div>
    </div>

    <ElAlert v-if="error" type="error" :closable="false" show-icon class="mt-2">{{
      error
    }}</ElAlert>

    <template v-if="result">
      <ElDivider content-position="left">{{ t("module_perf.index.ai.batchResult") }}</ElDivider>
      <ElAlert
        v-if="result.status === 'queued' || result.status === 'running'"
        type="info"
        :closable="false"
        show-icon
      >
        {{ t("module_perf.index.ai.batchRunning") }} ·
        {{ t("module_perf.index.ai.batchQueued", { taskId: result.task_id }) }}
      </ElAlert>
      <template v-else>
        <div class="batch-summary">
          {{
            t("module_perf.index.ai.batchSummary", {
              total: result.total,
              assessed: result.summary.assessed ?? 0,
              average: result.summary.average_score ?? "—",
            })
          }}
          <span v-if="result.failed.length" class="batch-summary__failed">
            {{ t("module_perf.index.ai.batchFailed", { count: result.failed.length }) }}
          </span>
          <span v-if="result.truncated" class="batch-summary__failed">
            {{ t("module_perf.index.ai.batchTruncated") }}
          </span>
        </div>
        <FaTable
          :data="result.items"
          :columns="resultColumns"
          size="small"
          border
          height="auto"
          max-height="320"
          row-key="index_id"
          disable-row-drag
        >
          <template #score="{ row }">{{ row.score ?? "—" }}</template>
          <template #grade="{ row }">
            <ElTag size="small" :type="gradeTagType(row.grade)">{{ gradeLabel(row.grade) }}</ElTag>
          </template>
          <template #issues="{ row }">{{ issueSummary(row) }}</template>
        </FaTable>
      </template>
    </template>

    <template #footer>
      <div class="batch-footer">
        <ElButton
          v-if="result && (result.status === 'queued' || result.status === 'running')"
          @click="cancelTask"
        >
          {{ t("module_perf.index.ai.batchCancel") }}
        </ElButton>
        <ElButton v-if="result?.status === 'failed'" @click="retryTask">
          {{ t("module_perf.index.ai.batchRetry") }}
        </ElButton>
        <ElButton @click="visible = false">{{ t("module_perf.index.common.cancel") }}</ElButton>
        <ElButton
          type="primary"
          :loading="running"
          :disabled="!selected.length"
          @click="diagnose('selected')"
        >
          {{ t("module_perf.index.ai.batchStartSelected") }}
        </ElButton>
        <ElButton type="primary" plain :loading="running" @click="diagnose('scope')">
          {{ t("module_perf.index.ai.batchStartScope", { limit: filters.limit }) }}
        </ElButton>
      </div>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexHealthBatchDialog" });

import PerfIndexAPI, { type PerfIndexItem, type PerfIndexStatus } from "@/api/module_perf/index";
import IndexAIAPI, { type IndexHealthBatchResult } from "@/api/module_perf/index-ai";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import type { ColumnOption } from "@/types/component";
import {
  ElAlert,
  ElButton,
  ElDivider,
  ElInputNumber,
  ElOption,
  ElSelect,
  ElTag,
} from "element-plus";
import { useIndexMeta } from "./use-index-meta";

const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const { typeOptions, categoryOptions, deptOptions, load: loadMeta } = useIndexMeta();

const filters = reactive<{
  index_type?: string;
  category?: string;
  dept_id?: number;
  status?: PerfIndexStatus;
  limit: number;
}>({ index_type: undefined, category: undefined, dept_id: undefined, status: 0, limit: 50 });

const candidates = ref<PerfIndexItem[]>([]);
const selected = ref<PerfIndexItem[]>([]);
const loading = ref(false);
const running = ref(false);
const error = ref("");
const result = ref<IndexHealthBatchResult | null>(null);
let pollTimer: ReturnType<typeof setTimeout> | undefined;

const candidateColumns = computed<ColumnOption[]>(() => [
  { type: "selection", width: 42 },
  { prop: "code", label: t("module_perf.index.labels.code"), width: 90 },
  {
    prop: "name",
    label: t("module_perf.index.common.name"),
    minWidth: 180,
    showOverflowTooltip: true,
  },
  { prop: "index_type", label: t("module_perf.index.common.indexType"), width: 110 },
  { prop: "category", label: t("module_perf.index.common.category"), width: 110 },
  { prop: "status", label: t("module_perf.index.common.status"), width: 80, useSlot: true },
]);

const resultColumns = computed<ColumnOption[]>(() => [
  {
    prop: "name",
    label: t("module_perf.index.common.name"),
    minWidth: 160,
    showOverflowTooltip: true,
  },
  { prop: "score", label: t("module_perf.index.ai.healthScore"), width: 90, useSlot: true },
  { prop: "grade", label: t("module_perf.index.labels.attribute"), width: 100, useSlot: true },
  {
    prop: "issues",
    label: t("module_perf.index.ai.healthSuggestions"),
    minWidth: 220,
    useSlot: true,
  },
]);

const GRADE_LABEL: Record<string, string> = {
  good: "gradeGood",
  fair: "gradeFair",
  poor: "gradePoor",
  risk: "gradeRisk",
  unassessed: "gradeUnassessed",
};

function gradeLabel(grade: string): string {
  return t(`module_perf.index.ai.${GRADE_LABEL[grade] ?? "gradeUnassessed"}`);
}

function gradeTagType(grade: string): "success" | "warning" | "danger" | "info" {
  if (grade === "good") return "success";
  if (grade === "fair") return "warning";
  if (grade === "poor" || grade === "risk") return "danger";
  return "info";
}

function issueSummary(row: IndexHealthBatchResult["items"][number]): string {
  if (!row.suggestions.length) return "—";
  return row.suggestions
    .slice(0, 2)
    .map((item) => item.label)
    .join("；");
}

function onSelectionChange(rows: PerfIndexItem[]) {
  selected.value = rows;
}

async function loadCandidates() {
  loading.value = true;
  error.value = "";
  try {
    const response = await PerfIndexAPI.listIndex({
      page_no: 1,
      page_size: filters.limit,
      index_type: filters.index_type,
      category: filters.category,
      dept_id: filters.dept_id,
      status: filters.status,
    });
    candidates.value = response.data?.data?.items ?? [];
    selected.value = [];
  } catch {
    error.value = t("module_perf.index.ai.batchEmpty");
  } finally {
    loading.value = false;
  }
}

async function diagnose(scope: "selected" | "scope") {
  if (running.value) return;
  const indexIds = selected.value.map((row) => Number(row.id));
  if (scope === "selected" && !indexIds.length) return;
  running.value = true;
  error.value = "";
  try {
    const response = await IndexAIAPI.batchHealth(
      scope === "selected"
        ? { index_ids: indexIds }
        : {
            index_type: filters.index_type,
            category: filters.category,
            dept_id: filters.dept_id,
            status: filters.status,
            limit: filters.limit,
          }
    );
    applyResult(response.data?.data ?? null);
  } catch {
    error.value = t("module_perf.index.ai.healthFailed");
  } finally {
    running.value = false;
  }
}

function applyResult(data: IndexHealthBatchResult | null) {
  result.value = data;
  if (data?.status === "queued" && data.task_id) schedulePoll(data.task_id);
}

function schedulePoll(taskId: string) {
  clearPoll();
  pollTimer = setTimeout(async () => {
    try {
      const response = await IndexAIAPI.getHealthBatch(taskId);
      const data = response.data?.data ?? null;
      result.value = data;
      if (data && (data.status === "queued" || data.status === "running")) schedulePoll(taskId);
    } catch {
      error.value = t("module_perf.index.ai.healthFailed");
    }
  }, 2000);
}

function clearPoll() {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = undefined;
}

async function cancelTask() {
  const taskId = result.value?.task_id;
  if (!taskId) return;
  clearPoll();
  try {
    const response = await IndexAIAPI.cancelHealthBatch(taskId);
    result.value = response.data?.data ?? null;
  } catch {
    error.value = t("module_perf.index.ai.healthFailed");
  }
}

async function retryTask() {
  const taskId = result.value?.task_id;
  if (!taskId) return;
  try {
    const response = await IndexAIAPI.retryHealthBatch(taskId);
    applyResult(response.data?.data ?? null);
  } catch {
    error.value = t("module_perf.index.ai.healthFailed");
  }
}

function reset() {
  clearPoll();
  result.value = null;
  error.value = "";
  selected.value = [];
}

watch(visible, (opened) => {
  if (!opened) {
    reset();
    return;
  }
  void loadMeta();
  void loadCandidates();
});

onBeforeUnmount(clearPoll);
</script>

<style scoped>
.batch-candidates {
  margin-top: 10px;
}

.batch-candidates__hint {
  margin-top: 6px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.batch-summary {
  margin-bottom: 8px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.batch-summary__failed {
  margin-left: 10px;
  color: var(--el-color-warning-dark-2);
}

.batch-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}
</style>
