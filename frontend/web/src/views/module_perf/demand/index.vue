<!-- 数据合集：数据需求闭环（发起 → 分配 → 填报 → 反馈 → 进度/历史；附件与数据来源可追溯） -->
<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="searchItems"
      :is-expand="true"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
      :span="6"
      @search="handleSearch"
      @reset="handleReset"
    />

    <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:columns="columnChecks"
        v-model:showSearchBar="showSearchBar"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <FaTableHeaderLeft
            :perm-create="['module_perf:demand:add']"
            :create-loading="createLoading"
            @add="handleAdd"
          />
          <ElButton
            v-if="hasAuth('module_perf:demand:query')"
            plain
            :icon="DataAnalysis"
            @click="insightVisible = true"
          >
            {{ t("module_perf.insightAi.openData") }}
          </ElButton>
          <span class="ml-2 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.demand.desc") }}
          </span>
        </template>
      </FaTableHeader>

      <!-- 进度概览：与后端 /demand/progress 同口径（含派生逾期） -->
      <div class="grid grid-cols-2 gap-2 px-3 pb-3 md:grid-cols-5">
        <div
          v-for="card in progressCards"
          :key="card.key"
          class="rounded-md border border-(--el-border-color-lighter) px-3 py-2"
        >
          <div class="text-xs text-(--el-text-color-secondary)">{{ card.label }}</div>
          <div class="mt-1 text-xl font-semibold" :class="card.class">{{ card.value }}</div>
        </div>
      </div>
      <div class="px-3 pb-3">
        <div
          class="mb-1 flex items-center justify-between text-xs text-(--el-text-color-secondary)"
        >
          <span>{{ t("module_perf.demand.completionRate") }}</span>
          <span>{{ progress?.completion_rate ?? 0 }}%</span>
        </div>
        <ElProgress
          :percentage="Math.min(progress?.completion_rate ?? 0, 100)"
          :show-text="false"
        />
      </div>

      <!-- 请求失败：保留重试入口，不把失败伪装成空列表 -->
      <div v-if="error" class="min-h-0 flex-1 overflow-auto p-2">
        <ElAlert type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.pageState.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ t("module_perf.pageState.errorDesc") }}</span>
            <ElButton size="small" type="primary" plain @click="refreshData">
              {{ t("module_perf.pageState.retry") }}
            </ElButton>
          </div>
        </ElAlert>
      </div>

      <FaTable
        v-else
        :loading="loading"
        row-key="id"
        :data="data"
        :columns="visibleColumns"
        :pagination="pagination"
        :empty-text="t('module_perf.demand.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <!-- 新建/编辑：运营基础段 + 承接部门填报段，字段权限由后端与 usePerfFieldPermissions 双重控制 -->
    <FaDialog
      v-model="dialogVisible.visible"
      :title="dialogVisible.title"
      width="860px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <FaForm
        :key="formRenderKey"
        ref="dataFormRef"
        v-model="formData"
        :items="formItems"
        :rules="rules"
        label-suffix=":"
        :label-width="110"
        label-position="right"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        scrollbar
        max-height="70vh"
        class="crud-dialog-art-form"
      >
        <template #supporting_indexes>
          <ElSelect
            v-model="selectedIndexIds"
            class="w-full"
            multiple
            filterable
            remote
            collapse-tags
            collapse-tags-tooltip
            :remote-method="searchIndexes"
            :loading="indexLoading"
            :disabled="!fieldEditable('supportIndices')"
            :placeholder="t('module_perf.demand.indexPlaceholder')"
          >
            <ElOption
              v-for="option in indexSelectOptions"
              :key="option.value"
              :label="option.label"
              :value="option.value"
            />
          </ElSelect>
        </template>
        <template #attachments>
          <div class="w-full">
            <div v-if="formData.attachments?.length" class="mb-2 flex flex-col gap-1">
              <div
                v-for="(file, index) in formData.attachments"
                :key="`${file.url}-${index}`"
                class="flex items-center gap-2 text-sm"
              >
                <ElIcon><Document /></ElIcon>
                <ElLink type="primary" :href="file.url" target="_blank">{{ file.name }}</ElLink>
                <ElButton
                  v-if="fieldEditable('dataAttachments')"
                  link
                  type="danger"
                  size="small"
                  @click="removeAttachment(index)"
                >
                  {{ t("module_perf.demand.removeAttachment") }}
                </ElButton>
              </div>
            </div>
            <ElUpload
              v-if="fieldEditable('dataAttachments')"
              :show-file-list="false"
              :http-request="uploadAttachment"
              :disabled="attachmentUploading"
            >
              <ElButton :loading="attachmentUploading" plain type="primary" size="small">
                {{ t("module_perf.demand.uploadAttachment") }}
              </ElButton>
            </ElUpload>
            <div class="mt-1 text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.demand.attachmentTip") }}
            </div>
          </div>
        </template>
        <template #data_links>
          <div class="w-full">
            <div
              v-for="(link, index) in formData.data_links ?? []"
              :key="index"
              class="mb-2 flex flex-wrap items-center gap-2"
            >
              <ElInput
                v-model="link.label"
                class="w-40"
                :disabled="!fieldEditable('dataLinks')"
                :placeholder="t('module_perf.demand.linkLabel')"
                maxlength="200"
              />
              <ElInput
                v-model="link.url"
                class="min-w-60 flex-1"
                :disabled="!fieldEditable('dataLinks')"
                :placeholder="t('module_perf.demand.linkUrl')"
                maxlength="1000"
              />
              <ElButton
                v-if="fieldEditable('dataLinks')"
                link
                type="danger"
                @click="removeDataLink(index)"
              >
                {{ t("module_perf.demand.removeLink") }}
              </ElButton>
            </div>
            <ElButton v-if="fieldEditable('dataLinks')" link type="primary" @click="addDataLink">
              + {{ t("module_perf.demand.addLink") }}
            </ElButton>
          </div>
        </template>
      </FaForm>
    </FaDialog>

    <!-- 分配：运营指派承接部门/负责人/截止时间 -->
    <FaDialog
      v-model="assignDialogVisible"
      :title="t('module_perf.demand.assignTitle')"
      width="520px"
      dialog-class="crud-embed-dialog"
      modal-class="crud-embed-dialog"
      form-mode="update"
      :confirm-loading="assignLoading"
      @cancel="assignDialogVisible = false"
      @close="assignDialogVisible = false"
      @confirm="handleAssignSubmit"
    >
      <FaForm
        v-model="assignForm"
        :items="assignFormItems"
        label-suffix=":"
        :label-width="110"
        label-position="right"
        :span="24"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        class="crud-dialog-art-form"
      />
    </FaDialog>

    <!-- 详情：只读展示 + 历史记录 + 业务动作 -->
    <FaDrawer
      v-model="detailVisible"
      :title="t('module_perf.demand.detailTitle')"
      size="66%"
      @close="detailVisible = false"
    >
      <div v-if="detailRow" class="flex flex-col gap-4 pb-4">
        <div class="flex flex-wrap items-center gap-2">
          <span class="text-lg font-semibold">{{ detailRow.demand_content }}</span>
          <ElTag :type="statusMeta(detailRow).type" size="small">{{
            statusMeta(detailRow).label
          }}</ElTag>
          <ElTag
            v-if="detailRow.is_overdue && detailRow.status !== 'completed'"
            type="danger"
            size="small"
          >
            {{ t("module_perf.demand.status.overdue") }}
          </ElTag>
        </div>

        <ElDescriptions :column="2" border>
          <ElDescriptionsItem :label="t('module_perf.demand.period')">
            {{ detailRow.period_code || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.category')">
            {{ detailRow.category || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.dataSource')">
            {{ detailRow.data_source || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.providerDept')">
            {{ detailRow.provider_dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.owner')">
            {{ detailRow.owner_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.deadline')">
            {{ detailRow.deadline || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.appliedDepts')" :span="2">
            {{ appliedDeptNames(detailRow) || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.supportingIndexes')" :span="2">
            <div class="flex flex-wrap gap-1">
              <ElTag
                v-for="ref in detailRow.supporting_indexes ?? []"
                :key="ref.index_id ?? ref.id"
                size="small"
              >
                {{ ref.index_name || ref.name }}
              </ElTag>
              <span v-if="!detailRow.supporting_indexes?.length">—</span>
            </div>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.description')" :span="2">
            {{ detailRow.demand_description || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.updateNote')" :span="2">
            {{ detailRow.update_note || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.attachmentsLabel')" :span="2">
            <div v-if="detailRow.attachments?.length" class="flex flex-col gap-1">
              <ElLink
                v-for="file in detailRow.attachments"
                :key="file.url"
                type="primary"
                :href="file.url"
                target="_blank"
              >
                {{ file.name }}
              </ElLink>
            </div>
            <span v-else>—</span>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.dataLinks')" :span="2">
            <div v-if="detailRow.data_links?.length" class="flex flex-col gap-1">
              <ElLink
                v-for="link in detailRow.data_links"
                :key="link.url"
                type="primary"
                :href="link.url"
                target="_blank"
              >
                {{ link.label || link.url }}
              </ElLink>
            </div>
            <span v-else>—</span>
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.remark')" :span="2">
            {{ detailRow.remark || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.deptInternalNote')" :span="2">
            {{ detailRow.dept_internal_note || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.submittedAt')">
            {{ detailRow.submitted_at || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem :label="t('module_perf.demand.updatedAt')">
            {{ detailRow.updated_time || "—" }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <ElAlert v-if="detailRow.feedback" type="warning" :closable="false" show-icon>
          <template #title>
            {{ t("module_perf.demand.feedbackFrom", { name: detailRow.feedback_by_name || "—" }) }}
          </template>
          <div>{{ detailRow.feedback }}</div>
          <div class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ detailRow.feedback_at }}
          </div>
        </ElAlert>

        <div>
          <div class="mb-2 font-medium">{{ t("module_perf.demand.historyTitle") }}</div>
          <ElTimeline v-loading="historyLoading">
            <ElTimelineItem
              v-for="entry in detailHistory"
              :key="entry.id"
              :timestamp="entry.operated_at || ''"
              placement="top"
            >
              <div class="text-sm">
                <b>{{ entry.operation_label }}</b>
                <span class="ml-2 text-(--el-text-color-secondary)">{{ entry.operator_name }}</span>
              </div>
              <div v-if="entry.summary" class="text-xs text-(--el-text-color-secondary)">
                {{ entry.summary }}
              </div>
              <div v-if="entry.changes.length" class="mt-1 flex flex-col gap-1 text-xs">
                <div v-for="change in entry.changes" :key="change.field">
                  <span class="text-(--el-text-color-secondary)">{{ change.label }}：</span>
                  <span>{{ formatChange(change.before) }}</span>
                  <span class="mx-1">→</span>
                  <span>{{ formatChange(change.after) }}</span>
                </div>
              </div>
            </ElTimelineItem>
            <ElEmpty v-if="!historyLoading && !detailHistory.length" :image-size="60" />
          </ElTimeline>
        </div>
      </div>
      <template #footer>
        <div class="flex flex-wrap items-center justify-end gap-2">
          <ElButton v-if="detailRow && canEditRow(detailRow)" @click="handleEdit(detailRow)">
            {{ t("module_perf.demand.editAction") }}
          </ElButton>
          <ElButton
            v-if="detailRow && canAssign"
            type="primary"
            plain
            @click="openAssign(detailRow)"
          >
            {{ t("module_perf.demand.assignAction") }}
          </ElButton>
          <ElButton
            v-for="target in detailRow ? transitionTargets(detailRow) : []"
            :key="target"
            type="primary"
            plain
            @click="handleDetailTransition(target)"
          >
            {{ t("module_perf.demand.transitionTo", { status: statusLabel(target) }) }}
          </ElButton>
          <ElButton @click="detailVisible = false">{{ t("module_perf.demand.close") }}</ElButton>
        </div>
      </template>
    </FaDrawer>

    <PerfInsightAiDrawer v-model="insightVisible" mode="data" :period-code="currentPeriodCode" />
  </div>
</template>

<script setup lang="ts">
import { usePerfFieldPermissions } from "@/api/module_perf/field_perm";
const { loadFieldPermissions, fieldVisible, fieldEditable } =
  usePerfFieldPermissions("data_collection");

defineOptions({
  name: "ModulePerfDataCollection",
  inheritAttrs: false,
});

import type { AxiosResponse } from "axios";
import { DataAnalysis, Document } from "@element-plus/icons-vue";
import { ElMessage, ElMessageBox, ElTag } from "element-plus";
import PerfDemandAPI, {
  type DataDemandStatus,
  type PerfDemandAttachment,
  type PerfDemandForm,
  type PerfDemandItem,
  type PerfDemandProgress,
  type PerfDemandQuery,
  type PerfDemandHistory,
} from "@/api/module_perf/demand";
import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
import PerfPeriodAPI, { type PerfPeriodItem } from "@/api/module_perf/period";
import PerfDeptAPI from "@/api/module_perf/dept";
import PerfUserAPI from "@/api/module_perf/user";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { useUserStore } from "@stores";
import { renderTableOperationCell, request, type TableOperationAction } from "@utils";

const { t } = useI18n();
const { hasAuth } = useAuth();
const userStore = useUserStore();

/** 四态样式与文案（取值与旧库 data_demands.status 一致） */
const DEMAND_STATUS_META: Record<
  DataDemandStatus,
  { type: "info" | "warning" | "success" | "danger"; labelKey: string }
> = {
  pending_takeover: { type: "info", labelKey: "module_perf.demand.status.pending_takeover" },
  updating: { type: "warning", labelKey: "module_perf.demand.status.updating" },
  completed: { type: "success", labelKey: "module_perf.demand.status.completed" },
  overdue: { type: "danger", labelKey: "module_perf.demand.status.overdue" },
};

/** 状态流转白名单（与后端 DEMAND_STATUS_TRANSITIONS 一致，最终由后端校验） */
const STATUS_TRANSITIONS: Record<DataDemandStatus, DataDemandStatus[]> = {
  pending_takeover: ["updating", "overdue"],
  updating: ["completed", "overdue"],
  overdue: ["updating", "completed"],
  completed: ["updating"],
};

/** 运营动作（分配/反馈）只对总裁办运营与管理员展示；后端仍会二次校验 */
const canOps = computed(() =>
  Boolean(
    userStore.info?.admin_privilege ||
    userStore.info?.roles?.some((role) => role.code === "president_office_ops")
  )
);
const canAssign = computed(() => canOps.value && hasAuth("module_perf:demand:status"));
/** 编辑/流转按钮与后端 `_assert_can_edit` 同口径：运营、被授权编辑者、承接负责人本人 */
const isEditor = computed(() =>
  Boolean(userStore.info?.roles?.some((role) => role.code === "editor"))
);
const currentUserId = computed(() => Number(userStore.info?.id));

function ownsRow(row: PerfDemandItem) {
  return row.owner_id != null && Number(row.owner_id) === currentUserId.value;
}
// 填报段没有编辑权时（如只读的部门负责人）不显示编辑/流转，避免出现必然 403 的按钮
function canFill() {
  return fieldEditable("updateNotes");
}
function canEditRow(row: PerfDemandItem) {
  return (
    hasAuth("module_perf:demand:edit") &&
    (canOps.value || ((isEditor.value || ownsRow(row)) && canFill()))
  );
}
function canOperateRow(row: PerfDemandItem) {
  return canOps.value || (ownsRow(row) && canFill());
}

type DemandSearchForm = {
  period_code?: string;
  status?: DataDemandStatus;
  provider_dept_id?: number;
  keyword?: string;
};

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<DemandSearchForm>({});
const createLoading = ref(false);

const periods = ref<PerfPeriodItem[]>([]);
const deptOptions = ref<OptionType[]>([]);
const userOptions = ref<Array<{ label: string; value: number }>>([]);
const progress = ref<PerfDemandProgress>();
const insightVisible = ref(false);
const currentPeriodCode = ref<string>();

const progressCards = computed(() => [
  {
    key: "total",
    label: t("module_perf.demand.progressTotal"),
    value: progress.value?.total ?? 0,
    class: "",
  },
  {
    key: "pending",
    label: t("module_perf.demand.status.pending_takeover"),
    value: progress.value?.pending_takeover ?? 0,
    class: "text-(--el-text-color-secondary)",
  },
  {
    key: "updating",
    label: t("module_perf.demand.status.updating"),
    value: progress.value?.updating ?? 0,
    class: "text-(--el-color-warning)",
  },
  {
    key: "completed",
    label: t("module_perf.demand.status.completed"),
    value: progress.value?.completed ?? 0,
    class: "text-(--el-color-success)",
  },
  {
    key: "overdue",
    label: t("module_perf.demand.status.overdue"),
    value: progress.value?.overdue ?? 0,
    class: "text-(--el-color-danger)",
  },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.demand.period"),
    key: "period_code",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.demand.periodAll"),
      clearable: true,
      options: periods.value.map((item) => ({
        label: `${item.period_code ?? ""} ${item.name ?? ""}`.trim(),
        value: item.period_code,
      })),
    },
  },
  {
    label: t("module_perf.demand.statusLabel"),
    key: "status",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.demand.statusAll"),
      clearable: true,
      options: (Object.keys(DEMAND_STATUS_META) as DataDemandStatus[]).map((value) => ({
        label: t(DEMAND_STATUS_META[value].labelKey),
        value,
      })),
    },
  },
  {
    label: t("module_perf.demand.providerDept"),
    key: "provider_dept_id",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.demand.providerDeptPlaceholder"),
      clearable: true,
      filterable: true,
      options: deptOptions.value,
    },
  },
  {
    label: t("module_perf.demand.keyword"),
    key: "keyword",
    type: "input",
    span: 6,
    placeholder: t("module_perf.demand.searchPlaceholder"),
    props: { clearable: true },
  },
]);

function statusMeta(row: PerfDemandItem) {
  const meta = row.status ? DEMAND_STATUS_META[row.status] : undefined;
  const overdue = row.is_overdue && row.status !== "completed";
  return {
    type: overdue ? ("danger" as const) : (meta?.type ?? "info"),
    label: meta ? t(meta.labelKey) : "—",
  };
}

function statusLabel(status: DataDemandStatus): string {
  return t(DEMAND_STATUS_META[status].labelKey);
}

function appliedDeptNames(row: PerfDemandItem): string {
  return (row.applied_depts ?? [])
    .map((item) => item.dept_name)
    .filter(Boolean)
    .join("、");
}

function formatChange(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  if (Array.isArray(value)) return value.length ? `${value.length} 项` : "—";
  return String(value);
}

async function loadProgress(periodCode?: string) {
  try {
    const res = await PerfDemandAPI.getDemandProgress(periodCode);
    progress.value = res.data.data;
    currentPeriodCode.value = res.data.data?.period_code;
  } catch {
    progress.value = undefined;
  }
}

async function changeStatus(row: PerfDemandItem, target: DataDemandStatus) {
  if (!row.id) return;
  try {
    let feedback: string | undefined;
    if (target === "updating" && row.status === "completed" && canOps.value) {
      const result = await ElMessageBox.prompt(
        t("module_perf.demand.feedbackPrompt"),
        t("module_perf.demand.feedbackTitle"),
        {
          inputType: "textarea",
          inputValidator: (value) =>
            value?.trim() ? true : t("module_perf.demand.feedbackRequired"),
        }
      );
      feedback = result.value.trim();
    } else {
      await confirmAction(
        t("module_perf.demand.statusConfirm", {
          name: row.demand_content ?? "",
          from: row.status ? statusLabel(row.status) : "—",
          to: statusLabel(target),
        })
      );
    }
    const res = await PerfDemandAPI.changeDemandStatus(Number(row.id), target, feedback);
    ElMessage.success(t("module_perf.demand.statusSuccess"));
    detailRow.value = res.data.data;
    await Promise.all([refreshUpdate(), loadProgress(currentPeriodCode.value)]);
    await loadHistory(Number(row.id));
  } catch {
    // 用户取消或后端拒绝（错误提示已由请求层给出）
  }
}

const transitionTargets = (row: PerfDemandItem) =>
  row.status && canOperateRow(row) && hasAuth("module_perf:demand:status")
    ? STATUS_TRANSITIONS[row.status]
    : [];

function handleDetailTransition(target: DataDemandStatus) {
  if (detailRow.value) void changeStatus(detailRow.value, target);
}

function buildRowActions(row: PerfDemandItem): TableOperationAction[] {
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_perf.demand.detailAction"),
      artType: "view",
      perm: "module_perf:demand:query",
      run: () => void openDetail(row),
    },
  ];
  if (canEditRow(row)) {
    actions.push({
      key: "edit",
      label: t("module_perf.demand.editAction"),
      artType: "edit",
      perm: "module_perf:demand:edit",
      run: () => void handleEdit(row),
    });
  }
  if (canAssign.value) {
    actions.push({
      key: "assign",
      label: t("module_perf.demand.assignAction"),
      artType: "more",
      perm: "module_perf:demand:status",
      run: () => openAssign(row),
    });
  }
  for (const target of transitionTargets(row)) {
    actions.push({
      key: `status-${target}`,
      label: t("module_perf.demand.transitionTo", { status: statusLabel(target) }),
      artType: "more",
      perm: "module_perf:demand:status",
      run: () => void changeStatus(row, target),
    });
  }
  return actions;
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
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: (params: PerfDemandQuery) => PerfDemandAPI.listDemand(params),
    // 平台默认 order_by=[{"id":"asc"}]，数据合集需要「最近更新在前」
    apiParams: { page_no: 1, page_size: 10, order_by: '[{"updated_time":"desc"}]' },
    columnsFactory: () => [
      { type: "globalIndex", width: 56, label: t("module_perf.demand.seq") },
      {
        prop: "demand_content",
        label: t("module_perf.demand.demand"),
        minWidth: 220,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.demand_content || "—",
      },
      {
        prop: "data_source",
        label: t("module_perf.demand.dataSource"),
        width: 110,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.data_source || "—",
      },
      {
        prop: "supporting_indexes",
        label: t("module_perf.demand.supportingIndexes"),
        width: 100,
        formatter: (row: PerfDemandItem) =>
          t("module_perf.demand.indexCount", {
            count: row.supporting_indexes?.length ?? 0,
          }),
      },
      {
        prop: "provider_dept_name",
        label: t("module_perf.demand.providerDept"),
        minWidth: 150,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.provider_dept_name || "—",
      },
      {
        prop: "owner_name",
        label: t("module_perf.demand.owner"),
        width: 110,
        formatter: (row: PerfDemandItem) => row.owner_name || "—",
      },
      {
        prop: "deadline",
        label: t("module_perf.demand.deadline"),
        width: 170,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.deadline || "—",
      },
      {
        prop: "status",
        label: t("module_perf.demand.statusLabel"),
        width: 120,
        formatter: (row: PerfDemandItem) => {
          const meta = statusMeta(row);
          return h(ElTag, { size: "small", type: meta.type }, () => meta.label);
        },
      },
      {
        prop: "updated_time",
        label: t("module_perf.demand.updatedAt"),
        width: 180,
        showOverflowTooltip: true,
        formatter: (row: PerfDemandItem) => row.updated_time ?? "—",
      },
      {
        prop: "operation",
        label: t("module_perf.demand.operation"),
        width: 190,
        fixed: "right",
        align: "center",
        formatter: (row: PerfDemandItem) =>
          renderTableOperationCell(buildRowActions(row), { maxInline: 2 }),
      },
    ],
  },
});

const demandFieldCodes: Record<string, string> = {
  demand_content: "demandName",
  demand_description: "demandDesc",
  data_source: "dataSource",
  supporting_indexes: "supportIndices",
  provider_dept_id: "provideDept",
  provider_dept_name: "provideDept",
  owner_id: "owner",
  owner_name: "owner",
  status: "status",
  update_note: "updateNotes",
  attachments: "dataAttachments",
  data_links: "dataLinks",
  remark: "remark",
  feedback: "feedback",
  feedback_by_id: "feedback",
  feedback_by_name: "feedback",
  feedback_at: "feedback",
  dept_internal_note: "remark",
};
const visibleColumns = computed(() =>
  columns?.value.filter(
    ({ prop }) => !prop || !demandFieldCodes[prop] || fieldVisible(demandFieldCodes[prop])
  )
);
function writableDemand(form: PerfDemandForm): PerfDemandForm {
  return Object.fromEntries(
    Object.entries(form).filter(
      ([key]) => !demandFieldCodes[key] || fieldEditable(demandFieldCodes[key])
    )
  ) as PerfDemandForm;
}

// ── 指标选择（指标库远程搜索，按 ID/UUID 稳定引用） ──
const indexOptions = ref<Array<{ value: number; label: string; item: PerfIndexItem }>>([]);
const indexLoading = ref(false);
const indexCache = ref(new Map<number, { value: number; label: string; item?: PerfIndexItem }>());

function indexLabel(item: PerfIndexItem) {
  return [item.name, item.code ? `（${item.code}）` : ""].join("");
}

async function searchIndexes(keyword: string) {
  indexLoading.value = true;
  try {
    const res = await PerfIndexAPI.listIndex({
      page_no: 1,
      page_size: 20,
      keyword: keyword || undefined,
      usable: true,
    });
    const items = res.data.data?.items ?? [];
    indexOptions.value = items
      .filter((item) => item.id != null)
      .map((item) => ({ value: Number(item.id), label: indexLabel(item), item }));
    indexOptions.value.forEach((option) => indexCache.value.set(option.value, option));
  } catch {
    indexOptions.value = [];
  } finally {
    indexLoading.value = false;
  }
}

const selectedIndexIds = computed<number[]>({
  get: () =>
    (formData.value.supporting_indexes ?? [])
      .map((ref) => Number(ref.index_id ?? ref.id))
      .filter((id) => Number.isFinite(id) && id > 0),
  set: (ids) => {
    formData.value.supporting_indexes = ids.map((id) => {
      const cached = indexCache.value.get(id);
      const existing = (formData.value.supporting_indexes ?? []).find(
        (ref) => Number(ref.index_id ?? ref.id) === id
      );
      return {
        index_id: id,
        index_uuid: existing?.index_uuid ?? cached?.item?.uuid,
        index_name: existing?.index_name ?? cached?.item?.name,
        index_code: existing?.index_code ?? cached?.item?.code ?? undefined,
      };
    });
  },
});

/** 把已有引用放进选项缓存，编辑回填时标签不会退化成数字 ID */
function cacheIndexRefs(refs: PerfDemandForm["supporting_indexes"]) {
  (refs ?? []).forEach((ref) => {
    const id = Number(ref.index_id ?? ref.id);
    if (!Number.isFinite(id) || id <= 0) return;
    const label = `${ref.index_name ?? ref.name ?? id}${ref.index_code ? `（${ref.index_code}）` : ""}`;
    indexCache.value.set(id, { value: id, label });
  });
}

const indexSelectOptions = computed(() => {
  const selected = selectedIndexIds.value
    .map((id) => indexCache.value.get(id))
    .filter((option): option is { value: number; label: string; item?: PerfIndexItem } =>
      Boolean(option)
    );
  const merged = new Map<number, { value: number; label: string }>();
  [...indexOptions.value, ...selected].forEach((option) =>
    merged.set(option.value, { value: option.value, label: option.label })
  );
  return [...merged.values()];
});

// ── 附件与数据链接 ──
const attachmentUploading = ref(false);
function removeAttachment(index: number) {
  formData.value.attachments?.splice(index, 1);
}
function addDataLink() {
  if (!formData.value.data_links) formData.value.data_links = [];
  formData.value.data_links.push({ label: "", url: "" });
}
function removeDataLink(index: number) {
  formData.value.data_links?.splice(index, 1);
}
async function uploadAttachment(options: { file: File }) {
  attachmentUploading.value = true;
  try {
    const formDataPayload = new FormData();
    formDataPayload.append("file", options.file);
    const response = await request.post<
      ApiResponse<UploadFilePath>,
      AxiosResponse<ApiResponse<UploadFilePath>>
    >("/common/file/upload", formDataPayload, {
      params: { upload_type: "file" },
      headers: { "Content-Type": "multipart/form-data" },
    });
    const file = response.data.data;
    if (!file?.file_url) throw new Error("上传失败");
    if (!formData.value.attachments) formData.value.attachments = [];
    const attachment: PerfDemandAttachment = {
      name: file.origin_name || file.file_name || options.file.name,
      url: file.file_url,
      size: options.file.size,
      type: options.file.type,
    };
    formData.value.attachments.push(attachment);
    ElMessage.success(t("module_perf.demand.uploadSuccess"));
  } catch {
    ElMessage.error(t("module_perf.demand.uploadFailed"));
  } finally {
    attachmentUploading.value = false;
  }
}

// ── 详情与历史 ──
const detailVisible = ref(false);
const detailRow = ref<PerfDemandItem>();
const detailHistory = ref<PerfDemandHistory[]>([]);
const historyLoading = ref(false);

async function openDetail(row: PerfDemandItem) {
  detailRow.value = row;
  detailVisible.value = true;
  await loadHistory(Number(row.id));
}
async function loadHistory(id: number) {
  historyLoading.value = true;
  try {
    const res = await PerfDemandAPI.getDemandHistory(id);
    detailHistory.value = res.data.data ?? [];
  } finally {
    historyLoading.value = false;
  }
}

// ── 分配 ──
const assignDialogVisible = ref(false);
const assignLoading = ref(false);
const assignTarget = ref<PerfDemandItem>();
const assignForm = ref<{
  provider_dept_id?: number;
  owner_id?: number | null;
  deadline?: string | null;
}>({});

const assignFormItems = computed<FormItem[]>(() => [
  {
    key: "provider_dept_id",
    label: t("module_perf.demand.providerDept"),
    type: "select",
    span: 24,
    props: {
      options: deptOptions.value,
      filterable: true,
      placeholder: t("module_perf.demand.providerDeptPlaceholder"),
    },
  },
  {
    key: "owner_id",
    label: t("module_perf.demand.owner"),
    type: "select",
    span: 24,
    props: {
      options: userOptions.value,
      filterable: true,
      clearable: true,
      placeholder: t("module_perf.demand.ownerAutoTip"),
    },
  },
  {
    key: "deadline",
    label: t("module_perf.demand.deadline"),
    type: "datetime",
    span: 24,
    props: {
      type: "datetime",
      format: "YYYY-MM-DD HH:mm:ss",
      "value-format": "YYYY-MM-DDTHH:mm:ssZ",
      placeholder: t("module_perf.demand.deadlinePlaceholder"),
    },
  },
]);

function openAssign(row: PerfDemandItem) {
  assignTarget.value = row;
  assignForm.value = {
    provider_dept_id: row.provider_dept_id ?? undefined,
    owner_id: row.owner_id ?? undefined,
    deadline: row.deadline ?? undefined,
  };
  assignDialogVisible.value = true;
  void loadUserOptions();
}

async function handleAssignSubmit() {
  if (!assignTarget.value?.id || !assignForm.value.provider_dept_id) {
    ElMessage.warning(t("module_perf.demand.providerDeptRequired"));
    return;
  }
  assignLoading.value = true;
  try {
    const res = await PerfDemandAPI.assignDemand(Number(assignTarget.value.id), {
      provider_dept_id: Number(assignForm.value.provider_dept_id),
      owner_id: assignForm.value.owner_id ?? null,
      deadline: assignForm.value.deadline ?? null,
    });
    ElMessage.success(t("module_perf.demand.assignSuccess"));
    assignDialogVisible.value = false;
    if (detailRow.value?.id === res.data.data?.id) detailRow.value = res.data.data;
    await Promise.all([refreshUpdate(), loadProgress(currentPeriodCode.value)]);
  } finally {
    assignLoading.value = false;
  }
}

// ── 新建/编辑 ──
const initialFormData: PerfDemandForm = {
  id: undefined,
  period_id: undefined,
  demand_content: "",
  demand_description: "",
  category: "",
  data_source: "",
  supporting_indexes: [],
  applied_dept_ids: [],
  provider_dept_id: undefined,
  owner_id: undefined,
  deadline: null,
  remark: "",
  update_note: "",
  attachments: [],
  data_links: [],
  dept_internal_note: "",
};

const formData = ref<PerfDemandForm>({ ...initialFormData });
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  period_id: [
    { required: true, message: t("module_perf.demand.periodRequired"), trigger: "change" },
  ],
  demand_content: [
    { required: true, message: t("module_perf.demand.contentRequired"), trigger: "blur" },
  ],
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<PerfDemandForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey,
    createApi: (form) => PerfDemandAPI.createDemand(writableDemand(form)),
    updateApi: (id, form) => PerfDemandAPI.updateDemand(id, writableDemand(form)),
    titles: {
      create: t("module_perf.demand.create"),
      update: t("module_perf.demand.editTitle"),
    },
    onCreateSuccess: async () => {
      ElMessage.success(t("module_perf.demand.createSuccess"));
      await Promise.all([refreshCreate(), loadProgress(currentPeriodCode.value)]);
    },
    onUpdateSuccess: async () => {
      ElMessage.success(t("module_perf.demand.updateSuccess"));
      await Promise.all([refreshUpdate(), loadProgress(currentPeriodCode.value)]);
      if (detailRow.value?.id === formData.value.id) {
        detailRow.value = data.value.find((row) => row.id === formData.value.id);
      }
    },
  });

const formItems = computed<FormItem[]>(() =>
  (
    [
      {
        key: "period_id",
        label: t("module_perf.demand.period"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.periodPlaceholder"),
          options: periods.value.map((item) => ({
            label: `${item.period_code ?? ""} ${item.name ?? ""}`.trim(),
            value: Number(item.id),
          })),
        },
      },
      {
        key: "category",
        label: t("module_perf.demand.category"),
        type: "input",
        span: 12,
        placeholder: t("module_perf.demand.categoryPlaceholder"),
        props: { maxlength: 100, clearable: true },
      },
      {
        key: "demand_content",
        label: t("module_perf.demand.demand"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.contentPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
      {
        key: "demand_description",
        label: t("module_perf.demand.description"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.descriptionPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "data_source",
        label: t("module_perf.demand.dataSource"),
        type: "input",
        span: 12,
        placeholder: t("module_perf.demand.dataSourcePlaceholder"),
        props: { maxlength: 200, clearable: true },
      },
      {
        key: "supporting_indexes",
        label: t("module_perf.demand.supportingIndexes"),
        type: "custom",
        span: 12,
      },
      {
        key: "provider_dept_id",
        label: t("module_perf.demand.providerDept"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.providerDeptPlaceholder"),
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "applied_dept_ids",
        label: t("module_perf.demand.appliedDepts"),
        type: "select",
        span: 12,
        props: {
          multiple: true,
          collapseTags: true,
          filterable: true,
          clearable: true,
          options: deptOptions.value,
        },
      },
      {
        key: "owner_id",
        label: t("module_perf.demand.owner"),
        type: "select",
        span: 12,
        props: {
          placeholder: t("module_perf.demand.ownerPlaceholder"),
          filterable: true,
          clearable: true,
          options: userOptions.value,
        },
      },
      {
        key: "deadline",
        label: t("module_perf.demand.deadline"),
        type: "datetime",
        span: 12,
        props: {
          type: "datetime",
          format: "YYYY-MM-DD HH:mm:ss",
          // 带时区的 ISO 值：后端按 timestamptz 比较，避免「同一时刻不同表示」被判成已修改
          "value-format": "YYYY-MM-DDTHH:mm:ssZ",
          placeholder: t("module_perf.demand.deadlinePlaceholder"),
        },
      },
      {
        key: "update_note",
        label: t("module_perf.demand.updateNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.updateNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "attachments",
        label: t("module_perf.demand.attachmentsLabel"),
        type: "custom",
        span: 24,
      },
      {
        key: "data_links",
        label: t("module_perf.demand.dataLinks"),
        type: "custom",
        span: 24,
      },
      {
        key: "dept_internal_note",
        label: t("module_perf.demand.deptInternalNote"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.deptInternalNotePlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 5000, showWordLimit: true },
      },
      {
        key: "remark",
        label: t("module_perf.demand.remark"),
        type: "input",
        span: 24,
        placeholder: t("module_perf.demand.remarkPlaceholder"),
        props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
      },
    ] as FormItem[]
  )
    .filter(({ key }) => !key || !demandFieldCodes[key] || fieldVisible(demandFieldCodes[key]))
    .map((item) => {
      const field = item.key ? demandFieldCodes[item.key] : undefined;
      return field && !fieldEditable(field)
        ? { ...item, props: { ...item.props, disabled: true } }
        : item;
    })
);

async function handleSearch(params: DemandSearchForm) {
  await searchBarRef.value?.validate?.();
  // 清空下拉时 Element Plus 会回填空字符串，后端把它们当非法 int/枚举
  const cleaned = Object.fromEntries(
    Object.entries(params).filter(([, value]) => value !== "" && value != null)
  ) as DemandSearchForm;
  searchForm.value = { ...cleaned };
  replaceSearchParams({ ...cleaned });
  await Promise.all([getData(), loadProgress(cleaned.period_code)]);
}

async function handleReset() {
  searchForm.value = {};
  await resetSearchParams();
  await loadProgress();
}

async function handleAdd() {
  createLoading.value = true;
  try {
    const defaultPeriod = periods.value.find((item) => item.is_current) ?? periods.value[0];
    await handleOpenDialog("create", undefined, {
      period_id: defaultPeriod?.id ? Number(defaultPeriod.id) : undefined,
    });
  } finally {
    createLoading.value = false;
  }
}

async function handleEdit(row: PerfDemandItem) {
  detailVisible.value = false;
  await handleOpenDialog("update", Number(row.id), {
    ...row,
    // 接口存的是 [{dept_id, dept_name}] 快照，表单编辑需要回填部门 ID 列表
    applied_dept_ids: (row.applied_depts ?? [])
      .map((item) => Number(item.dept_id))
      .filter((id) => Number.isFinite(id) && id > 0),
    supporting_indexes: (row.supporting_indexes ?? []).map((ref) => {
      const id = Number(ref.index_id ?? ref.id);
      const cached = indexCache.value.get(id);
      return {
        index_id: id,
        index_uuid: ref.index_uuid ?? cached?.item?.uuid,
        index_name: ref.index_name ?? ref.name ?? cached?.item?.name,
        index_code: ref.index_code ?? cached?.item?.code ?? undefined,
      };
    }),
  });
  cacheIndexRefs(formData.value.supporting_indexes);
  if (!indexOptions.value.length) void searchIndexes("");
}

async function loadUserOptions() {
  if (userOptions.value.length) return;
  const res = await PerfUserAPI.listUser({ page_no: 1, page_size: 100 });
  userOptions.value = (res.data.data?.items ?? [])
    .filter((user) => user.id != null)
    .map((user) => ({
      label: user.name
        ? `${user.name}${user.username ? `（${user.username}）` : ""}`
        : (user.username ?? ""),
      value: Number(user.id),
    }));
}

async function loadOptions() {
  const [periodRes, deptRes] = await Promise.all([
    PerfPeriodAPI.listPeriod({ page_no: 1, page_size: 100 }),
    PerfDeptAPI.listDept({ page_no: 1, page_size: 100 }),
  ]);
  periods.value = periodRes.data.data?.items ?? [];
  deptOptions.value = (deptRes.data.data?.items ?? [])
    .filter((dept) => dept.id != null)
    .map((dept) => ({ label: dept.name ?? "", value: Number(dept.id) }));
}

onMounted(async () => {
  void loadFieldPermissions();
  await loadOptions();
  await Promise.all([loadProgress(), searchIndexes("")]);
});
</script>
