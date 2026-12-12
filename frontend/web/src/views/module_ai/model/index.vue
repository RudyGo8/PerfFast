<!-- AI 模型配置：多提供方接入、默认模型唯一、密钥只写不回读 -->
<template>
  <div class="fa-full-height">
    <section class="runtime-models" :aria-label="t('modelRouting.effective')">
      <FaCard v-for="item in effective" :key="item.purpose">
        <div class="flex items-center justify-between gap-2">
          <strong>{{ t(`modelRouting.purposes.${item.purpose}`) }}</strong>
          <ElButton
            link
            type="primary"
            :disabled="!item.model_name"
            :loading="probing.has(item.purpose)"
            @click="testModel(null, item.purpose)"
          >
            {{ t("modelRouting.probe") }}
          </ElButton>
        </div>
        <div class="truncate my-1" :title="item.model_name">{{ item.model_name || "—" }}</div>
        <div class="runtime-caption">
          {{ t(`modelRouting.sources.${item.source}`) }}
          <span v-if="item.env_fields.length && item.source !== 'environment'">
            · ENV ({{ item.env_fields.join(", ") }})
          </span>
        </div>
        <div v-if="item.purpose !== 'embedding'" class="runtime-caption">
          {{ t("modelRouting.thinkingMode") }}
          {{
            t(
              item.thinking_mode === "on"
                ? "modelRouting.thinkingOn"
                : item.thinking_mode === "off"
                  ? "modelRouting.thinkingOff"
                  : "modelRouting.auto"
            )
          }}
          · T {{ item.temperature ?? "—" }} · {{ item.max_tokens ?? "—" }} tokens ·
          {{ item.timeout_seconds }}s
        </div>
      </FaCard>
    </section>
    <FaCard class="fa-table-card">
      <FaTableHeader
        v-model:columns="columnChecks"
        layout="refresh,size,fullscreen,columns"
        :loading="loading"
        @refresh="refreshModels"
      >
        <template #left>
          <div class="flex flex-wrap items-center gap-2">
            <ElButton
              v-hasPerm="'module_ai:model:config'"
              type="primary"
              :icon="Plus"
              @click="handleAdd"
            >
              {{ t("module_ai.model.addModel") }}
            </ElButton>
            <ElButton @click="showUsage">{{ t("modelRouting.usage") }}</ElButton>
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
                  :placeholder="t('module_ai.model.searchPlaceholder')"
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
      width="760px"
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
      />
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
    <FaDialog
      v-model="bindingDialog.visible"
      :title="bindingDialog.title"
      width="500px"
      :form-mode="bindingDialog.type"
      :confirm-loading="savingBindings"
      @cancel="closeBindings"
      @confirm="saveBindings"
    >
      <FaForm
        v-model="bindingForm"
        :items="bindingItems"
        :show-reset="false"
        :show-submit="false"
      />
      <p class="px-4 text-sm">{{ t("modelRouting.bindingHelp") }}</p>
    </FaDialog>

    <FaDialog v-model="usageVisible" :title="t('modelRouting.usage')" width="860px">
      <ElSelect v-model="usageDays" class="mb-3 w-44" @change="loadUsage">
        <ElOption
          v-for="days in [1, 7, 30]"
          :key="days"
          :label="t('modelRouting.lastDays', { days })"
          :value="days"
        />
      </ElSelect>
      <FaTable
        :loading="usageLoading"
        :data="usage"
        :columns="usageColumns"
        :empty-text="t('modelRouting.noUsage')"
        max-height="55vh"
      />
    </FaDialog>
  </div>
</template>

<script setup lang="ts">
import { Plus } from "@element-plus/icons-vue";
import { ElMessage } from "element-plus";

import AiConfigAPI, {
  type AiModelBinding,
  type AiModelConfigForm,
  type AiModelConfigItem,
  type AiModelPurpose,
  type AiModelUsage,
  type EffectiveModel,
} from "@/api/module_ai/config";
import { useCrudForm } from "@/hooks/core/useCrudForm";
import { renderTableOperationCell, type TableOperationAction } from "@utils";
import FaForm from "@/components/forms/fa-form/index.vue";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import type { ColumnOption } from "@/types/component";

defineOptions({
  name: "AiModel",
  inheritAttrs: false,
});

const { t } = useI18n();
const PURPOSES: AiModelPurpose[] = ["fast", "main", "fallback", "embedding", "vision"];
const purposeLabels = computed(() =>
  PURPOSES.map((value) => ({ value, label: t(`modelRouting.purposes.${value}`) }))
);
const bindings = ref<AiModelBinding[]>([]);
const effective = ref<EffectiveModel[]>([]);
const managed = computed(
  () =>
    new Set(
      effective.value.filter((item) => item.source === "environment").map((item) => item.purpose)
    )
);
const {
  dialogVisible: bindingDialog,
  openDialog: openBindingDialog,
  closeDialog: closeBindings,
} = useCrudDialog();
const bindingForm = ref<{ purposes: AiModelPurpose[] }>({ purposes: [] });
const bindingModelId = ref<number>();
const savingBindings = ref(false);
const probing = ref(new Set<number | AiModelPurpose>());
const usageVisible = ref(false);
const usageLoading = ref(false);
const usageDays = ref(7);
const usage = ref<AiModelUsage[]>([]);

const bindingItems = computed<FormItem[]>(() => [
  {
    key: "purposes",
    label: t("modelRouting.bindings"),
    type: "select",
    props: {
      multiple: true,
      options: purposeLabels.value
        .filter((item) => !managed.value.has(item.value))
        .map((item) => {
          const owner = bindings.value.find((entry) => entry.purpose === item.value);
          return {
            ...item,
            label:
              owner && owner.model_id !== bindingModelId.value
                ? `${item.label} · ${owner.name}`
                : item.label,
          };
        }),
    },
  },
]);

const usageColumns = computed<ColumnOption<AiModelUsage>[]>(() => [
  { prop: "model", label: t("modelRouting.model"), minWidth: 145 },
  {
    prop: "purpose",
    label: t("modelRouting.bindings"),
    width: 105,
    formatter: (row) => t(`modelRouting.purposes.${row.purpose}`),
  },
  { prop: "calls", label: t("modelRouting.calls"), width: 75 },
  { prop: "successes", label: t("modelRouting.successes"), width: 75 },
  { prop: "fallbacks", label: t("modelRouting.fallbacks"), width: 85 },
  { prop: "p50_ms", label: "P50 (ms)", width: 90 },
  { prop: "p95_ms", label: "P95 (ms)", width: 90 },
  {
    prop: "total_tokens",
    label: "Token",
    width: 110,
    formatter: (row) => (row.measured_tokens ? row.total_tokens : "—"),
  },
]);

async function loadBindings() {
  const [stored, runtime] = await Promise.all([
    AiConfigAPI.listModelBindings(),
    AiConfigAPI.effectiveModels(),
  ]);
  effective.value = runtime.data.data;
  bindings.value = stored.data.data.filter((item) => !managed.value.has(item.purpose));
}

async function editBindings(row: AiModelConfigItem) {
  await loadBindings();
  bindingModelId.value = row.id;
  bindingForm.value = {
    purposes: bindings.value.filter((item) => item.model_id === row.id).map((item) => item.purpose),
  };
  openBindingDialog("update", `${t("modelRouting.bindings")} · ${row.name}`);
}

async function saveBindings() {
  if (!bindingModelId.value) return;
  savingBindings.value = true;
  try {
    await AiConfigAPI.setModelBindings(bindingModelId.value, bindingForm.value.purposes);
    await loadBindings();
    closeBindings();
  } finally {
    savingBindings.value = false;
  }
}

async function probe(row: AiModelConfigItem) {
  if (!row.id || probing.value.has(row.id)) return;
  const id = row.id;
  const roles = bindings.value.filter((item) => item.model_id === id).map((item) => item.purpose);
  const purpose = roles.includes("embedding")
    ? "embedding"
    : roles.includes("vision")
      ? "vision"
      : "main";
  await testModel(id, purpose);
}

async function testModel(id: number | null, purpose: AiModelPurpose) {
  const key = id ?? purpose;
  if (probing.value.has(key)) return;
  probing.value.add(key);
  try {
    const { data } = await AiConfigAPI.probeModel(id, purpose);
    if (data.data.ok) ElMessage.success(t("modelRouting.probeOk", data.data));
    else ElMessage.error(t("modelRouting.probeFailed", data.data));
  } finally {
    probing.value.delete(key);
  }
}

async function loadUsage() {
  const days = usageDays.value;
  usageLoading.value = true;
  try {
    const { data } = await AiConfigAPI.modelUsage(days);
    if (usageDays.value === days) usage.value = data.data;
  } finally {
    if (usageDays.value === days) usageLoading.value = false;
  }
}

function showUsage() {
  usageVisible.value = true;
  void loadUsage();
}

const PROVIDER_OPTIONS = [
  { label: "OpenAI", value: "openai" },
  { label: "Anthropic", value: "anthropic" },
  { label: t("module_ai.model.providerOption.custom"), value: "custom" },
  { label: t("module_ai.model.providerOption.local"), value: "local" },
];

const STATUS_OPTIONS = [
  { label: t("module_ai.model.statusOption.enabled"), value: 0 },
  { label: t("module_ai.model.statusOption.disabled"), value: 1 },
];

const DEFAULT_OPTIONS = [
  { label: t("module_ai.model.yes"), value: true },
  { label: t("module_ai.model.no"), value: false },
];

function providerLabel(value?: string) {
  return PROVIDER_OPTIONS.find((item) => item.value === value)?.label ?? value ?? "—";
}

const keyword = ref("");

/** 表单模型：`api_key` 留空表示不修改（后端按「字段是否出现」判断） */
const initialFormData: AiModelConfigForm = {
  name: "",
  provider: "openai",
  model_name: "",
  base_url: "",
  api_key: "",
  params: {},
  is_default: false,
  status: 0,
  remark: "",
};
const formData = ref<AiModelConfigForm>({ ...initialFormData });
const detailFormData = ref<AiModelConfigItem>({
  name: "",
  provider: "openai",
  model_name: "",
  base_url: "",
  api_key_masked: "",
  params: {},
  is_default: false,
  status: 0,
  remark: "",
});
const formRenderKey = ref(0);
const dataFormRef = ref<InstanceType<typeof FaForm> | null>(null);
const { dialogVisible } = useCrudDialog();

const rules = reactive({
  name: [{ required: true, message: t("module_ai.model.nameRequired"), trigger: "blur" }],
  model_name: [
    { required: true, message: t("module_ai.model.modelNameRequired"), trigger: "blur" },
  ],
});

const formItems = computed<FormItem[]>(() => [
  {
    label: t("module_ai.model.name"),
    key: "name",
    type: "input",
    span: 12,
    props: { placeholder: t("module_ai.model.namePlaceholder"), maxlength: 100 },
  },
  {
    label: t("module_ai.model.provider"),
    key: "provider",
    type: "select",
    span: 12,
    props: { options: PROVIDER_OPTIONS, class: "w-full!" },
  },
  {
    label: t("module_ai.model.modelName"),
    key: "model_name",
    type: "input",
    span: 12,
    props: { placeholder: t("module_ai.model.modelNamePlaceholder"), maxlength: 200 },
  },
  {
    label: t("module_ai.model.baseUrl"),
    key: "base_url",
    type: "input",
    span: 12,
    props: { placeholder: t("module_ai.model.baseUrlPlaceholder"), maxlength: 500 },
  },
  {
    label: "API Key",
    key: "api_key",
    type: "input",
    span: 12,
    props: {
      type: "password",
      showPassword: true,
      placeholder: t("module_ai.model.apiKeyPlaceholder"),
    },
  },
  {
    label: t("module_ai.model.setDefault"),
    key: "is_default",
    type: "select",
    span: 6,
    props: { options: DEFAULT_OPTIONS, class: "w-full!" },
  },
  {
    label: t("module_ai.model.status"),
    key: "status",
    type: "select",
    span: 6,
    props: { options: STATUS_OPTIONS, class: "w-full!" },
  },
  {
    label: t("modelRouting.thinkingMode"),
    key: "params.thinking_mode",
    type: "select",
    span: 12,
    props: {
      placeholder: t("modelRouting.thinkingOff"),
      options: [
        { value: "off", label: t("modelRouting.thinkingOff") },
        { value: "on", label: t("modelRouting.thinkingOn") },
      ],
    },
  },
  {
    label: t("modelRouting.thinkingProtocol"),
    key: "params.thinking_protocol",
    type: "select",
    span: 12,
    props: {
      placeholder: t("modelRouting.auto"),
      options: (formData.value.provider === "anthropic"
        ? ["auto", "adaptive"]
        : ["auto", "enable_thinking", "deepseek", "reasoning_effort", "none"]
      ).map((value) => ({ value, label: t(`modelRouting.protocols.${value}`) })),
    },
  },
  {
    label: t("modelRouting.timeout"),
    key: "params.timeout_seconds",
    type: "number",
    span: 12,
    props: { min: 1, max: 180, placeholder: t("modelRouting.globalTimeout") },
  },
  {
    label: t("module_ai.model.remark"),
    key: "remark",
    type: "input",
    span: 24,
    props: { type: "textarea", rows: 2, maxlength: 2000, showWordLimit: true },
  },
]);

const detailItems: import("@/components/display/fa-descriptions/index.vue").DescriptionsItem[] = [
  { label: t("module_ai.model.name"), prop: "name" },
  { label: t("module_ai.model.provider"), prop: "provider" },
  { label: t("module_ai.model.modelName"), prop: "model_name" },
  { label: t("module_ai.model.baseUrl"), prop: "base_url" },
  {
    label: "API Key",
    prop: "api_key_masked",
    tag: {
      map: {
        已配置: { type: "success", text: t("module_ai.model.configured") },
        "": { type: "info", text: t("module_ai.model.notConfigured") },
      },
    },
  },
  {
    label: t("module_ai.model.defaultModel"),
    prop: "is_default",
    tag: {
      map: {
        true: { type: "success", text: t("module_ai.model.yes") },
        false: { type: "info", text: t("module_ai.model.no") },
      },
    },
  },
  {
    label: t("module_ai.model.status"),
    prop: "status",
    tag: {
      map: {
        0: { type: "success", text: t("module_ai.model.statusOption.enabled") },
        1: { type: "danger", text: t("module_ai.model.statusOption.disabled") },
      },
    },
  },
  { label: t("module_ai.model.remark"), prop: "remark", span: 2 },
  { label: t("module_ai.model.createdAt"), prop: "created_time" },
  { label: t("module_ai.model.updatedAt"), prop: "updated_time" },
];

/** 表单 → 接口：编辑时密钥留空则整个字段省略，后端据此保持原值 */
function toPayload(form: AiModelConfigForm): Omit<AiModelConfigForm, "id"> {
  const payload: Partial<AiModelConfigForm> = { ...form };
  delete payload.id;
  // 编辑时留空表示不修改：整个字段省略，后端按「字段是否出现」判断
  if (!payload.api_key) delete payload.api_key;
  return payload as Omit<AiModelConfigForm, "id">;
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
      AiConfigAPI.listModels({ ...params, keyword: keyword.value || undefined }),
    apiParams: { page_no: 1, page_size: 10 },
    columnsFactory: () => [
      { type: "globalIndex", width: 56, label: t("module_ai.model.seq") },
      { prop: "name", label: t("module_ai.model.name"), minWidth: 150, showOverflowTooltip: true },
      {
        prop: "provider",
        label: t("module_ai.model.provider"),
        width: 170,
        formatter: (row: AiModelConfigItem) => providerLabel(row.provider),
      },
      {
        prop: "model_name",
        label: t("module_ai.model.modelName"),
        minWidth: 160,
        showOverflowTooltip: true,
      },
      {
        prop: "purposes",
        label: t("modelRouting.bindings"),
        minWidth: 165,
        showOverflowTooltip: true,
        formatter: (row: AiModelConfigItem) =>
          bindings.value
            .filter((item) => item.model_id === row.id)
            .map((item) => t(`modelRouting.purposes.${item.purpose}`))
            .join(" / ") || "—",
      },
      {
        prop: "base_url",
        label: t("module_ai.model.baseUrl"),
        minWidth: 180,
        showOverflowTooltip: true,
        formatter: (row: AiModelConfigItem) => row.base_url || t("module_ai.model.default"),
      },
      {
        prop: "api_key_masked",
        label: "API Key",
        width: 100,
        align: "center",
        status: {
          已配置: { type: "success", text: t("module_ai.model.configured") },
          "": { type: "info", text: t("module_ai.model.notConfigured") },
        },
      },
      {
        prop: "is_default",
        label: t("module_ai.model.default"),
        width: 80,
        align: "center",
        status: {
          true: { type: "success", text: t("module_ai.model.default") },
          false: { type: "info", text: "—" },
        },
      },
      {
        prop: "status",
        label: t("module_ai.model.status"),
        width: 90,
        align: "center",
        status: {
          0: { type: "success", text: t("module_ai.model.statusOption.enabled") },
          1: { type: "danger", text: t("module_ai.model.statusOption.disabled") },
        },
      },
      {
        prop: "updated_time",
        label: t("module_ai.model.updatedAt"),
        width: 168,
        showOverflowTooltip: true,
      },
      {
        prop: "operation",
        label: t("module_ai.model.actions"),
        width: 240,
        fixed: "right",
        align: "center",
        formatter: (row: AiModelConfigItem) => formatRowActions(row),
      },
    ],
  },
});

const { submitLoading, handleCloseDialog, handleOpenDialog, handleSubmit } =
  useCrudForm<AiModelConfigForm>({
    formData,
    initialFormData,
    dialogVisible,
    dataFormRef,
    formRenderKey,
    detailApi: (id: number) => AiConfigAPI.modelDetail(id) as never,
    createApi: (form: AiModelConfigForm) => AiConfigAPI.createModel(toPayload(form)) as never,
    updateApi: (id: number, form: AiModelConfigForm) =>
      AiConfigAPI.updateModel(id, toPayload(form)) as never,
    titles: {
      create: t("module_ai.model.title.create"),
      update: t("module_ai.model.title.update"),
      detail: t("module_ai.model.title.detail"),
    },
    detailFormData: detailFormData as never,
    onCreateSuccess: async () => {
      await refreshCreate();
      await loadBindings();
    },
    onUpdateSuccess: async () => {
      await refreshUpdate();
      await loadBindings();
    },
  });

async function handleAdd() {
  await handleOpenDialog("create");
}

function applyKeyword() {
  replaceSearchParams({ keyword: keyword.value.trim() || undefined });
  void getData();
}

async function handleSetDefault(row: AiModelConfigItem) {
  if (!row.id) return;
  await AiConfigAPI.setDefaultModel(row.id);
  ElMessage.success(t("module_ai.model.setDefaultSuccess"));
  await refreshModels();
}

async function handleDelete(row: AiModelConfigItem) {
  if (!row.id) return;
  try {
    await confirmDelete(t("module_ai.model.deleteConfirm", { name: row.name }));
    await AiConfigAPI.deleteModels([row.id]);
    ElMessage.success(t("common.delSuccess"));
    await refreshRemove();
    await loadBindings();
  } catch {
    // 用户取消
  }
}

function refreshModels() {
  return Promise.all([refreshData(), loadBindings()]);
}

onMounted(loadBindings);

function formatRowActions(row: AiModelConfigItem) {
  const actions: TableOperationAction[] = [
    {
      key: "detail",
      label: t("module_ai.model.detail"),
      artType: "view",
      run: () => {
        if (row.id) void handleOpenDialog("detail", row.id);
      },
    },
    {
      key: "edit",
      label: t("common.edit"),
      artType: "edit",
      perm: "module_ai:model:config",
      run: () => {
        if (row.id) void handleOpenDialog("update", row.id);
      },
    },
    {
      key: "bind",
      label: t("modelRouting.bindings"),
      artType: "more",
      icon: "ri:link",
      perm: "module_ai:model:config",
      disabled: row.status !== 0,
      run: () => void editBindings(row),
    },
    {
      key: "probe",
      label: t("modelRouting.probe"),
      artType: "more",
      icon: "ri:pulse-line",
      perm: "module_ai:model:config",
      disabled: row.status !== 0 || (row.id !== undefined && probing.value.has(row.id)),
      run: () => void probe(row),
    },
    {
      key: "default",
      label: t("module_ai.model.setDefault"),
      artType: "more",
      perm: "module_ai:model:config",
      disabled: row.is_default || row.status !== 0,
      run: () => void handleSetDefault(row),
    },
    {
      key: "delete",
      label: t("common.delete"),
      artType: "delete",
      perm: "module_ai:model:config",
      run: () => void handleDelete(row),
    },
  ];
  return renderTableOperationCell(actions);
}
</script>

<style scoped>
.runtime-models {
  display: grid;
  flex-shrink: 0;
  grid-auto-columns: minmax(225px, 1fr);
  grid-auto-flow: column;
  gap: 12px;
  margin-bottom: 12px;
  overflow-x: auto;
}

.runtime-caption {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}
</style>
