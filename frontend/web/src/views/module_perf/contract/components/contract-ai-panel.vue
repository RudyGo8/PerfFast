<!--
  经营合约 AI 编制顾问（P7.1 / P7.2 / P7.3）。

  - 只读：推荐、检查、文档解析都不写正式合约；「加入草稿」由父页面写入本地草稿；
  - 推荐复用智标推荐结果（编号/定义/历史使用/来源），不在这里重算；
  - 文档解析明确展示来源定位、警告与失败原因，识别结果必须人工确认后才加入草稿；
  - 默认收起，按需展开；权限以服务端返回为准，adopt 仅在前端做可用性提示。
-->
<template>
  <FaDrawer
    :model-value="modelValue"
    size="760px"
    append-to-body
    destroy-on-close
    @update:model-value="emit('update:modelValue', $event)"
    @closed="handleClosed"
  >
    <template #header="{ titleId, titleClass }">
      <div class="flex items-center gap-2">
        <span class="h-[30px] w-[30px] shrink-0"
          ><AgentAvatar scene="contract" :state="avatarState"
        /></span>
        <span :id="titleId" :class="titleClass">{{ t("module_perf.contractAi.title") }}</span>
      </div>
    </template>
    <div class="contract-ai">
      <ElTabs v-model="tab">
        <ElTabPane :label="t('module_perf.contractAi.tabRecommend')" name="recommend">
          <FaSearchBar
            bare
            class="mb-3"
            :items="[{ key: 'keyword', label: t('table.searchBar.keyword') }]"
            :show-search="false"
            :show-reset="false"
            :show-expand="false"
          >
            <template #keyword>
              <ElInput
                v-model="keyword"
                clearable
                :placeholder="t('module_perf.contractAi.keywordPlaceholder')"
                @keyup.enter="runRecommend"
              />
            </template>
            <template #actions>
              <ElButton type="primary" :loading="loading === 'recommend'" @click="runRecommend">
                {{ t("module_perf.contractAi.recommend") }}
              </ElButton>
            </template>
          </FaSearchBar>
          <ElAlert
            v-if="recommend?.warnings?.length"
            class="mb-3"
            type="info"
            :closable="false"
            show-icon
            :title="recommend.warnings.join('；')"
          />

          <div v-if="recommend" class="mb-3 flex flex-wrap items-center gap-2 text-xs">
            <ElTag size="small" type="info">
              {{
                t("module_perf.contractAi.draftCount", { count: recommend.stats.target_count ?? 0 })
              }}
            </ElTag>
            <ElTag size="small" type="info">
              {{
                t("module_perf.contractAi.weightTotal", {
                  total: recommend.stats.weight_total ?? "0",
                })
              }}
            </ElTag>
            <ElTag
              v-if="recommend.missing_dimensions.length"
              size="small"
              type="warning"
              effect="plain"
            >
              {{
                t("module_perf.contractAi.missingDimensions", {
                  names: recommend.missing_dimensions.map((item) => item.category).join("、"),
                })
              }}
            </ElTag>
          </div>

          <ElEmpty
            v-if="recommend && !recommend.items.length"
            :image-size="60"
            :description="t('module_perf.contractAi.noRecommend')"
          />
          <FaCard
            compact
            v-for="item in recommend?.items ?? []"
            :key="item.index_id"
            class="mb-(--fa-card-gap)"
          >
            <div class="flex flex-wrap items-center gap-2">
              <b class="text-sm">{{ item.name }}</b>
              <ElTag v-if="item.code" size="small" type="info">{{ item.code }}</ElTag>
              <ElTag size="small">{{ item.index_type }}</ElTag>
              <ElTag size="small" type="success" effect="plain">{{ item.source }}</ElTag>
              <span class="text-xs text-(--el-text-color-secondary)">
                {{ t("module_perf.contractAi.matchScore", { score: Math.round(item.score) }) }}
              </span>
              <span class="ml-auto">
                <ElButton
                  v-if="item.present_in_draft || adopted.has(item.index_id)"
                  size="small"
                  disabled
                >
                  {{ t("module_perf.contractAi.adopted") }}
                </ElButton>
                <FaInfoTip
                  v-else-if="!typeAllowed(item.index_type)"
                  :content="t('module_perf.contractAi.typeNotAllowed', { type: item.index_type })"
                >
                  <span>
                    <ElButton size="small" disabled>
                      {{ t("module_perf.contractAi.adopt") }}
                    </ElButton>
                  </span>
                </FaInfoTip>
                <ElButton
                  v-else
                  size="small"
                  type="primary"
                  plain
                  :disabled="!canApply"
                  @click="adoptItem(item)"
                >
                  {{ t("module_perf.contractAi.adopt") }}
                </ElButton>
              </span>
            </div>
            <div
              v-if="item.definition"
              class="mt-1 text-xs leading-5 text-(--el-text-color-regular)"
            >
              {{ item.definition }}
            </div>
            <div class="mt-1 text-xs text-(--el-text-color-secondary)">
              {{ item.reason }}
            </div>
            <div
              v-if="item.basis.length"
              class="mt-1 flex flex-wrap items-center gap-1 text-xs text-(--el-text-color-secondary)"
            >
              <span>{{ t("module_perf.contractAi.basisLabel") }}</span>
              <ElTag
                v-for="(basis, index) in item.basis"
                :key="`${basis.source}-${index}`"
                size="small"
                type="info"
                effect="plain"
                :title="basis.detail"
              >
                {{ basisLabel(basis.source) }}
              </ElTag>
            </div>
            <div v-if="item.risks.length" class="mt-1 text-xs text-(--el-color-warning)">
              {{ t("module_perf.contractAi.riskLabel", { values: item.risks.join("；") }) }}
            </div>
            <div
              class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-(--el-text-color-secondary)"
            >
              <span>
                {{ t("module_perf.contractAi.historyUsage", { count: item.historical_usage }) }}
              </span>
              <span v-if="item.historical_weights.length">
                {{
                  t("module_perf.contractAi.historyWeight", {
                    values: item.historical_weights.join(" / "),
                  })
                }}
              </span>
              <span v-if="item.historical_targets.length">
                {{
                  t("module_perf.contractAi.historyTarget", {
                    values: item.historical_targets.join(" / "),
                  })
                }}
              </span>
              <span v-if="item.strategy_refs.length">
                {{
                  t("module_perf.contractAi.strategyRefs", {
                    values: item.strategy_refs.join("、"),
                  })
                }}
              </span>
            </div>
          </FaCard>
          <div v-if="recommend && recommend.items.length" class="mt-3 flex justify-end">
            <ElButton type="primary" :disabled="!canApply" @click="adoptAll">
              {{ t("module_perf.contractAi.adoptAll") }}
            </ElButton>
          </div>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.contractAi.tabCheck')" name="check">
          <div class="mb-3 flex items-center justify-between gap-2">
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractAi.checkHint") }}
            </span>
            <ElButton type="primary" :loading="loading === 'analyze'" @click="runAnalyze">
              {{ t("module_perf.contractAi.runCheck") }}
            </ElButton>
          </div>
          <template v-if="analyze">
            <div class="mb-3 flex flex-wrap gap-2">
              <ElTag type="success" size="small">
                {{
                  t("module_perf.contractAi.passCount", { count: analyze.stats.summary?.pass ?? 0 })
                }}
              </ElTag>
              <ElTag type="warning" size="small">
                {{
                  t("module_perf.contractAi.warnCount", { count: analyze.stats.summary?.warn ?? 0 })
                }}
              </ElTag>
              <ElTag type="danger" size="small">
                {{
                  t("module_perf.contractAi.failCount", { count: analyze.stats.summary?.fail ?? 0 })
                }}
              </ElTag>
              <ElTag size="small" type="info">
                {{
                  t("module_perf.contractAi.weightTotal", {
                    total: analyze.stats.weight_total ?? "0",
                  })
                }}
              </ElTag>
            </div>
            <ElAlert
              v-for="warning in analyze.warnings"
              :key="warning"
              class="mb-2"
              type="info"
              :closable="false"
              show-icon
              :title="warning"
            />
            <AiRuleList :items="visibleChecks" compact />
            <div v-if="analyze.history_comparison.length" class="mt-4">
              <b class="text-sm">{{ t("module_perf.contractAi.historyCompare") }}</b>
              <FaTable
                disable-row-drag
                empty-height="auto"
                height="auto"
                :data="analyze.history_comparison"
                size="small"
                border
                class="mt-2"
              >
                <ElTableColumn
                  prop="index_name"
                  :label="t('module_perf.contractAi.indexName')"
                  min-width="140"
                />
                <ElTableColumn
                  prop="current_weight"
                  :label="t('module_perf.contractAi.currentWeight')"
                  width="100"
                  align="right"
                />
                <ElTableColumn
                  prop="last_weight"
                  :label="t('module_perf.contractAi.lastWeight')"
                  width="100"
                  align="right"
                />
                <ElTableColumn
                  prop="current_target"
                  :label="t('module_perf.contractAi.currentTarget')"
                  min-width="120"
                  align="right"
                />
                <ElTableColumn
                  prop="last_target"
                  :label="t('module_perf.contractAi.lastTarget')"
                  min-width="120"
                  align="right"
                />
                <ElTableColumn
                  prop="last_period"
                  :label="t('module_perf.contractAi.lastPeriod')"
                  width="90"
                />
              </FaTable>
            </div>
          </template>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.contractAi.tabDocument')" name="document">
          <ElAlert
            class="mb-3"
            type="warning"
            :closable="false"
            show-icon
            :title="t('module_perf.contractAi.documentHint')"
          />
          <div class="flex flex-wrap items-center gap-2">
            <ElUpload
              :show-file-list="false"
              accept=".pdf,.docx,.xlsx"
              :before-upload="handleUpload"
              :disabled="uploading"
            >
              <ElButton type="primary" :loading="uploading">
                {{ t("module_perf.contractAi.upload") }}
              </ElButton>
            </ElUpload>
            <span class="text-xs text-(--el-text-color-secondary)">
              {{ t("module_perf.contractAi.documentLimit") }}
            </span>
            <ElButton v-if="parsed && isPendingDocument" size="small" @click="cancelDocument">
              {{ t("module_perf.contractAi.cancelTask") }}
            </ElButton>
          </div>

          <ElAlert
            v-if="parsed?.warnings?.length"
            class="mt-3"
            type="warning"
            :closable="false"
            show-icon
            :title="parsed.warnings.join('；')"
          />
          <ElAlert
            v-if="parsed && parsed.status === 'failed'"
            class="mt-3"
            type="error"
            :closable="false"
            show-icon
            :title="parsed.error || t('module_perf.contractAi.parseFailed')"
          />
          <div v-if="parsed && parsed.status === 'completed'" class="mt-3">
            <div class="mb-2 flex flex-wrap items-center gap-2 text-xs">
              <ElTag size="small" type="info">{{ parsed.file_name }}</ElTag>
              <ElTag size="small">{{ parsed.parser || parsed.file_type }}</ElTag>
              <ElTag size="small" type="info">
                {{
                  t("module_perf.contractAi.documentStats", {
                    sections: parsed.sections.length,
                    tables: parsed.tables.length,
                    items: parsed.items.length,
                  })
                }}
              </ElTag>
            </div>
            <FaTable
              disable-row-drag
              empty-height="auto"
              height="auto"
              ref="documentTable"
              :data="parsed.items"
              row-key="location"
              size="small"
              border
              max-height="320"
              @selection-change="onDocumentSelection"
            >
              <ElTableColumn
                type="selection"
                width="42"
                :selectable="(row: ContractAiExtractedItem) => row.kind !== 'unrecognized'"
              />
              <ElTableColumn
                prop="index_name"
                :label="t('module_perf.contractAi.indexName')"
                min-width="150"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="annual_target"
                :label="t('module_perf.contractAi.target')"
                width="100"
                align="right"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="weight"
                :label="t('module_perf.contractAi.weight')"
                width="80"
                align="right"
              />
              <ElTableColumn prop="kind" :label="t('module_perf.contractAi.kind')" width="90" />
              <ElTableColumn
                prop="location"
                :label="t('module_perf.contractAi.location')"
                min-width="120"
                show-overflow-tooltip
              />
              <ElTableColumn
                prop="source_text"
                :label="t('module_perf.contractAi.sourceText')"
                min-width="180"
                show-overflow-tooltip
              />
            </FaTable>
            <div class="mt-3 flex justify-end">
              <ElButton
                type="primary"
                :disabled="!canApply || !selectedItems.length"
                @click="adoptDocument"
              >
                {{ t("module_perf.contractAi.adoptSelected", { count: selectedItems.length }) }}
              </ElButton>
            </div>
          </div>
        </ElTabPane>

        <ElTabPane :label="t('module_perf.contractAi.tabProfile')" name="profile">
          <div class="mb-3 flex flex-wrap items-center gap-2">
            <ElRadioGroup v-model="profileScope" size="small" @change="loadProfiles">
              <ElRadioButton value="">
                {{ t("module_perf.contractAi.scopeAll") }}
              </ElRadioButton>
              <ElRadioButton value="personal">
                {{ t("module_perf.contractAi.scopePersonal") }}
              </ElRadioButton>
              <ElRadioButton value="dept">
                {{ t("module_perf.contractAi.scopeDept") }}
              </ElRadioButton>
            </ElRadioGroup>
            <ElButton size="small" :loading="profileLoading" @click="loadProfiles">
              {{ t("common.refresh") }}
            </ElButton>
            <ElButton
              v-hasPerm="'module_perf:contract:edit'"
              class="ml-auto"
              size="small"
              type="primary"
              @click="openProfileForm()"
            >
              {{ t("module_perf.contractAi.profileCreate") }}
            </ElButton>
          </div>

          <ElEmpty
            v-if="!profileLoading && !profiles.length"
            :image-size="60"
            :description="t('module_perf.contractAi.profileEmpty')"
          />
          <FaCard
            compact
            v-for="profile in profiles"
            :key="profile.profile_id"
            class="mb-(--fa-card-gap)"
          >
            <div class="flex flex-wrap items-center gap-2">
              <b class="text-sm">{{ profile.title }}</b>
              <ElTag size="small" :type="profile.scope_type === 'dept' ? 'primary' : 'info'">
                {{ scopeLabel(profile.scope_type) }}
              </ElTag>
              <ElTag size="small" type="info" effect="plain">
                {{ t("module_perf.contractAi.profileVersion", { version: profile.version }) }}
              </ElTag>
              <ElTag size="small" :type="profileStatusTag(profile.status)">
                {{ profileStatusLabel(profile.status) }}
              </ElTag>
              <span class="ml-auto flex flex-wrap items-center gap-1">
                <ElButton
                  v-hasPerm="'module_perf:contract:edit'"
                  size="small"
                  @click="openProfileForm(profile)"
                >
                  {{ t("module_perf.contractAi.profileEdit") }}
                </ElButton>
                <ElButton
                  v-hasPerm="'module_perf:contract:edit'"
                  size="small"
                  :disabled="profile.status === 'archived'"
                  @click="archiveProfile(profile)"
                >
                  {{ t("module_perf.contractAi.profileArchive") }}
                </ElButton>
                <ElButton
                  v-hasPerm="'module_perf:contract:edit'"
                  size="small"
                  type="danger"
                  plain
                  @click="deleteProfile(profile)"
                >
                  {{ t("module_perf.contractAi.profileDelete") }}
                </ElButton>
              </span>
            </div>
            <div
              v-if="profile.summary"
              class="mt-1 text-xs leading-5 text-(--el-text-color-regular)"
            >
              {{ profile.summary }}
            </div>
            <div
              class="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-(--el-text-color-secondary)"
            >
              <span>
                {{
                  t("module_perf.contractAi.profileUpdated", {
                    by: profile.created_by,
                    time: formatTime(profile.updated_time),
                  })
                }}
              </span>
              <span>
                {{
                  t("module_perf.contractAi.profileAttachments", {
                    count: profile.document_ids.length,
                  })
                }}
              </span>
            </div>
          </FaCard>
        </ElTabPane>
      </ElTabs>

      <FaDialog
        v-model="profileDialog.visible"
        :title="
          profileDialog.profileId
            ? t('module_perf.contractAi.profileEdit')
            : t('module_perf.contractAi.profileCreate')
        "
        width="640px"
        append-to-body
        destroy-on-close
      >
        <ElForm
          :model="profileForm"
          label-width="120px"
          class="max-h-[60vh] overflow-y-auto"
          @submit.prevent
        >
          <ElFormItem :label="t('module_perf.contractAi.profileScope')">
            <ElRadioGroup v-model="profileForm.scope_type" :disabled="!!profileDialog.profileId">
              <ElRadio value="personal">
                {{ t("module_perf.contractAi.scopePersonal") }}
              </ElRadio>
              <ElRadio value="dept">{{ t("module_perf.contractAi.scopeDept") }}</ElRadio>
            </ElRadioGroup>
          </ElFormItem>
          <ElFormItem
            v-if="profileForm.scope_type === 'dept'"
            :label="t('module_perf.contractAi.profileDept')"
          >
            <ElInputNumber
              v-model="profileForm.dept_id"
              :min="1"
              :controls="false"
              class="w-full"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.contractAi.profileTitle')">
            <ElInput v-model="profileForm.title" maxlength="200" clearable />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.contractAi.profileSummary')">
            <ElInput v-model="profileForm.summary" type="textarea" :rows="2" maxlength="2000" />
          </ElFormItem>
          <ElFormItem
            v-for="field in PROFILE_CONTENT_FIELDS"
            :key="field.key"
            :label="t(`module_perf.contractAi.${field.label}`)"
          >
            <ElInput v-model="profileForm.content[field.key]" type="textarea" :rows="3" />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.contractAi.profileEffectiveDate')">
            <ElDatePicker
              v-model="profileForm.effective_date"
              type="date"
              value-format="YYYY-MM-DD"
            />
          </ElFormItem>
          <ElFormItem :label="t('module_perf.contractAi.profileExpiresAt')">
            <ElDatePicker
              v-model="profileForm.expires_at"
              type="datetime"
              value-format="YYYY-MM-DD HH:mm:ss"
            />
          </ElFormItem>
        </ElForm>
        <template #footer>
          <ElButton @click="profileDialog.visible = false">{{ t("common.cancel") }}</ElButton>
          <ElButton type="primary" :loading="profileSaving" @click="saveProfile">
            {{ t("common.confirm") }}
          </ElButton>
        </template>
      </FaDialog>
    </div>
  </FaDrawer>
</template>

<script setup lang="ts">
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import AgentAvatar from "@/components/ai-agent/AgentAvatar.vue";
import { requestState, taskState } from "@/components/ai-agent/state";
import { checkAsRule } from "../../components/insight-ai";
import { computed, onBeforeUnmount, reactive, ref, watch } from "vue";
import { ElMessage, ElMessageBox } from "element-plus";
import type { UploadRawFile } from "element-plus";
import { formatToDateTime } from "@utils";
import PerfContractAiAPI, {
  type ContractAiAnalyze,
  type ContractAiBasisSource,
  type ContractAiDocument,
  type ContractAiExtractedItem,
  type ContractAiRecommend,
  type ContractAiRecommendItem,
} from "@/api/module_perf/contract-ai";
import PerfProfileAPI, {
  type PerfProfile,
  type PerfProfileContent,
  type PerfProfileScope,
  type PerfProfileStatus,
} from "@/api/module_perf/profile";
import type { PerfContractTargetItem } from "@/api/module_perf/contract";

defineOptions({ name: "PerfContractAiPanel" });

const props = defineProps<{
  modelValue: boolean;
  deptId?: number;
  periodId?: number;
  contractId?: number | null;
  targets: PerfContractTargetItem[];
  /** 当前身份可写的指标类型；null/undefined 表示不限 */
  allowedTypes?: string[] | null;
  canApply: boolean;
}>();

const emit = defineEmits<{
  "update:modelValue": [boolean];
  adopt: [Partial<PerfContractTargetItem>[]];
}>();

const { t } = useI18n();

/** 档案 6 个结构化字段与 i18n 词条后缀（module_perf.contractAi.fieldXxx） */
const PROFILE_CONTENT_FIELDS = [
  { key: "duty", label: "fieldDuty" },
  { key: "goals", label: "fieldGoals" },
  { key: "focus", label: "fieldFocus" },
  { key: "experience", label: "fieldExperience" },
  { key: "processes", label: "fieldProcesses" },
  { key: "strategy", label: "fieldStrategy" },
] satisfies { key: keyof PerfProfileContent; label: string }[];

interface ProfileForm {
  scope_type: PerfProfileScope;
  dept_id: number | undefined;
  title: string;
  summary: string;
  content: PerfProfileContent;
  effective_date: string | null;
  expires_at: string | null;
}

function emptyProfileForm(): ProfileForm {
  return {
    scope_type: "personal",
    dept_id: undefined,
    title: "",
    summary: "",
    content: { duty: "", goals: "", focus: "", experience: "", processes: "", strategy: "" },
    effective_date: null,
    expires_at: null,
  };
}

const tab = ref<"recommend" | "check" | "document" | "profile">("recommend");
const keyword = ref("");
const requestFailed = ref(false);
const loading = ref<"" | "recommend" | "analyze">("");
const recommend = ref<ContractAiRecommend | null>(null);
const analyze = ref<ContractAiAnalyze | null>(null);
const adopted = ref(new Set<number>());
const showPass = ref(false);

const uploading = ref(false);
const parsed = ref<ContractAiDocument | null>(null);
const selectedItems = ref<ContractAiExtractedItem[]>([]);
const documentTable = ref();
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pollStarted = 0;

// 个人与部门档案：切到「档案」页签才加载，不影响首屏推荐
const profiles = ref<PerfProfile[]>([]);
const profileScope = ref<"" | PerfProfileScope>("");
const profileLoading = ref(false);
const profileSaving = ref(false);
const profileDialog = reactive({ visible: false, profileId: "" });
const profileForm = reactive<ProfileForm>(emptyProfileForm());

const isPendingDocument = computed(
  () => parsed.value?.status === "queued" || parsed.value?.status === "running"
);

const visibleChecks = computed(() =>
  (analyze.value?.checks ?? [])
    .filter((check) => showPass.value || check.status !== "pass")
    .map(checkAsRule)
);

const draftTargets = computed(() =>
  props.targets.map((row, index) => ({
    seq: index + 1,
    source: row.source ?? "manual",
    strategy_name: row.strategy_name ?? "",
    index_name: row.index_name ?? "",
    index_type: row.index_type ?? "",
    measure_dimension: row.measure_dimension ?? "",
    annual_target: row.annual_target ?? "",
    weight: row.weight == null ? "" : String(row.weight),
    cap_score: row.cap_score == null ? "" : String(row.cap_score),
    strategy_level2_id: row.strategy_level2_id ?? "",
    index_library_id: row.index_library_id ?? "",
    index_library_uuid: row.index_library_uuid ?? "",
    index_snapshot: row.index_snapshot ?? {},
  }))
);

const TYPE_OPTIONS = ["财务指标", "业务指标", "团队管理指标"];

const documentFailed = ref(false);
const avatarState = computed(() => {
  if (uploading.value || loading.value) return "thinking";
  if (tab.value === "document")
    return documentFailed.value ? "failed" : taskState(parsed.value?.status);
  return requestState(false, requestFailed.value, !!(recommend.value || analyze.value));
});

defineExpose({ avatarState });

function query() {
  return {
    contract_id: props.contractId ?? undefined,
    dept_id: props.deptId,
    period_id: props.periodId,
    keyword: keyword.value.trim(),
    targets: draftTargets.value,
  };
}

async function runRecommend() {
  if (!props.deptId || !props.periodId) return;
  requestFailed.value = false;
  loading.value = "recommend";
  try {
    const res = await PerfContractAiAPI.recommend({ ...query(), limit: 6 });
    recommend.value = res.data.data;
    adopted.value = new Set();
  } catch {
    requestFailed.value = true;
  } finally {
    loading.value = "";
  }
}

async function runAnalyze() {
  if (!props.deptId || !props.periodId) return;
  requestFailed.value = false;
  loading.value = "analyze";
  try {
    const res = await PerfContractAiAPI.analyze(query());
    analyze.value = res.data.data;
  } catch {
    requestFailed.value = true;
  } finally {
    loading.value = "";
  }
}

function typeAllowed(indexType?: string | null) {
  if (!indexType || !props.allowedTypes) return true;
  return props.allowedTypes.includes(indexType);
}

function toLibraryRow(item: ContractAiRecommendItem): Partial<PerfContractTargetItem> {
  return {
    source: "library",
    index_name: item.name,
    index_type: item.index_type,
    measure_dimension: item.definition ?? "",
    annual_target: "",
    weight: "",
    cap_score: "100",
    index_library_id: String(item.index_id),
  };
}

function adoptItem(item: ContractAiRecommendItem) {
  if (!props.canApply || item.present_in_draft || adopted.value.has(item.index_id)) return;
  emit("adopt", [toLibraryRow(item)]);
  adopted.value.add(item.index_id);
}

function adoptAll() {
  const rows = (recommend.value?.items ?? [])
    .filter(
      (item) =>
        !item.present_in_draft && !adopted.value.has(item.index_id) && typeAllowed(item.index_type)
    )
    .map(toLibraryRow);
  if (!rows.length) {
    ElMessage.info(t("module_perf.contractAi.nothingToAdopt"));
    return;
  }
  emit("adopt", rows);
  (recommend.value?.items ?? []).forEach((item) => adopted.value.add(item.index_id));
}

function basisLabel(source: ContractAiBasisSource) {
  const key = `module_perf.contractAi.basisSource.${source}`;
  return t(key);
}

function scopeLabel(scope: PerfProfileScope) {
  return scope === "dept"
    ? t("module_perf.contractAi.scopeDept")
    : t("module_perf.contractAi.scopePersonal");
}

function profileStatusLabel(status: PerfProfileStatus) {
  const key = `module_perf.contractAi.profileStatus.${status}`;
  return t(key);
}

function profileStatusTag(status: PerfProfileStatus): "success" | "warning" | "info" {
  return status === "active" ? "success" : status === "expired" ? "warning" : "info";
}

function formatTime(value?: string | null) {
  return value ? formatToDateTime(value) : "—";
}

async function handleUpload(file: UploadRawFile) {
  if (uploading.value) return false;
  documentFailed.value = false;
  uploading.value = true;
  try {
    const res = await PerfContractAiAPI.uploadDocument(file);
    parsed.value = res.data.data;
    selectedItems.value = [];
    if (isPendingDocument.value) schedulePoll();
  } catch {
    documentFailed.value = true;
  } finally {
    uploading.value = false;
  }
  return false;
}

function schedulePoll() {
  clearPoll();
  pollStarted = Date.now();
  pollTimer = setTimeout(pollDocument, 1500);
}

function clearPoll() {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

async function pollDocument() {
  const taskId = parsed.value?.task_id;
  if (!taskId) return;
  if (Date.now() - pollStarted > 60_000) {
    documentFailed.value = true;
    clearPoll();
    ElMessage.warning(t("module_perf.contractAi.taskTimeout"));
    return;
  }
  try {
    const res = await PerfContractAiAPI.documentTask(taskId);
    parsed.value = res.data.data;
    if (isPendingDocument.value) schedulePoll();
  } catch {
    documentFailed.value = true;
  }
}

async function cancelDocument() {
  const taskId = parsed.value?.task_id;
  if (!taskId) return;
  await PerfContractAiAPI.cancelDocumentTask(taskId);
  clearPoll();
  const res = await PerfContractAiAPI.documentTask(taskId);
  documentFailed.value = false;
  parsed.value = res.data.data;
}

function onDocumentSelection(rows: ContractAiExtractedItem[]) {
  selectedItems.value = rows;
}

function adoptDocument() {
  const rows = selectedItems.value
    .filter((item) => item.index_name && item.kind !== "unrecognized")
    .map((item) => ({
      source: "manual" as const,
      index_name: item.index_name,
      index_type: TYPE_OPTIONS.includes(item.index_type) ? item.index_type : "",
      measure_dimension:
        [item.definition, item.formula].filter(Boolean).join("\n") || item.measure_dimension,
      annual_target: item.annual_target,
      weight: item.weight,
      cap_score: "100",
    }));
  if (!rows.length) return;
  emit("adopt", rows);
  selectedItems.value = [];
  documentTable.value?.elTableRef?.clearSelection();
}

async function loadProfiles() {
  profileLoading.value = true;
  try {
    const res = await PerfProfileAPI.list({
      page_no: 1,
      page_size: 100,
      scope_type: profileScope.value || undefined,
    });
    profiles.value = res.data.data.items;
  } catch {
    // 请求拦截器统一提示服务端原因
  } finally {
    profileLoading.value = false;
  }
}

function openProfileForm(profile?: PerfProfile) {
  Object.assign(
    profileForm,
    profile
      ? {
          scope_type: profile.scope_type,
          dept_id: profile.dept_id ?? undefined,
          title: profile.title,
          summary: profile.summary,
          content: { ...profile.content },
          effective_date: profile.effective_date,
          // 后端返回 ISO 时间，转换成日期选择器的 value-format
          expires_at: profile.expires_at ? formatToDateTime(profile.expires_at) : null,
        }
      : emptyProfileForm()
  );
  profileDialog.profileId = profile?.profile_id ?? "";
  profileDialog.visible = true;
}

async function saveProfile() {
  profileSaving.value = true;
  try {
    const body = {
      title: profileForm.title,
      summary: profileForm.summary,
      content: { ...profileForm.content },
      effective_date: profileForm.effective_date ?? undefined,
      expires_at: profileForm.expires_at ?? undefined,
    };
    if (profileDialog.profileId) {
      await PerfProfileAPI.update(profileDialog.profileId, body);
    } else {
      await PerfProfileAPI.create({
        ...body,
        scope_type: profileForm.scope_type,
        dept_id: profileForm.scope_type === "dept" ? profileForm.dept_id : undefined,
      });
    }
    ElMessage.success(t("module_perf.contractAi.saved"));
    profileDialog.visible = false;
    await loadProfiles();
  } catch {
    // 请求拦截器统一提示服务端原因
  } finally {
    profileSaving.value = false;
  }
}

/** 档案破坏性操作的二次确认；用户取消返回 false */
async function confirmProfile(message: string, title: string) {
  try {
    await ElMessageBox.confirm(message, title, {
      type: "warning",
      confirmButtonText: t("common.confirm"),
      cancelButtonText: t("common.cancel"),
    });
    return true;
  } catch {
    return false;
  }
}

async function archiveProfile(profile: PerfProfile) {
  const confirmed = await confirmProfile(
    t("module_perf.contractAi.confirmArchive", { title: profile.title }),
    t("module_perf.contractAi.profileArchive")
  );
  if (!confirmed) return;
  try {
    await PerfProfileAPI.archive(profile.profile_id);
    ElMessage.success(t("module_perf.contractAi.archived"));
    await loadProfiles();
  } catch {
    // 请求拦截器统一提示服务端原因
  }
}

async function deleteProfile(profile: PerfProfile) {
  const confirmed = await confirmProfile(
    t("module_perf.contractAi.confirmDelete", { title: profile.title }),
    t("module_perf.contractAi.profileDelete")
  );
  if (!confirmed) return;
  try {
    await PerfProfileAPI.deleteProfile(profile.profile_id);
    ElMessage.success(t("module_perf.contractAi.deleted"));
    await loadProfiles();
  } catch {
    // 请求拦截器统一提示服务端原因
  }
}

function handleClosed() {
  clearPoll();
}

watch(
  () => props.modelValue,
  (visible) => {
    if (visible && !recommend.value && props.deptId && props.periodId) void runRecommend();
    if (!visible) clearPoll();
  }
);

watch(tab, (name) => {
  if (name === "profile") void loadProfiles();
});

onBeforeUnmount(clearPoll);
</script>

<style scoped>
.contract-ai :deep(.el-tabs__content) {
  overflow: visible;
}

.ai-check {
  padding: 6px 10px;
  margin-bottom: 8px;
  border-left: 3px solid var(--el-border-color);
}
</style>
