<!-- 飞书部门：全公司通讯录镜像（只读树）+ 同步 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-card-xs mt-0 shrink-0" shadow="hover">
      <template #header>
        <div class="flex flex-wrap items-center justify-between gap-2">
          <h3>{{ t("module_perf.feishu.title") }}</h3>
          <div class="flex items-center gap-2">
            <ElButton :icon="Refresh" :loading="treeLoading" @click="loadAll">
              {{ t("module_perf.feishu.refresh") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:feishu:sync'"
              type="primary"
              plain
              :icon="Refresh"
              :loading="syncing"
              @click="handleSync"
            >
              {{ t("module_perf.feishu.sync") }}
            </ElButton>
          </div>
        </div>
      </template>
      <FaDescriptions :column="4" :data="syncStatus" :items="syncItems" :scrollbar="false" />
    </ElCard>

    <ElCard class="fa-table-card">
      <div class="flex flex-wrap items-center justify-between gap-2 px-4 pt-2">
        <ElInput
          v-model="keyword"
          class="max-w-[240px]"
          size="small"
          placeholder="部门名称"
          clearable
        >
          <template #prefix>
            <ElIcon class="text-(--el-text-color-placeholder)">
              <Search />
            </ElIcon>
          </template>
        </ElInput>
        <span class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.feishu.nodeCount", { count: nodeCount }) }}
        </span>
      </div>
      <ElScrollbar class="min-h-0 flex-1 px-4 pt-2">
        <ElTree
          ref="treeRef"
          v-loading="treeLoading"
          node-key="value"
          :data="treeData"
          :props="{ children: 'children', label: 'label' }"
          :expand-on-click-node="false"
          :filter-node-method="filterNode"
        >
          <template #default="{ data }">
            <span class="inline-flex items-center gap-2">
              <span>{{ data.label }}</span>
              <ElTag size="small" type="info">{{ data.member_count ?? 0 }} 人</ElTag>
              <span v-if="data.leader_name" class="text-xs text-(--el-text-color-secondary)">
                负责人：{{ data.leader_name }}
              </span>
            </span>
          </template>
          <template #empty>
            <ElEmpty :image-size="80" description="暂无数据" />
          </template>
        </ElTree>
      </ElScrollbar>
    </ElCard>
  </div>
</template>

<script setup lang="ts">
defineOptions({
  name: "ModulePerfFeishu",
  inheritAttrs: false,
});

import { Refresh, Search } from "@element-plus/icons-vue";
import PerfFeishuAPI, {
  type FeishuDeptItem,
  type FeishuSyncStatus,
} from "@/api/module_perf/feishu";
import FaDescriptions, {
  type DescriptionsItem,
} from "@/components/display/fa-descriptions/index.vue";
import type { FilterNodeMethodFunction, TreeInstance } from "element-plus";
import { ElMessage } from "element-plus";

const { t } = useI18n();

interface FeishuTreeNode {
  value: string;
  label: string;
  member_count?: number;
  leader_name?: string;
  children?: FeishuTreeNode[];
}

const treeRef = ref<TreeInstance>();
const treeData = ref<FeishuTreeNode[]>([]);
const treeLoading = ref(false);
const syncing = ref(false);
const keyword = ref("");
const syncStatus = ref<FeishuSyncStatus>({});

const syncItems: DescriptionsItem[] = [
  { label: "同步批次", prop: "sync_batch" },
  { label: "同步状态", prop: "status" },
  { label: "开始时间", prop: "started_time" },
  { label: "结束时间", prop: "finished_time" },
  { label: "部门总数", prop: "total" },
  { label: "新增", prop: "created" },
  { label: "更新", prop: "updated" },
  { label: "跳过", prop: "skipped" },
];

const nodeCount = computed(() => {
  const count = (nodes: FeishuTreeNode[]): number =>
    nodes.reduce((sum, node) => sum + 1 + count(node.children ?? []), 0);
  return count(treeData.value);
});

function toTreeData(nodes: FeishuDeptItem[]): FeishuTreeNode[] {
  return nodes.map((node) => ({
    value: node.open_department_id ?? String(node.id ?? node.name ?? ""),
    label: node.name ?? "",
    member_count: node.member_count,
    leader_name: node.leader_name,
    children: node.children?.length ? toTreeData(node.children) : undefined,
  }));
}

const filterNode: FilterNodeMethodFunction = (value: string, data: Record<string, any>) => {
  if (!value) return true;
  return String(data.label ?? "").includes(value);
};

watch(keyword, (val) => {
  treeRef.value?.filter(val);
});

async function loadTree() {
  treeLoading.value = true;
  try {
    const res = await PerfFeishuAPI.treeFeishuDept();
    treeData.value = toTreeData(res.data.data ?? []);
  } finally {
    treeLoading.value = false;
  }
}

async function loadSyncStatus() {
  const res = await PerfFeishuAPI.getFeishuSyncStatus();
  syncStatus.value = res.data.data ?? {};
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
  } finally {
    syncing.value = false;
  }
}

onMounted(loadAll);
</script>
