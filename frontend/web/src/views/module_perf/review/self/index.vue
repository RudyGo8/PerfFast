<!--
  完成情况录入（P7.1，1210 评审口径）：
  - 顶部上下文栏 + 三方并行填报进度卡 + 9 列主表 + 固定底部操作条；
  - 财务/人力BP 由后端强制行级过滤；辅助编辑者只代填业务/战略，不能提交初审；
  - 保存草稿与上传分离，被考核人/乙方核对后提交初审。
-->
<template>
  <div class="review-page self-page">
    <FaSearchBar
      class="context-bar"
      :items="[
        { key: 'period', label: t('module_perf.selfEvaluation.filterPeriod') },
        { key: 'dept', label: t('module_perf.selfEvaluation.filterDept') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #period>
        <ElSelect
          v-model="periodCode"
          class="context-select"
          :loading="optionsLoading"
          :placeholder="t('module_perf.selfEvaluation.filterPeriod')"
        >
          <ElOption
            v-for="item in periods"
            :key="item.period_code"
            :label="periodLabel(item)"
            :value="item.period_code"
          />
        </ElSelect>
      </template>
      <template #dept>
        <ElSelect
          v-model="deptId"
          class="context-select"
          :loading="optionsLoading"
          :placeholder="t('module_perf.selfEvaluation.filterDept')"
        >
          <ElOption
            v-for="item in depts"
            :key="item.id"
            :label="deptLabel(item)"
            :value="item.id"
          />
        </ElSelect>
      </template>
      <template #extra>
        <span v-if="data" class="context-meta">
          {{ t("module_perf.selfEvaluation.partyB") }}：{{ data.party_b_name || "—" }} ·
          {{ t("module_perf.selfEvaluation.emt") }}：{{ data.emt_name || "—" }}
        </span>
      </template>
      <template #actions>
        <span class="tag" :class="statusTagClass">{{ statusLabel }}</span>
        <ElButton v-if="roleView !== 'readonly'" @click="referenceVisible = true">
          {{ t("module_perf.selfEvaluation.referenceData") }}
        </ElButton>
      </template>
    </FaSearchBar>
    <div v-if="banner" class="banner" :class="`banner-${banner.tone}`">
      <span>{{ banner.text }}</span>
      <span v-if="banner.extra">{{ banner.extra }}</span>
    </div>

    <div class="stats-grid progress-grid">
      <FaStatsCard
        v-for="card in progressCards"
        :key="card.key"
        layout="kpi"
        compact
        :title="card.title"
        :value="
          t('module_perf.selfEvaluation.progressCount', { done: card.done, total: card.total })
        "
        :description="card.sub"
        :tone="card.tone"
        :icon="card.icon"
        :trend="{ label: card.status, tone: card.tone }"
      />
    </div>

    <FaCard v-loading="loading" class="table-card">
      <ElAlert v-if="error" type="error" :closable="false" show-icon>
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadData">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>

      <div v-else-if="!loading && items.length === 0" class="empty-cell">
        {{ t("module_perf.selfEvaluation.empty") }}
      </div>

      <div v-else class="table-wrap">
        <FaMatrixTable>
          <thead>
            <tr>
              <th>{{ t("module_perf.selfEvaluation.col.code") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.index") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.target") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.type") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.attribute") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.cap") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.weight") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.actualCompletion") }}</th>
              <th>{{ t("module_perf.selfEvaluation.col.proof") }}</th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="row in items"
              :key="row.contract_target_id ?? row.index_name"
              :class="rowClass(row)"
            >
              <td>
                <strong>{{ row.index_code || "—" }}</strong>
              </td>
              <td>
                <strong>{{ row.index_name }}</strong>
              </td>
              <td>{{ row.annual_target || "—" }}</td>
              <td>
                <span class="tag" :class="typeTagClass(row.index_category)">
                  {{ row.index_category || "—" }}
                </span>
              </td>
              <td>
                <span class="tag tag-gray">{{ row.attribute || "—" }}</span>
              </td>
              <td class="cap-cell">{{ capLabel(row) }}</td>
              <td>
                <strong>{{ weightLabel(row) }}</strong>
              </td>
              <td>
                <div v-if="editable && rowWritable(row)" class="actual-cell">
                  <ElInput
                    v-model="row.actual_value"
                    class="actual-input"
                    :placeholder="t('module_perf.selfEvaluation.actualPlaceholder')"
                  />
                  <span class="unit">{{ actualUnit(row) }}</span>
                </div>
                <div v-else class="actual-cell readonly">
                  <span class="actual-value">{{ row.actual_value || "—" }}</span>
                  <span class="unit">{{ actualUnit(row) }}</span>
                </div>
              </td>
              <td>
                <div class="proof-cell">
                  <div class="proof-comment" :class="{ muted: !row.completion_description }">
                    {{
                      row.completion_description ||
                      t("module_perf.selfEvaluation.proofMissingComment")
                    }}
                  </div>
                  <div class="proof-foot">
                    <span class="attachment-count" :class="{ missing: !row.attachments?.length }">
                      {{
                        t("module_perf.selfEvaluation.proofCount", {
                          count: row.attachments?.length ?? 0,
                        })
                      }}
                    </span>
                    <ElButton link type="primary" size="small" @click="openProof(row)">
                      {{
                        editable && rowWritable(row)
                          ? t("module_perf.selfEvaluation.editProof")
                          : t("module_perf.selfEvaluation.viewProof")
                      }}
                    </ElButton>
                  </div>
                </div>
              </td>
            </tr>
          </tbody>
        </FaMatrixTable>
      </div>
    </FaCard>

    <FaSummaryBar
      v-if="data"
      :sticky="canActState && Boolean(data.can_save || data.can_submit || canUpload)"
    >
      <strong>{{ statusLabel }}</strong>
      <div v-if="roleView !== 'readonly'" class="footer-hint">{{ footerHint }}</div>
      <template v-if="roleView !== 'readonly' && canActState" #actions>
        <ElButton v-if="canActState && data?.can_save" :loading="saving" @click="handleSave">
          {{ t("module_perf.selfEvaluation.saveDraft") }}
        </ElButton>
        <ElButton
          v-if="canActState && canUpload && uploadTypes.length === 1"
          type="success"
          :loading="uploading"
          @click="handleUpload(uploadTypes[0] as UploadType)"
        >
          {{ t("module_perf.selfEvaluation.upload") }}
        </ElButton>
        <ElDropdown
          v-else-if="canActState && canUpload"
          trigger="click"
          @command="(command: string) => handleUpload(command as UploadType)"
        >
          <ElButton type="success" :loading="uploading">
            {{ t("module_perf.selfEvaluation.upload") }}
            <ElIcon class="ml-1"><ArrowDown /></ElIcon>
          </ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem v-for="type in uploadTypes" :key="type" :command="type">
                {{ uploadTypeLabel(type) }}
              </ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <ElButton
          v-if="canActState && data?.can_submit"
          type="primary"
          :loading="submitting"
          @click="handleSubmit"
        >
          {{ t("module_perf.selfEvaluation.submit") }}
        </ElButton>
      </template>
    </FaSummaryBar>

    <FaDrawer v-model="proofVisible" :title="proofTitle" size="520px" @close="closeProof">
      <div v-if="selectedRow" class="proof-drawer">
        <div class="form-group">
          <label>{{ t("module_perf.selfEvaluation.col.target") }}</label>
          <input :value="selectedRow.annual_target || '—'" disabled />
        </div>
        <div class="form-group">
          <label>{{ t("module_perf.selfEvaluation.col.actualCompletion") }}</label>
          <input
            :value="
              selectedRow.actual_value
                ? [selectedRow.actual_value, actualUnit(selectedRow)].filter(Boolean).join(' ')
                : t('module_perf.selfEvaluation.actualPending')
            "
            disabled
          />
        </div>
        <div class="form-group">
          <label
            >{{ t("module_perf.selfEvaluation.proofComment") }}
            {{ proofEditable ? "*" : "" }}</label
          >
          <ElInput
            v-model="selectedRow.completion_description"
            type="textarea"
            :rows="4"
            :disabled="!proofEditable || !fieldEditable('selfEvalDesc')"
            :placeholder="t('module_perf.selfEvaluation.proofPlaceholder')"
          />
        </div>
        <div v-if="canAiDraft" class="self-ai">
          <div class="self-ai__head">
            <span class="self-ai__title">
              {{ t("module_perf.selfEvaluation.ai.title") }}
              <FaInfoTip :content="t('module_perf.selfEvaluation.ai.hint')" />
            </span>
          </div>
          <div class="self-ai__bar">
            <span class="self-ai__avatar">
              <AgentAvatar scene="evaluation" :state="aiAvatarState" />
            </span>
            <ElInput
              v-model="aiNote"
              :disabled="aiLoading"
              :placeholder="t('module_perf.selfEvaluation.ai.notePlaceholder')"
              maxlength="500"
              clearable
              @keydown.enter.stop.prevent="generateAiDraft"
            />
            <ElButton
              color="var(--ai-avatar-evaluation-deep)"
              :loading="aiLoading"
              :disabled="!canAiDraft || aiLoading"
              @click="generateAiDraft"
            >
              {{ t("module_perf.selfEvaluation.ai.generate") }}
            </ElButton>
          </div>
          <ElAlert
            v-if="aiError"
            class="mt-2"
            type="error"
            :closable="false"
            show-icon
            :title="aiError"
          />
          <ElAlert
            v-if="aiNotice"
            class="mt-2"
            type="warning"
            :closable="false"
            show-icon
            :title="aiNotice"
          />
          <div v-if="aiSnapshot !== null" class="self-ai__undo">
            <span>{{ t("module_perf.selfEvaluation.ai.filled") }}</span>
            <ElButton link type="primary" size="small" @click="undoAiDraft">
              {{ t("module_perf.selfEvaluation.ai.undo") }}
            </ElButton>
          </div>
        </div>
        <div class="form-group">
          <label>{{ t("module_perf.selfEvaluation.attachments") }}</label>
          <div v-if="(selectedRow.attachments ?? []).length" class="file-list">
            <span
              v-for="(file, index) in selectedRow.attachments"
              :key="`${selectedRow.contract_target_id}-file-${index}`"
              class="file-pill"
            >
              <ElIcon><Document /></ElIcon>
              <ElLink type="primary" :href="file.url" target="_blank">{{ file.name }}</ElLink>
              <ElButton
                v-if="proofEditable && fieldEditable('attachments')"
                link
                type="danger"
                size="small"
                @click="removeAttachment(selectedRow, Number(index))"
              >
                {{ t("module_perf.selfEvaluation.removeAttachment") }}
              </ElButton>
            </span>
          </div>
          <span v-else class="proof-empty">{{ t("module_perf.selfEvaluation.proofEmpty") }}</span>
          <div v-if="proofEditable && fieldEditable('attachments')" class="mt-2">
            <ElUpload
              :show-file-list="false"
              :http-request="(options) => uploadAttachment(options, selectedRow!)"
              :disabled="uploadingRow === selectedRow.contract_target_id"
            >
              <ElButton size="small" :loading="uploadingRow === selectedRow.contract_target_id">
                {{ t("module_perf.selfEvaluation.uploadAttachment") }}
              </ElButton>
            </ElUpload>
          </div>
        </div>
      </div>
      <template #footer>
        <ElButton @click="proofVisible = false">
          {{ proofEditable ? t("common.cancel") : t("common.close") }}
        </ElButton>
        <ElButton v-if="proofEditable" type="primary" :loading="saving" @click="handleSave">
          {{ t("module_perf.selfEvaluation.saveProof") }}
        </ElButton>
      </template>
    </FaDrawer>

    <FaDrawer
      v-model="referenceVisible"
      :title="t('module_perf.selfEvaluation.referenceTitle')"
      size="640px"
      @close="referenceVisible = false"
    >
      <div class="pb-4">
        <ElEmpty
          v-if="!evidenceList.length"
          :image-size="60"
          :description="t('module_perf.selfEvaluation.referenceEmpty')"
        />
        <div
          v-for="evidence in evidenceList"
          :key="evidence.demand_id"
          class="mb-3 rounded-md border border-(--el-border-color-lighter) p-3"
        >
          <div class="flex flex-wrap items-center justify-between gap-2">
            <b class="text-sm">{{ evidence.demand_content }}</b>
            <div class="flex items-center gap-1">
              <ElTag v-if="evidence.is_overdue" size="small" type="danger">
                {{ t("module_perf.selfEvaluation.evidenceOverdue") }}
              </ElTag>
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
  </div>
</template>

<script setup lang="ts">
import FaSummaryBar from "@/components/actions/fa-summary-bar/index.vue";
import "../review-layout.scss";
import FaCard from "@/components/cards/fa-card/index.vue";

import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldEditable } = usePerfFieldPermissions("self_evaluation");

defineOptions({
  name: "ModulePerfSelfEvaluation",
  inheritAttrs: false,
});

import { computed, nextTick, onMounted, ref, watch } from "vue";
import { useI18n } from "vue-i18n";
import { useRoute } from "vue-router";
import type { AxiosResponse } from "axios";
import { ArrowDown, Document } from "@element-plus/icons-vue";
import type { UploadRequestOptions } from "element-plus";
import { ElMessage } from "element-plus";
import { request } from "@utils";
import PerfReviewAPI, {
  PERF_REVIEW_API_READY,
  type PerfReviewDeptOption,
  type PerfSelfEvalEvidence,
  type PerfSelfEvalItem,
  type PerfSelfEvalList,
  type PerfSelfEvalPayload,
  type SelfEvalRecordStatus,
} from "@/api/module_perf/review";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
import { useReviewOptions } from "../useReviewOptions";
import { preferredDraftText } from "../evaluation-ai";
import { useAgentBusinessContext } from "@/components/ai-agent/context";
import { confirmAction } from "@/hooks/core/useConfirm";
import PerfEvaluationAiAPI from "@/api/module_perf/evaluation-ai";

type UploadType = "finance" | "hrbp" | "assistant";
type RoleView = "admin" | "partyB" | "assistant" | "finance" | "hrbp" | "ops" | "readonly";

const FINANCE_TYPE = "财务指标";
const TEAM_TYPES = ["团队管理指标", "团队管理与个人成长指标"];
const BUSINESS_TYPES = ["业务指标", "战略指标"];

const { t } = useI18n();
const route = useRoute();

const {
  periods,
  depts,
  loading: optionsLoading,
  loadOptions,
  defaultPeriodCode,
  periodLabel,
} = useReviewOptions();
const periodCode = ref("");
let initialized = false;
const deptId = ref<number>();

// AI 问答共享当前周期与部门，切换筛选后下一次提问立即生效。
useAgentBusinessContext(() => ({
  period_code: periodCode.value || undefined,
  dept_id: deptId.value,
}));
const data = ref<PerfSelfEvalList>();
const items = computed(() => (data.value?.groups ?? []).flatMap((group) => group.items));
const loading = ref(false);
const error = ref(false);
const saving = ref(false);
const submitting = ref(false);
const uploading = ref(false);
const uploadingRow = ref<number | null>(null);
const proofVisible = ref(false);
const referenceVisible = ref(false);
const selectedRow = ref<PerfSelfEvalItem>();

const recordStatus = computed<SelfEvalRecordStatus>(() => data.value?.overall_status ?? "locked");
const rejectReason = computed(
  () => items.value.find((item) => item.reject_reason)?.reject_reason ?? ""
);
const editable = computed(
  () =>
    (recordStatus.value === "self_evaluating" || recordStatus.value === "rejected") &&
    data.value?.can_save === true
);
const uploadTypes = computed<UploadType[]>(() => (data.value?.upload_types ?? []) as UploadType[]);
const canUpload = computed(() => editable.value && uploadTypes.value.length > 0);
const canActState = computed(
  () => recordStatus.value === "self_evaluating" || recordStatus.value === "rejected"
);
const roleView = computed<RoleView>(() => {
  if (data.value?.is_admin) return "admin";
  const roles = data.value?.role_codes ?? [];
  if (data.value?.can_submit || roles.includes("dept_head")) return "partyB";
  if (uploadTypes.value.includes("finance") || roles.includes("finance")) return "finance";
  if (uploadTypes.value.includes("hrbp") || roles.includes("hrbp")) return "hrbp";
  if (uploadTypes.value.includes("assistant") || roles.includes("editor")) return "assistant";
  if (roles.includes("president_office_ops") || data.value?.can_save) return "ops";
  return "readonly";
});
const proofEditable = computed(
  () => !!selectedRow.value && editable.value && rowWritable(selectedRow.value)
);
const proofTitle = computed(() =>
  selectedRow.value
    ? `${selectedRow.value.index_code || "—"} · ${selectedRow.value.index_name}`
    : t("module_perf.selfEvaluation.proofTitle")
);

// AI 智评：只填充当前本地表单，不保存、不提交、不修改评分。
const aiNote = ref("");
const aiLoading = ref(false);
const aiError = ref("");
const aiNotice = ref("");
const aiSnapshot = ref<string | null>(null);
const canAiDraft = computed(
  () =>
    proofEditable.value &&
    fieldEditable("selfEvalDesc") &&
    Boolean(periodCode.value) &&
    Boolean(deptId.value)
);
const aiAvatarState = computed(() =>
  requestState(aiLoading.value, Boolean(aiError.value), aiSnapshot.value !== null)
);

function resetAiDraft() {
  aiNote.value = "";
  aiError.value = "";
  aiNotice.value = "";
  aiSnapshot.value = null;
}

async function generateAiDraft() {
  const row = selectedRow.value;
  if (!row || aiLoading.value || !canAiDraft.value) return;
  if ((row.completion_description ?? "").trim()) {
    try {
      await confirmAction(t("module_perf.selfEvaluation.ai.overwriteConfirm"));
    } catch {
      return;
    }
  }
  aiLoading.value = true;
  aiError.value = "";
  aiNotice.value = "";
  const targetId = row.contract_target_id;
  try {
    const response = await PerfEvaluationAiAPI.selfDraft({
      period_code: periodCode.value,
      dept_id: Number(deptId.value),
      target_ids: targetId != null ? [targetId] : undefined,
      semantic: true,
      note: aiNote.value.trim(),
      // 页面未保存的实际值是本次填报现状；后端只用于本次草稿，不落库。
      actual_value: targetId != null ? (row.actual_value ?? "") : undefined,
    });
    if (selectedRow.value !== row || !proofVisible.value) return;
    const result = response.data.data;
    const suggestion =
      targetId != null
        ? result.items.find((item) => item.contract_target_id === targetId)
        : result.items.find((item) => item.index_name === row.index_name);
    if (!suggestion) throw new Error(t("module_perf.selfEvaluation.ai.noDraft"));
    if (suggestion.missing.includes("实际完成值")) {
      aiError.value = t("module_perf.selfEvaluation.ai.missingActual");
      return;
    }
    const text = preferredDraftText(suggestion);
    if (!text) throw new Error(t("module_perf.selfEvaluation.ai.noDraft"));
    aiSnapshot.value = row.completion_description ?? "";
    row.completion_description = text;
    // 缺失项用页内可操作提示，避免与后端汇总提示重复。
    const notices = result.warnings.filter((warning) => !warning.startsWith("部分指标缺少"));
    if (suggestion.missing.includes("目标值")) {
      notices.push(t("module_perf.selfEvaluation.ai.missingTarget"));
    }
    if (suggestion.missing.includes("数据证据")) {
      notices.push(t("module_perf.selfEvaluation.ai.missingEvidence"));
    } else if (suggestion.evidence_status === "pending") {
      notices.push(t("module_perf.selfEvaluation.ai.evidencePending"));
    } else if (suggestion.evidence_status === "conflict") {
      notices.push(t("module_perf.selfEvaluation.ai.evidenceConflict"));
    }
    aiNotice.value = [...new Set(notices)].join("；");
    ElMessage.success(t("module_perf.selfEvaluation.ai.filled"));
  } catch (exc: any) {
    if (selectedRow.value === row) {
      aiError.value = exc?.message || t("module_perf.selfEvaluation.ai.generateFailed");
    }
  } finally {
    aiLoading.value = false;
  }
}

function undoAiDraft() {
  const row = selectedRow.value;
  if (!row || aiSnapshot.value === null) return;
  row.completion_description = aiSnapshot.value;
  aiSnapshot.value = null;
  aiNotice.value = "";
  ElMessage.success(t("module_perf.selfEvaluation.ai.undoDone"));
}

const progress = computed(() => {
  const source = data.value?.progress;
  if (source) return source;
  const count = (types: string[]) => {
    const rows = items.value.filter((item) => types.includes(item.index_category ?? ""));
    return {
      total: rows.length,
      completed: rows.filter((item) => isCompleted(item)).length,
    };
  };
  const finance = count([FINANCE_TYPE]);
  const team = count(TEAM_TYPES);
  const business = count(BUSINESS_TYPES);
  return {
    finance_total: finance.total,
    finance_completed: finance.completed,
    team_total: team.total,
    team_completed: team.completed,
    business_total: business.total,
    business_completed: business.completed,
  };
});

const progressCards = computed(() => [
  {
    key: "finance",
    title: t("module_perf.selfEvaluation.financeCard"),
    done: progress.value.finance_completed,
    total: progress.value.finance_total,
    status: cardStatus(
      progress.value.finance_completed,
      progress.value.finance_total,
      data.value?.finance_uploaded,
      "finance"
    ),
    tone: cardTone(
      progress.value.finance_completed,
      progress.value.finance_total,
      data.value?.finance_uploaded
    ),
    icon: "ri:money-cny-circle-line",
    sub: t("module_perf.selfEvaluation.financeOwner"),
    type: "finance" as UploadType,
  },
  {
    key: "team",
    title: t("module_perf.selfEvaluation.teamCard"),
    done: progress.value.team_completed,
    total: progress.value.team_total,
    status: cardStatus(
      progress.value.team_completed,
      progress.value.team_total,
      data.value?.hrbp_uploaded,
      "hrbp"
    ),
    tone: cardTone(
      progress.value.team_completed,
      progress.value.team_total,
      data.value?.hrbp_uploaded
    ),
    icon: "ri:team-line",
    sub: t("module_perf.selfEvaluation.teamOwner"),
    type: "hrbp" as UploadType,
  },
  {
    key: "business",
    title: t("module_perf.selfEvaluation.businessCard"),
    done: progress.value.business_completed,
    total: progress.value.business_total,
    status: cardStatus(
      progress.value.business_completed,
      progress.value.business_total,
      data.value?.assistant_uploaded,
      "assistant"
    ),
    tone: cardTone(
      progress.value.business_completed,
      progress.value.business_total,
      data.value?.assistant_uploaded,
      true
    ),
    icon: "ri:bar-chart-grouped-line",
    sub: t("module_perf.selfEvaluation.businessOwner"),
    type: "assistant" as UploadType,
  },
]);

const statusLabel = computed(() => {
  if (recordStatus.value === "locked") return t("module_perf.selfEvaluation.status.locked");
  return t(STATUS_KEYS[recordStatus.value]);
});
const statusTagClass = computed(() => {
  return {
    locked: "tag-gray",
    self_evaluating: "tag-warn",
    submitted: "tag-ok",
    rejected: "tag-danger",
    archived: "tag-gray",
  }[recordStatus.value];
});

const allFilled = computed(
  () =>
    progress.value.finance_completed === progress.value.finance_total &&
    progress.value.team_completed === progress.value.team_total &&
    progress.value.business_completed === progress.value.business_total
);

const banner = computed<{ tone: string; text: string; extra?: string } | null>(() => {
  if (recordStatus.value === "locked") {
    return {
      tone: "warn",
      text: `${t("module_perf.selfEvaluation.lockedTitle")}：${t("module_perf.selfEvaluation.lockedHint")}`,
    };
  }
  if (recordStatus.value === "rejected") {
    return {
      tone: "danger",
      text: rejectReason.value
        ? `${t("module_perf.selfEvaluation.rejectReason")}：${rejectReason.value}`
        : t("module_perf.selfEvaluation.rejectReason"),
      extra: t("module_perf.selfEvaluation.rejectedExtra"),
    };
  }
  if (recordStatus.value === "submitted" || recordStatus.value === "archived") return null;
  const content: Record<RoleView, string> = {
    admin: t("module_perf.selfEvaluation.banner.admin"),
    partyB: "",
    assistant: t("module_perf.selfEvaluation.banner.assistant"),
    finance: t("module_perf.selfEvaluation.banner.finance", {
      visible: items.value.length,
      total:
        progress.value.finance_total + progress.value.team_total + progress.value.business_total,
    }),
    hrbp: t("module_perf.selfEvaluation.banner.hrbp", {
      visible: items.value.length,
      total:
        progress.value.finance_total + progress.value.team_total + progress.value.business_total,
    }),
    ops: t("module_perf.selfEvaluation.banner.ops"),
    readonly: t("module_perf.selfEvaluation.banner.readonly"),
  };
  const text = content[roleView.value];
  if (!text) return null;
  return { tone: roleView.value === "assistant" ? "warn" : "info", text };
});

const footerHint = computed(() => {
  if (recordStatus.value === "locked") return t("module_perf.selfEvaluation.footer.locked");
  if (recordStatus.value === "submitted") return t("module_perf.selfEvaluation.footer.submitted");
  if (recordStatus.value === "archived") return t("module_perf.selfEvaluation.footer.archived");
  if (roleView.value === "finance") {
    return progress.value.finance_completed === progress.value.finance_total
      ? t("module_perf.selfEvaluation.footer.financeDone")
      : t("module_perf.selfEvaluation.footer.financePending");
  }
  if (roleView.value === "hrbp") {
    return progress.value.team_completed === progress.value.team_total
      ? t("module_perf.selfEvaluation.footer.hrbpDone")
      : t("module_perf.selfEvaluation.footer.hrbpPending");
  }
  if (roleView.value === "assistant") {
    return progress.value.business_completed === progress.value.business_total
      ? t("module_perf.selfEvaluation.footer.assistantDone")
      : t("module_perf.selfEvaluation.footer.assistantPending");
  }
  if (roleView.value === "ops") return t("module_perf.selfEvaluation.footer.ops");
  if (roleView.value === "admin") return t("module_perf.selfEvaluation.footer.admin");
  return allFilled.value
    ? t("module_perf.selfEvaluation.footer.allDone")
    : t("module_perf.selfEvaluation.footer.pending");
});

const evidenceList = computed(() => {
  const map = new Map<number, PerfSelfEvalEvidence>();
  for (const item of items.value) {
    for (const evidence of item.evidence ?? []) {
      if (!map.has(evidence.demand_id)) map.set(evidence.demand_id, evidence);
    }
  }
  return [...map.values()];
});

function isCompleted(item: PerfSelfEvalItem) {
  return Boolean((item.actual_value ?? "").trim());
}

function cardStatus(done: number, total: number, uploaded: boolean | undefined, type: UploadType) {
  if (total === 0) return t("module_perf.selfEvaluation.cardStatus.noItems");
  if (done < total) return t("module_perf.selfEvaluation.cardStatus.pending");
  if (uploaded) {
    return type === "assistant"
      ? t("module_perf.selfEvaluation.cardStatus.assistantUploaded")
      : t("module_perf.selfEvaluation.cardStatus.uploaded");
  }
  return type === "assistant"
    ? t("module_perf.selfEvaluation.cardStatus.filled")
    : t("module_perf.selfEvaluation.cardStatus.filledPendingUpload");
}

/** 卡片强调色与状态文字同源：无指标=灰、未完成=警示、已完成=成功（辅助编辑无需上传）。 */
function cardTone(
  done: number,
  total: number,
  uploaded: boolean | undefined,
  assistant = false
): "info" | "success" | "warning" {
  if (total === 0) return "info";
  if (done < total) return "warning";
  if (uploaded || assistant) return "success";
  return "warning";
}

function rowWritable(item: PerfSelfEvalItem): boolean {
  if (!editable.value) return false;
  const types = data.value?.index_write_types;
  return !types || types.includes(item.index_category ?? "");
}

function rowClass(item: PerfSelfEvalItem) {
  return editable.value && rowWritable(item) ? "row-editable" : "row-locked";
}

function weightLabel(item: PerfSelfEvalItem) {
  if ((item.attribute ?? "权重指标") !== "权重指标" || Number(item.weight ?? 0) <= 0) {
    return t("module_perf.selfEvaluation.noWeight");
  }
  return `${formatNumber(item.weight)}%`;
}

function capLabel(item: PerfSelfEvalItem) {
  if (item.cap_score == null) return "—";
  if (item.attribute === "红黑榜指标") return t("module_perf.selfEvaluation.capRanked");
  const value = `${formatNumber(item.cap_score)}%`;
  return item.attribute === "底限型指标"
    ? t("module_perf.selfEvaluation.capFloor", { value })
    : value;
}

function formatNumber(value?: number | string | null) {
  const num = Number(value ?? 0);
  return Number.isFinite(num) ? String(Number(num.toFixed(2))) : "0";
}

function actualUnit(row: PerfSelfEvalItem) {
  const value = row.actual_value?.trim();
  if (value && !/^[+-]?[\d,]+(?:\.\d+)?$/.test(value)) return "";
  return row.annual_target?.trim().match(/\d\s*([^\d\s,.]+)$/)?.[1] ?? "";
}

function typeTagClass(category?: string) {
  if (category === "战略指标") return "tag-strategy";
  if (category === FINANCE_TYPE) return "tag-finance";
  if (TEAM_TYPES.includes(category ?? "")) return "tag-team";
  if (BUSINESS_TYPES.includes(category ?? "")) return "tag-business";
  return "tag-gray";
}

function uploadTypeLabel(type: UploadType) {
  return {
    finance: t("module_perf.selfEvaluation.financeCard"),
    hrbp: t("module_perf.selfEvaluation.teamCard"),
    assistant: t("module_perf.selfEvaluation.businessCard"),
  }[type];
}

function deptLabel(dept: PerfReviewDeptOption) {
  return dept.head_name ? `${dept.name}（${dept.head_name}）` : dept.name;
}

function openProof(row: PerfSelfEvalItem) {
  selectedRow.value = row;
  proofVisible.value = true;
  resetAiDraft();
}

function closeProof() {
  proofVisible.value = false;
  resetAiDraft();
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
    if (!file?.file_url) throw new Error(t("module_perf.selfEvaluation.uploadFailed"));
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

function buildPayload(): PerfSelfEvalPayload {
  return {
    period_code: periodCode.value,
    dept_id: Number(deptId.value),
    items: items.value.filter(rowWritable).map((item) => ({
      contract_target_id: item.contract_target_id ?? null,
      index_name: item.index_name ?? "",
      actual_value: fieldEditable("actualValue") ? (item.actual_value ?? "") : undefined,
      completion_description: fieldEditable("selfEvalDesc")
        ? (item.completion_description ?? "")
        : undefined,
      attachments: fieldEditable("attachments") ? (item.attachments ?? []) : undefined,
    })),
  };
}

let loadSeq = 0;

async function loadData() {
  if (!PERF_REVIEW_API_READY || !periodCode.value) return;
  const seq = ++loadSeq;
  loading.value = true;
  error.value = false;
  try {
    const res = await PerfReviewAPI.listSelfEvaluation({
      period_code: periodCode.value,
      dept_id: deptId.value,
    });
    if (seq !== loadSeq) return;
    data.value = res.data.data;
    if (!data.value?.dept_id) error.value = true;
  } catch {
    if (seq === loadSeq) error.value = true;
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

async function handleSave() {
  if (saving.value || !editable.value) return;
  saving.value = true;
  try {
    await PerfReviewAPI.saveSelfEvaluation(buildPayload());
    ElMessage.success(t("module_perf.selfEvaluation.saveSuccess"));
    proofVisible.value = false;
    await loadData();
  } finally {
    saving.value = false;
  }
}

async function handleUpload(type: UploadType) {
  if (uploading.value || !canUpload.value) return;
  const rows =
    type === "finance"
      ? items.value.filter((item) => item.index_category === FINANCE_TYPE)
      : type === "hrbp"
        ? items.value.filter((item) => TEAM_TYPES.includes(item.index_category ?? ""))
        : items.value.filter((item) => BUSINESS_TYPES.includes(item.index_category ?? ""));
  const missing = rows.filter((item) => !isCompleted(item));
  if (missing.length) {
    ElMessage.warning(t("module_perf.selfEvaluation.uploadMissing", { count: missing.length }));
    return;
  }
  try {
    await confirmAction(
      t("module_perf.selfEvaluation.uploadConfirm", { type: uploadTypeLabel(type) })
    );
  } catch {
    return;
  }
  uploading.value = true;
  try {
    await PerfReviewAPI.uploadSelfEvaluation({ ...buildPayload(), upload_type: type });
    ElMessage.success(
      t("module_perf.selfEvaluation.uploadedSuccess", { type: uploadTypeLabel(type) })
    );
    await loadData();
  } finally {
    uploading.value = false;
  }
}

async function handleSubmit() {
  if (submitting.value || !data.value?.can_submit) return;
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

const STATUS_KEYS: Record<SelfEvalRecordStatus, string> = {
  locked: "module_perf.selfEvaluation.status.locked",
  self_evaluating: "module_perf.selfEvaluation.status.selfEvaluating",
  submitted: "module_perf.selfEvaluation.status.submitted",
  rejected: "module_perf.selfEvaluation.status.rejected",
  archived: "module_perf.selfEvaluation.status.archived",
};

onMounted(async () => {
  await loadFieldPermissions();
  await loadOptions();
  const queryPeriodId = Number(route.query.period_id);
  const queryDeptId = Number(route.query.dept_id);
  const queryPeriod = periods.value.find((item) => item.id === queryPeriodId);
  const queryDept = depts.value.find((item) => item.id === queryDeptId);
  periodCode.value = queryPeriod?.period_code ?? defaultPeriodCode();
  deptId.value = queryDept?.id;
  await loadData();
  deptId.value ??= data.value?.dept_id ?? depts.value[0]?.id;
  await nextTick();
  initialized = true;
});

watch([periodCode, deptId], () => {
  if (initialized) void loadData();
});
</script>

<style scoped>
.context-meta {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary, #909399);
}

.banner {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px 14px;
  font-size: var(--font-size-data);
  border-radius: 8px;
}

.banner-warn {
  color: var(--review-amber);
  background: var(--review-amber-bg);
  border: 1px solid color-mix(in srgb, var(--review-amber) 35%, var(--review-surface));
}

.banner-danger {
  color: var(--review-red);
  background: var(--review-red-bg);
  border: 1px solid color-mix(in srgb, var(--review-red) 35%, var(--review-surface));
}

.banner-info {
  color: var(--review-blue);
  background: var(--review-blue-bg);
  border: 1px solid color-mix(in srgb, var(--review-blue) 35%, var(--review-surface));
}

.table-card {
  min-height: 160px;
  overflow: hidden;
}

.table-wrap {
  overflow-x: auto;
}

tr.row-locked td {
  background: var(--review-header);
}

.cap-cell {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary, #606266);
  white-space: nowrap;
}

.actual-cell {
  display: flex;
  gap: 4px;
  align-items: center;
}

.actual-input {
  width: 108px;
}

.actual-value {
  font-weight: 600;
}

.unit {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary, #909399);
  white-space: nowrap;
}

.proof-cell {
  max-width: 240px;
}

.proof-comment {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular, #606266);
  white-space: nowrap;
}

.proof-comment.muted {
  color: var(--el-text-color-secondary, #909399);
}

.proof-foot {
  display: flex;
  gap: 6px;
  align-items: center;
  margin-top: 3px;
}

.attachment-count {
  font-size: var(--font-size-caption);
  color: var(--review-blue);
  white-space: nowrap;
}

.attachment-count.missing {
  color: var(--review-amber);
}

.empty-cell {
  padding: 36px 16px;
  color: var(--el-text-color-secondary, #909399);
  text-align: center;
}

.footer-hint {
  font-size: var(--font-size-data);
  color: var(--el-text-color-secondary, #606266);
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

.tag-ok {
  color: var(--review-green);
  background: var(--review-green-bg);
}

.tag-warn {
  color: var(--review-amber);
  background: var(--review-amber-bg);
}

.tag-danger {
  color: var(--review-red);
  background: var(--review-red-bg);
}

.tag-gray {
  color: var(--el-text-color-regular);
  background: var(--review-muted);
}

.proof-drawer .form-group {
  margin-bottom: 14px;
}

.self-ai {
  padding: 10px 12px;
  margin-bottom: 14px;
  color: color-mix(in srgb, var(--ai-avatar-evaluation-deep) 75%, var(--el-text-color-primary));
  background: color-mix(in srgb, var(--ai-avatar-evaluation-deep) 6%, var(--el-bg-color));
  border: 1px solid color-mix(in srgb, var(--ai-avatar-evaluation-deep) 32%, var(--el-bg-color));
  border-radius: 8px;
}

.self-ai__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}

.self-ai__title {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: var(--font-size-data);
  font-weight: 500;
}

.self-ai__bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.self-ai__bar :deep(.el-input) {
  flex: 1 1 160px;
  min-width: 0;
}

.self-ai__bar :deep(.el-input__wrapper) {
  min-height: 40px;
}

.self-ai__bar :deep(.el-button) {
  flex-shrink: 0;
  height: 40px;
}

.self-ai__avatar {
  display: block;
  flex: none;
  width: 30px;
  height: 30px;
}

.self-ai__undo {
  display: flex;
  gap: 8px;
  align-items: center;
  justify-content: flex-end;
  margin-top: 6px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.proof-drawer label {
  display: block;
  margin-bottom: 5px;
  font-size: var(--font-size-data);
  font-weight: 500;
  color: var(--el-text-color-secondary, #606266);
}

.proof-drawer input:not(.el-input__inner),
.proof-drawer textarea {
  width: 100%;
  padding: 8px 10px;
  font-family: inherit;
  font-size: var(--font-size-data);
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 6px;
}

.proof-drawer input:disabled {
  color: var(--el-text-color-secondary, #909399);
  background: var(--review-muted);
}

.file-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}

.file-pill {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  padding: 4px 10px;
  font-size: var(--font-size-caption);
  background: var(--review-header);
  border: 1px solid var(--el-border-color, #e4e7ed);
  border-radius: 6px;
}

.proof-empty {
  font-size: var(--font-size-caption);
  color: var(--review-amber);
}

.progress-grid {
  flex: 0 0 auto;
  align-content: start;
  block-size: fit-content;
}
</style>
