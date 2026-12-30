<!-- 字典数据面板（内嵌版）：替换原来的 DataDrawer，直接嵌入页面右侧 -->
<template>
  <div class="dict-data-panel flex-1 flex flex-col min-h-0 overflow-hidden">
    <!-- 未选择字典类型时的占位提示 -->
    <div
      v-if="!dictTypeId"
      class="flex-1 flex flex-col items-center justify-center text-gray-400 select-none"
    >
      <div class="text-6xl mb-4 opacity-30">
        <svg
          width="80"
          height="80"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          stroke-width="1.2"
          stroke-linecap="round"
          stroke-linejoin="round"
        >
          <path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20" />
          <path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z" />
          <line x1="8" y1="9" x2="16" y2="9" />
          <line x1="8" y1="13" x2="14" y2="13" />
        </svg>
      </div>
      <p class="text-sm">{{ t("module_system.dict.empty.selectType") }}</p>
      <p class="text-xs mt-1 opacity-50">{{ t("module_system.dict.empty.selectHint") }}</p>
    </div>
    <template v-else>
      <FaCard class="fa-table-card" :style="{ 'margin-top': '0' }">
        <template #header>
          <div class="flex items-center">
            <h3>{{ t("module_system.dict.panel.title", { name: dictLabel }) }}</h3>
            <span class="text-sm font-normal text-gray-400 ml-1">({{ dictType }})</span>
          </div>
        </template>

        <div class="mb-3">
          <FaSearchBar
            v-show="showSearchBar"
            ref="searchBarRef"
            v-model="searchForm"
            :items="dictDataSearchItems"
            :rules="searchBarRules"
            :is-expand="false"
            :show-expand="true"
            :show-reset="true"
            :show-search="true"
            :disabled-search="false"
            :default-expanded="false"
            @search="handleSearchBarSearch"
            @reset="onResetSearch"
          />
        </div>

        <FaTableHeader
          v-model:columns="columnChecks"
          v-model:showSearchBar="showSearchBar"
          :loading="loading"
          @refresh="refreshData"
        >
          <template #left>
            <ElButton
              v-hasPerm="['module_system:dict_data:create']"
              type="primary"
              @click="handleAdd"
            >
              {{ t("module_system.dict.action.add") }}</ElButton
            >
          </template>
        </FaTableHeader>

        <FaTable
          ref="faTableRef"
          :loading="loading"
          :data="data"
          :columns="columns"
          :pagination="pagination"
          @pagination:size-change="handleSizeChange"
          @pagination:current-change="handleCurrentChange"
        />
      </FaCard>

      <FaDialog
        v-model="dialogVisible.visible"
        :title="dialogVisible.title"
        width="720px"
        dialog-class="crud-embed-dialog"
        modal-class="crud-embed-dialog"
        :form-mode="dialogVisible.type"
        :confirm-loading="submitLoading"
        @cancel="handleCloseDialog"
        @close="handleCloseDialog"
        @confirm="handleSubmit()"
      >
        <template v-if="dialogVisible.type === 'detail'">
          <FaDescriptions
            :column="4"
            :data="detailFormData"
            :items="dictDataDetailItems"
            max-height="70vh"
          />
        </template>
        <template v-else>
          <FaForm
            :key="dictDataFormRenderKey"
            scrollbar
            max-height="70vh"
            ref="dataFormRef"
            v-model="formData"
            :items="dictDataDialogFormItems"
            :rules="rules"
            label-suffix=":"
            :label-width="100"
            label-position="right"
            :span="24"
            :gutter="16"
            :show-reset="false"
            :show-submit="false"
            class="crud-dialog-art-form"
          >
            <template #css_class>
              <ElSelect
                v-model="formData.css_class"
                :placeholder="t('module_system.dict.form.cssPlaceholder')"
                clearable
                filterable
                allow-create
                default-first-option
              >
                <ElOption value="primary" :label="t('module_system.dict.tag.primary')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('primary')">
                    {{ t("module_system.dict.tag.primary") }}
                  </span>
                </ElOption>
                <ElOption value="success" :label="t('module_system.dict.tag.success')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('success')">
                    {{ t("module_system.dict.tag.success") }}
                  </span>
                </ElOption>
                <ElOption value="warning" :label="t('module_system.dict.tag.warning')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('warning')">
                    {{ t("module_system.dict.tag.warning") }}
                  </span>
                </ElOption>
                <ElOption value="danger" :label="t('module_system.dict.tag.danger')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('danger')">
                    {{ t("module_system.dict.tag.danger") }}
                  </span>
                </ElOption>
                <ElOption value="info" :label="t('module_system.dict.tag.info')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('info')">
                    {{ t("module_system.dict.tag.info") }}
                  </span>
                </ElOption>
              </ElSelect>
            </template>
            <template #list_class>
              <ElSelect
                v-model="formData.list_class"
                :placeholder="t('module_system.dict.form.listClassPlaceholder')"
                clearable
              >
                <ElOption value="default" :label="t('module_system.dict.tag.default')">
                  <span class="tag-option-preview tag-option-preview--default">{{
                    t("module_system.dict.tag.default")
                  }}</span>
                </ElOption>
                <ElOption value="primary" :label="t('module_system.dict.tag.primary')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('primary')">
                    {{ t("module_system.dict.tag.primary") }}
                  </span>
                </ElOption>
                <ElOption value="success" :label="t('module_system.dict.tag.success')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('success')">
                    {{ t("module_system.dict.tag.success") }}
                  </span>
                </ElOption>
                <ElOption value="warning" :label="t('module_system.dict.tag.warning')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('warning')">
                    {{ t("module_system.dict.tag.warning") }}
                  </span>
                </ElOption>
                <ElOption value="danger" :label="t('module_system.dict.tag.danger')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('danger')">
                    {{ t("module_system.dict.tag.danger") }}
                  </span>
                </ElOption>
                <ElOption value="info" :label="t('module_system.dict.tag.info')">
                  <span class="tag-option-preview" :style="getTagPreviewStyle('info')">
                    {{ t("module_system.dict.tag.info") }}
                  </span>
                </ElOption>
              </ElSelect>
            </template>
          </FaForm>
        </template>
      </FaDialog>
    </template>
  </div>
</template>

<script setup lang="ts">
import DictAPI, {
  type DictDataForm,
  type DictDataPageQuery,
  type DictDataTable,
} from "@/api/module_system/dict";
import { renderTableOperationCell, resolveStatusColumns, type TableOperationAction } from "@utils";
import { useDictStore } from "@stores";
import type { SearchFormItem } from "@/components/forms/fa-search-bar/index.vue";
import type FaSearchBar from "@/components/forms/fa-search-bar/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaTableHeader from "@/components/tables/fa-table-header/index.vue";

const { t } = useI18n();

defineOptions({ name: "DictDataPanel", inheritAttrs: false });

const props = defineProps<{
  dictType: string;
  dictLabel: string;
  dictTypeId: number;
}>();

const TAG_TYPE_STYLE_MAP: Record<string, { background: string; color: string; border: string }> = {
  primary: {
    background: "var(--el-color-primary-light-9)",
    color: "var(--el-color-primary)",
    border: "var(--el-color-primary-light-7)",
  },
  success: {
    background: "var(--el-color-success-light-9)",
    color: "var(--el-color-success)",
    border: "var(--el-color-success-light-7)",
  },
  warning: {
    background: "var(--el-color-warning-light-9)",
    color: "var(--el-color-warning)",
    border: "var(--el-color-warning-light-7)",
  },
  danger: {
    background: "var(--el-color-danger-light-9)",
    color: "var(--el-color-danger)",
    border: "var(--el-color-danger-light-7)",
  },
  info: {
    background: "var(--el-color-info-light-9)",
    color: "var(--el-color-info)",
    border: "var(--el-color-info-light-7)",
  },
};

const dictStore = useDictStore();

function getTagPreviewStyle(value?: string) {
  const preset = value ? TAG_TYPE_STYLE_MAP[value] : undefined;
  if (preset) {
    return {
      backgroundColor: preset.background,
      color: preset.color,
      borderColor: preset.border,
    };
  }
  if (!value) return {};
  return {
    backgroundColor: value,
    color: "var(--vi-white)",
    borderColor: value,
  };
}

type DictDataSearchForm = {
  dict_label?: string;
  status?: number;
  created_time?: string[];
};

async function fetchDictDataListMerged(params: Record<string, unknown>) {
  const q: DictDataPageQuery = {
    page_no: Number(params.current) || Number(params.page_no) || 1,
    page_size: Number(params.size) || Number(params.page_size) || 20,
    dict_label: params.dict_label as string | undefined,
    dict_type: props.dictType,
    dict_type_id: props.dictTypeId,
    status:
      params.status !== undefined && params.status !== null ? Number(params.status) : undefined,
  };
  return DictAPI.listDictData(q);
}

const searchForm = ref<DictDataSearchForm>({
  dict_label: undefined,
  status: undefined,
  created_time: undefined,
});

const showSearchBar = ref(true);
const searchBarRef = ref<InstanceType<typeof FaSearchBar> | null>(null);
const searchBarRules: Record<string, unknown> = {};

const STATUS_OPTIONS = [
  { label: t("module_system.dict.status.enabled"), value: 0 },
  { label: t("module_system.dict.status.disabled"), value: 1 },
] as const;

const dictDataSearchItems = computed<SearchFormItem[]>(() => [
  {
    label: t("module_system.dict.label.dictLabel"),
    key: "dict_label",
    type: "input",
    placeholder: t("module_system.dict.form.labelPlaceholder"),
    clearable: true,
    span: 9,
  },
  {
    label: t("module_system.dict.label.status"),
    key: "status",
    type: "select",
    props: {
      placeholder: t("module_system.dict.form.statusPlaceholder"),
      options: STATUS_OPTIONS,
      clearable: true,
    },
    span: 9,
  },
]);

const faTableRef = ref<{ elTableRef?: { clearSelection: () => void } } | null>(null);

const statusUpdating = ref<Set<number>>(new Set());

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  resetSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: fetchDictDataListMerged,
    apiParams: {
      page_no: 1,
      page_size: 20,
      dict_type: props.dictType,
      dict_type_id: props.dictTypeId,
    },
    columnsFactory: resolveStatusColumns<DictDataTable>(() => [
      {
        type: "globalIndex",
        width: 56,
        label: t("module_system.dict.label.index"),
        align: "right",
      },
      {
        prop: "dict_label",
        label: t("module_system.dict.label.label"),
        minWidth: 150,
        showOverflowTooltip: true,
      },
      {
        prop: "dict_value",
        label: t("module_system.dict.label.value"),
        minWidth: 100,
        showOverflowTooltip: true,
      },
      { prop: "dict_sort", label: t("module_system.dict.label.order"), width: 72, align: "right" },
      {
        prop: "is_default",
        label: t("module_system.dict.label.isDefault"),
        width: 100,
        status: {
          true: { type: "success", text: t("module_system.dict.bool.yes") },
          false: { type: "danger", text: t("module_system.dict.bool.no") },
        },
      },
      {
        prop: "status",
        label: t("module_system.dict.label.status"),
        width: 80,
        formatter: (row: DictDataTable) =>
          h(ElSwitch, {
            modelValue: row.status ?? 0,
            "onUpdate:modelValue": (val: string | number | boolean) =>
              handleStatusChange(row.id!, Number(val)),
            activeValue: 0,
            inactiveValue: 1,
            loading: statusUpdating.value.has(row.id!),
            inlinePrompt: true,
          }),
      },
      {
        prop: "operation",
        label: t("module_system.dict.label.actions"),
        width: 220,
        fixed: "right",
        align: "center",
        formatter: (row: DictDataTable) => formatDictDataOperationCell(row),
      },
    ]),
  },
});

const { dialogVisible } = useCrudDialog();

const detailFormData = ref<DictDataTable>({});

const dictDataDetailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] =
  [
    { label: t("module_system.dict.detail.dataLabel"), prop: "dict_label" },
    { label: t("module_system.dict.detail.dataType"), prop: "dict_type" },
    { label: t("module_system.dict.detail.dataValue"), prop: "dict_value" },
    {
      label: t("module_system.dict.label.isDefault"),
      prop: "is_default",
      tag: {
        map: {
          true: { type: "success", text: t("module_system.dict.bool.yes") },
          false: { type: "danger", text: t("module_system.dict.bool.no") },
        },
      },
    },
    {
      label: t("module_system.dict.label.status"),
      prop: "status",
      tag: {
        map: {
          "0": { type: "success", text: t("module_system.dict.status.enabled") },
          "1": { type: "danger", text: t("module_system.dict.status.disabled") },
        },
      },
    },
    { label: t("module_system.dict.label.order"), prop: "dict_sort" },
    { label: t("module_system.dict.label.description"), prop: "description" },
  ];

const formData = ref<DictDataForm>({
  id: undefined,
  dict_sort: 1,
  dict_label: "",
  dict_value: "",
  dict_type: "",
  css_class: "",
  list_class: undefined,
  is_default: false,
  status: 0,
  description: "",
  dict_type_id: undefined,
});

const rules = reactive({
  dict_label: [
    { required: true, message: t("module_system.dict.form.labelPlaceholder"), trigger: "blur" },
  ],
  dict_type: [
    { required: true, message: t("module_system.dict.form.typePlaceholder"), trigger: "blur" },
  ],
  dict_value: [
    { required: true, message: t("module_system.dict.form.dictValueRequired"), trigger: "blur" },
  ],
  status: [
    { required: true, message: t("module_system.dict.form.statusPlaceholder"), trigger: "blur" },
  ],
  dict_sort: [
    { required: true, message: t("module_system.dict.form.orderPlaceholder"), trigger: "blur" },
  ],
  is_default: [
    { required: true, message: t("module_system.dict.form.isDefaultPlaceholder"), trigger: "blur" },
  ],
});

const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const dictDataFormRenderKey = ref(0);

const dictDataDialogFormItems = computed<FormItem[]>(() => [
  {
    label: t("module_system.dict.detail.dataType"),
    key: "dict_type",
    type: "input",
    props: {
      placeholder: t("module_system.dict.form.dataTypePlaceholder"),
      maxlength: 50,
      disabled: true,
    },
  },
  {
    label: t("module_system.dict.detail.dataLabel"),
    key: "dict_label",
    type: "input",
    props: { placeholder: t("module_system.dict.form.dataLabelPlaceholder"), maxlength: 255 },
  },
  {
    label: t("module_system.dict.detail.dataValue"),
    key: "dict_value",
    type: "input",
    props: { placeholder: t("module_system.dict.form.dataValuePlaceholder"), maxlength: 255 },
  },
  {
    label: t("module_system.dict.form.cssClass"),
    key: "css_class",
    type: "input",
  },
  {
    label: t("module_system.dict.form.listClass"),
    key: "list_class",
    type: "input",
  },
  {
    label: t("module_system.dict.label.isDefault"),
    key: "is_default",
    type: "radiogroup",
    props: {
      options: [
        { label: t("module_system.dict.bool.yes"), value: true },
        { label: t("module_system.dict.bool.no"), value: false },
      ],
    },
  },
  {
    label: t("module_system.dict.label.order"),
    key: "dict_sort",
    type: "number",
    props: {
      controlsPosition: "right",
      min: 1,
      style: { width: "100px" },
    },
  },
  {
    label: t("module_system.dict.label.status"),
    key: "status",
    type: "switch",
    props: {
      activeValue: 0,
      inactiveValue: 1,
      inlinePrompt: true,
    },
  },
  {
    label: t("module_system.dict.label.description"),
    key: "description",
    type: "input",
    props: {
      type: "textarea",
      rows: 4,
      maxlength: 100,
      showWordLimit: true,
      placeholder: t("module_system.dict.form.descPlaceholder"),
    },
  },
]);

function createInitialFormData(): DictDataForm {
  return {
    id: undefined,
    dict_sort: 1,
    dict_label: "",
    dict_value: "",
    dict_type: "",
    css_class: "",
    list_class: undefined,
    is_default: false,
    status: 0,
    description: "",
    dict_type_id: props.dictTypeId,
  };
}

const initialFormData = createInitialFormData();

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<DictDataForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey: dictDataFormRenderKey,
    detailApi: DictAPI.detailDictData,
    createApi: DictAPI.createDictData,
    updateApi: DictAPI.updateDictData,
    titles: {
      create: t("module_system.dict.dialog.createData"),
      update: t("module_system.dict.dialog.updateData"),
      detail: t("module_system.dict.dialog.detailData"),
    },
    detailFormData,
    onCreateSuccess: async () => {
      await refreshCreate();
      dictStore.clearDictData();
      if (props.dictType) await dictStore.getDict([props.dictType]);
    },
    onUpdateSuccess: async () => {
      await refreshUpdate();
      dictStore.clearDictData();
      if (props.dictType) await dictStore.getDict([props.dictType]);
    },
  });

async function handleSearchBarSearch(params: DictDataSearchForm) {
  await searchBarRef.value?.validate?.();
  replaceSearchParams({
    dict_label: params.dict_label,
    status: params.status,
    dict_type: props.dictType,
    dict_type_id: props.dictTypeId,
  } as Record<string, unknown>);
  await getData();
}

function onResetSearch() {
  searchForm.value = {
    dict_label: undefined,
    status: undefined,
    created_time: undefined,
  };
  void resetSearchParams();
}

async function handleAdd() {
  await handleOpenDialog("create", undefined, {
    dict_type: props.dictType,
    dict_type_id: props.dictTypeId,
  });
}

function buildDictDataRowActions(row: DictDataTable): TableOperationAction[] {
  const all: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_system.dict.action.detail"),
      artType: "view",
      perm: "module_system:dict_data:detail",
      run: () => void handleOpenDialog("detail", row.id),
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      icon: "ri:edit-2-line",
      perm: "module_system:dict_data:update",
      run: () => void handleOpenDialog("update", row.id),
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      icon: "ri:delete-bin-4-line",
      perm: "module_system:dict_data:delete",
      run: () => {
        if (row.id != null) deleteDictDataRow(row.id, row.dict_label ?? "");
      },
    },
  ];
  return all;
}

function formatDictDataOperationCell(row: DictDataTable) {
  return renderTableOperationCell(buildDictDataRowActions(row), {
    wrapperClass: "inline-flex flex-wrap items-center justify-end gap-1 dict-data-drawer-actions",
  });
}

async function deleteDictDataRow(id: number, name: string) {
  try {
    await confirmDelete(t("module_system.dict.msg.deleteConfirm", { name }));
    await DictAPI.deleteDictData([id]);
    dictStore.clearDictData();
    if (props.dictType) await dictStore.getDict([props.dictType]);
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

async function handleStatusChange(id: number, newStatus: number) {
  statusUpdating.value = new Set([...statusUpdating.value, id]);
  try {
    await DictAPI.batchDictData({ ids: [id], status: newStatus });
    await refreshData();
    dictStore.clearDictData();
    if (props.dictType) await dictStore.getDict([props.dictType]);
  } catch {
    await refreshData();
  } finally {
    const next = new Set(statusUpdating.value);
    next.delete(id);
    statusUpdating.value = next;
  }
}
</script>

<style lang="scss" scoped>
.tag-option-preview {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 120px;
  padding: 4px 10px;
  font-size: var(--font-size-caption);
  line-height: var(--line-height-caption);
  text-align: center;
  border: 1px solid transparent;
  border-radius: 4px;
}

.tag-option-preview--default {
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-light);
  border-color: var(--el-border-color-lighter);
}
</style>
