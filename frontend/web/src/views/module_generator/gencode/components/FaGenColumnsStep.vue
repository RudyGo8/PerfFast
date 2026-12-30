<template>
  <div>
    <ElAlert
      v-if="info.sub && !info.master_sub_hint && info.sub_table_name"
      class="mb-3"
      type="success"
      :closable="false"
      show-icon
      :title="t('module_generator.gencode.masterSubAlert')"
    />
    <ElAlert
      v-else-if="info.master_sub_hint"
      class="mb-3"
      type="warning"
      :closable="false"
      show-icon
      :title="info.master_sub_hint"
    />
    <ElAlert
      v-if="columnKeyword.trim() && displayColumns.length === 0 && (info.columns?.length ?? 0) > 0"
      class="mb-2"
      type="warning"
      :closable="false"
      show-icon
      :title="t('module_generator.gencode.noMatchColumns')"
    />
    <div class="mt-3 mb-2.5 flex flex-wrap items-center gap-2">
      <FaSearchBar
        bare
        :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
        :show-search="false"
        :show-reset="false"
        :show-expand="false"
      >
        <template #keyword>
          <ElInput
            v-model="columnKeyword"
            clearable
            :placeholder="t('module_generator.gencode.filterColumns')"
            :prefix-icon="Search"
          />
        </template>
      </FaSearchBar>
      <span class="text-xs text-(--el-text-color-secondary) select-none">{{
        t("module_generator.gencode.bulkSet")
      }}</span>
      <ElSpace size="small">
        <ElDropdown>
          <ElButton size="small" type="primary" plain>{{ t("common.query") }}</ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem @click="bulkSet('is_query', true)">{{
                t("module_generator.gencode.selectAll")
              }}</ElDropdownItem>
              <ElDropdownItem @click="bulkSet('is_query', false)">{{
                t("module_generator.gencode.deselectAll")
              }}</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <ElDropdown>
          <ElButton size="small" type="success" plain>{{
            t("module_generator.gencode.list")
          }}</ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem @click="bulkSet('is_list', true)">{{
                t("module_generator.gencode.selectAll")
              }}</ElDropdownItem>
              <ElDropdownItem @click="bulkSet('is_list', false)">{{
                t("module_generator.gencode.deselectAll")
              }}</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <ElDropdown>
          <ElButton size="small" type="warning" plain>{{
            t("module_generator.gencode.add")
          }}</ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem @click="bulkSet('is_insert', true)">{{
                t("module_generator.gencode.selectAll")
              }}</ElDropdownItem>
              <ElDropdownItem @click="bulkSet('is_insert', false)">{{
                t("module_generator.gencode.deselectAll")
              }}</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
        <ElDropdown>
          <ElButton size="small" type="danger" plain>{{ t("common.edit") }}</ElButton>
          <template #dropdown>
            <ElDropdownMenu>
              <ElDropdownItem @click="bulkSet('is_edit', true)">{{
                t("module_generator.gencode.selectAll")
              }}</ElDropdownItem>
              <ElDropdownItem @click="bulkSet('is_edit', false)">{{
                t("module_generator.gencode.deselectAll")
              }}</ElDropdownItem>
            </ElDropdownMenu>
          </template>
        </ElDropdown>
      </ElSpace>
    </div>
    <div class="data-table__content">
      <FaTable
        disable-row-drag
        empty-height="auto"
        ref="dragTable"
        v-loading="loading"
        :data="displayColumns"
        row-key="id"
        :height="tableHeight"
        highlight-current-row
        border
        stripe
      >
        <template #empty>
          <ElEmpty :image-size="80" :description="t('cards.empty')" />
        </template>
        <ElTableColumn :label="t('module_generator.gencode.drag')" width="56" fixed align="center">
          <template #default>
            <span
              class="gencode-drag-handle inline-flex items-center justify-center w-7 h-5.5 text-sm leading-none text-(--el-text-color-secondary) cursor-grab select-none"
              :class="{
                disabled: !!columnKeyword.trim(),
                'cursor-not-allowed opacity-35': !!columnKeyword.trim(),
              }"
              :title="t('module_generator.gencode.dragSort')"
            >
              <ElIcon><Rank /></ElIcon>
            </span>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.seq')" type="index" width="60" fixed />
        <ElTableColumn
          :label="t('module_generator.gencode.columnName')"
          prop="column_name"
          min-width="60"
          :show-overflow-tooltip="true"
        />
        <ElTableColumn
          :label="t('module_generator.gencode.type')"
          prop="column_type"
          min-width="60"
          :show-overflow-tooltip="true"
        />
        <ElTableColumn
          :label="t('module_generator.gencode.length')"
          prop="column_length"
          width="80"
          :show-overflow-tooltip="true"
        >
          <template #default="scope">
            <ElInput v-model="scope.row.column_length" :disabled="!!scope.row.is_pk" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.comment')" min-width="60">
          <template #default="scope">
            <ElInput v-model="scope.row.column_comment"></ElInput>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.backendType')" min-width="60">
          <template #default="scope">
            <ElSelect v-model="scope.row.python_type">
              <ElOption label="str" value="str" />
              <ElOption label="int" value="int" />
              <ElOption label="float" value="float" />
              <ElOption label="Decimal" value="Decimal" />
              <ElOption label="date" value="date" />
              <ElOption label="time" value="time" />
              <ElOption label="datetime" value="datetime" />
              <ElOption label="bytes" value="bytes" />
              <ElOption label="dict" value="dict" />
              <ElOption label="list" value="list" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.backendField')" min-width="60">
          <template #default="scope">
            <ElInput v-model="scope.row.python_field"></ElInput>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.add')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_insert" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('common.edit')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_edit" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.list')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_list" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('common.query')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_query" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.queryType')" min-width="60">
          <template #default="scope">
            <ElSelect v-model="scope.row.query_type">
              <ElOption label="=" value="EQ" />
              <ElOption label="!=" value="NE" />
              <ElOption label=">" value="GT" />
              <ElOption label=">=" value="GTE" />
              <ElOption label="<" value="LT" />
              <ElOption label="<=" value="LTE" />
              <ElOption label="LIKE" value="LIKE" />
              <ElOption label="BETWEEN" value="BETWEEN" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn
          :label="t('module_generator.gencode.defaultValue')"
          prop="column_default"
          min-width="60"
          :show-overflow-tooltip="true"
        >
          <template #default="scope">
            <ElInput v-model="scope.row.column_default" :disabled="!!scope.row.is_pk" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.autoIncrement')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_increment" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.nullable')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_nullable" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.unique')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_unique" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.primaryKey')" width="60">
          <template #default="scope">
            <ElCheckbox v-model="scope.row.is_pk" />
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.formType')">
          <template #default="scope">
            <ElSelect v-model="scope.row.html_type">
              <ElOption :label="t('module_generator.gencode.htmlInput')" value="input" />
              <ElOption :label="t('module_generator.gencode.htmlTextarea')" value="textarea" />
              <ElOption :label="t('module_generator.gencode.htmlSelect')" value="select" />
              <ElOption :label="t('module_generator.gencode.htmlRadio')" value="radio" />
              <ElOption :label="t('module_generator.gencode.htmlCheckbox')" value="checkbox" />
              <ElOption :label="t('module_generator.gencode.htmlDatetime')" value="datetime" />
              <ElOption :label="t('module_generator.gencode.htmlImage')" value="imageUpload" />
              <ElOption :label="t('module_generator.gencode.htmlFile')" value="fileUpload" />
              <ElOption :label="t('module_generator.gencode.htmlEditor')" value="editor" />
            </ElSelect>
          </template>
        </ElTableColumn>
        <ElTableColumn :label="t('module_generator.gencode.dictType')" fixed="right">
          <template #default="scope">
            <ElSelect
              v-model="scope.row.dict_type"
              clearable
              filterable
              :placeholder="t('common.selectText')"
            >
              <ElOption
                v-for="dict in dictOptions"
                :key="dict.dict_type"
                :label="dict.dict_name"
                :value="dict.dict_type || ''"
              >
                <span :style="'float: left'">{{ dict.dict_name }}</span>
                <span
                  :style="'float: right; font-size: var(--font-size-data); color: var(--vi-ink-3)'"
                >
                  {{ dict.dict_type }}
                </span>
              </ElOption>
            </ElSelect>
          </template>
        </ElTableColumn>
      </FaTable>
    </div>
  </div>
</template>

<script setup lang="ts">
import { Rank, Search } from "@element-plus/icons-vue";
import { useDraggable } from "vue-draggable-plus";
import type { GenTableSchema, GenTableColumnSchema } from "@/api/module_generator/gencode";
import type { DictTable } from "@/api/module_system/dict";

const { t } = useI18n();

defineOptions({ name: "GenColumnsStep" });

const info = defineModel<GenTableSchema>("info", { required: true });

defineProps<{
  dictOptions: DictTable[];
  loading: boolean;
  bulkSet: (field: string | string[], value: unknown) => void;
}>();

const columnKeyword = ref("");
const dragTable = ref<any>(null);
const dragContainer = ref<HTMLElement | null>(null);
let draggableApi: { destroy?: () => void; pause?: () => void; start?: () => void } | null = null;

// 计算表格高度：视口高度 - 顶部导航栏 - 步骤条 - 提示文字 - 筛选栏 - 底部按钮 - 边距
// 大约：60(顶部) + 60(步骤) + 30(提示) + 50(筛选) + 80(底部按钮) + 100(边距) = 380px
const tableHeight = computed(() => {
  return "calc(100vh - 270px)"; // -80 底部按钮
});

const columnsModel = computed({
  get: () => info.value.columns || [],
  set: (v) => {
    info.value.columns = v as GenTableColumnSchema[];
  },
});

const displayColumns = computed(() => {
  const cols = info.value.columns || [];
  const q = columnKeyword.value.trim().toLowerCase();
  if (!q) return cols;
  return cols.filter((c) => {
    const name = String(c.column_name ?? "").toLowerCase();
    const comment = String(c.column_comment ?? "").toLowerCase();
    return name.includes(q) || comment.includes(q);
  });
});

function syncSortNumbers() {
  const cols = columnsModel.value || [];
  cols.forEach((c, idx) => {
    c.sort = idx + 1;
  });
}

async function setupRowDraggable() {
  // 筛选状态下禁用拖拽：displayColumns 是子集，直接拖拽会导致索引映射混乱
  if (columnKeyword.value.trim()) {
    draggableApi?.destroy?.();
    draggableApi = null;
    dragContainer.value = null;
    return;
  }

  await nextTick();
  const el = dragTable.value?.$el as HTMLElement | undefined;
  const tbody = el?.querySelector?.(".el-table__body-wrapper tbody") as HTMLElement | null;
  if (!tbody) return;
  dragContainer.value = tbody;

  // 重新绑定
  draggableApi?.destroy?.();
  draggableApi = useDraggable(dragContainer, columnsModel, {
    animation: 150,
    draggable: "tr",
    handle: ".gencode-drag-handle:not(.disabled)",
    onEnd() {
      syncSortNumbers();
    },
  });
}

onMounted(() => {
  void setupRowDraggable();
});

watch(
  () => [columnKeyword.value, (info.value.columns || []).length],
  async () => {
    await setupRowDraggable();
  }
);

onBeforeUnmount(() => {
  draggableApi?.destroy?.();
  draggableApi = null;
});
</script>
