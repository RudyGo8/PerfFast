<!--
  经营合约 AI 编制顾问（P7.1 / P7.2 / P7.3）。

  - 只读：推荐、检查、文档解析都不写正式合约；「加入草稿」由父页面写入本地草稿；
  - 推荐复用智标推荐结果（编号/定义/历史使用/来源），不在这里重算；
  - 文档解析明确展示来源定位、警告与失败原因，识别结果必须人工确认后才加入草稿；
  - 默认收起，按需展开；权限以服务端返回为准，adopt 仅在前端做可用性提示。
-->
<template>
  <ElDrawer
    :model-value="modelValue"
    :title="t('module_perf.contractAi.title')"
    size="760px"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
    @closed="handleClosed"
  >
    <div class="contract-ai">
      <ElTabs v-model="tab">
        <ElTabPane :label="t('module_perf.contractAi.tabRecommend')" name="recommend">
          <div class="mb-3 flex flex-wrap items-center gap-2">
            <ElInput
              v-model="keyword"
              class="min-w-[220px] flex-1"
              clearable
              :placeholder="t('module_perf.contractAi.keywordPlaceholder')"
              @keyup.enter="runRecommend"
            />
            <ElButton type="primary" :loading="loading === 'recommend'" @click="runRecommend">
              {{ t("module_perf.contractAi.recommend") }}
            </ElButton>
          </div>

          <ElAlert
            v-if="recommend?.warnings?.length"
            class="mb-3"
            type="info"
            :closable="false"
            show-icon
            :title="recommend.warnings.join('；')"
          />

          <div v-if="recommend" class="mb-3 flex flex-wrap items-center gap-2 text-xs">
            <ElTag size="small" type="info">
              {{
                t("module_perf.contractAi.draftCount", { count: recommend.stats.target_count ?? 0 })
              }}
            </ElTag>
            <ElTag size="small" type="info">
              {{
                t("module_perf.contractAi.weightTotal", {
                  total: recommend.stats.weight_total ?? "0",
                })
              }}
            </ElTag>
            <ElTag
              v-if="recommend.missing_dimensions.length"
              size="small"
              type="warning"
              effect="plain"
            >
              {{
                t("module_perf.contractAi.missingDimensions", {
                  names: recommend.missing_dimensions.map((item) => item.category).join("、"),
                })
              }}
            </ElTag>
          </div>

          <ElEmpty
            v-if="recommend && !recommend.items.length"
            :image-size="60"
            :description="t('module_perf.contractAi.noRecommend')"
          />
          <div v-for="item in recommend?.items ?? []" :key="item.index_id" class="ai-card">
            <div class="flex flex-wrap items-center gap-2">
              <b class="text-sm">{{ item.name }}</b>
              <ElTag v-if="item.code" size="small" type="info">{{ item.code }}</ElTag>
              <ElTag size="small">{{ item.index_type }}</ElTag>
              <ElTag size="small" type="success" effect="plain">{{ item.source }}</ElTag>
              <span class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.contractAi.matchScore", { score: Math.round(item.score) }) }}
              </span>
              <span class="ml-auto">
                <ElButton
                  v-if="item.present_in_draft || adopted.has(item.index_id)"
                  size="small"
                  disabled
                >
                  {{ t("module_perf.contractAi.adopted") }}
                </ElButton>
                <ElTooltip
                  v-else-if="!typeAllowed(item.index_type)"
                  :content="t('module_perf.contractAi.typeNotAllowed', { type: item.index_type })"
                >
                  <span>
                    <ElButton size="small" disabled>
                      {{ t("module_perf.contractAi.adopt") }}
                    </ElButton>
                  </span>
                </ElTooltip>
                <ElButton
                  v-else
                  size="small"
                  type="primary"
                  plain
                  :disabled="!canApply"
                  @click="adoptItem(item)"
                >
                  {{ t("module_perf.contractAi.adopt") }}
                </ElButton>
              </span>
            </div>
            <div
              v-if="item.definition"
              class="mt-1 text-xs leading-5 text-(--el-text-color-regular)"
            >
              {{ item.definition }}
            </div>
            <div class="mt-1 text-xs text-(--el-text-color-secondary)">
              {{ item.reason }}
            </div>
            <div
              class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-(--el-text-color-secondary)"
            >
              <span>
                {{ t("module_perf.contractAi.historyUsage", { count: item.historical_usage }) }}
              </span>
              <span v-if="item.historical_weights.length">
                {{
                  t("module_perf.contractAi.historyWeight", {
                    values: item.historical_weights.join(" / "),
                  })
                }}
              </span>
              <span v-if="item.historical_targets.length">
                {{
                  t("module_perf.contractAi.historyTarget", {
                    values: item.historical_targets.join(" / "),
                  })
                }}
              </span>
              <span v-if="item.strategy_refs.length">
                {{
                  t("module_perf.contractAi.strategyRefs", {
                    values: item.strategy_refs.join("、"),
                  })
                }}
              </span>
            </div>
          </div>
          <div v-if="recommend && recommend.items.length" class="mt-3 flex justify-end">
            <ElButton type="primary" :disabled="!canApply" @click="adoptAll">
              {{ t("module_perf.contractAi.adoptAll") }}
            </ElButton>
          </div>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.contractAi.tabCheck')" name="check">
          <div class="mb-3 flex items-center justify-between gap-2">
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractAi.checkHint") }}
            </span>
            <ElButton type="primary" :loading="loading === 'analyze'" @click="runAnalyze">
              {{ t("module_perf.contractAi.runCheck") }}
            </ElButton>
          </div>
          <template v-if="analyze">
            <div class="mb-3 flex flex-wrap gap-2">
              <ElTag type="success" size="small">
                {{
                  t("module_perf.contractAi.passCount", { count: analyze.stats.summary?.pass ?? 0 })
                }}
              </ElTag>
              <ElTag type="warning" size="small">
                {{
                  t("module_perf.contractAi.warnCount", { count: analyze.stats.summary?.warn ?? 0 })
                }}
              </ElTag>
              <ElTag type="danger" size="small">
                {{
                  t("module_perf.contractAi.failCount", { count: analyze.stats.summary?.fail ?? 0 })
                }}
              </ElTag>
              <ElTag size="small" type="info">
                {{
                  t("module_perf.contractAi.weightTotal", {
                    total: analyze.stats.weight_total ?? "0",
                  })
                }}
              </ElTag>
            </div>
            <ElAlert
              v-for="warning in analyze.warnings"
              :key="warning"
              class="mb-2"
              type="info"
              :closable="false"
              show-icon
              :title="warning"
            />
            <div
              v-for="check in visibleChecks"
              :key="`${check.code}-${check.location}`"
              class="ai-check"
            >
              <div class="flex flex-wrap items-center gap-2">
                <ElTag size="small" :type="statusTag(check.status)">{{
                  statusLabel(check.status)
                }}</ElTag>
                <b class="text-sm">{{ check.label }}</b>
                <span v-if="check.location" class="text-xs text-(--el-text-color-secondary)">
                  {{ check.location }}
                </span>
              </div>
              <div class="mt-1 text-xs">{{ check.detail }}</div>
              <div v-if="check.suggestion" class="mt-1 text-xs text-(--el-text-color-secondary)">
                {{ check.suggestion }}
              </div>
            </div>
            <div v-if="analyze.history_comparison.length" class="mt-4">
              <b class="text-sm">{{ t("module_perf.contractAi.historyCompare") }}</b>
              <ElTable :data="analyze.history_comparison" size="small" border class="mt-2">
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.contractAi.indexName')"
                  min-width="140"
                />
                <ElTableColumn
                  prop="current_weight"
                  :label="t('module_perf.contractAi.currentWeight')"
                  width="100"
                />
                <ElTableColumn
                  prop="last_weight"
                  :label="t('module_perf.contractAi.lastWeight')"
                  width="100"
                />
                <ElTableColumn
                  prop="current_target"
                  :label="t('module_perf.contractAi.currentTarget')"
                  min-width="120"
                />
                <ElTableColumn
                  prop="last_target"
                  :label="t('module_perf.contractAi.lastTarget')"
                  min-width="120"
                />
                <ElTableColumn
                  prop="last_period"
                  :label="t('module_perf.contractAi.lastPeriod')"
                  width="90"
                />
              </ElTable>
            </div>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.contractAi.tabDocument')" name="document">
          <ElAlert
            class="mb-3"
            type="warning"
            :closable="false"
            show-icon
            :title="t('module_perf.contractAi.documentHint')"
          />
          <div class="flex flex-wrap items-center gap-2">
            <ElUpload
              :show-file-list="false"
              accept=".pdf,.docx,.xlsx"
              :before-upload="handleUpload"
              :disabled="uploading"
            >
              <ElButton type="primary" :loading="uploading">
                {{ t("module_perf.contractAi.upload") }}
              </ElButton>
            </ElUpload>
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractAi.documentLimit") }}
            </span>
            <ElButton v-if="parsed && isPendingDocument" size="small" @click="cancelDocument">
              {{ t("module_perf.contractAi.cancelTask") }}
            </ElButton>
          </div>

          <ElAlert
            v-if="parsed?.warnings?.length"
            class="mt-3"
            type="warning"
            :closable="false"
            show-icon
            :title="parsed.warnings.join('；')"
          />
          <ElAlert
            v-if="parsed && parsed.status === 'failed'"
            class="mt-3"
            type="error"
            :closable="false"
            show-icon
            :title="parsed.error || t('module_perf.contractAi.parseFailed')"
          />
          <div v-if="parsed && parsed.status === 'completed'" class="mt-3">
            <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
              <ElTag size="small" type="info">{{ parsed.file_name }}</ElTag>
              <ElTag size="small">{{ parsed.parser || parsed.file_type }}</ElTag>
              <ElTag size="small" type="info">
                {{
                  t("module_perf.contractAi.documentStats", {
                    sections: parsed.sections.length,
                    tables: parsed.tables.length,
                    items: parsed.items.length,
                  })
                }}
              </ElTag>
            </div>
            <ElTable
              ref="documentTable"
              :data="parsed.items"
              row-key="location"
              size="small"
              border
              max-height="320"
              @selection-change="onDocumentSelection"
            >
              <ElTableColumn
                type="selection"
                width="42"
                :selectable="(row: ContractAiExtractedItem) => row.kind !== 'unrecognized'"
              />
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.contractAi.indexName')"
                min-width="150"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="annual_target"
                :label="t('module_perf.contractAi.target')"
                width="100"
                show-overflow-tooltip
              />
              <ElTableColumn prop="weight" :label="t('module_perf.contractAi.weight')" width="80" />
              <ElTableColumn prop="kind" :label="t('module_perf.contractAi.kind')" width="90" />
              <ElTableColumn
                prop="location"
                :label="t('module_perf.contractAi.location')"
                min-width="120"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="source_text"
                :label="t('module_perf.contractAi.sourceText')"
                min-width="180"
                show-overflow-tooltip
              />
            </ElTable>
            <div class="mt-3 flex justify-end">
              <ElButton
                type="primary"
                :disabled="!canApply || !selectedItems.length"
                @click="adoptDocument"
              >
                {{ t("module_perf.contractAi.adoptSelected", { count: selectedItems.length }) }}
              </ElButton>
            </div>
          </div>
        </ElTabPane>
      </ElTabs>
    </div>
  </ElDrawer>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import type { UploadRawFile } from "element-plus";
import PerfContractAiAPI, {
  type ContractAiAnalyze,
  type ContractAiDocument,
  type ContractAiExtractedItem,
  type ContractAiRecommend,
  type ContractAiRecommendItem,
  type ContractAiRuleStatus,
} from "@/api/module_perf/contract-ai";
import type { PerfContractTargetItem } from "@/api/module_perf/contract";

defineOptions({ name: "PerfContractAiPanel" });

const props = defineProps<{
  modelValue: boolean;
  deptId?: number;
  periodId?: number;
  contractId?: number | null;
  targets: PerfContractTargetItem[];
  /** 当前身份可写的指标类型；null/undefined 表示不限 */
  allowedTypes?: string[] | null;
  canApply: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [boolean];
  adopt: [Partial<PerfContractTargetItem>[]];
}>();

const { t } = useI18n();

const tab = ref<"recommend" | "check" | "document">("recommend");
const keyword = ref("");
const loading = ref<"" | "recommend" | "analyze">("");
const recommend = ref<ContractAiRecommend | null>(null);
const analyze = ref<ContractAiAnalyze | null>(null);
const adopted = ref(new Set<number>());
const showPass = ref(false);

const uploading = ref(false);
const parsed = ref<ContractAiDocument | null>(null);
const selectedItems = ref<ContractAiExtractedItem[]>([]);
const documentTable = ref();
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pollStarted = 0;

const isPendingDocument = computed(
  () => parsed.value?.status === "queued" || parsed.value?.status === "running"
);

const visibleChecks = computed(() =>
  (analyze.value?.checks ?? []).filter((check) => showPass.value || check.status !== "pass")
);

const draftTargets = computed(() =>
  props.targets.map((row, index) => ({
    seq: index + 1,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: row.index_name ?? "",
    index_type: row.index_type ?? "",
    measure_dimension: row.measure_dimension ?? "",
    annual_target: row.annual_target ?? "",
    weight: row.weight == null ? "" : String(row.weight),
    cap_score: row.cap_score == null ? "" : String(row.cap_score),
    strategy_level2_id: row.strategy_level2_id ?? "",
    index_library_id: row.index_library_id ?? "",
    index_library_uuid: row.index_library_uuid ?? "",
    index_snapshot: row.index_snapshot ?? {},
  }))
);

const TYPE_OPTIONS = ["财务指标", "业务指标", "团队管理指标"];

function query() {
  return {
    contract_id: props.contractId ?? undefined,
    dept_id: props.deptId,
    period_id: props.periodId,
    keyword: keyword.value.trim(),
    targets: draftTargets.value,
  };
}

async function runRecommend() {
  if (!props.deptId || !props.periodId) return;
  loading.value = "recommend";
  try {
    const res = await PerfContractAiAPI.recommend({ ...query(), limit: 6 });
    recommend.value = res.data.data;
    adopted.value = new Set();
  } catch {
    // 请求拦截器统一提示服务端原因
  } finally {
    loading.value = "";
  }
}

async function runAnalyze() {
  if (!props.deptId || !props.periodId) return;
  loading.value = "analyze";
  try {
    const res = await PerfContractAiAPI.analyze(query());
    analyze.value = res.data.data;
  } catch {
    // 同上
  } finally {
    loading.value = "";
  }
}

function typeAllowed(indexType?: string | null) {
  if (!indexType || !props.allowedTypes) return true;
  return props.allowedTypes.includes(indexType);
}

function toLibraryRow(item: ContractAiRecommendItem): Partial<PerfContractTargetItem> {
  return {
    source: "library",
    index_name: item.name,
    index_type: item.index_type,
    measure_dimension: item.definition ?? "",
    annual_target: "",
    weight: "",
    cap_score: "100",
    index_library_id: String(item.index_id),
  };
}

function adoptItem(item: ContractAiRecommendItem) {
  if (!props.canApply || item.present_in_draft || adopted.value.has(item.index_id)) return;
  emit("adopt", [toLibraryRow(item)]);
  adopted.value.add(item.index_id);
}

function adoptAll() {
  const rows = (recommend.value?.items ?? [])
    .filter(
      (item) =>
        !item.present_in_draft && !adopted.value.has(item.index_id) && typeAllowed(item.index_type)
    )
    .map(toLibraryRow);
  if (!rows.length) {
    ElMessage.info(t("module_perf.contractAi.nothingToAdopt"));
    return;
  }
  emit("adopt", rows);
  (recommend.value?.items ?? []).forEach((item) => adopted.value.add(item.index_id));
}

function statusTag(status: ContractAiRuleStatus): "success" | "warning" | "danger" | "info" {
  return status === "fail"
    ? "danger"
    : status === "warn"
      ? "warning"
      : status === "unassessed"
        ? "info"
        : "success";
}

function statusLabel(status: ContractAiRuleStatus) {
  const key = `module_perf.contractAi.status.${status}`;
  return t(key);
}

async function handleUpload(file: UploadRawFile) {
  if (uploading.value) return false;
  uploading.value = true;
  try {
    const res = await PerfContractAiAPI.uploadDocument(file);
    parsed.value = res.data.data;
    selectedItems.value = [];
    if (isPendingDocument.value) schedulePoll();
  } catch {
    // 请求拦截器统一提示解析失败原因
  } finally {
    uploading.value = false;
  }
  return false;
}

function schedulePoll() {
  clearPoll();
  pollStarted = Date.now();
  pollTimer = setTimeout(pollDocument, 1500);
}

function clearPoll() {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

async function pollDocument() {
  const taskId = parsed.value?.task_id;
  if (!taskId) return;
  if (Date.now() - pollStarted > 60_000) {
    clearPoll();
    ElMessage.warning(t("module_perf.contractAi.taskTimeout"));
    return;
  }
  try {
    const res = await PerfContractAiAPI.documentTask(taskId);
    parsed.value = res.data.data;
    if (isPendingDocument.value) schedulePoll();
  } catch {
    // 轮询失败保留当前状态，用户可重新上传
  }
}

async function cancelDocument() {
  const taskId = parsed.value?.task_id;
  if (!taskId) return;
  await PerfContractAiAPI.cancelDocumentTask(taskId);
  clearPoll();
  const res = await PerfContractAiAPI.documentTask(taskId);
  parsed.value = res.data.data;
}

function onDocumentSelection(rows: ContractAiExtractedItem[]) {
  selectedItems.value = rows;
}

function adoptDocument() {
  const rows = selectedItems.value
    .filter((item) => item.index_name && item.kind !== "unrecognized")
    .map((item) => ({
      source: "manual" as const,
      index_name: item.index_name,
      index_type: TYPE_OPTIONS.includes(item.index_type) ? item.index_type : "",
      measure_dimension:
        [item.definition, item.formula].filter(Boolean).join("\n") || item.measure_dimension,
      annual_target: item.annual_target,
      weight: item.weight,
      cap_score: "100",
    }));
  if (!rows.length) return;
  emit("adopt", rows);
  selectedItems.value = [];
  documentTable.value?.clearSelection?.();
}

function handleClosed() {
  clearPoll();
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible && !recommend.value && props.deptId && props.periodId) void runRecommend();
    if (!visible) clearPoll();
  }
);

onBeforeUnmount(clearPoll);
</script>

<style scoped>
.contract-ai :deep(.el-tabs__content) {
  overflow: visible;
}

.ai-card {
  padding: 10px 12px;
  margin-bottom: 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.ai-check {
  padding: 6px 10px;
  margin-bottom: 8px;
  border-left: 3px solid var(--el-border-color);
}
</style>
