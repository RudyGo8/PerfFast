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
          maxlength="500"
          show-word-limit
          placeholder="例如：我想衡量研发部门的项目交付效率"
          :disabled="aiLoading || duplicateLoading"
          class="index-ai-assist__input"
          @keydown.ctrl.enter.prevent="generateDraft"
        />
        <div class="index-ai-assist__foot">
          <span>基于自然语言描述生成建议，查重使用真实指标库与向量检索</span>
          <div class="index-ai-assist__actions">
            <ElButton
              type="primary"
              :icon="MagicStick"
              :loading="aiLoading"
              :disabled="!aiDescription.trim() || aiLoading || duplicateLoading"
              @click="generateDraft"
            >
              智能生成
            </ElButton>
            <ElButton
              :icon="Search"
              :loading="duplicateLoading"
              :disabled="!formData.name?.trim() || aiLoading || duplicateLoading"
              @click="checkDuplicates(false)"
            >
              AI 查重
            </ElButton>
          </div>
        </div>
        <ElAlert v-if="aiError" type="error" :closable="false" show-icon class="mt-2">
          {{ aiError }}
        </ElAlert>
        <ElAlert v-if="duplicateError" type="error" :closable="false" show-icon class="mt-2">
          {{ duplicateError }}
        </ElAlert>

        <div v-if="aiHasContent" class="index-ai-tabs" role="tablist" aria-label="AI 结果">
          <button
            type="button"
            role="tab"
            :aria-selected="aiTab === 'generation'"
            :class="{ 'is-active': aiTab === 'generation' }"
            @click="aiTab = 'generation'"
          >
            生成结果
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="aiTab === 'similar'"
            :class="{ 'is-active': aiTab === 'similar' }"
            @click="aiTab = 'similar'"
          >
            相似指标
            <span v-if="duplicateResult?.similar?.length" class="index-ai-tabs__count">
              {{ duplicateResult.similar.length }}
            </span>
          </button>
        </div>

        <div v-show="aiTab === 'generation' && aiHasContent" class="index-ai-pane">
          <div v-if="aiResult" class="index-ai-assist__result">
            <span>
              依据：{{ aiResult.basis_name || "指标库无直接匹配" }}
              <template v-if="aiResult.reason"> · {{ aiResult.reason }}</template>
            </span>
            <ElTag v-if="aiResult.model" size="small" effect="plain">{{ aiResult.model }}</ElTag>
          </div>
          <p v-else class="index-ai-empty">使用上方输入生成指标草稿。</p>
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

        <div v-show="aiTab === 'similar' && aiHasContent" class="index-ai-pane">
          <div v-if="duplicateLoading" class="index-ai-empty">正在检索指标库并计算语义相似度…</div>
          <template v-else-if="duplicateResult">
            <p class="index-ai-similar__summary">
              为你找到 {{ duplicateResult.similar.length }} 个相似指标，建议优先参考或复用：
              <span class="index-ai-similar__meta">
                {{ duplicateSourceLabel }} · {{ (duplicateResult.elapsed_ms / 1000).toFixed(1) }}s
              </span>
            </p>
            <ElAlert
              v-if="duplicateResult.warnings?.length"
              type="warning"
              :closable="false"
              show-icon
              class="mb-2"
            >
              {{ duplicateResult.warnings.join("；") }}
            </ElAlert>
            <div v-if="duplicateResult.has_risk" class="index-ai-risk">
              <span>存在重复风险，提交前需确认是复用已有指标还是继续新增。</span>
              <ElButton
                v-if="!aiDuplicateAccepted"
                type="warning"
                size="small"
                @click="confirmContinue"
              >
                确认继续新增
              </ElButton>
              <ElTag v-else type="success" size="small" effect="plain">已确认继续新增</ElTag>
            </div>
            <ul v-if="duplicateResult.similar.length" class="index-ai-similar">
              <li
                v-for="item in duplicateResult.similar"
                :key="item.id"
                class="index-ai-similar__item"
              >
                <div class="index-ai-similar__head">
                  <FaSvgIcon
                    class="index-ai-similar__icon"
                    :icon="
                      item.match_type === 'exact' ? 'ri:error-warning-line' : 'ri:file-search-line'
                    "
                  />
                  <strong>{{ item.name }}</strong>
                  <span v-if="item.code" class="index-ai-similar__code">{{ item.code }}</span>
                  <span class="index-ai-similar__score">{{ similarityLabel(item) }}</span>
                  <ElTag size="small" effect="plain" :type="similarityTagType(item)">
                    {{ similarityLevelLabel(item) }}
                  </ElTag>
                </div>
                <p class="index-ai-similar__definition">{{ item.definition || "暂无定义" }}</p>
                <p v-if="item.difference" class="index-ai-similar__difference">
                  口径差异：{{ item.difference }}
                </p>
                <p v-if="item.suggestion" class="index-ai-similar__suggestion">
                  建议：{{ item.suggestion }}
                </p>
                <div class="index-ai-similar__actions">
                  <ElButton link type="primary" size="small" @click="viewSimilar(item)">
                    查看原指标
                  </ElButton>
                  <ElButton
                    v-if="canChangeExisting"
                    link
                    type="primary"
                    size="small"
                    @click="changeSimilar(item)"
                  >
                    发起变更申请
                  </ElButton>
                </div>
              </li>
            </ul>
            <p v-else class="index-ai-empty">未发现同名或语义相似指标。</p>
          </template>
          <p v-else class="index-ai-empty">
            点击「AI 查重」检查当前名称、定义与计算公式；也可先智能生成再自动查重。
          </p>
        </div>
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
import IndexAIAPI, {
  type IndexAiDraftResult,
  type IndexAiDuplicateResult,
  type IndexAiSimilarItem,
} from "@/api/module_perf/index-ai";
import type { FormItem } from "@/components/forms/fa-form/index.vue";
import FaForm from "@/components/forms/fa-form/index.vue";
import FaDialog from "@/components/modal/fa-dialog/index.vue";
import { useUserStore } from "@stores";
import { useAuth } from "@/hooks/core/useAuth";
import { ElAlert, ElButton, ElMessage, ElMessageBox } from "element-plus";
import { MagicStick, Search } from "@element-plus/icons-vue";
import { useIndexFieldLabels } from "./index-labels";
import PerfIndexDuplicatePanel from "./index-duplicate-panel.vue";
import { useIndexMeta } from "./use-index-meta";

const emit = defineEmits<{
  saved: [mode: "create" | "update"];
  viewIndex: [id: number];
}>();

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
const aiTab = ref<"generation" | "similar">("generation");
const duplicateLoading = ref(false);
const duplicateError = ref("");
const duplicateResult = ref<IndexAiDuplicateResult | null>(null);
const duplicateSignature = ref("");
const aiDuplicateAccepted = ref(false);
let applyingAi = false;

const aiHasContent = computed(
  () =>
    !!aiResult.value || !!duplicateResult.value || duplicateLoading.value || !!duplicateError.value
);
const duplicateSourceLabel = computed(() => {
  const source = duplicateResult.value?.source;
  if (source === "vector") return "向量检索";
  if (source === "keyword") return "关键词降级";
  return "精确查重";
});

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
  aiTab.value = "generation";
  duplicateLoading.value = false;
  duplicateError.value = "";
  duplicateResult.value = null;
  duplicateSignature.value = "";
  aiDuplicateAccepted.value = false;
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
function duplicateInputSignature(): string {
  return JSON.stringify({
    name: formData.value.name?.trim() || "",
    definition: formData.value.definition?.trim() || "",
    target_ref: formData.value.target_ref?.trim() || "",
    index_type: formData.value.index_type || "",
  });
}

function similarityLabel(item: IndexAiSimilarItem): string {
  if (item.match_type === "exact") return "100% 匹配";
  if (item.similarity == null) return "关键词匹配";
  return `${Math.round(item.similarity * 100)}% 匹配`;
}

function similarityLevelLabel(item: IndexAiSimilarItem): string {
  if (item.match_type === "exact" || item.level === "high") return "建议复用";
  if (item.level === "keyword") return "关键词命中";
  return "可参考";
}

function similarityTagType(item: IndexAiSimilarItem): "warning" | "info" {
  return item.match_type === "exact" || item.level === "high" ? "warning" : "info";
}

async function checkDuplicates(auto = false) {
  const name = formData.value.name?.trim() || "";
  if (!name) {
    if (!auto) ElMessage.warning("请先填写指标名称");
    return;
  }
  if (duplicateLoading.value) return;
  const signature = duplicateInputSignature();
  duplicateLoading.value = true;
  duplicateError.value = "";
  try {
    const response = await IndexAIAPI.checkDuplicates({
      name,
      definition: formData.value.definition?.trim() || "",
      target_ref: formData.value.target_ref?.trim() || "",
      dept_id: formData.value.dept_ids?.[0] || autoResponsibleDept.value?.id,
    });
    // 请求期间表单又被修改时，旧结果作废。
    if (signature !== duplicateInputSignature()) return;
    const result = response.data?.data;
    if (!result) throw new Error("AI 查重未返回结果");
    duplicateResult.value = result;
    duplicateSignature.value = signature;
    aiDuplicateAccepted.value = false;
    aiTab.value = result.similar.length ? "similar" : "generation";
  } catch (exc: any) {
    duplicateError.value = exc?.message || "AI 查重失败，请稍后重试";
  } finally {
    duplicateLoading.value = false;
  }
}

function confirmContinue() {
  aiDuplicateAccepted.value = true;
  ElMessage.success("已确认继续新增；提交时仍会执行精确查重与审批校验");
}

function viewSimilar(item: IndexAiSimilarItem) {
  emit("viewIndex", item.id);
}

async function changeSimilar(item: IndexAiSimilarItem) {
  await startChangeFromDuplicate({
    id: item.id,
    uuid: item.uuid,
    name: item.name,
    code: item.code,
    index_type: item.index_type,
    definition: item.definition,
    status: item.status,
    version: item.version,
  });
}

watch(
  duplicateInputSignature,
  (signature) => {
    if (applyingAi) return;
    if (duplicateResult.value && signature !== duplicateSignature.value) {
      duplicateResult.value = null;
      duplicateSignature.value = "";
      aiDuplicateAccepted.value = false;
      if (aiTab.value === "similar") aiTab.value = "generation";
    }
  },
  { flush: "sync" }
);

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
    applyingAi = true;
    Object.assign(formData.value, prefill);
    // 责任部门由系统解析，AI 结果不得改写。
    formData.value.responsible_dept_id = autoResponsibleDept.value?.id;
    applyingAi = false;
    ElMessage.success("已填入指标草稿，正在自动查重");
    void checkDuplicates(true);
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
  if (
    duplicateResult.value?.has_risk &&
    duplicateSignature.value === duplicateInputSignature() &&
    !aiDuplicateAccepted.value
  ) {
    try {
      await ElMessageBox.confirm(
        "AI 查重发现同名或高度相似指标。请优先复用或发起变更；如确需新增，请确认后继续。",
        "指标查重提醒",
        { confirmButtonText: "仍然继续", cancelButtonText: "返回核对", type: "warning" }
      );
      aiDuplicateAccepted.value = true;
    } catch {
      return;
    }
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
<style scoped>
.index-ai-assist__actions {
  display: flex;
  flex: none;
  gap: 8px;
}

.index-ai-tabs {
  display: flex;
  gap: 18px;
  margin-top: 10px;
  border-bottom: 1px solid var(--el-border-color-lighter);
}

.index-ai-tabs button {
  padding: 5px 0;
  font: inherit;
  font-size: 13px;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;
}

.index-ai-tabs button.is-active {
  font-weight: 600;
  color: var(--el-color-primary);
  border-bottom-color: var(--el-color-primary);
}

.index-ai-tabs__count {
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  margin-left: 4px;
  font-size: 10px;
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 12%, transparent);
  border-radius: 8px;
}

.index-ai-pane {
  padding-top: 10px;
}

.index-ai-empty {
  padding: 10px;
  margin: 0;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
  border: 1px dashed var(--el-border-color-lighter);
  border-radius: 8px;
}

.index-ai-similar__summary {
  margin: 0 0 8px;
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.index-ai-similar__meta {
  margin-left: 6px;
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.index-ai-similar {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.index-ai-similar__item {
  padding: 9px 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.index-ai-similar__head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.index-ai-similar__icon {
  color: var(--el-color-primary);
}

.index-ai-similar__head strong {
  font-size: 13px;
  color: var(--el-text-color-primary);
}

.index-ai-similar__code {
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.index-ai-similar__score {
  padding: 1px 6px;
  font-size: 11px;
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
  border-radius: 8px;
}

.index-ai-similar__definition {
  display: -webkit-box;
  margin: 5px 0 0;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: 12px;
  line-height: 1.5;
  color: var(--el-text-color-regular);
  -webkit-box-orient: vertical;
}

.index-ai-similar__difference,
.index-ai-similar__suggestion {
  margin: 4px 0 0;
  font-size: 11px;
  line-height: 1.5;
  color: var(--el-text-color-secondary);
}

.index-ai-similar__suggestion {
  color: var(--el-color-warning-dark-2);
}

.index-ai-similar__actions {
  display: flex;
  justify-content: flex-end;
  margin-top: 2px;
}

.index-ai-risk {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  margin-top: 10px;
  font-size: 12px;
  color: var(--el-color-warning-dark-2);
  background: color-mix(in srgb, var(--el-color-warning) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-warning) 30%, var(--el-border-color-lighter));
  border-radius: 8px;
}

@media (width < 600px) {
  .index-ai-assist__foot {
    flex-direction: column;
    align-items: flex-start;
  }

  .index-ai-assist__actions {
    justify-content: flex-end;
    width: 100%;
  }
}
</style>
