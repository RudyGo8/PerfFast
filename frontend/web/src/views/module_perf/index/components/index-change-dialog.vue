<!--
  指标新增 / 变更申请弹窗（指标管理、指标库共用）。
  新增只展示需求文档「4、指标库-指标字段」的六个核心字段：名称、类型、属性、推荐应用组织、取数源、定义与计算公式；
  分类 / 目标参考 / 历史沿革等非必填字段收进「扩展信息」，变更原因仅变更时出现。
  责任部门按当前身份自动解析，解析不到时才要求手工选择。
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

    <section v-if="dialog.type === 'create'" class="index-ai-assist">
      <button
        type="button"
        class="index-ai-assist__head"
        :aria-expanded="aiExpanded"
        aria-controls="index-ai-assist-body"
        @click="aiExpanded = !aiExpanded"
      >
        <span class="index-ai-assist__spark" aria-hidden="true">
          <FaSvgIcon icon="ri:sparkling-line" />
        </span>
        <strong>AI 辅助填写</strong>
        <span class="index-ai-assist__hint">可选</span>
        <FaSvgIcon
          class="index-ai-assist__chevron"
          :icon="aiExpanded ? 'ri:arrow-up-s-line' : 'ri:arrow-down-s-line'"
        />
      </button>
      <div v-show="aiExpanded" id="index-ai-assist-body" class="index-ai-assist__body">
        <ElInput
          v-model="aiDescription"
          type="textarea"
          :rows="2"
          resize="none"
          maxlength="2000"
          placeholder="例如：我想衡量研发部门的项目交付效率"
          :disabled="aiLoading"
          class="index-ai-assist__input"
          @keydown.ctrl.enter.prevent="generateDraft"
        />
        <div class="index-ai-assist__foot">
          <span>根据业务描述生成指标内容，申请责任部门仍由系统解析</span>
          <ElButton
            type="primary"
            :loading="aiLoading"
            :disabled="!aiDescription.trim() || aiLoading"
            @click="generateDraft"
          >
            智能生成
          </ElButton>
        </div>
        <ElAlert v-if="aiError" type="error" :closable="false" show-icon class="mt-2">
          {{ aiError }}
        </ElAlert>
        <div v-if="aiResult" class="index-ai-assist__result">
          <span>
            依据：{{ aiResult.basis_name || "指标库无直接匹配" }}
            <template v-if="aiResult.reason"> · {{ aiResult.reason }}</template>
          </span>
          <ElTag v-if="aiResult.model" size="small" effect="plain">{{ aiResult.model }}</ElTag>
        </div>
        <ElAlert
          v-if="aiResult?.warnings?.length"
          type="warning"
          :closable="false"
          show-icon
          class="mt-2"
        >
          {{ aiResult.warnings.join("；") }}
        </ElAlert>
      </div>
    </section>

    <FaForm
      :key="formRenderKey"
      ref="formRef"
      v-model="formData"
      scrollbar
      max-height="66vh"
      :items="formItems"
      :rules="formRules"
      label-position="top"
      :span="12"
      :gutter="16"
      :show-reset="false"
      :show-submit="false"
      class="crud-dialog-art-form"
    >
      <!-- 责任部门优先按当前身份自动解析；无法解析时才退回手工选择 -->
      <template #responsible_dept_display>
        <div class="flex flex-col gap-0.5">
          <span class="text-base">{{ responsibleDeptName || "—" }}</span>
          <span class="text-xs text-(--el-text-color-secondary)">{{ responsibleDeptHint }}</span>
        </div>
      </template>

      <!-- 扩展信息：需求文档外的非必填字段，默认折叠 -->
      <template #advanced_config>
        <ElCollapse v-model="extensionActive" class="w-full border-none">
          <ElCollapseItem name="extension">
            <template #title>
              <div class="flex items-center gap-2">
                <span class="text-h3 font-semibold">{{ labels.extensionInfo }}</span>
                <ElTag size="small" type="info" effect="plain">{{ labels.extensionHint }}</ElTag>
              </div>
            </template>
            <ElRow :gutter="16">
              <ElCol :span="12">
                <ElFormItem :label="t('module_perf.index.common.category')">
                  <ElSelect
                    v-model="formData.category"
                    :placeholder="t('module_perf.index.common.all')"
                    filterable
                    allow-create
                    default-first-option
                    clearable
                    class="w-full"
                  >
                    <ElOption
                      v-for="option in categoryOptions"
                      :key="option.value"
                      :label="option.label"
                      :value="option.value"
                    />
                  </ElSelect>
                </ElFormItem>
              </ElCol>
              <ElCol :span="12">
                <ElFormItem :label="t('module_perf.index.common.targetRef')">
                  <ElInput
                    v-model="formData.target_ref"
                    type="textarea"
                    :rows="3"
                    :maxlength="5000"
                    :placeholder="t('module_perf.index.management.targetPlaceholder')"
                  />
                </ElFormItem>
              </ElCol>
              <ElCol :span="12">
                <ElFormItem :label="t('module_perf.index.common.history')">
                  <ElInput
                    v-model="formData.history"
                    type="textarea"
                    :rows="3"
                    :maxlength="5000"
                    :placeholder="t('module_perf.index.management.historyPlaceholder')"
                  />
                </ElFormItem>
              </ElCol>
              <ElCol v-if="dialog.type === 'update'" :span="12">
                <ElFormItem :label="labels.changeReason">
                  <ElInput
                    v-model="formData.change_reason"
                    type="textarea"
                    :rows="3"
                    :maxlength="1000"
                    :placeholder="labels.changeReasonPlaceholder"
                  />
                </ElFormItem>
              </ElCol>
            </ElRow>
            <p class="mt-1 text-xs text-(--el-text-color-secondary)">
              {{ labels.systemFieldsHint }}
            </p>
          </ElCollapseItem>
        </ElCollapse>
      </template>
    </FaForm>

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
import PerfIdentityAPI from "@/api/module_perf/identity";
import IndexAIAPI, { type IndexAiDraftResult } from "@/api/module_perf/index-ai";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useUserStore } from "@stores";
import { useAuth } from "@/hooks/core/useAuth";
import { ElAlert, ElButton, ElMessage, ElMessageBox } from "element-plus";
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

// ── 责任部门自动解析（身份一级部门 → 用户主部门，与后端 resolve_responsible_dept 同序） ──
const identityDept = ref<{ id: number; name: string } | null>(null);
const identityLoaded = ref(false);
/** 变更时指标当前归属部门名称，仅用于只读展示 */
const loadedResponsibleDeptName = ref<string | null>(null);

const autoResponsibleDept = computed<{ id: number; name: string } | null>(() => {
  if (dialog.type !== "create") return null;
  if (identityDept.value) return identityDept.value;
  const option = deptOptions.value.find((item) => item.value === userStore.basicInfo.dept_id);
  return option ? { id: option.value, name: option.label } : null;
});
/** 身份与主部门都解析不到一级部门时，才要求申请人手工选择 */
const needsResponsibleSelect = computed(
  () => dialog.type === "create" && !autoResponsibleDept.value
);
const responsibleDeptName = computed(() => {
  if (dialog.type === "update") {
    return (
      loadedResponsibleDeptName.value ||
      deptOptions.value.find((item) => item.value === formData.value.responsible_dept_id)?.label ||
      ""
    );
  }
  return autoResponsibleDept.value?.name ?? "";
});
const responsibleDeptHint = computed(() =>
  dialog.type === "update" && responsibleDeptName.value
    ? labels.value.keepOwnerDept
    : labels.value.autoResolvedDept
);

/** 扩展信息默认折叠：新增始终收起，变更时已有内容才展开 */
const extensionActive = ref<string[]>([]);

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
const aiExpanded = ref(false);
const aiDescription = ref("");
const aiLoading = ref(false);
const aiError = ref("");
const aiResult = ref<IndexAiDraftResult | null>(null);

const formRules = computed(() => ({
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
  source_dept_id: [{ required: true, message: labels.value.sourceDeptRequired, trigger: "change" }],
  ...(needsResponsibleSelect.value
    ? {
        responsible_dept_id: [
          { required: true, message: labels.value.responsibleDeptRequired, trigger: "change" },
        ],
      }
    : {}),
}));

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
    loadedResponsibleDeptName.value = item.owner_dept_name ?? null;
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
    create: direct.value
      ? t("module_perf.index.management.createTitleDirect")
      : t("module_perf.index.management.createTitle"),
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

const confirmText = computed(() => {
  if (dialog.type !== "create") return undefined;
  if (
    (duplicateMatches.value.length > 0 || semanticMatches.value.length > 0) &&
    !duplicateInFlight.value
  )
    return labels.value.continueCreate;
  return direct.value
    ? t("module_perf.index.management.confirmCreate")
    : t("module_perf.index.management.submitApproval");
});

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

/** 读取当前绩效身份绑定的一级部门；切身份会整页重载，组件内只需取一次 */
async function loadIdentityDept() {
  if (identityLoaded.value) return;
  try {
    const res = await PerfIdentityAPI.options();
    const data = res.data.data;
    const active = data?.items?.find((item) => item.key === data.active);
    identityDept.value =
      active?.kind === "dept" && active.dept_id
        ? { id: active.dept_id, name: active.dept_name ?? "" }
        : null;
    identityLoaded.value = true;
  } catch {
    // 接口失败时退回用户主部门/手工选择，下次打开弹窗再试
    identityDept.value = null;
  }
}

/** 任一方解析出责任部门就同步进表单；解析失败时保留申请人手工选择 */
watch(autoResponsibleDept, (dept) => {
  if (dialog.type === "create" && dept) formData.value.responsible_dept_id = dept.id;
});

async function openCreate() {
  resetDuplicateState();
  loadedResponsibleDeptName.value = null;
  extensionActive.value = [];
  aiExpanded.value = false;
  aiDescription.value = "";
  aiLoading.value = false;
  aiError.value = "";
  aiResult.value = null;
  await loadIdentityDept();
  await handleOpenDialog("create");
  formData.value.request_id = newRequestId();
  formData.value.duplicate_confirmed = false;
  formData.value.responsible_dept_id = autoResponsibleDept.value?.id;
}

const aiFieldLabels: Record<string, string> = {
  name: t("module_perf.index.common.name"),
  index_type: t("module_perf.index.common.indexType"),
  attribute: labels.value.attribute,
  category: t("module_perf.index.common.category"),
  definition: t("module_perf.index.common.definition"),
  target_ref: t("module_perf.index.common.targetRef"),
  source_dept_id: labels.value.sourceDept,
};

/** 把 AI 草稿写入现有表单；申请责任部门与审批字段不参与回填。 */
async function generateDraft() {
  const description = aiDescription.value.trim();
  if (!description || aiLoading.value) return;
  aiLoading.value = true;
  aiError.value = "";
  try {
    const response = await IndexAIAPI.generateDraft({
      description,
      // 优先使用已选的推荐应用组织；未选时才用当前身份部门。
      dept_id: formData.value.dept_ids?.[0] || autoResponsibleDept.value?.id,
    });
    const result = response.data?.data;
    if (!result) throw new Error("AI 未返回草稿");
    aiResult.value = result;
    const draft = result.draft;
    const prefill: Partial<PerfIndexForm> = {};
    if (draft.name?.trim()) prefill.name = draft.name.trim();
    if (draft.index_type?.trim()) prefill.index_type = draft.index_type.trim();
    if (draft.category?.trim()) prefill.category = draft.category.trim();
    if (draft.attribute?.trim()) prefill.attribute = draft.attribute as PerfIndexForm["attribute"];
    if (draft.definition?.trim()) prefill.definition = draft.definition.trim();
    if (draft.target_ref?.trim()) prefill.target_ref = draft.target_ref.trim();
    if (draft.source_dept_id) prefill.source_dept_id = draft.source_dept_id;

    const overwritten = Object.keys(prefill).filter((key) => {
      const current = formData.value[key as keyof PerfIndexForm];
      return (
        String(current ?? "").trim() !== "" &&
        String(current) !== String(prefill[key as keyof PerfIndexForm])
      );
    });
    if (overwritten.length) {
      try {
        await ElMessageBox.confirm(
          `将覆盖已填写的字段：${overwritten.map((key) => aiFieldLabels[key] || key).join("、")}。是否继续？`,
          "AI 辅助填写",
          { confirmButtonText: "覆盖并填入", cancelButtonText: "保留原内容", type: "warning" }
        );
      } catch {
        return;
      }
    }
    Object.assign(formData.value, prefill);
    // 责任部门由系统解析，AI 结果不得改写。
    formData.value.responsible_dept_id = autoResponsibleDept.value?.id;
    ElMessage.success("已填入指标草稿，请核对后提交");
  } catch (exc: any) {
    aiError.value = exc?.message || "AI 生成失败，请稍后重试";
  } finally {
    aiLoading.value = false;
  }
}

async function openEdit(row: Pick<PerfIndexItem, "id">) {
  if (row.id == null) return;
  resetDuplicateState();
  loadedResponsibleDeptName.value = null;
  extensionActive.value = [];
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
  // 已有扩展字段时展开，避免变更时看不到历史内容
  extensionActive.value = [
    formData.value.category,
    formData.value.target_ref,
    formData.value.history,
  ].some((value) => Boolean(value?.trim()))
    ? ["extension"]
    : [];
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

const formItems = computed<FormItem[]>(() => {
  const items: FormItem[] = [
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
      key: "dept_ids",
      label: labels.value.recommendedDepts,
      type: "select",
      span: 12,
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
      span: 12,
      props: {
        placeholder: labels.value.sourceDeptPlaceholder,
        options: deptOptions.value,
        filterable: true,
        clearable: true,
      },
    },
  ];
  // 责任部门：能按身份/主部门解析时只读展示，解析不到才让申请人选择
  if (needsResponsibleSelect.value) {
    items.push({
      key: "responsible_dept_id",
      label: labels.value.responsibleDept,
      type: "select",
      span: 12,
      props: {
        placeholder: labels.value.responsibleDeptPlaceholder,
        options: deptOptions.value,
        filterable: true,
        clearable: true,
      },
    });
  } else {
    items.push({
      key: "responsible_dept_display",
      label: labels.value.responsibleDept,
      span: 12,
    });
  }
  items.push(
    {
      key: "definition",
      label: t("module_perf.index.common.definition"),
      type: "input",
      span: 24,
      props: {
        type: "textarea",
        placeholder: t("module_perf.index.management.definitionPlaceholder"),
        rows: 5,
        maxlength: 5000,
      },
    },
    // 扩展信息容器：内容由插槽渲染，保持与核心字段同宽同列
    { key: "advanced_config", label: "", span: 24 }
  );
  return items;
});

defineExpose({ openCreate, openEdit });
</script>

<style scoped>
.index-ai-assist {
  margin-bottom: 14px;
  overflow: hidden;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.index-ai-assist__head {
  display: flex;
  gap: 8px;
  align-items: center;
  width: 100%;
  padding: 11px 14px;
  font: inherit;
  font-size: 14px;
  font-weight: 600;
  color: var(--el-text-color-primary);
  text-align: left;
  cursor: pointer;
  background: transparent;
  border: 0;
}

.index-ai-assist__head:focus-visible {
  outline: 2px solid var(--el-color-primary);
  outline-offset: -2px;
}

.index-ai-assist__spark {
  display: inline-flex;
  color: var(--el-color-primary);
}

.index-ai-assist__hint {
  font-size: 11px;
  font-weight: 400;
  color: var(--el-text-color-placeholder);
}

.index-ai-assist__chevron {
  margin-left: auto;
  color: var(--el-text-color-secondary);
}

.index-ai-assist__body {
  padding: 0 14px 12px;
}

.index-ai-assist__input :deep(.el-textarea__inner) {
  background: var(--el-bg-color);
  border-radius: 8px;
}

.index-ai-assist__foot {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-top: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.index-ai-assist__result {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 8px 10px;
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

@media (width < 600px) {
  .index-ai-assist__foot {
    flex-direction: column;
    align-items: flex-start;
  }
}
</style>
