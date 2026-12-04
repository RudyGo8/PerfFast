<!--
  指标新增 / 变更申请弹窗（指标管理、指标库共用）。
  新增提交前强制查重：同名指标需显式确认，同名在途申请直接阻断；变更直接生成审批单。
-->
<template>
  <FaDialog
    v-model="dialog.visible"
    :title="dialog.title"
    width="760px"
    dialog-class="crud-embed-dialog"
    modal-class="crud-embed-dialog"
    :form-mode="dialog.type"
    :confirm-loading="submitLoading || duplicateChecking"
    :confirm-text="confirmText"
    @cancel="handleDialogClose"
    @close="handleDialogClose"
    @confirm="handleFormSubmit()"
  >
    <ElAlert :title="operationHint" type="info" :closable="false" show-icon class="mb-3" />

    <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-3">
      <div class="flex items-center justify-between gap-2">
        <span class="text-xs">{{ labels.metaLoadFailed }}</span>
        <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
      </div>
    </ElAlert>

    <FaForm
      :key="formRenderKey"
      ref="formRef"
      v-model="formData"
      scrollbar
      max-height="66vh"
      :items="formItems"
      :rules="formRules"
      label-suffix=":"
      :label-width="110"
      label-position="right"
      :span="12"
      :gutter="16"
      :show-reset="false"
      :show-submit="false"
      class="crud-dialog-art-form"
    />

    <PerfIndexDuplicatePanel
      v-if="dialog.type === 'create' && hasDuplicateInfo"
      v-model:confirmed="formData.duplicate_confirmed"
      :matches="duplicateMatches"
      :applications="duplicateApplications"
      :has-in-flight="duplicateInFlight"
      :semantic-matches="semanticMatches"
      :confirm-label="labels.duplicateConfirmed"
      :changeable="canChangeExisting"
      @change-existing="startChangeFromDuplicate"
    />
  </FaDialog>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexChangeDialog" });

import PerfIndexAPI, {
  type PerfIndexDuplicateApplication,
  type PerfIndexDuplicateMatch,
  type PerfIndexForm,
  type PerfIndexItem,
} from "@/api/module_perf/index";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useUserStore } from "@stores";
import { useAuth } from "@/hooks/core/useAuth";
import { ElAlert, ElButton, ElMessage } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";
import PerfIndexDuplicatePanel from "./index-duplicate-panel.vue";
import { useIndexMeta } from "./use-index-meta";

const emit = defineEmits<{ saved: [mode: "create" | "update"] }>();

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { hasAuth } = useAuth();
const userStore = useUserStore();
const direct = computed(() => userStore.basicInfo.admin_privilege === true);
const operationHint = computed(() => {
  if (dialog.type === "update")
    return direct.value ? labels.value.directEditHint : labels.value.editHint;
  return direct.value ? labels.value.directCreateHint : labels.value.createHint;
});
const canChangeExisting = computed(() => hasAuth("module_perf:index:edit"));

const {
  error: metaError,
  typeOptions,
  attributeOptions,
  categoryOptions,
  deptOptions,
  load: loadMeta,
  reload: reloadMeta,
} = useIndexMeta();

onMounted(() => void loadMeta());

const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible: dialog } = useCrudDialog();

const duplicateMatches = ref<PerfIndexDuplicateMatch[]>([]);
const semanticMatches = ref<PerfIndexDuplicateMatch[]>([]);
const duplicateInFlight = ref(false);
const duplicateApplications = ref<PerfIndexDuplicateApplication[]>([]);
const duplicateCheckedName = ref("");
const duplicateChecking = ref(false);

const initialForm: PerfIndexForm = {
  id: undefined,
  name: undefined,
  index_type: undefined,
  attribute: undefined,
  category: undefined,
  dept_ids: [],
  source_dept_id: undefined,
  responsible_dept_id: undefined,
  definition: undefined,
  target_ref: undefined,
  history: undefined,
  change_reason: undefined,
  duplicate_confirmed: false,
  request_id: undefined,
};
const formData = ref<PerfIndexForm>({ ...initialForm });

const formRules = reactive({
  name: [
    { required: true, message: t("module_perf.index.management.nameRequired"), trigger: "blur" },
  ],
  index_type: [
    { required: true, message: t("module_perf.index.management.typeRequired"), trigger: "change" },
  ],
  definition: [
    {
      required: true,
      message: t("module_perf.index.management.definitionPlaceholder"),
      trigger: "blur",
    },
  ],
  source_dept_id: [
    { required: true, message: labels.value.sourceDeptPlaceholder, trigger: "change" },
  ],
});

const {
  submitLoading,
  handleCloseDialog: handleClose,
  handleOpenDialog,
  handleSubmit,
} = useCrudForm<PerfIndexForm>({
  formData,
  initialFormData: initialForm,
  dialogVisible: dialog,
  dataFormRef: formRef,
  formRenderKey,
  detailApi: async (id) => {
    const res = await PerfIndexAPI.getIndexDetail(id);
    const item = res.data.data;
    if (item.status === 1) throw new Error(labels.value.wasteSkipped);
    return {
      data: {
        data: {
          ...item,
          responsible_dept_id: item.owner_dept_id ?? undefined,
          duplicate_confirmed: false,
        },
      },
    };
  },
  createApi: async (form) => {
    const res = await PerfIndexAPI.createIndex(normalizeForm(form));
    ElMessage.success(
      res.data.data.status === "approved"
        ? labels.value.directCreateSuccess
        : t("module_perf.index.management.applied")
    );
    return res;
  },
  updateApi: async (id, form) => {
    const res = await PerfIndexAPI.updateIndex(id, normalizeForm(form));
    ElMessage.success(
      res.data.data.status === "approved"
        ? labels.value.directEditSuccess
        : t("module_perf.index.management.applied")
    );
    return res;
  },
  titles: {
    create: t("module_perf.index.management.createTitle"),
    update: t("module_perf.index.management.editTitle"),
  },
  onCreateSuccess: () => {
    resetDuplicateState();
    emit("saved", "create");
  },
  onUpdateSuccess: () => {
    resetDuplicateState();
    emit("saved", "update");
  },
});

const confirmText = computed(() =>
  dialog.type === "create" &&
  (duplicateMatches.value.length > 0 || semanticMatches.value.length > 0) &&
  !duplicateInFlight.value
    ? labels.value.continueCreate
    : undefined
);

const hasDuplicateInfo = computed(
  () =>
    duplicateMatches.value.length > 0 || duplicateInFlight.value || semanticMatches.value.length > 0
);

function normalizeForm(form: PerfIndexForm): PerfIndexForm {
  return {
    ...form,
    name: form.name?.trim() || undefined,
    category: form.category?.trim() || undefined,
    dept_ids: form.dept_ids ?? [],
    definition: form.definition?.trim() || undefined,
    target_ref: form.target_ref?.trim() || undefined,
    history: form.history?.trim() || undefined,
    change_reason: form.change_reason?.trim() || undefined,
    // 选择器清空后可能回传空串，后端按 ge=1 校验，这里统一归一
    source_dept_id:
      typeof form.source_dept_id === "number" && Number.isFinite(form.source_dept_id)
        ? form.source_dept_id
        : undefined,
  };
}

function resetDuplicateState() {
  duplicateMatches.value = [];
  semanticMatches.value = [];
  duplicateInFlight.value = false;
  duplicateApplications.value = [];
  duplicateCheckedName.value = "";
  formData.value.duplicate_confirmed = false;
}

function newRequestId(): string {
  return (
    globalThis.crypto?.randomUUID?.() ?? `idx-${Date.now()}-${Math.random().toString(16).slice(2)}`
  );
}

watch(
  () => formData.value.name,
  (name) => {
    if (!duplicateCheckedName.value) return;
    if ((name ?? "").trim() !== duplicateCheckedName.value) resetDuplicateState();
  }
);

async function openCreate() {
  resetDuplicateState();
  await handleOpenDialog("create");
  formData.value.request_id = newRequestId();
  formData.value.duplicate_confirmed = false;
}

async function openEdit(row: Pick<PerfIndexItem, "id">) {
  if (row.id == null) return;
  resetDuplicateState();
  try {
    await handleOpenDialog("update", Number(row.id));
  } catch {
    // 详情加载失败时不留空白弹窗；失败提示由请求拦截器统一给出
    await handleClose();
    ElMessage.error(labels.value.detailLoadFailed);
    return;
  }
  formData.value.request_id = newRequestId();
  formData.value.duplicate_confirmed = false;
}

/** 新增提交前查重：同名需确认，在途申请直接阻断；确认后再次点击才提交 */
async function handleFormSubmit() {
  if (submitLoading.value || duplicateChecking.value) return;
  if (dialog.type !== "create") {
    await handleSubmit();
    return;
  }
  const name = formData.value.name?.trim();
  if (!name) {
    // 交给表单校验提示必填
    await handleSubmit();
    return;
  }
  const alreadyConfirmed =
    duplicateCheckedName.value === name &&
    (duplicateMatches.value.length > 0 || semanticMatches.value.length > 0) &&
    formData.value.duplicate_confirmed;
  if (alreadyConfirmed) {
    await handleSubmit();
    return;
  }

  const requestId = formData.value.request_id;
  duplicateChecking.value = true;
  try {
    const res = await PerfIndexAPI.checkIndexDuplicate(name);
    if (
      !dialog.visible ||
      requestId !== formData.value.request_id ||
      name !== formData.value.name?.trim()
    )
      return;
    const data = res.data.data;
    duplicateMatches.value = data.matches ?? [];
    semanticMatches.value = data.semantic_matches ?? [];
    duplicateInFlight.value = data.has_in_flight;
    duplicateApplications.value = data.applications ?? [];
    duplicateCheckedName.value = name;
    formData.value.duplicate_confirmed = false;
    if (duplicateInFlight.value) {
      ElMessage.error(labels.value.inFlightHint);
      return;
    }
    if (duplicateMatches.value.length || semanticMatches.value.length) {
      ElMessage.warning(
        duplicateMatches.value.length ? labels.value.duplicateHint : labels.value.semanticHint
      );
      return;
    }
  } catch {
    ElMessage.error(labels.value.duplicateCheckFailed);
    return;
  } finally {
    duplicateChecking.value = false;
  }
  await handleSubmit();
}

async function handleDialogClose() {
  resetDuplicateState();
  await handleClose();
}

async function startChangeFromDuplicate(row: PerfIndexDuplicateMatch) {
  await handleDialogClose();
  await openEdit({ id: row.id });
}

const formItems = computed<FormItem[]>(() => [
  {
    key: "name",
    label: t("module_perf.index.common.name"),
    type: "input",
    span: 12,
    props: { placeholder: t("module_perf.index.management.namePlaceholder"), maxlength: 500 },
  },
  {
    key: "index_type",
    label: t("module_perf.index.common.indexType"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: typeOptions.value,
      filterable: true,
      // 指标类型正式入库后锁定
      disabled: dialog.type === "update",
    },
  },
  {
    key: "attribute",
    label: labels.value.attribute,
    type: "select",
    span: 12,
    props: {
      placeholder: labels.value.attributePlaceholder,
      options: attributeOptions.value,
      clearable: true,
    },
  },
  {
    key: "category",
    label: t("module_perf.index.common.category"),
    type: "select",
    span: 12,
    props: {
      placeholder: t("module_perf.index.common.all"),
      options: categoryOptions.value,
      filterable: true,
      allowCreate: true,
      defaultFirstOption: true,
    },
  },
  {
    key: "dept_ids",
    label: t("module_perf.index.common.depts"),
    type: "select",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.deptsPlaceholder"),
      options: deptOptions.value,
      multiple: true,
      filterable: true,
      collapseTags: true,
      collapseTagsTooltip: true,
    },
  },
  {
    key: "source_dept_id",
    label: labels.value.sourceDept,
    type: "select",
    span: 24,
    props: {
      placeholder: labels.value.sourceDeptPlaceholder,
      options: deptOptions.value,
      filterable: true,
      clearable: true,
    },
  },
  {
    key: "responsible_dept_id",
    label: labels.value.responsibleDept,
    type: "select",
    span: 24,
    props: {
      placeholder: labels.value.responsibleDeptPlaceholder,
      options: deptOptions.value,
      filterable: true,
      clearable: true,
    },
  },
  {
    key: "definition",
    label: t("module_perf.index.common.definition"),
    type: "textarea",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.definitionPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
  {
    key: "target_ref",
    label: t("module_perf.index.common.targetRef"),
    type: "textarea",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.targetPlaceholder"),
      rows: 3,
      maxlength: 5000,
    },
  },
  {
    key: "history",
    label: t("module_perf.index.common.history"),
    type: "textarea",
    span: 24,
    props: {
      placeholder: t("module_perf.index.management.historyPlaceholder"),
      rows: 2,
      maxlength: 5000,
    },
  },
  {
    key: "change_reason",
    label: labels.value.changeReason,
    type: "textarea",
    span: 24,
    props: {
      placeholder: labels.value.changeReasonPlaceholder,
      rows: 2,
      maxlength: 1000,
    },
  },
]);

defineExpose({ openCreate, openEdit });
</script>
