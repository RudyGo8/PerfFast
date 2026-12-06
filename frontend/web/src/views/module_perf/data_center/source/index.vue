<!-- 数据源配置：内置域坐标只读；外部飞书多维表格保存坐标与字段映射。 -->
<template>
  <div class="fa-full-height">
    <div class="mb-3 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h2 class="m-0 text-h2 font-semibold">{{ t("module_perf.dataCenter.source.title") }}</h2>
        <p class="m-0 mt-1 text-body text-(--el-text-color-secondary)">
          {{ t("module_perf.dataCenter.source.desc") }}
        </p>
      </div>
      <ElButton v-if="canConfig" type="primary" :icon="Plus" @click="openCreate">
        {{ t("module_perf.dataCenter.source.create") }}
      </ElButton>
    </div>

    <FaSearchBar
      v-show="showSearchBar"
      ref="searchBarRef"
      v-model="searchForm"
      :items="searchItems"
      :span="4"
      :is-expand="false"
      :show-expand="false"
      :show-reset="true"
      :show-search="true"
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
          <b class="text-h3 font-semibold">{{ t("module_perf.dataCenter.source.title") }}</b>
        </template>
      </FaTableHeader>

      <div v-if="pageError" class="p-2">
        <ElAlert type="error" :closable="false" show-icon>
          <template #title>{{ t("module_perf.dataCenter.common.errorTitle") }}</template>
          <div class="flex flex-wrap items-center gap-2">
            <span>{{ pageError.message || t("module_perf.dataCenter.common.loadFailed") }}</span>
            <ElButton size="small" type="primary" plain @click="refreshData">
              {{ t("module_perf.dataCenter.common.retry") }}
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
        :empty-text="t('module_perf.dataCenter.common.empty')"
        @pagination:size-change="handleSizeChange"
        @pagination:current-change="handleCurrentChange"
      />
    </ElCard>

    <FaDialog
      v-model="dialog.visible"
      :title="dialog.title"
      width="760px"
      form-mode="create"
      :confirm-loading="saving"
      :confirm-text="t('module_perf.dataCenter.common.save')"
      @cancel="dialog.visible = false"
      @confirm="save"
    >
      <FaForm
        :key="formKey"
        ref="formRef"
        v-model="form"
        :items="formItems"
        :rules="formRules"
        label-position="top"
        :span="12"
        :gutter="16"
        :show-reset="false"
        :show-submit="false"
        scrollbar
        max-height="62vh"
      >
        <template #field_mapping>
          <div class="flex w-full flex-col gap-2">
            <div
              v-for="(row, index) in mappingRows"
              :key="index"
              class="flex w-full items-center gap-2"
            >
              <ElInput
                v-model="row.key"
                :placeholder="t('module_perf.dataCenter.source.businessField')"
              />
              <ElInput
                v-model="row.value"
                :placeholder="t('module_perf.dataCenter.source.feishuField')"
              />
              <ElButton link type="danger" @click="mappingRows.splice(index, 1)">
                {{ t("module_perf.dataCenter.source.delete") }}
              </ElButton>
            </div>
            <ElButton link type="primary" @click="mappingRows.push({ key: '', value: '' })">
              {{ t("module_perf.dataCenter.source.addMapping") }}
            </ElButton>
          </div>
        </template>
      </FaForm>
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
defineOptions({ name: "ModulePerfDataSource", inheritAttrs: false });

import PerfDataCenterAPI, {
  type DataDomain,
  type DataSourceForm,
  type DataSourceItem,
  type DataSourceProvider,
} from "@/api/module_perf/data_center";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useAuth } from "@/hooks/core/useAuth";
import { useCrudDialog } from "@/hooks/core/useCrudDialog";
import {
  formatToDateTime,
  renderTableOperationCell,
  type TableError,
  type TableOperationAction,
} from "@utils";
import { ElAlert, ElButton, ElCard, ElInput, ElMessage, ElMessageBox, ElTag } from "element-plus";
import { Plus } from "@element-plus/icons-vue";
import { h } from "vue";
import { useRouter } from "vue-router";
import { useDataCenterLabels } from "../components/data-center-labels";
import type { ColumnOption } from "@/types/component";

const { t } = useI18n();
const router = useRouter();
const { hasAuth } = useAuth();
const { domainOptions, domainLabel, providerLabel } = useDataCenterLabels();
const canConfig = computed(() => hasAuth("module_perf:data_source:config"));
const canSync = computed(() => hasAuth("module_perf:data_sync:run"));

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchForm = ref<{
  domain?: DataDomain;
  provider?: DataSourceProvider;
  enabled?: boolean;
  keyword?: string;
}>({});

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.dataCenter.source.colDomain"),
    key: "domain",
    type: "select",
    props: {
      options: domainOptions.value,
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.source.colProvider"),
    key: "provider",
    type: "select",
    props: {
      options: (["internal", "feishu_push", "feishu_bitable"] as DataSourceProvider[]).map(
        (value) => ({
          value,
          label: providerLabel(value),
        })
      ),
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.source.colStatus"),
    key: "enabled",
    type: "select",
    props: {
      options: [
        { value: true, label: t("module_perf.dataCenter.source.enabled") },
        { value: false, label: t("module_perf.dataCenter.source.disabled") },
      ],
      clearable: true,
      placeholder: t("module_perf.dataCenter.common.all"),
    },
  },
  {
    label: t("module_perf.dataCenter.source.colName"),
    key: "keyword",
    type: "input",
    props: { clearable: true },
  },
]);

const pageError = ref<TableError | null>(null);
const {
  data,
  loading,
  pagination,
  columnChecks,
  replaceSearchParams,
  getData,
  refreshData,
  handleSizeChange,
  handleCurrentChange,
} = useTable({
  core: {
    apiFn: PerfDataCenterAPI.listSources,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

async function handleSearch(params: typeof searchForm.value) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({ ...params, keyword: params.keyword?.trim() || undefined });
  await getData();
}
function handleReset() {
  searchForm.value = {};
  void handleSearch({});
}

// ── 新增/编辑 ──────────────────────────────────────────────────
const { dialogVisible: dialog } = useCrudDialog();
const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formKey = ref(0);
const saving = ref(false);
const editing = ref<DataSourceItem | null>(null);
const mappingRows = ref<Array<{ key: string; value: string }>>([]);
const form = ref<DataSourceForm & { field_mapping?: Record<string, string> }>({});

const isBuiltinEdit = computed(() => editing.value?.is_builtin === true);

const formItems = computed(() => {
  if (isBuiltinEdit.value) {
    return [
      {
        key: "note",
        label: t("module_perf.dataCenter.source.formNote"),
        type: "textarea",
        span: 24,
        props: { rows: 3 },
      },
      {
        key: "sync_interval_seconds",
        label: t("module_perf.dataCenter.source.formInterval"),
        type: "number",
        span: 12,
        props: { min: 300, max: 86400, controlsPosition: "right" },
      },
      {
        key: "enabled",
        label: t("module_perf.dataCenter.source.formEnabled"),
        type: "switch",
        span: 12,
      },
    ];
  }
  return [
    {
      key: "name",
      label: t("module_perf.dataCenter.source.formName"),
      type: "input",
      span: 12,
      props: { maxlength: 128 },
    },
    {
      key: "domain",
      label: t("module_perf.dataCenter.source.formDomain"),
      type: "select",
      span: 12,
      props: { options: domainOptions.value },
    },
    {
      key: "provider",
      label: t("module_perf.dataCenter.source.formProvider"),
      type: "input",
      span: 12,
      props: { disabled: true },
    },
    {
      key: "source_url",
      label: t("module_perf.dataCenter.source.formSourceUrl"),
      type: "input",
      span: 12,
      props: { maxlength: 2000 },
    },
    {
      key: "base_token",
      label: t("module_perf.dataCenter.source.formBaseToken"),
      type: "input",
      span: 12,
      props: { maxlength: 128 },
    },
    {
      key: "table_id",
      label: t("module_perf.dataCenter.source.formTableId"),
      type: "input",
      span: 12,
      props: { maxlength: 128 },
    },
    {
      key: "view_id",
      label: t("module_perf.dataCenter.source.formViewId"),
      type: "input",
      span: 12,
      props: { maxlength: 128 },
    },
    {
      key: "sync_interval_seconds",
      label: t("module_perf.dataCenter.source.formInterval"),
      type: "number",
      span: 12,
      props: { min: 300, max: 86400, controlsPosition: "right" },
    },
    {
      key: "enabled",
      label: t("module_perf.dataCenter.source.formEnabled"),
      type: "switch",
      span: 12,
    },
    {
      key: "is_primary",
      label: t("module_perf.dataCenter.source.formPrimary"),
      type: "switch",
      span: 12,
    },
    {
      key: "note",
      label: t("module_perf.dataCenter.source.formNote"),
      type: "textarea",
      span: 24,
      props: { rows: 2 },
    },
    { key: "field_mapping", label: t("module_perf.dataCenter.source.fieldMapping"), span: 24 },
  ];
});

const formRules = computed(() => {
  if (isBuiltinEdit.value) return {};
  return {
    name: [
      { required: true, message: t("module_perf.dataCenter.source.formName"), trigger: "blur" },
    ],
    domain: [
      { required: true, message: t("module_perf.dataCenter.source.formDomain"), trigger: "change" },
    ],
    base_token: [
      {
        required: true,
        message: t("module_perf.dataCenter.source.formBaseToken"),
        trigger: "blur",
      },
    ],
    table_id: [
      { required: true, message: t("module_perf.dataCenter.source.formTableId"), trigger: "blur" },
    ],
    view_id: [
      { required: true, message: t("module_perf.dataCenter.source.formViewId"), trigger: "blur" },
    ],
  };
});

function resetForm(row?: DataSourceItem) {
  editing.value = row ?? null;
  form.value = row
    ? {
        id: row.id,
        name: row.name,
        domain: row.domain,
        provider: row.provider,
        source_url: row.source_url,
        base_token: row.base_token,
        table_id: row.table_id,
        view_id: row.view_id,
        field_mapping: { ...(row.field_mapping ?? {}) },
        sync_interval_seconds: row.sync_interval_seconds,
        enabled: row.enabled,
        is_primary: row.is_primary,
        note: row.note,
      }
    : {
        name: "",
        domain: "index_library",
        provider: "feishu_bitable",
        source_url: "",
        base_token: "",
        table_id: "",
        view_id: "",
        field_mapping: {},
        sync_interval_seconds: 3600,
        enabled: true,
        is_primary: false,
        note: "",
      };
  mappingRows.value = Object.entries(form.value.field_mapping ?? {}).map(([key, value]) => ({
    key,
    value,
  }));
  formKey.value += 1;
}

function openCreate() {
  resetForm();
  dialog.type = "create";
  dialog.title = t("module_perf.dataCenter.source.createTitle");
  dialog.visible = true;
}
function openEdit(row: DataSourceItem) {
  resetForm(row);
  dialog.type = "update";
  dialog.title = t("module_perf.dataCenter.source.editTitle");
  dialog.visible = true;
}

async function save() {
  if (saving.value) return;
  const valid = await Promise.resolve(formRef.value?.validate()).catch(() => false);
  if (!valid) return;
  if (!isBuiltinEdit.value) {
    const mapping: Record<string, string> = {};
    for (const row of mappingRows.value) {
      if (!row.key.trim() && !row.value.trim()) continue;
      if (!row.key.trim() || !row.value.trim()) {
        ElMessage.error(t("module_perf.dataCenter.source.fieldMapping"));
        return;
      }
      mapping[row.key.trim()] = row.value.trim();
    }
    form.value.field_mapping = mapping;
  }
  saving.value = true;
  try {
    if (dialog.type === "create") {
      await PerfDataCenterAPI.createSource(form.value);
    } else if (editing.value?.id) {
      const payload = isBuiltinEdit.value
        ? {
            note: form.value.note,
            sync_interval_seconds: form.value.sync_interval_seconds,
            enabled: form.value.enabled,
          }
        : form.value;
      await PerfDataCenterAPI.updateSource(editing.value.id, payload);
    }
    ElMessage.success(t("module_perf.dataCenter.source.saveSuccess"));
    dialog.visible = false;
    await refreshData();
  } catch (error: any) {
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  } finally {
    saving.value = false;
  }
}

async function validateSource(row: DataSourceItem) {
  try {
    const response = await PerfDataCenterAPI.validateSource(row.id!);
    const result = response.data.data;
    if (result.valid) {
      ElMessage.success(t("module_perf.dataCenter.source.validateOk", { message: result.message }));
    } else {
      ElMessage.warning(
        t("module_perf.dataCenter.source.validateFail", { message: result.message })
      );
    }
    await refreshData();
  } catch (error: any) {
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  }
}

async function syncSource(row: DataSourceItem) {
  try {
    await PerfDataCenterAPI.sync(row.domain);
    ElMessage.success(
      t("module_perf.dataCenter.sync.syncSuccess", { domain: domainLabel(row.domain) })
    );
    await refreshData();
  } catch (error: any) {
    ElMessage.error(error?.message || t("module_perf.dataCenter.sync.syncFailed"));
  }
}

async function deleteSource(row: DataSourceItem) {
  try {
    await ElMessageBox.confirm(
      t("module_perf.dataCenter.source.deleteConfirm", { name: row.name }),
      t("module_perf.dataCenter.common.confirm"),
      { type: "warning" }
    );
    await PerfDataCenterAPI.deleteSource(row.id!);
    ElMessage.success(t("module_perf.dataCenter.source.deleteSuccess"));
    await refreshData();
  } catch (error: any) {
    if (error === "cancel" || error === "close") return;
    ElMessage.error(error?.message || t("module_perf.dataCenter.common.loadFailed"));
  }
}

function coordinate(row: DataSourceItem) {
  if (row.provider === "internal") {
    const tables = row.config_json?.tables;
    return Array.isArray(tables) ? `系统内置 · ${tables.length} 张表` : "系统内置";
  }
  if (row.provider === "feishu_push") return "飞书通讯录推送";
  return [row.base_token, row.table_id, row.view_id].filter(Boolean).join(" / ") || "—";
}

function buildActions(row: DataSourceItem): TableOperationAction[] {
  const actions: TableOperationAction[] = [];
  if (canConfig.value) {
    actions.push({
      key: "edit",
      label: t("module_perf.dataCenter.source.edit"),
      artType: "edit",
      run: () => openEdit(row),
    });
  }
  if (canConfig.value) {
    actions.push({
      key: "validate",
      label: t("module_perf.dataCenter.source.validate"),
      artType: "view",
      run: () => void validateSource(row),
    });
  }
  if (canSync.value && row.provider !== "feishu_push" && (row.is_builtin || row.is_primary)) {
    actions.push({
      key: "sync",
      label: t("module_perf.dataCenter.source.sync"),
      artType: "add",
      run: () => void syncSource(row),
    });
  }
  if (row.provider === "feishu_push") {
    actions.push({
      key: "org",
      label: t("module_perf.dataCenter.source.openOrgTree"),
      artType: "view",
      run: () => void router.push("/perf-system/feishu-dept"),
    });
  }
  if (canConfig.value && !row.is_builtin) {
    actions.push({
      key: "delete",
      label: t("module_perf.dataCenter.source.delete"),
      artType: "delete",
      run: () => void deleteSource(row),
    });
  }
  return actions;
}

const columns = computed<ColumnOption[]>(() => [
  {
    prop: "name",
    label: t("module_perf.dataCenter.source.colName"),
    minWidth: 170,
    showOverflowTooltip: true,
  },
  {
    prop: "domain",
    label: t("module_perf.dataCenter.source.colDomain"),
    width: 130,
    formatter: (row: DataSourceItem) => domainLabel(row.domain),
  },
  {
    prop: "provider",
    label: t("module_perf.dataCenter.source.colProvider"),
    width: 130,
    formatter: (row: DataSourceItem) => providerLabel(row.provider),
  },
  {
    prop: "status",
    label: t("module_perf.dataCenter.source.colStatus"),
    width: 190,
    formatter: (row: DataSourceItem) =>
      h("div", { class: "flex flex-wrap items-center gap-1" }, [
        row.is_builtin
          ? h(ElTag, { size: "small", type: "info", effect: "plain" }, () =>
              t("module_perf.dataCenter.source.builtin")
            )
          : null,
        row.is_primary
          ? h(ElTag, { size: "small", type: "primary", effect: "plain" }, () =>
              t("module_perf.dataCenter.source.primary")
            )
          : null,
        h(ElTag, { size: "small", type: row.enabled ? "success" : "info" }, () =>
          row.enabled
            ? t("module_perf.dataCenter.source.enabled")
            : t("module_perf.dataCenter.source.disabled")
        ),
      ]),
  },
  {
    prop: "coordinate",
    label: t("module_perf.dataCenter.source.colCoordinate"),
    minWidth: 230,
    showOverflowTooltip: true,
    formatter: (row: DataSourceItem) => coordinate(row),
  },
  {
    prop: "sync_interval_seconds",
    label: t("module_perf.dataCenter.source.colInterval"),
    width: 130,
    formatter: (row: DataSourceItem) => `${row.sync_interval_seconds}s`,
  },
  {
    prop: "last_success_at",
    label: t("module_perf.dataCenter.source.colLastSuccess"),
    width: 170,
    formatter: (row: DataSourceItem) =>
      row.last_success_at ? formatToDateTime(row.last_success_at) : "—",
  },
  {
    prop: "last_error",
    label: t("module_perf.dataCenter.source.colLastError"),
    minWidth: 180,
    showOverflowTooltip: true,
    formatter: (row: DataSourceItem) => row.last_error || "—",
  },
  {
    prop: "operation",
    label: t("module_perf.dataCenter.source.colActions"),
    width: 260,
    fixed: "right",
    align: "center",
    formatter: (row: DataSourceItem) =>
      renderTableOperationCell(buildActions(row), {
        wrapperClass: "inline-flex flex-wrap items-center justify-center gap-1",
      }),
  },
]);
</script>
