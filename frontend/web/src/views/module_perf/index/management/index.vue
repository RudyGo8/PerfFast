<!--
  指标管理：指标业务申请入口（新增 / 变更 / 废弃）。
  默认只展示三个业务入口，不加载指标库表格；搜索后才展示匹配指标，并在行内发起申请。
  新增查重、在途申请拦截由 PerfIndexChangeDialog 统一处理，废弃走 useIndexWaste 的审批申请。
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
      <!-- 默认视图：发起指标申请（三个入口 + 查找已有指标） -->
      <section v-if="!searched" class="request-home">
        <ElCard class="fa-card-xs mt-0" :body-style="{ padding: '24px 28px' }">
          <header class="request-head">
            <h2 class="request-title">{{ t("module_perf.index.management.requestTitle") }}</h2>
            <p class="request-subtitle">
              {{ t("module_perf.index.management.requestSubtitle") }}
            </p>
          </header>

          <div class="entry-grid">
            <button
              v-for="entry in entries"
              :key="entry.key"
              type="button"
              class="entry-card"
              @click="entry.run"
            >
              <span class="entry-head">
                <span class="entry-icon" :class="entry.iconClass">
                  <FaSvgIcon :icon="entry.icon" />
                </span>
                <span class="entry-title">{{ entry.title }}</span>
              </span>
              <span class="entry-desc">{{ entry.desc }}</span>
              <span class="entry-desc entry-desc--sub">{{ entry.descSub }}</span>
              <span class="entry-cta">
                {{ entry.cta }}
                <FaSvgIcon icon="ri:arrow-right-line" class="text-sm" />
              </span>
            </button>
          </div>

          <p v-if="!entries.length" class="entry-hint">
            {{ t("module_perf.index.management.readonlyEntry") }}
          </p>
        </ElCard>
      </section>

      <div class="search-block">
        <ElAlert
          v-if="intent"
          class="mb-2"
          type="info"
          :closable="false"
          show-icon
          :title="
            t(
              `module_perf.index.management.${intent === 'update' ? 'intentUpdate' : 'intentWaste'}`
            )
          "
        />
        <div v-if="!searched" class="search-title">
          {{ t("module_perf.index.management.searchTitle") }}
        </div>
        <FaSearchBar
          ref="searchBarRef"
          v-model="searchForm"
          :items="searchItems"
          :span="4"
          :rules="searchBarRules"
          :is-expand="false"
          :show-expand="false"
          :show-reset="false"
          :show-search="true"
          :disabled-search="false"
          @search="handleSearchBarSearch"
        />
        <p v-if="!searched" class="entry-hint">
          {{ t("module_perf.index.management.searchHint") }}
        </p>
      </div>

      <!-- 搜索结果：只有检索后才加载表格 -->
      <ElCard v-if="searched" class="fa-table-card">
        <FaTableHeader
          v-model:columns="columnChecks"
          :loading="loading"
          layout="refresh,size,columns"
          @refresh="reloadResult"
        >
          <template #left>
            <div class="flex flex-wrap items-center gap-3">
              <span class="text-sm text-(--el-text-color-secondary)">
                {{ t("module_perf.index.management.resultTotal", { total: pagination.total }) }}
              </span>
              <ElButton link type="primary" @click="backToEntries">
                {{ t("module_perf.index.management.backToEntry") }}
              </ElButton>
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

    <PerfIndexChangeDialog ref="editorRef" @saved="handleSaved" @view-index="openAdvisorDetail" />
    <PerfIndexDetailDrawer v-model="detailVisible" :item="detailItem" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfIndexManagement",
  inheritAttrs: false,
});

import PerfIndexAPI, { type PerfIndexItem } from "@/api/module_perf/index";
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
import {
  renderTableOperationCell,
  resolveStatusColumns,
  type TableError,
  type TableOperationAction,
} from "@utils";
import { ElAlert, ElButton, ElResult } from "element-plus";

type Intent = "update" | "waste";

const { t } = useI18n();
const { hasAuth } = useAuth();
const labels = useIndexFieldLabels();
const {
  error: metaError,
  typeFilterOptions,
  categoryFilterOptions,
  reload: reloadMeta,
} = useIndexMeta();

interface IndexSearchForm {
  keyword?: string;
  index_type?: string;
  category?: string;
}

function emptySearchForm(): IndexSearchForm {
  return { keyword: undefined, index_type: undefined, category: undefined };
}

const searchForm = ref<IndexSearchForm>(emptySearchForm());
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};
/** 是否已经执行过检索：未检索时只展示业务入口，不拉指标列表 */
const searched = ref(false);
/** 从「变更 / 废弃」入口进入时的意图提示，不改变原有申请流程 */
const intent = ref<Intent>();

const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.common.indexType"),
    key: "index_type",
    type: "select",
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeFilterOptions.value,
      clearable: true,
    },
    span: 6,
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
    span: 6,
  },
  {
    label: labels.value.keyword,
    key: "keyword",
    type: "input",
    placeholder: labels.value.keywordPlaceholder,
    clearable: true,
    span: 8,
  },
]);

const { submitWaste } = useIndexWaste();
const editorRef = ref<InstanceType<typeof PerfIndexChangeDialog> | null>(null);
const createLoading = ref(false);

/** 业务入口按权限裁剪：没有对应权限的身份不显示该入口 */
const entries = computed(() =>
  [
    {
      key: "create",
      perm: "module_perf:index:add",
      icon: "ri:add-line",
      iconClass: "is-create",
      title: t("module_perf.index.management.entryCreate"),
      desc: t("module_perf.index.management.entryCreateDesc"),
      descSub: t("module_perf.index.management.entryCreateSub"),
      cta: t("module_perf.index.management.entryCreateCta"),
      run: () => void openCreate(),
    },
    {
      key: "update",
      perm: "module_perf:index:edit",
      icon: "ri:edit-2-line",
      iconClass: "is-update",
      title: t("module_perf.index.management.entryUpdate"),
      desc: t("module_perf.index.management.entryUpdateDesc"),
      descSub: t("module_perf.index.management.entryUpdateSub"),
      cta: t("module_perf.index.management.entrySelectCta"),
      run: () => startIntent("update"),
    },
    {
      key: "waste",
      perm: "module_perf:index:delete",
      // 废弃走停用语义，不用垃圾桶图标
      icon: "ri:archive-line",
      iconClass: "is-waste",
      title: t("module_perf.index.management.entryWaste"),
      desc: t("module_perf.index.management.entryWasteDesc"),
      descSub: t("module_perf.index.management.entryWasteSub"),
      cta: t("module_perf.index.management.entrySelectCta"),
      run: () => startIntent("waste"),
    },
  ].filter((entry) => hasAuth(entry.perm))
);

function startIntent(kind: Intent) {
  intent.value = kind;
  searchBarRef.value?.$el?.scrollIntoView?.({ block: "nearest", behavior: "smooth" });
}

function backToEntries() {
  searched.value = false;
  intent.value = undefined;
}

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
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listIndex,
    apiParams: { page_no: 1, page_size: 20 },
    // 默认不请求：指标管理只做申请入口，指标查询在「指标库」
    immediate: false,
    columnsFactory: resolveStatusColumns<PerfIndexItem>(() => [
      {
        prop: "name",
        label: t("module_perf.index.common.name"),
        minWidth: 220,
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
        prop: "category",
        label: t("module_perf.index.common.category"),
        minWidth: 160,
        showOverflowTooltip: true,
      },
      {
        prop: "version",
        label: labels.value.version,
        width: 80,
        formatter: (row: PerfIndexItem) => `v${row.version ?? 1}`,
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

useActivationRefresh(() => {
  if (searched.value) void refreshData();
});

async function handleSearchBarSearch(params: IndexSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    keyword: params.keyword?.trim() || undefined,
    index_type: params.index_type,
    category: params.category,
  });
  searched.value = true;
  await getData();
}

async function reloadResult() {
  if (!searched.value) return;
  await refreshData();
}

// ── 详情（列表行已包含详情全部字段，直接打开，避免重复请求） ──
const detailVisible = ref(false);
const detailItem = ref<PerfIndexItem | null>(null);

function openDetail(row: PerfIndexItem) {
  detailItem.value = row;
  detailVisible.value = true;
}

/** AI 查重结果里的“查看原指标”：按 ID 取详情后复用现有抽屉。 */
async function openAdvisorDetail(id: number) {
  const response = await PerfIndexAPI.getIndexDetail(id);
  const item = response.data?.data;
  if (item) openDetail(item);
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

<style scoped>
/* 申请首页：顶部对齐、撑满可用宽度，与其他列表页保持同一版心 */
.request-home {
  width: 100%;
}

.request-head {
  margin-bottom: 18px;
}

.request-title {
  margin: 0;
  font-size: var(--font-size-h2);
  font-weight: 600;
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.request-subtitle {
  margin: 6px 0 0;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

.entry-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 16px;
  align-items: stretch;
}

.entry-card {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: stretch;
  min-height: 168px;
  padding: 20px 24px 18px;
  text-align: left;
  cursor: pointer;
  background: var(--default-box-color);
  border: 1px solid var(--fa-card-border);
  border-radius: calc(var(--custom-radius) + 2px);
  transition:
    border-color 0.2s ease,
    box-shadow 0.2s ease,
    background-color 0.2s ease;
}

.entry-card:hover,
.entry-card:focus-visible {
  outline: none;
  border-color: var(--el-color-primary);
  box-shadow: 0 4px 14px rgb(0 0 0 / 6%);
}

.entry-card:active {
  background: var(--el-fill-color-light);
}

.entry-head {
  display: flex;
  gap: 12px;
  align-items: center;
}

/* 三张卡片共用同一图标尺寸与圆角 */
.entry-icon {
  display: grid;
  flex-shrink: 0;
  place-items: center;
  width: 48px;
  height: 48px;
  font-size: 24px;
  border-radius: 14px;
}

.entry-icon.is-create {
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 12%, transparent);
}

.entry-icon.is-update {
  color: var(--el-color-info);
  background: color-mix(in srgb, var(--el-color-info) 14%, transparent);
}

/* 废弃=停用/归档语义，用警示色而非危险色 */
.entry-icon.is-waste {
  color: var(--el-color-warning);
  background: color-mix(in srgb, var(--el-color-warning) 14%, transparent);
}

.entry-title {
  font-size: var(--font-size-h3);
  font-weight: 600;
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.entry-desc {
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-regular);
}

.entry-desc--sub {
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

.entry-cta {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  padding-top: 14px;
  margin-top: auto;
  font-size: var(--font-size-body);
  color: var(--el-color-primary);
}

.entry-card:hover .entry-cta {
  text-decoration: underline;
}

.entry-hint {
  margin: 8px 0 0;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

/* 查找区：与申请入口同宽 */
.search-block {
  width: 100%;
  margin-top: 16px;
}

.search-title {
  margin: 0 0 10px;
  font-size: var(--font-size-h3);
  font-weight: 600;
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

@media (width <= 1200px) {
  .entry-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 760px) {
  .entry-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .entry-card {
    min-height: 0;
    padding: 16px 18px;
  }
}
</style>
