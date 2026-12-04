<!--
  合约审核（P3）：左列表 + 右详情的主从工作台，不是普通列表。

  - 左栏：待审批合约（4 个审批中状态），按周期/状态/关键字筛选，点击切换右栏；
  - 右栏：合约信息 + 目标明细 + 审批时间轴 + 审批动作；
  - 审批动作区按目标逐条填写「当前节点」的意见列（初审/分管EMT/COO/CEO），其余三列只读，
    方便审批人看到上一节点的意见；意见只由对应节点写入，后端拒绝越权改写他人列。
  - 初审节点（pending_review）支持按目标做权重/赋分上限增量调整，实时显示调整后权重合计；
    后端会在调整后再次校验合计必须 = 100（看板 §6.4 G6），不合法直接拒绝。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-center justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.contractApproval.title") }}</b>
            <ElTag size="small" type="info">{{
              t("module_perf.contractApproval.pendingTag", { count: total })
            }}</ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractApproval.desc") }}
          </p>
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

    <ElRow :gutter="12" class="mt-3 min-h-0 flex-1">
      <ElCol :xs="24" :lg="8" class="h-full min-h-0">
        <ElCard class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.contractApproval.listTitle") }}</b>
              <ElButton link type="primary" :loading="listLoading" @click="loadList()">
                {{ t("module_perf.contractApproval.refresh") }}
              </ElButton>
            </div>
          </template>

          <div class="flex flex-wrap items-center gap-2 px-3 pb-2">
            <ElSelect
              v-model="filterPeriodId"
              class="w-36"
              clearable
              :placeholder="t('module_perf.contractApproval.filterPeriod')"
            >
              <ElOption
                v-for="item in periods"
                :key="item.id"
                :label="item.period_code"
                :value="item.id"
              />
            </ElSelect>
            <ElSelect
              v-model="filterStatus"
              class="w-36"
              clearable
              :placeholder="t('module_perf.contractApproval.filterStatus')"
            >
              <ElOption
                v-for="item in STATUS_OPTIONS"
                :key="item.value"
                :label="t(item.labelKey)"
                :value="item.value"
              />
            </ElSelect>
            <ElInput
              v-model="filterKeyword"
              class="w-40"
              clearable
              :placeholder="t('module_perf.contractApproval.filterKeyword')"
              @keyup.enter="loadList"
            />
            <ElButton type="primary" plain @click="loadList()">
              {{ t("module_perf.contractApproval.search") }}
            </ElButton>
          </div>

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
              :description="t('module_perf.contractApproval.emptyList')"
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
                  <ElTag size="small" :type="statusType(row.approval_status)">
                    {{ statusLabel(row.approval_status) }}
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

      <ElCol :xs="24" :lg="16" class="h-full min-h-0">
        <ElCard v-loading="detailLoading" class="fa-table-card mt-0 h-full">
          <template #header>
            <div class="flex flex-wrap items-center justify-between gap-2">
              <b>{{ t("module_perf.contractApproval.detailTitle") }}</b>
              <ElTag v-if="detail" size="small" :type="statusType(detail.approval_status)">
                {{ statusLabel(detail.approval_status) }}
              </ElTag>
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

            <div class="mt-4">
              <div class="mb-2 flex items-center justify-between">
                <b class="text-sm">{{ t("module_perf.contractApproval.targetsTitle") }}</b>
                <span class="text-xs text-(--el-text-color-secondary)">
                  {{ t("module_perf.contractApproval.detailWeight") }}：{{
                    detail.weight_total ?? "—"
                  }}%
                </span>
              </div>
              <ElTable :data="targets" row-key="id" border size="small">
                <ElTableColumn
                  type="index"
                  width="48"
                  :label="t('module_perf.contractTarget.col.seq')"
                />
                <ElTableColumn
                  prop="strategy_name"
                  :label="t('module_perf.contractTarget.col.strategy')"
                  min-width="120"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.contractTarget.col.index')"
                  min-width="170"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  prop="index_type"
                  :label="t('module_perf.contractTarget.col.type')"
                  width="120"
                />
                <ElTableColumn
                  prop="annual_target"
                  :label="t('module_perf.contractTarget.col.target')"
                  min-width="110"
                  show-overflow-tooltip
                />
                <ElTableColumn
                  prop="weight"
                  :label="t('module_perf.contractTarget.col.weight')"
                  width="90"
                >
                  <template #default="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
                </ElTableColumn>
                <ElTableColumn
                  prop="cap_score"
                  :label="t('module_perf.contractTarget.col.capScore')"
                  width="100"
                >
                  <template #default="{ row }">{{
                    row.cap_score ? `${row.cap_score}分` : "—"
                  }}</template>
                </ElTableColumn>
                <template #empty>
                  <ElEmpty
                    :image-size="50"
                    :description="t('module_perf.contractApproval.emptyTargets')"
                  />
                </template>
              </ElTable>
            </div>

            <div class="mt-4 rounded-md border border-(--el-border-color-lighter) p-3">
              <b class="text-sm">{{ t("module_perf.contractApproval.timelineTitle") }}</b>
              <ElEmpty
                v-if="!records.length"
                :image-size="50"
                :description="t('module_perf.contractApproval.emptyTimeline')"
              />
              <ElTimeline v-else class="mt-3">
                <ElTimelineItem
                  v-for="record in records"
                  :key="record.id"
                  :timestamp="record.operated_time ?? ''"
                  :type="actionType(record.action)"
                >
                  <div class="text-sm">
                    <b>{{ nodeLabel(record.node) }}</b>
                    <span class="mx-1">·</span>
                    <span>{{ actionLabel(record.action) }}</span>
                    <span v-if="record.operator_name" class="ml-2 text-(--el-text-color-secondary)">
                      {{ record.operator_name }}
                    </span>
                    <span class="ml-2 text-xs text-(--el-text-color-secondary)">
                      {{ t("module_perf.contractApproval.round", { round: record.round ?? 1 }) }}
                    </span>
                  </div>
                  <div v-if="record.comment" class="mt-1 text-xs">{{ record.comment }}</div>
                  <div
                    v-if="record.adjustments?.length"
                    class="mt-1 text-xs text-(--el-text-color-secondary)"
                  >
                    {{
                      t("module_perf.contractApproval.adjustSummary", {
                        count: record.adjustments.length,
                      })
                    }}
                  </div>
                </ElTimelineItem>
              </ElTimeline>
            </div>

            <div
              v-if="isPending"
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
              <ElTable :data="targets" row-key="id" border size="small" class="mb-2">
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.contractTarget.col.index')"
                  min-width="160"
                  show-overflow-tooltip
                />
                <ElTableColumn :label="t('module_perf.contractTarget.col.weight')" width="90">
                  <template #default="{ row }">{{ row.weight ? `${row.weight}%` : "—" }}</template>
                </ElTableColumn>
                <ElTableColumn :label="t('module_perf.contractTarget.col.capScore')" width="90">
                  <template #default="{ row }">{{
                    row.cap_score ? `${row.cap_score}分` : "100分"
                  }}</template>
                </ElTableColumn>
                <template v-if="detail.approval_status === 'pending_review'">
                  <ElTableColumn
                    :label="t('module_perf.contractApproval.adjustWeight')"
                    width="110"
                  >
                    <template #default="{ row }">
                      <ElInput
                        v-model="adjustmentOf(row).weight_delta"
                        size="small"
                        placeholder="0"
                      />
                    </template>
                  </ElTableColumn>
                  <ElTableColumn :label="t('module_perf.contractApproval.adjustCap')" width="110">
                    <template #default="{ row }">
                      <ElInput
                        v-model="adjustmentOf(row).cap_score_delta"
                        size="small"
                        placeholder="0"
                      />
                    </template>
                  </ElTableColumn>
                </template>
                <!-- 四列审批意见：当前节点输入，其余节点只读（展示上一节点已填意见） -->
                <ElTableColumn
                  v-for="opinion in OPINION_COLUMNS"
                  :key="opinion.field"
                  :label="t(opinion.labelKey)"
                  min-width="150"
                >
                  <template #default="{ row }">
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
                </ElTableColumn>
              </ElTable>
              <div
                v-if="detail.approval_status === 'pending_review'"
                class="mb-2 flex items-center justify-end gap-2 text-xs"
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
                type="textarea"
                :rows="2"
                maxlength="1000"
                show-word-limit
                :placeholder="t('module_perf.contractApproval.commentPlaceholder')"
              />
              <div class="mt-3 flex justify-end gap-2">
                <ElButton
                  v-hasPerm="'module_perf:contract:approve'"
                  type="danger"
                  plain
                  :loading="acting === 'reject'"
                  @click="handleReject"
                >
                  {{ t("module_perf.contractApproval.reject") }}
                </ElButton>
                <ElButton
                  v-hasPerm="'module_perf:contract:approve'"
                  type="primary"
                  :loading="acting === 'approve'"
                  @click="handleApprove"
                >
                  {{ t("module_perf.contractApproval.approve") }}
                </ElButton>
              </div>
            </div>
          </ElScrollbar>
        </ElCard>
      </ElCol>
    </ElRow>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfContractApproval",
  inheritAttrs: false,
});

import { ElMessage, ElMessageBox } from "element-plus";
import PerfContractAPI, {
  type ContractApprovalAction,
  type ContractApprovalStatus,
  type PerfContractApprovalRecord,
  type PerfContractDetail,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractTargetAdjustment,
  type PerfContractTargetOpinion,
} from "@/api/module_perf/contract";

const { t } = useI18n();

const APPROVAL_CHAIN = [
  "module_perf.contractApproval.chain.review",
  "module_perf.contractApproval.chain.emt",
  "module_perf.contractApproval.chain.coo",
  "module_perf.contractApproval.chain.ceo",
];

const STATUS_OPTIONS: Array<{ value: ContractApprovalStatus; labelKey: string }> = [
  { value: "pending_review", labelKey: "module_perf.contract.approvalStatus.pending_review" },
  { value: "pending_emt", labelKey: "module_perf.contract.approvalStatus.pending_emt" },
  { value: "pending_coo", labelKey: "module_perf.contract.approvalStatus.pending_coo" },
  { value: "pending_ceo", labelKey: "module_perf.contract.approvalStatus.pending_ceo" },
];

const STATUS_META: Record<
  ContractApprovalStatus,
  { labelKey: string; type: "info" | "warning" | "success" | "danger" | "primary" }
> = {
  draft: { labelKey: "module_perf.contract.approvalStatus.draft", type: "info" },
  pending_review: {
    labelKey: "module_perf.contract.approvalStatus.pending_review",
    type: "warning",
  },
  pending_emt: { labelKey: "module_perf.contract.approvalStatus.pending_emt", type: "warning" },
  pending_coo: { labelKey: "module_perf.contract.approvalStatus.pending_coo", type: "warning" },
  pending_ceo: { labelKey: "module_perf.contract.approvalStatus.pending_ceo", type: "warning" },
  ceo_approved: { labelKey: "module_perf.contract.approvalStatus.ceo_approved", type: "success" },
  rejected: { labelKey: "module_perf.contract.approvalStatus.rejected", type: "danger" },
};

const NODE_LABEL: Record<string, string> = {
  submit: "module_perf.contractApproval.node.submit",
  review: "module_perf.contractApproval.chain.review",
  emt: "module_perf.contractApproval.chain.emt",
  coo: "module_perf.contractApproval.chain.coo",
  ceo: "module_perf.contractApproval.chain.ceo",
  sign: "module_perf.contractApproval.node.sign",
  system: "module_perf.contractApproval.node.system",
};

const ACTION_LABEL: Record<string, string> = {
  submit: "module_perf.contractApproval.action.submit",
  resubmit: "module_perf.contractApproval.action.resubmit",
  approve: "module_perf.contractApproval.action.approve",
  reject: "module_perf.contractApproval.action.reject",
  sign_b: "module_perf.contractApproval.action.sign_b",
  sign_a: "module_perf.contractApproval.action.sign_a",
  legacy_reset: "module_perf.contractApproval.action.legacy_reset",
};

const STATUS_NODE: Record<string, string> = {
  pending_review: "review",
  pending_emt: "emt",
  pending_coo: "coo",
  pending_ceo: "ceo",
};

type OpinionField = "review_opinion" | "emt_opinion" | "coo_opinion" | "ceo_opinion";

/** 四列审批意见：节点 → 列。当前节点写自己那一列，其余只读（与后端 NODE_OPINION_FIELD 一致） */
const OPINION_COLUMNS: Array<{ node: string; field: OpinionField; labelKey: string }> = [
  {
    node: "review",
    field: "review_opinion",
    labelKey: "module_perf.contractTarget.col.reviewOpinion",
  },
  { node: "emt", field: "emt_opinion", labelKey: "module_perf.contractTarget.col.emtOpinion" },
  { node: "coo", field: "coo_opinion", labelKey: "module_perf.contractTarget.col.cooOpinion" },
  { node: "ceo", field: "ceo_opinion", labelKey: "module_perf.contractTarget.col.ceoOpinion" },
];

const periods = ref<PerfContractPeriodOption[]>([]);
const filterPeriodId = ref<number>();
const filterStatus = ref<ContractApprovalStatus>();
const filterKeyword = ref("");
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
const adjustments = reactive<Record<number, { weight_delta: string; cap_score_delta: string }>>({});
const opinions = reactive<Record<number, Record<OpinionField, string>>>({});

const targets = computed(() => detail.value?.targets ?? []);
const records = computed<PerfContractApprovalRecord[]>(() => detail.value?.approval_records ?? []);
const isPending = computed(() => Boolean(STATUS_NODE[detail.value?.approval_status ?? ""]));
const statusNode = computed(() => STATUS_NODE[detail.value?.approval_status ?? ""] ?? "");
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

function statusType(status?: ContractApprovalStatus) {
  return STATUS_META[status ?? "draft"].type;
}

function statusLabel(status?: ContractApprovalStatus): string {
  return t(STATUS_META[status ?? "draft"].labelKey);
}

function nodeLabel(node?: string): string {
  return node && NODE_LABEL[node] ? t(NODE_LABEL[node]) : (node ?? "—");
}

function actionLabel(action?: ContractApprovalAction): string {
  return action && ACTION_LABEL[action] ? t(ACTION_LABEL[action]) : (action ?? "—");
}

function actionType(
  action?: ContractApprovalAction
): "primary" | "success" | "warning" | "danger" | "info" {
  if (action === "reject") return "danger";
  if (action === "approve" || action === "sign_a" || action === "sign_b") return "success";
  if (action === "submit" || action === "resubmit") return "primary";
  return "info";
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
      period_id: filterPeriodId.value,
      approval_status: filterStatus.value,
      keyword: filterKeyword.value.trim() || undefined,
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
    const res = await PerfContractAPI.detailContract(row.id);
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
  if (!detail.value?.id || !isPending.value) return;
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
    const res = await PerfContractAPI.approveContract({
      contract_id: detail.value.id,
      comment: comment.value.trim() || undefined,
      adjustments:
        detail.value.approval_status === "pending_review" ? buildAdjustments() : undefined,
      opinions: buildOpinions(),
    });
    detail.value = res.data.data;
    ElMessage.success(t("module_perf.contractApproval.approveSuccess"));
    await loadList(true);
    if (detail.value) {
      resetAdjustments();
      resetOpinions();
    }
  } catch (error: unknown) {
    ElMessage.error(resolveError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

async function handleReject(): Promise<void> {
  if (!detail.value?.id || !isPending.value) return;
  if (!comment.value.trim()) {
    ElMessage.error(t("module_perf.contractApproval.rejectCommentRequired"));
    return;
  }
  acting.value = "reject";
  try {
    const res = await PerfContractAPI.rejectContract({
      contract_id: detail.value.id,
      comment: comment.value.trim(),
    });
    detail.value = res.data.data;
    ElMessage.success(t("module_perf.contractApproval.rejectSuccess"));
    await loadList(true);
  } catch (error: unknown) {
    ElMessage.error(resolveError(error, t("module_perf.contractApproval.actionFailed")));
  } finally {
    acting.value = "";
  }
}

function resolveError(error: unknown, fallback: string): string {
  const response = (error as { response?: { data?: { msg?: string } } })?.response;
  return response?.data?.msg || fallback;
}

watch([filterPeriodId, filterStatus], () => {
  pageNo.value = 1;
  void loadList();
});

onMounted(async () => {
  await loadOptions();
  await loadList();
});
</script>
