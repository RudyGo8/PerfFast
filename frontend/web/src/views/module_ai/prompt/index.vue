<!-- AI Prompt 配置：按场景管理可复用模板，变量以标签形式维护 -->
<template>
  <div class="fa-full-height">
    <FaCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,size,fullscreen,columns"
        :loading="loading"
        @refresh="refreshData"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <ElButton
              v-hasPerm="'module_ai:prompt:config'"
              type="primary"
              :icon="Plus"
              @click="handleAdd"
            >
              {{ t("module_ai.prompt.addTemplate") }}
            </ElButton>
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
                  clearable
                  :placeholder="t('module_ai.prompt.searchPlaceholder')"
                  @keyup.enter="applyKeyword"
                  @clear="applyKeyword"
                />
              </template>
            </FaSearchBar>
          </div>
        </template>
      </FaTableHeader>

      <FaTable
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
      width="820px"
      :form-mode="dialogVisible.type"
      :confirm-loading="submitLoading"
      @cancel="handleCloseDialog"
      @close="handleCloseDialog"
      @confirm="handleSubmit()"
    >
      <FaDescriptions
        v-if="dialogVisible.type === 'detail'"
        :column="2"
        :data="detailFormData"
        :items="detailItems"
        label-width="110px"
        max-height="70vh"
      >
        <template #content>
          <pre class="whitespace-pre-wrap break-words text-xs">{{
            detailFormData.content || "—"
          }}</pre>
        </template>
      </FaDescriptions>
      <FaForm
        v-else
        :key="formRenderKey"
        ref="dataFormRef"
        v-model="formData"
        :items="formItems"
        :rules="rules"
        label-width="110"
        :span="24"
        :show-reset="false"
        :show-submit="false"
        scrollbar
        max-height="70vh"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { Plus } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

import AiConfigAPI, {
  type AiPromptTemplateForm,
  type AiPromptTemplateItem,
} from "@/api/module_ai/config";
import { useCrudForm } from "@/hooks/core/useCrudForm";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import FaForm from "@/components/forms/fa-form/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";

defineOptions({
  name: "AiPrompt",
  inheritAttrs: false,
});

const { t } = useI18n();

const SCENE_OPTIONS = [
  { label: t("module_ai.prompt.sceneOption.chat"), value: "chat" },
  { label: t("module_ai.prompt.sceneOption.rag"), value: "rag" },
  { label: t("module_ai.prompt.sceneOption.agent"), value: "agent" },
  { label: t("module_ai.prompt.sceneOption.custom"), value: "custom" },
];

const STATUS_OPTIONS = [
  { label: t("module_ai.prompt.statusOption.enabled"), value: 0 },
  { label: t("module_ai.prompt.statusOption.disabled"), value: 1 },
];

function sceneLabel(value?: string) {
  return SCENE_OPTIONS.find((item) => item.value === value)?.label ?? value ?? "—";
}

const keyword = ref("");

const initialFormData: AiPromptTemplateForm = {
  code: "",
  name: "",
  scene: "chat",
  content: "",
  variables: [],
  status: 0,
  remark: "",
};
const formData = ref<AiPromptTemplateForm>({ ...initialFormData, variables: [] });
const detailFormData = ref<AiPromptTemplateItem>({
  code: "",
  name: "",
  scene: "chat",
  content: "",
  variables: [],
  status: 0,
  remark: "",
});
const formRenderKey = ref(0);
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  code: [
    { required: true, message: t("module_ai.prompt.codeRequired"), trigger: "blur" },
    {
      pattern: /^[a-z][a-z0-9_.-]*$/,
      message: t("module_ai.prompt.codePattern"),
      trigger: "blur",
    },
  ],
  name: [{ required: true, message: t("module_ai.prompt.nameRequired"), trigger: "blur" }],
});

const formItems = computed<FormItem[]>(() => [
  {
    label: t("module_ai.prompt.code"),
    key: "code",
    type: "input",
    span: 12,
    props: {
      placeholder: t("module_ai.prompt.codePlaceholder"),
      maxlength: 100,
      disabled: Boolean(formData.value.id),
    },
  },
  {
    label: t("module_ai.prompt.name"),
    key: "name",
    type: "input",
    span: 12,
    props: { placeholder: t("module_ai.prompt.namePlaceholder"), maxlength: 200 },
  },
  {
    label: t("module_ai.prompt.scene"),
    key: "scene",
    type: "select",
    span: 12,
    props: { options: SCENE_OPTIONS, class: "w-full!" },
  },
  {
    label: t("module_ai.prompt.status"),
    key: "status",
    type: "select",
    span: 12,
    props: { options: STATUS_OPTIONS, class: "w-full!" },
  },
  {
    label: t("module_ai.prompt.variables"),
    key: "variables",
    type: "inputtag",
    span: 24,
    props: { placeholder: t("module_ai.prompt.variablesPlaceholder"), class: "w-full!" },
  },
  {
    label: t("module_ai.prompt.content"),
    key: "content",
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 10,
      maxlength: 20000,
      showWordLimit: true,
      placeholder: t("module_ai.prompt.contentPlaceholder"),
    },
  },
  {
    label: t("module_ai.prompt.remark"),
    key: "remark",
    type: "input",
    span: 24,
    props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
  },
]);

const detailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] = [
  { label: t("module_ai.prompt.code"), prop: "code" },
  { label: t("module_ai.prompt.name"), prop: "name" },
  { label: t("module_ai.prompt.scene"), prop: "scene" },
  { label: t("module_ai.prompt.variables"), prop: "variables" },
  {
    label: t("module_ai.prompt.status"),
    prop: "status",
    tag: {
      map: {
        0: { type: "success", text: t("module_ai.prompt.statusOption.enabled") },
        1: { type: "danger", text: t("module_ai.prompt.statusOption.disabled") },
      },
    },
  },
  { label: t("module_ai.prompt.remark"), prop: "remark" },
  { label: t("module_ai.prompt.createdAt"), prop: "created_time" },
  { label: t("module_ai.prompt.updatedAt"), prop: "updated_time" },
  { label: t("module_ai.prompt.content"), prop: "content", slot: "content", span: 2 },
];

function toPayload(form: AiPromptTemplateForm): Omit<AiPromptTemplateForm, "id"> {
  const payload: Partial<AiPromptTemplateForm> = { ...form };
  delete payload.id;
  return payload as Omit<AiPromptTemplateForm, "id">;
}

const {
  columns,
  columnChecks,
  data,
  loading,
  pagination,
  getData,
  replaceSearchParams,
  handleSizeChange,
  handleCurrentChange,
  refreshData,
  refreshCreate,
  refreshUpdate,
  refreshRemove,
} = useTable({
  core: {
    apiFn: (params: Record<string, unknown>) =>
      AiConfigAPI.listPrompts({ ...params, keyword: keyword.value || undefined }),
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: () => [
      { type: "globalIndex", width: 56, label: t("module_ai.prompt.seq") },
      { prop: "code", label: t("module_ai.prompt.code"), minWidth: 160, showOverflowTooltip: true },
      { prop: "name", label: t("module_ai.prompt.name"), minWidth: 160, showOverflowTooltip: true },
      {
        prop: "scene",
        label: t("module_ai.prompt.sceneShort"),
        width: 110,
        formatter: (row: AiPromptTemplateItem) => sceneLabel(row.scene),
      },
      {
        prop: "variables",
        label: t("module_ai.prompt.variables"),
        width: 90,
        align: "center",
        formatter: (row: AiPromptTemplateItem) => String(row.variables?.length ?? 0),
      },
      {
        prop: "status",
        label: t("module_ai.prompt.status"),
        width: 90,
        align: "center",
        status: {
          0: { type: "success", text: t("module_ai.prompt.statusOption.enabled") },
          1: { type: "danger", text: t("module_ai.prompt.statusOption.disabled") },
        },
      },
      {
        prop: "updated_time",
        label: t("module_ai.prompt.updatedAt"),
        width: 168,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_ai.prompt.actions"),
        width: 200,
        fixed: "right",
        align: "center",
        formatter: (row: AiPromptTemplateItem) => formatRowActions(row),
      },
    ],
  },
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<AiPromptTemplateForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey,
    detailApi: (id: number) => AiConfigAPI.promptDetail(id) as never,
    createApi: (form: AiPromptTemplateForm) => AiConfigAPI.createPrompt(toPayload(form)) as never,
    updateApi: (id: number, form: AiPromptTemplateForm) =>
      AiConfigAPI.updatePrompt(id, toPayload(form)) as never,
    titles: {
      create: t("module_ai.prompt.title.create"),
      update: t("module_ai.prompt.title.update"),
      detail: t("module_ai.prompt.title.detail"),
    },
    detailFormData: detailFormData as never,
    onCreateSuccess: refreshCreate,
    onUpdateSuccess: refreshUpdate,
  });

async function handleAdd() {
  await handleOpenDialog("create");
}

function applyKeyword() {
  replaceSearchParams({ keyword: keyword.value.trim() || undefined });
  void getData();
}

async function handleDelete(row: AiPromptTemplateItem) {
  if (!row.id) return;
  try {
    await confirmDelete(t("module_ai.prompt.deleteConfirm", { name: row.name }));
    await AiConfigAPI.deletePrompts([row.id]);
    ElMessage.success(t("common.delSuccess"));
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

function formatRowActions(row: AiPromptTemplateItem) {
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_ai.prompt.detail"),
      artType: "view",
      run: () => {
        if (row.id) void handleOpenDialog("detail", row.id);
      },
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      perm: "module_ai:prompt:config",
      run: () => {
        if (row.id) void handleOpenDialog("update", row.id);
      },
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      perm: "module_ai:prompt:config",
      run: () => void handleDelete(row),
    },
  ];
  return renderTableOperationCell(actions);
}
</script>
