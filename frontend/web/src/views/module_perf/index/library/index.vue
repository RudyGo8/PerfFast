<!--
  指标库：全公司生效指标总台账（FaTableV2 紧凑表格；操作列固定在右侧）。
  默认只展示生效指标，勾选「包含已废弃指标」后一并展示；筛选口径与后端列表/导出共用。
  有权限的用户可直接发起新增、变更、废弃申请（进入同一审批流），只读用户只保留详情。
-->
<template>
  <div class="fa-full-height library-page">
    <FaCard v-if="pageError" class="mt-0">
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
    </FaCard>

    <template v-else>
      <FaSearchBar
        v-show="showSearchBar"
        ref="searchBarRef"
        v-model="searchForm"
        class="mb-3 shrink-0"
        :items="searchItems"
        :span="4"
        :rules="searchBarRules"
        :is-expand="false"
        :show-expand="false"
        :show-reset="false"
        :show-search="true"
        :disabled-search="false"
        @search="handleSearchBarSearch"
      >
        <template #actions>
          <ElButton v-hasPerm="'module_perf:index:query'" :icon="FirstAidKit" @click="openBatch()">
            {{ t("module_perf.index.ai.batchButton") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:index:export'"
            :icon="Download"
            :loading="exporting"
            @click="handleExport"
          >
            {{ t("module_perf.index.library.export") }}
          </ElButton>
        </template>
      </FaSearchBar>

      <div class="library-kpis shrink-0">
        <FaStatsCard
          v-for="card in kpiCards"
          :key="card.key"
          layout="kpi"
          compact
          clickable
          class="library-kpi"
          :class="{ 'is-selected': card.selected }"
          :tone="card.tone"
          :title="card.label"
          :value="card.value"
          :description="card.caption"
          :icon="card.icon"
          @activate="selectType(card.type)"
        />
      </div>

      <FaCard class="fa-table-card" style="margin-top: 0">
        <FaTableHeader
          v-model:showSearchBar="showSearchBar"
          layout="search,refresh,fullscreen"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ t("module_perf.index.library.total", { total: pagination.total }) }}
            </span>
          </template>
          <template #right>
            <ElButton
              v-hasPerm="'module_perf:index:add'"
              type="primary"
              :icon="Plus"
              @click="goCreate"
            >
              {{ t("module_perf.index.library.create") }}
            </ElButton>
          </template>
        </FaTableHeader>

        <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-2">
          <div class="flex items-center justify-between gap-2">
            <span class="text-xs">{{ labels.metaLoadFailed }}</span>
            <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
          </div>
        </ElAlert>

        <div ref="tableBoxRef" v-loading="loading" class="relative min-h-0 flex-1 overflow-hidden">
          <FaTableV2
            :columns="v2Columns"
            :data="data"
            :width="tableWidth"
            :height="tableHeight"
            :row-height="44"
            :header-height="40"
            :fixed="true"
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
            layout="sizes, prev, pager, next"
            @pagination="handlePageChange"
          />
        </div>
      </FaCard>
    </template>

    <!-- 弹窗与抽屉首次打开时才挂载并加载，不进入首屏分包 -->
    <PerfIndexChangeDialog
      v-if="editorMounted"
      ref="editorRef"
      @saved="handleSaved"
      @view-index="openAdvisorDetail"
    />
    <PerfIndexDetailDrawer
      v-if="detailMounted"
      v-model="detailVisible"
      :item="detailItem"
      @view-index="openAdvisorDetail"
    />
    <PerfIndexHealthBatchDialog v-if="batchMounted" v-model="batchVisible" />
    <PerfIndexWasteDialog
      v-if="wasteMounted"
      v-model="wasteVisible"
      :item="wasteItem"
      @submitted="refreshData"
    />
  </div>
</template>

<script setup lang="ts">
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
defineOptions({
  name: "ModulePerfIndexLibrary",
  inheritAttrs: false,
});

import { useElementSize } from "@vueuse/core";
import PerfIndexAPI, { type PerfIndexAttribute, type PerfIndexItem } from "@/api/module_perf/index";
/** 弹窗与抽屉按需加载：首次打开时才挂载，不随列表首屏加载 */
const PerfIndexChangeDialog = defineAsyncComponent(
  () => import("../components/index-change-dialog.vue")
);
const PerfIndexDetailDrawer = defineAsyncComponent(
  () => import("../components/index-detail-drawer.vue")
);
const PerfIndexHealthBatchDialog = defineAsyncComponent(
  () => import("../components/index-health-batch-dialog.vue")
);
const PerfIndexWasteDialog = defineAsyncComponent(
  () => import("../components/index-waste-dialog.vue")
);
import { useIndexFieldLabels } from "../components/index-labels";
import { useActivationRefresh } from "../components/use-activation-refresh";
import { useIndexMeta } from "../components/use-index-meta";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaTableV2 from "@/components/tables/fa-table-v2/index.vue";
import FaPagination from "@/components/tables/fa-pagination/index.vue";
import { checkPerm } from "@/utils/checkPerm";
import download from "@/utils/download";
import { type TableError } from "@utils";
import { measureTextWidth, tableMeasureFont } from "@/utils/table/textMeasure";
import { Download, FirstAidKit, Plus } from "@element-plus/icons-vue";
import { ElAlert, ElButton, ElEmpty, ElMessage, ElResult, ElTag } from "element-plus";
import { h } from "vue";
import { useAgentBusinessContext } from "@/components/ai-agent/context";

const { t } = useI18n();
const router = useRouter();
const labels = useIndexFieldLabels();
/** 表格高度跟随卡片内的实际剩余空间，避免用窗口高度估算导致底部留白或压到分页 */
const tableBoxRef = ref<HTMLElement>();
const { height: tableBoxHeight, width: tableBoxWidth } = useElementSize(tableBoxRef);
const tableHeight = computed(() => `${Math.max(320, Math.round(tableBoxHeight.value))}px`);

const {
  meta,
  error: metaError,
  typeOptions,
  attributeOptions,
  deptOptions,
  load: loadMeta,
  reload: reloadMeta,
} = useIndexMeta();

onMounted(() => void loadMeta());

/** 「未设默认」不是库内属性值，用哨兵值在筛选项里与「未选择」区分 */
const ATTRIBUTE_UNSET = "__unset__";

const attributeFilterOptions = computed(() => [
  ...attributeOptions.value,
  { label: t("module_perf.index.library.attributeUnset"), value: ATTRIBUTE_UNSET },
]);

interface LibrarySearchForm {
  keyword?: string;
  index_type?: string;
  /** 指标属性；「未设默认」用哨兵值区分「未选择」 */
  attribute?: PerfIndexAttribute | typeof ATTRIBUTE_UNSET;
  dept_id?: number;
  source_dept_id?: number;
  include_deprecated?: boolean;
}

function emptySearchForm(): LibrarySearchForm {
  return {
    keyword: undefined,
    index_type: undefined,
    attribute: undefined,
    dept_id: undefined,
    source_dept_id: undefined,
    include_deprecated: false,
  };
}

const searchForm = ref<LibrarySearchForm>(emptySearchForm());

useAgentBusinessContext(() => ({
  dept_id: searchForm.value.dept_id,
  entity: searchForm.value.keyword || undefined,
  filters: Object.fromEntries(
    Object.entries(searchForm.value)
      .filter(([, value]) => value !== undefined && value !== "" && value !== false)
      .map(([key, value]) => [key, String(value)])
  ),
}));
const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

/** 筛选项：四个下拉 + 关键词 + 「包含已废弃指标」 */
const searchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_perf.index.common.indexType"),
    key: "index_type",
    type: "select",
    span: 3,
    props: {
      placeholder: t("module_perf.index.library.filterType"),
      options: typeOptions.value,
      clearable: true,
    },
  },
  {
    label: t("module_perf.contractTarget.col.attribute"),
    key: "attribute",
    type: "select",
    span: 3,
    props: {
      placeholder: t("module_perf.index.library.filterAttribute"),
      options: attributeFilterOptions.value,
      clearable: true,
    },
  },
  {
    label: t("module_perf.index.library.filterDeptLabel"),
    key: "dept_id",
    type: "select",
    span: 3,
    props: {
      placeholder: t("module_perf.index.library.filterDept"),
      options: deptOptions.value,
      clearable: true,
      filterable: true,
    },
  },
  {
    label: t("module_perf.index.library.filterSourceLabel"),
    key: "source_dept_id",
    type: "select",
    span: 3,
    props: {
      placeholder: t("module_perf.index.library.filterSource"),
      options: deptOptions.value,
      clearable: true,
      filterable: true,
    },
  },
  {
    label: t("table.searchBar.keyword"),
    key: "keyword",
    type: "input",
    span: 8,
    props: {
      placeholder: t("module_perf.index.library.searchPlaceholder"),
      clearable: true,
    },
  },
  {
    label: "",
    key: "include_deprecated",
    type: "checkbox",
    span: 4,
    // ElCheckbox 的 label 是勾选值，文字要走默认插槽
    slots: { default: () => t("module_perf.index.library.includeDeprecated") },
  },
]);

/** useTable 的 error 只做内部状态，页面错误提示通过 onError 钩子收集 */
const pageError = ref<TableError | null>(null);

const {
  data,
  loading,
  pagination,
  searchParams,
  replaceSearchParams,
  getData,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshUpdate,
} = useTable({
  core: {
    apiFn: PerfIndexAPI.listIndex,
    // 台账默认只看生效指标
    apiParams: { page_no: 1, page_size: 20, status: 0 },
    immediate: true,
  },
  hooks: {
    onSuccess: () => {
      pageError.value = null;
    },
    onError: (err) => (pageError.value = err),
  },
});

useActivationRefresh(refreshData);

/**
 * 指标类型：label 是后端固定枚举，表格沿用指标类型标签语义色。
 * 顺序与后端一致（战略 / 财务 / 业务 / 团队管理）。
 * tone 是统计卡的统一配色变体，表格标签色沿用 color。
 */
const INDEX_TYPES = [
  {
    label: "战略指标",
    labelKey: "module_perf.contractTarget.group.strategy",
    color: "--library-strategy",
    tone: "emphasis",
    icon: "ri:flag-2-line",
  },
  {
    label: "财务指标",
    labelKey: "module_perf.contractTarget.group.finance",
    color: "--library-finance",
    tone: "success",
    icon: "ri:money-cny-circle-line",
  },
  {
    label: "业务指标",
    labelKey: "module_perf.contractTarget.group.business",
    color: "--library-blue",
    tone: "primary",
    icon: "ri:briefcase-3-line",
  },
  {
    label: "团队管理指标",
    labelKey: "module_perf.contractTarget.group.team",
    color: "--library-team",
    tone: "warning",
    icon: "ri:team-line",
  },
] as const;

/** 分类计数取全库生效数据，不随筛选变化，保证点某类时其他类仍显示全库口径。 */
const typeStats = computed(() => {
  const counts = new Map(meta.value.types.map((item) => [item.label, item.count]));
  return INDEX_TYPES.map((item) => ({
    key: item.label,
    label: t(item.labelKey),
    value: counts.get(item.label) ?? 0,
  }));
});

/** 五张 KPI 卡：全库总数 + 四类分类数，点击联动表格的类型筛选。 */
const kpiCards = computed(() => {
  const total = meta.value.types.length
    ? typeStats.value.reduce((sum, item) => sum + item.value, 0)
    : null;
  const selected = searchForm.value.index_type ?? undefined;
  const percent = (value: number) =>
    total ? `${((value / total) * 100).toFixed(2).replace(/\.00$/, "")}%` : "0%";
  return [
    {
      key: "total",
      type: undefined,
      label: t("module_perf.index.library.kpiTotalLabel"),
      value: total,
      caption: t("module_perf.index.library.kpiTotalCaption"),
      icon: "ri:stack-line",
      tone: undefined,
      selected: !selected,
    },
    ...typeStats.value.map((item, index) => {
      const type = INDEX_TYPES[index];
      return {
        key: item.key,
        type: item.key as string | undefined,
        label: item.label,
        value: item.value,
        caption: percent(item.value),
        icon: type?.icon ?? "ri:stack-line",
        tone: type?.tone,
        selected: selected === item.key,
      };
    }),
  ];
});

/** 点分类卡写入类型筛选，点总数卡清空类型筛选，都按搜索栏同一路径刷新。 */
function selectType(type?: string) {
  if ((searchForm.value.index_type ?? undefined) === type) return;
  searchForm.value.index_type = type;
  void handleSearchBarSearch(searchForm.value);
}

async function handleSearchBarSearch(params: LibrarySearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    keyword: params.keyword?.trim() || undefined,
    index_type: params.index_type,
    attribute: params.attribute === ATTRIBUTE_UNSET ? undefined : params.attribute,
    attribute_unset: params.attribute === ATTRIBUTE_UNSET,
    dept_id: params.dept_id,
    source_dept_id: params.source_dept_id,
    status: params.include_deprecated === true ? undefined : 0,
  });
  await getData();
}

// 勾选「包含已废弃指标」立即生效，不必再点查询
watch(
  () => searchForm.value.include_deprecated,
  () => void handleSearchBarSearch(searchForm.value)
);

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
const batchVisible = ref(false);
const detailMounted = ref(false);
const batchMounted = ref(false);

function openDetail(row: PerfIndexItem) {
  detailItem.value = row;
  detailMounted.value = true;
  detailVisible.value = true;
}

function openBatch() {
  batchMounted.value = true;
  batchVisible.value = true;
}

/** AI 查重结果里的“查看原指标”：按 ID 取详情后复用现有抽屉。 */
async function openAdvisorDetail(id: number) {
  const response = await PerfIndexAPI.getIndexDetail(id);
  const item = response.data?.data;
  if (item) openDetail(item);
}

// ── 导出台账（按当前筛选条件） ──
const exporting = ref(false);

async function handleExport() {
  exporting.value = true;
  try {
    const res = await PerfIndexAPI.exportIndex({ ...searchParams });
    const stamp = new Date().toISOString().slice(0, 19).replace(/[-:T]/g, "");
    download.saveAs(new Blob([res.data]), t("module_perf.index.library.exportFileName", { stamp }));
    ElMessage.success(t("module_perf.index.library.exportSuccess"));
  } catch {
    ElMessage.error(t("module_perf.index.library.exportFailed"));
  } finally {
    exporting.value = false;
  }
}

// ── 新增 / 变更 / 废弃：与「指标管理」共用同一套申请与审批流 ──
const editorMounted = ref(false);
const editorRef = ref<{ openEdit: (row: PerfIndexItem) => unknown } | null>(null);
const pendingEditRow = ref<PerfIndexItem | null>(null);
const wasteMounted = ref(false);
const wasteVisible = ref(false);
const wasteItem = ref<PerfIndexItem | null>(null);

/** 新增指标统一从「指标管理」发起（1207 评审口径），本页只做跳转 */
function goCreate() {
  void router.push("/index/management");
}

async function openEdit(row: PerfIndexItem) {
  if (row.status === 1) return;
  if (!editorRef.value) {
    // 首次打开或仍在加载：先挂载，组件就绪后由下方监听打开
    pendingEditRow.value = row;
    editorMounted.value = true;
    return;
  }
  await editorRef.value.openEdit(row);
}

watch(editorRef, (editor) => {
  if (!editor || !pendingEditRow.value) return;
  const row = pendingEditRow.value;
  pendingEditRow.value = null;
  void editor.openEdit(row);
});

function handleWaste(row: PerfIndexItem) {
  if (row.status === 1) return;
  wasteItem.value = row;
  wasteMounted.value = true;
  wasteVisible.value = true;
}

async function handleSaved() {
  await refreshUpdate();
}

interface RowAction {
  key: string;
  label: string;
  type: "primary" | "warning" | "danger";
  perm: string;
  run: () => void;
}

function rowActions(row: PerfIndexItem): RowAction[] {
  const detail: RowAction = {
    key: "detail",
    label: t("module_perf.index.common.detail"),
    type: "primary",
    perm: "module_perf:index:query",
    run: () => openDetail(row),
  };
  // 已废弃指标行只保留详情：不再发起变更/废弃申请（1207 评审口径）
  if (row.status === 1) return [detail];
  return [
    detail,
    {
      key: "edit",
      label: t("module_perf.index.library.applyChange"),
      type: "warning",
      perm: "module_perf:index:edit",
      run: () => void openEdit(row),
    },
    {
      key: "waste",
      label: t("module_perf.index.library.applyWaste"),
      type: "danger",
      perm: "module_perf:index:delete",
      run: () => void handleWaste(row),
    },
  ];
}

/** 操作列：按权限裁剪，只读身份只剩「详情」 */
function renderActions(row: PerfIndexItem) {
  const actions = rowActions(row).filter((action) => checkPerm(action.perm));
  if (!actions.length) return h("span", { class: "text-g-400" }, "—");
  return h(
    "div",
    { class: "inline-flex items-center gap-3" },
    actions.map((action) =>
      h(
        ElButton,
        {
          link: true,
          type: action.type,
          style: action.key === "detail" ? DETAIL_LINK_STYLE : undefined,
          onClick: action.run,
        },
        () => action.label
      )
    )
  );
}

// ── 语义化标签：类型 / 属性 / 版本 / 状态统一用 ElTag ──
const TYPE_TAG_COLOR: Record<string, string> = Object.fromEntries(
  INDEX_TYPES.map((item) => [item.label, item.color])
);

/** 「详情」用蓝色链接，与橙色的申请变更、红色的申请废弃区分开（主题主色本身是红色） */
const DETAIL_LINK_STYLE = {
  "--el-button-text-color": "var(--library-blue)",
  "--el-button-hover-text-color": "var(--library-blue)",
  "--el-button-active-text-color": "var(--library-blue)",
};

/** 同一套底色与描边公式，只换语义色；色值定义在样式块的 CSS 变量里，深浅主题自适应 */
function tagStyle(colorVar: string) {
  return {
    color: `var(${colorVar})`,
    backgroundColor: `color-mix(in srgb, var(${colorVar}) 12%, transparent)`,
    borderColor: `color-mix(in srgb, var(${colorVar}) 28%, transparent)`,
  };
}

function renderTypeTag(indexType?: string | null) {
  const colorVar = indexType ? TYPE_TAG_COLOR[indexType] : undefined;
  return h(
    ElTag,
    colorVar ? { size: "small", style: tagStyle(colorVar) } : { size: "small", type: "info" },
    () => indexType || "—"
  );
}

function renderAttributeTag(attribute?: string | null) {
  return h(
    ElTag,
    { size: "small", type: "info" },
    () => attribute || t("module_perf.index.library.attributeUnset")
  );
}

function renderVersionTag(version?: number) {
  return h(ElTag, { size: "small", style: tagStyle("--library-blue") }, () => `v${version ?? 1}.0`);
}

function renderStatusTag(status: PerfIndexItem["status"]) {
  // 已废弃用灰色标签，避免与「申请废弃」的危险色混淆
  return h(ElTag, { size: "small", type: status === 0 ? "success" : "info" }, () =>
    status === 0
      ? t("module_perf.index.library.effective")
      : t("module_perf.index.library.deprecated")
  );
}

/** 定义与计算公式：单行省略，悬浮看全文 */
function renderDefinition(definition?: string | null) {
  if (!definition) return h("span", { class: "text-g-400" }, "—");
  return h(
    FaInfoTip,
    { content: definition, placement: "top", showAfter: 300, popperStyle: { maxWidth: "480px" } },
    () => h("span", { class: "block truncate" }, definition)
  );
}

/** 更新时间：单行展示到分钟，不换行 */
function renderUpdatedTime(updatedTime?: string | null) {
  const text = (updatedTime ?? "").trim();
  return h("span", { class: "whitespace-nowrap" }, text ? text.slice(0, 16) : "—");
}

// ElTableV2 列：:width 由列宽合计推出，保证横向滚动与列头对齐
const baseColumns = computed<any[]>(() => [
  {
    key: "code",
    dataKey: "code",
    title: labels.value.code,
    width: 80,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(
        "span",
        {
          class:
            "inline-block rounded px-1.5 py-0.5 font-mono text-xs leading-5 whitespace-nowrap text-(--el-text-color-regular) bg-(--el-fill-color-light)",
        },
        rowData.code || "—"
      ),
  },
  {
    key: "name",
    dataKey: "name",
    title: t("module_perf.index.common.name"),
    width: 160,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(
        ElButton,
        {
          link: true,
          type: "primary",
          class: "h-auto! max-w-full p-0! text-left",
          title: rowData.name ?? "",
          onClick: () => openDetail(rowData),
        },
        () => h("span", { class: "block truncate" }, rowData.name || "—")
      ),
  },
  {
    key: "definition",
    dataKey: "definition",
    title: t("module_perf.index.library.colDefinition"),
    width: 140,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => renderDefinition(rowData.definition),
  },
  {
    key: "index_type",
    dataKey: "index_type",
    title: t("module_perf.index.common.indexType"),
    width: 92,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => renderTypeTag(rowData.index_type),
  },
  {
    key: "attribute",
    dataKey: "attribute",
    title: labels.value.attribute,
    width: 88,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      renderAttributeTag(rowData.attribute),
  },
  {
    key: "depts",
    dataKey: "depts",
    title: labels.value.recommendedDepts,
    width: 108,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h("div", { class: "flex items-center gap-1 overflow-hidden", title: rowData.depts ?? "" }, [
        h("span", { class: "truncate" }, rowData.depts || "—"),
        rowData.depts_truncated
          ? h(ElTag, { size: "small", type: "warning", effect: "plain" }, () =>
              t("module_perf.index.common.deptsTruncated")
            )
          : null,
      ]),
  },
  {
    key: "source_dept_name",
    dataKey: "source_dept_name",
    title: labels.value.sourceDept,
    width: 92,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      h(
        "span",
        { class: "truncate", title: rowData.source_dept_name ?? "" },
        rowData.source_dept_name || "—"
      ),
  },
  {
    key: "usage_count",
    dataKey: "usage_count",
    title: t("module_perf.index.library.colUsage"),
    width: 60,
    align: "right",
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => rowData.usage_count ?? 0,
  },
  {
    key: "status",
    dataKey: "status",
    title: t("module_perf.index.common.status"),
    width: 68,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => renderStatusTag(rowData.status),
  },
  {
    key: "updated_time",
    dataKey: "updated_time",
    title: t("module_perf.index.common.updatedTime"),
    width: 120,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) =>
      renderUpdatedTime(rowData.updated_time),
  },
  {
    key: "creator_name",
    dataKey: "creator_name",
    title: t("module_perf.index.common.creator"),
    width: 72,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => rowData.creator_name || "—",
  },
  {
    key: "version",
    dataKey: "version",
    title: labels.value.version,
    width: 60,
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => renderVersionTag(rowData.version),
  },
  {
    key: "operation",
    title: t("module_perf.index.common.operation"),
    width: 208,
    align: "center",
    // 固定在右侧：宽表横向滚动时仍可直接操作
    fixed: "right",
    cellRenderer: ({ rowData }: { rowData: PerfIndexItem }) => renderActions(rowData),
  },
]);

/**
 * ElTableV2 的 width 是可视宽度：固定列按它贴在右侧，列内容超出部分在主表内横向滚动。
 * 列宽按内容测算（表头 + 首屏单元格文本，含标签/编号 chip 的内边距），
 * 富余宽度在各列上限内均摊——不再把宽屏空间按 1:2 只塞给名称和定义列。
 */
const CELL_H_PADDING = 16; // .el-table-v2 单元格左右内边距
const TAG_H_PADDING = 14; // ElTag 左右内边距 + 边框
const TAG_COLUMN_KEYS = new Set(["index_type", "attribute", "status", "version"]);
const COLUMN_MAX_WIDTH: Record<string, number> = {
  code: 96,
  name: 300,
  definition: 560,
  index_type: 120,
  attribute: 110,
  depts: 240,
  source_dept_name: 220,
  usage_count: 80,
  status: 90,
  updated_time: 170,
  creator_name: 130,
  version: 80,
  operation: 208,
};
/** 长文本列的软下限：空间不够时先收缩它们，保证短列完整展示 */
const COLUMN_MIN_WIDTH: Record<string, number> = {
  name: 160,
  definition: 240,
};

/** 列在单元格里实际展示的文本，与各 cellRenderer 保持一致 */
function columnCellText(row: PerfIndexItem, key: string): string {
  switch (key) {
    case "code":
      return row.code || "—";
    case "name":
      return row.name || "—";
    case "definition":
      return row.definition || "—";
    case "index_type":
      return row.index_type || "—";
    case "attribute":
      return row.attribute || "—";
    case "depts":
      return row.depts || "—";
    case "source_dept_name":
      return row.source_dept_name || "—";
    case "usage_count":
      return String(row.usage_count ?? 0);
    case "status":
      return row.status === 1
        ? t("module_perf.index.library.deprecated")
        : t("module_perf.index.library.effective");
    case "updated_time":
      return (row.updated_time ?? "").slice(0, 16) || "—";
    case "creator_name":
      return row.creator_name || "—";
    case "version":
      return `v${row.version ?? 1}.0`;
    default:
      return "";
  }
}

const columnNeeds = computed<Record<string, number>>(() => {
  const needs: Record<string, number> = {};
  for (const column of baseColumns.value) {
    const key = String(column.key);
    const max = COLUMN_MAX_WIDTH[key] ?? 200;
    if (key === "operation") {
      needs[key] = Math.min(max, Number(column.width) || max);
      continue;
    }
    let widest = measureTextWidth(String(column.title ?? ""), tableMeasureFont(600));
    const bodyFont = tableMeasureFont(400);
    for (const row of data.value.slice(0, 50)) {
      widest = Math.max(widest, measureTextWidth(columnCellText(row, key), bodyFont));
    }
    const extra = CELL_H_PADDING + (TAG_COLUMN_KEYS.has(key) ? TAG_H_PADDING : 0) + 8;
    const floor = Number(column.width) || 60;
    needs[key] = Math.min(max, Math.max(floor, Math.ceil(widest + extra)));
  }
  return needs;
});

const v2Columns = computed(() => {
  const needs = columnNeeds.value;
  const widths: Record<string, number> = {};
  for (const column of baseColumns.value) {
    const key = String(column.key);
    const need = needs[key] ?? 80;
    const softMin = COLUMN_MIN_WIDTH[key];
    widths[key] = softMin === undefined ? need : Math.min(need, Math.max(softMin, 80));
  }
  const keys = Object.keys(widths).filter((key) => key !== "operation");
  let spare =
    Math.floor(tableBoxWidth.value) - Object.values(widths).reduce((sum, width) => sum + width, 0);

  // 富余先补内容缺口小的列，剩余再给长文本列：短列完整展示，定义列吃剩下的空间
  const unmet = keys
    .filter((key) => (needs[key] ?? 0) > (widths[key] ?? 0))
    .sort((a, b) => (needs[a] ?? 0) - (widths[a] ?? 0) - ((needs[b] ?? 0) - (widths[b] ?? 0)));
  for (const key of unmet) {
    if (spare <= 0) break;
    const gap = (needs[key] ?? 0) - (widths[key] ?? 0);
    const add = Math.min(gap, spare);
    widths[key] = (widths[key] ?? 0) + add;
    spare -= add;
  }

  // 内容需求都满足后仍有富余：均摊到各列（受上限约束），避免右侧留白
  while (spare > 0) {
    const growable = keys.filter((key) => (widths[key] ?? 0) < (COLUMN_MAX_WIDTH[key] ?? 200));
    if (!growable.length) break;
    const step = Math.max(1, Math.floor(spare / growable.length));
    for (const key of growable) {
      if (spare <= 0) break;
      const current = widths[key] ?? 0;
      const add = Math.min(step, (COLUMN_MAX_WIDTH[key] ?? 200) - current, spare);
      widths[key] = current + add;
      spare -= add;
    }
  }
  return baseColumns.value.map((column) => ({
    ...column,
    width: widths[String(column.key)] ?? 80,
  }));
});
const tableWidth = computed(
  () =>
    Math.floor(tableBoxWidth.value) ||
    Object.values(columnNeeds.value).reduce((sum, width) => sum + width, 0)
);
</script>

<style scoped>
.library-page {
  /* 正文 14px；表格字号在下方单独收窄 */
  font-size: var(--font-size-body);

  /* 五个筛选字段收窄，让「批量诊断 / 导出台账 / 查询」与筛选保持同一行 */
  --fa-filter-control-width: clamp(150px, 8vw, 170px);
  --fa-filter-field-gap: 10px;

  /* 指标类型标签色（战略紫 / 财务绿 / 业务蓝 / 团队橙）+ 图标芯片浅底，深浅主题各取一档 */
  --library-strategy: #8b5cf6;
  --library-strategy-soft: #f3e8ff;
  --library-finance: #059669;
  --library-finance-soft: #e6f4f1;
  --library-blue: #3978f6;
  --library-blue-soft: #edf2ff;
  --library-team: #ea8500;
  --library-team-soft: #fff4e5;
}

html.dark .library-page {
  --library-strategy: #a78bfa;
  --library-strategy-soft: color-mix(in srgb, #a78bfa 16%, transparent);
  --library-finance: #34d399;
  --library-finance-soft: color-mix(in srgb, #34d399 16%, transparent);
  --library-blue: #60a5fa;
  --library-blue-soft: color-mix(in srgb, #60a5fa 16%, transparent);
  --library-team: #fbbf24;
  --library-team-soft: color-mix(in srgb, #fbbf24 16%, transparent);
}

/* 顶部五张 KPI 卡：等宽等高，点击联动下方类型筛选 */
.library-kpis {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  margin-bottom: var(--fa-card-gap);
}

.library-kpi {
  transition: border-color 0.15s ease;
}

/* 悬停与选中描边跟随卡片强调色，保证状态可分辨 */
.library-kpi:hover {
  border-color: color-mix(in srgb, var(--fa-stat-tone) 45%, var(--fa-card-border)) !important;
}

.library-kpi.is-selected {
  border-color: var(--fa-stat-tone) !important;
}

@media (width < 1280px) {
  .library-kpis {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
}

@media (width < 760px) {
  .library-kpis {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width < 480px) {
  .library-kpis {
    grid-template-columns: minmax(0, 1fr);
  }
}

/* 表头与正文排版统一由全局 .el-table-v2 规则提供，这里只让行内按钮继承正文字号 */
.library-page :deep(.el-table-v2__row-cell .el-button) {
  font-size: inherit;
}
</style>
