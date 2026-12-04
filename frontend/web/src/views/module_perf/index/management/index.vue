<!--
  指标管理：检索 + 新增/变更/废弃指标。
  所有写操作都生成指标变更审批单，审批通过后才真正写入指标库；
  新增时的同名查重与在途申请拦截由通用弹窗组件统一处理。
-->
<template>
  <div class="fa-full-height">
    <ElCard v-if="pageError" class="fa-card-xs mt-0" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.index.common.errorTitle')"
        :sub-title="pageError?.message"
      >
        <template #extra>
          <ElButton type="primary" @click="refreshData">{{
            t("module_perf.index.common.retry")
          }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <template v-else>
      <FaSearchBar
        v-show="showSearchBar"
        ref="searchBarRef"
        v-model="searchForm"
        :items="searchItems"
        :span="4"
        :rules="searchBarRules"
        :is-expand="false"
        :show-expand="false"
        :show-reset="true"
        :show-search="true"
        :disabled-search="false"
        @search="handleSearchBarSearch"
        @reset="onResetSearch"
      />

      <ElCard class="fa-table-card" :style="{ 'margin-top': showSearchBar ? '12px' : '0' }">
        <FaTableHeader
          v-model:columns="columnChecks"
          v-model:showSearchBar="showSearchBar"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <div class="flex flex-wrap items-center gap-3">
              <FaTableHeaderLeft
                :perm-create="['module_perf:index:add']"
                :create-loading="createLoading"
                @add="openCreate"
              />
              <span class="text-sm text-(--el-text-color-secondary)">
                {{ t("module_perf.index.library.total", { total: pagination.total }) }}
              </span>
            </div>
          </template>
        </FaTableHeader>

        <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs">{{ labels.metaLoadFailed }}</span>
            <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
          </div>
        </ElAlert>

        <FaTable
          :loading="loading"
          row-key="id"
          :data="data"
          :columns="columns"
          :pagination="pagination"
          :empty-text="t('module_perf.index.management.empty')"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </ElCard>
    </template>

    <PerfIndexChangeDialog ref="editorRef" @saved="handleSaved" />
    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfIndexManagement",
  inheritAttrs: false,
});

import PerfIndexAPI, {
  type PerfIndexAttribute,
  type PerfIndexItem,
  type PerfIndexStatus,
} from "@/api/module_perf/index";
import PerfIndexChangeDialog from "../components/index-change-dialog.vue";
import PerfIndexDetailDrawer from "../components/index-detail-drawer.vue";
import { useIndexFieldLabels } from "../components/index-labels";
import { useActivationRefresh } from "../components/use-activation-refresh";
import { useIndexMeta } from "../components/use-index-meta";
import { useIndexWaste } from "../components/use-index-waste";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import {
  renderTableOperationCell,
  resolveStatusColumns,
  type TableError,
  type TableOperationAction,
} from "@utils";
import { ElAlert, ElButton, ElResult } from "element-plus";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const {
  error: metaError,
  typeFilterOptions,
  attributeOptions,
  categoryFilterOptions,
  reload: reloadMeta,
} = useIndexMeta();

interface IndexSearchForm {
  keyword?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute;
  category?: string;
  status?: PerfIndexStatus;
}

function emptySearchForm(): IndexSearchForm {
  return {
    keyword: undefined,
    index_type: undefined,
    attribute: undefined,
    category: undefined,
    status: undefined,
  };
}

const searchForm = ref<IndexSearchForm>(emptySearchForm());
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const statusOptions = computed(() => [
  { label: t("module_perf.index.common.enabled"), value: 0 },
  { label: t("module_perf.index.common.disabled"), value: 1 },
]);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: labels.value.keyword,
    key: "keyword",
    type: "input",
    placeholder: labels.value.keywordPlaceholder,
    clearable: true,
    span: 6,
  },
  {
    label: t("module_perf.index.common.indexType"),
    key: "index_type",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeFilterOptions.value,
      clearable: true,
    },
    span: 5,
  },
  {
    label: labels.value.attribute,
    key: "attribute",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: attributeOptions.value,
      clearable: true,
    },
    span: 4,
  },
  {
    label: t("module_perf.index.common.category"),
    key: "category",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: categoryFilterOptions.value,
      clearable: true,
      filterable: true,
    },
    span: 5,
  },
  {
    label: t("module_perf.index.common.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: statusOptions.value,
      clearable: true,
    },
    span: 4,
  },
]);

const { submitWaste } = useIndexWaste();
const editorRef = ref<InstanceType<typeof PerfIndexChangeDialog> | null>(null);
const createLoading = ref(false);

function rowActions(row: PerfIndexItem): TableOperationAction[] {
  return [
    {
      key: "detail",
      label: t("module_perf.index.common.detail"),
      artType: "view",
      perm: "module_perf:index:query",
      run: () => openDetail(row),
    },
    {
      key: "edit",
      label: t("module_perf.index.common.edit"),
      artType: "edit",
      perm: "module_perf:index:edit",
      // 已停用指标不允许再提交修改申请（后端同口径）
      disabled: row.status === 1,
      run: () => void openEdit(row),
    },
    {
      key: "waste",
      label: labels.value.wasteEntry,
      artType: "delete",
      perm: "module_perf:index:delete",
      disabled: row.status === 1,
      run: () => void handleWaste(row),
    },
  ];
}

/** useTable 的 error 只做内部状态，页面错误提示通过 onError 钩子收集 */
const pageError = ref<TableError | null>(null);

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  replaceSearchParams,
  resetSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listIndex,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfIndexItem>(() => [
      {
        prop: "name",
        label: t("module_perf.index.common.name"),
        minWidth: 200,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) => row.name || "—",
      },
      {
        prop: "code",
        label: labels.value.code,
        width: 110,
        formatter: (row: PerfIndexItem) => row.code || "—",
      },
      {
        prop: "index_type",
        label: t("module_perf.index.common.indexType"),
        width: 150,
        showOverflowTooltip: true,
      },
      {
        prop: "attribute",
        label: labels.value.attribute,
        width: 110,
        formatter: (row: PerfIndexItem) => row.attribute || "—",
      },
      {
        prop: "version",
        label: labels.value.version,
        width: 80,
        formatter: (row: PerfIndexItem) => `v${row.version ?? 1}`,
      },
      {
        prop: "usage_count",
        label: labels.value.usageCount,
        width: 120,
        formatter: (row: PerfIndexItem) => String(row.usage_count ?? 0),
      },
      {
        prop: "category",
        label: t("module_perf.index.common.category"),
        minWidth: 140,
        showOverflowTooltip: true,
      },
      {
        prop: "depts",
        label: t("module_perf.index.common.depts"),
        minWidth: 220,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) =>
          row.depts
            ? `${row.depts}${row.depts_truncated ? `（${t("module_perf.index.common.deptsTruncated")}）` : ""}`
            : "—",
      },
      {
        prop: "status",
        label: t("module_perf.index.common.status"),
        width: 100,
        status: {
          0: { type: "success", text: t("module_perf.index.common.enabled") },
          1: { type: "danger", text: t("module_perf.index.common.disabled") },
        },
      },
      {
        prop: "creator_name",
        label: t("module_perf.index.common.creator"),
        width: 110,
        formatter: (row: PerfIndexItem) => row.creator_name || "—",
      },
      {
        prop: "updated_time",
        label: t("module_perf.index.common.updatedTime"),
        width: 168,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_perf.index.common.operation"),
        width: 170,
        fixed: "right",
        align: "center",
        formatter: (row: PerfIndexItem) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ]),
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

useActivationRefresh(refreshData);

async function handleSearchBarSearch(params: IndexSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    keyword: params.keyword?.trim() || undefined,
    index_type: params.index_type,
    attribute: params.attribute,
    category: params.category,
    status: params.status,
  });
  await getData();
}

async function onResetSearch() {
  searchForm.value = emptySearchForm();
  await resetSearchParams();
}

// ── 详情（列表行已包含详情全部字段，直接打开，避免重复请求） ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

function openDetail(row: PerfIndexItem) {
  detailItem.value = row;
  detailVisible.value = true;
}

// ── 新增 / 变更 / 废弃 ──
async function openCreate() {
  if (createLoading.value) return;
  createLoading.value = true;
  try {
    await editorRef.value?.openCreate();
  } finally {
    createLoading.value = false;
  }
}

async function openEdit(row: PerfIndexItem) {
  if (row.status === 1) return;
  await editorRef.value?.openEdit(row);
}

async function handleWaste(row: PerfIndexItem) {
  if (row.status === 1) return;
  const submitted = await submitWaste(row);
  if (submitted) await refreshUpdate();
}

async function handleSaved() {
  await refreshUpdate();
}
</script>
