<!--
  指标管理：指标生命周期管理工作台（新增 / 变更 / 废弃）+ 常驻生效指标列表。
  变更/废弃卡片先选目标指标，也可直接点行内按钮；新增查重与在途拦截由
  PerfIndexChangeDialog 统一处理，废弃走带原因的 PerfIndexWasteDialog。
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
      <!-- 三大操作卡片：全员统一走审批流 -->
      <section class="request-home">
        <ElCard class="fa-card-xs mt-0" :body-style="{ padding: '24px 28px' }">
          <header class="request-head">
            <h2 class="request-title">{{ t("module_perf.index.management.requestTitle") }}</h2>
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
        <div class="search-title">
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
      </div>

      <!-- 常驻列表：指标库当前生效指标，选中即可发起变更或废弃 -->
      <ElCard class="fa-table-card">
        <FaTableHeader
          v-model:columns="columnChecks"
          :loading="loading"
          layout="refresh,size,columns"
          @refresh="refreshData"
        >
          <template #left>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.index.management.resultTotal", { total: pagination.total }) }}
            </span>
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
        >
          <!-- 名称与定义合并一列（1207 评审原型口径） -->
          <template #name="{ row }">
            <div class="flex min-w-0 flex-col">
              <span class="truncate font-medium">{{ row.name || "—" }}</span>
              <span class="truncate text-xs text-(--el-text-color-secondary)">
                {{ row.definition || "—" }}
              </span>
            </div>
          </template>
        </FaTable>
      </ElCard>
    </template>

    <PerfIndexChangeDialog ref="editorRef" @saved="handleSaved" @view-index="openAdvisorDetail" />
    <PerfIndexDetailDrawer
      v-model="detailVisible"
      :item="detailItem"
      @view-index="openAdvisorDetail"
    />
    <PerfIndexPickerDialog v-model="pickerVisible" :mode="pickerMode" @select="handlePicked" />
    <PerfIndexWasteDialog v-model="wasteVisible" :item="wasteItem" @submitted="refreshData" />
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
import PerfIndexPickerDialog from "../components/index-picker-dialog.vue";
import PerfIndexWasteDialog from "../components/index-waste-dialog.vue";
import { useIndexFieldLabels } from "../components/index-labels";
import { useActivationRefresh } from "../components/use-activation-refresh";
import { useIndexMeta } from "../components/use-index-meta";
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

const { t } = useI18n();
const { hasAuth } = useAuth();
const labels = useIndexFieldLabels();
const { error: metaError, typeFilterOptions, reload: reloadMeta } = useIndexMeta();

interface IndexSearchForm {
  keyword?: string;
  index_type?: string;
}

function emptySearchForm(): IndexSearchForm {
  return { keyword: undefined, index_type: undefined };
}

const searchForm = ref<IndexSearchForm>(emptySearchForm());
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};
/** 卡片进入时先选目标生效指标（1207 评审原型口径） */
const pickerVisible = ref(false);
const pickerMode = ref<"update" | "waste">("update");

function openPicker(mode: "update" | "waste") {
  pickerMode.value = mode;
  pickerVisible.value = true;
}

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
    label: labels.value.keyword,
    key: "keyword",
    type: "input",
    placeholder: labels.value.keywordPlaceholder,
    clearable: true,
    span: 8,
  },
]);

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
      run: () => openPicker("update"),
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
      run: () => openPicker("waste"),
    },
  ].filter((entry) => hasAuth(entry.perm))
);

/** 选择弹窗回调：变更直接带入申请弹窗，废弃打开原因弹窗 */
async function handlePicked(row: PerfIndexItem) {
  if (pickerMode.value === "update") await openEdit(row);
  else openWaste(row);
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
      run: () => openWaste(row),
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
    // 常驻生效指标列表：与「指标库」同一口径，固定过滤 status=0
    apiParams: { page_no: 1, page_size: 20, status: 0 },
    immediate: true,
    columnsFactory: resolveStatusColumns<PerfIndexItem>(() => [
      {
        prop: "code",
        label: labels.value.code,
        width: 110,
        formatter: (row: PerfIndexItem) => row.code || "—",
      },
      {
        // 名称与定义合并展示（页面 #name 插槽渲染两行）
        prop: "name",
        label: t("module_perf.index.labels.nameWithDefinition"),
        minWidth: 240,
        useSlot: true,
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
        formatter: (row: PerfIndexItem) => row.attribute || labels.value.attributePlaceholder,
      },
      {
        prop: "depts",
        label: labels.value.recommendedDepts,
        minWidth: 140,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) => row.depts || "—",
      },
      {
        prop: "source_dept_name",
        label: labels.value.sourceDept,
        width: 130,
        showOverflowTooltip: true,
        formatter: (row: PerfIndexItem) => row.source_dept_name || "—",
      },
      {
        prop: "version",
        label: labels.value.version,
        width: 80,
        formatter: (row: PerfIndexItem) => `v${row.version ?? 1}.0`,
      },
      {
        prop: "usage_count",
        label: labels.value.usageCount,
        width: 90,
        align: "right",
        formatter: (row: PerfIndexItem) => String(row.usage_count ?? 0),
      },
      {
        prop: "creator_name",
        label: t("module_perf.index.common.creator"),
        width: 110,
        formatter: (row: PerfIndexItem) => row.creator_name || "—",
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
  });
  await getData();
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

const wasteVisible = ref(false);
const wasteItem = ref<PerfIndexItem | null>(null);

function openWaste(row: PerfIndexItem) {
  if (row.status === 1) return;
  wasteItem.value = row;
  wasteVisible.value = true;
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
