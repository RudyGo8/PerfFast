<!--
  指标库：宽表浏览（字段多，使用 FaTableV2），支持关键词/类型/属性/分类/状态/适用部门筛选。
  有权限的用户可直接发起新增、变更、废弃申请（进入同一审批流），只读用户不受影响。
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
          v-model:showSearchBar="showSearchBar"
          layout="search,refresh,fullscreen"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <div class="flex flex-wrap items-center gap-2">
              <b class="text-sm">{{ t("module_perf.index.library.title") }}</b>
              <ElTag size="small" type="info" effect="plain">
                {{ t("module_perf.index.library.total", { total: pagination.total }) }}
              </ElTag>
              <ElTag size="small" type="success" effect="plain">
                {{
                  t("module_perf.index.library.categoryCount", {
                    count: meta.categories.length,
                  })
                }}
              </ElTag>
              <FaTableHeaderLeft
                :perm-create="['module_perf:index:add']"
                :create-loading="createLoading"
                @add="openCreate"
              />
            </div>
          </template>
        </FaTableHeader>

        <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs">{{ labels.metaLoadFailed }}</span>
            <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
          </div>
        </ElAlert>

        <div v-loading="loading" class="relative min-h-0 flex-1">
          <FaTableV2
            :columns="v2Columns"
            :data="data"
            :width="2485"
            :height="tableHeight"
            row-key="id"
          />
          <div
            v-if="!loading && !data.length"
            class="pointer-events-none absolute inset-0 flex items-center justify-center"
          >
            <ElEmpty :image-size="80" :description="labels.emptySearchResult" />
          </div>
        </div>
        <div class="flex items-center justify-between gap-2 pt-2">
          <span class="text-xs text-(--el-text-color-secondary)">{{ labels.libraryHint }}</span>
          <FaPagination
            :page="pagination.current"
            :limit="pagination.size"
            :total="pagination.total"
            @pagination="handlePageChange"
          />
        </div>
      </ElCard>
    </template>

    <PerfIndexChangeDialog ref="editorRef" @saved="handleSaved" />
    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfIndexLibrary",
  inheritAttrs: false,
});

import { useWindowSize } from "@vueuse/core";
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
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableHeaderLeft from "@/components/tables/fa-table-header-left/index.vue";
import FaTableV2 from "@/components/tables/fa-table-v2/index.vue";
import FaPagination from "@/components/tables/fa-pagination/index.vue";
import { renderTableOperationCell, type TableError, type TableOperationAction } from "@utils";
import { ElAlert, ElButton, ElEmpty, ElResult, ElTag } from "element-plus";
import { h } from "vue";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { height: windowHeight } = useWindowSize();
const tableHeight = computed(() => `${Math.max(320, windowHeight.value - 470)}px`);

const {
  meta,
  error: metaError,
  typeFilterOptions,
  attributeOptions,
  categoryFilterOptions,
  deptOptions,
  load: loadMeta,
  reload: reloadMeta,
} = useIndexMeta();

onMounted(() => void loadMeta());

interface LibrarySearchForm {
  keyword?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute;
  category?: string;
  status?: PerfIndexStatus;
  dept_id?: number;
}

function emptySearchForm(): LibrarySearchForm {
  return {
    keyword: undefined,
    index_type: undefined,
    attribute: undefined,
    category: undefined,
    status: undefined,
    dept_id: undefined,
  };
}

const searchForm = ref<LibrarySearchForm>(emptySearchForm());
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
    span: 4,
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
    span: 4,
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
    span: 4,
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
  {
    label: t("module_perf.index.library.deptFilter"),
    key: "dept_id",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: deptOptions.value,
      clearable: true,
      filterable: true,
    },
    span: 4,
  },
]);

/** useTable 的 error 只做内部状态，页面错误提示通过 onError 钩子收集 */
const pageError = ref<TableError | null>(null);

const {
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
  },
  hooks: {
    onSuccess: () => (pageError.value = null),
    onError: (err) => (pageError.value = err),
  },
});

useActivationRefresh(refreshData);

async function handleSearchBarSearch(params: LibrarySearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    keyword: params.keyword?.trim() || undefined,
    index_type: params.index_type,
    attribute: params.attribute,
    category: params.category,
    status: params.status,
    dept_id: params.dept_id,
  });
  await getData();
}

async function onResetSearch() {
  searchForm.value = emptySearchForm();
  await resetSearchParams();
}

function handlePageChange({ page, limit }: { page: number; limit: number }) {
  if (limit !== pagination.size) {
    void handleSizeChange(limit);
    return;
  }
  void handleCurrentChange(page);
}

// ── 详情（列表行已包含详情全部字段，直接打开，避免重复请求） ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

function openDetail(row: PerfIndexItem) {
  detailItem.value = row;
  detailVisible.value = true;
}

// ── 新增 / 变更 / 废弃 ──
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
      label: labels.value.changeEntry,
      artType: "edit",
      perm: "module_perf:index:edit",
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
  await refreshData();
}

// ElTableV2 列：宽度合计与 :width 保持一致
const v2Columns = computed<any[]>(() => [
  {
    key: "name",
    dataKey: "name",
    title: t("module_perf.index.common.name"),
    width: 220,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(
        ElButton,
        { link: true, type: "primary", onClick: () => openDetail(rowData) },
        () => rowData.name || "—"
      ),
  },
  { key: "code", dataKey: "code", title: labels.value.code, width: 110 },
  {
    key: "index_type",
    dataKey: "index_type",
    title: t("module_perf.index.common.indexType"),
    width: 150,
  },
  { key: "attribute", dataKey: "attribute", title: labels.value.attribute, width: 100 },
  {
    key: "version",
    dataKey: "version",
    title: labels.value.version,
    width: 70,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h("span", `v${rowData.version ?? 1}`),
  },
  { key: "usage_count", dataKey: "usage_count", title: labels.value.usageCount, width: 110 },
  {
    key: "category",
    dataKey: "category",
    title: t("module_perf.index.common.category"),
    width: 140,
  },
  {
    key: "depts",
    dataKey: "depts",
    title: t("module_perf.index.common.depts"),
    width: 260,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(
        "div",
        { class: "flex flex-wrap items-center gap-1 overflow-hidden", title: rowData.depts ?? "" },
        [
          h("span", { class: "truncate" }, rowData.depts || "—"),
          rowData.depts_truncated
            ? h(ElTag, { size: "small", type: "warning", effect: "plain" }, () =>
                t("module_perf.index.common.deptsTruncated")
              )
            : null,
        ]
      ),
  },
  {
    key: "status",
    dataKey: "status",
    title: t("module_perf.index.common.status"),
    width: 90,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(ElTag, { size: "small", type: rowData.status === 0 ? "success" : "danger" }, () =>
        rowData.status === 0
          ? t("module_perf.index.common.enabled")
          : t("module_perf.index.common.disabled")
      ),
  },
  {
    key: "creator_name",
    dataKey: "creator_name",
    title: t("module_perf.index.common.creator"),
    width: 110,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => rowData.creator_name || "—",
  },
  {
    key: "updated_time",
    dataKey: "updated_time",
    title: t("module_perf.index.common.updatedTime"),
    width: 165,
  },
  {
    key: "definition",
    dataKey: "definition",
    title: t("module_perf.index.common.definition"),
    width: 320,
  },
  {
    key: "target_ref",
    dataKey: "target_ref",
    title: t("module_perf.index.common.targetRef"),
    width: 220,
  },
  { key: "history", dataKey: "history", title: t("module_perf.index.common.history"), width: 240 },
  {
    key: "operation",
    title: t("module_perf.index.common.operation"),
    width: 180,
    align: "center",
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      renderTableOperationCell(rowActions(rowData), {
        wrapperClass: "inline-flex flex-wrap items-center justify-center gap-1",
      }),
  },
]);
</script>
