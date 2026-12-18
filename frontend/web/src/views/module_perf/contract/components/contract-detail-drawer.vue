<!--
  经营合约详情抽屉（我的合约 / 待签约 / 合约总表共用）。

  - 概览：合约主体、审批/签约状态、签署人、冻结版本与历史在途标记；
  - 指标：只读目标明细（含四列审批意见）；
  - 审批记录：按轮次展示历史意见、调整与签署动作；
  - 签署记录：sign_b / sign_a 的结构化流水；
  - 版本：冻结快照、历史版本与版本差异。
  签署与历史在途重置的按钮状态以后端 `can_sign` / `can_reset_legacy` 为准。
-->
<template>
  <FaDialog
    :model-value="modelValue"
    :title="t('module_perf.myContract.detailTitle')"
    width="1080px"
    form-mode="detail"
    @update:model-value="emit('update:modelValue', $event)"
    @close="emit('update:modelValue', false)"
  >
    <div v-loading="loading" class="min-h-40">
      <ElResult
        v-if="error"
        icon="warning"
        :title="t('module_perf.pageState.errorTitle')"
        :image-size="60"
      >
        <template #extra>
          <ElButton type="primary" plain @click="load">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </template>
      </ElResult>
      <template v-else-if="detail">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <b class="text-base">{{ detail.dept_name || "—" }}</b>
          <ElTag size="small" :type="statusMeta(detail.approval_status).type">
            {{ t(statusMeta(detail.approval_status).labelKey) }}
          </ElTag>
          <ElTag size="small" :type="signMeta(detail.sign_status).type">
            {{ t(signMeta(detail.sign_status).labelKey) }}
          </ElTag>
          <ElTag v-if="detail.legacy_in_flight" size="small" type="danger" effect="plain">
            {{ t("module_perf.contractVersion.legacyTag") }}
          </ElTag>
          <ElTag v-if="detail.version_no" size="small" type="success" effect="plain">
            {{ t("module_perf.contractVersion.currentVersionTag", { version: detail.version_no }) }}
          </ElTag>
        </div>

        <ElAlert
          v-if="detail.legacy_in_flight"
          class="mb-3"
          type="warning"
          :closable="false"
          show-icon
          :title="t('module_perf.contractVersion.legacyHint')"
        />

        <ElTabs v-model="tab">
          <ElTabPane :label="t('module_perf.contractVersion.tabOverview')" name="overview">
            <ElDescriptions :column="2" border size="small">
              <ElDescriptionsItem :label="t('module_perf.myContract.dept')">
                {{ detail.dept_name || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.myContract.period')">
                {{ detail.period_code || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractTarget.status')">
                {{ t(statusMeta(detail.approval_status).labelKey) }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.myContract.signStatus')">
                {{ t(signMeta(detail.sign_status).labelKey) }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.myContract.partyB')">
                {{ detail.party_b_name || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.myContract.partyA')">
                {{ detail.party_a_name || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractApproval.detailEmt')">
                {{ detail.emt_name || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractSummary.col.owner')">
                {{ detail.owner_name || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.pendingSign.weightTotal')">
                {{ detail.weight_total ? `${detail.weight_total}%` : "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractSummary.col.targetCount')">
                {{ detail.target_count ?? 0 }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractApproval.submitCountLabel')">
                {{ (detail.submit_count ?? 0) + 1 }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractVersion.version')">
                {{ detail.version_no ? `V${detail.version_no}` : "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.contractApproval.detailSubmittedAt')">
                {{ detail.submitted_time || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem :label="t('module_perf.myContract.signedAt')">
                {{ detail.signed_time || "—" }}
              </ElDescriptionsItem>
              <ElDescriptionsItem
                v-if="detail.reject_reason"
                :label="t('module_perf.contractApproval.rejectReason')"
                :span="2"
              >
                <span class="whitespace-pre-wrap">{{ detail.reject_reason }}</span>
              </ElDescriptionsItem>
            </ElDescriptions>
          </ElTabPane>

          <ElTabPane :label="t('module_perf.myContract.targetsTitle')" name="targets">
            <PerfContractTargetTable :targets="detail.targets ?? []" />
          </ElTabPane>

          <ElTabPane :label="t('module_perf.contractVersion.tabHistory')" name="history">
            <PerfContractApprovalRecords :records="detail.approval_records ?? []" />
          </ElTabPane>

          <ElTabPane :label="t('module_perf.contractVersion.tabSignRecords')" name="sign">
            <ElEmpty
              v-if="!(detail.sign_records ?? []).length"
              :image-size="50"
              :description="t('module_perf.contractVersion.noSignRecords')"
            />
            <FaTable
              v-else
              :data="detail.sign_records"
              :columns="signColumns"
              row-key="party"
              border
              size="small"
              :show-table-header="false"
              disable-row-drag
            >
              <template #party="{ row }">{{ t(signPartyLabelKey(row.party)) }}</template>
              <template #version_no="{ row }">
                {{ row.version_no ? `V${row.version_no}` : "—" }}
              </template>
            </FaTable>
          </ElTabPane>

          <ElTabPane
            v-if="!fromTask"
            :label="t('module_perf.contractVersion.tabVersions')"
            name="versions"
          >
            <PerfContractVersionHistory
              :contract-id="detail.id ?? 0"
              :current-version="detail.version_no"
            />
          </ElTabPane>
        </ElTabs>
      </template>
    </div>

    <template #footer>
      <ElButton @click="emit('update:modelValue', false)">
        {{ t("module_perf.myContract.close") }}
      </ElButton>
      <ElButton
        v-if="detail?.can_reset_legacy"
        v-hasPerm="'module_perf:contract:edit'"
        type="warning"
        plain
        :loading="resetting"
        @click="handleResetLegacy"
      >
        {{ t("module_perf.contractVersion.legacyReset") }}
      </ElButton>
      <ElButton
        v-if="
          detail?.can_sign &&
          detail.sign_party &&
          (fromTask || hasAuth('module_perf:contract:sign'))
        "
        type="danger"
        plain
        :loading="rejecting"
        @click="handleRejectSign"
      >
        {{ t("module_perf.pendingSign.reject") }}
      </ElButton>
      <ElButton
        v-if="
          detail?.can_sign &&
          detail.sign_party &&
          (fromTask || hasAuth('module_perf:contract:sign'))
        "
        type="primary"
        :loading="signing"
        @click="handleSign"
      >
        {{ t(signPartyLabelKey(detail.sign_party)) }}
      </ElButton>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractDetailDrawer" });

import { ElMessage, ElMessageBox } from "element-plus";
import { useAuth } from "@/hooks/core/useAuth";
import PerfContractAPI, { type PerfContractDetail } from "@/api/module_perf/contract";
import type { ColumnOption } from "@/types/component";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import PerfContractApprovalRecords from "./contract-approval-records.vue";
import PerfContractTargetTable from "./contract-target-table.vue";
import PerfContractVersionHistory from "./contract-version-history.vue";
import {
  CONTRACT_SIGN_META,
  CONTRACT_STATUS_META,
  resolveApiError,
  signPartyLabelKey,
} from "./contract-meta";

const props = defineProps<{
  modelValue: boolean;
  contractId?: number;
  fromTask?: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [value: boolean];
  changed: [];
}>();

const { t } = useI18n();
const { hasAuth } = useAuth();
const detail = ref<PerfContractDetail | null>(null);
const loading = ref(false);
const error = ref(false);
const tab = ref("overview");
const signing = ref(false);
const rejecting = ref(false);
const resetting = ref(false);

function statusMeta(status?: string) {
  return CONTRACT_STATUS_META[(status as keyof typeof CONTRACT_STATUS_META) ?? "draft"];
}

function signMeta(status?: string) {
  return CONTRACT_SIGN_META[(status as keyof typeof CONTRACT_SIGN_META) ?? "unsigned"];
}

const signColumns = computed<ColumnOption[]>(() => [
  {
    prop: "party",
    label: t("module_perf.contractVersion.signParty"),
    width: 110,
    useSlot: true,
  },
  {
    prop: "operator_name",
    label: t("module_perf.contractVersion.signOperator"),
    minWidth: 120,
  },
  {
    prop: "operated_time",
    label: t("module_perf.contractVersion.signTime"),
    minWidth: 170,
  },
  {
    prop: "version_no",
    label: t("module_perf.contractVersion.version"),
    width: 100,
    useSlot: true,
  },
  {
    prop: "comment",
    label: t("module_perf.contractVersion.signComment"),
    minWidth: 180,
    showOverflowTooltip: true,
  },
]);

async function load(): Promise<void> {
  if (!props.contractId) {
    detail.value = null;
    return;
  }
  loading.value = true;
  error.value = false;
  try {
    const response = await PerfContractAPI.detailContract(
      props.contractId,
      props.fromTask ? {} : undefined
    );
    detail.value = response.data.data ?? null;
  } catch {
    detail.value = null;
    error.value = true;
  } finally {
    loading.value = false;
  }
}

watch(
  () => [props.modelValue, props.contractId] as const,
  ([visible]) => {
    if (visible) void load();
  },
  { immediate: true }
);

async function handleSign(): Promise<void> {
  const contract = detail.value;
  if (!contract?.id || !contract.sign_party || signing.value) return;
  try {
    await ElMessageBox.confirm(
      t("module_perf.pendingSign.signConfirm", { dept: contract.dept_name ?? "" }),
      t(signPartyLabelKey(contract.sign_party)),
      {
        type: "warning",
        confirmButtonText: t("module_perf.pendingSign.confirmSign"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
  } catch {
    return;
  }
  signing.value = true;
  try {
    await PerfContractAPI.signContract(
      { contract_id: contract.id, party: contract.sign_party },
      props.fromTask
    );
    ElMessage.success(t("module_perf.pendingSign.signSuccess"));
    if (props.fromTask) emit("update:modelValue", false);
    else await load();
    emit("changed");
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.signFailed")));
  } finally {
    signing.value = false;
  }
}

async function handleRejectSign(): Promise<void> {
  const contract = detail.value;
  if (!contract?.id || !contract.sign_party || rejecting.value) return;
  let reason: string;
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.pendingSign.rejectHint", { dept: contract.dept_name ?? "" }),
      t("module_perf.pendingSign.rejectTitle", {
        party: t(signPartyLabelKey(contract.sign_party)),
      }),
      {
        type: "warning",
        inputType: "textarea",
        inputPlaceholder: t("module_perf.pendingSign.rejectReasonPlaceholder"),
        inputValidator: (value: string) =>
          Boolean(value?.trim()) || t("module_perf.pendingSign.rejectReasonRequired"),
        confirmButtonText: t("module_perf.pendingSign.reject"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
      }
    );
    reason = result.value.trim();
  } catch {
    return;
  }
  rejecting.value = true;
  try {
    await PerfContractAPI.rejectSignContract(
      { contract_id: contract.id, party: contract.sign_party, reason },
      props.fromTask
    );
    ElMessage.success(t("module_perf.pendingSign.rejectSuccess"));
    if (props.fromTask) emit("update:modelValue", false);
    else await load();
    emit("changed");
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pendingSign.rejectFailed")));
  } finally {
    rejecting.value = false;
  }
}

async function handleResetLegacy(): Promise<void> {
  const contract = detail.value;
  if (!contract?.id || resetting.value) return;
  let reason: string;
  try {
    const result = await ElMessageBox.prompt(
      t("module_perf.contractVersion.legacyResetHint"),
      t("module_perf.contractVersion.legacyReset"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.contractVersion.confirmReset"),
        cancelButtonText: t("module_perf.pendingSign.cancel"),
        inputType: "textarea",
        inputPlaceholder: t("module_perf.contractVersion.legacyResetPlaceholder"),
        inputValidator: (value: string) =>
          Boolean(value?.trim()) || t("module_perf.contractVersion.legacyResetRequired"),
      }
    );
    reason = result.value.trim();
  } catch {
    return;
  }
  resetting.value = true;
  try {
    await PerfContractAPI.resetLegacyContract({ contract_id: contract.id, reason });
    ElMessage.success(t("module_perf.contractVersion.legacyResetSuccess"));
    await load();
    emit("changed");
  } catch (error: unknown) {
    ElMessage.error(resolveApiError(error, t("module_perf.pageState.errorDesc")));
  } finally {
    resetting.value = false;
  }
}
</script>
