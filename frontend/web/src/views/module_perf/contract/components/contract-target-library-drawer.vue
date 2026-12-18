<!--
  从指标库选择指标（右侧抽屉）：目标制定与合约审核共用。

  按部门推荐应用组织 + 全公司通用过滤，支持类型筛选、关键词检索与跨页勾选；
  父组件确认后按所选条目生成 library 来源的目标行。
-->
<template>
  <FaDrawer
    v-model="visible"
    :title="t('module_perf.contractTarget.libraryTitle')"
    size="900px"
    append-to-body
    destroy-on-close
  >
    <FaSearchBar
      bare
      class="mb-3"
      :items="[
        { key: 'indexType', label: t('module_perf.contractTarget.libraryType') },
        { key: 'keyword', label: t('table.searchBar.keyword') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #indexType>
        <ElSelect
          v-model="state.indexType"
          clearable
          :placeholder="t('module_perf.contractTarget.libraryType')"
        >
          <ElOption v-for="opt in typeOptions" :key="opt" :label="opt" :value="opt" />
        </ElSelect>
      </template>
      <template #keyword>
        <ElInput
          v-model="state.keyword"
          clearable
          :placeholder="t('module_perf.contractTarget.librarySearch')"
          @keyup.enter="loadLibrary"
        />
      </template>
      <template #actions>
        <ElButton type="primary" plain @click="loadLibrary">{{
          t("module_perf.contractTarget.search")
        }}</ElButton>
      </template>
    </FaSearchBar>
    <FaTable
      disable-row-drag
      empty-height="auto"
      ref="tableRef"
      v-loading="state.loading"
      :data="pagedItems"
      row-key="id"
      border
      height="460"
      @selection-change="onSelectionChange"
    >
      <ElTableColumn type="selection" width="48" reserve-selection :selectable="canSelectItem" />
      <ElTableColumn
        prop="name"
        :label="t('module_perf.contractTarget.col.index')"
        min-width="220"
        show-overflow-tooltip
      />
      <ElTableColumn
        prop="index_type"
        :label="t('module_perf.contractTarget.col.type')"
        width="150"
      />
      <ElTableColumn
        prop="category"
        :label="t('module_perf.contractTarget.libraryCategory')"
        width="140"
      />
      <ElTableColumn
        v-if="dimensionVisible"
        prop="definition"
        :label="t('module_perf.contractTarget.col.dimension')"
        min-width="260"
        show-overflow-tooltip
      />
      <template #empty>
        <ElEmpty :image-size="60" :description="t('module_perf.contractTarget.libraryEmpty')" />
      </template>
    </FaTable>
    <div class="mt-3 flex flex-wrap items-center justify-between gap-2">
      <span class="text-xs text-(--el-text-color-secondary)">
        {{ t("module_perf.contractTarget.librarySelected", { count: state.selected.length }) }}
      </span>
      <ElPagination
        v-model:current-page="state.page"
        :page-size="LIBRARY_PAGE_SIZE"
        :total="state.items.length"
        layout="prev, pager, next"
        small
        background
      />
    </div>
    <template #footer>
      <div class="flex justify-end gap-2">
        <ElButton @click="visible = false">{{ t("module_perf.contractTarget.cancel") }}</ElButton>
        <ElButton type="primary" @click="confirmLibrary">{{
          t("module_perf.contractTarget.confirm")
        }}</ElButton>
      </div>
    </template>
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfContractTargetLibraryDrawer", inheritAttrs: false });

import { computed, reactive, ref, watch } from "vue";
import { ElMessage } from "element-plus";
import type { TableInstance } from "element-plus";
import PerfContractAPI, { type PerfContractLibraryOption } from "@/api/module_perf/contract";

const props = withDefaults(
  defineProps<{
    deptId?: number;
    periodId?: number;
    /** 可选指标类型（手工可新增的四类口径） */
    typeOptions: string[];
    /** 受限角色可写的指标类型；null/undefined 表示不限 */
    writeTypes?: string[] | null;
    /** 字段权限矩阵是否允许查看定义列 */
    dimensionVisible?: boolean;
    /** 是否允许展示并选择带定义的指标（目标页按字段权限收紧） */
    dimensionEditable?: boolean;
  }>(),
  { dimensionVisible: true, dimensionEditable: true, writeTypes: null }
);

const emit = defineEmits<{
  confirm: [items: PerfContractLibraryOption[]];
}>();

const { t } = useI18n();
const visible = defineModel<boolean>({ default: false });
const LIBRARY_PAGE_SIZE = 10;
const tableRef = ref<{ elTableRef: TableInstance | null } | null>(null);
const state = reactive({
  loading: false,
  indexType: "",
  keyword: "",
  page: 1,
  items: [] as PerfContractLibraryOption[],
  selected: [] as PerfContractLibraryOption[],
});
const pagedItems = computed(() =>
  state.items.slice((state.page - 1) * LIBRARY_PAGE_SIZE, state.page * LIBRARY_PAGE_SIZE)
);

watch(visible, (open) => {
  if (!open) return;
  state.indexType = props.writeTypes != null ? (props.typeOptions[0] ?? "") : "";
  state.keyword = "";
  state.page = 1;
  state.selected = [];
  tableRef.value?.elTableRef?.clearSelection();
  void loadLibrary();
});

async function loadLibrary(): Promise<void> {
  state.loading = true;
  try {
    const res = await PerfContractAPI.libraryOptions({
      dept_id: props.deptId,
      period_id: props.periodId,
      index_type: state.indexType || undefined,
      keyword: state.keyword.trim() || undefined,
    });
    state.items = res.data.data ?? [];
    state.page = 1;
    state.selected = [];
    tableRef.value?.elTableRef?.clearSelection();
  } catch {
    state.items = [];
    ElMessage.error(t("module_perf.pageState.errorDesc"));
  } finally {
    state.loading = false;
  }
}

function onSelectionChange(selected: PerfContractLibraryOption[]): void {
  state.selected = selected;
}

function canSelectItem(item: PerfContractLibraryOption): boolean {
  return props.writeTypes != null
    ? props.writeTypes.includes(item.index_type)
    : item.definition == null || props.dimensionEditable;
}

function confirmLibrary(): void {
  const selected = state.selected.filter(canSelectItem);
  if (!selected.length) {
    ElMessage.warning(t("module_perf.contractTarget.libraryEmpty"));
    return;
  }
  emit("confirm", selected);
  visible.value = false;
}
</script>
