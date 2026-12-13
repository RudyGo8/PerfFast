<!--
  AI 智能填充区（指标新增 / 合约自主新增共用）。

  - 场景只决定头像与强调色（智标=琥珀金，智约=绿色），交互与指标新增完全一致；
  - 生成只产出建议：组件负责展示与逐项采纳，调用方决定如何写回表单；
  - 合约先预览，明确确认后才写入本地表单。
-->
<template>
  <section class="ai-draft-assist" :class="`is-${scene}`" :aria-label="title">
    <div class="ai-draft-assist__head">
      <strong class="ai-draft-assist__title">
        {{ title }}
        <FaInfoTip v-if="hint" :content="hint" />
      </strong>
      <ElTag v-if="result?.model" size="small" type="info" effect="plain">
        {{ result.model }}
      </ElTag>
    </div>

    <div class="ai-draft-assist__input">
      <span class="ai-draft-assist__avatar">
        <AgentAvatar
          :scene="scene"
          :state="requestState(loading, Boolean(error), Boolean(result))"
        />
      </span>
      <ElInput
        v-model="description"
        @input="preview && (result = null)"
        :aria-label="title"
        :placeholder="placeholder"
        :disabled="loading"
        maxlength="500"
        @keydown.enter.stop.prevent="run"
      />
      <ElButton
        :color="`var(--ai-avatar-${scene}-deep)`"
        :loading="loading"
        :disabled="!description.trim() || loading"
        @click="run"
      >
        {{ preview && result ? t("module_perf.contractAi.regenerate") : generateLabel }}
      </ElButton>
    </div>

    <ElAlert v-if="error" type="error" :closable="false" show-icon class="mt-2">
      {{ error }}
    </ElAlert>

    <template v-if="result">
      <div class="ai-draft-assist__result">
        <span>
          {{
            t("module_perf.aiDraft.basis", {
              name: result.basis_name || t("module_perf.aiDraft.noDirectMatch"),
            })
          }}
          <template v-if="result.reason"> · {{ result.reason }}</template>
        </span>
      </div>

      <template v-if="preview">
        <dl class="draft-preview">
          <template v-for="row in rows" :key="row.key">
            <dt>{{ row.label }}</dt>
            <dd>
              {{ row.suggested }}
              <small v-if="row.edited">{{ t("module_perf.aiDraft.adoptKeepEdited") }}</small>
            </dd>
          </template>
        </dl>
        <div class="flex justify-end gap-2">
          <ElButton size="small" :disabled="loading" @click="result = null">{{
            t("common.cancel")
          }}</ElButton>
          <ElButton
            size="small"
            type="primary"
            :disabled="loading || !canAdoptAll"
            @click="confirmFill"
            >{{ t("module_perf.contractAi.confirmFill") }}</ElButton
          >
        </div>
      </template>
      <template v-else-if="rows.length">
        <div class="ai-draft-adopt__bar">
          <span class="ai-draft-adopt__title">{{ t("module_perf.aiDraft.adoptTitle") }}</span>
          <div class="ai-draft-adopt__bulk">
            <ElButton size="small" :disabled="!canAdoptAll" @click="adoptAll">
              {{ t("module_perf.aiDraft.adoptAll") }}
            </ElButton>
            <ElButton size="small" :disabled="!adoptedCount" @click="undoAll">
              {{ t("module_perf.aiDraft.adoptUndoAll") }}
            </ElButton>
          </div>
        </div>

        <ul class="ai-draft-adopt">
          <li v-for="row in rows" :key="row.key" class="ai-draft-adopt__item">
            <div class="ai-draft-adopt__head">
              <strong>{{ row.label }}</strong>
              <ElTag v-if="row.adopted" size="small" type="success" effect="plain">
                {{ t("module_perf.aiDraft.adopted") }}
              </ElTag>
              <ElTag v-else-if="row.edited" size="small" type="info" effect="plain">
                {{ t("module_perf.aiDraft.adoptKeepEdited") }}
              </ElTag>
              <span class="ai-draft-adopt__action">
                <ElButton
                  v-if="!row.adopted"
                  link
                  type="primary"
                  size="small"
                  @click="adopt(row.key)"
                >
                  {{ t("module_perf.aiDraft.adoptField") }}
                </ElButton>
                <ElButton v-else link type="warning" size="small" @click="undo(row.key)">
                  {{ t("module_perf.aiDraft.adoptUndo") }}
                </ElButton>
              </span>
            </div>
            <div class="ai-draft-adopt__values">
              <span class="ai-draft-adopt__label">
                {{ t("module_perf.aiDraft.adoptOriginal") }}
              </span>
              <span class="ai-draft-adopt__value">
                {{ row.current || t("module_perf.aiDraft.adoptEmpty") }}
              </span>
            </div>
            <div class="ai-draft-adopt__values">
              <span class="ai-draft-adopt__label">
                {{ t("module_perf.aiDraft.adoptSuggested") }}
              </span>
              <span class="ai-draft-adopt__value is-suggested">{{ row.suggested }}</span>
            </div>
          </li>
        </ul>
        <p class="ai-draft-adopt__hint">{{ t("module_perf.aiDraft.adoptHint") }}</p>
      </template>

      <ElAlert
        v-if="result.warnings?.length"
        type="warning"
        :closable="false"
        show-icon
        class="mt-2"
      >
        {{ result.warnings.join("；") }}
      </ElAlert>
    </template>
  </section>
</template>

<script setup lang="ts">
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState } from "@/components/ai-agent/state";
import FaInfoTip from "@/components/display/fa-info-tip/index.vue";
import { computed, ref } from "vue";
import { ElAlert, ElButton, ElInput, ElMessage, ElTag } from "element-plus";
import {
  autoAdoptAiKeys,
  buildAiDraftRows,
  type AiDraftAssistField,
  type AiDraftAssistResult,
} from "./ai-draft-assist";

defineOptions({ name: "PerfAiDraftAssist" });

const props = withDefaults(
  defineProps<{
    scene: "index" | "contract";
    title: string;
    hint?: string;
    placeholder: string;
    generateLabel: string;
    values: object;
    initialValues?: object;
    fields: AiDraftAssistField[];
    generate: (description: string) => Promise<AiDraftAssistResult>;
    preview?: boolean;
  }>(),
  { hint: "", preview: false }
);

const emit = defineEmits<{
  adopt: [key: string, value: unknown];
  undo: [key: string, value: unknown];
  generated: [result: AiDraftAssistResult];
}>();

const { t } = useI18n();

const description = ref("");
const loading = ref(false);
const error = ref("");
const result = ref<AiDraftAssistResult | null>(null);
/** 已采纳字段 → 采纳前的原始值，用于单字段撤销 */
const adopted = ref<Record<string, unknown>>({});

const rows = computed(() =>
  buildAiDraftRows(result.value, props.values, props.initialValues, props.fields, adopted.value)
);
const adoptedCount = computed(() => Object.keys(adopted.value).length);
const canAdoptAll = computed(() => rows.value.some((row) => !row.adopted && !row.edited));

function currentValueOf(key: string): unknown {
  return (props.values as Record<string, unknown>)[key];
}

function adopt(key: string) {
  const row = rows.value.find((item) => item.key === key);
  if (!row) return;
  if (!(key in adopted.value)) {
    adopted.value[key] = currentValueOf(key);
  }
  emit("adopt", key, row.suggestedRaw);
}

function undo(key: string) {
  if (!(key in adopted.value)) return;
  const previous = adopted.value[key];
  delete adopted.value[key];
  emit("undo", key, previous);
}

/** 全部采纳保留人工内容；用户要覆盖某个字段时逐项点击「采纳」即可。 */
function adoptAll() {
  autoAdoptAiKeys(rows.value).forEach((key) => adopt(key));
}

function confirmFill() {
  adoptAll();
  result.value = null;
  adopted.value = {};
}

function undoAll() {
  Object.keys(adopted.value).forEach((key) => undo(key));
}

async function run() {
  const text = description.value.trim();
  if (!text || loading.value) return;
  loading.value = true;
  if (props.preview) result.value = null;
  error.value = "";
  try {
    const data = await props.generate(text);
    result.value = data;
    adopted.value = {};
    emit("generated", data);

    ElMessage.success(t("module_perf.aiDraft.draftGenerated"));
  } catch (exc) {
    const message = (exc as { message?: string })?.message;
    error.value = message || t("module_perf.aiDraft.generateFailed");
  } finally {
    loading.value = false;
  }
}

function reset() {
  description.value = "";
  loading.value = false;
  error.value = "";
  result.value = null;
  adopted.value = {};
}

defineExpose({ reset });
</script>

<style scoped>
.draft-preview {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 6px 12px;
  margin: 10px 0;
  font-size: var(--font-size-data);
  line-height: 1.55;
}

.draft-preview dt,
.draft-preview small {
  color: var(--el-text-color-secondary);
}

.draft-preview dd {
  margin: 0;
  color: var(--el-text-color-primary);
  overflow-wrap: anywhere;
  white-space: pre-wrap;
}

.ai-draft-assist {
  --ai-draft-accent: var(--ai-avatar-index-deep);

  padding: 12px 14px;
  margin-bottom: 18px;
  color: color-mix(in srgb, var(--ai-draft-accent) 75%, var(--el-text-color-primary));
  background: color-mix(in srgb, var(--ai-draft-accent) 6%, var(--el-bg-color));
  border: 1px solid color-mix(in srgb, var(--ai-draft-accent) 32%, var(--el-bg-color));
  border-radius: 8px;
}

.ai-draft-assist.is-contract {
  --ai-draft-accent: var(--ai-avatar-contract-deep);
}

.ai-draft-assist__head {
  display: flex;
  flex-wrap: wrap;
  gap: 4px 12px;
  align-items: baseline;
  justify-content: space-between;
  margin-bottom: 8px;
  font-size: var(--font-size-body);
}

.ai-draft-assist__title {
  display: inline-flex;
  gap: 4px;
  align-items: center;
}

.ai-draft-assist__input {
  display: flex;
  gap: 8px;
  align-items: stretch;
}

.ai-draft-assist__avatar {
  display: block;
  flex: none;
  width: 30px;
  height: 30px;
}

.ai-draft-assist__input :deep(.el-input__wrapper) {
  min-height: 40px;
}

.ai-draft-assist__input :deep(.el-button) {
  flex-shrink: 0;
  height: auto;
}

.ai-draft-assist__result {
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

.ai-draft-adopt__bar {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  justify-content: space-between;
  margin-top: 10px;
}

.ai-draft-adopt__title {
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.ai-draft-adopt__bulk {
  display: flex;
  gap: 8px;
}

.ai-draft-adopt {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: 8px 0 0;
  list-style: none;
}

.ai-draft-adopt__item {
  padding: 8px 10px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.ai-draft-adopt__head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

.ai-draft-adopt__head strong {
  font-size: var(--font-size-data);
  color: var(--el-text-color-primary);
}

.ai-draft-adopt__action {
  margin-left: auto;
}

.ai-draft-adopt__values {
  display: flex;
  gap: 6px;
  margin-top: 3px;
  font-size: var(--font-size-caption);
  line-height: 1.5;
}

.ai-draft-adopt__label {
  flex: none;
  color: var(--el-text-color-placeholder);
}

.ai-draft-adopt__value {
  display: -webkit-box;
  overflow: hidden;
  -webkit-line-clamp: 2;
  color: var(--el-text-color-regular);
  -webkit-box-orient: vertical;
}

.ai-draft-adopt__value.is-suggested {
  color: var(--el-color-primary);
}

.ai-draft-adopt__hint {
  margin: 6px 0 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

@media (width < 480px) {
  .ai-draft-assist__input {
    flex-direction: column;
  }

  .ai-draft-assist__input :deep(.el-button) {
    min-height: 34px;
  }
}
</style>
