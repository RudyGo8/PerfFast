<template>
  <div class="flex flex-col h-full" v-loading="loading">
    <div class="mb-3 flex items-center gap-3 shrink-0">
      <ElInput
        v-model="filterText"
        :placeholder="t('shared.navigation.menuTree.searchPlaceholder')"
        clearable
        class="menu-tree-search-input"
        :prefix-icon="Search"
        size="small"
      />
      <ElButton type="primary" size="small" plain @click="toggleExpandAll">
        <template #icon><SwitchIcon /></template>
        {{ isExpanded ? t("common.shrink") : t("common.expand") }}
      </ElButton>
      <ElCheckbox v-model="parentChildLinked">{{
        t("shared.navigation.menuTree.parentChildLinked")
      }}</ElCheckbox>
    </div>

    <ElScrollbar class="flex-1" :native="false">
      <ElTree
        ref="treeRef"
        node-key="id"
        :data="menuTree"
        show-checkbox
        :check-strictly="!parentChildLinked"
        :default-expand-all="isExpanded"
        :filter-node-method="filterNode"
        :props="{ children: 'children', label: 'name' }"
        @expand-change="handleExpandChange"
      >
        <template #default="{ data }">
          <div class="menu-node flex items-center gap-2">
            <FaMenuRouteIcon v-if="data.icon" :icon="data.icon" />
            <span class="node-name" :class="{ 'is-dir': data.type === 1 }">
              {{ data.name }}
            </span>
            <ElTag :type="nodeMeta(data)!.type" size="small" effect="plain" round>
              {{ nodeMeta(data)!.label }}
            </ElTag>
          </div>
        </template>
      </ElTree>
    </ElScrollbar>
  </div>
</template>

<script setup lang="ts">
import { ref, watch, nextTick, shallowRef } from "vue";
import { Search, Switch as SwitchIcon } from "@element-plus/icons-vue";
import { useI18n } from "vue-i18n";
import FaMenuRouteIcon from "@/components/navigation/fa-menu-route-icon/index.vue";

const { t } = useI18n();

defineOptions({ name: "FaMenuTreeTable" });

interface MenuNode {
  id?: number;
  type?: number; // 1=目录 2=菜单 3=按钮 4=链接
  name?: string;
  icon?: string;
  parent_id?: number;
  children?: MenuNode[];
}

interface TreeNode {
  data: MenuNode;
  checked: boolean;
  indeterminate: boolean;
  expanded?: boolean;
  childNodes: TreeNode[];
  parent: TreeNode | null;
  level: number;
}

interface Props {
  menuTree: MenuNode[];
  checkedIds?: number[];
  loading?: boolean;
}

const props = withDefaults(defineProps<Props>(), {
  checkedIds: () => [],
  loading: false,
});

type TagType = "primary" | "success" | "warning" | "danger" | "info";
const NODE_META: Record<number, { type: TagType; label: string }> = {
  1: { type: "warning", label: t("shared.navigation.menuTree.typeDir") },
  2: { type: "primary", label: t("common.menu") },
  3: { type: "success", label: t("shared.navigation.menuTree.typeButton") },
  4: { type: "danger", label: t("shared.navigation.menuTree.typeLink") },
};
const nodeMeta = (n: MenuNode) => NODE_META[n.type ?? 2] ?? NODE_META[2];

const treeRef = ref<any>(null);
const filterText = ref("");
const isExpanded = ref(false);
const parentChildLinked = ref(true);
const expandedKeys = shallowRef<Set<number>>(new Set());

const getNodesMap = () => treeRef.value?.store?.nodesMap as Record<number, TreeNode> | undefined;

function filterNode(value: string, data: any) {
  if (!value) return true;
  return (data.name ?? "").toLowerCase().includes(value.toLowerCase());
}

function setAllExpanded(expanded: boolean) {
  nextTick(() => {
    const nodesMap = getNodesMap();
    if (!nodesMap) return;
    for (const node of Object.values(nodesMap)) {
      node.expanded = expanded;
    }
  });
}

function toggleExpandAll() {
  isExpanded.value = !isExpanded.value;
  setAllExpanded(isExpanded.value);
}

function handleExpandChange(data: MenuNode, expanded: boolean) {
  if (data.id != null) {
    if (expanded) {
      expandedKeys.value.add(data.id);
    } else {
      expandedKeys.value.delete(data.id);
    }
  }
}

function expandMatchingNodes(value: string) {
  nextTick(() => {
    const tree = treeRef.value;
    if (!tree) return;
    const nodesMap = getNodesMap();
    if (!nodesMap) return;

    for (const node of Object.values(nodesMap)) {
      if ((node.data.name ?? "").toLowerCase().includes(value.toLowerCase())) {
        let p: TreeNode | null = node;
        while (p) {
          p.expanded = true;
          p = p.parent;
        }
      }
    }
  });
}

function initFromProps() {
  nextTick(() => {
    const tree = treeRef.value;
    const nodesMap = getNodesMap();
    if (!tree || !nodesMap) return;

    const granted = new Set(props.checkedIds ?? []);
    // 自底向上回显：已授权的节点自身打勾，子节点全选时父级打勾、部分选中时父级半选。
    // 「已授权但没有任何已授权子节点」的菜单/目录保持自身打勾，否则保存时会被悄悄收回。
    const applyState = (node: TreeNode) => {
      const id = node.data.id;
      const children = node.childNodes;
      node.expanded = expandedKeys.value.has(id ?? -1);
      if (!children.length) {
        node.checked = id != null && granted.has(id);
        node.indeterminate = false;
        return;
      }
      children.forEach(applyState);
      const checkedCount = children.filter((child) => child.checked).length;
      const hasIndeterminate = children.some((child) => child.indeterminate);
      const selfOnly = id != null && granted.has(id) && checkedCount === 0 && !hasIndeterminate;
      node.checked = selfOnly || checkedCount === children.length;
      node.indeterminate = !node.checked && (checkedCount > 0 || hasIndeterminate);
    };

    for (const node of Object.values(nodesMap)) {
      // 顶层节点的 parent 是 Tree 内部的根节点（level 0），不是空值
      if (!node.parent || node.parent.level === 0) applyState(node);
    }
  });
}

function getCheckedIds(): number[] {
  const tree = treeRef.value;
  if (!tree) return [];
  const ids = new Set<number>();
  for (const n of (tree.getCheckedNodes() ?? []) as MenuNode[]) {
    if (n.id != null) ids.add(n.id);
  }
  for (const n of (tree.getHalfCheckedNodes() ?? []) as MenuNode[]) {
    if (n.id != null) ids.add(n.id);
  }
  return [...ids];
}

defineExpose({ getCheckedIds, refresh: initFromProps });

watch(
  () => props.menuTree,
  () => initFromProps(),
  { immediate: true }
);
watch(
  () => props.checkedIds,
  () => initFromProps()
);
watch(parentChildLinked, () => initFromProps());
watch(filterText, (val) => {
  treeRef.value?.filter(val);
  if (val) {
    expandMatchingNodes(val);
  }
});
</script>
