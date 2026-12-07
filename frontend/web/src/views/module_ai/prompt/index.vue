<!-- AI Prompt 配置：按场景管理可复用模板，变量以标签形式维护 -->
<template>
  <div class="fa-full-height">
    <ElCard class="fa-table-card">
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
              新增模板
            </ElButton>
            <ElInput
              v-model="keyword"
              style="width: 240px"
              clearable
              placeholder="搜索编码 / 名称"
              @keyup.enter="applyKeyword"
              @clear="applyKeyword"
            />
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
    </ElCard>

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

const SCENE_OPTIONS = [
  { label: "对话", value: "chat" },
  { label: "知识库检索", value: "rag" },
  { label: "智能体", value: "agent" },
  { label: "自定义", value: "custom" },
];

const STATUS_OPTIONS = [
  { label: "启用", value: 0 },
  { label: "停用", value: 1 },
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
    { required: true, message: "请输入模板编码", trigger: "blur" },
    {
      pattern: /^[a-z][a-z0-9_.-]*$/,
      message: "只能包含小写字母、数字、下划线、点和连字符，且以字母开头",
      trigger: "blur",
    },
  ],
  name: [{ required: true, message: "请输入模板名称", trigger: "blur" }],
});

const formItems = computed<FormItem[]>(() => [
  {
    label: "模板编码",
    key: "code",
    type: "input",
    span: 12,
    props: {
      placeholder: "如 summary.monthly",
      maxlength: 100,
      disabled: Boolean(formData.value.id),
    },
  },
  {
    label: "模板名称",
    key: "name",
    type: "input",
    span: 12,
    props: { placeholder: "展示名称", maxlength: 200 },
  },
  {
    label: "使用场景",
    key: "scene",
    type: "select",
    span: 12,
    props: { options: SCENE_OPTIONS, class: "w-full!" },
  },
  {
    label: "状态",
    key: "status",
    type: "select",
    span: 12,
    props: { options: STATUS_OPTIONS, class: "w-full!" },
  },
  {
    label: "变量",
    key: "variables",
    type: "inputtag",
    span: 24,
    props: { placeholder: "输入变量名后回车，如 dept、period", class: "w-full!" },
  },
  {
    label: "模板内容",
    key: "content",
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      rows: 10,
      maxlength: 20000,
      showWordLimit: true,
      placeholder: "支持 {变量} 占位，由调用方填充",
    },
  },
  {
    label: "备注",
    key: "remark",
    type: "input",
    span: 24,
    props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
  },
]);

const detailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] = [
  { label: "模板编码", prop: "code" },
  { label: "模板名称", prop: "name" },
  { label: "使用场景", prop: "scene" },
  { label: "变量", prop: "variables" },
  {
    label: "状态",
    prop: "status",
    tag: { map: { 0: { type: "success", text: "启用" }, 1: { type: "danger", text: "停用" } } },
  },
  { label: "备注", prop: "remark" },
  { label: "创建时间", prop: "created_time" },
  { label: "更新时间", prop: "updated_time" },
  { label: "模板内容", prop: "content", slot: "content", span: 2 },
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
      { type: "globalIndex", width: 56, label: "序号" },
      { prop: "code", label: "模板编码", minWidth: 160, showOverflowTooltip: true },
      { prop: "name", label: "模板名称", minWidth: 160, showOverflowTooltip: true },
      {
        prop: "scene",
        label: "场景",
        width: 110,
        formatter: (row: AiPromptTemplateItem) => sceneLabel(row.scene),
      },
      {
        prop: "variables",
        label: "变量",
        width: 90,
        align: "center",
        formatter: (row: AiPromptTemplateItem) => String(row.variables?.length ?? 0),
      },
      {
        prop: "status",
        label: "状态",
        width: 90,
        align: "center",
        status: { 0: { type: "success", text: "启用" }, 1: { type: "danger", text: "停用" } },
      },
      { prop: "updated_time", label: "更新时间", width: 168, showOverflowTooltip: true },
      {
        prop: "operation",
        label: "操作",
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
    titles: { create: "新增 Prompt 模板", update: "修改 Prompt 模板", detail: "Prompt 模板详情" },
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
    await confirmDelete(`确定删除「${row.name}」吗？`);
    await AiConfigAPI.deletePrompts([row.id]);
    ElMessage.success("删除成功");
    await refreshRemove();
  } catch {
    // 用户取消
  }
}

function formatRowActions(row: AiPromptTemplateItem) {
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: "详情",
      artType: "view",
      run: () => {
        if (row.id) void handleOpenDialog("detail", row.id);
      },
    },
    {
      key: "edit",
      label: "编辑",
      artType: "edit",
      perm: "module_ai:prompt:config",
      run: () => {
        if (row.id) void handleOpenDialog("update", row.id);
      },
    },
    {
      key: "delete",
      label: "删除",
      artType: "delete",
      perm: "module_ai:prompt:config",
      run: () => void handleDelete(row),
    },
  ];
  return renderTableOperationCell(actions);
}
</script>
