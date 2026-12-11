<!--
  经营合约初审（P7.2，1210 评审口径）：
  - 顶部 3 张统计卡 + 「已初审待提交」时显示批量推送校准；
  - 左侧周期/状态/关键词筛选 + 合约卡片，右侧常驻 11 列初审打分表；
  - 待初审：驳回 / 初审通过·暂存待提交；已初审待提交：修改 / 单条提交校准。
-->
<template>
  <div class="initial-page">
    <div class="top-summary-row">
      <div v-loading="statsLoading" class="stats-grid">
        <div
          v-for="card in statCards"
          :key="card.key"
          class="stat-card"
          :class="{ 'active-filter': statusFilter === card.key }"
          @click="quickFilterStatus(card.key)"
        >
          <div class="label">{{ card.title }}</div>
          <div class="value" :style="{ color: card.color }">{{ card.value }}</div>
          <div class="sub">{{ card.description }}</div>
        </div>
      </div>
      <div v-if="canBatch" class="top-action-box">
        <ElButton type="primary" :loading="batched" @click="handleBatchCalibration">
          {{ t("module_perf.initialReview.batchPush") }}
        </ElButton>
      </div>
    </div>

    <div class="split-layout">
      <div class="left-pane">
        <div class="left-filters">
          <div class="left-filters-row">
            <ElSelect v-model="periodCode" :loading="optionsLoading" class="w-full">
              <ElOption
                v-for="item in periods"
                :key="item.period_code"
                :label="periodShortLabel(item)"
                :value="item.period_code"
              />
            </ElSelect>
            <ElSelect v-model="statusFilter" class="w-full">
              <ElOption
                v-for="option in statusOptions"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </ElSelect>
          </div>
          <ElInput
            v-model="keyword"
            clearable
            :placeholder="t('module_perf.initialReview.filterKeyword')"
            @keyup.enter="loadAll"
            @clear="loadAll"
          />
        </div>
        <div class="left-head">
          <span>{{ t("module_perf.initialReview.listTitle") }}（{{ groups.length }}）</span>
          <span class="muted">{{ t("module_perf.initialReview.listHint") }}</span>
        </div>
        <div v-loading="loading" class="left-list">
          <ElAlert v-if="error" type="error" :closable="false" show-icon class="m-2">
            <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
            <ElButton size="small" type="primary" plain class="mt-2" @click="loadAll">
              {{ t("module_perf.pageState.retry") }}
            </ElButton>
          </ElAlert>
          <div v-else-if="!loading && groups.length === 0" class="empty-list">
            {{ t("module_perf.initialReview.emptyList") }}
          </div>
          <template v-else>
            <div
              v-for="group in groups"
              :key="group.audit_id ?? group.dept_id"
              class="contract-card"
              :class="{ selected: activeAuditId === group.audit_id }"
              @click="selectGroup(group)"
            >
              <div class="dept-row">
                <span>{{ group.dept_name }}</span>
                <span class="tag" :class="statusTagClass(group.audit_status)">
                  {{ statusLabel(group.audit_status) }}
                </span>
              </div>
              <div class="meta">
                <span
                  >{{ t("module_perf.initialReview.partyB") }}：{{
                    group.party_b_name || "—"
                  }}</span
                >
                <span>{{ t("module_perf.initialReview.emt") }}：{{ group.emt_name || "—" }}</span>
              </div>
              <div class="foot">
                <span>{{ formatDateTime(group.submit_time) }}</span>
                <span class="tag" :class="aiReviewed.has(group.dept_id) ? 'tag-ai-ok' : 'tag-gray'">
                  {{
                    aiReviewed.has(group.dept_id)
                      ? t("module_perf.initialReview.aiChecked")
                      : t("module_perf.initialReview.aiPending")
                  }}
                </span>
              </div>
              <div
                v-if="group.audit_status === 'audit_passed_pending_submit' && canWrite"
                class="card-actions"
                @click.stop
              >
                <ElButton size="small" @click.stop="startModify(group)">
                  {{ t("module_perf.initialReview.modify") }}
                </ElButton>
                <ElButton size="small" type="primary" @click.stop="handleSubmitCalibration(group)">
                  {{ t("module_perf.initialReview.submitCalibration") }}
                </ElButton>
              </div>
              <div v-else-if="group.audit_status === 'submitted_calibration'" class="pushed">
                {{ t("module_perf.initialReview.pushed") }}
              </div>
            </div>
          </template>
        </div>
      </div>

      <div v-if="activeGroup" class="right-pane">
        <div class="right-head">
          <div>
            <div class="right-head-title">
              <span>{{ activeGroup.dept_name }}</span>
              <span class="tag" :class="statusTagClass(activeGroup.audit_status)">
                {{ statusLabel(activeGroup.audit_status) }}
              </span>
            </div>
            <div class="right-head-meta">
              <span
                >{{ t("module_perf.initialReview.contractNo") }}：{{
                  activeGroup.contract_no || "—"
                }}（{{ activeGroup.period_code }}）</span
              >
              <span
                >{{ t("module_perf.initialReview.partyB") }}：<strong>{{
                  activeGroup.party_b_name || "—"
                }}</strong></span
              >
              <span
                >{{ t("module_perf.initialReview.emt") }}：<strong>{{
                  activeGroup.emt_name || "—"
                }}</strong></span
              >
              <span
                >{{ t("module_perf.initialReview.submitTime") }}：{{
                  formatDateTime(activeGroup.submit_time)
                }}</span
              >
            </div>
          </div>
          <div class="total-score-pill">
            <span>{{ t("module_perf.initialReview.totalScore") }}</span>
            <span class="num">{{ formatScore(totalScore) }}</span>
            <span>分</span>
          </div>
        </div>

        <div class="right-body">
          <div v-if="modifyMode" class="edit-banner">
            {{ t("module_perf.initialReview.editBanner") }}
          </div>

          <div class="ai-box">
            <div class="ai-box-title">
              <span>🤖 {{ t("module_perf.initialReview.aiTitle") }}（P9 预留 · T3-02）</span>
              <ElButton size="small" :loading="aiLoading" @click="openAiReview">
                {{ t("module_perf.initialReview.aiRefresh") }}
              </ElButton>
            </div>
            <template v-if="aiReview">
              <div v-if="aiFindings.length" class="ai-list">
                <div v-for="finding in aiFindings" :key="finding.code" class="ai-item">
                  <div>
                    <span
                      class="tag"
                      :class="finding.status === 'fail' ? 'tag-ai-high' : 'tag-ai-warn'"
                    >
                      {{ finding.name }}
                    </span>
                    <span class="ml-2">{{ finding.suggestion }}</span>
                  </div>
                  <ElButton
                    v-if="activeGroup.audit_status === 'pending' || modifyMode"
                    link
                    type="primary"
                    size="small"
                    @click="appendOpinion(finding)"
                  >
                    {{ t("module_perf.initialReview.aiApply") }}
                  </ElButton>
                </div>
              </div>
              <div v-else class="ai-ok">
                ✓ {{ t("module_perf.initialReview.aiNoFindingsPass") }}
              </div>
            </template>
            <div v-else class="ai-empty">{{ t("module_perf.initialReview.aiEmpty") }}</div>
          </div>

          <div class="section-title">
            <span>{{ t("module_perf.initialReview.tableTitle") }}</span>
            <span class="muted">
              {{ t("module_perf.initialReview.scoreRequired") }}
            </span>
          </div>

          <div class="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>{{ t("module_perf.initialReview.col.code") }}</th>
                  <th>{{ t("module_perf.initialReview.col.index") }}</th>
                  <th>{{ t("module_perf.initialReview.col.type") }}</th>
                  <th>{{ t("module_perf.initialReview.col.attribute") }}</th>
                  <th>{{ t("module_perf.initialReview.col.weight") }}</th>
                  <th>{{ t("module_perf.initialReview.col.target") }}</th>
                  <th>{{ t("module_perf.initialReview.col.actual") }}</th>
                  <th>{{ t("module_perf.initialReview.col.proof") }}</th>
                  <th>
                    {{ t("module_perf.initialReview.col.score") }} <span class="required">*</span>
                  </th>
                  <th>{{ t("module_perf.initialReview.col.note") }}</th>
                  <th>{{ t("module_perf.initialReview.col.calculated") }}</th>
                </tr>
              </thead>
              <tbody>
                <tr
                  v-for="(row, index) in activeGroup.items"
                  :key="row.contract_target_id ?? row.index_name"
                  :class="{ 'row-missing': itemScore(row) === null && canScore }"
                >
                  <td>
                    <strong>{{ row.index_code || "—" }}</strong>
                  </td>
                  <td>
                    <strong>{{ row.index_name }}</strong>
                  </td>
                  <td>
                    <span class="tag" :class="typeTagClass(row.index_category)">
                      {{ row.index_category || "—" }}
                    </span>
                  </td>
                  <td>
                    <span class="tag tag-gray">{{ row.attribute || "—" }}</span>
                  </td>
                  <td>
                    <strong>{{ weightLabel(row) }}</strong>
                  </td>
                  <td>{{ row.annual_target || "—" }}</td>
                  <td>
                    <strong>{{ row.actual_value || "—" }}</strong>
                  </td>
                  <td>
                    <ElButton
                      link
                      :type="row.attachments?.length ? 'primary' : 'danger'"
                      size="small"
                      @click="openProof(row)"
                    >
                      {{
                        row.attachments?.length
                          ? t("module_perf.initialReview.proofCount", {
                              count: row.attachments.length,
                            })
                          : t("module_perf.initialReview.proofMissingShort")
                      }}
                    </ElButton>
                  </td>
                  <td>
                    <ElInputNumber
                      v-model="row.review_score"
                      :disabled="!canScore || !fieldEditable('initialScore')"
                      :min="row.attribute === '权重指标' ? 0 : -100"
                      :max="150"
                      :step="0.5"
                      :precision="1"
                      size="small"
                      controls-position="right"
                      class="score-input"
                      :class="{ missing: itemScore(row) === null && canScore }"
                      :placeholder="scorePlaceholder(row)"
                      :aria-label="`score-${index}`"
                    />
                  </td>
                  <td>
                    <ElInput
                      v-model="row.review_note"
                      :disabled="!canScore || !fieldEditable('reviewComment')"
                      size="small"
                      :placeholder="t('module_perf.initialReview.notePlaceholder')"
                    />
                  </td>
                  <td>
                    <div v-if="itemScore(row) === null" class="calc-missing">
                      {{ t("module_perf.initialReview.scorePending") }}
                    </div>
                    <div v-else>
                      <strong :class="(itemScore(row) ?? 0) < 0 ? 'text-danger' : 'text-primary'">
                        {{ (itemScore(row) ?? 0) > 0 && row.attribute !== "权重指标" ? "+" : ""
                        }}{{ formatScore(itemScore(row)) }} 分
                      </strong>
                      <div class="formula-hint">{{ formulaHint(row) }}</div>
                    </div>
                  </td>
                </tr>
              </tbody>
              <tfoot>
                <tr>
                  <td colspan="8" class="tfoot-label">
                    {{
                      t("module_perf.initialReview.totalSummary", {
                        filled: scoreStats.filled,
                        count: scoreStats.count,
                      })
                    }}
                  </td>
                  <td colspan="2" :class="scoreStats.allFilled ? 'tfoot-ok' : 'tfoot-missing'">
                    {{
                      scoreStats.allFilled
                        ? t("module_perf.initialReview.allScored")
                        : t("module_perf.initialReview.missingScored", {
                            count: scoreStats.count - scoreStats.filled,
                          })
                    }}
                  </td>
                  <td class="tfoot-total">{{ formatScore(totalScore) }} 分</td>
                </tr>
              </tfoot>
            </table>
          </div>
        </div>

        <div class="decision-bar">
          <div class="decision-summary">
            <div class="decision-total">
              {{ t("module_perf.initialReview.totalScore") }}：<strong
                >{{ formatScore(totalScore) }} 分</strong
              >
              <span :class="scoreStats.allFilled ? 'tfoot-ok' : 'tfoot-missing'">
                {{
                  scoreStats.allFilled
                    ? t("module_perf.initialReview.requiredPass")
                    : t("module_perf.initialReview.requiredMissing", {
                        count: scoreStats.count - scoreStats.filled,
                      })
                }}
              </span>
            </div>
            <span class="muted">
              {{
                !canWrite
                  ? t("module_perf.initialReview.readonlyHint")
                  : activeGroup.audit_status === "submitted_calibration"
                    ? t("module_perf.initialReview.pushedHint")
                    : t("module_perf.initialReview.decisionHint")
              }}
            </span>
          </div>
          <div class="decision-form">
            <ElInput
              v-model="auditComment"
              type="textarea"
              :rows="2"
              :disabled="!(canWrite && (activeGroup.audit_status === 'pending' || modifyMode))"
              :placeholder="t('module_perf.initialReview.auditCommentPlaceholder')"
            />
            <div v-if="modifyMode" class="decision-btns">
              <ElButton @click="cancelModify">{{
                t("module_perf.initialReview.cancelModify")
              }}</ElButton>
              <ElButton type="primary" :loading="saving" @click="handleSaveModify">
                {{ t("module_perf.initialReview.saveModify") }}
              </ElButton>
            </div>
            <div
              v-else-if="canWrite && activeGroup.audit_status === 'pending'"
              class="decision-btns"
            >
              <ElButton type="danger" @click="rejectVisible = true">
                {{ t("module_perf.initialReview.reject") }}
              </ElButton>
              <ElButton type="success" :loading="approving" @click="handleApprove">
                {{ t("module_perf.initialReview.approve") }}
              </ElButton>
            </div>
          </div>
        </div>
      </div>

      <div v-else class="right-pane empty-detail">
        {{ t("module_perf.initialReview.emptyDetail") }}
      </div>
    </div>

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
          >{{ t("module_perf.initialReview.confirmReject") }}</ElButton
        >
      </template>
    </ElDialog>

    <FaDrawer
      v-model="proofVisible"
      :title="t('module_perf.initialReview.proofTitle')"
      size="560px"
      @close="proofVisible = false"
    >
      <div v-if="selectedItem" class="flex flex-col gap-3 pb-4">
        <ElDescriptions :column="2" border size="small">
          <ElDescriptionsItem :label="t('module_perf.initialReview.col.code')">
            {{ selectedItem.index_code || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.initialReview.col.index')">
            {{ selectedItem.index_name }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.initialReview.col.actual')" :span="2">
            {{ selectedItem.actual_value || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.initialReview.proofNote')" :span="2">
            {{ selectedItem.completion_description || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>
        <div>
          <div class="mb-2 text-sm font-medium">
            {{ t("module_perf.initialReview.proofAttachments") }}
          </div>
          <div v-if="(selectedItem.attachments ?? []).length" class="flex flex-col gap-1">
            <div
              v-for="(file, index) in selectedItem.attachments"
              :key="`${selectedItem.contract_target_id}-proof-${index}`"
              class="flex items-center gap-1 text-xs"
            >
              <ElIcon><Document /></ElIcon>
              <ElLink type="primary" :href="file.url" target="_blank">{{ file.name }}</ElLink>
            </div>
          </div>
          <span v-else class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.initialReview.proofEmpty") }}
          </span>
        </div>
      </div>
    </FaDrawer>

    <FaDrawer
      v-model="historyVisible"
      :title="t('module_perf.initialReview.historyTitle')"
      size="460px"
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

    <PerfEvaluationReviewDialog v-model="aiVisible" :review="aiReview" :loading="aiLoading" />
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldEditable } = usePerfFieldPermissions("score_review");

defineOptions({
  name: "ModulePerfInitialReview",
  inheritAttrs: false,
});

import { Document } from "@element-plus/icons-vue";
import { formatToDateTime } from "@utils";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  type PerfInitialReviewGroup,
  type PerfInitialReviewItem,
  type PerfInitialReviewStats,
  type PerfSelfEvalHistory,
  type InitialReviewStatus,
} from "@/api/module_perf/review";
import type { EvaluationReview } from "@/api/module_perf/evaluation-ai";
import type { ContractAiRule } from "@/api/module_perf/contract-ai";
import PerfEvaluationAiAPI from "@/api/module_perf/evaluation-ai";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import PerfEvaluationReviewDialog from "../components/evaluation-review-dialog.vue";
import { useReviewOptions } from "../useReviewOptions";

const { t } = useI18n();
const { hasAuth } = useAuth();

const statusOptions = computed(() => [
  { value: "all", label: t("module_perf.initialReview.filterStatusAll") },
  { value: "pending", label: t("module_perf.initialReview.status.pending") },
  {
    value: "audit_passed_pending_submit",
    label: t("module_perf.initialReview.status.auditPassed"),
  },
  { value: "rejected", label: t("module_perf.initialReview.status.rejected") },
]);

const {
  periods,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodShortLabel,
} = useReviewOptions();
const periodCode = ref("");
const statusFilter = ref("all");
const keyword = ref("");
const initialized = ref(false);
const groups = ref<PerfInitialReviewGroup[]>([]);
const stats = ref<PerfInitialReviewStats>({
  pending: 0,
  audit_passed_pending_submit: 0,
  rejected: 0,
});
const activeAuditId = ref<number>();
const loading = ref(false);
const statsLoading = ref(false);
const error = ref(false);
const approving = ref(false);
const rejecting = ref(false);
const saving = ref(false);
const batched = ref(false);
const modifyMode = ref(false);
const auditComment = ref("");
const rejectVisible = ref(false);
const rejectReason = ref("");
const proofVisible = ref(false);
const selectedItem = ref<PerfInitialReviewItem>();
const historyVisible = ref(false);
const historyLoading = ref(false);
const historyRows = ref<PerfSelfEvalHistory[]>([]);
const aiVisible = ref(false);
const aiLoading = ref(false);
const aiReview = ref<EvaluationReview | null>(null);
const aiReviewed = ref(new Set<number>());

const canWrite = computed(() => hasAuth("module_perf:review:approve"));
const activeGroup = computed(() =>
  groups.value.find((group) => group.audit_id === activeAuditId.value)
);
const canBatch = computed(
  () =>
    canWrite.value &&
    statusFilter.value === "audit_passed_pending_submit" &&
    (stats.value.audit_passed_pending_submit ?? 0) > 0
);
const canScore = computed(
  () => canWrite.value && (activeGroup.value?.audit_status === "pending" || modifyMode.value)
);
const scoreStats = computed(() => {
  const rows = activeGroup.value?.items ?? [];
  const scored = rows.filter((item) => itemScore(item) !== null);
  return {
    count: rows.length,
    filled: scored.length,
    allFilled: rows.length > 0 && scored.length === rows.length,
  };
});
const totalScore = computed(() =>
  (activeGroup.value?.items ?? []).reduce((sum, item) => sum + (itemScore(item) ?? 0), 0)
);
const aiFindings = computed(() =>
  (aiReview.value?.rules ?? []).filter((rule) => rule.status !== "pass")
);
const statCards = computed(() => [
  {
    key: "pending",
    title: t("module_perf.initialReview.statPending"),
    value: stats.value.pending,
    description: t("module_perf.initialReview.statPendingHint"),
    color: "#d97706",
  },
  {
    key: "audit_passed_pending_submit",
    title: t("module_perf.initialReview.statPassed"),
    value: stats.value.audit_passed_pending_submit,
    description: t("module_perf.initialReview.statPassedHint"),
    color: "#16a34a",
  },
  {
    key: "rejected",
    title: t("module_perf.initialReview.statRejected"),
    value: stats.value.rejected,
    description: t("module_perf.initialReview.statRejectedHint"),
    color: "#dc2626",
  },
]);

function statusTagClass(status: InitialReviewStatus) {
  return {
    pending: "tag-pending",
    audit_passed_pending_submit: "tag-passed",
    submitted_calibration: "tag-submitted",
    rejected: "tag-rejected",
  }[status];
}

function statusLabel(status: InitialReviewStatus) {
  return t(`module_perf.initialReview.status.${status}`);
}

function formatDateTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

function formatScore(value?: number | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? num.toFixed(1) : "0.0";
}

function weightLabel(item: PerfInitialReviewItem) {
  if (item.attribute && item.attribute !== "权重指标")
    return t("module_perf.initialReview.noWeight");
  if (Number(item.weight ?? 0) <= 0) return t("module_perf.initialReview.noWeight");
  return `${formatScore(item.weight)}%`;
}

function itemScore(item: PerfInitialReviewItem): number | null {
  if (item.review_score == null) return null;
  const score = Number(item.review_score);
  if (!Number.isFinite(score)) return null;
  if (item.attribute && item.attribute !== "权重指标") return Number(score.toFixed(2));
  return Number(((score * Number(item.weight ?? 0)) / 100).toFixed(2));
}

function formulaHint(item: PerfInitialReviewItem) {
  return item.attribute === "权重指标"
    ? t("module_perf.initialReview.formulaWeight", { weight: formatScore(item.weight) })
    : t("module_perf.initialReview.formulaDirect");
}

function scorePlaceholder(item: PerfInitialReviewItem) {
  if (item.attribute === "权重指标") return "0~150";
  if (item.attribute === "底限型指标") return "如 0/-5";
  return "如 +5/-3";
}

function typeTagClass(category?: string) {
  if (category === "战略指标") return "tag-strategy";
  if (category === "财务指标") return "tag-finance";
  if (category === "团队管理指标" || category === "团队管理与个人成长指标") return "tag-team";
  if (category === "业务指标") return "tag-business";
  return "tag-gray";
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

function quickFilterStatus(status: string) {
  statusFilter.value = statusFilter.value === status ? "all" : status;
}

function selectGroup(group: PerfInitialReviewGroup) {
  activeAuditId.value = group.audit_id ?? undefined;
  auditComment.value = group.audit_comment ?? "";
  modifyMode.value = false;
  rejectReason.value = "";
  aiReview.value = null;
  void loadAiReview(false);
}

function startModify(group: PerfInitialReviewGroup) {
  activeAuditId.value = group.audit_id ?? undefined;
  auditComment.value = group.audit_comment ?? "";
  modifyMode.value = true;
}

function cancelModify() {
  modifyMode.value = false;
  void loadList();
}

function openProof(item: PerfInitialReviewItem) {
  selectedItem.value = item;
  proofVisible.value = true;
}

function appendOpinion(rule: ContractAiRule) {
  const text = `【${rule.name}】${rule.suggestion}`;
  auditComment.value = auditComment.value ? `${auditComment.value}\n${text}` : text;
}

async function loadList() {
  if (!periodCode.value) return;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listInitialReview({
      period_code: periodCode.value,
      status: statusFilter.value === "all" ? undefined : statusFilter.value,
      keyword: keyword.value || undefined,
    });
    groups.value = res.data.data ?? [];
    const active = groups.value.find((group) => group.audit_id === activeAuditId.value);
    if (!active) {
      activeAuditId.value = groups.value[0]?.audit_id ?? undefined;
      auditComment.value = groups.value[0]?.audit_comment ?? "";
    } else {
      auditComment.value = active.audit_comment ?? "";
    }
    if (groups.value.length) void loadAiReview(false);
  } catch {
    error.value = true;
  } finally {
    loading.value = false;
  }
}

async function loadStats() {
  if (!periodCode.value) return;
  statsLoading.value = true;
  try {
    const res = await PerfReviewAPI.statsInitialReview({ period_code: periodCode.value });
    stats.value = res.data.data ?? { pending: 0, audit_passed_pending_submit: 0, rejected: 0 };
  } finally {
    statsLoading.value = false;
  }
}

async function loadAll() {
  await Promise.all([loadList(), loadStats()]);
}

function assertAllScored(group: PerfInitialReviewGroup) {
  const missing = group.items.filter((item) => itemScore(item) === null);
  if (!missing.length) return true;
  ElMessage.warning(
    t("module_perf.initialReview.scoreMissingBlock", {
      codes: missing.map((item) => item.index_code || item.index_name).join("、"),
    })
  );
  return false;
}

async function handleApprove() {
  const group = activeGroup.value;
  if (!group || approving.value) return;
  if (!assertAllScored(group)) return;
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
      audit_comment: auditComment.value,
      scores: group.items.map((item) => ({
        contract_target_id: item.contract_target_id,
        index_name: item.index_name,
        review_score: Number(item.review_score ?? 0),
        review_note: item.review_note,
      })),
    });
    ElMessage.success(t("module_perf.initialReview.approveSuccess"));
    await loadAll();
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
    await loadAll();
  } finally {
    rejecting.value = false;
  }
}

async function handleSaveModify() {
  const group = activeGroup.value;
  if (!group?.audit_id || saving.value) return;
  if (!assertAllScored(group)) return;
  saving.value = true;
  try {
    await PerfReviewAPI.updateInitialReview(group.audit_id, {
      audit_comment: auditComment.value,
      scores: group.items.map((item) => ({
        contract_target_id: item.contract_target_id,
        index_name: item.index_name,
        review_score: Number(item.review_score ?? 0),
        review_note: item.review_note,
      })),
    });
    ElMessage.success(t("module_perf.initialReview.modifySuccess"));
    modifyMode.value = false;
    await loadAll();
  } finally {
    saving.value = false;
  }
}

async function submitCalibration(auditIds: number[]) {
  await confirmAction(t("module_perf.initialReview.submitCalibrationConfirm"));
  await PerfReviewAPI.submitInitialCalibration({
    period_code: periodCode.value,
    audit_ids: auditIds,
  });
  ElMessage.success(t("module_perf.initialReview.submitCalibrationSuccess"));
  await loadAll();
}

async function handleSubmitCalibration(group: PerfInitialReviewGroup) {
  if (!group.audit_id) return;
  await submitCalibration([group.audit_id]);
}

async function handleBatchCalibration() {
  if (batched.value) return;
  batched.value = true;
  try {
    await submitCalibration([]);
  } finally {
    batched.value = false;
  }
}

async function loadAiReview(showDialog: boolean) {
  const group = activeGroup.value;
  if (!group || aiLoading.value) return;
  if (showDialog) aiVisible.value = true;
  aiLoading.value = true;
  const deptId = group.dept_id;
  try {
    const res = await PerfEvaluationAiAPI.review({
      period_code: group.period_code,
      dept_id: group.dept_id,
      semantic: false,
    });
    if (activeGroup.value?.dept_id !== deptId) return;
    aiReview.value = res.data.data;
    aiReviewed.value.add(deptId);
  } catch {
    if (activeGroup.value?.dept_id === deptId) aiReview.value = null;
  } finally {
    aiLoading.value = false;
  }
}

function openAiReview() {
  void loadAiReview(true);
}

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  periodCode.value = defaultPeriodCode();
  await nextTick();
  initialized.value = true;
  await loadAll();
});

const debouncedLoad = useDebounceFn(loadAll, 300);

watch([periodCode, statusFilter], () => {
  if (initialized.value) void loadAll();
});

watch(keyword, () => {
  if (initialized.value) void debouncedLoad();
});
</script>

<style scoped>
.initial-page {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 100%;
  font-size: 13.5px;
  color: var(--el-text-color-primary, #303133);
}

.top-summary-row {
  display: flex;
  gap: 14px;
  align-items: stretch;
}

.stats-grid {
  display: grid;
  flex: 1;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
}

.stat-card {
  padding: 12px 18px;
  cursor: pointer;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
  transition: all 0.15s;
}

.stat-card:hover {
  border-color: #2563eb;
  transform: translateY(-1px);
}

.stat-card.active-filter {
  background: #f8fbff;
  border: 1.5px solid #2563eb;
}

.stat-card .label {
  font-size: 12.5px;
  color: var(--el-text-color-secondary, #606266);
}

.stat-card .value {
  margin-top: 2px;
  font-size: 24px;
  font-weight: 700;
}

.stat-card .sub {
  margin-top: 2px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
}

.top-action-box {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

.split-layout {
  display: grid;
  grid-template-columns: 340px minmax(820px, 1fr);
  gap: 14px;
  align-items: start;
}

.left-pane {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 190px);
  overflow: hidden;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.left-filters {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 12px;
  background: #f8fafc;
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

.left-filters-row {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}

.left-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

.left-list {
  flex: 1;
  overflow-y: auto;
}

.contract-card {
  padding: 12px 14px;
  cursor: pointer;
  border-bottom: 1px solid #f1f5f9;
  border-left: 3px solid transparent;
  transition: background 0.12s;
}

.contract-card:hover {
  background: #f8fafc;
}

.contract-card.selected {
  background: #eff6ff;
  border-left-color: #2563eb;
}

.dept-row {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  font-size: 13.5px;
  font-weight: 600;
}

.meta,
.foot {
  display: flex;
  gap: 6px;
  justify-content: space-between;
  margin-top: 5px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #606266);
}

.foot {
  margin-top: 6px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
}

.card-actions {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
  margin-top: 8px;
}

.pushed {
  margin-top: 8px;
  font-size: 11.5px;
  color: var(--el-text-color-secondary, #909399);
  text-align: right;
}

.empty-list,
.empty-detail {
  padding: 36px 16px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
}

.right-pane {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: hidden;
  background: #fff;
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 8px;
}

.right-head {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 14px 18px;
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

.right-head-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: 16px;
  font-weight: 600;
}

.right-head-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #606266);
}

.total-score-pill {
  display: flex;
  gap: 6px;
  align-items: baseline;
  padding: 6px 14px;
  font-size: 12.5px;
  color: var(--el-text-color-secondary, #606266);
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  border-radius: 8px;
}

.total-score-pill .num {
  font-size: 24px;
  font-weight: 700;
  color: #2563eb;
}

.right-body {
  padding: 14px 18px;
}

.edit-banner {
  padding: 8px 12px;
  margin-bottom: 10px;
  font-size: 12.5px;
  color: #92400e;
  background: #fef3c7;
  border: 1px solid #fde68a;
  border-radius: 6px;
}

.ai-box {
  padding: 12px;
  margin-bottom: 12px;
  background: #f8fafc;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 8px;
}

.ai-box-title {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: 13px;
  font-weight: 600;
}

.ai-list {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.ai-item {
  display: flex;
  gap: 8px;
  justify-content: space-between;
  padding: 6px 8px;
  font-size: 12.5px;
  color: var(--el-text-color-regular, #606266);
  background: #fff;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}

.ai-ok {
  font-size: 12.5px;
  color: #16a34a;
}

.ai-empty {
  font-size: 12.5px;
  color: var(--el-text-color-secondary, #909399);
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 10px 0 8px;
  font-size: 13px;
  font-weight: 600;
}

.muted {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-secondary, #909399);
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid var(--el-border-color-lighter, #ebeef5);
  border-radius: 6px;
}

table {
  width: 100%;
  font-size: 13px;
  border-collapse: collapse;
}

th {
  padding: 10px;
  font-weight: 600;
  color: var(--el-text-color-secondary, #606266);
  text-align: left;
  white-space: nowrap;
  background: #f8fafc;
  border-bottom: 1px solid var(--el-border-color, #e4e7ed);
}

td {
  padding: 9px 10px;
  vertical-align: middle;
  border-bottom: 1px solid #f1f5f9;
}

.row-missing td {
  background: #fff7ed;
}

.score-input {
  width: 108px;
}

.score-input.missing :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px #dc2626 inset;
}

.calc-missing {
  font-size: 12px;
  color: #dc2626;
}

.text-danger {
  color: #dc2626;
}

.text-primary {
  color: #2563eb;
}

.formula-hint {
  font-size: 11px;
  color: var(--el-text-color-secondary, #909399);
}

.required {
  color: #dc2626;
}

tfoot td {
  padding: 9px 10px;
  background: #f8fafc;
  border-top: 1px solid var(--el-border-color, #e4e7ed);
}

.tfoot-label {
  color: var(--el-text-color-secondary, #606266);
  text-align: right;
}

.tfoot-ok {
  font-size: 12px;
  color: #16a34a;
}

.tfoot-missing {
  font-size: 12px;
  color: #dc2626;
}

.tfoot-total {
  font-size: 15px;
  font-weight: 700;
  color: #2563eb;
}

.decision-bar {
  display: flex;
  flex-wrap: wrap;
  gap: 14px;
  justify-content: space-between;
  padding: 12px 18px;
  background: #fff;
  border-top: 1px solid var(--el-border-color, #e4e7ed);
}

.decision-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: 12px;
  color: var(--el-text-color-secondary, #606266);
}

.decision-total {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: 13px;
  color: var(--el-text-color-secondary, #606266);
}

.decision-total strong {
  font-size: 16px;
  color: #2563eb;
}

.decision-form {
  display: flex;
  flex: 1;
  gap: 8px;
  align-items: flex-end;
  min-width: 360px;
  max-width: 640px;
}

.decision-form :deep(.el-textarea) {
  flex: 1;
}

.decision-btns {
  display: flex;
  flex-shrink: 0;
  gap: 8px;
}

.tag {
  display: inline-block;
  padding: 2px 8px;
  font-size: 12px;
  font-weight: 500;
  white-space: nowrap;
  border-radius: 4px;
}

.tag-strategy {
  color: #7c3aed;
  background: #f3e8ff;
}

.tag-finance {
  color: #d97706;
  background: #fef3c7;
}

.tag-business {
  color: #2563eb;
  background: #eff6ff;
}

.tag-team {
  color: #0f766e;
  background: #ccfbf1;
}

.tag-pending {
  color: #d97706;
  background: #fef3c7;
}

.tag-passed {
  color: #16a34a;
  background: #dcfce7;
}

.tag-rejected {
  color: #dc2626;
  background: #fee2e2;
}

.tag-submitted {
  color: #4338ca;
  background: #e0e7ff;
}

.tag-ai-high {
  color: #dc2626;
  background: #fee2e2;
}

.tag-ai-warn {
  color: #d97706;
  background: #fef3c7;
}

.tag-ai-ok {
  color: #16a34a;
  background: #dcfce7;
}

.tag-gray {
  color: #64748b;
  background: #f1f5f9;
}

@media (width <= 1280px) {
  .split-layout {
    grid-template-columns: 300px minmax(720px, 1fr);
  }
}
</style>
