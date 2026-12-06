<!--
  经营合约目标制定（P3 核心页）：

  - 行 = 指标，列 = 二级策略 / 指标名称 / 类型 / 衡量维度 / 年度目标值 / 权重 / 赋分上限 /
    初审意见 / 分管EMT意见 / COO意见 / CEO意见；四列意见由审批页各节点写入，本页只读，
    用于审批人逐条反馈后被考核人可查（需求「二次修改 4」「三次修改 2」）；
  - 4 种来源（strategy / library / ai / manual）逐格锁定，见 `LOCK_MATRIX`：
    strategy 不可删除，锁定指标名称/类型/衡量维度/年度目标值，权重可填；library / ai 锁定
    指标名称、类型、衡量维度；manual 全可编；`cap_score` 在所有来源下都只读（初审增量调整）；
  - 权重不变式：四类指标（含战略）合计 = 100 才可提交；团队管理指标合计 ≤ 10%（服务端校验）；
  - 三个追加通道：手工新增、指标库（真实 `biz_index_library`）、战略承接（真实 `biz_strategy_l2`）；
    AI 建议通道依赖 P6 AI 接入，按钮保持禁用并明示原因，不生成假数据。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="flex flex-wrap items-start justify-between gap-3">
        <div class="min-w-0">
          <div class="flex flex-wrap items-center gap-2">
            <b class="text-base">{{ t("module_perf.contractTarget.title") }}</b>
            <ElTag size="small" :type="statusMeta.type">{{ t(statusMeta.labelKey) }}</ElTag>
            <ElTag v-if="contract && (contract.submit_count ?? 0) > 0" size="small" type="info">
              {{
                t("module_perf.contractApproval.submitCount", {
                  count: (contract.submit_count ?? 0) + 1,
                })
              }}
            </ElTag>
            <ElTag v-if="!editable" size="small" type="warning" effect="plain">
              {{ t("module_perf.contractTarget.readOnly") }}
            </ElTag>
          </div>
          <p class="mt-1 mb-0 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.desc") }}
          </p>
        </div>
        <div class="flex flex-wrap items-center gap-2">
          <ElButton
            v-hasPerm="'module_perf:contract:edit'"
            :disabled="!canAddManual"
            :icon="Plus"
            @click="handleAddManual"
          >
            {{ t("module_perf.contractTarget.addTarget") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:contract:edit'"
            :disabled="!canAddLibrary"
            :icon="Collection"
            @click="openLibrary"
          >
            {{ t("module_perf.contractTarget.fromLibrary") }}
          </ElButton>
          <ElButton
            v-if="!indexWriteTypes"
            v-hasPerm="'module_perf:contract:edit'"
            :disabled="!canImportStrategy"
            :icon="Share"
            @click="openStrategy"
          >
            {{ t("module_perf.contractTarget.fromStrategy") }}
          </ElButton>
          <ElTooltip :content="t('module_perf.contractTarget.aiPending')" placement="top">
            <span>
              <ElButton disabled :icon="MagicStick">
                {{ t("module_perf.contractTarget.aiAssistant") }}
              </ElButton>
            </span>
          </ElTooltip>
        </div>
      </div>
    </ElCard>

    <!-- 基础信息：周期 / 部门 / 分管 EMT / 乙方 / 状态 -->
    <ElCard class="fa-card-xs mt-3 shrink-0">
      <div class="grid grid-cols-2 gap-3 lg:grid-cols-5">
        <div class="min-w-0">
          <div class="mb-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.period") }}
          </div>
          <ElSelect
            v-model="periodId"
            class="w-full"
            filterable
            :placeholder="t('module_perf.contractTarget.period')"
          >
            <ElOption
              v-for="item in options.periods"
              :key="item.id"
              :label="`${item.period_code} · ${item.name}`"
              :value="item.id"
            />
          </ElSelect>
        </div>
        <div class="min-w-0">
          <div class="mb-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.dept") }}
          </div>
          <ElSelect
            v-model="deptId"
            class="w-full"
            filterable
            :disabled="options.depts.length <= 1"
            :placeholder="t('module_perf.contractTarget.dept')"
          >
            <ElOption
              v-for="item in options.depts"
              :key="item.dept_id"
              :label="item.dept_name"
              :value="item.dept_id"
            />
          </ElSelect>
        </div>
        <div class="min-w-0">
          <div class="mb-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.emt") }}
          </div>
          <div class="truncate text-sm">{{ deptInfo?.party_a_name || "—" }}</div>
        </div>
        <div class="min-w-0">
          <div class="mb-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.partyB") }}
          </div>
          <div class="truncate text-sm">{{ deptInfo?.party_b_name || "—" }}</div>
        </div>
        <div class="min-w-0">
          <div class="mb-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.contractTarget.status") }}
          </div>
          <div class="text-sm">{{ t(statusMeta.labelKey) }}</div>
        </div>
      </div>
    </ElCard>

    <ElAlert
      v-if="status === 'rejected' && contract?.reject_reason"
      class="mt-3"
      type="error"
      :closable="false"
      show-icon
    >
      <template #title>{{ t("module_perf.contractTarget.rejectReason") }}</template>
      <div class="text-sm">{{ contract.reject_reason }}</div>
    </ElAlert>

    <ElCard class="fa-table-card">
      <FaTableHeader layout="refresh,size" :loading="loading" @refresh="loadSheet">
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <b>{{ t("module_perf.contractTarget.matrixTitle") }}</b>
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractTarget.matrixHint") }}
            </span>
            <ElButton link type="primary" @click="matrixVisible = !matrixVisible">
              {{
                matrixVisible
                  ? t("module_perf.contractTarget.hideMatrix")
                  : t("module_perf.contractTarget.showMatrix")
              }}
            </ElButton>
          </div>
        </template>
      </FaTableHeader>

      <!-- 4 来源 × 7 字段锁定矩阵：与行内单元格使用同一份 LOCK_RULES -->
      <div v-show="matrixVisible" class="mb-3 shrink-0 overflow-x-auto">
        <div
          class="mb-1 flex flex-wrap items-center gap-2 text-xs text-(--el-text-color-secondary)"
        >
          <span>{{ t("module_perf.contractTarget.lockMatrixTitle") }}</span>
          <span class="inline-flex items-center gap-1">
            <ElIcon><EditPen /></ElIcon>{{ t("module_perf.contractTarget.lock.edit") }}
          </span>
          <span class="inline-flex items-center gap-1">
            <ElIcon><Lock /></ElIcon>{{ t("module_perf.contractTarget.lock.locked") }}
          </span>
          <span>{{ t("module_perf.contractTarget.lock.readonly") }}</span>
          <span>{{ t("module_perf.contractTarget.lock.fixed") }}</span>
        </div>
        <table class="w-full border-collapse text-xs">
          <thead>
            <tr class="bg-(--el-fill-color-light)">
              <th class="border border-(--el-border-color-lighter) px-2 py-1 text-left font-medium">
                {{ t("module_perf.contractTarget.sourceLabel") }}
              </th>
              <th
                v-for="field in visibleMatrixFields"
                :key="field.key"
                class="border border-(--el-border-color-lighter) px-2 py-1 font-medium"
              >
                {{ t(field.labelKey) }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="row in LOCK_MATRIX" :key="row.source">
              <td class="border border-(--el-border-color-lighter) px-2 py-1">
                {{ t(row.labelKey) }}
              </td>
              <td
                v-for="field in visibleMatrixFields"
                :key="field.key"
                class="border border-(--el-border-color-lighter) px-2 py-1 text-center"
              >
                <span :class="LOCK_STATE_STYLE[row.cells[field.key]].class">
                  {{ t(LOCK_STATE_STYLE[row.cells[field.key]].labelKey) }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <ElAlert v-if="loadError" class="mb-2 shrink-0" type="error" :closable="false" show-icon>
        <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
        <div class="flex flex-wrap items-center gap-2">
          <span>{{ t("module_perf.pageState.errorDesc") }}</span>
          <ElButton size="small" type="primary" plain @click="loadSheet">
            {{ t("module_perf.pageState.retry") }}
          </ElButton>
        </div>
      </ElAlert>

      <FaTable
        :loading="loading"
        :data="rows"
        row-key="row_key"
        border
        disable-row-drag
        :size="tableStore.tableSize"
        :row-class-name="rowClassName"
        :empty-text="emptyText"
      >
        <ElTableColumn
          type="index"
          :label="t('module_perf.contractTarget.col.seq')"
          width="56"
          fixed
        />
        <ElTableColumn :label="t('module_perf.contractTarget.col.strategy')" min-width="170">
          <template #default="{ row }">
            <ElInput
              v-if="canEditCell(row, 'strategy')"
              v-model="row.strategy_name"
              class="h-7 text-xs"
              :placeholder="t('module_perf.contractTarget.col.strategy')"
            />
            <span v-else class="text-sm">{{ row.strategy_name || "—" }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('index')"
          :label="t('module_perf.contractTarget.col.index')"
          min-width="220"
        >
          <template #default="{ row }">
            <ElInput
              v-if="canEditCell(row, 'index')"
              v-model="row.index_name"
              class="h-7 text-sm"
              :placeholder="t('module_perf.contractTarget.col.index')"
            />
            <span v-else class="inline-flex items-center gap-1">
              <span class="text-sm">{{ row.index_name || "—" }}</span>
              <ElIcon
                v-if="lockOf(row, 'index') === 'locked'"
                class="text-(--el-text-color-secondary)"
              >
                <Lock />
              </ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('type')"
          :label="t('module_perf.contractTarget.col.type')"
          width="150"
        >
          <template #default="{ row }">
            <ElSelect
              v-if="canEditCell(row, 'type')"
              v-model="row.index_type"
              class="w-full"
              :placeholder="t('module_perf.contractTarget.col.type')"
            >
              <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
            </ElSelect>
            <ElTag v-else-if="row.source === 'strategy'" size="small" type="warning" effect="plain">
              {{ t("module_perf.contractTarget.source.strategy") }}
            </ElTag>
            <span v-else class="text-sm">{{ row.index_type || "—" }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('dimension')"
          :label="t('module_perf.contractTarget.col.dimension')"
          min-width="200"
        >
          <template #default="{ row }">
            <ElInput
              v-if="canEditCell(row, 'dimension')"
              v-model="row.measure_dimension"
              class="h-7 text-sm"
              :placeholder="t('module_perf.contractTarget.col.dimension')"
            />
            <span v-else class="inline-flex items-start gap-1">
              <span class="text-sm whitespace-normal">{{ row.measure_dimension || "—" }}</span>
              <ElIcon
                v-if="lockOf(row, 'dimension') === 'locked'"
                class="mt-1 text-(--el-text-color-secondary)"
              >
                <Lock />
              </ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('target')"
          :label="t('module_perf.contractTarget.col.target')"
          min-width="150"
        >
          <template #default="{ row }">
            <ElInput
              v-if="canEditCell(row, 'target')"
              v-model="row.annual_target"
              class="h-7 text-sm"
              :placeholder="t('module_perf.contractTarget.col.target')"
            />
            <span v-else class="inline-flex items-center gap-1">
              <span class="text-sm">{{ row.annual_target || "—" }}</span>
              <ElIcon
                v-if="lockOf(row, 'target') === 'locked'"
                class="text-(--el-text-color-secondary)"
              >
                <Lock />
              </ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('weight')"
          :label="t('module_perf.contractTarget.col.weight')"
          width="130"
        >
          <template #default="{ row }">
            <div v-if="canEditCell(row, 'weight')" class="flex items-center gap-1">
              <ElInput v-model="row.weight" class="w-16" size="small" placeholder="—" />
              <span class="text-sm text-(--el-text-color-secondary)">%</span>
            </div>
            <span v-else class="inline-flex items-center gap-1">
              <span class="text-sm">{{ row.weight ? `${row.weight}%` : "—" }}</span>
              <ElIcon
                v-if="lockOf(row, 'weight') === 'locked'"
                class="text-(--el-text-color-secondary)"
              >
                <Lock />
              </ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-if="fieldVisible('capScore')"
          :label="t('module_perf.contractTarget.col.capScore')"
          width="120"
        >
          <template #default="{ row }">
            <span class="inline-flex items-center gap-1">
              <span class="text-sm">{{ row.cap_score ? `${row.cap_score}分` : "100分" }}</span>
              <ElIcon
                v-if="lockOf(row, 'capScore') === 'locked'"
                class="text-(--el-text-color-secondary)"
              >
                <Lock />
              </ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          v-for="opinion in OPINION_COLUMNS"
          :key="opinion.field"
          :label="t(opinion.labelKey)"
          min-width="160"
        >
          <template #default="{ row }">
            <span class="text-sm whitespace-normal">{{ row[opinion.field] || "—" }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn
          :label="t('module_perf.contractTarget.col.source')"
          width="110"
          align="center"
        >
          <template #default="{ row }">
            <ElTag size="small" :type="sourceTag(row).type" effect="plain">
              {{ t(sourceTag(row).labelKey) }}
            </ElTag>
          </template>
        </ElTableColumn>
        <ElTableColumn
          :label="t('module_perf.contractTarget.col.operation')"
          width="80"
          align="center"
        >
          <template #default="{ row }">
            <ElButton
              v-if="canRemoveRow(row)"
              v-hasPerm="'module_perf:contract:edit'"
              link
              type="danger"
              :icon="Delete"
              @click="removeRow(row)"
            />
            <span v-else class="text-xs text-(--el-text-color-secondary)">—</span>
          </template>
        </ElTableColumn>
      </FaTable>

      <div
        class="mt-2 flex shrink-0 flex-col gap-1 rounded-md border border-(--el-border-color-lighter) p-3 text-xs"
      >
        <div class="flex items-center justify-between">
          <span class="font-medium">{{ t("module_perf.contractTarget.footerTotal") }}</span>
          <span
            class="font-semibold"
            :class="
              weightWarning || missingWeightRows.length
                ? 'text-(--el-color-danger)'
                : 'text-(--el-color-success)'
            "
          >
            {{ fieldVisible("weight") ? `${weightTotalStr}%` : "—" }}
            <span v-if="weightWarning" class="ml-1 font-normal">
              {{ weightDiffText }}
            </span>
          </span>
        </div>
        <div v-if="missingWeightRows.length" class="text-(--el-color-danger)">
          {{
            t("module_perf.contractTarget.weightMissing", { rows: missingWeightRows.join(", ") })
          }}
        </div>
        <div class="text-(--el-text-color-secondary)">
          {{ t("module_perf.contractTarget.matrixHint") }}
        </div>
      </div>
    </ElCard>

    <div v-if="canSaveDraft || canSubmit" class="mt-3 flex justify-end gap-2">
      <ElButton v-if="canSaveDraft" :loading="saving" :icon="DocumentChecked" @click="handleSave">
        {{ t("module_perf.contractTarget.saveDraft") }}
      </ElButton>
      <ElButton
        v-if="canSubmit"
        type="primary"
        :loading="submitting"
        :icon="Promotion"
        @click="handleSubmit"
      >
        {{
          status === "rejected"
            ? t("module_perf.contractTarget.resubmit")
            : t("module_perf.contractTarget.submit")
        }}
      </ElButton>
    </div>

    <!-- 指标库选择 -->
    <ElDialog
      v-model="library.visible"
      :title="t('module_perf.contractTarget.libraryTitle')"
      width="960px"
    >
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <ElSelect
          v-model="library.indexType"
          class="w-48"
          clearable
          :placeholder="t('module_perf.contractTarget.libraryType')"
        >
          <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
        </ElSelect>
        <ElInput
          v-model="library.keyword"
          class="w-64"
          clearable
          :placeholder="t('module_perf.contractTarget.librarySearch')"
          @keyup.enter="loadLibrary"
        />
        <ElButton type="primary" plain @click="loadLibrary">{{
          t("module_perf.contractTarget.search")
        }}</ElButton>
      </div>
      <ElTable
        v-loading="library.loading"
        :data="library.items"
        row-key="id"
        border
        height="380"
        @selection-change="onLibrarySelectionChange"
      >
        <ElTableColumn type="selection" width="48" :selectable="canSelectLibraryItem" />
        <ElTableColumn
          prop="name"
          :label="t('module_perf.contractTarget.col.index')"
          min-width="220"
          show-overflow-tooltip
        />
        <ElTableColumn
          prop="index_type"
          :label="t('module_perf.contractTarget.col.type')"
          width="150"
        />
        <ElTableColumn
          prop="category"
          :label="t('module_perf.contractTarget.libraryCategory')"
          width="140"
        />
        <ElTableColumn
          v-if="fieldVisible('dimension')"
          prop="definition"
          :label="t('module_perf.contractTarget.col.dimension')"
          min-width="260"
          show-overflow-tooltip
        />
        <template #empty>
          <ElEmpty :image-size="60" :description="t('module_perf.contractTarget.libraryEmpty')" />
        </template>
      </ElTable>
      <template #footer>
        <div class="flex items-center justify-between">
          <span class="text-xs text-(--el-text-color-secondary)">
            {{
              t("module_perf.contractTarget.librarySelected", { count: library.selected.length })
            }}
          </span>
          <div class="flex gap-2">
            <ElButton @click="library.visible = false">{{
              t("module_perf.contractTarget.cancel")
            }}</ElButton>
            <ElButton type="primary" @click="confirmLibrary">{{
              t("module_perf.contractTarget.confirm")
            }}</ElButton>
          </div>
        </div>
      </template>
    </ElDialog>

    <!-- 战略承接选择 -->
    <ElDialog
      v-model="strategy.visible"
      :title="t('module_perf.contractTarget.strategyTitle')"
      width="860px"
    >
      <ElTable
        v-loading="strategy.loading"
        :data="strategy.items"
        row-key="id"
        border
        height="360"
        @selection-change="onStrategySelectionChange"
      >
        <ElTableColumn type="selection" width="48" />
        <ElTableColumn
          prop="strategy_name"
          :label="t('module_perf.contractTarget.col.strategy')"
          min-width="180"
          show-overflow-tooltip
        />
        <ElTableColumn
          prop="index_name"
          :label="t('module_perf.contractTarget.col.index')"
          min-width="240"
          show-overflow-tooltip
        />
        <ElTableColumn
          v-if="fieldVisible('dimension')"
          prop="measure_dimension"
          :label="t('module_perf.contractTarget.col.dimension')"
          min-width="240"
          show-overflow-tooltip
        />
        <ElTableColumn
          v-if="fieldVisible('target')"
          prop="annual_target"
          :label="t('module_perf.contractTarget.col.target')"
          min-width="200"
          show-overflow-tooltip
        />
        <template #empty>
          <ElEmpty :image-size="60" :description="t('module_perf.contractTarget.strategyEmpty')" />
        </template>
      </ElTable>
      <template #footer>
        <div class="flex items-center justify-between">
          <span class="text-xs text-(--el-text-color-secondary)">
            {{
              t("module_perf.contractTarget.librarySelected", { count: strategy.selected.length })
            }}
          </span>
          <div class="flex gap-2">
            <ElButton @click="strategy.visible = false">{{
              t("module_perf.contractTarget.cancel")
            }}</ElButton>
            <ElButton type="primary" @click="confirmStrategy">{{
              t("module_perf.contractTarget.confirm")
            }}</ElButton>
          </div>
        </div>
      </template>
    </ElDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfContractTarget",
  inheritAttrs: false,
});

import {
  Collection,
  Delete,
  DocumentChecked,
  EditPen,
  Lock,
  MagicStick,
  Plus,
  Promotion,
  Share,
} from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useTableStore } from "@stores";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import PerfContractAPI, {
  PERF_CONTRACT_API_READY,
  type ContractApprovalStatus,
  type ContractTargetSource,
  type PerfContractDeptOption,
  type PerfContractDetail,
  type PerfContractLibraryOption,
  type PerfContractOptions,
  type PerfContractStrategyOption,
  type PerfContractTargetFormItem,
  type PerfContractTargetItem,
} from "@/api/module_perf/contract";
import { useAuth } from "@/hooks";
import { useUserStore } from "@stores";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();
const tableStore = useTableStore();

/** 手工录入可选类型：战略指标只能由部门战略承接带入，不在下拉中提供 */
const TYPE_OPTIONS = ["财务指标", "业务指标", "团队管理指标"] as const;
/** 受限角色（财务/人力BP）只能新增本角色指标类型；null 表示不限 */
const indexWriteTypes = ref<string[] | null>(null);
const typeOptions = computed(() =>
  indexWriteTypes.value
    ? TYPE_OPTIONS.filter((item) => indexWriteTypes.value?.includes(item))
    : [...TYPE_OPTIONS]
);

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

const SOURCE_TAG: Record<
  ContractTargetSource,
  { labelKey: string; type: "info" | "warning" | "success" | "primary" | "danger" }
> = {
  manual: { labelKey: "module_perf.contractTarget.source.manual", type: "info" },
  library: { labelKey: "module_perf.contractTarget.source.library", type: "primary" },
  ai: { labelKey: "module_perf.contractTarget.source.ai", type: "warning" },
  strategy: { labelKey: "module_perf.contractTarget.source.strategy", type: "danger" },
};

/** 7 个受锁定矩阵约束的字段 */
const MATRIX_FIELDS = [
  { key: "strategy", labelKey: "module_perf.contractTarget.col.strategy" },
  { key: "index", labelKey: "module_perf.contractTarget.col.index" },
  { key: "type", labelKey: "module_perf.contractTarget.col.type" },
  { key: "dimension", labelKey: "module_perf.contractTarget.col.dimension" },
  { key: "target", labelKey: "module_perf.contractTarget.col.target" },
  { key: "weight", labelKey: "module_perf.contractTarget.col.weight" },
  { key: "capScore", labelKey: "module_perf.contractTarget.col.capScore" },
] as const;

/** 四列审批意见：本页只读展示，由审批页各节点写入对应列 */
const OPINION_COLUMNS = [
  { field: "review_opinion", labelKey: "module_perf.contractTarget.col.reviewOpinion" },
  { field: "emt_opinion", labelKey: "module_perf.contractTarget.col.emtOpinion" },
  { field: "coo_opinion", labelKey: "module_perf.contractTarget.col.cooOpinion" },
  { field: "ceo_opinion", labelKey: "module_perf.contractTarget.col.ceoOpinion" },
] as const;

type MatrixFieldKey = (typeof MATRIX_FIELDS)[number]["key"];
const fieldCodes: Partial<Record<MatrixFieldKey, string>> = {
  index: "indexName",
  type: "indexType",
  dimension: "measureDim",
  target: "yearTarget",
  weight: "weight",
  capScore: "scoreCeiling",
};
const fieldPermissions = ref<Record<string, "hidden" | "read" | "edit">>({});
function fieldLevel(field: MatrixFieldKey) {
  const code = fieldCodes[field];
  return code ? (fieldPermissions.value[code] ?? "hidden") : "edit";
}
function fieldVisible(field: MatrixFieldKey) {
  return fieldLevel(field) !== "hidden";
}
const visibleMatrixFields = computed(() => MATRIX_FIELDS.filter(({ key }) => fieldVisible(key)));
type LockState = "edit" | "locked" | "readonly" | "fixed";

/**
 * 4 来源 × 7 字段锁定矩阵（逐格判定，单元格渲染与矩阵图共用本表）。
 * edit = 可编辑；locked = 系统带入并显示锁图标；readonly = 只读展示；fixed = 固定值展示。
 */
const LOCK_MATRIX: Array<{
  source: ContractTargetSource;
  labelKey: string;
  cells: Record<MatrixFieldKey, LockState>;
}> = [
  {
    source: "manual",
    labelKey: "module_perf.contractTarget.source.manual",
    cells: {
      strategy: "edit",
      index: "edit",
      type: "edit",
      dimension: "edit",
      target: "edit",
      weight: "edit",
      capScore: "fixed",
    },
  },
  {
    source: "library",
    labelKey: "module_perf.contractTarget.source.library",
    cells: {
      strategy: "edit",
      index: "locked",
      type: "readonly",
      dimension: "locked",
      target: "edit",
      weight: "edit",
      capScore: "readonly",
    },
  },
  {
    source: "ai",
    labelKey: "module_perf.contractTarget.source.ai",
    cells: {
      strategy: "edit",
      index: "locked",
      type: "readonly",
      dimension: "locked",
      target: "edit",
      weight: "edit",
      capScore: "readonly",
    },
  },
  {
    source: "strategy",
    labelKey: "module_perf.contractTarget.source.strategy",
    cells: {
      strategy: "edit",
      index: "locked",
      type: "fixed",
      dimension: "readonly",
      target: "locked",
      weight: "edit",
      capScore: "locked",
    },
  },
];

const LOCK_STATE_STYLE: Record<LockState, { labelKey: string; class: string }> = {
  edit: { labelKey: "module_perf.contractTarget.lock.edit", class: "text-(--el-color-primary)" },
  locked: {
    labelKey: "module_perf.contractTarget.lock.locked",
    class: "text-(--el-color-warning)",
  },
  readonly: {
    labelKey: "module_perf.contractTarget.lock.readonly",
    class: "text-(--el-text-color-secondary)",
  },
  fixed: {
    labelKey: "module_perf.contractTarget.lock.fixed",
    class: "text-(--el-text-color-secondary)",
  },
};

type TargetRow = PerfContractTargetItem & { row_key: string };

const options = ref<PerfContractOptions>({ periods: [], depts: [] });
const periodId = ref<number>();
const deptId = ref<number>();
const contract = ref<PerfContractDetail | null>(null);
const deptInfo = ref<PerfContractDeptOption | null>(null);
const rows = ref<TargetRow[]>([]);
const loading = ref(false);
const loadError = ref(false);
const saving = ref(false);
const submitting = ref(false);
const matrixVisible = ref(true);
const optionsLoading = ref(true);
const strategyMergedKey = ref("");
let tempSeq = 0;
let loadSeq = 0;
let savedTargets = "";
/** 已加载 / 加载中的「部门-周期」组合：避免初始化阶段 watch 与 onMounted 重复请求同一张表 */
const loadedKey = ref("");
let loadingKey = "";

const library = reactive({
  visible: false,
  loading: false,
  indexType: "",
  keyword: "",
  items: [] as PerfContractLibraryOption[],
  selected: [] as PerfContractLibraryOption[],
});

const strategy = reactive({
  visible: false,
  loading: false,
  items: [] as PerfContractStrategyOption[],
  selected: [] as PerfContractStrategyOption[],
});

const status = computed<ContractApprovalStatus>(() => contract.value?.approval_status ?? "draft");
const statusMeta = computed(() => STATUS_META[status.value] ?? STATUS_META.draft);
const emptyText = computed(() =>
  contract.value
    ? t("module_perf.contractTarget.emptyTargets")
    : t("module_perf.contractTarget.empty")
);
const editable = computed(() => status.value === "draft" || status.value === "rejected");
const sheetKey = computed(() =>
  deptId.value && periodId.value ? `${deptId.value}-${periodId.value}` : ""
);
/**
 * 保存/提交能力以服务端 `target/sheet` 返回的 can_edit / can_submit 为准：
 * 身份、部门范围、指标类型收窄都在服务端解析，前端不再读 `basicInfo.roles[].duty_code`
 * （该字段并不存在，曾导致真实被考核人看不到提交按钮）。
 */
const canEditSheet = ref(false);
const canSubmitSheet = ref(false);
const canWriteSheet = computed(
  () =>
    Boolean(sheetKey.value) &&
    loadedKey.value === sheetKey.value &&
    !loadError.value &&
    editable.value &&
    indexWriteTypes.value?.length !== 0
);
const canSaveDraft = computed(
  () => canWriteSheet.value && canEditSheet.value && hasAuth("module_perf:contract:edit")
);
const canAddManual = computed(
  () => canSaveDraft.value && (indexWriteTypes.value !== null || fieldLevel("index") === "edit")
);
const canAddLibrary = computed(
  () =>
    canSaveDraft.value &&
    (indexWriteTypes.value !== null ||
      (fieldLevel("index") === "edit" && fieldLevel("type") === "edit"))
);
const canImportStrategy = computed(
  () => canSaveDraft.value && indexWriteTypes.value === null && fieldVisible("index")
);
const canSubmit = computed(
  () => canWriteSheet.value && canSubmitSheet.value && hasAuth("module_perf:contract:submit")
);

function lockOf(row: PerfContractTargetItem, field: MatrixFieldKey): LockState {
  return (
    LOCK_MATRIX.find((item) => item.source === (row.source ?? "manual"))?.cells[field] ?? "edit"
  );
}

function rowTypeWritable(row: PerfContractTargetItem): boolean {
  // 新增行允许先选类型；已有行必须是本角色可维护的类型。
  return !indexWriteTypes.value || !row.id || indexWriteTypes.value.includes(row.index_type ?? "");
}

function canEditCell(row: PerfContractTargetItem, field: MatrixFieldKey): boolean {
  if (!canSaveDraft.value || !rowTypeWritable(row) || lockOf(row, field) !== "edit") return false;
  // 受限角色的二级策略名称随指标原样保留，不在本页修改
  if (indexWriteTypes.value && field === "strategy") return false;
  // 受限角色新增指标时需要填写指标定义字段（名称/类型/衡量维度），
  // 这是“新增”而非修改既有字段，不受字段权限矩阵的只读限制。
  if (!row.id && indexWriteTypes.value) {
    return (
      field === "index" ||
      field === "type" ||
      field === "dimension" ||
      field === "target" ||
      field === "weight"
    );
  }
  return fieldLevel(field) === "edit";
}

function canRemoveRow(row: PerfContractTargetItem): boolean {
  if (!canSaveDraft.value || indexWriteTypes.value !== null || row.source === "strategy")
    return false;
  if (!row.id && !row.uuid) return true;

  // 整表保存会校验被删除行中所有已赋值字段的权限。隐藏字段的值无法从响应判断。
  const fields = {
    index: row.index_name,
    type: row.index_type,
    dimension: row.measure_dimension,
    target: row.annual_target,
    weight: row.weight || null,
    capScore: row.cap_score || null,
  };
  return (Object.keys(fields) as (keyof typeof fields)[]).every(
    (field) =>
      fieldLevel(field) === "edit" || (fieldLevel(field) === "read" && fields[field] == null)
  );
}

function rowClassName({ row }: { row: { source?: string } }): string {
  return row.source === "strategy" ? "bg-(--el-color-warning-light-9)" : "";
}

function sourceTag(row: PerfContractTargetItem) {
  return SOURCE_TAG[row.source ?? "manual"] ?? SOURCE_TAG.manual;
}

function weightOf(row: PerfContractTargetItem): number | null {
  const text = row.weight === null || row.weight === undefined ? "" : String(row.weight);
  if (text.trim() === "") return null;
  const value = Number.parseFloat(text);
  return Number.isFinite(value) ? value : null;
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

const weightTotal = computed(() =>
  round2(rows.value.reduce((sum, row) => sum + (weightOf(row) ?? 0), 0))
);
const missingWeightRows = computed(() =>
  fieldVisible("weight")
    ? rows.value.flatMap((row, index) => (weightOf(row) === null ? [index + 1] : []))
    : []
);
const weightWarning = computed(
  () => fieldVisible("weight") && Math.abs(weightTotal.value - 100) > 0.01
);
const weightTotalStr = computed(() =>
  Number.isInteger(weightTotal.value) ? String(weightTotal.value) : weightTotal.value.toFixed(2)
);

const weightDiffText = computed(() => {
  const diff = round2(100 - weightTotal.value);
  return diff > 0
    ? t("module_perf.contractTarget.weightDiffUnder", { diff: diff.toFixed(2) })
    : t("module_perf.contractTarget.weightDiffOver", { diff: Math.abs(diff).toFixed(2) });
});

function newRow(source: ContractTargetSource, extra: Partial<TargetRow> = {}): TargetRow {
  tempSeq += 1;
  return {
    row_key: `tmp-${Date.now()}-${tempSeq}`,
    source,
    strategy_name: "",
    index_name: "",
    // 受限角色默认预选本角色唯一可维护的类型，避免新增空行无法填写
    index_type: indexWriteTypes.value ? (typeOptions.value[0] ?? "") : "",
    measure_dimension: "",
    annual_target: "",
    weight: "",
    cap_score: "100",
    ...extra,
  };
}

function resetFromSheet(
  detail: PerfContractDetail | null | undefined,
  targets: PerfContractTargetItem[]
): void {
  contract.value = detail ?? null;
  rows.value = targets.map((target, index) => ({
    ...target,
    row_key: target.uuid ? `row-${target.uuid}` : `tmp-${Date.now()}-${index}`,
    weight: target.weight ?? "",
    cap_score: target.cap_score ?? "",
  }));
  savedTargets = JSON.stringify(buildTargetsPayload());
}

async function loadOptions(): Promise<void> {
  optionsLoading.value = true;
  try {
    const res = await PerfContractAPI.contractOptions();
    options.value = res.data.data ?? { periods: [], depts: [] };
    const current =
      options.value.periods.find((item) => item.is_current) ?? options.value.periods[0];
    periodId.value = current?.id;
    const ownDept = options.value.depts.find(
      (item) => item.dept_id === userStore.basicInfo.dept_id
    );
    deptId.value = ownDept?.dept_id ?? options.value.depts[0]?.dept_id;
  } catch {
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    optionsLoading.value = false;
  }
}

async function loadSheet(): Promise<void> {
  if (!PERF_CONTRACT_API_READY || !deptId.value || !periodId.value) return;
  const key = `${deptId.value}-${periodId.value}`;
  if (loading.value && loadingKey === key) return;
  loadingKey = key;
  const seq = ++loadSeq;
  loading.value = true;
  loadError.value = false;
  try {
    const res = await PerfContractAPI.targetSheet({
      dept_id: deptId.value,
      period_id: periodId.value,
    });
    if (seq !== loadSeq) return;
    const sheet = res.data.data;
    fieldPermissions.value = sheet.field_permissions ?? {};
    indexWriteTypes.value = sheet.index_write_types ?? null;
    canEditSheet.value = sheet.can_edit === true;
    canSubmitSheet.value = sheet.can_submit === true;
    deptInfo.value = sheet.dept ?? null;
    resetFromSheet(sheet.contract ?? null, sheet.targets ?? []);
    loadedKey.value = key;
    await mergeStrategyTargets();
  } catch {
    if (seq === loadSeq) {
      loadError.value = true;
      canEditSheet.value = false;
      canSubmitSheet.value = false;
      resetFromSheet(null, []);
    }
  } finally {
    if (seq === loadSeq) loading.value = false;
  }
}

/** 战略指标按部门承接补齐（后端保存时同样按战略ID去重，前端只负责展示与权重填写）。 */
async function mergeStrategyTargets(): Promise<void> {
  // 受限角色不维护战略指标，战略承接由后端保存时补齐，避免前端插入不可保存的行
  if (!canImportStrategy.value || !deptId.value) return;
  const key = sheetKey.value;
  if (strategyMergedKey.value === key) return;
  strategyMergedKey.value = key;
  try {
    const res = await PerfContractAPI.strategyOptions(deptId.value, periodId.value);
    if (sheetKey.value !== key || !canImportStrategy.value) return;
    const items = res.data.data ?? [];
    const existing = new Set(
      rows.value
        .filter((row) => row.source === "strategy")
        .map((row) => row.strategy_level2_id)
        .filter(Boolean)
    );
    const missing = items.filter((item) => !existing.has(String(item.id)));
    if (!missing.length) return;
    rows.value = [...missing.map((item) => toStrategyRow(item)), ...rows.value];
  } catch {
    // 战略承接不可用（无权限/模块异常）时不阻断目标编辑，只是不自动带入
    if (strategyMergedKey.value === key) strategyMergedKey.value = "";
  }
}

function toStrategyRow(item: PerfContractStrategyOption): TargetRow {
  return newRow("strategy", {
    strategy_name: item.strategy_name,
    index_name: item.index_name,
    index_type: "战略指标",
    measure_dimension: item.measure_dimension ?? "",
    annual_target: item.annual_target ?? "",
    weight: "",
    cap_score: "100",
    strategy_level2_id: String(item.id),
  });
}

async function handleDeptOrPeriodChange(): Promise<void> {
  strategyMergedKey.value = "";
  await loadSheet();
}

function handleAddManual(): void {
  if (!canAddManual.value) return;
  rows.value = [...rows.value, newRow("manual")];
}

function removeRow(row: PerfContractTargetItem & { row_key?: string }): void {
  if (!canRemoveRow(row)) return;
  rows.value = rows.value.filter((item) => item.row_key !== row.row_key);
}

async function openLibrary(): Promise<void> {
  if (!canAddLibrary.value) return;
  library.visible = true;
  library.indexType = indexWriteTypes.value ? (typeOptions.value[0] ?? "") : "";
  library.keyword = "";
  library.selected = [];
  await loadLibrary();
}

async function loadLibrary(): Promise<void> {
  if (!canAddLibrary.value) return;
  library.loading = true;
  try {
    const res = await PerfContractAPI.libraryOptions({
      dept_id: deptId.value,
      period_id: periodId.value,
      index_type: library.indexType || undefined,
      keyword: library.keyword.trim() || undefined,
    });
    library.items = res.data.data ?? [];
  } catch {
    library.items = [];
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    library.loading = false;
  }
}

function onLibrarySelectionChange(selected: PerfContractLibraryOption[]): void {
  library.selected = selected;
}

function onStrategySelectionChange(selected: PerfContractStrategyOption[]): void {
  strategy.selected = selected;
}

function canSelectLibraryItem(item: PerfContractLibraryOption): boolean {
  return (
    canAddLibrary.value &&
    (indexWriteTypes.value !== null
      ? indexWriteTypes.value.includes(item.index_type)
      : item.definition == null || fieldLevel("dimension") === "edit")
  );
}

function confirmLibrary(): void {
  if (!canAddLibrary.value) return;
  const selected = library.selected.filter(canSelectLibraryItem);
  if (!selected.length) {
    ElMessage.warning(t("module_perf.contractTarget.libraryEmpty"));
    return;
  }
  const added = selected.map((item) =>
    newRow("library", {
      index_name: item.name,
      index_type: item.index_type,
      measure_dimension: item.definition ?? "",
      annual_target: "",
      weight: "",
      cap_score: "100",
      index_library_id: String(item.id),
    })
  );
  rows.value = [...rows.value, ...added];
  library.visible = false;
}

async function openStrategy(): Promise<void> {
  if (!canImportStrategy.value || !deptId.value) return;
  strategy.visible = true;
  strategy.selected = [];
  strategy.loading = true;
  try {
    const res = await PerfContractAPI.strategyOptions(deptId.value, periodId.value);
    strategy.items = res.data.data ?? [];
  } catch {
    strategy.items = [];
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    strategy.loading = false;
  }
}

function confirmStrategy(): void {
  if (!canImportStrategy.value) return;
  if (!strategy.selected.length) {
    ElMessage.warning(t("module_perf.contractTarget.strategyEmpty"));
    return;
  }
  const existing = new Set(
    rows.value.filter((row) => row.source === "strategy").map((row) => row.strategy_level2_id)
  );
  const added = strategy.selected
    .filter((item) => !existing.has(String(item.id)))
    .map((item) => toStrategyRow(item));
  if (!added.length) {
    ElMessage.info(t("module_perf.contractTarget.strategyDuplicate"));
    strategy.visible = false;
    return;
  }
  rows.value = [...rows.value, ...added];
  strategy.visible = false;
}

function buildTargetsPayload(): PerfContractTargetFormItem[] {
  // 受限角色新增行需要提交指标定义字段；既有行仍严格按字段权限矩阵
  const includeField = (row: TargetRow, field: MatrixFieldKey) =>
    rowTypeWritable(row) &&
    (fieldLevel(field) === "edit" || (!row.id && indexWriteTypes.value !== null));
  return rows.value.map((row) => ({
    id: row.id || undefined,
    uuid: row.uuid || undefined,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: includeField(row, "index") ? (row.index_name ?? "") : undefined,
    index_type: includeField(row, "type") ? (row.index_type ?? "") : undefined,
    measure_dimension: includeField(row, "dimension") ? (row.measure_dimension ?? "") : undefined,
    annual_target: includeField(row, "target") ? (row.annual_target ?? "") : undefined,
    weight: includeField(row, "weight") ? String(row.weight ?? "") : undefined,
    strategy_level2_id: row.strategy_level2_id ?? undefined,
    index_library_id: row.index_library_id ?? undefined,
  }));
}

function validateBeforeSave(): boolean {
  if (!deptId.value || !periodId.value) {
    ElMessage.error(t("module_perf.contractTarget.selectDeptPeriod"));
    return false;
  }
  if (!rows.value.length) {
    ElMessage.warning(t("module_perf.contractTarget.emptyTargets"));
    return false;
  }
  const missing = fieldVisible("index") && rows.value.some((row) => !(row.index_name ?? "").trim());
  if (missing) {
    ElMessage.error(t("module_perf.contractTarget.indexNameRequired"));
    return false;
  }
  return true;
}

async function handleSave(): Promise<void> {
  if (!canSaveDraft.value || !validateBeforeSave()) return;
  saving.value = true;
  try {
    const res = await PerfContractAPI.saveTarget({
      contract_id: contract.value?.id,
      dept_id: deptId.value!,
      period_id: periodId.value!,
      targets: buildTargetsPayload(),
    });
    resetFromSheet(res.data.data, res.data.data?.targets ?? []);
    strategyMergedKey.value = `${deptId.value}-${periodId.value}`;
    ElMessage.success(t("module_perf.contractTarget.saveSuccess"));
  } catch (error: unknown) {
    ElMessage.error(resolveError(error, t("module_perf.contractTarget.saveFailed")));
  } finally {
    saving.value = false;
  }
}

async function handleSubmit(): Promise<void> {
  if (!canSubmit.value) return;
  const contractId = contract.value?.id;
  if (!contractId) {
    ElMessage.warning(t("module_perf.contractTarget.saveFirst"));
    return;
  }
  if (missingWeightRows.value.length) {
    ElMessage.error(
      t("module_perf.contractTarget.weightMissing", { rows: missingWeightRows.value.join(", ") })
    );
    return;
  }
  if (weightWarning.value) {
    ElMessage.error(t("module_perf.contractTarget.weightMust100", { total: weightTotalStr.value }));
    return;
  }
  if (JSON.stringify(buildTargetsPayload()) !== savedTargets) {
    ElMessage.warning(t("module_perf.contractTarget.saveFirst"));
    return;
  }
  try {
    await ElMessageBox.confirm(
      t("module_perf.contractTarget.submitConfirm", { dept: deptInfo.value?.dept_name ?? "" }),
      t("module_perf.contractTarget.submit"),
      {
        type: "warning",
        confirmButtonText: t("module_perf.contractTarget.confirm"),
        cancelButtonText: t("module_perf.contractTarget.cancel"),
      }
    );
  } catch {
    return;
  }
  if (!canSubmit.value || contract.value?.id !== contractId) return;
  submitting.value = true;
  try {
    const res = await PerfContractAPI.submitTarget({ contract_id: contractId });
    resetFromSheet(res.data.data, res.data.data?.targets ?? []);
    ElMessage.success(t("module_perf.contractTarget.submitSuccess"));
  } catch {
    // 请求拦截器会显示服务端给出的提交失败原因。
  } finally {
    submitting.value = false;
  }
}

function resolveError(error: unknown, fallback: string): string {
  const response = (error as { response?: { data?: { msg?: string } } })?.response;
  return response?.data?.msg || fallback;
}

watch([deptId, periodId], () => {
  if (optionsLoading.value || !deptId.value || !periodId.value) return;
  const key = `${deptId.value}-${periodId.value}`;
  if (key === loadedKey.value || (loading.value && key === loadingKey)) return;
  void handleDeptOrPeriodChange();
});

onMounted(async () => {
  await loadOptions();
  await loadSheet();
});
</script>
