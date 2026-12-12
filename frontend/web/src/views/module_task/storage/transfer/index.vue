<template>
  <div class="fa-full-height">
    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="transferSearchItems"
      :rules="searchBarRules"
      :is-expand="false"
      :show-expand="true"
      :show-reset="true"
      :show-search="true"
      :default-expanded="false"
      @search="handleSearchBarSearch"
      @reset="onResetSearch"
    />

    <FaCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
      <FaTableHeader
        v-model:showSearchBar="showSearchBar"
        v-model:columns="columnChecks"
        :loading="loading"
        @refresh="refreshTasks"
      >
        <template #left>
          <div class="flex items-center gap-2.5">
            <span class="text-base font-semibold">{{
              t("module_task.workflow.transfer.listTitle")
            }}</span>
            <span
              class="inline-flex items-center gap-1.25 text-xs"
              :class="sseConnected ? 'text-(--el-color-success)' : 'text-(--el-color-info)'"
            >
              <i
                class="h-2 w-2 rounded-full"
                :class="sseConnected ? 'bg-(--el-color-success)' : 'bg-(--el-color-info)'"
              />{{
                sseConnected
                  ? t("module_task.workflow.transfer.liveConnected")
                  : t("module_task.workflow.transfer.connecting")
              }}
            </span>
            <ElButton
              v-hasPerm="['module_task:storage:transfer:create']"
              type="primary"
              @click="openCreate"
              >{{ t("module_task.workflow.transfer.createTitle") }}</ElButton
            >
          </div>
        </template>
      </FaTableHeader>

      <FaTable
        :data="tasks"
        :columns="columns"
        :pagination="{ current: page, size: pageSize, total }"
        @pagination:size-change="onPageSizeChange"
        @pagination:current-change="onPageChange"
      >
        <template #task_type="{ row }">
          <ElTag :type="row.task_type === 'chain' ? 'warning' : 'primary'" size="small">
            {{
              row.task_type === "chain"
                ? t("module_task.workflow.type.chainShort")
                : t("module_task.workflow.type.parallelShort")
            }}
          </ElTag>
        </template>
        <template #source="{ row }">
          <div class="min-w-0">
            <div>
              <ElTag v-if="row.source_type === 'local'" size="small" type="success">{{
                t("module_task.workflow.protocol.local")
              }}</ElTag>
              <ElTag v-else size="small" type="info">{{
                protoText(sourceById(row.source_id))
              }}</ElTag>
              <span class="ml-1 text-(--el-text-color-regular)">{{
                row.source_type === "local"
                  ? row.source_name || t("module_task.workflow.label.localFile")
                  : sourceName(row.source_id)
              }}</span>
            </div>
            <div
              v-if="row.source_path"
              class="mt-0.5 truncate text-xs text-(--el-text-color-secondary)"
            >
              {{ row.source_path }}
            </div>
          </div>
        </template>
        <template #target="{ row }">
          <span
            class="text-(--el-text-color-regular)"
            :title="targetFullText(row as TransferTaskItem)"
            >{{ targetShortText(row as TransferTaskItem) }}</span
          >
        </template>
        <template #status="{ row }">
          <ElTag :type="statusTypeMap[row.status as TransferStatus] || 'info'">{{
            statusText[row.status as TransferStatus] || row.status
          }}</ElTag>
        </template>
        <template #progress="{ row }">
          <div class="flex flex-col gap-0.5">
            <ElProgress
              :percentage="row.progress || 0"
              :status="row.status === 'failed' ? 'exception' : undefined"
            />
            <div
              v-if="row.status === 'running' || row.speed > 0"
              class="flex items-center gap-1.5 text-xs"
            >
              <span
                class="shrink-0 rounded-[3px] bg-(--el-color-success) px-1.25 py-0.5 text-caption leading-none text-white"
                >{{ formatSpeed(row.speed) }}</span
              >
              <span class="whitespace-nowrap text-(--el-text-color-secondary)"
                >{{ formatSize(row.transferred_size) }} / {{ formatSize(row.total_size) }}</span
              >
            </div>
          </div>
        </template>
        <template #info="{ row }">
          <div v-if="row.error_msg" class="flex min-w-0 items-center gap-1.5">
            <FaInfoTip placement="top-start" effect="light" :popper-style="{ width: '360px' }"
              ><template #content>
                <div
                  class="max-h-75 overflow-auto break-all whitespace-pre-line text-(--el-color-danger) leading-[1.6]"
                >
                  {{ row.error_msg }}
                </div>
              </template>
              <span
                class="inline-block max-w-full truncate align-bottom text-(--el-color-danger)"
                >{{ row.error_msg }}</span
              >
            </FaInfoTip>
            <ElButton
              v-if="row.status === 'failed'"
              size="small"
              type="primary"
              link
              @click="copyMessage(row.error_msg)"
              >{{ t("module_task.workflow.action.copy") }}</ElButton
            >
          </div>
          <span v-else class="ml-1 text-(--el-text-color-regular)">{{
            stepSummaryText(row as TransferTaskItem)
          }}</span>
        </template>
        <template #actions="{ row }">
          <span v-html="formatTransferOperationCell(row as TransferTaskItem)" />
        </template>
      </FaTable>
    </FaCard>

    <!-- 新建传输任务 -->
    <FaDialog
      v-model="createVisible"
      :title="t('module_task.workflow.transfer.createTitle')"
      width="640px"
      form-mode="create"
      :confirm-text="t('module_task.workflow.transfer.startTransfer')"
      :confirm-loading="submitting"
      @cancel="createVisible = false"
      @confirm="submit"
    >
      <FaForm
        ref="formRef"
        v-model="form"
        :items="createFormItems"
        :rules="formRules"
        label-width="86px"
        :span="24"
        scrollbar
        max-height="70vh"
      >
        <!-- 传输流程：具名插槽接管（需 @change 触发流程填充） -->
        <template #flow_id>
          <ElSelect
            v-model="selectedFlowId"
            :placeholder="t('module_task.workflow.form.flowPlaceholder')"
            clearable
            filterable
            style="width: 100%"
            @change="applyFlow"
          >
            <ElOption
              v-for="f in enabledFlows"
              :key="f.id"
              :value="f.id!"
              :label="flowOptionLabel(f)"
            />
          </ElSelect>
        </template>

        <!-- 本地文件：componentMap 无 upload 类型，具名插槽接管 -->
        <template #local_file>
          <ElUpload
            drag
            :auto-upload="false"
            :limit="1"
            :on-change="onFileChange"
            :on-exceed="onExceed"
            :on-remove="onFileRemove"
            style="width: 100%"
          >
            <div class="el-upload__text">
              {{ t("module_task.workflow.form.uploadDrag") }}
              <em>{{ t("module_task.workflow.form.uploadClick") }}</em>
            </div>
          </ElUpload>
        </template>

        <!-- 目标列表：动态增删行，具名插槽接管 -->
        <template #targets>
          <div style="width: 100%">
            <div
              v-for="(target, idx) in form.targets"
              :key="idx"
              class="mb-2 flex items-center gap-2"
            >
              <ElTag
                v-if="form.task_type === 'chain'"
                size="small"
                :type="idx === 0 ? 'primary' : 'warning'"
                class="shrink-0"
              >
                #{{ idx + 1 }}
              </ElTag>
              <ElSelect
                v-model="target.target_id"
                :placeholder="t('module_task.workflow.form.targetSource')"
                filterable
                style="width: 250px"
              >
                <ElOption
                  v-for="s in enabledSources"
                  :key="s.id"
                  :label="`${s.name}（${s.protocol}${s.host ? ' · ' + s.host : ''}）`"
                  :value="s.id!"
                />
              </ElSelect>
              <ElInput
                v-model="target.target_path"
                :placeholder="
                  selectedFlowId && !target.target_path
                    ? t('module_task.workflow.form.targetPathNoDefault')
                    : t('module_task.workflow.form.targetPathPlaceholder')
                "
                style="flex: 1"
              />
              <ElButton link type="danger" @click="removeTarget(idx)">{{
                t("common.delete")
              }}</ElButton>
            </div>
            <div class="flex items-center gap-3">
              <ElButton type="primary" plain size="small" @click="addTarget">{{
                t("module_task.workflow.form.addTarget")
              }}</ElButton>
              <span
                v-if="form.task_type === 'chain' && form.targets.length > 1"
                class="text-(--el-text-color-secondary)"
              >
                {{ t("module_task.workflow.form.chainPreview", { preview: flowPreview }) }}
              </span>
            </div>
          </div>
        </template>
      </FaForm>
    </FaDialog>

    <!-- 传输任务详情 -->
    <FaDialog
      v-model="detailVisible"
      :title="t('module_task.workflow.transfer.detailTitle')"
      width="920px"
      form-mode="detail"
      @close="detailVisible = false"
    >
      <template v-if="detailRow">
        <FaDescriptions
          :column="2"
          :span="1"
          size="small"
          label-width="200px"
          :data="detailRowData"
          :items="transferDetailItems"
          max-height="70vh"
        >
          <template #name="{ row }">
            <FaInfoTip :content="String(row?.name ?? '')" placement="top" :show-after="100">
              <div class="max-w-45 truncate">{{ row?.name }}</div>
            </FaInfoTip>
          </template>
          <template #source="{ row }">
            <FaInfoTip
              :content="row ? sourceShortText(row as unknown as TransferTaskItem) : ''"
              placement="top"
              :show-after="100"
            >
              <div class="max-w-55 truncate">
                {{ row ? sourceShortText(row as unknown as TransferTaskItem) : "" }}
              </div>
            </FaInfoTip>
          </template>
          <template #total_size="{ row }">{{ formatSize(row?.total_size as number) }}</template>
          <template #speed="{ row }">{{ formatSpeed(row?.speed as number) }}</template>
          <template #started_at="{ row }">{{ formatTime(row?.started_at as string) }}</template>
          <template #finished_at="{ row }">{{ formatTime(row?.finished_at as string) }}</template>
        </FaDescriptions>
        <div
          v-if="detailRow.error_msg"
          class="mt-2.5 break-all rounded bg-(--el-color-danger-light-9) px-3 py-2 text-xs text-(--el-color-danger)"
        >
          {{ detailRow.error_msg }}
        </div>
        <div
          class="mb-2.5 mt-3.5 border-t border-(--el-border-color-lighter) pt-3 text-data font-semibold text-(--el-text-color-primary)"
        >
          {{ t("module_task.workflow.transfer.steps") }}
        </div>
        <div v-if="detailSteps.length" class="flex flex-col gap-2">
          <template v-for="(step, idx) in detailSteps" :key="step.id ?? idx">
            <div
              class="rounded-md border border-(--el-border-color-lighter) bg-(--el-fill-color-lighter) px-3 py-2.5"
            >
              <div class="flex items-center gap-2">
                <ElTag :type="idx === 0 ? 'primary' : 'warning'" size="small">#{{ idx + 1 }}</ElTag>
                <ElTag :type="statusTypeMap[step.status] || 'info'" size="small">{{
                  statusText[step.status] || step.status
                }}</ElTag>
                <span class="ml-auto text-xs text-(--el-text-color-secondary)"
                  >{{ step.progress }}% · {{ formatSpeed(step.speed) }}</span
                >
              </div>
              <div class="mt-1.5 break-all text-xs text-(--el-text-color-regular)">
                <span
                  class="mr-1.5 inline-block rounded-[3px] bg-(--el-color-info) px-1.25 py-0.5 text-caption leading-none text-white"
                  >{{ t("module_task.workflow.label.sourceShort") }}</span
                >{{ sourceName(step.source_id) }} · {{ step.source_path || "—" }}
              </div>
              <div class="mt-1 text-center text-body font-bold text-(--el-text-color-placeholder)">
                ↓
              </div>
              <div class="mt-1.5 break-all text-xs text-(--el-text-color-regular)">
                <span
                  class="mr-1.5 inline-block rounded-[3px] bg-(--el-color-primary) px-1.25 py-0.5 text-caption leading-none text-white"
                  >{{ t("module_task.workflow.label.target") }}</span
                >{{ sourceName(step.target_id) }} · {{ step.target_path }}
              </div>
              <div v-if="step.error_msg" class="mt-1.5 break-all text-xs text-(--el-color-danger)">
                {{ step.error_msg }}
              </div>
            </div>
            <div
              v-if="idx < detailSteps.length - 1"
              class="text-center text-h3 font-bold text-(--el-text-color-placeholder)"
            >
              →
            </div>
          </template>
        </div>
        <ElEmpty
          v-else
          :description="t('module_task.workflow.transfer.noSteps')"
          :image-size="60"
        />
      </template>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import TransferAPI, {
  TransferStream,
  type TransferPushMessage,
  type TransferSourceType,
  type TransferStatus,
  type TransferTaskItem,
  type TransferTaskType,
} from "@/api/module_storage/transfer";
import NodeAPI, { type SourceTable } from "@/api/module_storage/node";
import FlowAPI, { type FlowTable } from "@/api/module_storage/workflow";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import FaDescriptions, {
  type DescriptionsItem,
} from "@/components/display/fa-descriptions/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import type { ColumnOption } from "@/types/component";
import type { FormItemRule, FormRules } from "element-plus";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";

const { t } = useI18n();

// 与菜单 route_name 一致：KeepAlive 的 include/exclude 按组件 name 匹配
defineOptions({ name: "WorkflowTransfer", inheritAttrs: false });

// ── 存储源 ────────────────────────────────────────────────────────────
const sources = ref<SourceTable[]>([]);
const sourceMap = computed<Record<number, SourceTable>>(() => {
  const map: Record<number, SourceTable> = {};
  sources.value.forEach((s) => {
    if (s.id) map[s.id] = s;
  });
  return map;
});
/** 可用的存储源（status 0=启用 1=停用） */
const enabledSources = computed(() => sources.value.filter((s) => s.status !== 1));
const sourceById = (id?: number | null) => (id ? sourceMap.value[id] : undefined);
const sourceName = (id?: number | null) => (id ? sourceMap.value[id]?.name || `#${id}` : "—");
const protoText = (s?: SourceTable) => s?.protocol || "?";

async function loadSources() {
  const { data } = await NodeAPI.listNode({});
  sources.value = data.data;
}

// ── 传输流程 ──────────────────────────────────────────────────────────
const flows = ref<FlowTable[]>([]);
const selectedFlowId = ref<number | null>(null);
/** 启用的流程（status 0=启用 1=停用） */
const enabledFlows = computed(() => flows.value.filter((f) => f.status !== 1));

function flowOptionLabel(f: FlowTable): string {
  const sources = (f.sources || []).map((s) => sourceName(s.source_id)).join("、");
  const targets = (f.targets || []).map((t) => sourceName(t.target_id)).join("、");
  return `${f.name}（${sources || "—"} → ${targets || "—"}）`;
}

/** 选中流程后自动填充目标列表（手动任务表单为单源模型：仅流程为单源时自动填充源） */
function applyFlow(id?: number | null) {
  selectedFlowId.value = id ?? null;
  const flow = flows.value.find((f) => f.id === id);
  if (!flow) return;
  form.value.task_type = flow.task_type || "parallel";
  form.value.source_type = "remote";
  const sources = flow.sources || [];
  form.value.source_id = sources.length === 1 && sources[0] ? sources[0].source_id : null;
  form.value.source_path = "";
  form.value.targets = (flow.targets || []).map((t) => ({
    target_id: t.target_id,
    target_path: t.target_path,
  }));
  if (flow.name) form.value.name = flow.name;
  formRef.value?.validateField("targets").catch(() => {});
}

async function loadFlows() {
  const { data } = await FlowAPI.listFlow({});
  flows.value = data.data;
}

// ── 任务列表 ──────────────────────────────────────────────────────────
const tasks = ref<TransferTaskItem[]>([]);
const loading = ref(false);
const page = ref(1);
const pageSize = ref(20);
const total = ref(0);

type TransferSearchForm = {
  name?: string;
  status?: TransferStatus;
};
const searchForm = ref<TransferSearchForm>({ name: undefined, status: undefined });
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const statusOptions = computed<{ label: string; value: string }[]>(() =>
  Object.entries(statusText).map(([value, label]) => ({ label, value }))
);

const transferSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_task.workflow.label.taskName"),
    key: "name",
    type: "input",
    placeholder: t("module_task.workflow.form.taskNamePlaceholder"),
    clearable: true,
    span: 6,
  },
  {
    label: t("module_task.workflow.label.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_task.workflow.search.all"),
      options: statusOptions.value,
      clearable: true,
    },
    span: 6,
  },
]);

// ── 表格列配置（FaTable：复杂列走具名插槽，名称/来源列透传 show-overflow-tooltip） ──
const columnChecks = ref<ColumnOption[]>([
  { prop: "id", label: "ID", width: 70 },
  {
    prop: "name",
    label: t("module_task.workflow.label.taskName"),
    minWidth: 150,
    showOverflowTooltip: true,
  },
  { prop: "task_type", label: t("module_task.workflow.label.type"), width: 90, useSlot: true },
  {
    prop: "source",
    label: t("module_task.workflow.label.source"),
    minWidth: 180,
    showOverflowTooltip: true,
    useSlot: true,
  },
  { prop: "target", label: t("module_task.workflow.label.target"), minWidth: 190, useSlot: true },
  { prop: "status", label: t("module_task.workflow.label.status"), width: 92, useSlot: true },
  {
    prop: "progress",
    label: t("module_task.workflow.label.progress"),
    minWidth: 240,
    useSlot: true,
  },
  { prop: "info", label: t("module_task.workflow.label.info"), minWidth: 180, useSlot: true },
  {
    prop: "actions",
    label: t("module_task.workflow.label.actions"),
    width: 150,
    fixed: "right",
    formatter: formatTransferOperationCell,
  },
]);
/** 渲染列：仅保留列设置中可见的列 */
const columns = computed(() => columnChecks.value.filter((c) => c.visible !== false));

async function loadTasks() {
  loading.value = true;
  try {
    const { data } = await TransferAPI.pageTask({
      page_no: page.value,
      page_size: pageSize.value,
      name: searchForm.value.name || undefined,
      status: searchForm.value.status,
    });
    tasks.value = data.data.items || [];
    total.value = data.data.total || 0;
    syncStream(); // 列表刷新后重新评估：有进行中任务才保持连接
  } finally {
    loading.value = false;
  }
}

function onPageChange(p: number) {
  page.value = p;
  loadTasks();
}
function onPageSizeChange(size: number) {
  pageSize.value = size;
  page.value = 1;
  loadTasks();
}
function refreshTasks() {
  page.value = 1;
  loadTasks();
}
function handleSearchBarSearch() {
  page.value = 1;
  loadTasks();
}
function onResetSearch() {
  searchForm.value = { name: undefined, status: undefined };
  page.value = 1;
  loadTasks();
}

// ── 状态 / 格式化 ─────────────────────────────────────────────────────
const statusText: Record<TransferStatus, string> = {
  pending: t("module_task.workflow.status.pending"),
  running: t("module_task.workflow.status.running"),
  success: t("module_task.workflow.status.success"),
  failed: t("module_task.workflow.status.failed"),
  canceled: t("module_task.workflow.status.canceled"),
};
const statusTypeMap: Record<TransferStatus, "info" | "warning" | "success" | "danger"> = {
  pending: "info",
  running: "warning",
  success: "success",
  failed: "danger",
  canceled: "info",
};

function formatSize(bytes?: number | null): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  let i = 0;
  let n = bytes;
  while (n >= 1024 && i < units.length - 1) {
    n /= 1024;
    i += 1;
  }
  return `${n.toFixed(i ? 1 : 0)} ${units[i]}`;
}
function formatSpeed(bytesPerSec: number): string {
  if (!bytesPerSec || bytesPerSec <= 0) return "0 B/s";
  return `${formatSize(bytesPerSec)}/s`;
}
function formatTime(t?: string | null): string {
  if (!t) return "—";
  const d = new Date(t);
  if (Number.isNaN(d.getTime())) return "—";
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

// ── 任务展示辅助 ──────────────────────────────────────────────────────
function sourceShortText(row: TransferTaskItem): string {
  const who =
    row.source_type === "local"
      ? t("module_task.workflow.label.localFile")
      : sourceName(row.source_id);
  const path = row.source_path || row.source_name || "—";
  return `${who} · ${path}`;
}
function targetShortText(row: TransferTaskItem): string {
  const steps = row.steps || [];
  const first = steps[0];
  if (!first) return "—";
  const text = `${sourceName(first.target_id)}/${first.target_path}`;
  return steps.length > 1
    ? t("module_task.workflow.msg.andMoreTargets", { text, count: steps.length })
    : text;
}
function targetFullText(row: TransferTaskItem): string {
  const steps = row.steps || [];
  if (!steps.length) return "—";
  return steps.map((s) => `${sourceName(s.target_id)}:${s.target_path}`).join("  →  ");
}
function stepSummaryText(row: TransferTaskItem): string {
  const steps = row.steps || [];
  const first = steps[0];
  if (!first) return "";
  if (steps.length > 1) {
    const done = steps.filter((s) => s.status === "success").length;
    return t("module_task.workflow.msg.stepsDone", { done, total: steps.length });
  }
  return first.status === "success" ? t("module_task.workflow.msg.transferDone") : "";
}
async function copyMessage(message: string) {
  try {
    await navigator.clipboard.writeText(message);
  } catch {
    const ta = document.createElement("textarea");
    ta.value = message;
    document.body.appendChild(ta);
    ta.select();
    document.execCommand("copy");
    document.body.removeChild(ta);
  }
  ElMessage.success(t("module_task.workflow.msg.errorCopied"));
}

// ── 新建任务对话框 ────────────────────────────────────────────────────
const createVisible = ref(false);
const submitting = ref(false);
const formRef = ref();

interface TargetRow {
  target_id: number | null;
  target_path: string;
}
const form = ref({
  name: "",
  task_type: "parallel" as TransferTaskType,
  source_type: "remote" as TransferSourceType,
  source_id: null as number | null,
  source_path: "",
  local_file: null as File | null,
  targets: [] as TargetRow[],
});

/** 创建表单 items：源相关字段随 source_type 显隐；flow/targets/local_file 走具名插槽 */
const createFormItems = computed<FormItem[]>(() => [
  {
    key: "name",
    label: t("module_task.workflow.label.taskName"),
    type: "input",
    props: { placeholder: t("module_task.workflow.form.taskNameExample") },
  },
  { key: "flow_id", label: t("module_task.workflow.label.transferFlow") /* #flow_id 插槽接管 */ },
  {
    key: "task_type",
    label: t("module_task.workflow.label.transferMode"),
    type: "radiogroup",
    props: {
      options: [
        { label: t("module_task.workflow.form.typeParallel"), value: "parallel" },
        { label: t("module_task.workflow.form.typeChain"), value: "chain" },
      ],
    },
  },
  {
    key: "source_type",
    label: t("module_task.workflow.label.sourceType"),
    type: "radiogroup",
    props: {
      options: [
        { label: t("module_task.workflow.form.sourceRemote"), value: "remote" },
        { label: t("module_task.workflow.label.localFile"), value: "local" },
      ],
    },
  },
  {
    key: "source_id",
    label: t("module_task.workflow.label.sourceStorage"),
    type: "select",
    hidden: form.value.source_type !== "remote",
    props: {
      placeholder: t("module_task.workflow.form.sourceStoragePlaceholder"),
      filterable: true,
      style: "width: 100%",
      options: enabledSources.value.map((s) => ({
        label: `${s.name}（${s.protocol}${s.host ? " · " + s.host : ""}）`,
        value: s.id!,
      })),
    },
  },
  {
    key: "source_path",
    label: t("module_task.workflow.label.sourcePath"),
    type: "input",
    hidden: form.value.source_type !== "remote",
    props: { placeholder: t("module_task.workflow.form.sourcePathPlaceholder") },
  },
  {
    key: "local_file",
    label: t("module_task.workflow.label.localFile"),
    hidden: form.value.source_type === "remote" /* #local_file 插槽接管 */,
  },
  { key: "targets", label: t("module_task.workflow.label.target") /* #targets 插槽接管 */ },
]);

function timeStamp(): string {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}${p(d.getHours())}${p(d.getMinutes())}${p(d.getSeconds())}`;
}

function openCreate() {
  form.value.name = `传输_${timeStamp()}`;
  form.value.task_type = "parallel";
  form.value.source_type = "remote";
  form.value.source_id = null;
  form.value.source_path = "";
  form.value.local_file = null;
  form.value.targets = [{ target_id: null, target_path: "" }];
  selectedFlowId.value = null;
  createVisible.value = true;
}

function addTarget() {
  form.value.targets.push({ target_id: null, target_path: "" });
}
function removeTarget(idx: number) {
  form.value.targets.splice(idx, 1);
  formRef.value?.validateField("targets").catch(() => {});
}
function onFileChange(file: { raw?: File }) {
  if (!file.raw) return;
  form.value.local_file = file.raw;
  formRef.value?.validateField("local_file").catch(() => {});
}
function onFileRemove() {
  form.value.local_file = null;
}
function onExceed() {
  ElMessage.warning(t("module_task.workflow.msg.onlyOneFile"));
}

const validateTargets: NonNullable<FormItemRule["validator"]> = (_rule, _value, callback) => {
  if (!form.value.targets.length) {
    callback(new Error(t("module_task.workflow.form.targetsRequired")));
    return;
  }
  for (const target of form.value.targets) {
    if (!target.target_id) {
      callback(new Error(t("module_task.workflow.form.targetSourceRequired")));
      return;
    }
    if (!target.target_path.trim()) {
      callback(new Error(t("module_task.workflow.form.targetPathRequired")));
      return;
    }
  }
  callback();
};

const formRules = computed<FormRules>(() => {
  const rules: FormRules = {
    name: [
      { required: true, message: t("module_task.workflow.form.taskNameRequired"), trigger: "blur" },
    ],
    targets: [
      {
        required: true,
        message: t("module_task.workflow.form.targetsRequired"),
        trigger: "change",
      },
      { validator: validateTargets, trigger: "change" },
    ],
  };
  if (form.value.source_type === "remote") {
    rules.source_id = [
      {
        required: true,
        message: t("module_task.workflow.form.sourceStorageRequired"),
        trigger: "change",
      },
    ];
    rules.source_path = [
      {
        required: true,
        message: t("module_task.workflow.form.sourcePathRequired"),
        trigger: "blur",
      },
    ];
  } else {
    rules.local_file = [
      {
        required: true,
        message: t("module_task.workflow.form.localFileRequired"),
        trigger: "change",
      },
    ];
  }
  return rules;
});

/** 链式预览：源 → 目标1 → 目标2 … */
const flowPreview = computed(() => {
  const parts: string[] = [];
  parts.push(
    form.value.source_type === "remote"
      ? sourceName(form.value.source_id)
      : t("module_task.workflow.label.localFile")
  );
  form.value.targets.forEach((target) =>
    parts.push(
      target.target_id ? sourceName(target.target_id) : t("module_task.workflow.label.target")
    )
  );
  return parts.join(" → ");
});

async function submit() {
  try {
    // 提交前先整体校验：目标存储源与目标路径必填（选择流程带入的空目标路径也会被拦截提示）
    await formRef.value?.validate();
  } catch {
    return; // 校验未通过，错误提示由表单字段展示
  }
  submitting.value = true;
  try {
    const targets = form.value.targets.map((t) => ({
      target_id: t.target_id!,
      target_path: t.target_path.trim(),
    }));
    if (form.value.source_type === "remote") {
      await TransferAPI.createTask({
        name: form.value.name.trim(),
        task_type: form.value.task_type,
        source_type: "remote",
        source_id: form.value.source_id!,
        source_path: form.value.source_path.trim(),
        targets,
      });
    } else {
      const fd = new FormData();
      fd.append("file", form.value.local_file!);
      fd.append("name", form.value.name.trim());
      fd.append("task_type", form.value.task_type);
      fd.append("targets", JSON.stringify(targets));
      await TransferAPI.createLocalTask(fd);
    }
    createVisible.value = false;
    page.value = 1;
    await loadTasks();
  } finally {
    submitting.value = false;
  }
}

// ── 取消 / 删除 ───────────────────────────────────────────────────────
/** 操作列（与 demo 案例统一：renderTableOperationCell + 权限码） */
function buildTransferRowActions(row: TransferTaskItem): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_task.workflow.action.detail"),
      artType: "view",
      perm: "module_task:storage:transfer:query",
      run: () => void openDetail(row),
    },
  ];
  if (row.status === "pending" || row.status === "running") {
    all.push({
      key: "cancel",
      label: t("common.cancel"),
      artType: "more",
      icon: "ri:stop-circle-line",
      iconColor: "var(--el-color-warning)",
      perm: "module_task:storage:transfer:update",
      run: () => void cancelTask(row),
    });
  }
  all.push({
    key: "delete",
    label: t("common.delete"),
    artType: "delete",
    perm: "module_task:storage:transfer:delete",
    run: () => void removeTask(row),
  });
  return all;
}
function formatTransferOperationCell(row: TransferTaskItem) {
  return renderTableOperationCell(buildTransferRowActions(row), {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
  });
}
async function cancelTask(row: TransferTaskItem) {
  if (!row.id) return;
  try {
    await confirmDelete(t("module_task.workflow.msg.cancelTaskConfirm", { name: row.name }));
  } catch {
    return;
  }
  await TransferAPI.cancelTask(row.id);
  await loadTasks();
}
async function removeTask(row: TransferTaskItem) {
  if (!row.id) return;
  try {
    await confirmDelete(t("module_task.workflow.msg.deleteTaskConfirm", { name: row.name }));
  } catch {
    return;
  }
  await TransferAPI.deleteTask([row.id]);
  await loadTasks();
}

// ── 任务详情 ──────────────────────────────────────────────────────────
const detailVisible = ref(false);
const detailRow = ref<TransferTaskItem | null>(null);
const detailSteps = computed(() => detailRow.value?.steps || []);
/** FaDescriptions 数据源：TransferTaskItem 无索引签名，转为 Record 供组件读取 */
const detailRowData = computed<Record<string, unknown> | null>(() =>
  detailRow.value ? (detailRow.value as unknown as Record<string, unknown>) : null
);
/** 详情字段：类型/状态用 tag 渲染，其余格式化字段走具名插槽 */
const transferDetailItems: DescriptionsItem[] = [
  { label: t("module_task.workflow.label.taskName"), prop: "name", slot: "name" },
  {
    label: t("module_task.workflow.label.type"),
    prop: "task_type",
    tag: {
      map: {
        chain: { type: "warning", text: t("module_task.workflow.type.chainShort") },
        parallel: { type: "primary", text: t("module_task.workflow.type.parallelShort") },
      },
    },
  },
  { label: t("module_task.workflow.label.source"), prop: "source", slot: "source" },
  {
    label: t("module_task.workflow.label.status"),
    prop: "status",
    tag: {
      map: {
        pending: { type: "info", text: t("module_task.workflow.status.pending") },
        running: { type: "warning", text: t("module_task.workflow.status.running") },
        success: { type: "success", text: t("module_task.workflow.status.success") },
        failed: { type: "danger", text: t("module_task.workflow.status.failed") },
        canceled: { type: "info", text: t("module_task.workflow.status.canceled") },
      },
    },
  },
  { label: t("module_task.workflow.label.totalSize"), prop: "total_size", slot: "total_size" },
  { label: t("module_task.workflow.label.speed"), prop: "speed", slot: "speed" },
  { label: t("common.startTimeText"), prop: "started_at", slot: "started_at" },
  { label: t("common.endTimeText"), prop: "finished_at", slot: "finished_at" },
];
async function openDetail(row: TransferTaskItem) {
  detailRow.value = row;
  detailVisible.value = true;
  if (!row.id) return;
  const { data } = await TransferAPI.detailTask(row.id);
  detailRow.value = data.data;
}

// ── SSE 实时进度（按需连接：仅存在进行中任务时保持连接，全部终态即断开） ──
const sseConnected = ref(false);
let transferStream: TransferStream | null = null;

const hasActiveTask = computed(() =>
  tasks.value.some((t) => t.status === "pending" || t.status === "running")
);

/** 连接生命周期跟随任务列表：有 pending/running 任务才连；全部终态即断开（终态前服务端已推过一次收尾帧） */
function syncStream() {
  if (!transferStream) return;
  if (hasActiveTask.value) transferStream.connect();
  else transferStream.disconnect();
}

function onMessage(msg: TransferPushMessage) {
  if (msg.type !== "task_update") return;
  const item = msg.data;
  const idx = tasks.value.findIndex((t) => t.id === item.id);
  if (idx >= 0) {
    tasks.value[idx] = item;
  } else {
    loadTasks();
  }
  // 详情对话框随 WS 实时刷新（无需关闭重开）
  if (detailVisible.value && detailRow.value?.id === item.id) {
    detailRow.value = item;
  }
  syncStream(); // 收到终态帧且无其他进行中任务时自动断开
}
function onStatus(connected: boolean) {
  sseConnected.value = connected;
}

onMounted(() => {
  loadSources();
  loadFlows();
  loadTasks(); // 末尾 syncStream 决定是否连接
  transferStream = new TransferStream({ onMessage, onStatus });
});
onUnmounted(() => {
  transferStream?.disconnect();
  transferStream = null;
});
</script>
