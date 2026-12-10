<!--
  合约自评（P7.2）：按指标类别分组录入实际完成值 / 完成说明 / 附件 / 进度评价 / 下季度计划。
  - 指标名称、目标、权重、赋分上限来自 P5 签约快照，只读；
  - 初审/校准结果只读回显，事实来源是得分评审；
  - P6 数据合集证据按指标 UUID/名称挂到行上，点「证据」查看；
  - 财务/人力BP 只能写本角色指标类型，辅助编辑者可代填但不能提交。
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
          :placeholder="t('module_perf.selfEvaluation.filterPeriod')"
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
      <template #dept>
        <ElSelect
          v-model="deptId"
          class="w-full"
          :placeholder="t('module_perf.selfEvaluation.filterDept')"
          :loading="optionsLoading"
        >
          <ElOption v-for="item in depts" :key="item.id" :label="item.name" :value="item.id" />
        </ElSelect>
      </template>
      <template #actions>
        <ElTooltip :content="t('module_perf.selfEvaluation.desc')" placement="top">
          <ElButton
            link
            :icon="QuestionFilled"
            :aria-label="t('module_perf.selfEvaluation.title')"
          />
        </ElTooltip>
        <ElButton :icon="Refresh" :loading="loading" @click="loadData">{{
          t("module_perf.pageState.refresh")
        }}</ElButton>
        <ElButton
          v-if="data?.dept_id"
          v-hasPerm="'module_perf:review:query'"
          :icon="MagicStick"
          plain
          @click="aiVisible = true"
        >
          {{ t("module_perf.evaluationAi.open") }}
        </ElButton>
        <ElButton :icon="Clock" plain :disabled="!data?.dept_id" @click="openHistory">
          {{ t("module_perf.selfEvaluation.historyTitle") }}
        </ElButton>
        <ElButton
          v-if="editable && canSubmit"
          v-hasPerm="'module_perf:review:save'"
          type="primary"
          plain
          :loading="saving"
          :disabled="writableItems.length === 0"
          @click="handleSave"
        >
          {{ t("module_perf.selfEvaluation.saveDraft") }}
        </ElButton>
        <ElButton
          v-if="editable && canSubmit"
          v-hasPerm="'module_perf:review:submit'"
          type="primary"
          :loading="submitting"
          :disabled="writableItems.length === 0"
          @click="handleSubmit"
        >
          {{ t("module_perf.selfEvaluation.submit") }}
        </ElButton>
        <ElButton
          v-if="canLaunch"
          v-hasPerm="'module_perf:review:launch'"
          type="warning"
          :loading="launching"
          @click="handleLaunch"
        >
          {{ t("module_perf.selfEvaluation.launchReview") }}
        </ElButton>
      </template>
    </FaSearchBar>

    <ElCard class="fa-table-card">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div class="flex flex-wrap items-center gap-2">
            <b>{{ data?.dept_name || "—" }} · {{ t("module_perf.selfEvaluation.groupTitle") }}</b>
            <ElTag
              v-if="overallStatus"
              size="small"
              effect="plain"
              :type="statusTagType(overallStatus)"
            >
              {{ t(SELF_EVAL_STATUS_KEYS[overallStatus]) }}
            </ElTag>
          </div>
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ data?.period_code || "—" }} ·
            {{ t("module_perf.selfEvaluation.groupCount", { count: itemCount }) }}
          </span>
        </div>
      </template>

      <ElScrollbar v-loading="loading" class="min-h-0 flex-1 px-3 pb-3">
        <ElAlert
          v-if="!evaluationLaunched && !error"
          class="mx-1 mt-1 shrink-0"
          type="warning"
          :closable="false"
          show-icon
        >
          <template #title>{{ t("module_perf.selfEvaluation.notLaunchedTitle") }}</template>
          <div class="text-xs">{{ t("module_perf.selfEvaluation.notLaunchedHint") }}</div>
        </ElAlert>
        <ElAlert v-if="error" type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ t("module_perf.pageState.errorDesc") }}</span>
            <ElButton size="small" type="primary" plain @click="loadData">{{
              t("module_perf.pageState.retry")
            }}</ElButton>
          </div>
        </ElAlert>

        <ElAlert
          v-else-if="overallStatus === 'rejected' && rejectReason"
          type="error"
          :closable="false"
          show-icon
          class="mt-1"
        >
          <template #title>{{ t("module_perf.selfEvaluation.rejectReason") }}</template>
          {{ rejectReason }}
        </ElAlert>

        <ElAlert
          v-else-if="data && !editable && itemCount > 0"
          type="info"
          :closable="false"
          show-icon
          class="mt-1"
        >
          <template #title>{{
            t("module_perf.selfEvaluation.readonly", {
              status: t(
                SELF_EVAL_STATUS_KEYS[overallStatus as SelfEvalStatus] ??
                  "module_perf.reviewStatus.draft"
              ),
            })
          }}</template>
        </ElAlert>

        <ElEmpty
          v-if="!loading && !error && itemCount === 0"
          :image-size="80"
          :description="t('module_perf.selfEvaluation.empty')"
        />

        <div v-else class="flex flex-col gap-3 pt-2">
          <div
            v-for="group in groups"
            :key="group.category"
            class="rounded-md border border-(--el-border-color-lighter)"
          >
            <div
              class="flex flex-wrap items-center justify-between gap-2 rounded-t-md bg-(--el-fill-color-light) px-3 py-1.5"
            >
              <span class="text-sm font-medium">{{
                group.category || t("module_perf.selfEvaluation.groupPlaceholder")
              }}</span>
              <span class="text-xs text-(--el-text-color-secondary)"
                >{{ group.items.length }} 项</span
              >
            </div>
            <ElTable :data="group.items" class="w-full">
              <ElTableColumn
                v-if="fieldVisible('indexName')"
                prop="index_name"
                :label="t('module_perf.selfEvaluation.col.index')"
                min-width="200"
                fixed
              />
              <ElTableColumn
                prop="annual_target"
                :label="t('module_perf.selfEvaluation.col.target')"
                min-width="150"
                align="right"
                show-overflow-tooltip
              />
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.weight')"
                width="90"
                align="right"
              >
                <template #default="{ row }">{{ formatNumber(row.weight) }}%</template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.cap')"
                width="90"
                align="right"
              >
                <template #default="{ row }">{{ formatNumber(row.cap_score) }}</template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('actualValue')"
                :label="t('module_perf.selfEvaluation.col.actualValue')"
                min-width="190"
              >
                <template #default="{ row }">
                  <ElInput
                    v-if="editable && rowWritable(row) && fieldEditable('actualValue')"
                    v-model="row.actual_value"
                    type="textarea"
                    :rows="1"
                    autosize
                    :placeholder="t('module_perf.selfEvaluation.actualValuePlaceholder')"
                  />
                  <span v-else class="whitespace-pre-wrap">{{ row.actual_value || "—" }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('progressGrade')"
                :label="t('module_perf.selfEvaluation.col.progress')"
                width="150"
              >
                <template #default="{ row }">
                  <ElSelect
                    v-if="editable && rowWritable(row) && fieldEditable('progressGrade')"
                    v-model="row.progress_grade"
                    size="small"
                    class="w-full"
                  >
                    <ElOption
                      v-for="opt in PROGRESS_GRADE_OPTIONS"
                      :key="opt.value"
                      :label="`${opt.label}（${opt.range}）`"
                      :value="opt.value"
                    />
                  </ElSelect>
                  <span v-else>{{ progressLabel(row.progress_grade) }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('selfEvalDesc')"
                :label="t('module_perf.selfEvaluation.col.completion')"
                min-width="240"
              >
                <template #default="{ row }">
                  <ElInput
                    v-if="editable && rowWritable(row) && fieldEditable('selfEvalDesc')"
                    v-model="row.completion_description"
                    type="textarea"
                    :rows="2"
                    :placeholder="t('module_perf.selfEvaluation.completionPlaceholder')"
                  />
                  <span v-else class="whitespace-pre-wrap">{{
                    row.completion_description || "—"
                  }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('attachments')"
                :label="t('module_perf.selfEvaluation.col.attachments')"
                min-width="220"
              >
                <template #default="{ row }">
                  <div class="flex flex-col gap-1">
                    <div
                      v-for="(file, fileIndex) in row.attachments ?? []"
                      :key="`${row.contract_target_id}-file-${fileIndex}`"
                      class="flex items-center gap-1 text-xs"
                    >
                      <ElIcon><Document /></ElIcon>
                      <ElLink type="primary" :href="file.url" target="_blank">{{
                        file.name
                      }}</ElLink>
                      <ElButton
                        v-if="editable && rowWritable(row) && fieldEditable('attachments')"
                        link
                        type="danger"
                        size="small"
                        @click="removeAttachment(row, Number(fileIndex))"
                      >
                        {{ t("module_perf.selfEvaluation.removeAttachment") }}
                      </ElButton>
                    </div>
                    <ElUpload
                      v-if="editable && rowWritable(row) && fieldEditable('attachments')"
                      :show-file-list="false"
                      :http-request="(options) => uploadAttachment(options, row)"
                      :disabled="uploadingRow === row.contract_target_id"
                    >
                      <ElButton
                        link
                        type="primary"
                        size="small"
                        :loading="uploadingRow === row.contract_target_id"
                      >
                        {{ t("module_perf.selfEvaluation.uploadAttachment") }}
                      </ElButton>
                    </ElUpload>
                    <span
                      v-if="!(row.attachments ?? []).length && !fieldEditable('attachments')"
                      class="text-xs text-(--el-text-color-secondary)"
                      >—</span
                    >
                  </div>
                </template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.reviewScore')"
                width="120"
                align="center"
              >
                <template #default="{ row }">
                  <div class="flex flex-col leading-5">
                    <span>{{
                      row.review_final_score == null ? "—" : formatNumber(row.review_final_score)
                    }}</span>
                    <span
                      v-if="row.review_adjust_score"
                      class="text-xs text-(--el-text-color-secondary)"
                    >
                      {{
                        t("module_perf.selfEvaluation.adjusted", {
                          value: formatNumber(row.review_adjust_score),
                        })
                      }}
                    </span>
                  </div>
                </template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.reviewComment')"
                min-width="180"
                show-overflow-tooltip
              >
                <template #default="{ row }">{{ row.review_comment || "—" }}</template>
              </ElTableColumn>
              <ElTableColumn
                v-if="fieldVisible('selfEvalDesc')"
                :label="t('module_perf.selfEvaluation.col.plan')"
                min-width="220"
              >
                <template #default="{ row }">
                  <ElInput
                    v-if="editable && rowWritable(row) && fieldEditable('selfEvalDesc')"
                    v-model="row.next_quarter_plan"
                    type="textarea"
                    :rows="2"
                    :placeholder="t('module_perf.selfEvaluation.planPlaceholder')"
                  />
                  <span v-else class="whitespace-pre-wrap">{{ row.next_quarter_plan || "—" }}</span>
                </template>
              </ElTableColumn>
              <ElTableColumn
                :label="t('module_perf.selfEvaluation.col.evidence')"
                width="110"
                align="center"
              >
                <template #default="{ row }">
                  <ElButton link type="primary" size="small" @click="openEvidence(row)">
                    {{
                      t("module_perf.selfEvaluation.evidenceCount", {
                        count: row.evidence?.length ?? 0,
                      })
                    }}
                  </ElButton>
                </template>
              </ElTableColumn>
            </ElTable>
          </div>
        </div>
      </ElScrollbar>
    </ElCard>

    <FaDrawer
      v-model="evidenceVisible"
      :title="t('module_perf.selfEvaluation.evidenceTitle')"
      size="560px"
      @close="evidenceVisible = false"
    >
      <div v-if="selectedRow" class="flex flex-col gap-3 pb-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-base font-semibold">{{ selectedRow.index_name }}</span>
          <ElTag size="small" type="info">{{ selectedRow.index_category || "—" }}</ElTag>
          <ElTag size="small" effect="plain">{{ evidenceContractVersion }}</ElTag>
        </div>
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="t('module_perf.selfEvaluation.col.actualValue')">
            {{ selectedRow.actual_value || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.selfEvaluation.col.reviewScore')">
            {{
              selectedRow.review_final_score == null
                ? "—"
                : formatNumber(selectedRow.review_final_score)
            }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.selfEvaluation.col.reviewComment')" :span="2">
            {{ selectedRow.review_comment || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>
        <ElEmpty
          v-if="!(selectedRow.evidence ?? []).length"
          :image-size="60"
          :description="t('module_perf.selfEvaluation.evidenceEmpty')"
        />
        <div
          v-for="evidence in selectedRow.evidence ?? []"
          :key="evidence.demand_id"
          class="rounded-md border border-(--el-border-color-lighter) p-3"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <b class="text-sm">{{ evidence.demand_content }}</b>
            <div class="flex items-center gap-1">
              <ElTag v-if="evidence.is_overdue" size="small" type="danger">{{
                t("module_perf.selfEvaluation.evidenceOverdue")
              }}</ElTag>
              <ElTag size="small" type="info">{{ evidence.status }}</ElTag>
            </div>
          </div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.selfEvaluation.evidenceProvider") }}：
            {{ evidence.provider_dept_name || "—" }} ·
            {{ t("module_perf.selfEvaluation.evidenceOwner") }}：{{ evidence.owner_name || "—" }}
          </div>
          <div v-if="evidence.update_note" class="mt-1 whitespace-pre-wrap text-sm">
            {{ evidence.update_note }}
          </div>
          <div v-if="(evidence.attachments ?? []).length" class="mt-2 flex flex-col gap-1">
            <div
              v-for="(file, index) in evidence.attachments"
              :key="`${evidence.demand_id}-attachment-${index}`"
              class="flex items-center gap-1 text-xs"
            >
              <ElIcon><Document /></ElIcon>
              <ElLink type="primary" :href="file.url" target="_blank">{{ file.name }}</ElLink>
            </div>
          </div>
          <div v-if="(evidence.data_links ?? []).length" class="mt-2 flex flex-col gap-1">
            <ElLink
              v-for="(link, index) in evidence.data_links"
              :key="`${evidence.demand_id}-link-${index}`"
              type="success"
              :href="link.url"
              target="_blank"
            >
              {{ link.label || link.url }}
            </ElLink>
          </div>
        </div>
      </div>
    </FaDrawer>

    <PerfEvaluationAiPanel
      v-model="aiVisible"
      :period-code="periodCode"
      :dept-id="data?.dept_id ?? undefined"
      :can-apply="aiCanApply"
      @adopt="handleAiAdopt"
      @undo="handleAiUndo"
    />

    <FaDrawer
      v-model="historyVisible"
      :title="t('module_perf.selfEvaluation.historyTitle')"
      size="480px"
      @close="historyVisible = false"
    >
      <div v-loading="historyLoading" class="pb-4">
        <ElEmpty
          v-if="!historyLoading && !historyRows.length"
          :image-size="60"
          :description="t('module_perf.selfEvaluation.historyEmpty')"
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
              {{ t("module_perf.selfEvaluation.rejectReason") }}：{{ item.reason }}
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
  usePerfFieldPermissions("self_evaluation");

defineOptions({
  name: "ModulePerfSelfEvaluation",
  inheritAttrs: false,
});

import type { AxiosResponse } from "axios";
import { Clock, Document, MagicStick, QuestionFilled, Refresh } from "@element-plus/icons-vue";
import type { UploadRequestOptions } from "element-plus";
import { ElMessage } from "element-plus";
import { request } from "@utils";
import PerfReviewAPI, {
  PERF_REVIEW_API_READY,
  type PerfSelfEvalHistory,
  type PerfSelfEvalItem,
  type PerfSelfEvalList,
  type PerfSelfEvalPayload,
  type ProgressGrade,
  type SelfEvalStatus,
} from "@/api/module_perf/review";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import PerfEvaluationAiPanel from "../components/evaluation-ai-panel.vue";
import {
  applySuggestion,
  restoreSnapshot,
  snapshotDraft,
  type SelfEvalDraftSnapshot,
} from "../evaluation-ai";
import type { EvaluationSelfDraftItem } from "@/api/module_perf/evaluation-ai";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const route = useRoute();
const { hasAuth } = useAuth();

/** 筛选项只提供栅格所占宽度，控件本体由具名插槽渲染，沿用页面既有筛选状态。 */
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "period", label: "" },
  { key: "dept", label: "" },
]);

const SELF_EVAL_STATUS_KEYS: Record<SelfEvalStatus, string> = {
  draft: "module_perf.reviewStatus.draft",
  submitted: "module_perf.reviewStatus.submitted",
  reviewing: "module_perf.reviewStatus.reviewing",
  rejected: "module_perf.reviewStatus.rejected",
  approved: "module_perf.reviewStatus.approved",
  finalized: "module_perf.reviewStatus.finalized",
};

const PROGRESS_GRADE_OPTIONS: Array<{ value: ProgressGrade; label: string; range: string }> = [
  { value: "not_started", label: t("module_perf.progressGrade.not_started"), range: "0%" },
  { value: "planning", label: t("module_perf.progressGrade.planning"), range: "0-25%" },
  { value: "mid_execution", label: t("module_perf.progressGrade.mid_execution"), range: "25-50%" },
  {
    value: "steady_progress",
    label: t("module_perf.progressGrade.steady_progress"),
    range: "50-75%",
  },
  { value: "final_stage", label: t("module_perf.progressGrade.final_stage"), range: "75-100%" },
  { value: "completed", label: t("module_perf.progressGrade.completed"), range: "100%" },
  { value: "exceeded", label: t("module_perf.progressGrade.exceeded"), range: ">100%" },
];
const PROGRESS_LABEL_MAP = new Map(PROGRESS_GRADE_OPTIONS.map((item) => [item.value, item.label]));

const {
  periods,
  depts,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
} = useReviewOptions();
const periodCode = ref("");
/** 初始化期间下拉默认值的赋值不应触发二次加载 */
let initialized = false;
const deptId = ref<number>();
const data = ref<PerfSelfEvalList>();
const groups = computed(() => data.value?.groups ?? []);
const itemCount = computed(() => groups.value.reduce((sum, group) => sum + group.items.length, 0));
/** 受限角色（财务/人力BP）只写本角色指标类型；null 表示不限 */
const indexWriteTypes = computed<string[] | null>(() => data.value?.index_write_types ?? null);
const writableItems = computed(() =>
  groups.value.flatMap((group) => group.items.filter((item) => rowWritable(item)))
);

/** 财务只写财务指标、人力BP 只写团队管理指标；其余类型整行只读 */
function rowWritable(item: PerfSelfEvalItem): boolean {
  if (!evaluationLaunched.value) return false;
  return !indexWriteTypes.value || indexWriteTypes.value.includes(item.index_category ?? "");
}
const overallStatus = computed<SelfEvalStatus>(() => data.value?.overall_status ?? "draft");
const rejectReason = computed(
  () =>
    groups.value.flatMap((group) => group.items).find((item) => item.reject_reason)
      ?.reject_reason ?? ""
);
/** 仅被考核人本人/运营/管理员可提交与发起评审；辅助编辑者只代填 */
const canSubmit = computed(() => data.value?.can_submit === true);
const evidenceContractVersion = computed(
  () => data.value?.evidence_contract_version ?? "data-collection-evidence/v1"
);

const loading = ref(false);
const error = ref(false);
const saving = ref(false);
const submitting = ref(false);
const launching = ref(false);

/** 只有草稿/被驳回且拥有保存权限时可编辑 */
/** 该部门本期是否已发起考核：未发起时整表只读（1209 评审） */
const evaluationLaunched = computed(() => data.value?.evaluation_launched !== false);
const editable = computed(
  () =>
    evaluationLaunched.value &&
    (overallStatus.value === "draft" || overallStatus.value === "rejected") &&
    hasAuth("module_perf:review:save")
);
/** 已提交后由被考核人发起评审 */
const canLaunch = computed(
  () =>
    canSubmit.value && overallStatus.value === "submitted" && hasAuth("module_perf:review:launch")
);

const evidenceVisible = ref(false);
const aiVisible = ref(false);
const aiSnapshots = new Map<number, SelfEvalDraftSnapshot>();
const aiCanApply = computed(() => editable.value && writableItems.value.length > 0);
const selectedRow = ref<PerfSelfEvalItem>();
const uploadingRow = ref<number | null>(null);

const historyVisible = ref(false);
const historyLoading = ref(false);
const historyRows = ref<PerfSelfEvalHistory[]>([]);

function statusTagType(status: SelfEvalStatus) {
  return {
    draft: "info",
    submitted: "primary",
    reviewing: "warning",
    rejected: "danger",
    approved: "success",
    finalized: "success",
  }[status] as "info" | "primary" | "warning" | "danger" | "success";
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

function progressLabel(grade?: ProgressGrade) {
  if (!grade) return "—";
  return PROGRESS_LABEL_MAP.get(grade) ?? grade;
}

function formatNumber(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? String(Number(num.toFixed(2))) : "0";
}

function removeAttachment(row: PerfSelfEvalItem, index: number) {
  row.attachments?.splice(index, 1);
}

async function uploadAttachment(options: UploadRequestOptions, row: PerfSelfEvalItem) {
  uploadingRow.value = row.contract_target_id ?? null;
  try {
    const formData = new FormData();
    formData.append("file", options.file);
    const response = await request.post<
      ApiResponse<UploadFilePath>,
      AxiosResponse<ApiResponse<UploadFilePath>>
    >("/common/file/upload", formData, {
      params: { upload_type: "file" },
      headers: { "Content-Type": "multipart/form-data" },
    });
    const file = response.data.data;
    if (!file?.file_url) throw new Error("上传失败");
    if (!row.attachments) row.attachments = [];
    row.attachments.push({
      name: file.origin_name || file.file_name || options.file.name,
      url: file.file_url,
      size: options.file.size,
      type: options.file.type,
    });
    ElMessage.success(t("module_perf.selfEvaluation.uploadSuccess"));
  } catch {
    ElMessage.error(t("module_perf.selfEvaluation.uploadFailed"));
  } finally {
    uploadingRow.value = null;
  }
}

function openEvidence(row: PerfSelfEvalItem) {
  selectedRow.value = row;
  evidenceVisible.value = true;
}

async function openHistory() {
  if (!periodCode.value || !deptId.value) return;
  historyVisible.value = true;
  historyLoading.value = true;
  try {
    const res = await PerfReviewAPI.listSelfEvaluationHistory({
      period_code: periodCode.value,
      dept_id: Number(deptId.value),
    });
    historyRows.value = res.data.data ?? [];
  } finally {
    historyLoading.value = false;
  }
}

function flatItems(): PerfSelfEvalItem[] {
  return groups.value.flatMap((group) => group.items);
}

function handleAiAdopt(payload: {
  targetId: number;
  suggestion: EvaluationSelfDraftItem;
  fields: ("description" | "plan")[];
}) {
  const row = flatItems().find((item) => item.contract_target_id === payload.targetId);
  if (!row || !editable.value || !rowWritable(row)) return;
  if (!fieldEditable("selfEvalDesc")) return;
  if (!aiSnapshots.has(payload.targetId)) aiSnapshots.set(payload.targetId, snapshotDraft(row));
  applySuggestion(row, payload.suggestion, payload.fields);
  ElMessage.success(t("module_perf.evaluationAi.adoptedHint"));
}

function handleAiUndo(payload: { targetId: number }) {
  const row = flatItems().find((item) => item.contract_target_id === payload.targetId);
  const snapshot = aiSnapshots.get(payload.targetId);
  if (!row || !snapshot) return;
  restoreSnapshot(row, snapshot);
  aiSnapshots.delete(payload.targetId);
}

function buildPayload(): PerfSelfEvalPayload {
  return {
    period_code: periodCode.value,
    dept_id: Number(deptId.value),
    items: writableItems.value.map((item: PerfSelfEvalItem) => ({
      contract_target_id: item.contract_target_id ?? null,
      index_name: item.index_name ?? "",
      actual_value: fieldEditable("actualValue") ? (item.actual_value ?? "") : undefined,
      progress_grade: fieldEditable("progressGrade")
        ? ((item.progress_grade ?? "not_started") as ProgressGrade)
        : undefined,
      completion_description: fieldEditable("selfEvalDesc")
        ? (item.completion_description ?? "")
        : undefined,
      attachments: fieldEditable("attachments") ? (item.attachments ?? []) : undefined,
      next_quarter_plan: fieldEditable("selfEvalDesc") ? (item.next_quarter_plan ?? "") : undefined,
    })),
  };
}

/** 请求序号：快速切换周期/部门时，只允许最新一轮响应落到页面 */
let loadSeq = 0;

async function loadData() {
  if (!PERF_REVIEW_API_READY || !periodCode.value || !deptId.value) return;
  const seq = ++loadSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listSelfEvaluation({
      period_code: periodCode.value,
      dept_id: Number(deptId.value),
    });
    if (seq !== loadSeq) return;
    data.value = res.data.data;
    aiSnapshots.clear();
    if (!data.value?.dept_id) error.value = true;
  } catch {
    if (seq === loadSeq) error.value = true;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function handleSave() {
  if (saving.value || writableItems.value.length === 0) return;
  saving.value = true;
  try {
    await PerfReviewAPI.saveSelfEvaluation(buildPayload());
    ElMessage.success(t("module_perf.selfEvaluation.saveSuccess"));
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function handleSubmit() {
  if (submitting.value || writableItems.value.length === 0) return;
  try {
    await confirmAction(t("module_perf.selfEvaluation.submitConfirm"));
  } catch {
    return;
  }
  submitting.value = true;
  try {
    const res = await PerfReviewAPI.submitSelfEvaluation(buildPayload());
    ElMessage.success(
      t("module_perf.selfEvaluation.submitSuccess", { count: res.data.data?.submitted_count ?? 0 })
    );
    await loadData();
  } finally {
    submitting.value = false;
  }
}

async function handleLaunch() {
  if (launching.value) return;
  try {
    await confirmAction(t("module_perf.selfEvaluation.launchConfirm"));
  } catch {
    return;
  }
  launching.value = true;
  try {
    await PerfReviewAPI.launchReview(buildPayload());
    ElMessage.success(t("module_perf.selfEvaluation.launchSuccess"));
    await loadData();
  } finally {
    launching.value = false;
  }
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  // 发起考核通知带着部门/周期跳进来时按通知定位，避免用户再手工选一遍
  const queryPeriodId = Number(route.query.period_id);
  const queryDeptId = Number(route.query.dept_id);
  const queryPeriod = periods.value.find((item) => item.id === queryPeriodId);
  const queryDept = depts.value.find((item) => item.id === queryDeptId);
  periodCode.value = queryPeriod?.period_code ?? defaultPeriodCode();
  deptId.value = queryDept?.id ?? depts.value[0]?.id;
  await nextTick();
  initialized = true;
  await loadData();
});

watch([periodCode, deptId], () => {
  if (initialized) void loadData();
});
</script>
