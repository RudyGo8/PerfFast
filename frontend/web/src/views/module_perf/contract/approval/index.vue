<!--
  合约审核（P5.3）：左列表 + 右详情的主从工作台，不是普通列表。

  - 左栏：默认只显示「我的待办」（P2 任务表按当前用户投影，与待办中心同口径），
    可切换到全部在途合约；按周期/状态/关键字筛选；
  - 右栏：合约信息 + 指标明细 + 按轮次分组的历史审批意见 + 当前节点动作；
  - 审批动作区按目标逐条填写「当前节点」的意见列（初审/分管EMT/COO/CEO），
    其余三列只读；逐条意见同时追加到审批流水，驳回重提后历史轮次仍可追溯；
  - 初审节点支持按目标做权重/赋分上限增量调整，实时显示调整后权重合计；
    后端在调整后再次校验合计必须 = 100（看板 §6.4 G6），不合法直接拒绝；
  - 只有后端判定 `can_approve`（当前用户持有本节点待办）才显示动作区，避免前端角色推断。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div v-if="!taskId" class="flex flex-wrap items-center gap-2">
          <ElRadioGroup v-model="listMode" size="small" @change="handleModeChange">
            <ElRadioButton value="todo">
              {{ t("module_perf.contractApproval.modeTodo") }}
            </ElRadioButton>
            <ElRadioButton value="all">
              {{ t("module_perf.contractApproval.modeAll") }}
            </ElRadioButton>
          </ElRadioGroup>
          <ElTag size="small" type="info">{{
            t("module_perf.contractApproval.pendingTag", { count: total })
          }}</ElTag>
        </div>
        <div class="flex flex-wrap items-center gap-1 text-xs">
          <template v-for="(node, index) in APPROVAL_CHAIN" :key="node">
            <ElTag v-if="index > 0" size="small" type="info" effect="plain">→</ElTag>
            <ElTag
              size="small"
              :type="chainTagType(node)"
              :effect="currentNode === node ? 'dark' : 'plain'"
            >
              {{ `${index + 1} ${t(node)}` }}
            </ElTag>
          </template>
        </div>
      </div>
    </ElCard>

    <div v-if="!taskId" class="mt-3 shrink-0">
      <FaSearchBar
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        :show-expand="false"
        @search="handleSearch"
        @reset="handleSearchReset"
      />
    </div>

    <ElRow :gutter="12" class="mt-3 min-h-0 flex-1">
      <ElCol v-if="!taskId" :xs="24" :lg="8" class="h-full min-h-0">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.contractApproval.listTitle") }}</b>
              <ElButton link type="primary" :loading="listLoading" @click="loadList(true)">
                {{ t("module_perf.contractApproval.refresh") }}
              </ElButton>
            </div>
          </template>

          <ElScrollbar v-loading="listLoading" class="min-h-0 flex-1 px-3 pb-3">
            <ElAlert v-if="listError" type="error" :closable="false" show-icon>
              <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
              <div class="flex flex-wrap items-center gap-2">
                <span>{{ t("module_perf.pageState.errorDesc") }}</span>
                <ElButton size="small" type="primary" plain @click="loadList()">
                  {{ t("module_perf.pageState.retry") }}
                </ElButton>
              </div>
            </ElAlert>
            <ElEmpty
              v-else-if="!listLoading && !contracts.length"
              :image-size="70"
              :description="
                listMode === 'todo'
                  ? t('module_perf.contractApproval.emptyTodo')
                  : t('module_perf.contractApproval.emptyList')
              "
            />
            <div v-else class="flex flex-col gap-2">
              <div
                v-for="row in contracts"
                :key="row.id"
                class="cursor-pointer rounded-md border p-2 hover:bg-(--el-fill-color-light)"
                :class="
                  row.id === activeId
                    ? 'border-(--el-color-primary)'
                    : 'border-(--el-border-color-lighter)'
                "
                @click="selectContract(row)"
              >
                <div class="flex items-center justify-between gap-2">
                  <span class="truncate text-sm font-medium">{{ row.dept_name ?? "—" }}</span>
                  <ElTag size="small" :type="statusMeta(row.approval_status).type">
                    {{ t(statusMeta(row.approval_status).labelKey) }}
                  </ElTag>
                </div>
                <div
                  class="mt-1 flex flex-wrap items-center gap-2 text-xs text-(--el-text-color-secondary)"
                >
                  <span>{{ row.period_code ?? "—" }}</span>
                  <span>·</span>
                  <span
                    >{{ t("module_perf.contractApproval.detailWeight") }}
                    {{ row.weight_total ?? "—" }}%</span
                  >
                  <span>·</span>
                  <span>{{
                    t("module_perf.contractApproval.submitCount", {
                      count: (row.submit_count ?? 0) + 1,
                    })
                  }}</span>
                  <ElTag v-if="row.legacy_in_flight" size="small" type="danger" effect="plain">
                    {{ t("module_perf.contractVersion.legacyTag") }}
                  </ElTag>
                </div>
              </div>
            </div>
          </ElScrollbar>
          <div class="flex justify-end px-3 pb-2">
            <ElPagination
              v-model:current-page="pageNo"
              v-model:page-size="pageSize"
              small
              background
              layout="prev, pager, next"
              :total="total"
              @current-change="loadList()"
            />
          </div>
        </ElCard>
      </ElCol>

      <ElCol :xs="24" :lg="taskId ? 24 : 16" class="h-full min-h-0">
        <ElCard v-loading="detailLoading" class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.contractApproval.detailTitle") }}</b>
              <div class="flex items-center gap-2">
                <ElButton
                  v-if="detail"
                  size="small"
                  plain
                  :loading="reviewPanel.loading"
                  @click="openContractReview"
                >
                  {{ t("module_perf.contractAi.viewReview") }}
                </ElButton>
                <ElTag v-if="detail" size="small" :type="statusMeta(detail.approval_status).type">
                  {{ t(statusMeta(detail.approval_status).labelKey) }}
                </ElTag>
              </div>
            </div>
          </template>

          <ElEmpty
            v-if="!detail"
            :image-size="80"
            :description="t('module_perf.contractApproval.emptyDetail')"
          />
          <ElScrollbar v-else class="min-h-0 flex-1">
            <div class="grid grid-cols-2 gap-3 px-1 lg:grid-cols-5">
              <div v-for="item in detailInfoItems" :key="item.key" class="min-w-0">
                <div class="text-xs text-(--el-text-color-secondary)">{{ t(item.labelKey) }}</div>
                <div class="truncate text-sm">{{ item.value }}</div>
              </div>
            </div>

            <ElAlert
              v-if="detail.legacy_in_flight"
              class="mt-3"
              type="warning"
              :closable="false"
              show-icon
              :title="t('module_perf.contractVersion.legacyHint')"
            />

            <div class="mt-4">
              <div class="mb-2 flex items-center justify-between">
                <b class="text-sm">{{ t("module_perf.contractApproval.targetsTitle") }}</b>
                <span class="text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.contractApproval.detailWeight") }}：{{
                    detail.weight_total ?? "—"
                  }}%
                </span>
              </div>
              <PerfContractTargetTable :targets="targets" />
            </div>

            <div class="mt-4">
              <b class="text-sm">{{ t("module_perf.contractApproval.timelineTitle") }}</b>
              <PerfContractApprovalRecords class="mt-2" :records="records" />
            </div>

            <!-- P7.4：审核简报按需生成，意见只回填到下方草稿，提交仍走原有审批动作 -->
            <PerfContractAiBrief :contract-id="detail.id" @use-as-opinion="applyBriefOpinion" />

            <div
              v-if="
                isPending &&
                detail.can_approve &&
                (taskId || hasAuth('module_perf:contract:approve'))
              "
              class="mt-4 rounded-md border border-(--el-border-color-lighter) p-3"
            >
              <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
                <b class="text-sm">{{ t("module_perf.contractApproval.actionTitle") }}</b>
                <ElTag size="small" type="warning" effect="plain">
                  {{
                    t("module_perf.contractApproval.currentNode", { node: nodeLabel(statusNode) })
                  }}
                </ElTag>
              </div>

              <ElAlert
                v-if="detail.approval_status === 'pending_review'"
                class="mb-2"
                type="info"
                :closable="false"
                show-icon
                :title="t('module_perf.contractApproval.adjustmentHint')"
              />
              <ElAlert
                class="mb-2"
                type="info"
                :closable="false"
                show-icon
                :title="t('module_perf.contractApproval.opinionHint')"
              />
              <FaTable
                :data="targets"
                :columns="actionColumns"
                row-key="id"
                border
                size="small"
                :show-table-header="false"
                max-height="320"
                disable-row-drag
              >
                <template #weight="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
                <template #cap_score="{ row }">
                  {{ row.cap_score ? `${row.cap_score}分` : "100分" }}
                </template>
                <template #weight_delta="{ row }">
                  <ElInput v-model="adjustmentOf(row).weight_delta" size="small" placeholder="0" />
                </template>
                <template #cap_score_delta="{ row }">
                  <ElInput
                    v-model="adjustmentOf(row).cap_score_delta"
                    size="small"
                    placeholder="0"
                  />
                </template>
                <template
                  v-for="opinion in OPINION_COLUMNS"
                  :key="opinion.field"
                  #[opinion.field]="{ row }"
                >
                  <ElInput
                    v-if="statusNode === opinion.node"
                    v-model="opinionOf(row)[opinion.field]"
                    size="small"
                    maxlength="1000"
                    :placeholder="
                      t('module_perf.contractApproval.opinionPlaceholder', {
                        node: nodeLabel(statusNode),
                      })
                    "
                  />
                  <span v-else class="text-xs whitespace-normal text-(--el-text-color-secondary)">
                    {{ row[opinion.field] || "—" }}
                  </span>
                </template>
              </FaTable>
              <div
                v-if="detail.approval_status === 'pending_review'"
                class="mt-2 flex items-center justify-end gap-2 text-xs"
              >
                <span>{{ t("module_perf.contractApproval.adjustedTotal") }}</span>
                <span
                  class="text-sm font-semibold"
                  :class="
                    adjustedTotalValid ? 'text-(--el-color-success)' : 'text-(--el-color-danger)'
                  "
                >
                  {{ adjustedTotalStr }}%
                </span>
                <span v-if="!adjustedTotalValid" class="text-(--el-color-danger)">
                  {{ t("module_perf.contractApproval.adjustInvalid") }}
                </span>
              </div>

              <ElInput
                v-model="comment"
                class="mt-3"
                type="textarea"
                :rows="2"
                maxlength="1000"
                show-word-limit
                :placeholder="t('module_perf.contractApproval.commentPlaceholder')"
              />
              <div class="mt-3 flex justify-end gap-2">
                <ElButton type="danger" plain :loading="acting === 'reject'" @click="handleReject">
                  {{ t("module_perf.contractApproval.reject") }}
                </ElButton>
                <ElButton type="primary" :loading="acting === 'approve'" @click="handleApprove">
                  {{ t("module_perf.contractApproval.approve") }}
                </ElButton>
              </div>
            </div>
            <ElAlert
              v-else-if="isPending"
              class="mt-3"
              type="info"
              :closable="false"
              show-icon
              :title="
                t('module_perf.contractApproval.notAssignee', { node: nodeLabel(statusNode) })
              "
            />
          </ElScrollbar>
        </ElCard>
      </ElCol>
    </ElRow>

    <PerfContractReviewDialog
      v-model="reviewPanel.visible"
      :review="reviewPanel.review"
      :loading="reviewPanel.loading"
      :allow-proceed="false"
    />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfContractApproval",
  inheritAttrs: false,
});

import { ElMessage, ElMessageBox } from "element-plus";
import { useAuth } from "@/hooks/core/useAuth";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractTargetAdjustment,
  type PerfContractTargetOpinion,
} from "@/api/module_perf/contract";
import type { ColumnOption } from "@/types/component";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfContractApprovalRecords from "../components/contract-approval-records.vue";
import PerfContractAiBrief from "../components/contract-ai-brief.vue";
import PerfContractReviewDialog from "../components/contract-review-dialog.vue";
import PerfContractAiAPI, { type ContractAiReview } from "@/api/module_perf/contract-ai";
import PerfContractTargetTable from "../components/contract-target-table.vue";
import {
  APPROVAL_NODE_LABEL_KEYS,
  CONTRACT_STATUS_META,
  CONTRACT_STATUS_NODE,
  OPINION_COLUMNS,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();
const { hasAuth } = useAuth();
const props = defineProps<{ taskId?: number; taskContractId?: number }>();
const emit = defineEmits<{ taskComplete: [] }>();

const APPROVAL_CHAIN = [
  "module_perf.contractApproval.chain.review",
  "module_perf.contractApproval.chain.emt",
  "module_perf.contractApproval.chain.coo",
  "module_perf.contractApproval.chain.ceo",
];

/** 审批中的四种状态：本页只关心待处理节点，不含草稿/已通过/已驳回 */
const STATUS_OPTIONS: Array<{ value: ContractApprovalStatus; labelKey: string }> = [
  { value: "pending_review", labelKey: "module_perf.contract.approvalStatus.pending_review" },
  { value: "pending_emt", labelKey: "module_perf.contract.approvalStatus.pending_emt" },
  { value: "pending_coo", labelKey: "module_perf.contract.approvalStatus.pending_coo" },
  { value: "pending_ceo", labelKey: "module_perf.contract.approvalStatus.pending_ceo" },
];

type OpinionField = "review_opinion" | "emt_opinion" | "coo_opinion" | "ceo_opinion";

interface ApprovalSearchForm {
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  keyword?: string;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const listMode = ref<"todo" | "all">("todo");
const searchForm = ref<ApprovalSearchForm>({});
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: "",
    key: "period_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contractApproval.filterPeriod"),
      clearable: true,
      options: periodSelectOptions(periods.value),
    },
  },
  {
    label: "",
    key: "approval_status",
    type: "select",
    props: {
      placeholder: t("module_perf.contractApproval.filterStatus"),
      clearable: true,
      options: STATUS_OPTIONS.map((item) => ({
        label: t(item.labelKey),
        value: item.value,
      })),
    },
  },
  {
    label: "",
    key: "keyword",
    type: "input",
    props: { placeholder: t("module_perf.contractApproval.filterKeyword"), clearable: true },
  },
]);
const contracts = ref<PerfContractItem[]>([]);
const total = ref(0);
const pageNo = ref(1);
const pageSize = ref(10);
const listLoading = ref(false);
const listError = ref(false);
const activeId = ref<number>();
const detail = ref<PerfContractDetail | null>(null);
const detailLoading = ref(false);
const comment = ref("");
const acting = ref<"approve" | "reject" | "">("");
const reviewPanel = reactive<{
  visible: boolean;
  loading: boolean;
  review: ContractAiReview | null;
}>({
  visible: false,
  loading: false,
  review: null,
});
const adjustments = reactive<Record<number, { weight_delta: string; cap_score_delta: string }>>({});
const opinions = reactive<Record<number, Record<OpinionField, string>>>({});

const targets = computed(() => detail.value?.targets ?? []);
const records = computed(() => detail.value?.approval_records ?? []);
const isPending = computed(() =>
  Boolean(CONTRACT_STATUS_NODE[detail.value?.approval_status ?? ""])
);
const statusNode = computed(() => CONTRACT_STATUS_NODE[detail.value?.approval_status ?? ""] ?? "");
const currentNode = computed(() => (detail.value ? statusNode.value : ""));

const detailInfoItems = computed(() => [
  {
    key: "dept",
    labelKey: "module_perf.contractApproval.detailDept",
    value: detail.value?.dept_name ?? "—",
  },
  {
    key: "period",
    labelKey: "module_perf.contractApproval.detailPeriod",
    value: detail.value?.period_code ?? "—",
  },
  {
    key: "emt",
    labelKey: "module_perf.contractApproval.detailEmt",
    value: detail.value?.emt_name ?? "—",
  },
  {
    key: "partyB",
    labelKey: "module_perf.contractTarget.partyB",
    value: detail.value?.party_b_name ?? "—",
  },
  {
    key: "weight",
    labelKey: "module_perf.contractApproval.detailWeight",
    value: detail.value?.weight_total ? `${detail.value.weight_total}%` : "—",
  },
]);

const adjustedTotal = computed(() => {
  const base = Number.parseFloat(detail.value?.weight_total ?? "0");
  let totalValue = Number.isFinite(base) ? base : 0;
  for (const item of Object.values(adjustments)) {
    const delta = Number.parseFloat(item.weight_delta || "0");
    if (Number.isFinite(delta)) totalValue += delta;
  }
  return Math.round(totalValue * 100) / 100;
});
const adjustedTotalStr = computed(() =>
  Number.isInteger(adjustedTotal.value)
    ? String(adjustedTotal.value)
    : adjustedTotal.value.toFixed(2)
);
const adjustedTotalValid = computed(() => Math.abs(adjustedTotal.value - 100) <= 0.01);

const actionColumns = computed<ColumnOption[]>(() => {
  const columns: ColumnOption[] = [
    {
      prop: "index_name",
      label: t("module_perf.contractTarget.col.index"),
      minWidth: 160,
      showOverflowTooltip: true,
    },
    { prop: "weight", label: t("module_perf.contractTarget.col.weight"), width: 90, useSlot: true },
    {
      prop: "cap_score",
      label: t("module_perf.contractTarget.col.capScore"),
      width: 90,
      useSlot: true,
    },
  ];
  if (detail.value?.approval_status === "pending_review") {
    columns.push(
      {
        prop: "weight_delta",
        label: t("module_perf.contractApproval.adjustWeight"),
        width: 110,
        useSlot: true,
      },
      {
        prop: "cap_score_delta",
        label: t("module_perf.contractApproval.adjustCap"),
        width: 110,
        useSlot: true,
      }
    );
  }
  columns.push(
    ...OPINION_COLUMNS.map((opinion) => ({
      prop: opinion.field,
      label: t(opinion.labelKey),
      minWidth: 150,
      useSlot: true,
    }))
  );
  return columns;
});

function statusMeta(status?: string) {
  return CONTRACT_STATUS_META[(status as keyof typeof CONTRACT_STATUS_META) ?? "draft"];
}

function nodeLabel(node?: string): string {
  const key = node ? APPROVAL_NODE_LABEL_KEYS[node] : undefined;
  return key ? t(key) : (node ?? "—");
}

function chainTagType(nodeKey: string): "info" | "success" | "warning" {
  return nodeKey === `module_perf.contractApproval.chain.${currentNode.value}` ? "warning" : "info";
}

function adjustmentOf(row: { id?: number }): { weight_delta: string; cap_score_delta: string } {
  const key = row.id ?? 0;
  if (!adjustments[key]) adjustments[key] = { weight_delta: "", cap_score_delta: "" };
  return adjustments[key];
}

function resetAdjustments(): void {
  for (const key of Object.keys(adjustments)) delete adjustments[Number(key)];
  for (const target of targets.value) {
    if (!target.id) continue;
    adjustments[target.id] = { weight_delta: "", cap_score_delta: "" };
  }
}

function opinionOf(row: { id?: number }): Record<OpinionField, string> {
  const key = row.id ?? 0;
  if (!opinions[key]) {
    opinions[key] = { review_opinion: "", emt_opinion: "", coo_opinion: "", ceo_opinion: "" };
  }
  return opinions[key];
}

function resetOpinions(): void {
  for (const key of Object.keys(opinions)) delete opinions[Number(key)];
}

/** 简报只生成审核意见草稿；审批人可编辑，最终仍由原审批按钮提交。 */
function applyBriefOpinion(text: string): void {
  const draft = text.trim();
  if (!draft) return;
  comment.value = comment.value.trim() ? `${comment.value.trim()}\n${draft}` : draft;
  ElMessage.success(t("module_perf.contractAi.opinionFilled"));
}

/** 审批查看确定性 RulePack 结果；只读，不提供提交动作。 */
async function openContractReview(): Promise<void> {
  const contractId = detail.value?.id;
  if (!contractId) return;
  reviewPanel.visible = true;
  reviewPanel.loading = true;
  reviewPanel.review = null;
  try {
    const res = await PerfContractAiAPI.review({ contract_id: contractId });
    reviewPanel.review = res.data.data;
  } catch {
    ElMessage.warning(t("module_perf.contractAi.reviewFailed"));
  } finally {
    reviewPanel.loading = false;
  }
}

async function loadOptions(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
  } catch {
    periods.value = [];
  }
}

async function loadList(keepSelection = false): Promise<void> {
  listLoading.value = true;
  listError.value = false;
  try {
    const res = await PerfContractAPI.pendingApproval({
      page_no: pageNo.value,
      page_size: pageSize.value,
      period_id: searchForm.value.period_id,
      approval_status: searchForm.value.approval_status,
      keyword: searchForm.value.keyword?.trim() || undefined,
      todo: listMode.value === "todo" ? true : undefined,
    });
    contracts.value = res.data.data?.items ?? [];
    total.value = res.data.data?.total ?? 0;
    const stillThere = contracts.value.some((row) => row.id === activeId.value);
    if (!keepSelection || !stillThere) {
      const first = contracts.value[0];
      if (first) await selectContract(first);
      else {
        activeId.value = undefined;
        detail.value = null;
      }
    }
  } catch {
    listError.value = true;
    contracts.value = [];
    total.value = 0;
  } finally {
    listLoading.value = false;
  }
}

async function selectContract(row: PerfContractItem): Promise<void> {
  if (!row.id) return;
  activeId.value = row.id;
  detailLoading.value = true;
  comment.value = "";
  try {
    const res = await PerfContractAPI.detailContract(
      row.id,
      props.taskId ? { id: props.taskId } : undefined
    );
    detail.value = res.data.data ?? null;
    resetAdjustments();
    resetOpinions();
  } catch {
    detail.value = null;
  } finally {
    detailLoading.value = false;
  }
}

function buildAdjustments(): PerfContractTargetAdjustment[] {
  const result: PerfContractTargetAdjustment[] = [];
  for (const target of targets.value) {
    if (!target.id) continue;
    const item = adjustments[target.id];
    if (!item) continue;
    const hasDelta =
      (item.weight_delta ?? "").trim() !== "" || (item.cap_score_delta ?? "").trim() !== "";
    if (!hasDelta) continue;
    result.push({
      target_id: target.id,
      weight_delta: item.weight_delta.trim() || undefined,
      cap_score_delta: item.cap_score_delta.trim() || undefined,
    });
  }
  return result;
}

/** 只提交当前节点这一列的意见；空输入不提交（避免清空历史意见） */
function buildOpinions(): PerfContractTargetOpinion[] {
  const column = OPINION_COLUMNS.find((item) => item.node === statusNode.value);
  if (!column) return [];
  const result: PerfContractTargetOpinion[] = [];
  for (const target of targets.value) {
    if (!target.id) continue;
    const text = (opinionOf(target)[column.field] ?? "").trim();
    if (!text) continue;
    const item: PerfContractTargetOpinion = { target_id: target.id };
    item[column.field] = text;
    result.push(item);
  }
  return result;
}

async function handleApprove(): Promise<void> {
  if (!detail.value?.id || !isPending.value || !detail.value.can_approve) return;
  if (detail.value.approval_status === "pending_review" && !adjustedTotalValid.value) {
    ElMessage.error(t("module_perf.contractApproval.adjustInvalid"));
    return;
  }
  try {
    await ElMessageBox.confirm(
      t("module_perf.contractApproval.approveConfirm", { node: nodeLabel(statusNode.value) }),
      t("module_perf.contractApproval.approve"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.contractTarget.confirm"),
        cancelButtonText: t("module_perf.contractTarget.cancel"),
      }
    );
  } catch {
    return;
  }
  acting.value = "approve";
  try {
    const res = await PerfContractAPI.approveContract(
      {
        contract_id: detail.value.id,
        comment: comment.value.trim() || undefined,
        adjustments:
          detail.value.approval_status === "pending_review" ? buildAdjustments() : undefined,
        opinions: buildOpinions(),
      },
      props.taskId
    );
    detail.value = res.data.data;
    ElMessage.success(t("module_perf.contractApproval.approveSuccess"));
    if (props.taskId) {
      emit("taskComplete");
      return;
    }
    await loadList(true);
    if (detail.value) {
      resetAdjustments();
      resetOpinions();
    }
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

async function handleReject(): Promise<void> {
  if (!detail.value?.id || !isPending.value || !detail.value.can_approve) return;
  if (!comment.value.trim()) {
    ElMessage.error(t("module_perf.contractApproval.rejectCommentRequired"));
    return;
  }
  acting.value = "reject";
  try {
    const res = await PerfContractAPI.rejectContract(
      {
        contract_id: detail.value.id,
        comment: comment.value.trim(),
      },
      props.taskId
    );
    detail.value = res.data.data;
    ElMessage.success(t("module_perf.contractApproval.rejectSuccess"));
    if (props.taskId) {
      emit("taskComplete");
      return;
    }
    await loadList(true);
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

function handleModeChange(): void {
  pageNo.value = 1;
  void loadList();
}

function handleSearch(): void {
  pageNo.value = 1;
  void loadList();
}

function handleSearchReset(): void {
  searchForm.value = {};
  handleSearch();
}

onMounted(async () => {
  if (props.taskContractId && props.taskId) {
    await selectContract({ id: props.taskContractId });
    return;
  }
  await loadOptions();
  await loadList();
});
</script>
