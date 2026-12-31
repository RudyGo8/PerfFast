<!--
  P8.2 智能自评助手：确定性事实草稿 + 证据匹配/质量。
  - 只读接口；采纳由父页面写入当前本地表单草稿，不保存、不提交；
  - 面板默认收起，打开时才请求上下文与证据，不阻塞评价页首屏；
  - 用户已有说明时不自动覆盖，必须逐项点击采纳，可撤销。
-->
<template>
  <AgentDockDrawer
    :model-value="modelValue"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <template #header="{ titleId, titleClass }">
      <div class="flex items-center gap-2">
        <span class="h-[30px] w-[30px] shrink-0"
          ><AgentAvatar scene="evaluation" :state="avatarState"
        /></span>
        <span :id="titleId" :class="titleClass">{{ t("module_perf.evaluationAi.title") }}</span>
      </div>
    </template>
    <ElTabs v-model="tab">
      <ElTabPane :label="t('module_perf.evaluationAi.tabDraft')" name="draft">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <ElButton
            type="primary"
            :loading="loading === 'draft'"
            :disabled="!items.length"
            @click="runDraft()"
          >
            {{ t("module_perf.evaluationAi.generateAll") }}
          </ElButton>
          <ElButton :loading="loading === 'context'" @click="loadBasics">
            {{ t("module_perf.evaluationAi.refresh") }}
          </ElButton>
          <ElSwitch v-model="semantic" :disabled="!items.length" />
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.evaluationAi.semanticToggle") }}
          </span>
        </div>
        <ElAlert
          v-if="semantic"
          class="mb-3"
          type="warning"
          :closable="false"
          show-icon
          :title="t('module_perf.evaluationAi.semanticEgress')"
        />
        <ElAlert
          v-if="warnings.length"
          class="mb-3"
          type="info"
          :closable="false"
          show-icon
          :title="warnings.join('；')"
        />

        <ElEmpty
          v-if="!items.length"
          :image-size="60"
          :description="t('module_perf.evaluationAi.noItems')"
        />
        <FaCard
          compact
          v-for="item in items"
          :key="item.contract_target_id ?? item.index_name"
          class="mb-(--fa-card-gap)"
        >
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-sm">{{ item.index_name }}</b>
            <ElTag size="small" type="info">{{ item.index_type || "—" }}</ElTag>
            <ElTag size="small">{{
              t("module_perf.evaluationAi.weight", { value: item.weight })
            }}</ElTag>
            <ElTag v-if="item.index_attribute" size="small" type="warning" effect="plain">
              {{ item.index_attribute }}
            </ElTag>
            <span class="ml-auto flex gap-1">
              <ElButton
                v-if="item.contract_target_id != null"
                size="small"
                :loading="loading === `one-${Number(item.contract_target_id)}`"
                @click="runDraft([Number(item.contract_target_id)])"
              >
                {{ t("module_perf.evaluationAi.generate") }}
              </ElButton>
            </span>
          </div>
          <ElDescriptions :column="3" border size="small" class="mt-2">
            <ElDescriptionsItem :label="t('module_perf.evaluationAi.target')">
              {{ item.annual_target || "—" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.evaluationAi.actual')">
              {{ item.actual_value || "—" }}
            </ElDescriptionsItem>
            <ElDescriptionsItem :label="t('module_perf.evaluationAi.evidenceCount')">
              {{ item.evidence_count }}（{{
                t("module_perf.evaluationAi.confirmedCount", {
                  count: item.confirmed_evidence_count,
                })
              }}）
            </ElDescriptionsItem>
          </ElDescriptions>

          <div v-if="hasSuggestion(item)" class="mt-2 rounded-md bg-(--el-fill-color-lighter) p-3">
            <div class="flex flex-wrap items-center gap-2 text-xs text-(--el-text-color-secondary)">
              <span>{{
                t("module_perf.evaluationAi.suggestionSource", {
                  source: suggestionFor(item).source,
                })
              }}</span>
              <span v-if="suggestionFor(item).achievement_rate">
                {{
                  t("module_perf.evaluationAi.achievementRate", {
                    value: suggestionFor(item).achievement_rate,
                  })
                }}
              </span>
              <span v-if="suggestionFor(item).difference">
                {{
                  t("module_perf.evaluationAi.difference", {
                    value: suggestionFor(item).difference,
                  })
                }}
              </span>
              <ElTag size="small" :type="evidenceTag(suggestionFor(item).evidence_status)">
                {{
                  t(
                    `module_perf.evaluationAi.evidenceStatus.${suggestionFor(item).evidence_status}`
                  )
                }}
              </ElTag>
            </div>
            <div class="mt-2 text-sm leading-6">
              <div class="font-medium">{{ t("module_perf.evaluationAi.proposedDescription") }}</div>
              <div class="whitespace-pre-wrap">{{ suggestionFor(item).proposed_description }}</div>
              <div
                v-if="suggestionFor(item).narrative"
                class="mt-1 whitespace-pre-wrap text-(--el-text-color-regular)"
              >
                {{ suggestionFor(item).narrative }}
              </div>
            </div>
            <div class="mt-2 text-sm leading-6">
              <div class="font-medium">{{ t("module_perf.evaluationAi.proposedPlan") }}</div>
              <div class="whitespace-pre-wrap">{{ suggestionFor(item).proposed_plan }}</div>
            </div>
            <div
              v-if="suggestionFor(item).missing.length"
              class="mt-2 text-xs text-(--el-color-warning)"
            >
              {{
                t("module_perf.evaluationAi.missing", {
                  values: suggestionFor(item).missing.join("、"),
                })
              }}
            </div>
            <div
              v-if="suggestionHasUserContent(suggestionFor(item))"
              class="mt-1 text-xs text-(--el-text-color-secondary)"
            >
              {{ t("module_perf.evaluationAi.userContentHint") }}
            </div>
            <div class="mt-2 flex flex-wrap gap-2">
              <ElButton
                size="small"
                type="primary"
                plain
                :disabled="!canApply || isAdopted(item, 'description')"
                @click="adopt(item, ['description'])"
              >
                {{ t("module_perf.evaluationAi.adoptDescription") }}
              </ElButton>
              <ElButton
                size="small"
                type="primary"
                plain
                :disabled="!canApply || isAdopted(item, 'plan')"
                @click="adopt(item, ['plan'])"
              >
                {{ t("module_perf.evaluationAi.adoptPlan") }}
              </ElButton>
              <ElButton
                v-if="isAdopted(item, 'description') || isAdopted(item, 'plan')"
                size="small"
                @click="undo(item)"
              >
                {{ t("module_perf.evaluationAi.undo") }}
              </ElButton>
            </div>
          </div>
        </FaCard>
      </ElTabPane>

      <ElTabPane :label="t('module_perf.evaluationAi.tabEvidence')" name="evidence">
        <div class="mb-3 flex items-center justify-between gap-2">
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.evaluationAi.evidenceHint") }}
          </span>
          <ElButton type="primary" :loading="loading === 'evidence'" @click="loadEvidence">
            {{ t("module_perf.evaluationAi.refreshEvidence") }}
          </ElButton>
        </div>
        <ElAlert
          v-if="evidenceWarnings.length"
          class="mb-3"
          type="warning"
          :closable="false"
          show-icon
          :title="evidenceWarnings.join('；')"
        />
        <ElEmpty
          v-if="!evidence"
          :image-size="60"
          :description="t('module_perf.evaluationAi.evidenceEmpty')"
        />
        <template v-else>
          <div class="mb-3 flex flex-wrap gap-2 text-xs">
            <ElTag type="success" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.confirmed", {
                count: evidence.summary.confirmed ?? 0,
              })
            }}</ElTag>
            <ElTag type="warning" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.pending", {
                count: evidence.summary.pending ?? 0,
              })
            }}</ElTag>
            <ElTag type="danger" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.conflict", {
                count: evidence.summary.conflict ?? 0,
              })
            }}</ElTag>
            <ElTag type="info" size="small">{{
              t("module_perf.evaluationAi.evidenceSummary.none", {
                count: evidence.summary.none ?? 0,
              })
            }}</ElTag>
          </div>
          <FaTable
            disable-row-drag
            empty-height="auto"
            height="auto"
            :data="evidence.rows"
            size="small"
            border
            max-height="360"
          >
            <ElTableColumn
              prop="index_name"
              :label="t('module_perf.evaluationAi.indexName')"
              min-width="160"
              show-overflow-tooltip
            />
            <ElTableColumn :label="t('module_perf.evaluationAi.matchStatus')" width="100">
              <template #default="{ row }">
                <ElTag size="small" :type="evidenceTag(row.match_status)">
                  {{ t(`module_perf.evaluationAi.match.${row.match_status}`) }}
                </ElTag>
              </template>
            </ElTableColumn>
            <ElTableColumn
              :label="t('module_perf.evaluationAi.evidenceCount')"
              width="90"
              align="right"
            >
              <template #default="{ row }">{{ row.evidence.length }}</template>
            </ElTableColumn>
            <ElTableColumn :label="t('module_perf.evaluationAi.missingFields')" min-width="140">
              <template #default="{ row }">{{ row.missing_fields.join("、") || "—" }}</template>
            </ElTableColumn>
            <ElTableColumn type="expand">
              <template #default="{ row }">
                <div class="px-3 pb-2">
                  <div
                    v-for="ref in row.evidence"
                    :key="ref.demand_id"
                    class="mb-2 rounded border border-(--el-border-color-lighter) p-2 text-xs"
                  >
                    <div class="flex flex-wrap items-center gap-2">
                      <b>#{{ ref.demand_id }} {{ ref.demand_content }}</b>
                      <ElTag size="small" type="info">{{
                        t(`module_perf.evaluationAi.evidenceStatus.${ref.status}`, ref.status)
                      }}</ElTag>
                      <ElTag size="small">{{ ref.match_method }}</ElTag>
                    </div>
                    <div class="mt-1 text-(--el-text-color-secondary)">
                      {{ ref.provider_dept_name || "—" }} · {{ ref.data_source || "—" }} ·
                      {{ ref.locator }}
                    </div>
                    <div v-if="ref.match_basis.length" class="mt-1">
                      {{ ref.match_basis.join("；") }}
                    </div>
                  </div>
                  <div v-if="row.quality.length" class="mt-2">
                    <AiRuleList :items="row.quality" compact />
                  </div>
                </div>
              </template>
            </ElTableColumn>
          </FaTable>
        </template>
      </ElTabPane>
    </ElTabs>
  </AgentDockDrawer>
</template>

<script setup lang="ts">
import AgentDockDrawer from "@/components/ai-agent/AgentDockDrawer.vue";
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
import { computed, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import PerfEvaluationAiAPI, {
  type EvaluationAiContext,
  type EvaluationAiItem,
  type EvaluationEvidence,
  type EvaluationSelfDraftItem,
} from "@/api/module_perf/evaluation-ai";

import { suggestionHasUserContent } from "../evaluation-ai";

defineOptions({ name: "PerfEvaluationAiPanel" });

const props = defineProps<{
  modelValue: boolean;
  periodCode: string;
  deptId?: number;
  canApply: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [boolean];
  adopt: [
    payload: {
      targetId: number;
      suggestion: EvaluationSelfDraftItem;
      fields: ("description" | "plan")[];
    },
  ];
  undo: [payload: { targetId: number }];
}>();

const { t } = useI18n();
const tab = ref<"draft" | "evidence">("draft");
const requestFailed = ref(false);
const loading = ref<"" | "context" | "draft" | "evidence" | `one-${number}`>("");
const semantic = ref(false);
const context = ref<EvaluationAiContext | null>(null);
const evidence = ref<EvaluationEvidence | null>(null);
const suggestions = ref<Record<number, EvaluationSelfDraftItem>>({});
const adopted = ref<Record<number, Set<"description" | "plan">>>({});
const warnings = computed(() => context.value?.warnings ?? []);
const evidenceWarnings = computed(() => evidence.value?.warnings ?? []);
const items = computed<EvaluationAiItem[]>(() => context.value?.items ?? []);

const avatarState = computed(() =>
  requestState(!!loading.value, requestFailed.value, !!(context.value || evidence.value))
);

function query() {
  return { period_code: props.periodCode, dept_id: Number(props.deptId) };
}

async function loadBasics() {
  if (!props.deptId) return;
  requestFailed.value = false;
  loading.value = "context";
  try {
    const [contextRes, evidenceRes] = await Promise.all([
      PerfEvaluationAiAPI.context(query()),
      PerfEvaluationAiAPI.evidence(query()),
    ]);
    context.value = contextRes.data.data;
    evidence.value = evidenceRes.data.data;
  } catch {
    requestFailed.value = true;
  } finally {
    loading.value = "";
  }
}

async function loadEvidence() {
  if (!props.deptId) return;
  requestFailed.value = false;
  loading.value = "evidence";
  try {
    evidence.value = (await PerfEvaluationAiAPI.evidence(query())).data.data;
  } catch (error) {
    requestFailed.value = true;
    throw error;
  } finally {
    loading.value = "";
  }
}

async function runDraft(targetIds?: number[]) {
  if (!props.deptId) return;
  requestFailed.value = false;
  loading.value = targetIds?.length === 1 ? `one-${Number(targetIds[0])}` : "draft";
  try {
    const res = await PerfEvaluationAiAPI.selfBatch({
      ...query(),
      target_ids: targetIds ?? [],
      semantic: semantic.value,
      async: false,
    });
    for (const item of res.data.data.items) {
      if (item.contract_target_id != null) {
        suggestions.value[item.contract_target_id] = item;
      }
    }
    if (res.data.data.warnings.length) {
      ElMessage.warning(res.data.data.warnings.join("；"));
    }
  } catch {
    requestFailed.value = true;
  } finally {
    loading.value = "";
  }
}

function adopt(item: EvaluationAiItem, fields: ("description" | "plan")[]) {
  const id = item.contract_target_id;
  if (id == null || !props.canApply) return;
  const suggestion = suggestions.value[id];
  if (!suggestion) return;
  emit("adopt", { targetId: id, suggestion, fields });
  adopted.value[id] = new Set([...(adopted.value[id] ?? []), ...fields]);
}

function undo(item: EvaluationAiItem) {
  const id = item.contract_target_id;
  if (id == null) return;
  emit("undo", { targetId: id });
  adopted.value[id] = new Set();
}

function isAdopted(item: EvaluationAiItem, field: "description" | "plan") {
  const id = item.contract_target_id;
  return id != null && Boolean(adopted.value[id]?.has(field));
}

const EMPTY_SUGGESTION: EvaluationSelfDraftItem = {
  contract_target_id: null,
  index_name: "",
  annual_target: "",
  actual_value: "",
  unit: "",
  weight: "0",
  current_description: "",
  proposed_description: "",
  proposed_plan: "",
  achievement_rate: null,
  difference: null,
  evidence_refs: [],
  evidence_status: "none",
  missing: [],
  checks: [],
  source: "deterministic",
  narrative: "",
};

function suggestionFor(item: EvaluationAiItem): EvaluationSelfDraftItem {
  return suggestions.value[item.contract_target_id ?? -1] ?? EMPTY_SUGGESTION;
}

function hasSuggestion(item: EvaluationAiItem): boolean {
  return item.contract_target_id != null && Boolean(suggestions.value[item.contract_target_id]);
}

function evidenceTag(status: string): "success" | "warning" | "danger" | "info" {
  return status === "confirmed"
    ? "success"
    : status === "pending"
      ? "warning"
      : status === "conflict"
        ? "danger"
        : "info";
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible && !context.value) void loadBasics();
  }
);

watch([() => props.periodCode, () => props.deptId], () => {
  context.value = null;
  evidence.value = null;
  suggestions.value = {};
  adopted.value = {};
  if (props.modelValue) void loadBasics();
});
</script>
