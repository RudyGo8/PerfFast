<!--
  战略与策略管理（P4 1211 文档）：公司战略 / 一级策略 / 二级策略三张强关联主表的统一维护中心。
  顶部年度切换与导入 / 克隆 / 同步操作栏 + 四维统计卡 + 左侧三层战略树 + 右侧三张独立列表格。
  历史归档年度（早于当前考核年度）只读；增删改、导入、克隆与同步仅对系统管理员与战略管理角色开放。
-->
<template>
  <div class="strategy-management strategy-page fa-full-height">
    <!-- 顶部年度状态与主操作（按 1215 口径去掉页头标题与说明） -->
    <div
      v-if="year || canWrite || checkPerm('module_perf:review:query')"
      class="management-head shrink-0"
    >
      <span v-if="year" class="management-head__badge">
        {{ archived ? label("yearArchived", { year }) : label("yearCurrent", { year }) }}
      </span>
      <div
        v-if="canWrite || checkPerm('module_perf:review:query')"
        class="management-head__actions"
      >
        <ElButton
          v-if="checkPerm('module_perf:review:query')"
          class="ai-btn"
          :title="t('module_perf.insightAi.strategyHint')"
          @click="insightVisible = true"
        >
          <span class="ai-btn__avatar"
            ><AgentAvatar :state="assistantPanel?.avatarState" scene="strategy"
          /></span>
          <span>{{ t("module_perf.insightAi.open") }}</span>
        </ElButton>
        <template v-if="canWrite">
          <ElButton type="primary" :icon="Upload" @click="importVisible = true">{{
            label("import")
          }}</ElButton>
          <ElButton :icon="CopyDocument" @click="openClone">{{ label("clone") }}</ElButton>
          <ElButton type="success" :icon="Lightning" @click="syncVisible = true">
            {{ label("sync") }}
          </ElButton>
        </template>
      </div>
    </div>

    <ElAlert
      v-if="archived"
      class="shrink-0"
      type="warning"
      :title="label('archivedBanner', { year })"
      :closable="false"
      show-icon
    />

    <FaCard v-if="error">
      <ElResult icon="error" :title="label('errorTitle')" :sub-title="error">
        <template #extra>
          <ElButton type="primary" @click="reload">{{ label("retry") }}</ElButton>
        </template>
      </ElResult>
    </FaCard>

    <template v-else>
      <section class="stats-grid">
        <FaStatsCard
          v-for="card in cards"
          :key="card.key"
          compact
          :title="card.label"
          :value="card.value"
          :tip="card.key === 'sync' ? undefined : card.meta"
          :description="card.key === 'sync' ? card.meta : undefined"
          :tone="card.tone"
        />
      </section>

      <div class="manage-body">
        <FaCard compact class="tree-card">
          <FaSearchBar
            bare
            :items="[{ key: 'period', label: t('module_perf.strategy.map.year') }]"
            :show-search="false"
            :show-reset="false"
            :show-expand="false"
          >
            <template #period>
              <ElSelect
                v-model="period"
                class="min-w-0"
                :placeholder="label('yearPlaceholder')"
                @change="onPeriodChange"
              >
                <ElOption
                  v-for="item in options?.periods ?? []"
                  :key="item"
                  :value="item"
                  :label="periodLabel(item)"
                />
              </ElSelect>
            </template>
          </FaSearchBar>
          <span class="tree-label">{{ label("treeTitle") }}</span>
          <ElTree
            :data="treeOptions"
            node-key="key"
            default-expand-all
            highlight-current
            :current-node-key="selectionKey"
            :props="{ children: 'children', label: 'label' }"
            @node-click="onTreeClick"
            ><template #default="{ data: item }"
              ><span class="tree-item" :title="item.label"
                ><FaSvgIcon
                  :icon="
                    item.level === 'root'
                      ? 'ri:folder-3-line'
                      : item.level === 'theme'
                        ? 'ri:focus-2-line'
                        : 'ri:corner-down-right-line'
                  "
                /><span>{{ item.label }}</span
                ><small v-if="item.children">{{ item.children.length }}</small></span
              ></template
            ></ElTree
          >
        </FaCard>

        <FaCard class="fa-table-card table-card">
          <FaTableHeader
            class="manage-table-header"
            layout="refresh"
            :loading="loading"
            @refresh="reload"
          >
            <template #left>
              <ElTabs v-model="activeTab" class="manage-tabs">
                <ElTabPane v-for="tab in tabs" :key="tab.name" :name="tab.name">
                  <template #label>
                    <span class="flex items-center gap-2">
                      {{ tab.label }}
                      <ElTag size="small" effect="plain" round>{{ tab.count }}</ElTag>
                    </span>
                  </template>
                </ElTabPane>
              </ElTabs>
            </template>
            <template #right>
              <ElButton v-if="canWrite" type="primary" :icon="Plus" @click="openCreate">{{
                createLabel
              }}</ElButton>
            </template>
          </FaTableHeader>
          <div class="tab-hint">
            <FaInfoTip :content="tabHint" />
            <ElButton
              link
              type="primary"
              @click="showFilters = !showFilters"
              :aria-expanded="showFilters"
              :icon="Search"
              >{{ label("filters") }}</ElButton
            >
          </div>
          <div v-show="showFilters" class="mt-2">
            <FaSearchBar bare :items="searchItems" :show-search="false" @reset="resetFilters">
              <template #keyword>
                <ElInput
                  v-model="keyword"
                  :placeholder="label('keywordPlaceholder')"
                  clearable
                  :prefix-icon="Search"
                />
              </template>
              <template #owner>
                <ElSelect
                  v-model="owner"
                  :placeholder="label('ownerPlaceholder')"
                  clearable
                  filterable
                  @change="reload"
                >
                  <ElOption
                    v-for="item in options?.level1_owners ?? []"
                    :key="item"
                    :value="item"
                    :label="item"
                  />
                </ElSelect>
              </template>
              <template #dept>
                <ElSelect
                  v-model="dept"
                  :placeholder="label('deptPlaceholder')"
                  clearable
                  filterable
                  @change="reload"
                >
                  <ElOption
                    v-for="item in deptFilterOptions"
                    :key="item"
                    :value="item"
                    :label="item"
                  />
                </ElSelect>
              </template>
              <template #include_inactive>
                <ElCheckbox v-model="includeInactive" @change="reload">
                  {{ label("includeInactive") }}
                </ElCheckbox>
              </template>
            </FaSearchBar>
          </div>
          <FaTable
            v-if="activeTab === 'theme'"
            :loading="loading"
            row-key="key"
            :data="strategyRows"
            :columns="strategyColumns"
            :empty-text="emptyText"
            disable-row-drag
          />
          <FaTable
            v-else-if="activeTab === 'l1'"
            :loading="loading"
            row-key="key"
            :data="level1Rows"
            :columns="level1Columns"
            :empty-text="emptyText"
            disable-row-drag
          />
          <FaTable
            v-else
            :loading="loading"
            row-key="key"
            :data="level2Rows"
            :columns="level2Columns"
            :empty-text="emptyText"
            disable-row-drag
          >
            <template #synced_periods="{ row }">
              <ElTag v-if="!row.synced_periods.length" size="small" type="warning" effect="plain">
                {{ label("syncPending") }}
              </ElTag>
              <ElTag
                v-else
                size="small"
                :type="row.synced_periods.length > 1 ? 'success' : 'primary'"
                effect="light"
              >
                {{
                  row.synced_periods.length > 1
                    ? label("syncBoth", { periods: row.synced_periods.join(" & ") })
                    : label("syncOne", { period: row.synced_periods[0] })
                }}
              </ElTag>
            </template>
          </FaTable>
        </FaCard>
      </div>
    </template>

    <FaDialog
      v-model="cloneVisible"
      :title="label('cloneTitle')"
      width="520px"
      form-mode="update"
      :confirm-loading="cloneSaving"
      :confirm-text="label('cloneConfirm')"
      @cancel="cloneVisible = false"
      @close="cloneVisible = false"
      @confirm="submitClone"
    >
      <ElForm label-width="120px">
        <ElFormItem :label="label('cloneSource')">
          <ElSelect v-model="cloneSource" class="w-full">
            <ElOption
              v-for="item in options?.periods ?? []"
              :key="item"
              :value="periodYear(item)"
              :label="item"
            />
          </ElSelect>
        </ElFormItem>
        <ElFormItem :label="label('cloneTarget')">
          <ElInputNumber v-model="cloneTarget" :min="2000" :max="9999" :controls="false" />
        </ElFormItem>
      </ElForm>
      <ElAlert
        type="info"
        :title="label('cloneHint', { source: cloneSource, target: cloneTarget })"
        :closable="false"
      />
    </FaDialog>

    <PerfStrategyNodeEditor ref="editorRef" :dept-options="deptOptions" @saved="reload" />

    <PerfStrategyImportDialog v-model="importVisible" :year="year" @imported="reload" />
    <PerfStrategySyncDialog v-model="syncVisible" :year="year" @synced="reload" />

    <PerfInsightAiDrawer ref="assistantPanel" v-model="insightVisible" scene="strategy" />
  </div>
</template>

<script setup lang="ts">
import FaCard from "@/components/cards/fa-card/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import "../strategy.scss";
defineOptions({
  name: "ModulePerfStrategyManagement",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyNode,
  type StrategyDashboardOptions,
} from "@/api/module_perf/strategy";
import FaTable from "@/components/tables/fa-table/index.vue";

import FaDialog from "@/components/modal/fa-dialog/index.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { CopyDocument, Lightning, Plus, Search, Upload } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";
import { h } from "vue";
import { useUserStore } from "@stores";
import { confirmAction } from "@/hooks/core/useConfirm";
import type { ColumnOption } from "@/types/component";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type { TableOperationAction } from "@utils";
import { renderTableOperationCell } from "@utils";
import PerfStrategyNodeEditor from "../components/strategy-node-editor.vue";
import PerfStrategyImportDialog from "./components/strategy-import-dialog.vue";
import PerfStrategySyncDialog from "./components/strategy-sync-dialog.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { checkPerm } from "@/utils/checkPerm";
import { strategyDeptFilterOptions } from "../components/strategy-labels";
import { useAgentBusinessContext } from "@/components/ai-agent/context";
import {
  countRows,
  filterRows,
  flattenTree,
  parseTreeKey,
  scopeLevel1,
  scopeLevel2,
  toTreeOptions,
  type ManageLevel,
  type ManageRow,
  type TreeNodeOption,
  type TreeSelection,
} from "./rows";

type EditorLevel = "strategy" | "level1" | "level2";

const { t } = useI18n();
const userStore = useUserStore();
const label = (key: string, params?: Record<string, unknown>) =>
  t(`module_perf.strategy.management.${key}`, params ?? {});
const searchItems = computed<SearchFormItem[]>(() => [
  { key: "keyword", label: label("keywordLabel") },
  { key: "owner", label: label("colOwner") },
  { key: "dept", label: label("colDept") },
  { key: "include_inactive", label: "" },
]);

/** 系统管理员或战略管理角色；总裁办运营在本页只读 */
const canManage = computed(
  () =>
    userStore.basicInfo.admin_privilege === true ||
    (userStore.basicInfo.roles ?? []).some((role) => role.code === "strategy_admin")
);

const treeNodes = ref<PerfStrategyNode[]>([]);
const options = ref<StrategyDashboardOptions>();
const deptOptions = ref<PerfStrategyDeptOption[]>([]);
const period = ref<string>();
const showFilters = ref(false);
const keyword = ref("");
const owner = ref<string>();
const dept = ref<string>();
const includeInactive = ref(false);
/** 初始即为加载中：首帧直接进入表格骨架，不先渲染空态 */
const loading = ref(true);
const error = ref("");
const activeTab = ref<ManageLevel>("theme");
const selection = ref<TreeSelection>({ type: "all", id: null });
const assistantPanel = ref<InstanceType<typeof PerfInsightAiDrawer> | null>(null);
const insightVisible = ref(false);
const importVisible = ref(false);
const syncVisible = ref(false);
const cloneVisible = ref(false);
const cloneSaving = ref(false);
const cloneSource = ref<number>(new Date().getFullYear());
const cloneTarget = ref<number>(new Date().getFullYear() + 1);
const editorRef = ref<InstanceType<typeof PerfStrategyNodeEditor> | null>(null);
let treeAbort: AbortController | null = null;

const periodYear = (value?: string) => Number.parseInt(value ?? "", 10);
const year = computed(() => {
  const parsed = period.value ? periodYear(period.value) : Number.NaN;
  return Number.isInteger(parsed) ? parsed : null;
});

useAgentBusinessContext(() => ({
  year: year.value ?? undefined,
}));
/** 历史归档年度：早于当前考核周期所在年度 */
const isArchived = (value?: string) => {
  const itemYear = periodYear(value);
  const currentYear = options.value?.current_year;
  return Number.isInteger(itemYear) && currentYear != null && itemYear < currentYear;
};
const archived = computed(() => isArchived(period.value));
const canWrite = computed(() => canManage.value && !archived.value);

const periodLabel = (value: string) =>
  isArchived(value)
    ? label("yearArchived", { year: periodYear(value) })
    : label("yearCurrent", { year: periodYear(value) });

const deptFilterOptions = computed(() => strategyDeptFilterOptions(options.value?.depts));

const tables = computed(() => flattenTree(treeNodes.value));
const strategyRows = computed(() => filterRows(tables.value.strategies, keyword.value));
const level1Rows = computed(() =>
  scopeLevel1(filterRows(tables.value.level1, keyword.value), selection.value)
);
const level2Rows = computed(() =>
  scopeLevel2(filterRows(tables.value.level2, keyword.value), tables.value.level1, selection.value)
);
const counts = computed(() =>
  countRows(
    { strategies: strategyRows.value, level1: level1Rows.value, level2: level2Rows.value },
    year.value
  )
);

const treeOptions = computed(() =>
  toTreeOptions(treeNodes.value, label("treeRoot", { year: year.value ?? "—" }))
);
const selectionKey = computed(() =>
  selection.value.type === "all" ? "all" : `${selection.value.type}:${selection.value.id}`
);

const tabs = computed(() => [
  { name: "theme" as const, label: label("tabStrategy"), count: strategyRows.value.length },
  { name: "l1" as const, label: label("tabL1"), count: level1Rows.value.length },
  { name: "l2" as const, label: label("tabL2"), count: level2Rows.value.length },
]);
const tabHint = computed(() =>
  label(
    activeTab.value === "theme" ? "hintStrategy" : activeTab.value === "l1" ? "hintL1" : "hintL2"
  )
);
const createLabel = computed(() =>
  label(
    activeTab.value === "theme"
      ? "createStrategy"
      : activeTab.value === "l1"
        ? "createL1"
        : "createL2"
  )
);
const emptyText = computed(() => (keyword.value ? label("emptyFiltered") : label("empty")));

const cards = computed(() => {
  const suffix = year.value == null ? "" : `${String(year.value).slice(-2)}H`;
  return [
    {
      key: "strategy",
      value: counts.value.strategies,
      label: label("statStrategy"),
      meta: label("statStrategyMeta", { year: year.value ?? "—" }),

      tone: "emphasis" as const,
    },
    {
      key: "l1",
      value: counts.value.level1,
      label: label("statL1"),
      meta: label("statL1Meta"),

      tone: "primary" as const,
    },
    {
      key: "l2",
      value: counts.value.level2,
      label: label("statL2"),
      meta: label("statL2Meta"),

      tone: "success" as const,
    },
    {
      key: "sync",
      value: `${suffix}1: ${counts.value.h1Synced}/${counts.value.level2}`,
      label: label("statSync"),
      meta: label("statSyncMeta", {
        period: `${suffix}2`,
        count: counts.value.h2Synced,
        total: counts.value.level2,
      }),

      tone: "warning" as const,
    },
  ];
});

const dash = (value: unknown) => (value == null || value === "" ? "—" : String(value));
const textColumn = (
  prop: keyof ManageRow,
  labelKey: string,
  minWidth: number
): ColumnOption<ManageRow> => ({
  prop,
  label: label(labelKey),
  minWidth,
  showOverflowTooltip: true,
  formatter: (row: ManageRow) => dash(row[prop]),
});
const operationColumn: ColumnOption<ManageRow> = {
  prop: "operation",
  label: label("operation"),
  width: 168,
  fixed: "right" as const,
  align: "right" as const,
  formatter: (row: ManageRow) =>
    canWrite.value
      ? renderTableOperationCell(rowActions(row), {
          wrapperClass: "inline-flex items-center justify-end gap-1",
        })
      : h("span", { class: "muted" }, label("readOnly")),
};

const strategyColumns = computed<ColumnOption<ManageRow>[]>(() => [
  textColumn("code", "colStrategyCode", 120),
  textColumn("name", "colStrategyName", 208),
  textColumn("owner_name", "colOwner", 110),
  textColumn("year", "colYear", 90),
  {
    prop: "child_count",
    label: label("colL1Count"),
    width: 130,
    align: "right" as const,
    formatter: (row: ManageRow) => label("count", { count: row.child_count }),
  },
  operationColumn,
]);
const level1Columns = computed<ColumnOption<ManageRow>[]>(() => [
  textColumn("code", "colL1Code", 120),
  textColumn("name", "colL1Name", 220),
  textColumn("parent_name", "colStrategy", 180),
  textColumn("owner_name", "colOwner", 100),
  textColumn("annual_target", "colAnnual", 180),
  textColumn("q1_target", "colQ1", 160),
  textColumn("q2_target", "colQ2", 160),
  textColumn("q3_target", "colQ3", 160),
  textColumn("q4_target", "colQ4", 160),
  operationColumn,
]);
const level2Columns = computed<ColumnOption<ManageRow>[]>(() => [
  textColumn("code", "colL2Code", 120),
  textColumn("indicator_code", "colIndicator", 110),
  textColumn("name", "colL2Name", 220),
  textColumn("parent_name", "colL1", 180),
  textColumn("dept_name", "colDept", 130),
  textColumn("annual_target", "colAnnual", 180),
  textColumn("q1_target", "colQ1", 160),
  textColumn("q2_target", "colQ2H1", 180),
  textColumn("q3_target", "colQ3", 160),
  textColumn("q4_target", "colQ4", 160),
  { prop: "synced_periods", label: label("colSync"), width: 170, useSlot: true },
  operationColumn,
]);

function rowActions(row: ManageRow): TableOperationAction[] {
  const actions: TableOperationAction[] = [];
  if (row.level !== "l2") {
    actions.push({
      key: "addChild",
      label: label("addChild"),
      artType: "add",
      run: () => void openCreateChild(row),
    });
  }
  actions.push(
    { key: "edit", label: t("common.edit"), artType: "edit", run: () => void openEdit(row) },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      run: () => void handleDelete(row),
    }
  );
  return actions;
}

async function loadOptions() {
  try {
    const res = await PerfStrategyAPI.getFilterOptions();
    options.value = res.data.data ?? undefined;
    if (!period.value) period.value = options.value?.periods?.[0];
  } catch {
    // 筛选项加载失败不阻断列表，用户仍可按关键词过滤
  }
}

async function loadDeptOptions() {
  if (deptOptions.value.length) return;
  try {
    const res = await PerfStrategyAPI.getDeptOptions();
    deptOptions.value = res.data.data;
  } catch {
    // 承接部门选项加载失败时二级策略表单留空，不阻断其它维护
  }
}

/** 一次取回完整三层树（主数据量级小），三张表与左侧树共用同一份数据 */
async function reload() {
  // 新一次筛选取消上一次在途请求，避免旧响应覆盖新结果
  treeAbort?.abort();
  const controller = new AbortController();
  treeAbort = controller;
  loading.value = true;
  error.value = "";
  try {
    const res = await PerfStrategyAPI.getTree(
      {
        period: period.value,
        level: "full",
        level1_owner: owner.value,
        dept_name: dept.value,
        include_inactive: includeInactive.value,
      },
      controller.signal
    );
    if (controller.signal.aborted) return;
    treeNodes.value = res.data.data ?? [];
  } catch {
    if (controller.signal.aborted) return;
    error.value = t("module_perf.common.errorDesc");
    treeNodes.value = [];
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

function onPeriodChange() {
  selection.value = { type: "all", id: null };
  void reload();
}

function resetFilters() {
  keyword.value = "";
  owner.value = undefined;
  dept.value = undefined;
  includeInactive.value = false;
  selection.value = { type: "all", id: null };
  return reload();
}

function onTreeClick(node: TreeNodeOption) {
  selection.value = parseTreeKey(node.key);
  // 点击战略看其一级策略，点击一级策略看其二级策略
  if (selection.value.type === "theme") activeTab.value = "l1";
  else if (selection.value.type === "l1") activeTab.value = "l2";
}

const LEVEL_TO_EDITOR: Record<ManageLevel, EditorLevel> = {
  theme: "strategy",
  l1: "level1",
  l2: "level2",
};

function openCreate() {
  if (activeTab.value === "theme") {
    void editorRef.value?.open({ level: "strategy", mode: "create", year: year.value });
    return;
  }
  // 三级都可独立新增：左侧树选中上级时预填映射字段，未选中时在弹窗内选择
  const selected = selection.value;
  if (activeTab.value === "l1") {
    void openEditor("level1", {
      parentId: selected.type === "theme" ? selected.id : null,
    });
    return;
  }
  void openEditor("level2", {
    parentId: selected.type === "l1" ? selected.id : null,
    strategyId: selected.type === "theme" ? selected.id : null,
  });
}

async function openCreateChild(row: ManageRow) {
  if (row.level === "l2") return;
  await openEditor(row.level === "theme" ? "level1" : "level2", {
    parentId: row.id,
    strategyId: row.level === "l1" ? row.parent_id : null,
  });
}

async function openEditor(
  level: EditorLevel,
  parent: { parentId?: number | null; strategyId?: number | null } = {}
) {
  if (level === "level2") await loadDeptOptions();
  await editorRef.value?.open({
    level,
    mode: "create",
    parentId: parent.parentId ?? null,
    strategyId: parent.strategyId ?? null,
    year: year.value,
  });
}

async function openEdit(row: ManageRow) {
  if (row.level === "l2") await loadDeptOptions();
  await editorRef.value?.open({
    level: LEVEL_TO_EDITOR[row.level],
    mode: "edit",
    record: row.record,
    year: year.value,
  });
}

async function handleDelete(row: ManageRow) {
  try {
    await confirmAction(label("deleteConfirm", { name: row.name }));
  } catch {
    return;
  }
  try {
    if (row.level === "theme") await PerfStrategyAPI.deleteStrategy(row.id);
    else if (row.level === "l1") await PerfStrategyAPI.deleteL1(row.id);
    else await PerfStrategyAPI.deleteL2(row.id);
    ElMessage.success(label("deleteSuccess"));
    await reload();
  } catch {
    // 接口错误已由请求拦截器提示（如下级未删除、已同步合约时的 409）
  }
}

function openClone() {
  cloneSource.value = year.value ?? new Date().getFullYear();
  cloneTarget.value = cloneSource.value + 1;
  cloneVisible.value = true;
}

async function submitClone() {
  cloneSaving.value = true;
  try {
    const res = await PerfStrategyAPI.cloneYear({
      source_year: cloneSource.value,
      target_year: cloneTarget.value,
    });
    const data = res.data.data;
    ElMessage.success(
      label("cloneSuccess", {
        year: data.target_year,
        strategies: data.strategies,
        l1: data.level1,
        l2: data.level2,
      })
    );
    cloneVisible.value = false;
    period.value = `${data.target_year}年度`;
    selection.value = { type: "all", id: null };
    await loadOptions();
    await reload();
  } finally {
    cloneSaving.value = false;
  }
}

onMounted(async () => {
  await loadOptions();
  await reload();
});
</script>

<style scoped>
.management-head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
}

.management-head__badge {
  padding: 2px 8px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-medium);
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
  border-radius: 999px;
}

.management-head__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-inline-start: auto;
}

.ai-btn :deep(> span) {
  display: inline-flex;
  gap: 6px;
  align-items: center;
}

.ai-btn__avatar {
  display: inline-block;
  flex: none;
  width: 30px;
  height: 30px;
}

.stats-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: var(--fa-card-gap);
  margin-top: 0;
}

.manage-body {
  display: flex;
  flex: 1;
  gap: var(--fa-card-gap);
  min-height: 0;
  margin-top: 0;
}

.tree-card {
  flex-shrink: 0;
  width: 260px;
  overflow: auto;
}

.table-card {
  margin-top: 0;
}

.manage-table-header {
  margin-bottom: 8px;
}

.manage-tabs :deep(.el-tabs__header) {
  margin: 0;
}

.tab-hint {
  margin: 0 0 var(--fa-card-gap);
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.muted {
  color: var(--el-text-color-secondary);
}

@media (width <= 1100px) {
  .stats-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (width <= 760px) {
  .stats-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .manage-body {
    flex-direction: column;
  }

  .tree-card {
    width: auto;
    max-height: 220px;
  }
}
</style>
