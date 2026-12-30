<!--
  经营合约初审（P7.2，1210 评审口径）：
  - 顶部 3 张统计卡 + 「已初审待提交」时显示批量推送校准；
  - 左侧周期/状态/关键词筛选 + 合约卡片，右侧常驻 11 列初审打分表；
  - 待初审：驳回 / 初审通过·暂存待提交；已初审待提交：修改 / 单条提交校准。
-->
<template>
  <div class="review-page initial-page">
    <div class="top-summary-row">
      <div v-loading="statsLoading" class="stats-grid">
        <FaStatsCard
          v-for="card in statCards"
          :key="card.key"
          compact
          :title="card.title"
          :description="card.description"
          :value="card.value"
          :tone="card.tone"
          clickable
          :aria-pressed="statusFilter === card.key"
          @activate="quickFilterStatus(card.key)"
        />
      </div>
      <div v-if="canBatch" class="top-action-box">
        <ElButton type="primary" :loading="batched" @click="handleBatchCalibration">
          {{ t("module_perf.initialReview.batchPush") }}
        </ElButton>
      </div>
    </div>

    <div class="split-layout">
      <FaCard class="left-pane">
        <FaSearchBar
          bare
          class="left-filters"
          :items="[
            { key: 'period', label: t('module_perf.initialReview.filterPeriod') },
            { key: 'status', label: t('module_perf.initialReview.filterStatus') },
            { key: 'keyword', label: t('table.searchBar.keyword') },
          ]"
          :show-search="false"
          :show-reset="false"
          :show-expand="false"
        >
          <template #period>
            <ElSelect v-model="periodCode" :loading="optionsLoading">
              <ElOption
                v-for="item in periods"
                :key="item.period_code"
                :label="periodShortLabel(item)"
                :value="item.period_code"
              />
            </ElSelect>
          </template>
          <template #status>
            <ElSelect v-model="statusFilter">
              <ElOption
                v-for="option in statusOptions"
                :key="option.value"
                :label="option.label"
                :value="option.value"
              />
            </ElSelect>
          </template>
          <template #keyword>
            <ElInput
              v-model="keyword"
              clearable
              :placeholder="t('module_perf.initialReview.filterKeyword')"
              @keyup.enter="loadAll"
              @clear="loadAll"
            />
          </template>
        </FaSearchBar>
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
            <FaCard
              compact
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
            </FaCard>
          </template>
        </div>
      </FaCard>

      <FaCard v-if="activeGroup" class="right-pane">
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
            <span>{{ t("module_perf.initialReview.scoreUnit") }}</span>
          </div>
        </div>

        <div class="right-body">
          <div v-if="modifyMode" class="edit-banner">
            {{ t("module_perf.initialReview.editBanner") }}
          </div>

          <div class="ai-box">
            <div class="ai-box-title">
              <button
                type="button"
                class="ai-box-trigger"
                :aria-expanded="aiExpanded"
                :aria-label="
                  aiExpanded
                    ? t('module_perf.initialReview.aiCollapse')
                    : t('module_perf.initialReview.aiExpand')
                "
                @click="aiExpanded = !aiExpanded"
              >
                <AgentAvatar
                  scene="evaluation"
                  :size="30"
                  :state="requestState(aiLoading, aiFailed, !!aiReview)"
                />
                <span>{{ t("module_perf.initialReview.aiTitle") }}</span>
                <ElTag v-if="aiTag" size="small" :type="aiTag.type" effect="plain">
                  {{ aiTag.text }}
                </ElTag>
                <ElIcon class="ai-box-chevron" :class="{ 'is-open': aiExpanded }">
                  <ArrowDown />
                </ElIcon>
              </button>
              <div class="ai-box-actions">
                <ElButton
                  v-if="canScore"
                  size="small"
                  type="primary"
                  plain
                  :loading="opinionLoading"
                  @click.stop="generateInitialOpinion"
                >
                  {{ t("module_perf.initialReview.aiGenerate") }}
                </ElButton>
                <ElButton size="small" :loading="aiLoading" @click.stop="openAiReview">
                  {{ t("module_perf.initialReview.aiRefresh") }}
                </ElButton>
              </div>
            </div>
            <div v-show="aiExpanded" class="ai-box-body">
              <template v-if="aiReview">
                <AiRuleList v-if="aiFindings.length" :items="aiFindings" compact>
                  <template #action="{ item }">
                    <ElButton
                      v-if="canScore"
                      link
                      type="primary"
                      size="small"
                      @click="appendOpinion(item)"
                    >
                      {{ t("module_perf.initialReview.aiApply") }}
                    </ElButton>
                  </template>
                </AiRuleList>
                <div v-else class="ai-ok">
                  ✓ {{ t("module_perf.initialReview.aiNoFindingsPass") }}
                </div>
              </template>
              <div v-else class="ai-empty">{{ t("module_perf.initialReview.aiEmpty") }}</div>

              <ElAlert
                v-if="opinionError"
                class="mt-2"
                type="error"
                :closable="false"
                show-icon
                :title="opinionError"
              />
              <ElAlert
                v-if="aiOpinion?.warnings.length"
                class="mt-2"
                type="warning"
                :closable="false"
                show-icon
                :title="aiOpinion.warnings.join('；')"
              />
              <div v-if="opinionSnapshot !== null" class="ai-opinion-status">
                <span>{{ t("module_perf.initialReview.aiFilled") }}</span>
                <ElTag v-if="aiOpinion?.model" size="small" type="info" effect="plain">
                  {{ aiOpinion.model }}
                </ElTag>
                <ElButton link type="warning" size="small" @click="undoInitialOpinion">
                  {{ t("module_perf.initialReview.aiUndo") }}
                </ElButton>
              </div>
              <div v-if="opinionBasis.length" class="ai-opinion-basis">
                {{ t("module_perf.initialReview.aiBasis") }}：{{ opinionBasis.join("；") }}
              </div>
            </div>
          </div>

          <div class="section-title">
            <span>{{ t("module_perf.initialReview.tableTitle") }}</span>
            <span class="muted">
              {{ t("module_perf.initialReview.scoreRequired") }}
            </span>
          </div>

          <div class="table-wrap">
            <FaMatrixTable>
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
                      :type="
                        row.attachments?.length || row.completion_description ? 'primary' : 'danger'
                      "
                      size="small"
                      @click="openProof(row)"
                    >
                      {{
                        row.attachments?.length
                          ? t("module_perf.initialReview.proofCount", {
                              count: row.attachments.length,
                            })
                          : row.completion_description
                            ? t("module_perf.initialReview.proofNote")
                            : t("module_perf.initialReview.proofMissingShort")
                      }}
                    </ElButton>
                  </td>
                  <td>
                    <ElInputNumber
                      v-model="row.review_score"
                      :disabled="!canScore || !fieldEditable('initialScore')"
                      :min="isWeighted(row) ? 0 : -100"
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
                        {{ (itemScore(row) ?? 0) > 0 && !isWeighted(row) ? "+" : ""
                        }}{{ formatScore(itemScore(row)) }}
                        {{ t("module_perf.initialReview.scoreUnit") }}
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
                  <td class="tfoot-total">
                    {{ formatScore(totalScore) }} {{ t("module_perf.initialReview.scoreUnit") }}
                  </td>
                </tr>
              </tfoot>
            </FaMatrixTable>
          </div>
        </div>

        <FaSummaryBar
          inset
          :sticky="canWrite && (activeGroup.audit_status === 'pending' || modifyMode)"
        >
          <div class="decision-summary">
            <div class="decision-total">
              {{ t("module_perf.initialReview.totalScore") }}：<strong
                >{{ formatScore(totalScore) }}
                {{ t("module_perf.initialReview.scoreUnit") }}</strong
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
          <div
            v-if="canWrite && (activeGroup.audit_status === 'pending' || modifyMode)"
            class="decision-form"
          >
            <ElInput
              v-model="auditComment"
              type="textarea"
              :rows="2"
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
          <div v-else-if="activeGroup.audit_comment" class="muted">
            {{ activeGroup.audit_comment }}
          </div>
        </FaSummaryBar>
      </FaCard>

      <FaCard v-else class="right-pane empty-detail">
        {{ t("module_perf.initialReview.emptyDetail") }}
      </FaCard>
    </div>

    <FaDialog v-model="rejectVisible" :title="t('module_perf.initialReview.reject')" width="480px">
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
    </FaDialog>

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
          <ElDescriptionsItem :label="t('module_perf.initialReview.col.target')" :span="2">
            {{ selectedItem.annual_target || "—" }}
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
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useDebounceFn } from "@vueuse/core";
import { useAuth } from "@/hooks/core/useAuth";
import { confirmAction } from "@/hooks/core/useConfirm";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import FaSummaryBar from "@/components/actions/fa-summary-bar/index.vue";
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";

import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldEditable } = usePerfFieldPermissions("score_review");

defineOptions({
  name: "ModulePerfInitialReview",
  inheritAttrs: false,
});

import { ArrowDown, Document } from "@element-plus/icons-vue";
import { formatToDateTime } from "@utils";
import { ElMessage } from "element-plus";
import PerfReviewAPI, {
  type PerfInitialReviewGroup,
  type PerfInitialReviewItem,
  type PerfInitialReviewPayload,
  type PerfInitialReviewStats,
  type PerfSelfEvalHistory,
  type InitialReviewStatus,
} from "@/api/module_perf/review";
import type { EvaluationInitialOpinion, EvaluationReview } from "@/api/module_perf/evaluation-ai";
import type { ContractAiRule } from "@/api/module_perf/contract-ai";
import PerfEvaluationAiAPI from "@/api/module_perf/evaluation-ai";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import PerfEvaluationReviewDialog from "../components/evaluation-review-dialog.vue";
import { useReviewOptions } from "../useReviewOptions";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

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

useAgentBusinessContext(() => ({
  period_code: periodCode.value || undefined,
}));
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
const aiFailed = ref(false);
const aiLoading = ref(false);
const aiReview = ref<EvaluationReview | null>(null);
const aiReviewed = ref(new Set<number>());
const aiExpanded = ref(false);
const aiOpinion = ref<EvaluationInitialOpinion | null>(null);
const opinionLoading = ref(false);
const opinionError = ref("");
const opinionSnapshot = ref<string | null>(null);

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
const aiTag = computed<{
  type: "success" | "warning" | "danger";
  text: string;
} | null>(() => {
  const summary = aiReview.value?.summary;
  if (!summary) return null;
  const fail = Number(summary.fail ?? 0);
  const warn = Number(summary.warn ?? 0);
  if (fail) {
    return {
      type: "danger",
      text: t("module_perf.initialReview.aiTagFail", { count: fail }),
    };
  }
  if (warn) {
    return {
      type: "warning",
      text: t("module_perf.initialReview.aiTagWarn", { count: warn }),
    };
  }
  return { type: "success", text: t("module_perf.initialReview.aiTagPass") };
});
const opinionBasis = computed(() => aiOpinion.value?.basis ?? []);
const statCards = computed(() => [
  {
    key: "pending",
    title: t("module_perf.initialReview.statPending"),
    value: stats.value.pending,
    description: t("module_perf.initialReview.statPendingHint"),
    tone: "warning" as const,
  },
  {
    key: "audit_passed_pending_submit",
    title: t("module_perf.initialReview.statPassed"),
    value: stats.value.audit_passed_pending_submit,
    description: t("module_perf.initialReview.statPassedHint"),
    tone: "success" as const,
  },
  {
    key: "rejected",
    title: t("module_perf.initialReview.statRejected"),
    value: stats.value.rejected,
    description: t("module_perf.initialReview.statRejectedHint"),
    tone: "danger" as const,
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

function isWeighted(item: PerfInitialReviewItem) {
  return !item.attribute || item.attribute === "权重指标";
}

function weightLabel(item: PerfInitialReviewItem) {
  if (!isWeighted(item)) return t("module_perf.initialReview.noWeight");
  if (Number(item.weight ?? 0) <= 0) return t("module_perf.initialReview.noWeight");
  return `${formatScore(item.weight)}%`;
}

function itemScore(item: PerfInitialReviewItem): number | null {
  if (item.review_score == null) return null;
  const score = Number(item.review_score);
  if (!Number.isFinite(score)) return null;
  if (!isWeighted(item)) return Number(score.toFixed(2));
  return Number(((score * Number(item.weight ?? 0)) / 100).toFixed(2));
}

function formulaHint(item: PerfInitialReviewItem) {
  return isWeighted(item)
    ? t("module_perf.initialReview.formulaWeight", { weight: formatScore(item.weight) })
    : t("module_perf.initialReview.formulaDirect");
}

function scorePlaceholder(item: PerfInitialReviewItem) {
  if (isWeighted(item)) return "0~150";
  if (item.attribute === "底限型指标") return t("module_perf.initialReview.placeholderBaseline");
  return t("module_perf.initialReview.placeholderAdjust");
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

function collectScores(group: PerfInitialReviewGroup) {
  const scores: PerfInitialReviewPayload["scores"] = [];
  const missing: string[] = [];
  for (const item of group.items) {
    if (item.review_score == null || itemScore(item) === null) {
      missing.push(item.index_code || item.index_name);
      continue;
    }
    scores.push({
      contract_target_id: item.contract_target_id,
      index_name: item.index_name,
      review_score: Number(item.review_score),
      review_note: item.review_note,
    });
  }
  if (!missing.length && scores.length) return scores;
  ElMessage.warning(
    t("module_perf.initialReview.scoreMissingBlock", {
      codes: missing.join("、"),
    })
  );
  return false;
}

async function handleApprove() {
  const group = activeGroup.value;
  if (!group || approving.value) return;
  const scores = collectScores(group);
  if (!scores) return;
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
      scores,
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
  const scores = collectScores(group);
  if (!scores) return;
  saving.value = true;
  try {
    await PerfReviewAPI.updateInitialReview(group.audit_id, {
      audit_comment: auditComment.value,
      scores,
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

// 列表重新加载或选中另一份合约时更新报告，重复点击当前合约不再请求。
let reviewSeq = 0;
watch(activeGroup, () => {
  aiVisible.value = false;
  aiReview.value = null;
  aiExpanded.value = false;
  resetInitialOpinion();
  void loadAiReview(false);
});

async function loadAiReview(showDialog: boolean) {
  const group = activeGroup.value;
  const seq = ++reviewSeq;
  aiFailed.value = false;
  aiLoading.value = Boolean(group);
  if (!group) return;
  if (showDialog) aiVisible.value = true;
  try {
    const res = await PerfEvaluationAiAPI.review({
      period_code: group.period_code,
      dept_id: group.dept_id,
      semantic: false,
      refresh: showDialog,
    });
    if (seq !== reviewSeq) return;
    aiReview.value = res.data.data;
    aiReviewed.value.add(group.dept_id);
  } catch {
    if (seq === reviewSeq) {
      aiFailed.value = true;
      aiReview.value = null;
    }
  } finally {
    if (seq === reviewSeq) aiLoading.value = false;
  }
}

function openAiReview() {
  void loadAiReview(true);
}

function resetInitialOpinion() {
  aiOpinion.value = null;
  opinionSnapshot.value = null;
  opinionError.value = "";
}

// AI 初审意见：只填充本页总初审意见框，不保存、不提交、不改评分。
async function generateInitialOpinion() {
  const group = activeGroup.value;
  if (!group || opinionLoading.value || !canScore.value) return;
  if (auditComment.value.trim()) {
    try {
      await confirmAction(t("module_perf.initialReview.aiOverwriteConfirm"));
    } catch {
      return;
    }
  }
  opinionLoading.value = true;
  opinionError.value = "";
  const previous = auditComment.value;
  try {
    const res = await PerfEvaluationAiAPI.initialOpinion({
      period_code: group.period_code,
      dept_id: group.dept_id,
      // 页面当前录入但未保存的初审分随请求发送，后端只用于本次意见，不落库。
      scores: group.items.map((item) => ({
        contract_target_id: item.contract_target_id,
        index_name: item.index_name,
        review_score: item.review_score,
        review_note: item.review_note,
      })),
    });
    if (activeGroup.value !== group) return;
    const data = res.data.data;
    aiOpinion.value = data;
    opinionSnapshot.value = previous;
    auditComment.value = data.opinion;
    aiExpanded.value = true;
    ElMessage.success(t("module_perf.initialReview.aiFilled"));
  } catch (exc: any) {
    if (activeGroup.value === group) {
      opinionError.value = exc?.message || t("module_perf.initialReview.aiGenerateFailed");
    }
  } finally {
    opinionLoading.value = false;
  }
}

function undoInitialOpinion() {
  if (opinionSnapshot.value === null) return;
  auditComment.value = opinionSnapshot.value;
  opinionSnapshot.value = null;
  aiOpinion.value = null;
  ElMessage.success(t("module_perf.initialReview.aiUndoDone"));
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

watch(periodCode, () => aiReviewed.value.clear());

watch([periodCode, statusFilter], () => {
  if (initialized.value) void loadAll();
});

watch(keyword, () => {
  if (initialized.value) void debouncedLoad();
});
</script>

<style scoped>
.top-summary-row {
  display: flex;
  gap: var(--fa-card-gap);
  align-items: stretch;
}

.top-action-box {
  display: flex;
  align-items: center;
  justify-content: flex-end;
}

.split-layout {
  display: grid;
  grid-template-columns: minmax(280px, 30%) minmax(0, 1fr);
  gap: var(--fa-card-gap);
  align-items: start;
}

.left-pane {
  position: sticky;
  top: 0;
  display: flex;
  flex-direction: column;
  max-height: calc(100vh - 190px);
  overflow: hidden;
}

.left-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 8px 12px;
  font-size: var(--font-size-caption);
  font-weight: 600;
  color: var(--el-text-color-secondary);
  border-bottom: 1px solid var(--el-border-color);
}

.left-list {
  flex: 1;
  overflow-y: auto;
}

.contract-card {
  margin: 0 0 var(--fa-card-gap);
  cursor: pointer;
}

.contract-card:hover,
.contract-card.selected {
  --fa-card-surface-border: var(--review-blue);
}

.contract-card.selected {
  background: var(--review-blue-bg);
}

.dept-row {
  display: flex;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  font-size: var(--font-size-body);
  font-weight: 600;
}

.meta,
.foot {
  display: flex;
  gap: 6px;
  justify-content: space-between;
  margin-top: 5px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.foot {
  margin-top: 6px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.card-actions {
  display: flex;
  gap: 6px;
  justify-content: flex-end;
  margin-top: 8px;
}

.pushed {
  margin-top: 8px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  text-align: right;
}

.empty-list,
.empty-detail {
  padding: 36px 16px;
  color: var(--el-text-color-secondary);
  text-align: center;
}

.right-pane.fa-card {
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow: clip;
}

.right-head {
  display: flex;
  flex-wrap: wrap;
  gap: var(--fa-card-gap);
  align-items: flex-start;
  justify-content: space-between;
  padding: 14px 18px;
  border-bottom: 1px solid var(--el-border-color);
}

.right-head-title {
  display: flex;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-h3);
  font-weight: 600;
}

.right-head-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 16px;
  margin-top: 4px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.total-score-pill {
  display: flex;
  gap: 6px;
  align-items: baseline;
  padding: 6px 14px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  background: var(--review-blue-bg);
  border: 1px solid color-mix(in srgb, var(--review-blue) 35%, var(--review-surface));
  border-radius: 8px;
}

.total-score-pill .num {
  font-size: var(--font-size-h1);
  font-weight: 700;
  color: var(--review-blue);
}

.right-body {
  padding: 14px 18px;
}

.edit-banner {
  padding: 8px 12px;
  margin-bottom: 10px;
  font-size: var(--font-size-data);
  color: var(--review-amber);
  background: var(--review-amber-bg);
  border: 1px solid color-mix(in srgb, var(--review-amber) 35%, var(--review-surface));
  border-radius: 6px;
}

.ai-box {
  padding: 12px;
  margin-bottom: 12px;
  background: var(--review-header);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.ai-box-title {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  font-size: var(--font-size-data);
  font-weight: 600;
}

.ai-box-trigger {
  display: inline-flex;
  gap: 8px;
  align-items: center;
  padding: 0;
  font: inherit;
  color: inherit;
  cursor: pointer;
  background: none;
  border: 0;
  border-radius: 4px;
}

.ai-box-trigger:focus-visible {
  outline: 2px solid var(--review-blue);
  outline-offset: 2px;
}

.ai-box-chevron {
  color: var(--el-text-color-secondary);
  transition: transform 0.18s ease;
}

.ai-box-chevron.is-open {
  transform: rotate(180deg);
}

.ai-box-actions {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

.ai-box-body {
  padding-top: 10px;
}

.ai-opinion-status {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 8px;
  align-items: center;
  margin-top: 8px;
  font-size: var(--font-size-caption);
  color: var(--review-green);
}

.ai-opinion-basis {
  margin-top: 4px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.ai-ok {
  font-size: var(--font-size-caption);
  color: var(--review-green);
}

.ai-empty {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.section-title {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin: 10px 0 8px;
  font-size: var(--font-size-data);
  font-weight: 600;
}

.muted {
  font-size: var(--font-size-caption);
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.table-wrap {
  overflow-x: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.row-missing td {
  background: var(--review-orange-bg);
}

.score-input {
  width: 108px;
}

.score-input.missing :deep(.el-input__wrapper) {
  box-shadow: 0 0 0 1px var(--review-red) inset;
}

.calc-missing {
  font-size: var(--font-size-caption);
  color: var(--review-red);
}

.text-danger {
  color: var(--review-red);
}

.text-primary {
  color: var(--review-blue);
}

.formula-hint {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.required {
  color: var(--review-red);
}

tfoot td {
  padding: 9px 10px;
  background: var(--review-header);
  border-top: 1px solid var(--el-border-color);
}

.tfoot-label {
  color: var(--el-text-color-secondary);
  text-align: right;
}

.tfoot-ok {
  font-size: var(--font-size-caption);
  color: var(--review-green);
}

.tfoot-missing {
  font-size: var(--font-size-caption);
  color: var(--review-red);
}

.tfoot-total {
  font-size: var(--font-size-h3);
  font-weight: 700;
  color: var(--review-blue);
}

.decision-summary {
  display: flex;
  flex-direction: column;
  gap: 4px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.decision-total {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  font-size: var(--font-size-data);
  color: var(--el-text-color-secondary);
}

.decision-total strong {
  font-size: var(--font-size-h3);
  color: var(--review-blue);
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
  font-size: var(--font-size-caption);
  font-weight: 500;
  white-space: nowrap;
  border-radius: 4px;
}

.tag-strategy {
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.tag-finance {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

.tag-business {
  color: var(--review-blue);
  background: var(--review-blue-bg);
}

.tag-team {
  color: var(--review-teal);
  background: var(--review-teal-bg);
}

.tag-pending {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

.tag-passed {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.tag-rejected {
  color: var(--review-red);
  background: var(--review-red-bg);
}

.tag-submitted {
  color: var(--review-purple);
  background: var(--review-purple-bg);
}

.tag-ai-ok {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.tag-gray {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

@container (width < 940px) {
  .split-layout {
    grid-template-columns: minmax(0, 1fr);
  }

  .left-pane {
    position: static;
    max-height: 380px;
  }
}
</style>
