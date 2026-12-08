<!-- 审计中心：业务级审计（操作人/模块/类型/结果 + 变更前后行级快照） -->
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
            :perm-export="['module_perf:audit:export']"
            :export-loading="exporting"
            @export="handleExport"
          />
          <span class="ml-2 text-sm text-(--el-text-color-secondary)">
            {{ t("module_perf.audit.desc") }}
          </span>
        </template>
      </FaTableHeader>

      <!-- 请求失败：保留重试入口，不把失败伪装成空数据 -->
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
        :columns="columns"
        :pagination="pagination"
        :empty-text="t('module_perf.audit.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfAudit",
  inheritAttrs: false,
});

import PerfAuditAPI, {
  type AuditOperationModule,
  type AuditOperationType,
  type AuditResult,
  type PerfAuditItem,
  type PerfAuditQuery,
} from "@/api/module_perf/audit";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaJsonPretty from "@/components/display/fa-json-pretty/index.vue";
import download from "@/utils/download";
import { ElMessage, ElTag } from "element-plus";

const { t } = useI18n();

const MODULE_LABEL_KEYS: Record<string, string> = {
  contract: "module_perf.audit.module.contract",
  review: "module_perf.audit.module.review",
  summary: "module_perf.audit.module.summary",
  index: "module_perf.audit.module.index",
  demand: "module_perf.audit.module.demand",
  org: "module_perf.audit.module.org",
  permission: "module_perf.audit.module.permission",
  auth: "module_perf.audit.module.auth",
  system: "module_perf.audit.module.system",
};

const TYPE_LABEL_KEYS: Record<string, string> = {
  create: "module_perf.audit.type.create",
  update: "module_perf.audit.type.update",
  delete: "module_perf.audit.type.delete",
  submit: "module_perf.audit.type.submit",
  approve: "module_perf.audit.type.approve",
  reject: "module_perf.audit.type.reject",
  sign: "module_perf.audit.type.sign",
  switch_identity: "module_perf.audit.type.switch_identity",
  export: "module_perf.audit.type.export",
};

const RESULT_META: Record<AuditResult, { type: "success" | "danger"; labelKey: string }> = {
  success: { type: "success", labelKey: "module_perf.audit.result.success" },
  failed: { type: "danger", labelKey: "module_perf.audit.result.failed" },
};

/** 枚举值 → 本地化文案；未登记的值原样展示（旧数据兜底） */
function labelOf(map: Record<string, string>, key: string): string {
  const labelKey = map[key];
  return labelKey ? t(labelKey) : key;
}

const moduleOptions = computed(() =>
  Object.entries(MODULE_LABEL_KEYS).map(([value, labelKey]) => ({ label: t(labelKey), value }))
);
const typeOptions = computed(() =>
  Object.entries(TYPE_LABEL_KEYS).map(([value, labelKey]) => ({ label: t(labelKey), value }))
);
const resultOptions = computed(() =>
  Object.entries(RESULT_META).map(([value, meta]) => ({ label: t(meta.labelKey), value }))
);

/** 筛选表单：`operated_time` 是日期区间（value-format=YYYY-MM-DD），提交前转成带时区的 ISO 字符串 */
type AuditSearchForm = {
  operation_module?: AuditOperationModule;
  operation_type?: AuditOperationType;
  operator_name?: string;
  result?: AuditResult;
  operated_time?: string[];
};

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<AuditSearchForm>({});
const exporting = ref(false);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.audit.moduleLabel"),
    key: "operation_module",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.audit.moduleAll"),
      clearable: true,
      options: moduleOptions.value,
    },
  },
  {
    label: t("module_perf.audit.typeLabel"),
    key: "operation_type",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.audit.typeAll"),
      clearable: true,
      options: typeOptions.value,
    },
  },
  {
    label: t("module_perf.audit.resultLabel"),
    key: "result",
    type: "select",
    span: 6,
    props: {
      placeholder: t("module_perf.audit.resultAll"),
      clearable: true,
      options: resultOptions.value,
    },
  },
  {
    label: t("module_perf.audit.operator"),
    key: "operator_name",
    type: "input",
    span: 6,
    placeholder: t("module_perf.audit.operatorPlaceholder"),
    props: { clearable: true },
  },
  {
    label: t("module_perf.audit.operatedAt"),
    key: "operated_time",
    type: "daterange",
    span: 12,
    placeholder: t("module_perf.audit.timeRange"),
    props: { type: "daterange", unlinkPanels: true },
  },
]);

/** 日期区间 → 带时区的 ISO 起止（后端按 timestamptz 比较，必须带时区，否则会差 8 小时） */
function buildTimeRange(range?: string[]): Pick<PerfAuditQuery, "start_time" | "end_time"> {
  if (!range?.length || range.length < 2) return {};
  const start = new Date(`${range[0]}T00:00:00`);
  const end = new Date(`${range[1]}T23:59:59.999`);
  return { start_time: start.toISOString(), end_time: end.toISOString() };
}

function buildQuery(): PerfAuditQuery {
  const { operated_time, ...rest } = searchForm.value;
  return { ...rest, ...buildTimeRange(operated_time) } as PerfAuditQuery;
}

/** 变更字段：before/after 的键并集里取值不同的字段（差异对比的落点） */
function changedFields(row: PerfAuditItem): string[] {
  const before = row.before_data ?? {};
  const after = row.after_data ?? {};
  const keys = new Set([...Object.keys(before), ...Object.keys(after)]);
  return [...keys].filter(
    (key) =>
      JSON.stringify((before as Record<string, unknown>)[key]) !==
      JSON.stringify((after as Record<string, unknown>)[key])
  );
}

/** 展开行：变更字段标签 + 变更前/变更后 双栏 JSON + 失败原因 */
function renderAuditDiff(row: PerfAuditItem) {
  const changed = changedFields(row);
  return h("div", { class: "flex flex-col gap-3 p-3" }, [
    h("div", { class: "flex flex-wrap items-center gap-1" }, [
      h(
        "span",
        { class: "mr-1 text-xs text-(--el-text-color-secondary)" },
        `${t("module_perf.audit.changedFields")}：`
      ),
      changed.length
        ? h(
            "span",
            { class: "inline-flex flex-wrap gap-1" },
            changed.map((field) =>
              h(ElTag, { size: "small", type: "warning", effect: "plain" }, () => field)
            )
          )
        : h(
            "span",
            { class: "text-xs text-(--el-text-color-secondary)" },
            t("module_perf.audit.noChangedFields")
          ),
    ]),
    h("div", { class: "flex flex-wrap gap-4" }, [
      h("div", { class: "min-w-80 flex-1" }, [
        h(
          "div",
          { class: "mb-1 text-xs text-(--el-text-color-secondary)" },
          t("module_perf.audit.before")
        ),
        h(FaJsonPretty, { value: row.before_data ?? undefined, height: "220px" }),
      ]),
      h("div", { class: "min-w-80 flex-1" }, [
        h(
          "div",
          { class: "mb-1 text-xs text-(--el-text-color-secondary)" },
          t("module_perf.audit.after")
        ),
        h(FaJsonPretty, { value: row.after_data ?? undefined, height: "220px" }),
      ]),
    ]),
    row.error_message
      ? h(
          "div",
          {
            class:
              "w-full rounded-md bg-(--el-color-danger-light-9) p-2 text-xs text-(--el-color-danger)",
          },
          `${t("module_perf.audit.errorMessage")}：${row.error_message}`
        )
      : null,
  ]);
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
} = useTable({
  core: {
    apiFn: (params: PerfAuditQuery) => PerfAuditAPI.listAudit({ ...params, ...buildQuery() }),
    // 平台默认 order_by=[{"id":"asc"}]，审计中心需要「最新在前」，显式按操作时间倒序
    apiParams: { page_no: 1, page_size: 20, order_by: '[{"operated_time":"desc"}]' },
    columnsFactory: () => [
      { type: "expand", width: 48, formatter: (row: PerfAuditItem) => renderAuditDiff(row) },
      {
        prop: "operated_time",
        label: t("module_perf.audit.operatedAt"),
        width: 170,
        showOverflowTooltip: true,
        formatter: (row: PerfAuditItem) => row.operated_time ?? "—",
      },
      {
        prop: "operator_name",
        label: t("module_perf.audit.operator"),
        width: 120,
        formatter: (row: PerfAuditItem) =>
          row.simulated_name
            ? `${row.operator_name || "—"}（${t("module_perf.audit.simulated")}: ${row.simulated_name}）`
            : row.operator_name || "—",
      },
      {
        prop: "operation_module",
        label: t("module_perf.audit.moduleLabel"),
        width: 110,
        formatter: (row: PerfAuditItem) =>
          row.operation_module ? labelOf(MODULE_LABEL_KEYS, row.operation_module) : "—",
      },
      {
        prop: "operation_type",
        label: t("module_perf.audit.typeLabel"),
        width: 110,
        formatter: (row: PerfAuditItem) =>
          row.operation_type
            ? h(
                ElTag,
                {
                  size: "small",
                  type: row.operation_type === "delete" ? "danger" : "info",
                  effect: "plain",
                },
                () => labelOf(TYPE_LABEL_KEYS, row.operation_type as AuditOperationType)
              )
            : "—",
      },
      {
        prop: "target_name",
        label: t("module_perf.audit.target"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfAuditItem) =>
          row.target_name || (row.target_type ? `${row.target_type}: ${row.target_id ?? ""}` : "—"),
      },
      {
        prop: "change_summary",
        label: t("module_perf.audit.summary"),
        minWidth: 240,
        showOverflowTooltip: true,
        formatter: (row: PerfAuditItem) => row.change_summary || "—",
      },
      {
        prop: "result",
        label: t("module_perf.audit.resultLabel"),
        width: 96,
        formatter: (row: PerfAuditItem) => {
          const meta = row.result ? RESULT_META[row.result] : undefined;
          return meta ? h(ElTag, { size: "small", type: meta.type }, () => t(meta.labelKey)) : "—";
        },
      },
    ],
  },
});

async function handleSearch(params: AuditSearchForm) {
  await searchBarRef.value?.validate?.();
  searchForm.value = { ...params };
  replaceSearchParams({ ...buildQuery() });
  await getData();
}

async function handleReset() {
  searchForm.value = {};
  await resetSearchParams();
}

async function handleExport() {
  exporting.value = true;
  try {
    const res = await PerfAuditAPI.exportAudit(buildQuery());
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
    download.saveAs(new Blob([res.data]), `业务审计日志_${stamp}.xlsx`);
    ElMessage.success(t("module_perf.audit.exportSuccess"));
  } catch {
    ElMessage.error(t("module_perf.audit.exportFailed"));
  } finally {
    exporting.value = false;
  }
}
</script>
