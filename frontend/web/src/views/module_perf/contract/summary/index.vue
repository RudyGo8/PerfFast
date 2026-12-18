<!--
  合约总表（P5.3，1209 评审）：顶部动作栏 + 6 张统计卡 + 多条件筛选 + 14 列宽表。
  - 操作列按原型只保留「催办 / 发起考核 / 已发起考核」；点击行打开详情弹窗，
    转移负责人与历史在途兼容重置仍保留在详情/操作列（转移仅管理员）。
  - 「发起考核」走后端真实接口：记录发起时间、通知自评人，重复发起 409；
    「飞书催办」尚未接入消息接口，按钮提示由后端待接。
-->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-model="searchForm"
      :items="searchItems"
      :span="4"
      label-width="auto"
      :show-expand="false"
      @search="handleSearch"
      @reset="handleSearchReset"
    />

    <FaStatGroup class="mt-3 shrink-0" :items="statCards" />

    <!-- 全局动作栏：仅运营 / 管理员可见（1209 评审：发起考核为真实接口，飞书催办待接入） -->
    <div v-if="isAdmin || isOps" class="mt-3 flex shrink-0 flex-wrap items-center gap-2">
      <ElButton type="primary" :loading="batchPreviewLoading" @click="openBatchLaunch">
        {{ t("module_perf.contractSummary.batchLaunch") }}
      </ElButton>
      <ElButton type="warning" plain @click="handleBatchRemind">
        {{ t("module_perf.contractSummary.batchRemind") }}
      </ElButton>
    </div>

    <FaCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,size,columns"
        :loading="loading"
        @refresh="refreshAll"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.contract.total", { count: pagination.total }) }}
            </span>
            <ElButton v-if="isAdmin" type="warning" plain @click="openArchive">
              {{ t("module_perf.contractSummary.archive") }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>
      <ElAlert v-if="error" type="error" :closable="false" show-icon class="mb-2">
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadData">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>
      <FaTable
        row-key="id"
        :loading="loading"
        :data="data"
        :columns="columns"
        :pagination="pagination"
        :size="tableStore.tableSize"
        :empty-text="t('module_perf.contractSummary.empty')"
        @row-click="openDetail"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </FaCard>

    <!-- 发起考核确认：单个 / 一键批量共用，列出联动动作 -->
    <FaDialog v-model="launchVisible" :title="launchTitle" width="560px" append-to-body>
      <div class="space-y-3 text-sm">
        <p v-if="launchMode === 'batch'">
          {{
            t("module_perf.contractSummary.launchBatchIntro", {
              count: launchDepts.length,
              period: currentPeriodCode || "—",
            })
          }}
        </p>
        <p v-else>
          {{ t("module_perf.contractSummary.launchSingleIntro", { dept: launchDepts[0] ?? "—" }) }}
        </p>
        <div v-if="launchMode === 'batch'" class="flex flex-wrap gap-2">
          <ElTag v-for="name in launchDepts" :key="name" size="small" type="primary" effect="plain">
            {{ name }}
          </ElTag>
        </div>
        <ElAlert type="info" :closable="false" show-icon>
          <template #title>{{ t("module_perf.contractSummary.launchEffectTitle") }}</template>
          <div class="text-xs leading-5">
            <div>1. {{ t("module_perf.contractSummary.launchEffectUnlock") }}</div>
            <div>2. {{ t("module_perf.contractSummary.launchEffectNotify") }}</div>
          </div>
        </ElAlert>
      </div>
      <template #footer>
        <ElButton @click="launchVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton type="primary" :loading="launching" @click="confirmLaunch">
          {{ t("module_perf.contractSummary.launchConfirm") }}
        </ElButton>
      </template>
    </FaDialog>

    <PerfContractDetailDrawer
      v-model="detailVisible"
      :contract-id="activeContractId"
      @changed="refreshAll"
    />

    <FaDialog
      v-model="transferVisible"
      :title="t('module_perf.contractSummary.transferTitle')"
      width="520px"
    >
      <div class="space-y-3">
        <div class="text-sm text-(--el-text-color-secondary)">
          {{ transferRow?.dept_name }} · {{ transferRow?.party_b_name || "—" }}
        </div>
        <ElSelect
          v-model="transferUserId"
          filterable
          :loading="userLoading"
          style="width: 100%"
          :placeholder="t('module_perf.contractSummary.transferOwner')"
        >
          <ElOption
            v-for="item in userOptions"
            :key="item.id"
            :label="`${item.name}（${item.username}）`"
            :value="item.id ?? 0"
            :disabled="!item.id"
          />
        </ElSelect>
        <ElInput
          v-model="transferReason"
          type="textarea"
          :rows="3"
          :placeholder="t('module_perf.contractSummary.transferReason')"
        />
      </div>
      <template #footer>
        <ElButton @click="transferVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="primary"
          :loading="transferLoading"
          :disabled="!transferUserId || !transferReason.trim()"
          @click="handleTransfer"
        >
          {{ t("module_perf.contractSummary.transferConfirm") }}
        </ElButton>
      </template>
    </FaDialog>

    <FaDialog
      v-model="archiveVisible"
      :title="t('module_perf.contractSummary.archive')"
      width="520px"
    >
      <div class="space-y-3">
        <ElSelect
          v-model="archivePeriodCode"
          style="width: 100%"
          :placeholder="t('module_perf.contractSummary.archivePeriod')"
        >
          <ElOption
            v-for="item in periods"
            :key="item.id"
            :label="`${item.period_code} · ${item.name}`"
            :value="item.period_code"
          />
        </ElSelect>
        <ElInput
          v-model="archiveReason"
          type="textarea"
          :rows="3"
          :placeholder="t('module_perf.contractSummary.archiveReason')"
        />
        <ElAlert type="warning" :closable="false" show-icon>
          {{ t("module_perf.contractSummary.archiveHint") }}
        </ElAlert>
      </div>
      <template #footer>
        <ElButton @click="archiveVisible = false">{{ t("common.cancel") }}</ElButton>
        <ElButton
          type="warning"
          :loading="archiveLoading"
          :disabled="!archivePeriodCode"
          @click="handleArchive"
        >
          {{ t("module_perf.contractSummary.archiveConfirm") }}
        </ElButton>
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfContractSummary",
  inheritAttrs: false,
});

import { ElButton, ElMessage, ElTag } from "element-plus";
import { useTableStore, useUserStore } from "@stores";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  type ContractApprovalStatus,
  type ContractSignStatus,
  type PerfContractFilter,
  type PerfContractItem,
  type PerfContractPeriodOption,
  type PerfContractStats,
} from "@/api/module_perf/contract";
import PerfUserAPI, { type PerfUserItem } from "@/api/module_perf/user";
import { checkPerm } from "@/utils/checkPerm";
import PerfContractDetailDrawer from "../components/contract-detail-drawer.vue";
import { orgTypeLabel, orgTypeOptions } from "@/views/module_perf/review/org-type";
import { useAgentBusinessContext } from "@/components/ai-agent/context";
import {
  CONTRACT_SIGN_META,
  CONTRACT_SIGN_OPTIONS,
  CONTRACT_STATUS_META,
  CONTRACT_STATUS_OPTIONS,
  periodSelectOptions,
  resolveApiError,
} from "../components/contract-meta";

const { t } = useI18n();
const tableStore = useTableStore();

interface SummarySearchForm {
  period_id?: number;
  approval_status?: ContractApprovalStatus;
  sign_status?: ContractSignStatus;
  dept_id?: number;
  dept_type?: string;
  incomplete_only?: boolean;
}

const periods = ref<PerfContractPeriodOption[]>([]);
const depts = ref<Array<{ dept_id: number; dept_name: string }>>([]);
const searchForm = ref<SummarySearchForm>({});
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.contract.filter.period"),
    key: "period_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.periodAll"),
      clearable: true,
      options: periodSelectOptions(periods.value, true),
    },
  },
  {
    label: t("module_perf.contract.filter.approvalStatus"),
    key: "approval_status",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.approvalStatusAll"),
      clearable: true,
      options: CONTRACT_STATUS_OPTIONS.map((item) => ({
        label: t(item.labelKey),
        value: item.value,
      })),
    },
  },
  {
    label: t("module_perf.contract.filter.signStatus"),
    key: "sign_status",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.signStatusAll"),
      clearable: true,
      options: CONTRACT_SIGN_OPTIONS.map((item) => ({
        label: t(item.labelKey),
        value: item.value,
      })),
    },
  },
  {
    label: t("module_perf.contract.filter.dept"),
    key: "dept_id",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.deptAll"),
      clearable: true,
      filterable: true,
      options: depts.value.map((item) => ({ label: item.dept_name, value: item.dept_id })),
    },
  },
  {
    label: t("module_perf.contract.filter.deptType"),
    key: "dept_type",
    type: "select",
    props: {
      placeholder: t("module_perf.contract.filter.deptTypeAll"),
      clearable: true,
      options: orgTypeOptions(),
    },
  },
  {
    label: "",
    key: "incomplete_only",
    type: "checkbox",
    slots: { default: () => t("module_perf.contractSummary.incompleteOnly") },
  },
]);
const stats = ref<PerfContractStats>({
  total: 0,
  submitted: 0,
  in_approval: 0,
  approved: 0,
  signed: 0,
  rejected: 0,
});
const detailVisible = ref(false);
const activeContractId = ref<number>();
const userStore = useUserStore();
const isAdmin = computed(() => Boolean(userStore.basicInfo.admin_privilege));
const isOps = computed(() =>
  Boolean(
    userStore.info?.roles?.some((role: { code?: string }) => role.code === "president_office_ops")
  )
);

const transferVisible = ref(false);
const transferRow = ref<PerfContractItem>();
const transferUserId = ref<number>();
const transferReason = ref("");
const transferLoading = ref(false);
const userLoading = ref(false);
const userOptions = ref<PerfUserItem[]>([]);

const archiveVisible = ref(false);
const archivePeriodCode = ref("");
const archiveReason = ref("");
const archiveLoading = ref(false);

/** 发起考核 / 催办：运营与管理员；其余角色只读（已发起的显示状态标签） */
const canLaunch = computed(
  () => (isAdmin.value || isOps.value) && checkPerm("module_perf:contract:edit")
);

const launchVisible = ref(false);
const launching = ref(false);
const batchPreviewLoading = ref(false);
const launchMode = ref<"single" | "batch">("single");
const launchContractId = ref<number | null>(null);
const launchDepts = ref<string[]>([]);

/** 批量发起弹窗展示的周期编码（筛选栏选中的周期） */
const currentPeriodCode = computed(
  () => periods.value.find((item) => item.id === searchForm.value.period_id)?.period_code ?? ""
);

// 合约总表：周期与部门来自筛选栏，切换后下一次提问立即使用新范围。
useAgentBusinessContext(() => ({
  period_code: currentPeriodCode.value || undefined,
  period_id: searchForm.value.period_id,
  dept_id: searchForm.value.dept_id,
}));

const launchTitle = computed(() =>
  launchMode.value === "batch"
    ? t("module_perf.contractSummary.launchBatchTitle", { count: launchDepts.value.length })
    : t("module_perf.contractSummary.launchTitle", { dept: launchDepts.value[0] ?? "" })
);

/** 行内操作：未签完 → 催办；已签约未发起 → 发起考核；已发起 → 状态标签 */
function operationCell(row: PerfContractItem) {
  const launched = Boolean(row.evaluation_launched_at);
  const signed = row.sign_status === "both_signed" && !row.archived;
  const children = [];
  if (canLaunch.value && !row.archived) {
    if (signed) {
      children.push(
        launched
          ? h(
              ElTag,
              { size: "small", type: "success", effect: "plain" },
              () => `✓ ${t("module_perf.contractSummary.launched")}`
            )
          : h(
              ElButton,
              {
                size: "small",
                type: "primary",
                onClick: (event: MouseEvent) => {
                  event.stopPropagation();
                  openLaunch(row);
                },
              },
              () => t("module_perf.contractSummary.launch")
            )
      );
    } else {
      children.push(
        h(
          ElButton,
          {
            size: "small",
            type: "warning",
            plain: true,
            onClick: (event: MouseEvent) => {
              event.stopPropagation();
              void handleRemind(row);
            },
          },
          () => t("module_perf.contractSummary.remind")
        )
      );
    }
  } else if (launched) {
    children.push(
      h(ElTag, { size: "small", type: "success", effect: "plain" }, () =>
        t("module_perf.contractSummary.launched")
      )
    );
  }
  // 转移负责人：管理员维护动作，文档原型未列，保留在操作列末尾
  if (isAdmin.value && !row.archived) {
    children.push(
      h(
        ElButton,
        {
          size: "small",
          link: true,
          type: "primary",
          onClick: (event: MouseEvent) => {
            event.stopPropagation();
            void openTransfer(row);
          },
        },
        () => t("module_perf.contractSummary.transferTitle")
      )
    );
  }
  if (!children.length) return h("span", { class: "text-(--el-text-color-secondary)" }, "—");
  return h("div", { class: "inline-flex flex-wrap items-center justify-center gap-1" }, children);
}

function openLaunch(row: PerfContractItem): void {
  if (!row.id || row.evaluation_launched_at) return;
  launchMode.value = "single";
  launchContractId.value = row.id;
  launchDepts.value = [row.dept_name ?? ""];
  launchVisible.value = true;
}

async function openBatchLaunch(): Promise<void> {
  const periodId = searchForm.value.period_id;
  if (!periodId) {
    ElMessage.warning(t("module_perf.contractSummary.launchPeriodRequired"));
    return;
  }
  batchPreviewLoading.value = true;
  try {
    const res = await PerfContractAPI.launchEvaluationBatch({
      period_id: periodId,
      dept_id: searchForm.value.dept_id,
      dept_type: searchForm.value.dept_type,
      dry_run: true,
    });
    const result = res.data.data;
    if (!result?.count) {
      ElMessage.info(t("module_perf.contractSummary.launchBatchEmpty"));
      return;
    }
    launchMode.value = "batch";
    launchContractId.value = null;
    launchDepts.value = result.dept_names;
    launchVisible.value = true;
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    batchPreviewLoading.value = false;
  }
}

async function confirmLaunch(): Promise<void> {
  if (launching.value) return;
  launching.value = true;
  try {
    if (launchMode.value === "single" && launchContractId.value) {
      await PerfContractAPI.launchEvaluation({ contract_id: launchContractId.value });
    } else if (searchForm.value.period_id) {
      await PerfContractAPI.launchEvaluationBatch({
        period_id: searchForm.value.period_id,
        dept_id: searchForm.value.dept_id,
        dept_type: searchForm.value.dept_type,
      });
    }
    const count = launchDepts.value.length;
    launchVisible.value = false;
    ElMessage.success(t("module_perf.contractSummary.launchSuccess", { count }));
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    launching.value = false;
  }
}

async function handleRemind(row: PerfContractItem): Promise<void> {
  if (!row.id) return;
  try {
    const res = await PerfContractAPI.remindContract({ contract_id: row.id });
    ElMessage.success(
      t("module_perf.contractSummary.remindSuccess", {
        dept: row.dept_name ?? "",
        targets: res.data.data?.targets.join("、") ?? "",
      })
    );
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  }
}

async function handleBatchRemind(): Promise<void> {
  const periodId = searchForm.value.period_id;
  if (!periodId) {
    ElMessage.warning(t("module_perf.contractSummary.launchPeriodRequired"));
    return;
  }
  try {
    const res = await PerfContractAPI.remindContractBatch({
      period_id: periodId,
      dept_id: searchForm.value.dept_id,
      dept_type: searchForm.value.dept_type,
    });
    const count = res.data.data?.count ?? 0;
    if (!count) {
      ElMessage.info(t("module_perf.contractSummary.remindBatchEmpty"));
      return;
    }
    ElMessage.success(t("module_perf.contractSummary.remindBatchSuccess", { count }));
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  }
}

function openDetail(row: PerfContractItem): void {
  if (!row.id) return;
  activeContractId.value = row.id;
  detailVisible.value = true;
}

async function openTransfer(row: PerfContractItem): Promise<void> {
  if (!row.id || row.archived) return;
  transferRow.value = row;
  transferUserId.value = undefined;
  transferReason.value = "";
  transferVisible.value = true;
  userLoading.value = true;
  try {
    const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100 });
    userOptions.value = res.data.data?.items ?? [];
  } finally {
    userLoading.value = false;
  }
}

async function handleTransfer(): Promise<void> {
  const row = transferRow.value;
  if (!row?.id || !transferUserId.value || !transferReason.value.trim()) return;
  transferLoading.value = true;
  try {
    await PerfContractAPI.transferContract({
      contract_id: row.id,
      new_party_b_id: transferUserId.value,
      reason: transferReason.value.trim(),
    });
    ElMessage.success(t("module_perf.contractSummary.transferSuccess"));
    transferVisible.value = false;
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    transferLoading.value = false;
  }
}

function openArchive(): void {
  archivePeriodCode.value =
    periods.value.find((item) => item.id === searchForm.value.period_id)?.period_code ??
    periods.value[0]?.period_code ??
    "";
  archiveReason.value = "";
  archiveVisible.value = true;
}

async function handleArchive(): Promise<void> {
  if (!archivePeriodCode.value || archiveLoading.value) return;
  archiveLoading.value = true;
  try {
    const res = await PerfContractAPI.archiveContract({
      period_code: archivePeriodCode.value,
      reason: archiveReason.value.trim(),
    });
    const result = res.data.data;
    ElMessage.success(
      t("module_perf.contractSummary.archiveResult", {
        archived: result?.archived_count ?? 0,
        skipped: result?.skipped_count ?? 0,
      })
    );
    archiveVisible.value = false;
    await refreshAll();
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    archiveLoading.value = false;
  }
}

const statCards = computed(() => [
  {
    key: "total",
    label: t("module_perf.contractSummary.stats.total"),
    value: stats.value.total,
  },
  {
    key: "submitted",
    label: t("module_perf.contractSummary.stats.submitted"),
    value: stats.value.submitted,
    tone: "primary" as const,
  },
  {
    key: "inApproval",
    label: t("module_perf.contractSummary.stats.inApproval"),
    value: stats.value.in_approval,
    tone: "info" as const,
  },
  {
    key: "approved",
    label: t("module_perf.contractSummary.stats.approved"),
    value: stats.value.approved,
    tone: "success" as const,
  },
  {
    key: "signed",
    label: t("module_perf.contractSummary.stats.signed"),
    value: stats.value.signed,
    tone: "success" as const,
  },
  {
    key: "rejected",
    label: t("module_perf.contractSummary.stats.rejected"),
    value: stats.value.rejected,
    tone: "danger" as const,
  },
]);

/** 当前卡点：后端未单独返回时，按审批/签约状态推导责任角色 */
function currentHolder(row: PerfContractItem): { label: string; stayDays: number } {
  const days = daysSince(row.updated_time || row.submitted_time);
  if (row.sign_status === "both_signed") {
    return { label: t("module_perf.contractSummary.holder.done"), stayDays: 0 };
  }
  if (row.sign_status === "sign_rejected") {
    return { label: t("module_perf.contractSummary.holder.ops"), stayDays: days };
  }
  if (row.approval_status === "rejected") {
    return {
      label: row.party_b_name || t("module_perf.contractSummary.holder.partyB"),
      stayDays: days,
    };
  }
  if (row.approval_status === "pending_emt") {
    return { label: row.emt_name || t("module_perf.contractSummary.holder.emt"), stayDays: days };
  }
  if (row.approval_status === "pending_review") {
    return { label: t("module_perf.contractSummary.holder.ops"), stayDays: days };
  }
  if (row.approval_status === "pending_coo") {
    return { label: t("module_perf.contractSummary.holder.coo"), stayDays: days };
  }
  if (row.approval_status === "pending_ceo") {
    return { label: t("module_perf.contractSummary.holder.ceo"), stayDays: days };
  }
  if (row.approval_status === "ceo_approved") {
    if (row.sign_status === "unsigned") {
      return { label: t("module_perf.contractSummary.holder.opsInitiate"), stayDays: days };
    }
    if (row.sign_status === "sign_initiated") {
      return {
        label: row.party_b_name || t("module_perf.contractSummary.holder.partyB"),
        stayDays: days,
      };
    }
    if (row.sign_status === "party_b_signed") {
      return {
        label: row.party_a_name || t("module_perf.contractSummary.holder.partyA"),
        stayDays: days,
      };
    }
  }
  if (row.approval_status === "draft") {
    return { label: t("module_perf.contractSummary.holder.draft"), stayDays: days };
  }
  return { label: "—", stayDays: days };
}

function daysSince(value?: string | null): number {
  if (!value) return 0;
  const time = new Date(value.replace(" ", "T")).getTime();
  if (!Number.isFinite(time)) return 0;
  return Math.max(0, Math.floor((Date.now() - time) / 86_400_000));
}

const {
  columns,
  columnChecks,
  data,
  loading,
  error,
  pagination,
  getData,
  replaceSearchParams,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: PerfContractAPI.summaryContract,
    apiParams: { page_no: 1, page_size: 10 },
    immediate: true,
    columnsFactory: () => [
      {
        prop: "dept_name",
        label: t("module_perf.contractSummary.col.dept"),
        minWidth: 160,
        showOverflowTooltip: true,
        formatter: (row: PerfContractItem) =>
          h("b", { class: "font-semibold" }, row.dept_name ?? "—"),
      },
      {
        prop: "dept_type",
        label: t("module_perf.contractSummary.col.deptType"),
        width: 120,
        formatter: (row: PerfContractItem) => orgTypeLabel(row.dept_type) || "—",
      },
      {
        prop: "period_code",
        label: t("module_perf.contractSummary.col.period"),
        width: 100,
        formatter: (row: PerfContractItem) => row.period_code ?? "—",
      },
      {
        prop: "approval_status",
        label: t("module_perf.contractSummary.col.approvalStatus"),
        width: 140,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_STATUS_META[row.approval_status ?? "draft"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "sign_status",
        label: t("module_perf.contractSummary.col.signStatus"),
        width: 130,
        formatter: (row: PerfContractItem) => {
          const meta = CONTRACT_SIGN_META[row.sign_status ?? "unsigned"];
          return h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey));
        },
      },
      {
        prop: "current_holder",
        label: t("module_perf.contractSummary.col.currentHolder"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => {
          const info = currentHolder(row);
          const children = [h("span", info.label)];
          if (info.stayDays >= 3) {
            children.push(
              h(ElTag, { size: "small", type: "danger", effect: "plain" }, () =>
                t("module_perf.contractSummary.stayDays", { days: info.stayDays })
              )
            );
          } else if (info.stayDays > 0) {
            children.push(
              h(
                "span",
                { class: "text-xs text-(--el-text-color-secondary)" },
                `${info.stayDays}${t("module_perf.contractSummary.days")}`
              )
            );
          }
          return h("div", { class: "flex flex-wrap items-center gap-1" }, children);
        },
      },
      {
        prop: "target_count",
        label: t("module_perf.contractSummary.col.targetCount"),
        width: 100,
        formatter: (row: PerfContractItem) => String(row.target_count ?? 0),
      },
      {
        prop: "weight_total",
        label: t("module_perf.contractSummary.col.weightTotal"),
        width: 110,
        formatter: (row: PerfContractItem) => {
          if (!row.weight_total) return "—";
          const text = `${row.weight_total}%`;
          const balanced = Number(row.weight_total) === 100;
          return h(
            "b",
            { class: balanced ? "text-(--el-color-success)" : "text-(--el-color-danger)" },
            text
          );
        },
      },
      {
        prop: "version_no",
        label: t("module_perf.contractVersion.version"),
        width: 90,
        formatter: (row: PerfContractItem) => (row.version_no ? `${row.version_no}.0` : "—"),
      },
      {
        prop: "party_b_name",
        label: t("module_perf.contractSummary.col.partyB"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.party_b_name || row.owner_name || "—",
      },
      {
        prop: "party_a_name",
        label: t("module_perf.contractSummary.col.partyA"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.party_a_name || "—",
      },
      {
        prop: "emt_name",
        label: t("module_perf.contractSummary.col.emt"),
        minWidth: 120,
        formatter: (row: PerfContractItem) => row.emt_name || "—",
      },
      {
        prop: "updated_time",
        label: t("module_perf.contractSummary.col.updatedAt"),
        minWidth: 170,
        formatter: (row: PerfContractItem) => row.updated_time ?? "—",
      },
      {
        prop: "operation",
        label: t("module_perf.pendingSign.operation"),
        width: 220,
        align: "center",
        fixed: "right",
        formatter: (row: PerfContractItem) => operationCell(row),
      },
    ],
  },
});

async function loadPeriods(): Promise<void> {
  try {
    const res = await PerfContractAPI.contractOptions();
    periods.value = res.data.data?.periods ?? [];
    depts.value = res.data.data?.depts ?? [];
  } catch {
    periods.value = [];
    depts.value = [];
  }
}

async function loadStats(): Promise<void> {
  try {
    const res = await PerfContractAPI.statsContract(currentQuery());
    stats.value = res.data.data ?? {
      total: 0,
      submitted: 0,
      in_approval: 0,
      approved: 0,
      signed: 0,
      rejected: 0,
    };
  } catch {
    // 统计失败不清空表格，卡片保持上次值
  }
}

function currentQuery(): PerfContractFilter {
  const form = searchForm.value;
  return {
    period_id: form.period_id,
    approval_status: form.approval_status,
    sign_status: form.sign_status,
    dept_id: form.dept_id,
    dept_type: form.dept_type,
    incomplete_only: form.incomplete_only === true ? true : undefined,
  };
}

async function loadData(): Promise<void> {
  replaceSearchParams(currentQuery());
  await getData();
}

async function refreshAll(): Promise<void> {
  await Promise.all([loadData(), loadStats()]);
}

async function handleSearch(): Promise<void> {
  await refreshAll();
}

async function handleSearchReset(): Promise<void> {
  searchForm.value = {};
  await refreshAll();
}

onMounted(async () => {
  await loadPeriods();
  // 与原型一致：默认只看当前考核周期（可清空看全部），批量发起考核也用它作范围
  const current = periods.value.find((item) => item.is_current) ?? periods.value[0];
  if (current) searchForm.value.period_id = current.id;
  await loadStats();
});
</script>
