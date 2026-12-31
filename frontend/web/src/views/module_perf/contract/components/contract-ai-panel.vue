<template>
  <AgentDockDrawer
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header="{ titleId, titleClass }">
      <div class="flex items-center gap-2">
        <AgentAvatar scene="contract" :state="avatarState" :size="30" />
        <span :id="titleId" :class="titleClass">{{ t(base + "titleCompose") }}</span>
        <ElTag v-if="readOnly" type="info" size="small">{{ t(base + "readOnly") }}</ElTag>
      </div>
    </template>
    <div class="contract-ai">
      <div class="scope">
        <span v-if="scope">{{ scope.dept_name }} · {{ scope.period_code }}</span>
        <span>{{ t(base + "inheritedTargets", { count: targets.length }) }}</span>
        <span>{{ t(base + "weightTotal", { total: weightTotal }) }}</span>
        <strong>{{ t(base + "remainingWeight", { total: remaining }) }}</strong>
      </div>
      <ElTabs v-model="tab">
        <ElTabPane :label="t(base + 'tabRecommend')" name="recommend">
          <template v-if="optimize">
            <p class="hint">{{ t(base + (readOnly ? "readOnlyHint" : "optimizeHint")) }}</p>
            <div v-for="item in suggestions" :key="item.code + item.location" class="suggestion">
              <b>{{ item.label }}</b>
              <p>{{ item.suggestion || item.detail }}</p>
              <ElButton
                v-for="seq in locations(item.location)"
                :key="seq"
                link
                type="primary"
                @click="locate(seq)"
                >{{ t(base + "locate", { name: targets[seq - 1]?.index_name || seq }) }}</ElButton
              >
            </div>
            <p v-if="analyze && !suggestions.length" class="hint">{{ t(base + "noIssues") }}</p>
            <ElButton text type="primary" @click="tab = 'check'">{{
              t(base + "tabCheck")
            }}</ElButton>
          </template>
          <template v-else>
            <form class="flex items-center gap-2" @submit.prevent="runRecommend">
              <ElInput
                v-model="keyword"
                :disabled="busy"
                maxlength="500"
                clearable
                :placeholder="t(base + 'keywordPlaceholder')"
              />
              <ElButton
                native-type="submit"
                type="primary"
                :loading="loading === 'recommend'"
                :disabled="busy"
                >{{ t(base + "recommend") }}</ElButton
              >
              <FaInfoTip :content="t(base + 'rerankHint')" />
            </form>
            <div class="attachment">
              <ElUpload
                :show-file-list="false"
                accept=".pdf,.docx,.xlsx"
                :before-upload="handleUpload"
                :disabled="busy"
              >
                <ElButton link type="primary" :loading="uploading" :disabled="busy">
                  <FaSvgIcon icon="ri:attachment-line" />{{ t(base + "attach") }}
                </ElButton>
              </ElUpload>
              <span>{{ parsed?.file_name || t(base + "documentLimit") }}</span>
              <ElButton v-if="isPendingDocument" link @click="cancelDocument">{{
                t(base + "cancelTask")
              }}</ElButton>
              <ElButton v-else-if="parsed" link @click="removeFile">{{
                t(base + "removeFile")
              }}</ElButton>
            </div>
            <p v-if="parsed?.error || parsed?.warnings?.length" class="warning">
              {{ parsed.error || parsed.warnings.join("；") }}
            </p>
            <p v-if="parsed?.status === 'completed' && !parsed.items.length" class="hint">
              {{ t(base + "emptyFile") }}
            </p>
            <p v-if="recommend?.missing_dimensions.length" class="hint">
              {{
                t(base + "gapTag", {
                  names: recommend.missing_dimensions.map((item) => item.category).join("、"),
                })
              }}
            </p>
            <p v-if="warnings.length" class="warning">{{ warnings.join("；") }}</p>
            <div v-for="item in candidates" :key="item.key" class="candidate">
              <ElCheckbox
                :model-value="selected.includes(item.key)"
                @change="
                  (checked) =>
                    (selected = checked
                      ? [...selected, item.key]
                      : selected.filter((key) => key !== item.key))
                "
                :disabled="!!item.issue || busy"
                :aria-label="item.row.index_name || item.key"
              />
              <div class="min-w-0 flex-1">
                <div class="flex flex-wrap items-center gap-2">
                  <strong>{{ item.row.index_name }}</strong>
                  <ElTag size="small" type="info" effect="plain">{{ item.source }}</ElTag>
                  <span class="meta">{{
                    [
                      item.row.index_type,
                      item.row.attribute,
                      item.row.weight ? item.row.weight + "%" : "",
                    ]
                      .filter(Boolean)
                      .join(" · ")
                  }}</span>
                </div>
                <p v-if="item.row.measure_dimension">{{ item.row.measure_dimension }}</p>
                <p v-if="item.row.annual_target">
                  {{ t(base + "target") }} · {{ item.row.annual_target }}
                </p>
                <p v-if="item.reason" class="meta">
                  {{ t(base + "reasonLabel") }}{{ item.reason }}
                </p>
                <details v-if="item.original">
                  <summary>{{ item.location }}</summary>
                  {{ item.original }}
                </details>
                <ElSelect
                  v-if="item.missingType && policy.manual"
                  v-model="fileTypes[item.key]"
                  :placeholder="t(base + 'chooseType')"
                  :disabled="busy"
                  size="small"
                  class="mt-2"
                >
                  <ElOption v-for="kind in policy.types" :key="kind" :value="kind" :label="kind" />
                </ElSelect>
                <p v-else-if="item.issue" class="warning">{{ t(base + item.issue) }}</p>
              </div>
            </div>
            <p v-if="recommend && !candidates.length && !loading" class="hint">
              {{ t(base + "noRecommend") }}
            </p>
            <ElButton
              v-if="recommend && policy.manual && !generated"
              class="mt-2"
              link
              type="primary"
              :disabled="busy || keyword.trim().length < 2"
              :loading="loading === 'draft'"
              @click="generate"
              >{{ t(base + "generateManual") }}</ElButton
            >
            <footer v-if="candidates.length">
              <span :class="{ warning: selectionIssue }">{{
                selectionIssue ? t(base + selectionIssue) : t(base + "localOnly")
              }}</span>
              <ElButton
                type="primary"
                :disabled="busy || !picked.length || !!selectionIssue"
                @click="adopt"
              >
                {{ t(base + "adoptSelected", { count: picked.length }) }}
              </ElButton>
            </footer>
          </template>
          <p v-if="loading" role="status" class="hint">{{ t(base + "working") }}</p>
        </ElTabPane>
        <ElTabPane :label="t('module_perf.contractAi.tabCheck')" name="check">
          <div class="mb-3 flex items-center justify-between gap-2">
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractAi.checkHint") }}
            </span>
            <ElButton
              type="primary"
              :disabled="!!loading"
              :loading="loading === 'analyze'"
              @click="runAnalyze"
            >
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
            <AiRuleList :items="visibleChecks" compact>
              <template #action="{ item }">
                <ElButton
                  v-for="seq in locations(item.location)"
                  :key="seq"
                  type="primary"
                  link
                  size="small"
                  @click="locate(seq)"
                >
                  {{ t(base + "locate", { name: targets[seq - 1]?.index_name || seq }) }}
                </ElButton>
              </template>
            </AiRuleList>
            <div v-if="analyze.history_comparison.length" class="mt-4">
              <b class="text-sm">{{ t("module_perf.contractAi.historyCompare") }}</b>
              <FaTable
                disable-row-drag
                empty-height="auto"
                height="auto"
                :data="analyze.history_comparison"
                size="small"
                border
                class="mt-2"
              >
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.contractAi.indexName')"
                  min-width="140"
                />
                <ElTableColumn
                  prop="current_weight"
                  :label="t('module_perf.contractAi.currentWeight')"
                  width="100"
                  align="right"
                />
                <ElTableColumn
                  prop="last_weight"
                  :label="t('module_perf.contractAi.lastWeight')"
                  width="100"
                  align="right"
                />
                <ElTableColumn
                  prop="current_target"
                  :label="t('module_perf.contractAi.currentTarget')"
                  min-width="120"
                  align="right"
                />
                <ElTableColumn
                  prop="last_target"
                  :label="t('module_perf.contractAi.lastTarget')"
                  min-width="120"
                  align="right"
                />
                <ElTableColumn
                  prop="last_period"
                  :label="t('module_perf.contractAi.lastPeriod')"
                  width="90"
                />
              </FaTable>
            </div>
          </template>
        </ElTabPane>
      </ElTabs>
      <ElAlert
        v-if="requestFailed"
        type="error"
        :closable="false"
        :title="t(base + 'advisorFailed')"
      />
    </div>
  </AgentDockDrawer>
</template>

<script setup lang="ts">
import AgentDockDrawer from "@/components/ai-agent/AgentDockDrawer.vue";
import AiRuleList from "../../components/ai-rule-list.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState, taskState } from "@/components/ai-agent/state";
import { checkAsRule } from "../../components/insight-ai";
import { computed, onBeforeUnmount, ref, watch } from "vue";
import { ElMessage, type UploadRawFile } from "element-plus";
import PerfContractAiAPI, {
  type ContractAiAnalyze,
  type ContractAiDocument,
  type ContractAiDraftFill,
  type ContractAiRecommend,
} from "@/api/module_perf/contract-ai";
import type { PerfContractTargetItem, ContractTargetAttribute } from "@/api/module_perf/contract";
import { adoptionIssue, normalizedName, type AdoptionPolicy } from "./advisor";

defineOptions({ name: "PerfContractAiPanel" });
const props = defineProps<{
  modelValue: boolean;
  deptId?: number;
  periodId?: number;
  contractId?: number | null;
  targets: PerfContractTargetItem[];
  policy: AdoptionPolicy;
  weightTotal: number;
  canApply: boolean;
}>();
type Row = Partial<PerfContractTargetItem>;
const emit = defineEmits<{
  "update:modelValue": [boolean];
  adopt: [Row[]];
  locate: [number];
}>();
const { t } = useI18n();
const base = "module_perf.contractAi.";
const tab = ref("recommend");
const keyword = ref("");
const loading = ref<"" | "recommend" | "analyze" | "draft">("");
const requestFailed = ref(false);
const recommend = ref<ContractAiRecommend | null>(null);
const analyze = ref<ContractAiAnalyze | null>(null);
const generated = ref<ContractAiDraftFill | null>(null);
const selected = ref<string[]>([]);
const fileTypes = ref<Record<string, string>>({});
const parsed = ref<ContractAiDocument | null>(null);
const uploading = ref(false);
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pollStarted = 0;
let version = 0;
const scope = computed(() => analyze.value?.scope ?? recommend.value?.scope);
const remaining = computed(() => Math.max(0, Math.round((100 - props.weightTotal) * 100) / 100));
const readOnly = computed(
  () =>
    !props.canApply ||
    recommend.value?.scope.editable === false ||
    analyze.value?.scope.editable === false
);
const optimize = computed(() => readOnly.value || !remaining.value);
const isPendingDocument = computed(() =>
  ["queued", "running"].includes(parsed.value?.status ?? "")
);
const busy = computed(() => !!loading.value || uploading.value || isPendingDocument.value);
const avatarState = computed(() =>
  isPendingDocument.value
    ? taskState(parsed.value?.status)
    : requestState(!!busy.value, requestFailed.value, !!(recommend.value || analyze.value))
);
defineExpose({ avatarState });

const visibleChecks = computed(() =>
  (analyze.value?.checks ?? []).filter((c) => c.status !== "pass").map(checkAsRule)
);
const suggestions = computed(() =>
  visibleChecks.value.filter((c) => c.status === "fail" || c.status === "warn").slice(0, 4)
);
function locations(location?: string) {
  return Array.from((location || "").matchAll(/第\s*(\d+)\s*条/g), (match) =>
    Number(match[1])
  ).filter((seq) => props.targets[seq - 1]);
}
function locate(seq: number) {
  emit("locate", seq);
}
const draftTargets = computed(() =>
  props.targets.map((row, index) => ({
    seq: index + 1,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: row.index_name ?? "",
    index_type: row.index_type ?? "",
    attribute: row.attribute ?? "",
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

function query() {
  return {
    contract_id: props.contractId ?? undefined,
    dept_id: props.deptId,
    period_id: props.periodId,
    targets: draftTargets.value,
  };
}

const candidates = computed(() => {
  const items: {
    key: string;
    row: Row;
    source: string;
    reason?: string;
    original?: string;
    location?: string;
    issue: string;
    missingType: boolean;
  }[] = [];
  const names = new Set(props.targets.map((row) => normalizedName(row.index_name)));
  const add = (
    key: string,
    row: Row,
    source: string,
    reason?: string,
    original?: string,
    location?: string
  ) => {
    const name = normalizedName(row.index_name);
    if (!name || names.has(name)) return;
    const missingType = key.startsWith("file-") && !row.index_type;
    if (missingType) row.index_type = fileTypes.value[key] || "";
    const issue = adoptionIssue(props.targets, [row], props.policy);
    if (issue && row.source === "library") return;
    names.add(name);
    items.push({ key, row, source, reason, original, location, issue, missingType });
  };
  for (const item of recommend.value?.items ?? []) {
    if (item.present_in_draft) continue;
    add(
      "lib-" + item.index_id,
      {
        source: "library",
        index_name: item.name,
        index_type: item.index_type,
        attribute: (item.attribute ?? "权重指标") as ContractTargetAttribute,
        measure_dimension: item.measure_dimension || item.definition || "",
        data_source_dept: item.source_dept_name || "",
        index_library_id: String(item.index_id),
      },
      t(base + "library"),
      item.reason
    );
  }
  if (parsed.value?.status === "completed") {
    for (const [i, item] of parsed.value.items.entries()) {
      if (item.kind === "unrecognized") continue;
      add(
        "file-" + i,
        {
          source: "manual",
          index_name: item.index_name,
          index_type: item.index_type,
          attribute: (item.attribute || "权重指标") as ContractTargetAttribute,
          annual_target: item.annual_target,
          weight: item.weight,
          measure_dimension:
            [item.definition, item.formula].filter(Boolean).join("\n") || item.measure_dimension,
        },
        t(base + "fileCandidate"),
        "",
        item.source_text,
        item.location
      );
    }
  }
  const draft = generated.value?.draft;
  if (draft)
    add(
      "draft",
      {
        source: "manual",
        index_name: draft.index_name,
        index_type: draft.index_type,
        attribute: draft.attribute as ContractTargetAttribute,
        measure_dimension: draft.measure_dimension,
        annual_target: draft.annual_target,
        data_source_dept: draft.data_source_dept,
      },
      t(base + "manual"),
      generated.value?.reason
    );
  return items;
});
const picked = computed(() =>
  candidates.value.filter((item) => selected.value.includes(item.key)).map((item) => item.row)
);
const selectionIssue = computed(() => adoptionIssue(props.targets, picked.value, props.policy));
const warnings = computed(() => [
  ...new Set(
    [
      ...(recommend.value?.warnings ?? []),
      ...(generated.value?.warnings ?? []),
      ...(recommend.value?.items ?? []).flatMap((item) => item.risks ?? []),
    ].filter(Boolean)
  ),
]);
function adopt() {
  if (optimize.value || busy.value || !picked.value.length || selectionIssue.value) return;
  emit("adopt", picked.value);
  selected.value = [];
}
async function request(kind: "recommend" | "analyze" | "draft") {
  if (!props.deptId || !props.periodId || loading.value) return;
  const id = ++version;
  requestFailed.value = false;
  loading.value = kind;
  try {
    if (kind === "recommend") {
      selected.value = [];
      generated.value = null;
      const terms =
        parsed.value?.items
          .map((i) => i.index_name)
          .filter(Boolean)
          .slice(0, 6) ?? [];
      recommend.value = null;
      const res = await PerfContractAiAPI.recommend({
        ...query(),
        keyword: [keyword.value.trim(), ...terms].filter(Boolean).join(" ").slice(0, 500),
        limit: 5,
      });
      if (id === version) recommend.value = res.data.data;
    } else if (kind === "analyze") {
      const res = await PerfContractAiAPI.analyze(query());
      if (id === version) analyze.value = res.data.data;
    } else {
      const res = await PerfContractAiAPI.fillDraft({
        ...query(),
        description: keyword.value.trim(),
        allowed_types: [...props.policy.types],
      });
      if (id === version) {
        generated.value = res.data.data;
        if (!candidates.value.some((c) => c.key === "draft"))
          ElMessage.info(t(base + "duplicateDraft"));
      }
    }
  } catch {
    if (id === version) requestFailed.value = true;
  } finally {
    if (id === version) loading.value = "";
  }
}
function runRecommend() {
  return request(optimize.value ? "analyze" : "recommend");
}
function runAnalyze() {
  return request("analyze");
}
function generate() {
  if (!optimize.value && props.policy.manual && keyword.value.trim().length >= 2)
    return request("draft");
}
function clearPoll() {
  if (pollTimer) clearTimeout(pollTimer);
  pollTimer = null;
}
function removeFile() {
  clearPoll();
  parsed.value = null;
  selected.value = [];
  if (props.modelValue && !busy.value) void runRecommend();
}
async function handleUpload(file: UploadRawFile) {
  if (busy.value || optimize.value) return false;
  const id = version;
  uploading.value = true;
  selected.value = [];
  try {
    const res = await PerfContractAiAPI.uploadDocument(file);
    if (id === version) {
      uploading.value = false;
      fileTypes.value = {};
      parsed.value = res.data.data;
      pollStarted = Date.now();
      onDocument();
    }
  } catch {
    if (id === version) requestFailed.value = true;
  } finally {
    if (id === version) uploading.value = false;
  }
  return false;
}
function onDocument() {
  clearPoll();
  if (parsed.value?.status === "completed") void runRecommend();
  else if (isPendingDocument.value) pollTimer = setTimeout(pollDocument, 1500);
}
async function pollDocument() {
  const taskId = parsed.value?.task_id;
  if (!taskId) return;
  if (Date.now() - pollStarted > 60000) {
    ElMessage.warning(t(base + "taskTimeout"));
    removeFile();
    return;
  }
  try {
    const res = await PerfContractAiAPI.documentTask(taskId);
    if (parsed.value?.task_id === taskId) {
      parsed.value = res.data.data;
      onDocument();
    }
  } catch {
    if (parsed.value?.task_id === taskId) {
      requestFailed.value = true;
      parsed.value = null;
    }
  }
}
async function cancelDocument() {
  const id = parsed.value?.task_id;
  if (!id) return;
  await PerfContractAiAPI.cancelDocumentTask(id);
  if (parsed.value?.task_id === id) removeFile();
}
watch(keyword, () => {
  generated.value = null;
  selected.value = selected.value.filter((key) => key !== "draft");
});
watch(tab, (name) => {
  if (name === "check" && !analyze.value && !busy.value) void runAnalyze();
});
watch(loading, (value) => {
  if (
    !value &&
    props.modelValue &&
    !requestFailed.value &&
    (tab.value === "check" || optimize.value) &&
    !analyze.value &&
    !busy.value
  )
    void runAnalyze();
});
watch(
  () => props.modelValue,
  (open) => {
    version++;
    clearPoll();
    requestFailed.value = false;
    recommend.value = null;
    analyze.value = null;
    generated.value = null;
    selected.value = [];
    parsed.value = null;
    uploading.value = false;
    keyword.value = "";
    tab.value = "recommend";
    loading.value = "";
    if (open) void runRecommend();
  },
  { immediate: true }
);
watch(draftTargets, () => {
  analyze.value = null;
  if (props.modelValue && optimize.value) void runAnalyze();
});
onBeforeUnmount(() => {
  version++;
  clearPoll();
  parsed.value = null;
});
</script>

<style scoped>
.contract-ai {
  font-size: var(--font-size-data);
  line-height: 1.6;
  color: var(--el-text-color-primary);
}

.scope,
.attachment,
footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 14px;
  align-items: center;
}

.scope {
  padding: 10px 12px;
  margin-bottom: 8px;
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.scope strong {
  margin-left: auto;
}

.attachment,
.hint,
.warning {
  margin: 10px 0;
  font-size: var(--font-size-caption);
}

.hint,
.attachment,
.meta,
details {
  color: var(--el-text-color-regular);
}

.warning {
  color: var(--el-color-warning-dark-2);
}

.candidate,
.suggestion {
  padding: 12px 0;
  overflow-wrap: anywhere;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.candidate {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

.candidate :deep(.el-checkbox) {
  height: 23px;
  margin: 0;
}

.candidate strong {
  font-size: var(--font-size-body);
}

.candidate p,
.suggestion p {
  margin: 4px 0 0;
}

.meta,
details,
footer {
  font-size: var(--font-size-caption);
}

summary {
  cursor: pointer;
}

footer {
  position: sticky;
  bottom: 0;
  z-index: 2;
  justify-content: space-between;
  padding: 12px 0;
  background: var(--el-bg-color);
}

footer span:not(.warning) {
  color: var(--el-text-color-secondary);
}

.contract-ai :deep(.el-tabs__content) {
  overflow: visible;
}
</style>
