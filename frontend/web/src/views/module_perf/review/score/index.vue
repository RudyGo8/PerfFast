<!--
  得分评审（P4）：左列表 + 右详情：指标细项校正 + EMT/团队/AI/CEO 四类总体调整，最终分由后端直出。
  基础加权分口径：Σ((基础分+细项校正) × 权重) / 100，权重合计为 0 返回 0（妙搭 calculateWeightedScore）。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      :items="searchItems"
      :span="4"
      :show-search="false"
      :show-reset="false"
      class="shrink-0"
    >
      <template #period>
        <ElSelect
          v-model="periodCode"
          class="w-full"
          :placeholder="t('module_perf.scoreReview.filterPeriod')"
          :loading="optionsLoading"
        >
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="item.name || item.period_code"
            :value="item.period_code"
          />
        </ElSelect>
      </template>
      <template #stage>
        <ElSelect
          v-model="stageFilter"
          class="w-full"
          :placeholder="t('module_perf.scoreReview.filterStage')"
        >
          <ElOption
            v-for="item in STAGE_OPTIONS"
            :key="item.value"
            :label="t(item.labelKey)"
            :value="item.value"
          />
        </ElSelect>
      </template>
      <template #keyword>
        <ElInput
          v-model="keyword"
          class="w-full"
          clearable
          :placeholder="t('module_perf.scoreReview.searchPlaceholder')"
        />
      </template>
      <template #actions>
        <ElTooltip :content="t('module_perf.scoreReview.desc')" placement="top">
          <ElButton link :icon="QuestionFilled" :aria-label="t('module_perf.scoreReview.title')" />
        </ElTooltip>
        <ElButton :icon="Refresh" :loading="loading" @click="fetchList">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
      </template>
    </FaSearchBar>

    <ElSplitter class="mt-3 min-h-0 flex-1">
      <ElSplitterPanel size="340px" :min="280" :max="480">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex items-center justify-between gap-2">
              <b>{{ t("module_perf.scoreReview.listTitle") }}</b>
              <ElTag size="small" type="info">{{ list.length }}</ElTag>
            </div>
          </template>
          <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
            <ElAlert v-if="error" type="error" :closable="false" show-icon>
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <ElButton size="small" type="primary" plain class="mt-2" @click="fetchList">{{
                t("module_perf.pageState.retry")
              }}</ElButton>
            </ElAlert>
            <ElEmpty
              v-else-if="!loading && list.length === 0"
              :image-size="80"
              :description="t('module_perf.scoreReview.emptyList')"
            />
            <div v-else class="flex flex-col gap-2 py-2">
              <button
                v-for="item in list"
                :key="item.id"
                type="button"
                class="w-full rounded-md border px-3 py-2 text-left transition-colors"
                :class="
                  activeId === item.id
                    ? 'border-[var(--el-color-primary)] bg-(--el-color-primary-light-9)'
                    : 'border-(--el-border-color-lighter) hover:bg-(--el-fill-color-light)'
                "
                @click="selectItem(item)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-sm font-medium">{{ item.dept_name }}</span>
                  <ElTag size="small" :type="stageTagType(item.status)" effect="plain">{{
                    t(STATUS_KEYS[item.status ?? "pending_emt"])
                  }}</ElTag>
                </div>
                <div
                  class="mt-1 flex items-center justify-between text-xs text-(--el-text-color-secondary)"
                >
                  <span>{{ item.period_code }}</span>
                  <span
                    >{{ t("module_perf.scoreReview.finalScore") }}
                    <b class="text-(--el-color-primary)">{{
                      formatScore(item.final_score)
                    }}</b></span
                  >
                </div>
              </button>
            </div>
          </ElScrollbar>
        </ElCard>
      </ElSplitterPanel>

      <ElSplitterPanel :min="700">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{
                detail
                  ? `${detail.dept_name} · ${t("module_perf.scoreReview.detailTitle")}`
                  : t("module_perf.scoreReview.detailTitle")
              }}</b>
              <div class="flex items-center gap-2">
                <ElButton
                  v-if="detail"
                  v-hasPerm="'module_perf:review:query'"
                  :icon="DataAnalysis"
                  plain
                  @click="briefVisible = true"
                >
                  {{ t("module_perf.evaluationAi.briefOpen") }}
                </ElButton>
                <ElButton v-if="detail" :icon="Clock" plain @click="openHistory">
                  {{ t("module_perf.scoreReview.historyTitle") }}
                </ElButton>
                <ElButton
                  v-if="canReject"
                  v-hasPerm="'module_perf:review:reject'"
                  plain
                  type="danger"
                  @click="rejectVisible = true"
                >
                  {{ t("module_perf.scoreReview.reject") }}
                </ElButton>
                <ElButton
                  v-if="canSave"
                  v-hasPerm="'module_perf:review:edit'"
                  plain
                  type="primary"
                  :loading="saving"
                  @click="handleSave"
                >
                  {{ t("module_perf.scoreReview.save") }}
                </ElButton>
                <ElButton
                  v-if="canApprove"
                  v-hasPerm="'module_perf:review:approve'"
                  type="primary"
                  :loading="approving"
                  @click="handleApprove"
                >
                  {{ t("module_perf.scoreReview.approve") }}
                </ElButton>
              </div>
            </div>
          </template>

          <ElScrollbar v-if="detail" class="min-h-0 flex-1 px-3 pb-3">
            <div
              class="mb-3 grid grid-cols-2 gap-3 rounded-md bg-(--el-fill-color-light) px-3 py-2 text-xs md:grid-cols-4"
            >
              <span>{{ t("module_perf.scoreReview.detailDept") }}：{{ detail.dept_name }}</span>
              <span>{{ t("module_perf.scoreReview.detailPeriod") }}：{{ detail.period_code }}</span>
              <span
                >{{ t("module_perf.scoreReview.detailStage") }}：{{
                  t(STAGE_KEYS[detail.review_stage ?? "emt"] ?? "")
                }}</span
              >
              <span
                >{{ t("module_perf.scoreReview.detailStatus") }}：{{
                  t(STATUS_KEYS[detail.status ?? "pending_emt"])
                }}</span
              >
            </div>

            <div v-if="detail.adjustment_reason" class="mb-3">
              <ElAlert
                type="error"
                :closable="false"
                show-icon
                :title="t('module_perf.scoreReview.rejectReason')"
              >
                {{ detail.adjustment_reason }}
              </ElAlert>
            </div>

            <div class="mb-4">
              <h4 class="mb-2 text-sm font-medium">
                {{ t("module_perf.scoreReview.indicatorTitle") }}
              </h4>
              <ElTable :data="indicators">
                <ElTableColumn
                  prop="name"
                  v-if="fieldVisible('indexName')"
                  :label="t('module_perf.scoreReview.col.indicator')"
                  min-width="170"
                />
                <ElTableColumn
                  prop="type"
                  :label="t('module_perf.scoreReview.col.type')"
                  width="100"
                />
                <ElTableColumn
                  :label="t('module_perf.scoreReview.col.weight')"
                  width="80"
                  align="center"
                >
                  <template #default="{ row }">{{ formatScore(row.weight) }}%</template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('initialScore')"
                  :label="t('module_perf.scoreReview.col.baseScore')"
                  width="90"
                  align="center"
                >
                  <template #default="{ row }">{{ formatScore(row.base_score) }}</template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('finalScore')"
                  :label="t('module_perf.scoreReview.col.adjustScore')"
                  width="130"
                >
                  <template #default="{ row }">
                    <ElInputNumber
                      v-model="row.adjust_score"
                      :min="-100"
                      :max="100"
                      :step="1"
                      :precision="2"
                      size="small"
                      controls-position="right"
                      :disabled="!canEditIndicator"
                      class="w-full"
                    />
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('reviewComment')"
                  :label="t('module_perf.scoreReview.col.adjustReason')"
                  min-width="200"
                >
                  <template #default="{ row }">
                    <ElInput
                      v-model="row.adjust_reason"
                      type="textarea"
                      :rows="1"
                      :disabled="!canEditIndicator"
                      :placeholder="t('module_perf.scoreReview.col.adjustReason')"
                    />
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('finalScore')"
                  :label="t('module_perf.scoreReview.col.adjustedScore')"
                  width="120"
                  align="center"
                >
                  <template #default="{ row }">{{
                    formatScore(Number(row.base_score ?? 0) + Number(row.adjust_score ?? 0))
                  }}</template>
                </ElTableColumn>
              </ElTable>
            </div>

            <div class="mb-4">
              <h4 class="mb-2 text-sm font-medium">
                {{ t("module_perf.scoreReview.adjustTitle") }}
              </h4>
              <div class="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div
                  v-for="card in ADJUST_CARDS"
                  :key="card.key"
                  class="rounded-md border border-(--el-border-color-lighter) bg-white p-3"
                >
                  <div class="mb-2 text-sm font-medium">{{ t(card.labelKey) }}</div>
                  <div class="flex items-center gap-2">
                    <ElInputNumber
                      v-model="adjustForm[card.key].value"
                      :step="0.5"
                      :precision="2"
                      size="small"
                      controls-position="right"
                      :disabled="!card.editable()"
                      style="width: 128px"
                    />
                    <ElInput
                      v-model="adjustForm[card.key].reason"
                      size="small"
                      :disabled="!card.editable()"
                      :placeholder="t('module_perf.scoreReview.adjustReasonPlaceholder')"
                    />
                  </div>
                </div>
              </div>
            </div>

            <div
              class="rounded-md border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) p-4"
            >
              <div class="flex items-center justify-between">
                <div>
                  <div class="text-xs text-(--el-text-color-secondary)">
                    {{ t("module_perf.scoreReview.detailFinal") }}
                  </div>
                  <div class="mt-1 text-3xl font-bold text-(--el-color-primary)">
                    {{ formatScore(finalScore) }}
                  </div>
                </div>
                <div class="text-right text-xs text-(--el-text-color-secondary)">
                  <div>
                    {{ t("module_perf.scoreReview.emtReviewer") }}：{{
                      detail.emt_reviewer_name || "—"
                    }}
                  </div>
                  <div class="mt-1">
                    {{ t("module_perf.scoreReview.cooReviewer") }}：{{
                      detail.coo_reviewer_name || "—"
                    }}
                  </div>
                </div>
              </div>
              <div class="mt-3 space-y-1 rounded-md bg-white p-3 text-xs">
                <div>
                  {{ t("module_perf.scoreReview.formulaBase") }}：{{
                    formatScore(baseOnlyWeighted)
                  }}
                </div>
                <div>
                  {{ t("module_perf.scoreReview.formulaIndicator") }}：{{
                    signed(indicatorAdjustTotal)
                  }}
                </div>
                <div>
                  {{ t("module_perf.scoreReview.formulaEmt") }}：{{ signed(adjustForm.emt.value) }}
                </div>
                <div>
                  {{ t("module_perf.scoreReview.formulaTeam") }}：{{
                    signed(adjustForm.team.value)
                  }}
                </div>
                <div>
                  {{ t("module_perf.scoreReview.formulaAi") }}：{{ signed(adjustForm.ai.value) }}
                </div>
                <div>
                  {{ t("module_perf.scoreReview.formulaCeo") }}：{{ signed(adjustForm.ceo.value) }}
                </div>
                <div
                  class="border-t border-dashed border-(--el-border-color) pt-1 font-semibold text-(--el-color-primary)"
                >
                  {{ t("module_perf.scoreReview.formulaFinal") }}：{{ formatScore(finalScore) }}
                </div>
              </div>
            </div>
          </ElScrollbar>

          <ElEmpty
            v-else
            :image-size="80"
            :description="t('module_perf.scoreReview.emptyDetail')"
          />
        </ElCard>
      </ElSplitterPanel>
    </ElSplitter>

    <PerfEvaluationBrief
      v-model="briefVisible"
      :period-code="periodCode"
      :dept-id="detail?.dept_id"
    />

    <ElDialog v-model="rejectVisible" :title="t('module_perf.scoreReview.reject')" width="480px">
      <ElInput
        v-model="rejectReason"
        type="textarea"
        :rows="4"
        :placeholder="t('module_perf.scoreReview.rejectPlaceholder')"
      />
      <template #footer>
        <ElButton @click="rejectVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="danger"
          :loading="rejecting"
          :disabled="!rejectReason.trim()"
          @click="handleReject"
          >{{ t("module_perf.scoreReview.confirmReject") }}</ElButton
        >
      </template>
    </ElDialog>

    <FaDrawer
      v-model="historyVisible"
      :title="t('module_perf.scoreReview.historyTitle')"
      size="480px"
      @close="historyVisible = false"
    >
      <div v-loading="historyLoading" class="pb-4">
        <ElEmpty
          v-if="!historyLoading && !historyRows.length"
          :image-size="60"
          :description="t('module_perf.scoreReview.historyEmpty')"
        />
        <ElTimeline v-else>
          <ElTimelineItem
            v-for="(item, index) in historyRows"
            :key="`${item.operated_time}-${index}`"
            :timestamp="item.operated_time"
            placement="top"
          >
            <div class="flex flex-wrap items-center gap-2">
              <ElTag size="small" :type="historyTagType(item.action)">{{
                item.action_label
              }}</ElTag>
              <span class="text-sm">{{ item.operator_name || "—" }}</span>
            </div>
            <div class="mt-1 text-sm text-(--el-text-color-regular)">{{ item.summary }}</div>
            <div v-if="item.reason" class="mt-1 text-sm text-(--el-color-danger)">
              {{ t("module_perf.scoreReview.rejectReason") }}：{{ item.reason }}
            </div>
          </ElTimelineItem>
        </ElTimeline>
      </div>
    </FaDrawer>
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("score_review");

defineOptions({
  name: "ModulePerfScoreReview",
  inheritAttrs: false,
});

import { Clock, DataAnalysis, QuestionFilled, Refresh } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { useUserStore } from "@stores";
import PerfReviewAPI, {
  type PerfScoreAdjustPair,
  type PerfScoreReviewIndicator,
  type PerfScoreReviewItem,
  type PerfSelfEvalHistory,
  type ScoreReviewStatus,
} from "@/api/module_perf/review";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import PerfEvaluationBrief from "../components/evaluation-brief.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const userStore = useUserStore();
/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: "" },
  { key: "stage", label: "" },
  { key: "keyword", label: "" },
]);

const STATUS_KEYS: Record<ScoreReviewStatus, string> = {
  pending_emt: "module_perf.scoreReview.stage.pending_emt",
  pending_coo: "module_perf.scoreReview.stage.pending_coo",
  finalized: "module_perf.scoreReview.stage.finalized",
  rejected: "module_perf.scoreReview.stage.rejected",
};

const STAGE_KEYS: Record<string, string> = {
  emt: "module_perf.scoreReview.emtStage",
  coo: "module_perf.scoreReview.cooStage",
  finalized: "module_perf.scoreReview.finalizedStage",
};

const STAGE_OPTIONS = [
  { value: "", labelKey: "module_perf.scoreReview.stageAll" },
  { value: "pending_emt", labelKey: "module_perf.scoreReview.stage.pending_emt" },
  { value: "pending_coo", labelKey: "module_perf.scoreReview.stage.pending_coo" },
  { value: "finalized", labelKey: "module_perf.scoreReview.stage.finalized" },
  { value: "rejected", labelKey: "module_perf.scoreReview.stage.rejected" },
];

const { periods, loading: optionsLoading, loadOptions, defaultPeriodCode } = useReviewOptions();
const periodCode = ref("");
/** 初始化期间下拉默认值的赋值不应触发二次加载 */
let initialized = false;
const stageFilter = ref("");
const keyword = ref("");
const list = ref<PerfScoreReviewItem[]>([]);
const activeId = ref<number>();
const loading = ref(false);
const error = ref(false);

const detail = ref<PerfScoreReviewItem>();
const indicators = ref<PerfScoreReviewIndicator[]>([]);
const adjustForm = reactive<Record<"emt" | "team" | "ai" | "ceo", PerfScoreAdjustPair>>({
  emt: { value: 0, reason: "" },
  team: { value: 0, reason: "" },
  ai: { value: 0, reason: "" },
  ceo: { value: 0, reason: "" },
});
const saving = ref(false);
const approving = ref(false);
const rejecting = ref(false);
const rejectVisible = ref(false);
const rejectReason = ref("");
const historyVisible = ref(false);
const historyLoading = ref(false);
const historyRows = ref<PerfSelfEvalHistory[]>([]);
const briefVisible = ref(false);

const roleCodes = computed(() =>
  (userStore.basicInfo.roles ?? []).map((role) => String(role.code ?? ""))
);
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const canWriteFields = computed(() =>
  ["indexName", "initialScore", "finalScore", "reviewComment"].every(fieldEditable)
);
const isEmt = computed(() => roleCodes.value.includes("emt"));
const isCoo = computed(() => roleCodes.value.includes("coo"));

const isStageOwner = computed(() =>
  detail.value?.review_stage === "emt"
    ? isAdmin.value || isEmt.value
    : detail.value?.review_stage === "coo"
      ? isAdmin.value || isCoo.value
      : false
);
// 方案 §4.7.2：EMT 与 COO 两轮都可做分数校正，逐项校正沿用同一写权限。
const canEditIndicator = computed(() => canWriteFields.value && isStageOwner.value);
const canEditEmtTeamAi = computed(
  () =>
    canWriteFields.value && detail.value?.review_stage === "emt" && (isAdmin.value || isEmt.value)
);
const canEditCeo = computed(
  () =>
    canWriteFields.value && detail.value?.review_stage === "coo" && (isAdmin.value || isCoo.value)
);
const canSave = computed(
  () => canEditIndicator.value || canEditEmtTeamAi.value || canEditCeo.value
);
const canApprove = computed(
  () =>
    (detail.value?.review_stage === "emt" && (isAdmin.value || isEmt.value)) ||
    (detail.value?.review_stage === "coo" && (isAdmin.value || isCoo.value))
);
const canReject = computed(() => canApprove.value);

const ADJUST_CARDS = [
  {
    key: "emt" as const,
    labelKey: "module_perf.scoreReview.adjust.emt",
    editable: () => canEditEmtTeamAi.value,
  },
  {
    key: "team" as const,
    labelKey: "module_perf.scoreReview.adjust.team",
    editable: () => canEditEmtTeamAi.value,
  },
  {
    key: "ai" as const,
    labelKey: "module_perf.scoreReview.adjust.ai",
    editable: () => canEditEmtTeamAi.value,
  },
  {
    key: "ceo" as const,
    labelKey: "module_perf.scoreReview.adjust.ceo",
    editable: () => canEditCeo.value,
  },
];

const baseOnlyWeighted = computed(() =>
  Number(
    (
      indicators.value.reduce(
        (sum, item) => sum + Number(item.base_score ?? 0) * Number(item.weight ?? 0),
        0
      ) / 100
    ).toFixed(2)
  )
);
const indicatorAdjustTotal = computed(() =>
  Number(
    (
      indicators.value.reduce(
        (sum, item) => sum + Number(item.adjust_score ?? 0) * Number(item.weight ?? 0),
        0
      ) / 100
    ).toFixed(2)
  )
);
const baseWeighted = computed(() =>
  Number((baseOnlyWeighted.value + indicatorAdjustTotal.value).toFixed(2))
);
const finalScore = computed(() =>
  Number(
    (
      baseWeighted.value +
      adjustForm.emt.value +
      adjustForm.team.value +
      adjustForm.ai.value +
      adjustForm.ceo.value
    ).toFixed(2)
  )
);

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function signed(value: number) {
  return `${value >= 0 ? "+" : ""}${formatScore(value)}`;
}

function stageTagType(status?: string) {
  return status === "finalized"
    ? "success"
    : status === "rejected"
      ? "danger"
      : status === "pending_coo"
        ? "warning"
        : "primary";
}

/** 方案 §4.7.2：逐项校正与四项总体调整只要非 0 就必须填写依据（后端同样校验）。 */
function validateReasons() {
  const missingItem = indicators.value.find(
    (item) => Number(item.adjust_score ?? 0) !== 0 && !String(item.adjust_reason ?? "").trim()
  );
  if (missingItem) {
    ElMessage.warning(
      t("module_perf.scoreReview.reasonRequired", { name: missingItem.name ?? "" })
    );
    return false;
  }
  const missingTotal = ADJUST_CARDS.find(
    (card) => Number(adjustForm[card.key].value ?? 0) !== 0 && !adjustForm[card.key].reason.trim()
  );
  if (missingTotal) {
    ElMessage.warning(
      t("module_perf.scoreReview.totalReasonRequired", { label: t(missingTotal.labelKey) })
    );
    return false;
  }
  return true;
}

function historyTagType(action: string) {
  return (
    (
      {
        adjust: "primary",
        approve: "success",
        reject: "danger",
      } as Record<string, "primary" | "success" | "danger">
    )[action] ?? "info"
  );
}

async function openHistory() {
  if (!detail.value?.id) return;
  historyVisible.value = true;
  historyLoading.value = true;
  try {
    const res = await PerfReviewAPI.historyScoreReview(detail.value.id);
    historyRows.value = res.data.data ?? [];
  } finally {
    historyLoading.value = false;
  }
}

function fillDetail(item: PerfScoreReviewItem) {
  detail.value = item;
  indicators.value = (item.indicator_details ?? []).map((row) => ({ ...row }));
  adjustForm.emt = { ...(item.emt_adjust ?? { value: 0, reason: "" }) };
  adjustForm.team = { ...(item.team_adjust ?? { value: 0, reason: "" }) };
  adjustForm.ai = { ...(item.ai_adjust ?? { value: 0, reason: "" }) };
  adjustForm.ceo = { ...(item.ceo_adjust ?? { value: 0, reason: "" }) };
}

/** 请求序号：快速切换周期/阶段/关键词时，列表与详情都只认最新一轮 */
let listSeq = 0;
let detailSeq = 0;

async function fetchList() {
  if (!periodCode.value) return;
  const seq = ++listSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listScoreReview({
      page_no: 1,
      page_size: 100,
      period_code: periodCode.value,
      stage: stageFilter.value || undefined,
      keyword: keyword.value || undefined,
    });
    if (seq !== listSeq) return;
    list.value = res.data.data?.items ?? [];
    if (!list.value.some((item) => item.id === activeId.value)) {
      activeId.value = list.value[0]?.id;
      if (activeId.value) await selectItem(list.value[0]!);
      else detail.value = undefined;
    }
  } catch {
    if (seq === listSeq) error.value = true;
  } finally {
    if (seq === listSeq) loading.value = false;
  }
}

async function selectItem(item: PerfScoreReviewItem) {
  if (!item.id) return;
  const seq = ++detailSeq;
  activeId.value = item.id;
  const res = await PerfReviewAPI.detailScoreReview(item.id);
  if (seq === detailSeq) fillDetail(res.data.data);
}

async function handleSave() {
  if (!detail.value?.id || saving.value) return;
  if (!validateReasons()) return;
  saving.value = true;
  try {
    const res = await PerfReviewAPI.saveScoreReview(detail.value.id, {
      indicator_details: indicators.value,
      emt_adjust: adjustForm.emt,
      team_adjust: adjustForm.team,
      ai_adjust: adjustForm.ai,
      ceo_adjust: adjustForm.ceo,
    });
    fillDetail(res.data.data);
    ElMessage.success(t("module_perf.scoreReview.saveSuccess"));
    await fetchList();
  } finally {
    saving.value = false;
  }
}

async function handleApprove() {
  if (!detail.value?.id || approving.value) return;
  try {
    await confirmAction(
      t("module_perf.scoreReview.approveConfirm", { dept: detail.value.dept_name ?? "" })
    );
  } catch {
    return;
  }
  approving.value = true;
  try {
    const res = await PerfReviewAPI.approveScoreReview(detail.value.id);
    fillDetail(res.data.data);
    ElMessage.success(t("module_perf.scoreReview.approveSuccess"));
    await fetchList();
  } finally {
    approving.value = false;
  }
}

async function handleReject() {
  if (!detail.value?.id || rejecting.value || !rejectReason.value.trim()) return;
  rejecting.value = true;
  try {
    const res = await PerfReviewAPI.rejectScoreReview(detail.value.id, rejectReason.value.trim());
    fillDetail(res.data.data);
    ElMessage.success(t("module_perf.scoreReview.rejectSuccess"));
    rejectVisible.value = false;
    rejectReason.value = "";
    await fetchList();
  } finally {
    rejecting.value = false;
  }
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await nextTick();
  initialized = true;
  await fetchList();
});

watch([periodCode, stageFilter], () => {
  if (initialized) void fetchList();
});
let keywordTimer: ReturnType<typeof setTimeout> | undefined;
watch(keyword, () => {
  if (keywordTimer) clearTimeout(keywordTimer);
  keywordTimer = setTimeout(() => void fetchList(), 300);
});
</script>
