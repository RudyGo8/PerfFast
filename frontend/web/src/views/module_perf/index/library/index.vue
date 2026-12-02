<!--
  指标库：宽表浏览（字段多，按看板 §6.2 使用 FaTableV2），支持名称/类型/分类/状态/适用范围部门筛选。
  指标库本身只读；新增/修改/删除统一走「指标管理」并进入变更审批流。
-->
<template>
  <div class="fa-full-height">
    <ElCard v-if="error" class="fa-card-xs mt-0" shadow="hover">
      <ElResult
        icon="error"
        :title="t('module_perf.index.common.errorTitle')"
        :sub-title="error?.message"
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
                  t("module_perf.index.library.categoryCount", { count: meta.categories.length })
                }}
              </ElTag>
            </div>
          </template>
        </FaTableHeader>

        <div v-loading="loading" class="min-h-0 flex-1">
          <FaTableV2
            :columns="v2Columns"
            :data="data"
            :width="2560"
            :height="tableHeight"
            row-key="id"
          />
        </div>
        <div class="flex items-center justify-between gap-2 pt-2">
          <span class="text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.library.wideHint") }}
          </span>
          <FaPagination
            :page="pagination.current"
            :limit="pagination.size"
            :total="pagination.total"
            @pagination="handlePageChange"
          />
        </div>
      </ElCard>
    </template>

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
  type PerfIndexMeta,
  type PerfIndexStatus,
} from "@/api/module_perf/index";
import PerfIndexDetailDrawer from "../components/index-detail-drawer.vue";
import { useIndexFieldLabels } from "../components/index-labels";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableV2 from "@/components/tables/fa-table-v2/index.vue";
import FaPagination from "@/components/tables/fa-pagination/index.vue";
import { ElButton, ElMessage, ElResult, ElTag } from "element-plus";
import { h } from "vue";

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { height: windowHeight } = useWindowSize();
const tableHeight = computed(() => `${Math.max(320, windowHeight.value - 470)}px`);

const meta = ref<PerfIndexMeta>({ types: [], attributes: [], categories: [], depts: [] });

interface LibrarySearchForm {
  name?: string;
  index_type?: string;
  attribute?: PerfIndexAttribute;
  category?: string;
  status?: PerfIndexStatus;
  dept_id?: number;
}

function emptySearchForm(): LibrarySearchForm {
  return {
    name: undefined,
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

const typeOptions = computed(() =>
  meta.value.types.map((item) => ({ label: `${item.label} (${item.count})`, value: item.label }))
);
const categoryOptions = computed(() =>
  meta.value.categories.map((item) => ({
    label: `${item.label} (${item.count})`,
    value: item.label,
  }))
);
const deptOptions = computed(() =>
  meta.value.depts.map((item) => ({ label: item.label, value: item.value }))
);
const statusOptions = computed(() => [
  { label: t("module_perf.index.common.enabled"), value: 0 },
  { label: t("module_perf.index.common.disabled"), value: 1 },
]);
const attributeOptions = computed(() =>
  meta.value.attributes.map((item) => ({ label: item, value: item }))
);

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.common.name"),
    key: "name",
    type: "input",
    placeholder: t("module_perf.index.library.namePlaceholder"),
    clearable: true,
    span: 4,
  },
  {
    label: t("module_perf.index.common.indexType"),
    key: "index_type",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeOptions.value,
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
      options: categoryOptions.value,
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

const {
  data,
  loading,
  error,
  pagination,
  replaceSearchParams,
  resetSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listIndex,
    apiParams: { page_no: 1, page_size: 20 },
    immediate: true,
  },
});

async function loadMeta() {
  const res = await PerfIndexAPI.getIndexMeta();
  meta.value = res.data.data;
}

onMounted(() => void loadMeta());

async function handleSearchBarSearch(params: LibrarySearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    name: params.name,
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

// ── 详情 ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

async function openDetail(row: PerfIndexItem) {
  if (row.id == null) return;
  try {
    const res = await PerfIndexAPI.getIndexDetail(Number(row.id));
    detailItem.value = res.data.data;
    detailVisible.value = true;
  } catch {
    ElMessage.error(t("module_perf.index.common.errorTitle"));
  }
}

// ElTableV2 列：宽度合计与 :width 保持一致
const v2Columns = computed<any[]>(() => [
  { key: "name", dataKey: "name", title: t("module_perf.index.common.name"), width: 220 },
  { key: "code", dataKey: "code", title: labels.value.code, width: 120 },
  {
    key: "index_type",
    dataKey: "index_type",
    title: t("module_perf.index.common.indexType"),
    width: 160,
  },
  { key: "attribute", dataKey: "attribute", title: labels.value.attribute, width: 110 },
  { key: "usage_count", dataKey: "usage_count", title: labels.value.usageCount, width: 120 },
  { key: "version", dataKey: "version", title: labels.value.version, width: 80 },
  {
    key: "category",
    dataKey: "category",
    title: t("module_perf.index.common.category"),
    width: 150,
  },
  {
    key: "depts",
    dataKey: "depts",
    title: t("module_perf.index.common.depts"),
    width: 280,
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
    width: 100,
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
    width: 120,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h("span", rowData.creator_name || "—"),
  },
  {
    key: "updated_time",
    dataKey: "updated_time",
    title: t("module_perf.index.common.updatedTime"),
    width: 170,
  },
  {
    key: "definition",
    dataKey: "definition",
    title: t("module_perf.index.common.definition"),
    width: 340,
  },
  {
    key: "target_ref",
    dataKey: "target_ref",
    title: t("module_perf.index.common.targetRef"),
    width: 240,
  },
  { key: "history", dataKey: "history", title: t("module_perf.index.common.history"), width: 260 },
  {
    key: "operation",
    title: t("module_perf.index.common.operation"),
    width: 90,
    align: "center",
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(ElButton, { link: true, type: "primary", onClick: () => void openDetail(rowData) }, () =>
        t("module_perf.index.common.detail")
      ),
  },
]);
</script>
