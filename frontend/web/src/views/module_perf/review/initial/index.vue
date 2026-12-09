<!--
  指标初评（P4）：左列表 + 右详情（自评明细 + 初审打分 + 加权公式区）。
  加权口径为 Σ(单项分 × 权重) / Σ权重（自评加权分），与得分评审的 /100 不是同一套公式；
  初审通过后生成的得分评审初始分由后端 `calculate_weighted_score` 直出（看板 §6.3 陷阱 4）。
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
          :placeholder="t('module_perf.initialReview.filterPeriod')"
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
      <template #actions>
        <ElTooltip :content="t('module_perf.initialReview.desc')" placement="top">
          <ElButton
            link
            :icon="QuestionFilled"
            :aria-label="t('module_perf.initialReview.title')"
          />
        </ElTooltip>
        <ElButton :icon="Refresh" :loading="loading" @click="loadData">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
      </template>
    </FaSearchBar>

    <ElSplitter class="mt-3 min-h-0 flex-1">
      <ElSplitterPanel size="360px" :min="300" :max="520">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.initialReview.listTitle") }}</b>
              <ElTag size="small" type="info">{{ groups.length }}</ElTag>
            </div>
          </template>
          <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
            <ElAlert v-if="error" type="error" :closable="false" show-icon>
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <ElButton size="small" type="primary" plain class="mt-2" @click="loadData">{{
                t("module_perf.pageState.retry")
              }}</ElButton>
            </ElAlert>
            <ElEmpty
              v-else-if="!loading && groups.length === 0"
              :image-size="80"
              :description="t('module_perf.initialReview.emptyList')"
            />
            <div v-else class="flex flex-col gap-2 py-2">
              <button
                v-for="group in groups"
                :key="group.dept_id"
                type="button"
                class="w-full rounded-md border px-3 py-2 text-left transition-colors"
                :class="
                  activeDeptId === group.dept_id
                    ? 'border-[var(--el-color-primary)] bg-(--el-color-primary-light-9)'
                    : 'border-(--el-border-color-lighter) hover:bg-(--el-fill-color-light)'
                "
                @click="selectDept(group)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="text-sm font-medium">{{ group.dept_name }}</span>
                  <ElTag size="small" type="warning" effect="plain">{{
                    t("module_perf.initialReview.pending")
                  }}</ElTag>
                </div>
                <div
                  class="mt-1 flex items-center justify-between text-xs text-(--el-text-color-secondary)"
                >
                  <span>{{
                    t("module_perf.initialReview.indexCount", { count: group.items.length })
                  }}</span>
                  <span
                    >{{ t("module_perf.initialReview.weightedScore") }}
                    {{ formatScore(group.weighted_score) }}</span
                  >
                </div>
                <div class="mt-0.5 text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.initialReview.submitTime") }}：{{
                    formatDateTime(group.submit_time)
                  }}
                </div>
              </button>
            </div>
          </ElScrollbar>
        </ElCard>
      </ElSplitterPanel>

      <ElSplitterPanel :min="640">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{
                activeGroup
                  ? `${activeGroup.dept_name} · ${t("module_perf.initialReview.detailTitle")}`
                  : t("module_perf.initialReview.detailTitle")
              }}</b>
              <div class="flex items-center gap-2">
                <ElButton
                  v-if="activeGroup"
                  v-hasPerm="'module_perf:review:query'"
                  :icon="DocumentChecked"
                  plain
                  :loading="reviewLoading"
                  @click="openReview"
                >
                  {{ t("module_perf.evaluationAi.reviewTitle") }}
                </ElButton>
                <ElButton v-if="activeGroup" :icon="Clock" plain @click="openHistory">
                  {{ t("module_perf.initialReview.historyTitle") }}
                </ElButton>
                <ElButton
                  v-if="activeGroup"
                  v-hasPerm="'module_perf:review:reject'"
                  plain
                  type="danger"
                  @click="rejectVisible = true"
                >
                  {{ t("module_perf.initialReview.reject") }}
                </ElButton>
                <ElButton
                  v-if="
                    activeGroup && fieldEditable('initialScore') && fieldEditable('reviewComment')
                  "
                  v-hasPerm="'module_perf:review:approve'"
                  type="primary"
                  :loading="approving"
                  @click="handleApprove"
                >
                  {{ t("module_perf.initialReview.approve") }}
                </ElButton>
              </div>
            </div>
          </template>

          <ElScrollbar v-if="activeGroup" class="min-h-0 flex-1 px-3 pb-3">
            <div
              class="mb-3 flex flex-wrap items-center gap-4 rounded-md bg-(--el-fill-color-light) px-3 py-2 text-xs"
            >
              <span
                >{{ t("module_perf.initialReview.submitTime") }}：{{
                  formatDateTime(activeGroup.submit_time)
                }}</span
              >
              <span
                >{{ t("module_perf.initialReview.period") }}：{{ activeGroup.period_code }}</span
              >
            </div>

            <div class="mb-4">
              <h4 class="mb-2 text-sm font-medium">
                {{ t("module_perf.initialReview.selfEvalTitle") }}
              </h4>
              <ElTable :data="activeGroup.items">
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.initialReview.col.index')"
                  min-width="170"
                />
                <ElTableColumn
                  :label="t('module_perf.initialReview.col.weight')"
                  width="80"
                  align="center"
                >
                  <template #default="{ row }">{{ formatScore(row.weight) }}%</template>
                </ElTableColumn>
                <ElTableColumn :label="t('module_perf.initialReview.progress')" width="130">
                  <template #default="{ row }">{{ progressLabel(row.progress_grade) }}</template>
                </ElTableColumn>
                <ElTableColumn :label="t('module_perf.initialReview.completion')" min-width="220">
                  <template #default="{ row }"
                    ><span class="whitespace-pre-wrap">{{
                      row.completion_description || "—"
                    }}</span></template
                  >
                </ElTableColumn>
                <ElTableColumn :label="t('module_perf.initialReview.plan')" min-width="200">
                  <template #default="{ row }"
                    ><span class="whitespace-pre-wrap">{{
                      row.next_quarter_plan || "—"
                    }}</span></template
                  >
                </ElTableColumn>
              </ElTable>
            </div>

            <div>
              <h4 class="mb-2 text-sm font-medium">
                {{ t("module_perf.initialReview.scoreTitle") }}
              </h4>
              <ElTable :data="activeGroup.items">
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.initialReview.col.index')"
                  min-width="170"
                />
                <ElTableColumn
                  :label="t('module_perf.initialReview.col.weight')"
                  width="80"
                  align="center"
                >
                  <template #default="{ row }">{{ formatScore(row.weight) }}%</template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('initialScore')"
                  :label="t('module_perf.initialReview.col.score')"
                  width="150"
                >
                  <template #default="{ row }">
                    <ElInputNumber
                      v-model="row.review_score"
                      :disabled="!fieldEditable('initialScore')"
                      :min="0"
                      :max="150"
                      :step="1"
                      size="small"
                      controls-position="right"
                      class="w-full"
                    />
                  </template>
                </ElTableColumn>
                <ElTableColumn
                  v-if="fieldVisible('reviewComment')"
                  :label="t('module_perf.initialReview.col.note')"
                  min-width="260"
                >
                  <template #default="{ row }">
                    <ElInput
                      v-model="row.review_note"
                      :disabled="!fieldEditable('reviewComment')"
                      type="textarea"
                      :rows="1"
                      :placeholder="t('module_perf.initialReview.notePlaceholder')"
                    />
                  </template>
                </ElTableColumn>
              </ElTable>
            </div>

            <div
              class="mt-4 rounded-md border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) p-3"
            >
              <div class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.initialReview.formula") }}
              </div>
              <div class="mt-1 text-sm">
                <span v-for="(item, index) in activeGroup.items" :key="item.self_eval_id">
                  {{ index > 0 ? " + " : "" }}{{ formatScore(previewScore(item)) }} ×
                  {{ weightPercent(item) }}%
                </span>
              </div>
              <div class="mt-2 flex items-end justify-between">
                <span class="text-sm font-medium">{{
                  t("module_perf.initialReview.weightedScore")
                }}</span>
                <span class="text-2xl font-bold text-(--el-color-primary)">{{
                  formatScore(weightedPreview)
                }}</span>
              </div>
            </div>
          </ElScrollbar>

          <ElEmpty
            v-else
            :image-size="80"
            :description="t('module_perf.initialReview.emptyDetail')"
          />
        </ElCard>
      </ElSplitterPanel>
    </ElSplitter>

    <PerfEvaluationReviewDialog v-model="reviewVisible" :review="review" :loading="reviewLoading" />

    <ElDialog v-model="rejectVisible" :title="t('module_perf.initialReview.reject')" width="480px">
      <ElInput
        v-model="rejectReason"
        type="textarea"
        :rows="4"
        :placeholder="t('module_perf.initialReview.rejectPlaceholder')"
      />
      <template #footer>
        <ElButton @click="rejectVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="danger"
          :loading="rejecting"
          :disabled="!rejectReason.trim()"
          @click="handleReject"
        >
          {{ t("module_perf.initialReview.confirmReject") }}
        </ElButton>
      </template>
    </ElDialog>

    <FaDrawer
      v-model="historyVisible"
      :title="t('module_perf.initialReview.historyTitle')"
      size="480px"
      @close="historyVisible = false"
    >
      <div v-loading="historyLoading" class="pb-4">
        <ElEmpty
          v-if="!historyLoading && !historyRows.length"
          :image-size="60"
          :description="t('module_perf.initialReview.historyEmpty')"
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
              {{ t("module_perf.initialReview.rejectReason") }}：{{ item.reason }}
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
  name: "ModulePerfInitialReview",
  inheritAttrs: false,
});

import { Clock, DocumentChecked, QuestionFilled, Refresh } from "@element-plus/icons-vue";
import { formatToDateTime } from "@utils";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  type PerfInitialReviewGroup,
  type PerfInitialReviewItem,
  type PerfSelfEvalHistory,
  type ProgressGrade,
} from "@/api/module_perf/review";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import PerfEvaluationReviewDialog from "../components/evaluation-review-dialog.vue";
import PerfEvaluationAiAPI, { type EvaluationReview } from "@/api/module_perf/evaluation-ai";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();

const { periods, loading: optionsLoading, loadOptions, defaultPeriodCode } = useReviewOptions();
const periodCode = ref("");
/** 初始化期间下拉默认值的赋值不应触发二次加载 */
let initialized = false;
/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [{ key: "period", label: "" }]);
const groups = ref<PerfInitialReviewGroup[]>([]);
const activeDeptId = ref<number>();
const loading = ref(false);
const error = ref(false);
const approving = ref(false);
const rejecting = ref(false);
const rejectVisible = ref(false);
const rejectReason = ref("");
const historyVisible = ref(false);
const historyLoading = ref(false);
const historyRows = ref<PerfSelfEvalHistory[]>([]);
const reviewVisible = ref(false);
const reviewLoading = ref(false);
const review = ref<EvaluationReview | null>(null);

const activeGroup = computed(() =>
  groups.value.find((group) => group.dept_id === activeDeptId.value)
);

const PROGRESS_LABELS: Record<ProgressGrade, string> = {
  not_started: t("module_perf.progressGrade.not_started"),
  planning: t("module_perf.progressGrade.planning"),
  mid_execution: t("module_perf.progressGrade.mid_execution"),
  steady_progress: t("module_perf.progressGrade.steady_progress"),
  final_stage: t("module_perf.progressGrade.final_stage"),
  completed: t("module_perf.progressGrade.completed"),
  exceeded: t("module_perf.progressGrade.exceeded"),
};

function progressLabel(grade?: string) {
  return PROGRESS_LABELS[grade as ProgressGrade] ?? grade ?? "—";
}

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

function formatScore(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(2) : "0.00";
}

function previewScore(item: PerfInitialReviewItem) {
  return Number(item.review_score ?? 0);
}

function weightPercent(item: PerfInitialReviewItem) {
  const total = (activeGroup.value?.items ?? []).reduce(
    (sum, row) => sum + Number(row.weight ?? 0),
    0
  );
  if (total <= 0) return "0.0";
  return ((Number(item.weight ?? 0) / total) * 100).toFixed(1);
}

/** 与页面公式一致：Σ(单项分 × 权重) / Σ权重 */
const weightedPreview = computed(() => {
  const items = activeGroup.value?.items ?? [];
  const totalWeight = items.reduce((sum, item) => sum + Number(item.weight ?? 0), 0);
  if (totalWeight <= 0) return 0;
  return (
    items.reduce((sum, item) => sum + previewScore(item) * Number(item.weight ?? 0), 0) /
    totalWeight
  );
});

function selectDept(group: PerfInitialReviewGroup) {
  activeDeptId.value = group.dept_id;
  rejectReason.value = "";
  review.value = null;
}

async function openReview() {
  const group = activeGroup.value;
  if (!group || reviewLoading.value) return;
  reviewVisible.value = true;
  reviewLoading.value = true;
  try {
    const res = await PerfEvaluationAiAPI.review({
      period_code: group.period_code,
      dept_id: group.dept_id,
      semantic: false,
    });
    review.value = res.data.data;
  } catch {
    review.value = null;
  } finally {
    reviewLoading.value = false;
  }
}

function historyTagType(action: string) {
  return (
    (
      {
        save: "info",
        submit: "primary",
        launch: "warning",
        approve: "success",
        reject: "danger",
      } as Record<string, "info" | "primary" | "warning" | "success" | "danger">
    )[action] ?? "info"
  );
}

async function openHistory() {
  const group = activeGroup.value;
  if (!group) return;
  historyVisible.value = true;
  historyLoading.value = true;
  try {
    const res = await PerfReviewAPI.listSelfEvaluationHistory({
      period_code: group.period_code,
      dept_id: group.dept_id,
    });
    historyRows.value = res.data.data ?? [];
  } finally {
    historyLoading.value = false;
  }
}

/** 请求序号：快速切换周期时，只允许最新一轮响应落到页面 */
let loadSeq = 0;

async function loadData() {
  if (!periodCode.value) return;
  const seq = ++loadSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listInitialReview({ period_code: periodCode.value });
    if (seq !== loadSeq) return;
    groups.value = res.data.data ?? [];
    if (!groups.value.some((group) => group.dept_id === activeDeptId.value)) {
      activeDeptId.value = groups.value[0]?.dept_id;
    }
  } catch {
    if (seq === loadSeq) error.value = true;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function handleApprove() {
  const group = activeGroup.value;
  if (!group || approving.value) return;
  try {
    await confirmAction(t("module_perf.initialReview.approveConfirm", { dept: group.dept_name }));
  } catch {
    return;
  }
  approving.value = true;
  try {
    await PerfReviewAPI.approveInitialReview({
      dept_id: group.dept_id,
      period_code: group.period_code,
      scores: group.items.map((item) => ({
        contract_target_id: item.contract_target_id ?? null,
        index_name: item.index_name,
        review_score: Number(item.review_score ?? 0),
        review_note: item.review_note ?? "",
      })),
    });
    ElMessage.success(t("module_perf.initialReview.approveSuccess"));
    await loadData();
  } finally {
    approving.value = false;
  }
}

async function handleReject() {
  const group = activeGroup.value;
  if (!group || rejecting.value || !rejectReason.value.trim()) return;
  rejecting.value = true;
  try {
    await PerfReviewAPI.rejectInitialReview({
      dept_id: group.dept_id,
      period_code: group.period_code,
      reason: rejectReason.value.trim(),
    });
    ElMessage.success(t("module_perf.initialReview.rejectSuccess"));
    rejectVisible.value = false;
    rejectReason.value = "";
    await loadData();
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
  await loadData();
});

watch(periodCode, () => {
  if (initialized) void loadData();
});
</script>
