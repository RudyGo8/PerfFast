<!--
  策略管理：年度战略 → 一级策略 → 二级策略的层级展示与维护。
  首屏只加载「战略 + 一级策略」两层，二级策略在展开时按需加载；关键词搜索时才取完整树。
  进度与风险由后端按季度跟踪计算，写操作走 maintain 权限，只读角色仅能看到详情入口。
-->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <div class="filter-grid">
        <ElInput
          v-model="keyword"
          class="min-w-0"
          :placeholder="label('keywordPlaceholder')"
          clearable
          :prefix-icon="Search"
        />
        <ElSelect
          v-model="period"
          class="min-w-0"
          :placeholder="label('yearPlaceholder')"
          clearable
          @change="onPeriodChange"
        >
          <ElOption
            v-for="item in options?.periods ?? []"
            :key="item"
            :value="item"
            :label="item"
          />
        </ElSelect>
        <ElSelect
          v-model="quarter"
          class="min-w-0"
          :placeholder="t('module_perf.strategy.dashboard.quarter')"
          clearable
          @change="reload"
        >
          <ElOption
            v-for="item in quarters"
            :key="item"
            :value="item"
            :label="t(`module_perf.strategy.tracking.${item}`)"
          />
        </ElSelect>
        <ElSelect
          v-model="owner"
          class="min-w-0"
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
        <ElSelect
          v-model="dept"
          class="min-w-0"
          :placeholder="label('deptPlaceholder')"
          clearable
          filterable
          @change="reload"
        >
          <ElOption v-for="item in deptFilterOptions" :key="item" :value="item" :label="item" />
        </ElSelect>
        <ElSelect v-model="risk" class="min-w-0" :placeholder="label('riskPlaceholder')" clearable>
          <ElOption
            v-for="item in riskOptions"
            :key="item"
            :value="item"
            :label="riskLabel(item)"
          />
        </ElSelect>
        <ElCheckbox v-model="includeInactive" @change="reload">
          {{ label("includeInactive") }}
        </ElCheckbox>
        <ElButton :icon="RefreshLeft" @click="resetFilters">{{ label("reset") }}</ElButton>
        <ElButton
          v-if="checkPerm('module_perf:review:query')"
          :icon="DataAnalysis"
          @click="insightVisible = true"
        >
          {{ t("module_perf.insightAi.open") }}
        </ElButton>
      </div>
    </ElCard>

    <ElCard v-if="error" class="fa-card-xs mt-3" shadow="hover">
      <ElResult icon="error" :title="label('errorTitle')" :sub-title="error">
        <template #extra>
          <ElButton type="primary" @click="reload">{{ label("retry") }}</ElButton>
        </template>
      </ElResult>
    </ElCard>

    <ElCard v-else class="fa-table-card mt-3">
      <FaTableHeader v-model:columns="columnChecks" :loading="loading" @refresh="reload">
        <template #left>
          <div class="flex flex-wrap items-center gap-3">
            <ElButton
              v-hasPerm="'module_perf:strategy:maintain'"
              type="primary"
              plain
              :icon="Plus"
              @click="openCreateStrategy"
            >
              {{ label("create") }}
            </ElButton>
            <span class="text-sm text-(--el-text-color-secondary)">
              {{ label("total", counts) }}
            </span>
          </div>
        </template>
      </FaTableHeader>

      <ElAlert
        v-if="branchError"
        class="mb-3"
        type="error"
        :title="t('module_perf.common.errorDesc')"
        :closable="false"
      >
        <ElButton link @click="resetTree">{{ t("common.retry") }}</ElButton>
      </ElAlert>

      <FaTable
        ref="faTableRef"
        :key="treeVersion"
        :loading="loading"
        row-key="key"
        :data="rows"
        :columns="columns"
        :empty-text="keyword || risk || owner || dept ? label('emptyFiltered') : label('empty')"
        :tree-props="{ children: 'children', hasChildren: 'hasChildren' }"
        :load="loadL2Children"
        disable-row-drag
        lazy
      >
        <template #name="{ row }">
          <span class="strategy-node" :class="{ 'font-semibold': row.level === 'theme' }">
            <FaSvgIcon :icon="nodeIcons[row.level as ManageLevel]" />
            <span class="node-name">{{ row.name }}</span>
          </span>
        </template>
        <template #owner_name="{ row }">
          <span>{{ row.owner_name || "—" }}</span>
          <ElTag v-if="row.status === 'inactive'" size="small" type="info" effect="plain">
            {{ label("statusInactive") }}
          </ElTag>
        </template>
        <template #dept_name="{ row }">{{ row.dept_name || "—" }}</template>
        <template #annual_target="{ row }">{{ row.annual_target || "—" }}</template>
        <template #progress="{ row }">
          <div v-if="row.progress_percent != null" class="flex items-center gap-2">
            <ElProgress
              class="min-w-10 flex-1"
              :percentage="Math.min(row.progress_percent, 100)"
              :show-text="false"
            />
            <span>{{ row.progress_percent }}%</span>
          </div>
          <span v-else class="muted">—</span>
        </template>
        <template #risk="{ row }">
          <ElTag
            v-if="row.level !== 'l2' && !isReported(row)"
            size="small"
            type="info"
            effect="plain"
          >
            {{ t("module_perf.strategy.dashboard.not_reported") }}
          </ElTag>
          <ElTag
            v-else-if="row.risk_status"
            size="small"
            :type="tagType(row.risk_status)"
            effect="light"
          >
            {{ t(`module_perf.strategy.risk.${row.risk_status}`) }}
          </ElTag>
          <span v-else class="muted">—</span>
        </template>
        <template #latest="{ row }">
          <span v-if="row.latest">
            {{ t(`module_perf.strategy.tracking.${row.latest.quarter}`) }} ·
            {{ t(`module_perf.strategy.status.${row.latest.progress_grade}`) }}
          </span>
          <span v-else class="muted">—</span>
        </template>
      </FaTable>
    </ElCard>

    <FaDrawer
      v-model="drawerOpen"
      :title="detailRow?.name"
      size="min(640px, 100vw)"
      form-mode="detail"
      @confirm="drawerOpen = false"
      @close="drawerOpen = false"
    >
      <template v-if="detailRow">
        <div class="mb-3 flex flex-wrap items-center gap-2">
          <ElTag size="small" effect="plain">{{
            t(
              `module_perf.strategy.level.${detailRow.level === "theme" ? "strategy" : detailRow.level === "l1" ? "level1" : "level2"}`
            )
          }}</ElTag>
          <ElTag v-if="detailRow.year" size="small" type="info" effect="plain">
            {{ detailRow.year }}
          </ElTag>
          <ElTag
            v-if="detailRow.risk_status && detailRow.level !== 'l2'"
            size="small"
            :type="tagType(detailRow.risk_status)"
          >
            {{ t(`module_perf.strategy.risk.${detailRow.risk_status}`) }}
          </ElTag>
        </div>
        <ElDescriptions :column="1" border size="small">
          <ElDescriptionsItem v-if="detailRow.owner_name" :label="label('owner')">
            {{ detailRow.owner_name }}
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailRow.level === 'l2'" :label="label('dept')">
            {{ detailRow.dept_name || "—" }}
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailRow.progress_percent != null" :label="label('progress')">
            {{ detailRow.progress_percent }}%
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailRow.latest" :label="label('latestTracking')">
            {{ t(`module_perf.strategy.tracking.${detailRow.latest.quarter}`) }} ·
            {{ t(`module_perf.strategy.status.${detailRow.latest.progress_grade}`) }} ·
            {{ detailRow.latest.progress_percent }}%
          </ElDescriptionsItem>
          <ElDescriptionsItem
            v-if="detailRow.level !== 'l2' && detailRow.measurement_dimension"
            :label="label('dimension')"
          >
            {{ detailRow.measurement_dimension }}
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailRow.index" :label="label('index')">
            <span>
              {{ detailRow.index.name }}
              <template v-if="detailRow.index.code">（{{ detailRow.index.code }}）</template>
            </span>
            <ElTag
              v-if="!detailRow.index.usable"
              size="small"
              type="danger"
              effect="plain"
              class="ml-2"
            >
              {{ t("module_perf.strategy.tracking.associationUnusable") }}
            </ElTag>
          </ElDescriptionsItem>
          <ElDescriptionsItem v-if="detailRow.version" :label="label('version')">
            v{{ detailRow.version }}
          </ElDescriptionsItem>
        </ElDescriptions>

        <template v-if="detailRow.level === 'theme'">
          <section v-if="detailRow.theme" class="mt-4">
            <div class="block-title">{{ label("theme") }}</div>
            <p class="block-body">{{ detailRow.theme }}</p>
          </section>
          <section v-if="detailRow.overview" class="mt-4">
            <div class="block-title">{{ label("overview") }}</div>
            <p class="block-body">{{ detailRow.overview }}</p>
          </section>
        </template>

        <section v-if="detailRow.annual_target" class="mt-4">
          <div class="block-title">{{ label("annualTarget") }}</div>
          <p class="block-body">{{ detailRow.annual_target }}</p>
        </section>

        <template v-if="detailRow.level !== 'theme'">
          <section v-for="quarter in quarters" :key="quarter" class="mt-4">
            <template v-if="targets[quarter] || progressDescs[quarter]">
              <div v-if="targets[quarter]" class="block-title">
                {{ label("quarterTarget", { quarter: quarter.toUpperCase() }) }}
              </div>
              <p v-if="targets[quarter]" class="block-body">{{ targets[quarter] }}</p>
              <div v-if="progressDescs[quarter]" class="block-title mt-2">
                {{ label("quarterProgress", { quarter: quarter.toUpperCase() }) }}
              </div>
              <p v-if="progressDescs[quarter]" class="block-body">{{ progressDescs[quarter] }}</p>
            </template>
          </section>
        </template>

        <section v-if="detailRow.level === 'l2' && detailRow.depts.length" class="mt-4">
          <div class="block-title">{{ label("hostDepts") }}</div>
          <p class="block-body">
            {{
              detailRow.depts
                .filter((d) => d.relation === "host")
                .map((d) => d.dept_name)
                .join("、") || "—"
            }}
          </p>
          <div class="block-title mt-2">{{ label("contractDepts") }}</div>
          <p class="block-body">
            {{
              detailRow.depts
                .filter((d) => d.relation === "contract")
                .map((d) => d.dept_name)
                .join("、") || "—"
            }}
          </p>
        </section>

        <ElEmpty
          v-if="!hasDetailContent"
          class="mt-4"
          :image-size="66"
          :description="label('detailEmpty')"
        />
      </template>
    </FaDrawer>

    <PerfStrategyNodeEditor ref="editorRef" :dept-options="deptOptions" @saved="handleSaved" />

    <PerfInsightAiDrawer v-model="insightVisible" />
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfStrategyManagement",
  inheritAttrs: false,
});

import PerfStrategyAPI, {
  type PerfStrategyDeptOption,
  type PerfStrategyL1,
  type PerfStrategyL2,
  type PerfStrategyNode,
  type PerfStrategyRiskStatus,
  type PerfStrategyTreeLevel,
  type PerfTrackingQuarter,
  type StrategyDashboardOptions,
} from "@/api/module_perf/strategy";
import FaTable from "@/components/tables/fa-table/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import { DataAnalysis, Plus, RefreshLeft, Search } from "@element-plus/icons-vue";
import { watchDebounced } from "@vueuse/core";
import { ElMessage } from "element-plus";
import { confirmAction } from "@/hooks/core/useConfirm";
import { useTableColumns } from "@/hooks/core/useTableColumns";
import type { ColumnOption } from "@/types/component";
import type { TableOperationAction } from "@utils";
import { renderTableOperationCell } from "@utils";
import PerfStrategyNodeEditor from "../components/strategy-node-editor.vue";
import PerfInsightAiDrawer from "@/views/module_perf/components/insight-ai-drawer.vue";
import { checkPerm } from "@/utils/checkPerm";
import { strategyDeptFilterOptions, useStrategyFieldLabels } from "../components/strategy-labels";
import {
  countRows,
  filterRows,
  isReported,
  toL2Row,
  toRow,
  type ManageLevel,
  type ManageRow,
  type RiskFilter,
} from "./rows";

type EditorLevel = "strategy" | "level1" | "level2";
type QuarterKey = "q1" | "q2" | "q3" | "q4";
/** lazy=首屏两层 + 二级策略按需加载；full=关键词搜索时取完整树在本地过滤 */
type TreeMode = "lazy" | "full";

const { t } = useI18n();
const labels = useStrategyFieldLabels();
const label = (key: string, params?: Record<string, unknown>) =>
  t(`module_perf.strategy.manage.${key}`, params ?? {});

const quarters: QuarterKey[] = ["q1", "q2", "q3", "q4"];
const riskOptions: RiskFilter[] = [
  "not_reported",
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
];
const riskLabel = (value: RiskFilter) =>
  value === "not_reported"
    ? t("module_perf.strategy.dashboard.not_reported")
    : t(`module_perf.strategy.risk.${value}`);
const nodeIcons: Record<ManageLevel, string> = {
  theme: "ri:flag-line",
  l1: "ri:node-tree",
  l2: "ri:stack-line",
};
const LEVEL_TO_EDITOR: Record<ManageLevel, EditorLevel> = {
  theme: "strategy",
  l1: "level1",
  l2: "level2",
};

/** 树转换后的行：只在树数据更新时重建一次，过滤与统计都基于它 */
const baseRows = shallowRef<ManageRow[]>([]);
const options = ref<StrategyDashboardOptions>();
const deptOptions = ref<PerfStrategyDeptOption[]>([]);
const period = ref<string>();
const insightVisible = ref(false);
const quarter = ref<PerfTrackingQuarter>();
const owner = ref<string>();
const dept = ref<string>();
const keyword = ref("");
/** 防抖后的关键词：参与过滤，并决定取两层树还是完整树 */
const appliedKeyword = ref("");
const risk = ref<RiskFilter>();
const includeInactive = ref(false);
/** 初始即为加载中：首帧直接进入表格骨架，不先渲染空态 */
const loading = ref(true);
const error = ref("");
const branchError = ref(false);
const drawerOpen = ref(false);
const detailRow = ref<ManageRow>();
const editorRef = ref<InstanceType<typeof PerfStrategyNodeEditor> | null>(null);
const faTableRef = ref<InstanceType<typeof FaTable> | null>(null);
/** 模式切换时重建表格（重置展开态）；普通刷新不重建，展开状态与滚动位置保持 */
const treeVersion = ref(0);
const treeMode = ref<TreeMode>("lazy");
/** 已加载过二级策略的一级策略 ID */
const loadedL1 = new Set<number>();
/** 等待加载二级策略的分支：同一事件循环内的展开合并成一次请求 */
const pendingBranches: { id: number; resolve: (rows: ManageRow[]) => void }[] = [];
let flushScheduled = false;
/** CRUD 影响的二级策略分支（父一级策略 ID）：保存后只刷新这一支 */
let branchToRefresh: number | undefined;
let treeAbort: AbortController | null = null;

const deptFilterOptions = computed(() => strategyDeptFilterOptions(options.value?.depts));

const rows = computed(() =>
  filterRows(baseRows.value, appliedKeyword.value.trim().toLowerCase(), risk.value)
);
const counts = computed(() => countRows(rows.value));

const targets = computed<Record<string, string | null>>(() => {
  const record = detailRow.value?.record as PerfStrategyL1 | PerfStrategyL2 | undefined;
  return {
    q1: record?.q1_target ?? null,
    q2: record?.q2_target ?? null,
    q3: record?.q3_target ?? null,
    q4: record?.q4_target ?? null,
  };
});
const progressDescs = computed<Record<string, string | null>>(() => {
  const record = detailRow.value?.record as PerfStrategyL1 | undefined;
  if (detailRow.value?.level !== "l1") return { q1: null, q2: null, q3: null, q4: null };
  return {
    q1: record?.q1_progress_desc ?? null,
    q2: record?.q2_progress_desc ?? null,
    q3: record?.q3_progress_desc ?? null,
    q4: record?.q4_progress_desc ?? null,
  };
});
const hasDetailContent = computed(() => {
  const row = detailRow.value;
  if (!row) return false;
  return Boolean(
    row.owner_name ||
    row.dept_name ||
    row.progress_percent != null ||
    row.annual_target ||
    row.theme ||
    row.overview ||
    row.measurement_dimension ||
    row.index ||
    Object.values(targets.value).some(Boolean) ||
    Object.values(progressDescs.value).some(Boolean)
  );
});

function tagType(value: PerfStrategyRiskStatus) {
  if (value === "normal" || value === "closed") return "success";
  if (value === "severe") return "danger";
  if (value === "attention") return "info";
  return "warning";
}

function rowActions(row: ManageRow): TableOperationAction[] {
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: label("detail"),
      artType: "view",
      perm: "module_perf:strategy:query",
      run: () => openDetail(row),
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      perm: "module_perf:strategy:maintain",
      run: () => openEdit(row),
    },
  ];
  if (row.level !== "l2") {
    actions.push({
      key: "addChild",
      label: label("addChild"),
      artType: "add",
      perm: "module_perf:strategy:maintain",
      run: () => openCreateChild(row),
    });
  }
  actions.push({
    key: "delete",
    label: t("common.delete"),
    artType: "delete",
    perm: "module_perf:strategy:maintain",
    run: () => void handleDelete(row),
  });
  return actions;
}

const { columns, columnChecks } = useTableColumns<ManageRow>(
  () =>
    [
      {
        prop: "name",
        label: label("hierarchy"),
        minWidth: 360,
        useSlot: true,
        showOverflowTooltip: true,
      },
      { prop: "owner_name", label: label("owner"), minWidth: 110, useSlot: true },
      {
        prop: "dept_name",
        label: label("dept"),
        minWidth: 130,
        useSlot: true,
        showOverflowTooltip: true,
      },
      {
        prop: "annual_target",
        label: label("annualTarget"),
        minWidth: 170,
        useSlot: true,
        showOverflowTooltip: true,
      },
      { prop: "progress", label: label("progress"), minWidth: 130, useSlot: true },
      { prop: "risk", label: label("risk"), width: 96, useSlot: true },
      { prop: "latest", label: label("latestTracking"), minWidth: 150, useSlot: true },
      {
        prop: "operation",
        label: label("operation"),
        width: 210,
        fixed: "right" as const,
        align: "center" as const,
        formatter: (row: ManageRow) =>
          renderTableOperationCell(rowActions(row), {
            wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1",
          }),
      },
    ] as ColumnOption<ManageRow>[]
);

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

/** 树数据 → 行；模式切换时重建表格，其余情况原位替换（展开态与滚动位置保持） */
function applyTree(nodes: PerfStrategyNode[], mode: TreeMode) {
  if (mode !== treeMode.value) {
    treeMode.value = mode;
    treeVersion.value += 1;
    loadedL1.clear();
    branchError.value = false;
  }
  baseRows.value = nodes.map((node) => toRow(node, mode === "lazy"));
}

/** 二级策略按需加载的筛选口径，与树接口保持一致 */
function l2Query() {
  return { include_inactive: includeInactive.value, dept_name: dept.value || undefined };
}

async function reload() {
  // 新一次筛选取消上一次在途请求，避免旧响应覆盖新结果
  treeAbort?.abort();
  const controller = new AbortController();
  treeAbort = controller;
  loading.value = true;
  error.value = "";
  const mode: TreeMode = appliedKeyword.value.trim() ? "full" : "lazy";
  const level: PerfStrategyTreeLevel = mode === "full" ? "full" : "strategy_level1";
  try {
    const res = await PerfStrategyAPI.getTree(
      {
        period: period.value,
        quarter: quarter.value,
        level,
        level1_owner: owner.value,
        dept_name: dept.value,
        include_inactive: includeInactive.value,
      },
      controller.signal
    );
    if (controller.signal.aborted) return;
    applyTree(res.data.data ?? [], mode);
  } catch {
    if (controller.signal.aborted) return;
    error.value = t("module_perf.common.errorDesc");
    applyTree([], mode);
  } finally {
    if (!controller.signal.aborted) loading.value = false;
  }
}

/** 展开一级策略时按需加载其二级策略；同时展开多个时合并成一次请求与一次渲染 */
function loadL2Children(
  row: Record<string, any>,
  _node: unknown,
  resolve: (rows: ManageRow[]) => void
) {
  if (row.level !== "l1") {
    resolve([]);
    return;
  }
  pendingBranches.push({ id: Number(row.id), resolve });
  if (flushScheduled) return;
  flushScheduled = true;
  // 同一事件循环内触发的展开合并成一次请求；逐个 resolve 在同一 tick 内完成，Vue 只渲染一次
  setTimeout(() => {
    flushScheduled = false;
    void flushBranches();
  }, 0);
}

async function flushBranches() {
  const batch = pendingBranches.splice(0);
  if (!batch.length) return;
  try {
    const res = await PerfStrategyAPI.getL2Children(
      batch.map((item) => item.id),
      l2Query()
    );
    const data = res.data.data ?? {};
    for (const item of batch) {
      loadedL1.add(item.id);
      item.resolve((data[item.id] ?? []).map((node) => toL2Row(node)));
    }
  } catch {
    branchError.value = true;
    for (const item of batch) item.resolve([]);
  }
}

/** 分支加载失败后重建表格，让用户可以重新展开重试 */
function resetTree() {
  branchError.value = false;
  treeVersion.value += 1;
  loadedL1.clear();
}

/** CRUD 后局部刷新：重取骨架（保留展开态与滚动位置），并只刷新受影响且已加载的二级策略分支 */
async function refreshAfterChange() {
  const branch = branchToRefresh;
  branchToRefresh = undefined;
  await reload();
  if (!branch || treeMode.value !== "lazy" || !loadedL1.has(branch)) return;
  try {
    const res = await PerfStrategyAPI.getL2Children([branch], l2Query());
    faTableRef.value?.elTableRef?.updateKeyChildren(
      `l1:${branch}`,
      (res.data.data?.[branch] ?? []).map((node) => toL2Row(node))
    );
  } catch {
    branchError.value = true;
  }
}

watchDebounced(
  keyword,
  (value) => {
    appliedKeyword.value = value;
  },
  { debounce: 300 }
);
watch(appliedKeyword, () => {
  void reload();
});

function onPeriodChange() {
  // 与仪表盘/地图同口径：切换年度后由后端回落到该年度最近填报季度
  quarter.value = undefined;
  void reload();
}

function resetFilters() {
  keyword.value = "";
  appliedKeyword.value = "";
  risk.value = undefined;
  includeInactive.value = false;
  owner.value = undefined;
  dept.value = undefined;
  quarter.value = undefined;
  period.value = options.value?.periods?.[0];
  return reload();
}

function openDetail(row: ManageRow) {
  detailRow.value = row;
  drawerOpen.value = true;
}

function openCreateStrategy() {
  branchToRefresh = undefined;
  editorRef.value?.open({ level: "strategy", mode: "create" });
}

async function openCreateChild(row: ManageRow) {
  if (row.level === "l2") return;
  branchToRefresh = row.level === "l1" ? row.id : undefined;
  await loadDeptOptions();
  editorRef.value?.open({
    level: row.level === "theme" ? "level1" : "level2",
    mode: "create",
    parentId: row.id,
  });
}

async function openEdit(row: ManageRow) {
  branchToRefresh =
    row.level === "l2" ? Number((row.record as PerfStrategyL2).level1_id) : undefined;
  if (row.level === "l2") await loadDeptOptions();
  editorRef.value?.open({ level: LEVEL_TO_EDITOR[row.level], mode: "edit", record: row.record });
}

async function handleDelete(row: ManageRow) {
  try {
    await confirmAction(labels.value.deleteConfirm.replace("{name}", row.name));
  } catch {
    return;
  }
  branchToRefresh =
    row.level === "l2" ? Number((row.record as PerfStrategyL2).level1_id) : undefined;
  try {
    if (row.level === "theme") await PerfStrategyAPI.deleteStrategy(row.id);
    else if (row.level === "l1") await PerfStrategyAPI.deleteL1(row.id);
    else await PerfStrategyAPI.deleteL2(row.id);
    ElMessage.success(labels.value.deleteSuccess);
    await refreshAfterChange();
  } catch {
    // 接口错误已由请求拦截器提示（如下级未删除时的 409）
  }
}

async function handleSaved() {
  await refreshAfterChange();
}

onMounted(() => {
  void loadOptions();
  void reload();
});
</script>

<style scoped>
.filter-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
  gap: 12px;
  align-items: center;
}

.strategy-node {
  display: inline;
}

.strategy-node :deep(svg) {
  margin-right: 4px;
  vertical-align: -2px;
  color: var(--el-color-primary);
}

.muted {
  color: var(--el-text-color-secondary);
}

.block-title {
  margin-bottom: 4px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.block-body {
  margin: 0;
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}
</style>
