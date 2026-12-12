<template>
  <FaDialog
    ref="dialogRef"
    v-model="open"
    :title="t('module_generator.gencode.importTable')"
    append-to-body
  >
    <FaSearchBar
      bare
      ref="importQueryRef"
      :model-value="query"
      :items="[
        { key: 'table_name', label: t('module_generator.gencode.tableName') },
        { key: 'table_comment', label: t('module_generator.gencode.tableDesc') },
      ]"
      :show-search="false"
      :show-reset="false"
      :show-expand="false"
    >
      <template #table_name>
        <ElInput
          v-model="query.table_name"
          :placeholder="t('module_generator.gencode.tableNamePlaceholder')"
          clearable
          @keyup.enter="emit('query')"
        />
      </template>
      <template #table_comment>
        <ElInput
          v-model="query.table_comment"
          :placeholder="t('module_generator.gencode.tableDescPlaceholder')"
          clearable
          @keyup.enter="emit('query')"
        />
      </template>
      <template #actions>
        <ElButton
          v-hasPerm="['module_generator:dblist:query']"
          type="primary"
          :icon="Search"
          @click="emit('query')"
        >
          {{ t("module_generator.gencode.search") }}
        </ElButton>
        <ElButton
          v-hasPerm="['module_generator:dblist:query']"
          :icon="Refresh"
          @click="emit('reset')"
        >
          {{ t("common.reset") }}
        </ElButton>
      </template>
    </FaSearchBar>
    <FaTable
      disable-row-drag
      empty-height="auto"
      ref="tableRef"
      :data="data"
      height="calc(100vh - 400px)"
      @row-click="onRowClick"
      @selection-change="onSelectionChange"
      class="mb-5"
    >
      <template #empty>
        <ElEmpty :image-size="80" :description="t('cards.empty')" />
      </template>
      <ElTableColumn type="selection" width="55"></ElTableColumn>
      <ElTableColumn
        :label="t('module_generator.gencode.seq')"
        type="index"
        min-width="30"
        align="center"
        fixed
      >
        <template #default="scope">
          <span>
            {{ ((query.page_no ?? 1) - 1) * (query.page_size ?? 10) + scope.$index + 1 }}
          </span>
        </template>
      </ElTableColumn>
      <ElTableColumn
        prop="database_name"
        :label="t('module_generator.gencode.dbName')"
        :show-overflow-tooltip="true"
      ></ElTableColumn>
      <ElTableColumn
        prop="table_name"
        :label="t('module_generator.gencode.tableName')"
        :show-overflow-tooltip="true"
      ></ElTableColumn>
      <ElTableColumn
        prop="table_comment"
        :label="t('module_generator.gencode.tableDesc')"
        :show-overflow-tooltip="true"
      ></ElTableColumn>
      <ElTableColumn
        prop="table_type"
        :label="t('module_generator.gencode.tableType')"
      ></ElTableColumn>
    </FaTable>
    <FaPagination
      v-model:page="query.page_no"
      v-model:limit="query.page_size"
      :total="total"
      @pagination="emit('fetch')"
    />
    <template #footer>
      <div class="dialog-footer">
        <ElButton type="primary" :loading="confirmLoading" @click="emit('confirm')">{{
          t("module_generator.gencode.confirm")
        }}</ElButton>
        <ElButton @click="open = false">{{ t("module_generator.gencode.cancel") }}</ElButton>
      </div>
    </template>
  </FaDialog>
</template>

<script setup lang="ts">
import type { FormInstance, TableInstance } from "element-plus";
import { Search, Refresh } from "@element-plus/icons-vue";
import type { DBTableSchema, GenTablePageQuery } from "@/api/module_generator/gencode";
import FaDialog from "@/components/modal/fa-dialog/index.vue";

const { t } = useI18n();

defineOptions({ name: "ImportDbTableDialog" });

defineProps<{
  data: DBTableSchema[];
  total: number;
  confirmLoading: boolean;
}>();

const open = defineModel<boolean>({ required: true });
const query = defineModel<GenTablePageQuery>("query", { required: true });

interface Emits {
  query: [];
  reset: [];
  confirm: [];
  fetch: [];
  "selection-change": [rows: { table_name: string; table_comment: string }[]];
}

const emit = defineEmits<Emits>();

const importQueryRef = ref<{ ref?: FormInstance }>();
const tableRef = ref<{ elTableRef: TableInstance | null }>();

function onRowClick(row: DBTableSchema) {
  tableRef.value?.elTableRef?.toggleRowSelection(row);
}

function onSelectionChange(selection: DBTableSchema[]) {
  emit(
    "selection-change",
    selection.map((item) => ({
      table_name: item.table_name || "",
      table_comment: item.table_comment || "",
    }))
  );
}

defineExpose({
  resetQueryForm: () => importQueryRef.value?.ref?.resetFields(),
});
</script>
