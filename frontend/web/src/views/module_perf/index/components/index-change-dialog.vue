<!--
  指标新增 / 变更申请弹窗（指标管理、指标库共用）。
  新增展示名称、定义与计算公式、类型、属性、推荐应用组织、取数源；变更原因仅变更时出现。
  责任部门按当前身份自动解析，解析不到时才要求手工选择。
  新增提交前强制查重：同名指标需显式确认，同名在途申请直接阻断；变更直接生成审批单。
-->
<template>
  <FaDialog
    v-model="dialog.visible"
    :title="dialog.title"
    width="760px"
    :dialog-class="isCreate ? 'crud-embed-dialog index-create-dialog' : 'crud-embed-dialog'"
    modal-class="crud-embed-dialog"
    :form-mode="dialog.type"
    :confirm-loading="submitLoading || duplicateChecking || duplicateLoading"
    @cancel="handleDialogClose"
    @close="handleDialogClose"
    @confirm="handleFormSubmit()"
  >
    <ElAlert
      :title="operationHint"
      type="info"
      :closable="false"
      :show-icon="!isCreate"
      class="mb-3"
      :class="{ 'index-create-flow': isCreate }"
    />

    <ElAlert v-if="metaError" type="warning" :closable="false" show-icon class="mb-3">
      <div class="flex items-center justify-between gap-2">
        <span class="text-xs">{{ labels.metaLoadFailed }}</span>
        <ElButton link type="primary" @click="reloadMeta">{{ labels.metaRetry }}</ElButton>
      </div>
    </ElAlert>

    <!-- 变更版本预览：版本号递增 + 变更前后 Diff（1207 评审口径） -->
    <section v-if="versionChange" class="index-version-preview mb-3">
      <div class="index-version-preview__head">
        <span>{{ labels.versionChange }}</span>
        <ElTag size="small" type="warning" effect="plain">
          {{ versionChange.from }} → {{ versionChange.to }}
        </ElTag>
        <span class="text-xs text-(--el-text-color-secondary)">
          {{ labels.versionChangeHint }}
        </span>
      </div>
      <FaTable
        disable-row-drag
        empty-height="auto"
        height="auto"
        v-if="changeDiffRows.length"
        :data="changeDiffRows"
        size="small"
        border
        class="mt-2"
      >
        <ElTableColumn prop="field" :label="labels.versionField" width="150" />
        <ElTableColumn prop="before" :label="labels.versionBefore" min-width="200">
          <template #default="{ row }">
            <span class="whitespace-pre-wrap">{{ row.before }}</span>
          </template>
        </ElTableColumn>
        <ElTableColumn prop="after" :label="labels.versionAfter" min-width="200">
          <template #default="{ row }">
            <span class="whitespace-pre-wrap">{{ row.after }}</span>
          </template>
        </ElTableColumn>
      </FaTable>
      <p v-else class="index-version-preview__empty">{{ labels.versionNoDiff }}</p>
    </section>

    <section v-if="dialog.type === 'create'" class="index-ai-assist">
      <div class="index-ai-assist__head">
        <strong class="index-ai-assist__title">
          {{ t("module_perf.index.ai.createAssistTitle") }}
          <FaInfoTip :content="t('module_perf.index.ai.createAssistHint')" />
        </strong>
      </div>
      <div class="index-ai-assist__body">
        <div class="index-ai-assist__input">
          <span class="index-ai-assist__avatar"
            ><AgentAvatar
              scene="index"
              :state="
                aiTab === 'generation'
                  ? requestState(aiLoading, !!aiError, !!aiResult)
                  : requestState(duplicateLoading, !!duplicateError, !!duplicateResult)
              "
          /></span>
          <ElInput
            v-model="aiDescription"
            :aria-label="t('module_perf.index.ai.createAssistTitle')"
            :placeholder="t('module_perf.index.ai.createAssistPlaceholder')"
            :disabled="aiLoading || duplicateLoading"
            maxlength="500"
            @keydown.enter.stop.prevent="generateDraft"
          />
          <ElButton
            color="var(--ai-avatar-index-deep)"
            :loading="aiLoading"
            :disabled="!aiDescription.trim() || aiLoading || duplicateLoading"
            @click="generateDraft"
          >
            {{ t("module_perf.index.ai.createAssistGenerate") }}
          </ElButton>
        </div>
        <ElAlert v-if="aiError" type="error" :closable="false" show-icon class="mt-2">
          {{ aiError }}
        </ElAlert>
        <ElAlert v-if="duplicateError" type="error" :closable="false" show-icon class="mt-2">
          {{ duplicateError }}
        </ElAlert>

        <div
          v-if="aiHasContent"
          class="index-ai-tabs"
          role="tablist"
          :aria-label="t('module_perf.index.ai.aiResultAria')"
        >
          <button
            type="button"
            role="tab"
            :aria-selected="aiTab === 'generation'"
            :class="{ 'is-active': aiTab === 'generation' }"
            @click="aiTab = 'generation'"
          >
            {{ t("module_perf.index.ai.tabGeneration") }}
          </button>
          <button
            type="button"
            role="tab"
            :aria-selected="aiTab === 'similar'"
            :class="{ 'is-active': aiTab === 'similar' }"
            @click="aiTab = 'similar'"
          >
            {{ t("module_perf.index.ai.tabSimilar") }}
            <span v-if="duplicateResult?.similar?.length" class="index-ai-tabs__count">
              {{ duplicateResult.similar.length }}
            </span>
          </button>
        </div>

        <div v-show="aiTab === 'generation' && aiHasContent" class="index-ai-pane">
          <div v-if="aiResult" class="index-ai-assist__result">
            <span>
              {{
                t("module_perf.index.ai.basis", {
                  name: aiResult.basis_name || t("module_perf.index.ai.noDirectMatch"),
                })
              }}
              <template v-if="aiResult.reason"> · {{ aiResult.reason }}</template>
            </span>
            <ElTag v-if="aiResult.model" size="small" effect="plain">{{ aiResult.model }}</ElTag>
          </div>
          <template v-if="aiResult">
            <div class="index-ai-adopt__bar">
              <span class="index-ai-adopt__title">{{ t("module_perf.index.ai.adoptTitle") }}</span>
              <div class="index-ai-adopt__bulk">
                <ElButton size="small" :disabled="!aiFieldRows.length" @click="adoptAllFields">
                  {{ t("module_perf.index.ai.adoptAll") }}
                </ElButton>
                <ElButton size="small" :disabled="!adoptedCount" @click="undoAllFields">
                  {{ t("module_perf.index.ai.adoptUndoAll") }}
                </ElButton>
              </div>
            </div>
            <ul class="index-ai-adopt">
              <li v-for="row in aiFieldRows" :key="row.key" class="index-ai-adopt__item">
                <div class="index-ai-adopt__head">
                  <strong>{{ row.label }}</strong>
                  <ElTag v-if="row.adopted" size="small" type="success" effect="plain">{{
                    t("module_perf.index.ai.adopted")
                  }}</ElTag>
                  <ElTag v-else-if="row.edited" size="small" type="info" effect="plain">
                    {{ t("module_perf.index.ai.adoptKeepEdited") }}
                  </ElTag>
                  <span class="index-ai-adopt__action">
                    <ElButton
                      v-if="!row.adopted"
                      link
                      type="primary"
                      size="small"
                      @click="adoptField(row.key)"
                    >
                      {{ t("module_perf.index.ai.adoptField") }}
                    </ElButton>
                    <ElButton v-else link type="warning" size="small" @click="undoField(row.key)">
                      {{ t("module_perf.index.ai.adoptUndo") }}
                    </ElButton>
                  </span>
                </div>
                <div class="index-ai-adopt__values">
                  <span class="index-ai-adopt__label">{{
                    t("module_perf.index.ai.adoptOriginal")
                  }}</span>
                  <span class="index-ai-adopt__value">
                    {{ row.current || t("module_perf.index.ai.adoptEmpty") }}
                  </span>
                </div>
                <div class="index-ai-adopt__values">
                  <span class="index-ai-adopt__label">{{
                    t("module_perf.index.ai.adoptSuggested")
                  }}</span>
                  <span class="index-ai-adopt__value is-suggested">{{ row.suggested }}</span>
                </div>
              </li>
            </ul>
            <p class="index-ai-adopt__hint">{{ t("module_perf.index.ai.adoptHint") }}</p>
          </template>
          <p v-else class="index-ai-empty">{{ t("module_perf.index.ai.draftEmptyHint") }}</p>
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
          <div v-if="duplicateLoading" class="index-ai-empty">
            {{ t("module_perf.index.ai.searching") }}
          </div>
          <template v-else-if="duplicateResult">
            <p class="index-ai-similar__summary">
              <template v-if="duplicateResult.similar.length">
                {{
                  t("module_perf.index.ai.similarFound", { count: duplicateResult.similar.length })
                }}
              </template>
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
              <span>{{ t("module_perf.index.ai.riskHint") }}</span>
              <ElButton
                v-if="!aiDuplicateAccepted"
                type="warning"
                size="small"
                @click="confirmContinue"
              >
                {{ t("module_perf.index.ai.confirmContinue") }}
              </ElButton>
              <ElTag v-else type="success" size="small" effect="plain">{{
                t("module_perf.index.ai.confirmedContinue")
              }}</ElTag>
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
                <p class="index-ai-similar__definition">
                  {{ item.definition || t("module_perf.index.ai.noDefinition") }}
                </p>
                <p v-if="item.difference" class="index-ai-similar__difference">
                  {{ t("module_perf.index.ai.difference", { text: item.difference }) }}
                </p>
                <p v-if="item.suggestion" class="index-ai-similar__suggestion">
                  {{ t("module_perf.index.ai.suggestion", { text: item.suggestion }) }}
                </p>
                <div class="index-ai-similar__actions">
                  <ElButton link type="primary" size="small" @click="viewSimilar(item)">
                    {{ t("module_perf.index.ai.viewOriginal") }}
                  </ElButton>
                  <ElButton
                    v-if="canChangeExisting"
                    link
                    type="primary"
                    size="small"
                    @click="changeSimilar(item)"
                  >
                    {{ t("module_perf.index.ai.requestChange") }}
                  </ElButton>
                </div>
              </li>
            </ul>
            <p v-else class="index-ai-empty">{{ t("module_perf.index.ai.noSimilar") }}</p>
          </template>
          <p v-else class="index-ai-empty">
            {{ t("module_perf.index.ai.createDuplicateHint") }}
          </p>
        </div>
      </div>
    </section>

    <FaForm
      :key="formRenderKey"
      ref="formRef"
      v-model="formData"
      :scrollbar="!isCreate"
      max-height="66vh"
      :items="formItems"
      :rules="formRules"
      label-position="top"
      :span="12"
      :gutter="16"
      :show-reset="false"
      :show-submit="false"
      class="crud-dialog-art-form"
      :class="{ 'index-create-form': isCreate }"
    >
      <!-- 责任部门优先按当前身份自动解析；无法解析时才退回手工选择 -->
      <template #responsible_dept_display>
        <div class="flex flex-col gap-0.5">
          <span class="text-base">{{ responsibleDeptName || "—" }}</span>
          <span class="text-xs text-(--el-text-color-secondary)">{{ responsibleDeptHint }}</span>
        </div>
      </template>
    </FaForm>

    <PerfIndexDuplicatePanel
      v-if="dialog.type === 'create' && hasDuplicateInfo"
      :matches="duplicateMatches"
      :applications="duplicateApplications"
      :has-in-flight="duplicateInFlight"
      :semantic-matches="semanticMatches"
      :changeable="canChangeExisting"
      @change-existing="startChangeFromDuplicate"
    />
    <template v-if="isCreate" #footer>
      <div class="index-create-footer">
        <ElButton
          :loading="duplicateLoading"
          :disabled="!formData.name?.trim() || aiLoading || duplicateLoading || submitting"
          @click="checkDuplicates()"
        >
          <AgentAvatar
            v-if="!duplicateLoading"
            class="mr-1"
            scene="index"
            :size="30"
            :state="requestState(false, !!duplicateError, !!duplicateResult)"
          />
          {{ t("module_perf.index.ai.createDuplicateAction") }}
        </ElButton>
        <ElButton @click="handleDialogClose">{{ t("common.cancel") }}</ElButton>
        <ElButton
          color="#2563eb"
          :loading="submitting"
          :disabled="aiLoading || duplicateLoading"
          @click="handleFormSubmit()"
        >
          {{ confirmText }}
        </ElButton>
      </div>
    </template>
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
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
import { useUserStore } from "@stores";
import { useAuth } from "@/hooks/core/useAuth";
import { ElAlert, ElButton, ElMessage, ElMessageBox, ElTableColumn } from "element-plus";
import { useIndexFieldLabels } from "./index-labels";
import PerfIndexDuplicatePanel from "./index-duplicate-panel.vue";
import { useIndexMeta } from "./use-index-meta";
import { useSubmitFeedback } from "./use-submit-feedback";

const emit = defineEmits<{
  saved: [mode: "create" | "update"];
  viewIndex: [id: number];
}>();

const { t } = useI18n();
const labels = useIndexFieldLabels();
const { notifySubmitted } = useSubmitFeedback();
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
  deptOptions,
  load: loadMeta,
  reload: reloadMeta,
} = useIndexMeta();

onMounted(() => void loadMeta());

const formRef = ref<InstanceType<typeof FaForm> | null>(null);
const formRenderKey = ref(0);
const { dialogVisible: dialog } = useCrudDialog();
const isCreate = computed(() => dialog.type === "create");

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
  request_id: undefined,
};
const formData = ref<PerfIndexForm>({ ...initialForm });
/** 变更申请的原指标快照：用于版本预览与「变更前/变更后」Diff */
const originalItem = ref<PerfIndexItem | null>(null);

/** 变更版本预览：提交后自动递增主版本号（v1.0 → v2.0） */
const versionChange = computed(() => {
  const item = originalItem.value;
  if (dialog.type !== "update" || !item) return null;
  const current = item.version ?? 1;
  return { from: `v${current}.0`, to: `v${current + 1}.0` };
});

function deptNamesText(ids?: number[] | null): string {
  const names = (ids ?? [])
    .map(
      (id) =>
        deptOptions.value.find((option) => Number(option.value) === Number(id))?.label ?? `#${id}`
    )
    .sort();
  return names.length ? names.join("、") : t("module_perf.index.labels.deptsGeneral");
}

function sourceDeptText(id?: number | null): string {
  if (id == null) return "—";
  return deptOptions.value.find((option) => Number(option.value) === Number(id))?.label ?? `#${id}`;
}

function textOf(value?: string | null): string {
  return (value ?? "").trim();
}

/** 变更前后 Diff：只列真正变化的字段，未修改时提示无需变更 */
const changeDiffRows = computed(() => {
  const item = originalItem.value;
  if (dialog.type !== "update" || !item) return [];
  const form = formData.value;
  const rows = [
    {
      field: t("module_perf.index.common.name"),
      before: textOf(item.name),
      after: textOf(form.name),
    },
    {
      field: t("module_perf.index.common.definition"),
      before: textOf(item.definition),
      after: textOf(form.definition),
    },
    {
      field: labels.value.attribute,
      before: textOf(item.attribute),
      after: textOf(form.attribute),
    },
    {
      field: t("module_perf.index.common.category"),
      before: textOf(item.category),
      after: textOf(form.category),
    },
    {
      field: labels.value.recommendedDepts,
      before: deptNamesText(item.dept_ids),
      after: deptNamesText(form.dept_ids),
    },
    {
      field: labels.value.sourceDept,
      before: sourceDeptText(item.source_dept_id),
      after: sourceDeptText(form.source_dept_id),
    },
    {
      field: t("module_perf.index.common.targetRef"),
      before: textOf(item.target_ref),
      after: textOf(form.target_ref),
    },
    {
      field: t("module_perf.index.common.history"),
      before: textOf(item.history),
      after: textOf(form.history),
    },
  ];
  return rows
    .filter((row) => row.before !== row.after)
    .map((row) => ({ ...row, before: row.before || "—", after: row.after || "—" }));
});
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

// 逐字段采纳：adopted 记录每个字段「采纳前」的内容，用于单字段撤销。
const AI_FIELD_KEYS = ["name", "index_type", "attribute", "definition", "source_dept_id"] as const;
type AiFieldKey = (typeof AI_FIELD_KEYS)[number];
const aiAdopted = ref<Record<string, string>>({});

const aiHasContent = computed(
  () =>
    !!aiResult.value || !!duplicateResult.value || duplicateLoading.value || !!duplicateError.value
);
function fieldText(key: AiFieldKey, value: unknown): string {
  if (value == null || value === "") return "";
  if (key === "source_dept_id") {
    return (
      deptOptions.value.find((option) => option.value === Number(value))?.label ?? String(value)
    );
  }
  return String(value);
}

/** 待采纳字段：只包含表单里真实存在、且 AI 给出非空建议的字段。 */
const aiFieldRows = computed(() => {
  const draft = aiResult.value?.draft;
  if (!draft) return [];
  return AI_FIELD_KEYS.flatMap((key) => {
    const suggested = fieldText(key, (draft as unknown as Record<string, unknown>)[key]);
    if (!suggested) return [];
    const current = fieldText(key, formData.value[key as keyof PerfIndexForm]);
    // 用户已填且与建议不同的字段：标记为保留，「全部采纳」不会覆盖人工内容。
    const edited = Boolean(current) && current !== suggested;
    return [
      {
        key,
        label: aiFieldLabels[key] || key,
        current,
        suggested,
        edited,
        adopted: key in aiAdopted.value,
      },
    ];
  });
});

const adoptedCount = computed(() => Object.keys(aiAdopted.value).length);

function adoptField(key: AiFieldKey) {
  const draft = aiResult.value?.draft;
  if (!draft) return;
  const suggested = (draft as unknown as Record<string, unknown>)[key];
  if (suggested == null || String(suggested).trim() === "") return;
  if (!(key in aiAdopted.value)) {
    aiAdopted.value[key] = String(formData.value[key as keyof PerfIndexForm] ?? "");
  }
  applyingAi = true;
  (formData.value as unknown as Record<string, unknown>)[key] =
    key === "source_dept_id" ? Number(suggested) : String(suggested);
  applyingAi = false;
  scheduleDuplicateCheck();
}

function undoField(key: AiFieldKey) {
  if (!(key in aiAdopted.value)) return;
  const before = aiAdopted.value[key];
  applyingAi = true;
  (formData.value as unknown as Record<string, unknown>)[key] =
    before === "" ? undefined : key === "source_dept_id" ? Number(before) : before;
  applyingAi = false;
  delete aiAdopted.value[key];
  scheduleDuplicateCheck();
}

/** 全部采纳：保留用户已编辑的非空字段，避免覆盖人工内容。 */
function adoptAllFields() {
  for (const row of aiFieldRows.value) {
    if (row.adopted || (row.edited && row.current)) continue;
    adoptField(row.key);
  }
}

function undoAllFields() {
  for (const key of Object.keys(aiAdopted.value) as AiFieldKey[]) undoField(key);
}

function resetAiAdoption() {
  aiAdopted.value = {};
}

const duplicateSourceLabel = computed(() => {
  const source = duplicateResult.value?.source;
  if (source === "vector") return t("module_perf.index.ai.sourceVector");
  if (source === "keyword") return t("module_perf.index.ai.sourceKeyword");
  return t("module_perf.index.ai.sourceExact");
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
  ...(dialog.type === "update"
    ? {
        change_reason: [
          { required: true, message: labels.value.changeReasonRequired, trigger: "blur" },
        ],
      }
    : {}),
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
    originalItem.value = item;
    loadedResponsibleDeptName.value = item.owner_dept_name ?? null;
    return {
      data: {
        data: {
          ...item,
          responsible_dept_id: item.owner_dept_id ?? undefined,
        },
      },
    };
  },
  createApi: async (form) => {
    const res = await PerfIndexAPI.createIndex(normalizeForm(form));
    const data = res.data.data;
    if (data.status === "approved") ElMessage.success(labels.value.directCreateSuccess);
    else void notifySubmitted(data.change_no);
    return res;
  },
  updateApi: async (id, form) => {
    const res = await PerfIndexAPI.updateIndex(id, normalizeForm(form));
    const data = res.data.data;
    if (data.status === "approved") ElMessage.success(labels.value.directEditSuccess);
    else void notifySubmitted(data.change_no);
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

const submitting = computed(() => submitLoading.value || duplicateChecking.value);
const confirmText = computed(() =>
  direct.value
    ? t("module_perf.index.management.confirmCreate")
    : t("module_perf.index.management.submitApproval")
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
  originalItem.value = null;
  loadedResponsibleDeptName.value = null;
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
  resetAiAdoption();
  await Promise.all([loadIdentityDept(), loadMeta()]);
  await handleOpenDialog("create");
  formData.value.request_id = newRequestId();
  formData.value.responsible_dept_id = autoResponsibleDept.value?.id;
}

const aiFieldLabels: Record<string, string> = {
  name: t("module_perf.index.common.name"),
  index_type: t("module_perf.index.common.indexType"),
  attribute: labels.value.attribute,
  definition: t("module_perf.index.common.definition"),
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
  if (item.match_type === "exact") return t("module_perf.index.ai.matchExact");
  if (item.similarity == null) return t("module_perf.index.ai.matchKeyword");
  return t("module_perf.index.ai.matchPercent", { value: Math.round(item.similarity * 100) });
}

function similarityLevelLabel(item: IndexAiSimilarItem): string {
  if (item.match_type === "exact") return t("module_perf.index.ai.levelExact");
  if (item.level === "high") return t("module_perf.index.ai.levelHigh");
  if (item.level === "medium") return t("module_perf.index.ai.levelMedium");
  if (item.level === "keyword") return t("module_perf.index.ai.levelKeyword");
  return t("module_perf.index.ai.levelWeak");
}

function similarityTagType(item: IndexAiSimilarItem): "warning" | "info" {
  return item.match_type === "exact" || item.level === "high" ? "warning" : "info";
}

async function checkDuplicates(auto = false): Promise<boolean> {
  const name = formData.value.name?.trim() || "";
  if (!name) {
    if (!auto) ElMessage.warning(t("module_perf.index.ai.nameRequired"));
    return false;
  }
  if (duplicateLoading.value) return false;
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
    // 请求期间表单又被修改时，旧结果作废，绝不用过期结果覆盖最新内容。
    if (signature !== duplicateInputSignature()) return false;
    const result = response.data?.data;
    if (!result) throw new Error(t("module_perf.index.ai.noResult"));
    duplicateResult.value = result;
    duplicateSignature.value = signature;
    aiDuplicateAccepted.value = false;
    if (!auto || result.similar.length) aiTab.value = "similar";
    return true;
  } catch (exc: any) {
    duplicateError.value = exc?.message || t("module_perf.index.ai.checkFailed");
    return false;
  } finally {
    duplicateLoading.value = false;
  }
}

/** 输入变化后防抖查重，避免每次按键都打后端。 */
const scheduleDuplicateCheck = useDebounceFn(() => {
  if (dialog.type !== "create" || !dialog.visible) return;
  if ((formData.value.name?.trim().length ?? 0) < 2) return;
  void checkDuplicates(true);
}, 600);

function confirmContinue() {
  aiDuplicateAccepted.value = true;
  ElMessage.success(t("module_perf.index.ai.continueConfirmed"));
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
    scheduleDuplicateCheck();
  },
  { flush: "sync" }
);

async function generateDraft() {
  const description = aiDescription.value.trim();
  if (!description || aiLoading.value || duplicateLoading.value) return;
  aiLoading.value = true;
  aiError.value = "";
  try {
    const response = await IndexAIAPI.generateDraft({
      description,
      // 优先使用已选的推荐应用组织；未选时才用当前身份部门。
      dept_id: formData.value.dept_ids?.[0] || autoResponsibleDept.value?.id,
    });
    const result = response.data?.data;
    if (!result) throw new Error(t("module_perf.index.ai.noDraft"));
    // 生成只产生建议：不直接改写表单，失败也不影响已填内容。
    aiResult.value = result;
    aiAdopted.value = {};
    aiTab.value = "generation";
    ElMessage.success(t("module_perf.index.ai.draftGenerated"));
    if (formData.value.name?.trim()) void checkDuplicates(true);
  } catch (exc: any) {
    aiError.value = exc?.message || t("module_perf.index.ai.generateFailed");
  } finally {
    aiLoading.value = false;
  }
}

async function openEdit(row: Pick<PerfIndexItem, "id">) {
  if (row.id == null) return;
  resetDuplicateState();
  originalItem.value = null;
  loadedResponsibleDeptName.value = null;
  try {
    await handleOpenDialog("update", Number(row.id));
  } catch {
    // 详情加载失败时不留空白弹窗；失败提示由请求拦截器统一给出
    await handleClose();
    ElMessage.error(labels.value.detailLoadFailed);
    return;
  }
  formData.value.request_id = newRequestId();
}

/** 新增提交前查重：结果必须与当前表单一致，同名需确认，在途申请直接阻断 */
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
  if (duplicateLoading.value) {
    ElMessage.warning(t("module_perf.index.ai.duplicateChecking"));
    return;
  }
  // 提交前必须展示与当前名称/定义一致的查重结果；缺失或过期就当场补查。
  const fresh =
    duplicateResult.value !== null && duplicateSignature.value === duplicateInputSignature();
  if (!fresh) {
    const checked = await checkDuplicates(true);
    if (!checked) {
      ElMessage.warning(t("module_perf.index.ai.duplicateRequired"));
      return;
    }
  }
  if (duplicateResult.value?.has_risk && !aiDuplicateAccepted.value) {
    try {
      await ElMessageBox.confirm(
        t("module_perf.index.ai.riskConfirm"),
        t("module_perf.index.ai.riskTitle"),
        {
          confirmButtonText: t("module_perf.index.ai.stillContinue"),
          cancelButtonText: t("module_perf.index.ai.backToCheck"),
          type: "warning",
        }
      );
      aiDuplicateAccepted.value = true;
    } catch {
      return;
    }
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
    if (duplicateInFlight.value) {
      ElMessage.error(labels.value.inFlightHint);
      return;
    }
    if (duplicateMatches.value.length) {
      // 生效库内不允许重名：同名只能对已有指标发起变更，不给「强行新增」的口子
      ElMessage.error(labels.value.duplicateHint);
      return;
    }
    if (semanticMatches.value.length) {
      // 语义相似只是建议，不阻断提交
      ElMessage.warning(labels.value.semanticHint);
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
  const definition: FormItem = {
    key: "definition",
    label: t("module_perf.index.common.definition"),
    type: "input",
    span: 24,
    props: {
      type: "textarea",
      placeholder: t(
        isCreate.value
          ? "module_perf.index.management.createDefinitionPlaceholder"
          : "module_perf.index.management.definitionPlaceholder"
      ),
      rows: isCreate.value ? 3 : 5,
      maxlength: 5000,
    },
  };
  const items: FormItem[] = [
    {
      key: "name",
      label: t(
        isCreate.value
          ? "module_perf.index.management.createNameLabel"
          : "module_perf.index.common.name"
      ),
      type: "input",
      span: isCreate.value ? 24 : 12,
      props: {
        placeholder: t(
          isCreate.value
            ? "module_perf.index.management.createNamePlaceholder"
            : "module_perf.index.management.namePlaceholder"
        ),
        maxlength: 500,
      },
    },
    ...(isCreate.value ? [definition] : []),
    {
      key: "index_type",
      label: t("module_perf.index.common.indexType"),
      type: "select",
      span: 12,
      props: {
        placeholder: t(
          isCreate.value
            ? "module_perf.index.management.typeRequired"
            : "module_perf.index.common.all"
        ),
        options: typeOptions.value,
        filterable: true,
        // 指标类型正式入库后锁定
        disabled: dialog.type === "update",
      },
    },
    {
      key: "attribute",
      label: isCreate.value
        ? t("module_perf.index.management.createAttributeLabel")
        : labels.value.attribute,
      type: "select",
      span: 12,
      props: {
        placeholder: isCreate.value
          ? t("module_perf.index.library.attributeUnset")
          : labels.value.attributePlaceholder,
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
      label: isCreate.value
        ? t("module_perf.index.management.createSourceLabel")
        : labels.value.sourceDept,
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
  } else if (!isCreate.value) {
    items.push({
      key: "responsible_dept_display",
      label: labels.value.responsibleDept,
      span: 12,
    });
  }
  if (!isCreate.value) {
    items.push(definition, {
      key: "change_reason",
      label: labels.value.changeReason,
      type: "input",
      span: 24,
      props: {
        type: "textarea",
        rows: 2,
        maxlength: 1000,
        placeholder: labels.value.changeReasonPlaceholder,
      },
    });
  }
  return items;
});

defineExpose({ openCreate, openEdit });
</script>

<style scoped>
:global(.index-create-dialog.el-dialog) {
  display: flex;
  flex-direction: column;
}

:global(.index-create-dialog.el-dialog:not(.is-fullscreen)) {
  max-width: calc(100vw - 24px);
  max-height: calc(100dvh - 24px);
}

:global(.index-create-dialog .el-dialog__body) {
  min-height: 0;
  overflow-y: auto;
}

:global(.index-create-dialog .el-dialog__footer) {
  flex-shrink: 0;
  background: var(--el-fill-color-lighter);
}

.index-create-flow {
  margin-bottom: 12px;
  color: color-mix(in srgb, #2563eb 75%, var(--el-text-color-primary));
  background: color-mix(in srgb, #2563eb 7%, var(--el-bg-color));
  border: 1px solid color-mix(in srgb, #2563eb 30%, var(--el-bg-color));
}

.index-create-form {
  padding: 0;
}

.index-create-form :deep(.el-form-item) {
  margin-bottom: 16px;
}

.index-create-form :deep(.el-form-item__label) {
  height: auto !important;
  margin-bottom: 6px;
  line-height: 1.45 !important;
}

.index-create-form :deep(.el-input__wrapper),
.index-create-form :deep(.el-select__wrapper),
.index-ai-assist__input :deep(.el-input__wrapper) {
  min-height: 40px;
}

.index-create-footer {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  justify-content: flex-end;
}

.index-create-footer :deep(.el-button + .el-button) {
  margin-left: 0;
}

.index-ai-assist {
  padding: 12px 14px;
  margin-bottom: 18px;
  color: color-mix(in srgb, var(--ai-avatar-index-deep) 75%, var(--el-text-color-primary));
  background: color-mix(in srgb, var(--ai-avatar-index-deep) 6%, var(--el-bg-color));
  border: 1px solid color-mix(in srgb, var(--ai-avatar-index-deep) 32%, var(--el-bg-color));
  border-radius: 8px;
}

.index-ai-assist__head {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--font-size-body);
}

.index-ai-assist__title {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.index-ai-assist__input {
  display: flex;
  gap: 8px;
  align-items: stretch;
}

.index-ai-assist__avatar {
  display: block;
  flex: none;
  width: 40px;
  height: 40px;
}

.index-ai-assist__input :deep(.el-button) {
  flex-shrink: 0;
  height: auto;
}

.index-ai-assist__result {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 8px 10px;
  margin-top: 10px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-text-color-regular);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

@media (width < 480px) {
  .index-ai-assist__input {
    flex-direction: column;
  }

  .index-ai-assist__input :deep(.el-button) {
    min-height: 34px;
  }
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
  font-size: var(--font-size-data);
  color: var(--el-text-color-secondary);
  cursor: pointer;
  background: transparent;
  border: 0;
  border-bottom: 2px solid transparent;
}

.index-ai-tabs button.is-active {
  font-weight: var(--font-weight-semibold);
  color: var(--el-color-primary);
  border-bottom-color: var(--el-color-primary);
}

.index-ai-tabs__count {
  display: inline-grid;
  place-items: center;
  min-width: 16px;
  height: 16px;
  margin-left: 4px;
  font-size: var(--font-size-caption);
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
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
  background: var(--el-bg-color);
  border: 1px dashed var(--el-border-color-lighter);
  border-radius: 8px;
}

.index-ai-similar__summary {
  margin: 0 0 8px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
}

.index-ai-similar__meta {
  margin-left: 6px;
  font-size: var(--font-size-caption);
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
  font-size: var(--font-size-data);
  color: var(--el-text-color-primary);
}

.index-ai-similar__code {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.index-ai-similar__score {
  padding: 1px 6px;
  font-size: var(--font-size-caption);
  color: var(--el-color-primary);
  background: color-mix(in srgb, var(--el-color-primary) 10%, transparent);
  border-radius: 8px;
}

.index-ai-similar__definition {
  display: -webkit-box;
  margin: 5px 0 0;
  overflow: hidden;
  -webkit-line-clamp: 2;
  font-size: var(--font-size-caption);
  line-height: 1.5;
  color: var(--el-text-color-regular);
  -webkit-box-orient: vertical;
}

.index-ai-similar__difference,
.index-ai-similar__suggestion {
  margin: 4px 0 0;
  font-size: var(--font-size-caption);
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

.index-ai-adopt__bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}

.index-ai-adopt__title {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.index-ai-adopt__bulk {
  display: flex;
  gap: 8px;
}

.index-ai-adopt {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: 8px 0 0;
  list-style: none;
}

.index-ai-adopt__item {
  padding: 8px 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.index-ai-adopt__head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.index-ai-adopt__head strong {
  font-size: var(--font-size-data);
  color: var(--el-text-color-primary);
}

.index-ai-adopt__action {
  margin-left: auto;
}

.index-ai-adopt__values {
  display: flex;
  gap: 6px;
  margin-top: 3px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
}

.index-ai-adopt__label {
  flex: none;
  color: var(--el-text-color-placeholder);
}

.index-ai-adopt__value {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  color: var(--el-text-color-regular);
  -webkit-box-orient: vertical;
}

.index-ai-adopt__value.is-suggested {
  color: var(--el-color-primary);
}

.index-ai-adopt__hint {
  margin: 6px 0 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.index-version-preview {
  padding: 12px 14px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.index-version-preview__head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.index-version-preview__empty {
  margin: 8px 0 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.index-ai-risk {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  padding: 8px 10px;
  margin-top: 10px;
  font-size: var(--font-size-caption);
  color: var(--el-color-warning-dark-2);
  background: color-mix(in srgb, var(--el-color-warning) 8%, transparent);
  border: 1px solid color-mix(in srgb, var(--el-color-warning) 30%, var(--el-border-color-lighter));
  border-radius: 8px;
}
</style>
