<!--
  飞书组织树：左侧部门树（固定 320px）+ 右侧部门详情（自适应）。
  成员数以「已同步 / 未同步」区分：未同步不显示 0 人，避免与真实 0 人混淆。
-->
<template>
  <div class="feishu-page fa-full-height">
    <!-- 顶部紧凑工具栏：总数 + 同步状态 + 按需展开的同步详情 -->
    <FaCard class="feishu-toolbar mt-0 shrink-0">
      <div class="feishu-toolbar__inner">
        <div class="feishu-toolbar__stats">
          <span class="feishu-toolbar__count">
            {{ t("module_perf.feishu.nodeCount", { count: totalCount }) }}
          </span>
          <span
            class="feishu-toolbar__sync"
            :class="{ 'is-empty': !hasSync, 'is-partial': hasSync && memberMissingCount > 0 }"
          >
            <i class="feishu-toolbar__dot" />
            {{ syncLabel }}
          </span>
          <ElTag v-if="memberMissingCount" size="small" type="warning" effect="plain">
            {{ t("module_perf.feishu.memberMissingTag", { count: memberMissingCount }) }}
          </ElTag>
        </div>

        <div class="feishu-toolbar__actions">
          <ElPopover trigger="click" placement="bottom-end" :width="400">
            <template #reference>
              <ElButton text :icon="InfoFilled">
                {{ t("module_perf.feishu.syncDetails") }}
              </ElButton>
            </template>
            <div class="sync-panel">
              <h4 class="sync-panel__title">{{ t("module_perf.feishu.syncDetails") }}</h4>
              <ElDescriptions v-if="syncStatus.sync_batch" :column="1" border size="small">
                <ElDescriptionsItem :label="t('module_perf.feishu.syncBatch')">
                  {{ syncStatus.sync_batch }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_perf.feishu.lastSyncTime')">
                  {{ formatTime(syncStatus.last_sync_time) }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_perf.feishu.syncDeptCount')">
                  {{ syncStatus.dept_count ?? "—" }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_perf.feishu.currentDeptTotal')">
                  {{ totalCount }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_perf.feishu.memberSyncedCount')">
                  {{ syncStatus.member_synced_count ?? 0 }} /
                  {{ syncStatus.dept_count ?? 0 }}
                </ElDescriptionsItem>
                <ElDescriptionsItem :label="t('module_perf.feishu.memberMissingCount')">
                  {{ syncStatus.member_missing_count ?? 0 }} /
                  {{ syncStatus.dept_count ?? 0 }}
                </ElDescriptionsItem>
              </ElDescriptions>
              <p v-else class="sync-panel__empty">
                {{ t("module_perf.feishu.syncNoRecord") }}
              </p>
              <p class="sync-panel__hint">{{ t("module_perf.feishu.syncSourceHint") }}</p>
            </div>
          </ElPopover>
          <ElButton :icon="Refresh" :loading="loading" @click="loadAll">
            {{ t("module_perf.feishu.refresh") }}
          </ElButton>
          <ElButton
            v-hasPerm="'module_perf:feishu:sync'"
            type="primary"
            :icon="Refresh"
            :loading="syncing"
            @click="handleSync"
          >
            {{ t("module_perf.feishu.sync") }}
          </ElButton>
        </div>
      </div>
    </FaCard>

    <ElSplitter class="feishu-splitter">
      <ElSplitterPanel size="320px" :min="280" :max="420">
        <div class="feishu-panel-wrap">
          <FaCard body-class="flex flex-col flex-1 min-h-0" class="feishu-panel mt-0">
            <template #header>
              <div class="panel-header">
                <span class="panel-title">{{ t("module_perf.feishu.orgDirectory") }}</span>
                <div class="panel-actions">
                  <FaInfoTip :content="t('module_perf.feishu.expandAll')" placement="top">
                    <ElButton
                      text
                      circle
                      size="small"
                      :icon="Expand"
                      :aria-label="t('module_perf.feishu.expandAll')"
                      @click="expandAll"
                    />
                  </FaInfoTip>
                  <FaInfoTip :content="t('module_perf.feishu.collapseAll')" placement="top">
                    <ElButton
                      text
                      circle
                      size="small"
                      :icon="Fold"
                      :aria-label="t('module_perf.feishu.collapseAll')"
                      @click="collapseAll"
                    />
                  </FaInfoTip>
                </div>
              </div>
            </template>

            <FaSearchBar
              bare
              :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
              :show-search="false"
              :show-reset="false"
              :show-expand="false"
            >
              <template #keyword>
                <ElInput
                  v-model="keyword"
                  :placeholder="t('module_perf.feishu.searchDept')"
                  clearable
                >
                  <template #prefix>
                    <ElIcon><Search /></ElIcon>
                  </template>
                </ElInput>
              </template>
            </FaSearchBar>
            <p v-if="keyword.trim()" class="tree-search__hint">
              {{ t("module_perf.feishu.matchedCount", { count: matchedCount }) }}
            </p>

            <ElScrollbar v-loading="treeLoading" class="tree-scroll">
              <ElTree
                ref="treeRef"
                v-show="treeData.length > 0 && matchedCount > 0"
                node-key="value"
                :data="treeData"
                :props="{ children: 'children', label: 'label' }"
                :indent="14"
                :expand-on-click-node="false"
                :filter-node-method="filterNode"
                highlight-current
                @node-click="handleNodeClick"
                @node-expand="handleNodeExpand"
                @node-collapse="handleNodeCollapse"
              >
                <template #default="{ data }">
                  <span class="org-tree-node">
                    <ElIcon class="org-tree-node__icon"><OfficeBuilding /></ElIcon>
                    <span class="org-tree-node__label" :title="data.label">{{ data.label }}</span>
                    <span
                      v-if="data.member_count_synced"
                      class="org-tree-node__count"
                      :title="t('module_perf.feishu.memberCount')"
                    >
                      {{ t("module_perf.feishu.memberCountValue", { count: data.member_count }) }}
                    </span>
                    <span
                      v-else
                      class="org-tree-node__count is-empty"
                      :title="t('module_perf.feishu.notSynced')"
                    >
                      —
                    </span>
                  </span>
                </template>
              </ElTree>
              <div v-if="!treeLoading && !treeData.length" class="tree-empty">
                <ElEmpty :image-size="72" :description="t('module_perf.feishu.noData')" />
              </div>
              <div
                v-else-if="!treeLoading && keyword.trim() && matchedCount === 0"
                class="tree-empty"
              >
                <ElEmpty :image-size="72" :description="t('module_perf.feishu.noMatch')" />
              </div>
            </ElScrollbar>
          </FaCard>
        </div>
      </ElSplitterPanel>

      <ElSplitterPanel :min="420">
        <div ref="rightPanelRef" class="feishu-panel-wrap is-right">
          <FaCard body-class="flex flex-col flex-1 min-h-0" class="feishu-panel mt-0">
            <template #header>
              <div class="detail-header">
                <div class="detail-header__main">
                  <h2 class="detail-title">
                    {{ selectedNode?.label || t("module_perf.feishu.deptDetail") }}
                  </h2>
                  <p v-if="selectedNode" class="detail-sub">{{ selectedNode.value }}</p>
                </div>
                <ElTag
                  v-if="selectedNode"
                  size="small"
                  :type="selectedNode.status === 'inactive' ? 'info' : 'success'"
                  effect="plain"
                >
                  {{
                    selectedNode.status === "inactive"
                      ? t("module_perf.feishu.statusInactive")
                      : t("module_perf.feishu.statusActive")
                  }}
                </ElTag>
              </div>
            </template>

            <ElScrollbar v-if="selectedNode" class="detail-scroll">
              <div class="detail-content">
                <ElDescriptions
                  class="detail-descriptions"
                  :column="detailColumns"
                  border
                  size="small"
                  label-width="96px"
                >
                  <ElDescriptionsItem :label="t('module_perf.feishu.deptCode')">
                    {{ selectedNode.department_id || "—" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.parentDept')">
                    {{ parentNode?.label || "—" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.deptLeader')">
                    <span v-if="selectedNode.leader_name">{{ selectedNode.leader_name }}</span>
                    <span
                      v-else
                      class="text-muted"
                      :title="t('module_perf.feishu.leaderUnsyncedHint')"
                    >
                      {{ t("module_perf.feishu.notSynced") }}
                    </span>
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.memberCount')">
                    <span v-if="selectedNode.member_count_synced">
                      {{
                        t("module_perf.feishu.memberCountValue", {
                          count: selectedNode.member_count,
                        })
                      }}
                    </span>
                    <span v-else class="text-muted">
                      {{ t("module_perf.feishu.notSynced") }}
                    </span>
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.lastSyncTime')">
                    {{ formatTime(selectedNode.updated_time) }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.syncBatch')">
                    {{ selectedNode.sync_batch || "—" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.deptLevel')">
                    {{ selectedNode.dept_level ?? "—" }}
                  </ElDescriptionsItem>
                  <ElDescriptionsItem :label="t('module_perf.feishu.openDeptId')">
                    <span class="mono">{{ selectedNode.value || "—" }}</span>
                  </ElDescriptionsItem>
                </ElDescriptions>

                <p v-if="!selectedNode.member_count_synced" class="detail-hint">
                  <ElIcon><InfoFilled /></ElIcon>
                  <span>{{ t("module_perf.feishu.memberUnsyncedHint") }}</span>
                </p>

                <section class="sub-depts">
                  <h3 class="sub-depts__title">
                    {{ t("module_perf.feishu.subDepts") }}
                    <span>{{ children.length }}</span>
                  </h3>
                  <div v-if="children.length" class="sub-depts__list">
                    <button
                      v-for="child in children"
                      :key="child.value"
                      type="button"
                      class="sub-dept"
                      @click="selectChild(child)"
                    >
                      <ElIcon><OfficeBuilding /></ElIcon>
                      <span class="sub-dept__name">{{ child.label }}</span>
                      <span
                        class="sub-dept__meta"
                        :class="{ 'is-empty': !child.member_count_synced }"
                      >
                        {{
                          child.member_count_synced
                            ? t("module_perf.feishu.memberCountValue", {
                                count: child.member_count,
                              })
                            : t("module_perf.feishu.notSynced")
                        }}
                      </span>
                    </button>
                  </div>
                  <p v-else class="text-muted">{{ t("module_perf.feishu.subDeptEmpty") }}</p>
                </section>
              </div>
            </ElScrollbar>
            <ElEmpty
              v-else
              class="detail-empty"
              :image-size="80"
              :description="t('module_perf.feishu.selectDeptHint')"
            />
          </FaCard>
        </div>
      </ElSplitterPanel>
    </ElSplitter>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfFeishu",
  inheritAttrs: false,
});

import { Expand, Fold, InfoFilled, OfficeBuilding, Refresh, Search } from "@element-plus/icons-vue";
import PerfFeishuAPI, {
  type FeishuDeptItem,
  type FeishuSyncStatus,
} from "@/api/module_perf/feishu";
import type { FilterNodeMethodFunction, TreeInstance } from "element-plus";
import { ElMessage } from "element-plus";
import { useElementSize } from "@vueuse/core";
import { formatToDateTime } from "@utils";

const { t } = useI18n();
const rightPanelRef = ref<HTMLElement>();
const { width: rightPanelWidth } = useElementSize(rightPanelRef);
// 两列描述需要至少 820px 的可用宽度；拖动分栏后也能自动降为一列。
const detailColumns = computed(() => (rightPanelWidth.value >= 820 ? 2 : 1));

interface FeishuTreeNode {
  value: string;
  label: string;
  department_id?: string;
  parent_open_department_id?: string;
  leader_name?: string;
  member_count: number;
  member_count_synced: boolean;
  dept_level: number;
  status: string;
  sync_batch?: string | null;
  updated_time?: string | null;
  children?: FeishuTreeNode[];
}

const treeRef = ref<TreeInstance>();
const treeData = ref<FeishuTreeNode[]>([]);
const treeLoading = ref(false);
const statusLoading = ref(false);
const syncing = ref(false);
const keyword = ref("");
const syncStatus = ref<FeishuSyncStatus>({});
const selectedKey = ref("");
const expandedKeys = ref<string[]>([]);
let expandedBeforeSearch: string[] = [];
let searchActive = false;

const loading = computed(() => treeLoading.value || statusLoading.value);
const flatNodes = computed(() => {
  const result: FeishuTreeNode[] = [];
  const walk = (nodes: FeishuTreeNode[]) => {
    nodes.forEach((node) => {
      result.push(node);
      if (node.children?.length) walk(node.children);
    });
  };
  walk(treeData.value);
  return result;
});
const nodeMap = computed(() => new Map(flatNodes.value.map((node) => [node.value, node])));
const totalCount = computed(() => flatNodes.value.length);
const memberMissingCount = computed(
  () => flatNodes.value.filter((node) => !node.member_count_synced).length
);
const selectedNode = computed(() => nodeMap.value.get(selectedKey.value) ?? null);
const parentNode = computed(() =>
  selectedNode.value?.parent_open_department_id
    ? (nodeMap.value.get(selectedNode.value.parent_open_department_id) ?? null)
    : null
);
const children = computed(() => selectedNode.value?.children ?? []);
const hasSync = computed(() => !!syncStatus.value.last_sync_time);
const matchedCount = computed(() => {
  const term = keyword.value.trim().toLowerCase();
  if (!term) return totalCount.value;
  return flatNodes.value.filter((node) => node.label.toLowerCase().includes(term)).length;
});
const syncLabel = computed(() =>
  hasSync.value
    ? t("module_perf.feishu.currentSync", { time: formatTime(syncStatus.value.last_sync_time) })
    : t("module_perf.feishu.neverSynced")
);

function formatTime(value?: string | null) {
  if (!value) return "—";
  try {
    return formatToDateTime(value, "YYYY-MM-DD HH:mm");
  } catch {
    return "—";
  }
}

function toTreeData(nodes: FeishuDeptItem[]): FeishuTreeNode[] {
  return nodes.map((node) => ({
    value: node.open_department_id ?? node.department_id ?? String(node.id ?? node.name ?? ""),
    label: node.name ?? "",
    department_id: node.department_id,
    parent_open_department_id: node.parent_open_department_id,
    leader_name: node.leader_name,
    member_count: node.member_count ?? 0,
    member_count_synced: !!node.member_count_synced,
    dept_level: node.dept_level ?? 0,
    status: node.status ?? "active",
    sync_batch: node.sync_batch ?? null,
    updated_time: node.updated_time ?? null,
    children: node.children?.length ? toTreeData(node.children) : undefined,
  }));
}

const filterNode: FilterNodeMethodFunction = (value: string, data: Record<string, any>) => {
  if (!value) return true;
  return String(data.label ?? "")
    .toLowerCase()
    .includes(String(value).toLowerCase());
};

function selectNode(node: FeishuTreeNode) {
  selectedKey.value = node.value;
  void nextTick().then(() => treeRef.value?.setCurrentKey(node.value));
}

function handleNodeClick(data: FeishuTreeNode) {
  selectedKey.value = data.value;
}

function handleNodeExpand(data: FeishuTreeNode) {
  if (!expandedKeys.value.includes(data.value)) {
    expandedKeys.value = [...expandedKeys.value, data.value];
  }
}

function handleNodeCollapse(data: FeishuTreeNode) {
  expandedKeys.value = expandedKeys.value.filter((key) => key !== data.value);
}

/** ElTree 没有公开的批量展开 API，用公开的 getNode + Node.expand/collapse 统一处理。 */
function applyExpandedKeys(keys: string[]) {
  const tree = treeRef.value;
  if (!tree) return;
  const expanded = new Set(keys);
  flatNodes.value.forEach((node) => {
    const treeNode = tree.getNode(node.value);
    if (!treeNode) return;
    if (expanded.has(node.value)) treeNode.expand(null, false);
    else treeNode.collapse();
  });
}

function expandAll() {
  const keys = flatNodes.value.filter((node) => node.children?.length).map((node) => node.value);
  applyExpandedKeys(keys);
  expandedKeys.value = keys;
}

function collapseAll() {
  applyExpandedKeys([]);
  expandedKeys.value = [];
}

function selectChild(child: FeishuTreeNode) {
  if (selectedNode.value?.children?.some((item) => item.value === child.value)) {
    const keys = new Set([...expandedKeys.value, selectedNode.value.value]);
    applyExpandedKeys([...keys]);
    expandedKeys.value = [...keys];
  }
  selectNode(child);
}

watch(keyword, (value) => {
  const term = value.trim();
  if (term) {
    if (!searchActive) {
      expandedBeforeSearch = [...expandedKeys.value];
      searchActive = true;
    }
    treeRef.value?.filter(term);
    void nextTick().then(() => applyExpandedKeys(flatNodes.value.map((node) => node.value)));
    return;
  }
  treeRef.value?.filter("");
  if (searchActive) {
    searchActive = false;
    void nextTick().then(() => applyExpandedKeys(expandedBeforeSearch));
  }
});

function ensureSelection() {
  const current = nodeMap.value.get(selectedKey.value);
  if (current) {
    void nextTick().then(() => treeRef.value?.setCurrentKey(selectedKey.value));
    return;
  }
  if (treeData.value.length) {
    selectNode(treeData.value[0]!);
  } else {
    selectedKey.value = "";
  }
}

async function loadTree() {
  treeLoading.value = true;
  try {
    const res = await PerfFeishuAPI.treeFeishuDept();
    treeData.value = toTreeData(res.data.data ?? []);
    ensureSelection();
  } finally {
    treeLoading.value = false;
  }
}

async function loadSyncStatus() {
  statusLoading.value = true;
  try {
    const res = await PerfFeishuAPI.getFeishuSyncStatus();
    syncStatus.value = res.data.data ?? {};
  } finally {
    statusLoading.value = false;
  }
}

async function loadAll() {
  await Promise.all([loadTree(), loadSyncStatus()]);
}

async function handleSync() {
  try {
    await confirmAction(t("module_perf.feishu.syncConfirm"));
  } catch {
    return;
  }
  syncing.value = true;
  try {
    await PerfFeishuAPI.syncFeishuDept();
    ElMessage.success(t("module_perf.feishu.syncSuccess"));
    await loadAll();
  } catch {
    // 用户取消或接口错误（拦截器已提示）；同步接口由飞书集成任务推送数组。
  } finally {
    syncing.value = false;
  }
}

onMounted(loadAll);
</script>

<style scoped>
/* 页面全部使用 Element 主题变量，深浅主题自动适配。 */
.feishu-page {
  gap: 12px;
}

.feishu-toolbar__inner {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  justify-content: space-between;
}

.feishu-toolbar__stats {
  display: flex;
  flex-wrap: wrap;
  gap: 8px 12px;
  align-items: center;
  min-width: 0;
}

.feishu-toolbar__count {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.feishu-toolbar__sync {
  display: inline-flex;
  gap: 6px;
  align-items: center;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.feishu-toolbar__dot {
  width: 6px;
  height: 6px;
  background: var(--el-color-success);
  border-radius: 50%;
}

.feishu-toolbar__sync.is-empty .feishu-toolbar__dot {
  background: var(--el-text-color-placeholder);
}

.feishu-toolbar__sync.is-partial .feishu-toolbar__dot {
  background: var(--el-color-warning);
}

.feishu-toolbar__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  margin-left: auto;
}

.feishu-splitter {
  flex: 1;
  min-height: 0;
}

.feishu-panel-wrap {
  height: 100%;
  min-height: 0;
  padding-right: 6px;
}

.feishu-panel-wrap.is-right {
  padding-right: 0;
  padding-left: 6px;
}

.feishu-panel {
  display: flex;
  flex-direction: column;
  height: 100%;
  overflow: hidden;
}

.panel-header,
.detail-header {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  min-width: 0;
}

.panel-title {
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.panel-actions {
  display: flex;
  gap: 2px;
  align-items: center;
}

.tree-search__hint {
  flex-shrink: 0;
  padding-bottom: 6px;
  margin: 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.tree-scroll {
  flex: 1;
  min-height: 0;
}

.tree-empty {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 180px;
}

.feishu-panel :deep(.el-tree) {
  background: transparent;

  --el-tree-node-hover-bg-color: var(--el-fill-color-light);
}

.feishu-panel :deep(.el-tree-node__content) {
  height: 34px;
  padding-right: 14px;
  border-radius: 6px;
}

.feishu-panel :deep(.el-tree-node.is-current > .el-tree-node__content) {
  color: var(--el-color-primary);
  background: var(--el-color-primary-light-9);
}

.org-tree-node {
  display: flex;
  flex: 1;
  gap: 6px;
  align-items: center;
  min-width: 0;
}

.org-tree-node__icon {
  flex-shrink: 0;
  color: var(--el-text-color-secondary);
}

.feishu-panel :deep(.el-tree-node.is-current) .org-tree-node__icon {
  color: var(--el-color-primary);
}

.org-tree-node__label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-data);
  white-space: nowrap;
}

.org-tree-node__count {
  flex-shrink: 0;
  font-size: var(--font-size-caption);
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-secondary);
}

.org-tree-node__count.is-empty {
  color: var(--el-text-color-placeholder);
}

.detail-header__main {
  min-width: 0;
}

.detail-title {
  margin: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-h2);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.detail-sub {
  margin: 2px 0 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.detail-scroll {
  flex: 1;
  min-height: 0;
}

.detail-content {
  display: flex;
  flex-direction: column;
  gap: 16px;
  padding-bottom: 4px;
}

.detail-descriptions :deep(.el-descriptions__label) {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.detail-descriptions :deep(.el-descriptions__content) {
  font-size: var(--font-size-body);
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
}

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: var(--font-size-caption);
  overflow-wrap: anywhere;
}

.text-muted {
  color: var(--el-text-color-placeholder);
}

.detail-hint {
  display: flex;
  gap: 6px;
  align-items: flex-start;
  padding: 8px 10px;
  margin: 0;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-light);
  border-radius: 6px;
}

.sub-depts__title {
  margin: 0 0 8px;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.sub-depts__title span {
  margin-left: 4px;
  font-size: var(--font-size-caption);
  font-weight: var(--font-weight-regular);
  color: var(--el-text-color-secondary);
}

.sub-depts__list {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(220px, 1fr));
  gap: 6px;
}

.sub-dept {
  display: flex;
  gap: 6px;
  align-items: center;
  min-width: 0;
  padding: 7px 10px;
  color: var(--el-text-color-primary);
  text-align: left;
  cursor: pointer;
  background: var(--el-fill-color-light);
  border: 1px solid transparent;
  border-radius: 6px;
}

.sub-dept:hover {
  background: var(--el-fill-color);
  border-color: var(--el-color-primary-light-5);
}

.sub-dept__name {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-data);
  white-space: nowrap;
}

.sub-dept__meta {
  flex-shrink: 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.sub-dept__meta.is-empty {
  color: var(--el-text-color-placeholder);
}

.detail-empty {
  flex: 1;
}

.sync-panel__title {
  margin: 0 0 10px;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
}

.sync-panel__empty {
  padding: 18px 0;
  margin: 0;
  font-size: var(--font-size-body);
  color: var(--el-text-color-placeholder);
  text-align: center;
}

.sync-panel__hint {
  padding-top: 10px;
  margin: 10px 0 0;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  color: var(--el-text-color-secondary);
  border-top: 1px solid var(--el-border-color-lighter);
}
</style>
