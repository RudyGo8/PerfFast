<!-- 考核部门树（页面局部组件）：仅负责筛选与选中，数据由页面统一加载 -->
<template>
  <div class="box-border px-1.5 pt-4 pb-3 pl-2.5">
    <FaSearchBar
      bare
      :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #keyword>
        <ElInput v-model="keyword" :placeholder="t('module_perf.dept.name')" clearable>
          <template #prefix>
            <ElIcon class="text-(--el-text-color-placeholder)">
              <Search />
            </ElIcon>
          </template>
        </ElInput>
      </template>
    </FaSearchBar>

    <ElTree
      ref="treeRef"
      class="mt-2.5"
      node-key="value"
      :data="data"
      :props="{ children: 'children', label: 'label', disabled: 'disabled' }"
      :expand-on-click-node="false"
      :filter-node-method="filterNode"
      default-expand-all
      @node-click="handleNodeClick"
    >
      <template #empty>
        <ElEmpty :image-size="80" :description="t('module_perf.dataCenter.common.empty')" />
      </template>
    </ElTree>
  </div>
</template>

<script setup lang="ts">
import { Search } from "@element-plus/icons-vue";
import type { CascaderNode } from "@utils";
import type { FilterNodeMethodFunction, TreeInstance } from "element-plus";

defineOptions({ name: "PerfDeptTree" });

const { t } = useI18n();

const props = withDefaults(
  defineProps<{
    modelValue?: number;
    data?: CascaderNode[];
  }>(),
  {
    modelValue: undefined,
    data: () => [],
  }
);

const emits = defineEmits<{
  "update:modelValue": [value: number | undefined];
  "node-click": [value: number];
}>();

const treeRef = ref<TreeInstance>();
const keyword = ref("");
const deptId = useVModel(props, "modelValue", emits);

watch(keyword, (val) => {
  treeRef.value?.filter(val);
});

const filterNode: FilterNodeMethodFunction = (value: string, data: Record<string, any>) => {
  if (!value) return true;
  return String(data.label ?? "").includes(value);
};

function handleNodeClick(data: Record<string, any>) {
  const value = Number(data.value);
  deptId.value = value;
  emits("node-click", value);
}
</script>
