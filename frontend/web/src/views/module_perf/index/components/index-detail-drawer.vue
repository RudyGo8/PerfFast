<!-- 指标详情抽屉：指标管理 / 指标库 / 待确认指标库共用（含只读版本历史与按需 AI 治理） -->
<template>
  <FaDrawer
    v-model="visible"
    :title="title || t('module_perf.index.common.detail')"
    size="720px"
    form-mode="detail"
    @confirm="visible = false"
  >
    <template v-if="item">
      <div class="mb-3 flex flex-wrap items-center gap-2">
        <b class="text-base">{{ item.name || "—" }}</b>
        <ElTag v-if="item.code" size="small" effect="plain">{{ item.code }}</ElTag>
        <ElTag size="small" type="info" effect="plain">{{ item.index_type || "—" }}</ElTag>
        <ElTag :type="item.status === 0 ? 'success' : 'danger'" size="small">
          {{
            item.status === 0
              ? t("module_perf.index.common.enabled")
              : t("module_perf.index.common.disabled")
          }}
        </ElTag>
        <ElTag v-if="item.attribute" size="small" type="warning" effect="plain">
          {{ item.attribute }}
        </ElTag>
        <!-- AI 治理：健康度按需计算；变更影响仍复用全局智标助手，不另建聊天界面 -->
        <span v-if="item.id != null" class="ml-auto flex gap-2">
          <ElButton
            size="small"
            plain
            :icon="FirstAidKit"
            :loading="health.loading"
            @click="loadHealth"
          >
            {{ t("module_perf.index.ai.health") }}
          </ElButton>
          <ElButton size="small" plain :icon="Connection" @click="ask()">
            {{ t("module_perf.index.ai.impact") }}
          </ElButton>
        </span>
      </div>

      <ElDescriptions :column="1" border size="small">
        <ElDescriptionsItem :label="t('module_perf.index.common.name')">
          {{ item.name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.code">
          {{ item.code || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.indexType')">
          {{ item.index_type || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.attribute">
          {{ item.attribute || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.category')">
          {{ item.category || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.depts')">
          <div class="flex flex-wrap items-center gap-1">
            <span class="whitespace-pre-wrap">{{ item.depts || "—" }}</span>
            <ElTag v-if="item.depts_truncated" size="small" type="warning" effect="plain">
              {{ t("module_perf.index.common.deptsTruncated") }}
            </ElTag>
          </div>
          <div v-if="item.dept_names?.length" class="mt-1 text-xs text-(--el-text-color-secondary)">
            {{ t("module_perf.index.common.deptsResolved") }}：{{ item.dept_names.join("、") }}
          </div>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.sourceDept">
          {{ item.source_dept_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.responsibleDept">
          {{ item.owner_dept_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.definition')">
          <span class="whitespace-pre-wrap">{{ item.definition || "—" }}</span>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.targetRef')">
          <span class="whitespace-pre-wrap">{{ item.target_ref || "—" }}</span>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.history')">
          <span class="whitespace-pre-wrap">{{ item.history || "—" }}</span>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.status')">
          <ElTag :type="item.status === 0 ? 'success' : 'danger'" size="small">
            {{
              item.status === 0
                ? t("module_perf.index.common.enabled")
                : t("module_perf.index.common.disabled")
            }}
          </ElTag>
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.version"> v{{ item.version ?? 1 }} </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.usageCount">
          {{ item.usage_count ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.effectiveAt">
          {{ item.effective_at || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="labels.expiredAt">
          {{ item.expired_at || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.creator')">
          {{ item.creator_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.index.common.updatedTime')">
          {{ item.updated_time || "—" }}
        </ElDescriptionsItem>
      </ElDescriptions>

      <!-- 健康度：按需计算，规则结果可解释；不阻塞详情与列表 -->
      <section class="index-governance">
        <div v-if="health.loading" class="index-governance__hint">
          {{ t("module_perf.index.ai.healthLoading") }}
        </div>
        <ElAlert v-else-if="health.error" type="warning" :closable="false" show-icon>
          {{ health.error }}
        </ElAlert>
        <template v-else-if="health.data">
          <div class="index-health__head">
            <span class="index-health__score">{{ health.data.score ?? "—" }}</span>
            <span class="index-health__unit">{{ t("module_perf.index.ai.healthScore") }}</span>
            <ElTag size="small" :type="gradeTagType(health.data.grade)">
              {{ gradeLabel(health.data.grade) }}
            </ElTag>
            <span class="index-health__version">
              {{ t("module_perf.index.ai.healthRuleVersion") }}：{{ health.data.rule_version }}
            </span>
          </div>

          <div class="index-health__dimensions">
            <div
              v-for="dimension in health.data.dimensions"
              :key="dimension.code"
              class="index-health__dimension"
              :class="`is-${dimension.status}`"
            >
              <span class="index-health__dimension-label">{{ dimension.label }}</span>
              <span class="index-health__dimension-score">
                {{ dimension.score ?? t("module_perf.index.ai.healthUnassessed") }}
              </span>
            </div>
          </div>

          <ElAlert
            v-if="health.data.unassessed.length"
            type="info"
            :closable="false"
            show-icon
            class="mt-2"
          >
            {{ t("module_perf.index.ai.healthUnassessedHint") }}：{{
              health.data.unassessed.join("、")
            }}
          </ElAlert>

          <div class="index-health__relations">
            <span
              >{{ t("module_perf.index.ai.usageContracts") }}
              {{ health.data.relations.usage_count }}</span
            >
            <span>
              {{ t("module_perf.index.ai.usagePotential") }}
              {{ health.data.relations.contract_refs }}
            </span>
            <span
              >{{ t("module_perf.index.ai.usageStrategy") }}
              {{ health.data.relations.strategy_refs }}</span
            >
            <span
              >{{ t("module_perf.index.ai.usageDemand") }}
              {{ health.data.relations.demand_refs }}</span
            >
            <span
              >{{ t("module_perf.index.ai.usageVersions") }}
              {{ health.data.relations.version_count }}</span
            >
            <span
              >{{ t("module_perf.index.ai.usageInFlight") }}
              {{ health.data.relations.in_flight }}</span
            >
          </div>

          <div class="index-health__block">
            <div class="index-health__block-title">
              {{ t("module_perf.index.ai.healthIssues") }}
            </div>
            <ul v-if="healthIssues.length" class="index-health__list">
              <li v-for="issue in healthIssues" :key="issue.key">
                <ElTag size="small" :type="issue.type">{{ issue.label }}</ElTag>
                <span class="index-health__issue-text">{{ issue.detail }}</span>
                <span v-if="issue.basis" class="index-health__basis">{{ issue.basis }}</span>
              </li>
            </ul>
            <p v-else class="index-health__empty">{{ t("module_perf.index.ai.healthNoIssues") }}</p>
          </div>

          <div class="index-health__block">
            <div class="index-health__block-title">
              {{ t("module_perf.index.ai.healthSuggestions") }}
            </div>
            <ul v-if="health.data.suggestions.length" class="index-health__list">
              <li v-for="(suggestion, index) in health.data.suggestions" :key="index">
                <ElTag size="small" :type="suggestion.safe ? 'success' : 'warning'" effect="plain">
                  {{ suggestion.label }}
                </ElTag>
                <span class="index-health__issue-text">{{ suggestion.reason }}</span>
                <span v-if="!suggestion.safe" class="index-health__basis">
                  {{ t("module_perf.index.ai.healthBlocked") }}：{{
                    suggestion.blocked_by.join("；")
                  }}
                </span>
              </li>
            </ul>
            <p v-else class="index-health__empty">—</p>
          </div>
        </template>
      </section>

      <!-- 相似指标：按需加载，避免详情默认逐条请求 -->
      <section class="index-governance index-similar">
        <div class="index-health__block-title">{{ t("module_perf.index.ai.similar") }}</div>
        <div v-if="similar.loading" class="index-governance__hint">
          {{ t("module_perf.index.ai.similarLoading") }}
        </div>
        <ElAlert v-else-if="similar.error" type="warning" :closable="false" show-icon>
          {{ similar.error }}
        </ElAlert>
        <template v-else-if="similar.data">
          <ul v-if="similarItems.length" class="index-health__list">
            <li v-for="candidate in similarItems" :key="candidate.id">
              <strong class="index-similar__name">{{ candidate.name }}</strong>
              <span v-if="candidate.code" class="index-similar__code">{{ candidate.code }}</span>
              <ElTag
                size="small"
                :type="
                  candidate.match_type === 'exact' || candidate.level === 'high'
                    ? 'warning'
                    : 'info'
                "
              >
                {{ similarityLabel(candidate) }}
              </ElTag>
              <span class="index-health__issue-text">{{ candidate.difference }}</span>
              <ElButton link type="primary" size="small" @click="emit('viewIndex', candidate.id)">
                {{ t("module_perf.index.ai.similarView") }}
              </ElButton>
            </li>
          </ul>
          <p v-else class="index-health__empty">{{ t("module_perf.index.ai.similarEmpty") }}</p>
          <ElAlert
            v-if="similar.data.warnings.length"
            type="info"
            :closable="false"
            show-icon
            class="mt-2"
          >
            {{ similar.data.warnings.join("；") }}
          </ElAlert>
        </template>
        <ElButton v-else link type="primary" size="small" @click="loadSimilar">
          {{ t("module_perf.index.ai.similarLoad") }}
        </ElButton>
      </section>

      <!-- 近两期经营合约引用：打开详情即加载，便于核对指标的实际使用情况 -->
      <section class="index-governance">
        <div class="index-health__block-title">{{ labels.contractRefs }}</div>
        <div v-if="contractRefs.loading" class="index-governance__hint">
          {{ labels.contractRefsLoading }}
        </div>
        <ElAlert v-else-if="contractRefs.error" type="warning" :closable="false" show-icon>
          {{ contractRefs.error }}
        </ElAlert>
        <FaTable
          disable-row-drag
          empty-height="auto"
          height="auto"
          v-else-if="contractRefs.data.length"
          :data="contractRefs.data"
          size="small"
          border
        >
          <ElTableColumn :label="labels.contractPeriod" width="130">
            <template #default="{ row }">
              {{ [row.period_code, row.period_name].filter(Boolean).join(" · ") || "—" }}
            </template>
          </ElTableColumn>
          <ElTableColumn
            prop="dept_name"
            :label="labels.contractDept"
            min-width="120"
            show-overflow-tooltip
          />
          <ElTableColumn :label="labels.contractSignStatus" width="110">
            <template #default="{ row }">
              <ElTag
                v-if="signMeta(row.sign_status)"
                size="small"
                :type="signMeta(row.sign_status)!.type"
              >
                {{ t(signMeta(row.sign_status)!.labelKey) }}
              </ElTag>
              <span v-else>{{ row.sign_status || "—" }}</span>
            </template>
          </ElTableColumn>
          <ElTableColumn
            prop="updated_time"
            :label="t('module_perf.index.common.updatedTime')"
            width="150"
          />
        </FaTable>
        <p v-else class="index-health__empty">{{ labels.contractRefsEmpty }}</p>
      </section>

      <div class="mt-4 border-t border-(--el-border-color-lighter) pt-3">
        <PerfIndexVersionHistory
          v-if="item.id != null"
          :index-id="Number(item.id)"
          :current-version="item.version"
        />
      </div>
    </template>
    <ElEmpty v-else :image-size="70" :description="t('module_perf.index.common.notSet')" />
  </FaDrawer>
</template>

<script setup lang="ts">
defineOptions({ name: "PerfIndexDetailDrawer" });

import { Connection, FirstAidKit } from "@element-plus/icons-vue";
import PerfIndexAPI, {
  type PerfIndexContractRef,
  type PerfIndexItem,
} from "@/api/module_perf/index";
import IndexAIAPI, {
  type IndexAiDuplicateResult,
  type IndexAiSimilarItem,
  type IndexHealthResult,
} from "@/api/module_perf/index-ai";
import { CONTRACT_SIGN_META } from "@/views/module_perf/contract/components/contract-meta";
import type { ContractSignStatus } from "@/api/module_perf/contract";
import FaDrawer from "@/components/modal/fa-drawer/index.vue";
import {
  ElAlert,
  ElButton,
  ElDescriptions,
  ElDescriptionsItem,
  ElEmpty,
  ElTableColumn,
  ElTag,
} from "element-plus";
import { requestAgentOpen } from "@/components/ai-agent/open";
import { useIndexFieldLabels } from "./index-labels";
import PerfIndexVersionHistory from "./index-version-history.vue";

const props = defineProps<{
  item?: PerfIndexItem | null;
  title?: string;
}>();

const emit = defineEmits<{ viewIndex: [id: number] }>();
const visible = defineModel<boolean>({ default: false });
const { t } = useI18n();
const labels = useIndexFieldLabels();

/** 健康度与相似指标都是按需请求：打开详情不触发任何 AI 计算。 */
const health = reactive<{ loading: boolean; error: string; data: IndexHealthResult | null }>({
  loading: false,
  error: "",
  data: null,
});
const similar = reactive<{ loading: boolean; error: string; data: IndexAiDuplicateResult | null }>({
  loading: false,
  error: "",
  data: null,
});

/** 近两期经营合约引用：随详情打开加载，不依赖用户额外操作 */
const contractRefs = reactive<{
  loading: boolean;
  error: string;
  data: PerfIndexContractRef[];
}>({ loading: false, error: "", data: [] });

function signMeta(status: string) {
  return CONTRACT_SIGN_META[status as ContractSignStatus];
}

async function loadContractRefs(id: number) {
  contractRefs.loading = true;
  contractRefs.error = "";
  contractRefs.data = [];
  try {
    const response = await PerfIndexAPI.getIndexContractRefs(id);
    contractRefs.data = response.data?.data ?? [];
  } catch {
    contractRefs.error = labels.value.contractRefsFailed;
  } finally {
    contractRefs.loading = false;
  }
}

watch(
  () => [visible.value, props.item?.id] as const,
  ([open, id]) => {
    if (!open || id == null) return;
    void loadContractRefs(Number(id));
  }
);

const healthIssues = computed(() => {
  const data = health.data;
  if (!data) return [];
  const tag: Record<string, "danger" | "warning" | "info"> = {
    fail: "danger",
    warn: "warning",
    unassessed: "info",
  };
  return data.dimensions
    .flatMap((dimension) =>
      dimension.rules
        .filter((rule) => rule.status !== "pass")
        .map((rule) => ({
          key: `${dimension.code}:${rule.code}`,
          label: `${dimension.label}·${rule.label}`,
          type: tag[rule.status] ?? "info",
          detail: rule.detail,
          basis: rule.basis,
        }))
    )
    .slice(0, 12);
});

/** 相似指标 = 同名精确重复 + 语义/关键词相似；都排除自身（后端已过滤）。 */
const similarItems = computed<IndexAiSimilarItem[]>(() => {
  const data = similar.data;
  if (!data) return [];
  const exact = data.exact.map((item) => ({
    ...item,
    similarity: 1,
    match_type: "exact" as const,
    level: "high" as const,
    difference: t("module_perf.index.ai.similarExactDifference"),
    suggestion: "",
  }));
  return [...exact, ...data.similar];
});

const GRADE_LABEL: Record<string, string> = {
  good: "gradeGood",
  fair: "gradeFair",
  poor: "gradePoor",
  risk: "gradeRisk",
  unassessed: "gradeUnassessed",
};

function gradeLabel(grade: string): string {
  return t(`module_perf.index.ai.${GRADE_LABEL[grade] ?? "gradeUnassessed"}`);
}

function gradeTagType(grade: string): "success" | "warning" | "danger" | "info" {
  if (grade === "good") return "success";
  if (grade === "fair") return "warning";
  if (grade === "poor" || grade === "risk") return "danger";
  return "info";
}

function similarityLabel(candidate: IndexAiSimilarItem): string {
  if (candidate.match_type === "exact") return "100%";
  if (candidate.similarity == null) return "—";
  return `${Math.round(candidate.similarity * 100)}%`;
}

async function loadHealth() {
  const id = props.item?.id;
  if (id == null || health.loading) return;
  health.loading = true;
  health.error = "";
  try {
    const response = await IndexAIAPI.checkHealth([Number(id)]);
    health.data = response.data?.data?.[0] ?? null;
    if (!health.data) health.error = t("module_perf.index.ai.healthFailed");
  } catch {
    health.error = t("module_perf.index.ai.healthFailed");
  } finally {
    health.loading = false;
  }
}

async function loadSimilar() {
  const id = props.item?.id;
  if (id == null || similar.loading) return;
  similar.loading = true;
  similar.error = "";
  try {
    const response = await IndexAIAPI.checkSimilar(Number(id));
    similar.data = response.data?.data ?? null;
    if (!similar.data) similar.error = t("module_perf.index.ai.similarFailed");
  } catch {
    similar.error = t("module_perf.index.ai.similarFailed");
  } finally {
    similar.loading = false;
  }
}

// 切换指标时清空按需结果，避免把上一个指标的诊断显示在新指标上。
watch(
  () => props.item?.id,
  () => {
    health.data = null;
    health.error = "";
    similar.data = null;
    similar.error = "";
  }
);

/** 打开智标：把指标主键作为业务实体随问题发送，数值与结论仍由后端按真实数据生成。 */
function ask() {
  const item = props.item;
  if (!item?.id) return;
  const label = `${item.name}（${item.code || `ID ${item.id}`}）`;
  requestAgentOpen({
    prompt: t("module_perf.index.ai.impactPrompt", { label }),
    context: {
      page: "ModulePerfIndexLibrary",
      entity: "index",
      filters: { index_id: String(item.id) },
    },
  });
}
</script>

<style scoped>
.index-governance {
  padding-top: 12px;
  margin-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.index-governance__hint {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.index-health__head {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: baseline;
}

.index-health__score {
  font-size: var(--font-size-h1);
  font-weight: var(--font-weight-semibold);
  line-height: 32px;
  color: var(--el-color-primary);
}

.index-health__unit {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.index-health__version {
  margin-left: auto;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.index-health__dimensions {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 6px;
  margin-top: 10px;
}

.index-health__dimension {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 6px 8px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 6px;
}

.index-health__dimension.is-warn {
  border-color: color-mix(in srgb, var(--el-color-warning) 40%, var(--el-border-color-lighter));
}

.index-health__dimension.is-fail {
  border-color: color-mix(in srgb, var(--el-color-danger) 40%, var(--el-border-color-lighter));
}

.index-health__dimension-label {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.index-health__dimension-score {
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.index-health__relations {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding: 8px 0;
  margin-top: 8px;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-regular);
  border-top: 1px dashed var(--el-border-color-lighter);
}

.index-health__block {
  margin-top: 8px;
}

.index-health__block-title {
  margin-bottom: 4px;
  font-size: var(--font-size-data);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.index-health__list {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.index-health__list li {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  font-size: var(--font-size-caption);
  line-height: 1.5;
}

.index-health__issue-text {
  color: var(--el-text-color-regular);
}

.index-health__basis {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

.index-health__empty {
  margin: 0;
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.index-similar__name {
  font-size: var(--font-size-data);
}

.index-similar__code {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-placeholder);
}

@media (width < 600px) {
  .index-health__dimensions {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
