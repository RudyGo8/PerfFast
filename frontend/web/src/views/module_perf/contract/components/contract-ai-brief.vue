<!--
  EMT / 运营差异化审核简报（P7.4 / P11.3）。

  - 进入审核页自动加载确定性结果（默认零模型调用，不阻塞首屏）；
  - 审核视角由服务端按当前身份与审批节点决定，前端只展示，不能指定身份；
  - 运营视角额外展示历史 EMT 意见归纳与同类组织对标（只作提示，不阻断审批）；
  - 「AI 风险分析」默认关闭，开启时明确提示会把合约字段发送给模型；
  - 版本绑定缓存：内容/审核记录/权限/规则版本变化后旧结果失效；手动刷新可重算；
  - 意见草稿由服务端按视角生成，必须由审批人编辑并走原有审批动作提交。
-->
<template>
  <div v-if="compact" class="ai-brief-compact">
    <div class="assist-box-head">
      <span>{{ t("module_perf.contractApproval.aiTitle") }}</span>
      <div class="ai-brief-compact__actions">
        <label class="ai-risk-toggle">
          <input v-model="semantic" type="checkbox" />
          {{ t("module_perf.contractAi.semanticToggle") }}
        </label>
        <button type="button" class="ai-brief-refresh" :disabled="loading" @click="generate(true)">
          {{ brief ? t("module_perf.contractAi.refresh") : t("module_perf.contractAi.generate") }}
        </button>
      </div>
    </div>
    <div v-if="semantic" class="ai-brief-note is-warning">
      {{ t("module_perf.contractAi.semanticEgress") }}
    </div>
    <div v-if="brief && brief.status === 'failed'" class="ai-brief-note is-error">
      {{ brief.error || t("module_perf.contractAi.briefFailed") }}
      <button type="button" class="ai-brief-link" @click="retry">
        {{ t("module_perf.contractAi.retry") }}
      </button>
    </div>
    <div v-if="!brief && loading" class="ai-brief-line">
      {{ t("module_perf.contractAi.briefLoading") }}
    </div>
    <div v-if="brief && isPending" class="ai-brief-line">
      {{ t("module_perf.contractAi.briefGenerating") }}
      <button type="button" class="ai-brief-link" @click="cancel">
        {{ t("module_perf.contractAi.cancelTask") }}
      </button>
    </div>
    <div v-for="(line, index) in checks" :key="`check-${index}`" class="ai-brief-line">
      • {{ line }}
    </div>
    <template v-if="brief && brief.status === 'completed'">
      <div v-for="(line, index) in brief.key_checks" :key="`key-${index}`" class="ai-brief-line">
        • {{ line }}
      </div>
      <div v-if="brief.semantic_summary" class="ai-brief-line">• {{ brief.semantic_summary }}</div>
    </template>
    <div
      v-for="warning in brief?.warnings ?? []"
      :key="`warn-${warning}`"
      class="ai-brief-line is-muted"
    >
      • {{ warning }}
    </div>
  </div>
  <FaCard v-else class="mt-3">
    <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
      <b class="text-sm">{{ t("module_perf.contractAi.briefTitle") }}</b>
      <div class="flex flex-wrap items-center gap-2">
        <ElCheckbox v-model="semantic" size="small">
          {{ t("module_perf.contractAi.semanticToggle") }}
        </ElCheckbox>
        <ElButton size="small" :loading="loading" @click="generate(true)">
          {{ brief ? t("module_perf.contractAi.refresh") : t("module_perf.contractAi.generate") }}
        </ElButton>
      </div>
    </div>
    <ElAlert
      v-if="semantic"
      class="mb-2"
      type="warning"
      :closable="false"
      show-icon
      :title="t('module_perf.contractAi.semanticEgress')"
    />
    <ElAlert
      v-if="brief && (brief.cached || brief.stale)"
      class="mb-2"
      type="info"
      :closable="false"
      show-icon
      :title="
        brief.stale ? t('module_perf.contractAi.staleHint') : t('module_perf.contractAi.cachedHint')
      "
    />
    <ElAlert
      v-if="brief && brief.status === 'failed'"
      class="mb-2"
      type="error"
      :closable="false"
      show-icon
      :title="brief.error || t('module_perf.contractAi.briefFailed')"
    >
      <template #default>
        <ElButton size="small" @click="retry">{{ t("module_perf.contractAi.retry") }}</ElButton>
      </template>
    </ElAlert>
    <div v-if="brief && isPending" class="flex items-center gap-2 text-xs">
      <ElTag size="small" type="info">{{ t("module_perf.contractAi.briefGenerating") }}</ElTag>
      <ElButton size="small" link @click="cancel">{{
        t("module_perf.contractAi.cancelTask")
      }}</ElButton>
    </div>

    <ElEmpty
      v-if="!brief && !loading"
      :image-size="50"
      :description="t('module_perf.contractAi.briefEmpty')"
    />
    <div v-if="!brief && loading" class="py-2 text-xs text-(--el-text-color-secondary)">
      {{ t("module_perf.contractAi.briefLoading") }}
    </div>

    <template v-if="brief && brief.status === 'completed'">
      <ElDescriptions :column="2" border size="small" class="mt-2">
        <ElDescriptionsItem :label="t('module_perf.contractAi.dept')">
          {{ brief.basic_info.dept_name || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.contractAi.period')">
          {{ brief.basic_info.period_code || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.contractAi.statusLabel')">
          {{ brief.basic_info.approval_status || "—" }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.contractAi.version')">
          V{{ brief.version_no || 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.contractAi.targetCount')">
          {{ brief.structure.count ?? 0 }}
        </ElDescriptionsItem>
        <ElDescriptionsItem :label="t('module_perf.contractAi.weightTotalLabel')">
          {{ brief.weights.total ?? "0" }}%（{{
            t("module_perf.contractAi.teamWeight", { total: brief.weights.team_total ?? "0" })
          }}）
        </ElDescriptionsItem>
      </ElDescriptions>

      <div class="mt-2 flex flex-wrap gap-1">
        <ElTag
          v-for="item in brief.structure.by_type ?? []"
          :key="item.key"
          size="small"
          type="info"
        >
          {{ item.key }} {{ item.count }}
        </ElTag>
        <ElTag size="small" effect="plain">
          {{
            t("module_perf.contractAi.strategyLinked", {
              linked: brief.strategy.linked ?? 0,
              available: brief.strategy.available ?? 0,
            })
          }}
        </ElTag>
        <ElTag v-if="brief.review.summary?.status" size="small" :type="reviewTagType">
          {{ t("module_perf.contractAi.reviewStatus", { status: brief.review.summary.status }) }}
        </ElTag>
      </div>

      <div class="mt-1 flex flex-wrap gap-1">
        <ElTag
          v-for="item in brief.structure.by_attribute ?? []"
          :key="`attr-${item.key}`"
          size="small"
          type="info"
          effect="plain"
        >
          {{ item.key }} {{ item.count }}
        </ElTag>
        <ElTag
          v-for="item in brief.structure.type_weight ?? []"
          :key="`tw-${item.key}`"
          size="small"
          effect="plain"
        >
          {{ item.key }} {{ item.weight }}%
        </ElTag>
      </div>

      <div class="mt-2 flex flex-wrap items-center gap-1">
        <ElTag size="small" :type="modeTagType">{{ brief.mode.label }}</ElTag>
        <span v-if="brief.mode.node_label" class="text-xs text-(--el-text-color-secondary)">
          {{ t("module_perf.contractAi.modeNode", { node: brief.mode.node_label }) }}
        </span>
        <ElTag
          v-if="brief.mode.node_label && !brief.mode.at_node"
          size="small"
          type="warning"
          effect="plain"
        >
          {{ t("module_perf.contractAi.modeNotHandler") }}
        </ElTag>
        <FaInfoTip :content="brief.mode.capabilities.join('、')" placement="top">
          <ElTag size="small" type="info" effect="plain">
            {{
              t("module_perf.contractAi.modeCapabilities", {
                count: brief.mode.capabilities.length,
              })
            }}
          </ElTag>
        </FaInfoTip>
      </div>
      <div v-if="brief.mode.reason" class="mt-1 text-xs text-(--el-text-color-secondary)">
        {{ brief.mode.reason }}
      </div>

      <div v-if="brief.key_checks.length" class="mt-3">
        <b class="text-xs">{{ t("module_perf.contractAi.keyChecks") }}</b>
        <ul class="mt-1 list-disc pl-5 text-xs leading-5">
          <li v-for="item in brief.key_checks" :key="item">{{ item }}</li>
        </ul>
      </div>

      <div v-if="brief.risks.length" class="mt-2">
        <AiRuleList :items="brief.risks.map(checkAsRule)" compact />
      </div>

      <div v-if="historyRows > 0" class="mt-3">
        <b class="text-xs">{{ t("module_perf.contractAi.historyTitle") }}</b>
        <div class="mt-1 flex flex-wrap gap-1 text-xs">
          <ElTag
            v-for="name in brief.history_compare.added ?? []"
            :key="`a-${name}`"
            size="small"
            type="success"
            effect="plain"
          >
            + {{ name }}
          </ElTag>
          <ElTag
            v-for="name in brief.history_compare.removed ?? []"
            :key="`r-${name}`"
            size="small"
            type="danger"
            effect="plain"
          >
            − {{ name }}
          </ElTag>
          <ElTag
            v-for="row in brief.history_compare.changed ?? []"
            :key="`c-${row.index_name}`"
            size="small"
            type="warning"
            effect="plain"
          >
            {{ row.index_name }} {{ row.weight.from }}→{{ row.weight.to }}
          </ElTag>
        </div>
      </div>
      <div
        v-else-if="brief.history_compare.reason"
        class="mt-2 text-xs text-(--el-text-color-secondary)"
      >
        {{ brief.history_compare.reason }}
      </div>

      <div v-if="brief.peer?.available" class="mt-3">
        <b class="text-xs">
          {{
            t("module_perf.contractAi.peerTitle", {
              type: brief.peer.dept_type,
              period: brief.peer.period_code,
            })
          }}
        </b>
        <div class="mt-1 text-xs">
          {{
            t("module_perf.contractAi.peerCounts", {
              orgs: brief.peer.orgs.length,
              current: brief.peer.counts.current ?? 0,
              median: brief.peer.counts.median ?? 0,
              min: brief.peer.counts.min ?? 0,
              max: brief.peer.counts.max ?? 0,
            })
          }}
        </div>
        <div class="mt-1 flex flex-wrap gap-1">
          <ElTag v-for="row in brief.peer.types" :key="`pt-${row.key}`" size="small" type="info">
            {{ row.key }} {{ row.current }}% / {{ row.median }}%
          </ElTag>
          <ElTag
            v-for="row in brief.peer.attributes"
            :key="`pa-${row.key}`"
            size="small"
            type="info"
            effect="plain"
          >
            {{ row.key }} {{ row.current }}% / {{ row.median }}%
          </ElTag>
        </div>
        <div v-for="row in peerDiffs" :key="`pd-${row.index_name}`" class="mt-1 text-xs">
          <ElTag size="small" :type="row.differs ? 'warning' : 'success'" effect="plain">
            {{ row.index_name }}
          </ElTag>
          <span class="ml-2">
            {{
              t("module_perf.contractAi.peerTarget", {
                current: row.current || "—",
                peers: peerTargetText(row),
              })
            }}
          </span>
        </div>
        <div
          v-if="brief.peer.peers_only.length"
          class="mt-1 text-xs text-(--el-text-color-secondary)"
        >
          {{ t("module_perf.contractAi.peerOnly", { names: brief.peer.peers_only.join("、") }) }}
        </div>
        <ul v-if="brief.peer.flags.length" class="mt-1 list-disc pl-5 text-xs leading-5">
          <li v-for="flag in brief.peer.flags" :key="flag">{{ flag }}</li>
        </ul>
        <ElAlert
          v-for="warning in brief.peer.warnings"
          :key="`pw-${warning}`"
          class="mt-1"
          type="info"
          :closable="false"
          show-icon
          :title="warning"
        />
      </div>
      <div v-else-if="brief.peer" class="mt-2 text-xs text-(--el-text-color-secondary)">
        {{ brief.peer.reason }}
      </div>

      <div v-if="brief.opinions?.available" class="mt-3">
        <b class="text-xs">
          {{ t("module_perf.contractAi.opinionTitle", { total: brief.opinions.total }) }}
        </b>
        <div class="mt-1 flex flex-wrap gap-1">
          <ElTag size="small" type="success">
            {{ t("module_perf.contractAi.actionApprove") }} {{ brief.opinions.approve }}
          </ElTag>
          <ElTag size="small" type="danger">
            {{ t("module_perf.contractAi.actionReject") }} {{ brief.opinions.reject }}
          </ElTag>
          <ElTag
            v-for="row in brief.opinions.categories"
            :key="`oc-${row.key}`"
            size="small"
            type="info"
            effect="plain"
          >
            {{ row.key }} {{ row.count }}
          </ElTag>
        </div>
        <div
          v-for="item in brief.opinions.items.slice(0, 5)"
          :key="`oi-${item.contract_id}-${item.round}-${item.operated_time}`"
          class="mt-1 rounded bg-(--el-fill-color-light) px-2 py-1 text-xs"
        >
          <div class="flex flex-wrap items-center gap-1">
            <b
              >{{ item.period_code }}
              {{ t("module_perf.contractAi.opinionRound", { round: item.round }) }}</b
            >
            <ElTag size="small" :type="item.action === 'reject' ? 'danger' : 'success'">
              {{
                item.action === "reject"
                  ? t("module_perf.contractAi.actionReject")
                  : t("module_perf.contractAi.actionApprove")
              }}
            </ElTag>
            <span class="text-(--el-text-color-secondary)">{{ item.operator_name || "—" }}</span>
          </div>
          <div class="mt-0.5 whitespace-pre-wrap">{{ item.comment || "—" }}</div>
          <div class="mt-0.5 flex flex-wrap items-center gap-1">
            <ElTag v-if="item.handling.resubmitted" size="small" type="info">
              {{ t("module_perf.contractAi.opinionResubmitted") }}
            </ElTag>
            <ElTag v-if="item.handling.adjusted" size="small" type="warning">
              {{ t("module_perf.contractAi.opinionAdjusted") }}
            </ElTag>
            <span class="text-(--el-text-color-secondary)">
              {{
                t("module_perf.contractAi.opinionFinal", {
                  status: item.handling.final_status || "—",
                })
              }}
            </span>
          </div>
        </div>
        <ElAlert
          v-for="warning in brief.opinions.warnings"
          :key="`ow-${warning}`"
          class="mt-1"
          type="info"
          :closable="false"
          show-icon
          :title="warning"
        />
      </div>
      <div v-else-if="brief.opinions" class="mt-2 text-xs text-(--el-text-color-secondary)">
        {{ brief.opinions.reason }}
      </div>

      <div v-if="brief.semantic_summary" class="mt-2 text-xs">
        <b>{{ t("module_perf.contractAi.semanticTitle") }}</b
        >：{{ brief.semantic_summary }}
      </div>
      <ElAlert
        v-for="warning in brief.warnings"
        :key="warning"
        class="mt-2"
        type="info"
        :closable="false"
        show-icon
        :title="warning"
      />
      <div class="mt-3 flex justify-end">
        <ElButton size="small" type="primary" plain @click="emit('use-as-opinion', opinionDraft)">
          {{ t("module_perf.contractAi.useAsOpinion") }}
        </ElButton>
      </div>
    </template>
  </FaCard>
</template>

<script setup lang="ts">
import AiRuleList from "@/views/module_perf/components/ai-rule-list.vue";
import { checkAsRule } from "../../components/insight-ai";
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import PerfContractAiAPI, { type ContractAiBrief } from "@/api/module_perf/contract-ai";

defineOptions({ name: "PerfContractAiBrief" });

const props = withDefaults(
  defineProps<{ contractId?: number | null; compact?: boolean; checks?: string[] }>(),
  { compact: false, checks: () => [] }
);
const emit = defineEmits<{ "use-as-opinion": [string] }>();

const { t } = useI18n();
const brief = ref<ContractAiBrief | null>(null);
const loading = ref(false);
const semantic = ref(false);
let pollTimer: ReturnType<typeof setTimeout> | null = null;
let pollStarted = 0;

const isPending = computed(
  () => brief.value?.status === "queued" || brief.value?.status === "running"
);
const historyRows = computed(
  () =>
    (brief.value?.history_compare.added?.length ?? 0) +
    (brief.value?.history_compare.removed?.length ?? 0) +
    (brief.value?.history_compare.changed?.length ?? 0)
);
const reviewTagType = computed(() => {
  const status = brief.value?.review.summary?.status;
  return status === "fail" ? "danger" : status === "warn" ? "warning" : "success";
});
const modeTagType = computed(() => {
  const role = brief.value?.mode.role;
  return role === "ops" ? "warning" : role === "emt" ? "success" : "info";
});
const peerDiffs = computed(() =>
  (brief.value?.peer?.targets ?? []).filter((row) => row.differs).slice(0, 5)
);

function peerTargetText(row: { peers: { dept_name: string; target: string }[] }) {
  return row.peers.map((item) => `${item.dept_name} ${item.target || "—"}`).join("；");
}

const opinionDraft = computed(() => {
  if (!brief.value) return "";
  // 服务端已按审核视角生成确定性草稿；旧缓存没有该字段时回退到本地拼装。
  if (brief.value.opinion_draft) return brief.value.opinion_draft;
  const lines = [
    t("module_perf.contractAi.briefTitle") +
      t("module_perf.contractAi.briefTitleVersion", { version: brief.value.rule_version }),
    `${t("module_perf.contractAi.targetCount")} ` +
      t("module_perf.contractAi.targetCountValue", { count: brief.value.structure.count ?? 0 }) +
      `${t("module_perf.contractAi.weightTotalLabel")} ` +
      t("module_perf.contractAi.weightTotalValue", { total: brief.value.weights.total ?? "0" }),
    ...brief.value.key_checks.map((item) => `· ${item}`),
    brief.value.semantic_summary ? `· ${brief.value.semantic_summary}` : "",
  ];
  return lines.filter(Boolean).join("\n");
});

function clearPoll() {
  if (pollTimer) {
    clearTimeout(pollTimer);
    pollTimer = null;
  }
}

async function generate(refresh = false) {
  if (!props.contractId) return;
  loading.value = true;
  clearPoll();
  try {
    const res = await PerfContractAiAPI.brief({
      contract_id: props.contractId,
      semantic: semantic.value,
      refresh,
      async: true,
    });
    brief.value = res.data.data;
    if (isPending.value) {
      pollStarted = Date.now();
      schedulePoll();
    }
  } catch {
    // 请求拦截器统一提示
  } finally {
    loading.value = false;
  }
}

function schedulePoll() {
  clearPoll();
  pollTimer = setTimeout(poll, 1500);
}

async function poll() {
  const taskId = brief.value?.task_id;
  if (!taskId) return;
  if (Date.now() - pollStarted > 60_000) {
    clearPoll();
    return;
  }
  try {
    const res = await PerfContractAiAPI.briefTask(taskId);
    brief.value = res.data.data;
    if (isPending.value) schedulePoll();
  } catch {
    clearPoll();
  }
}

async function cancel() {
  const taskId = brief.value?.task_id;
  if (!taskId) return;
  await PerfContractAiAPI.cancelBriefTask(taskId);
  clearPoll();
  const res = await PerfContractAiAPI.briefTask(taskId);
  brief.value = res.data.data;
}

async function retry() {
  const taskId = brief.value?.task_id;
  if (!taskId) {
    await generate(true);
    return;
  }
  const res = await PerfContractAiAPI.retryBriefTask(taskId);
  brief.value = res.data.data;
  if (isPending.value) {
    pollStarted = Date.now();
    schedulePoll();
  }
}

onBeforeUnmount(clearPoll);

// 进入审核页自动加载确定性简报（默认零模型调用）；合约切换时按新内容重新加载。
onMounted(() => {
  if (props.contractId) generate(false);
});
watch(
  () => props.contractId,
  (id) => {
    if (id) generate(false);
  }
);
</script>

<style scoped>
.ai-brief-compact {
  min-width: 0;
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.assist-box-head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 6px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.ai-brief-compact__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

.ai-risk-toggle {
  display: inline-flex;
  gap: 4px;
  align-items: center;
  font-size: 11.5px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
  cursor: pointer;
  user-select: none;
}

.ai-brief-refresh {
  height: 24px;
  padding: 0 8px;
  font-size: 11px;
  color: var(--el-text-color-primary);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 5px;
}

.ai-brief-refresh:hover {
  color: var(--el-color-primary);
  border-color: var(--el-color-primary);
}

.ai-brief-refresh:disabled {
  cursor: not-allowed;
  opacity: 0.5;
}

.ai-brief-line {
  margin-top: 4px;
  line-height: 1.55;
  color: var(--el-text-color-regular);
}

.ai-brief-line.is-muted {
  color: var(--el-text-color-secondary);
}

.ai-brief-note {
  padding: 4px 7px;
  margin-top: 4px;
  line-height: 1.5;
  border-radius: 4px;
}

.ai-brief-note.is-warning {
  color: var(--el-color-warning);
  background: var(--el-color-warning-light-9);
}

.ai-brief-note.is-error {
  color: var(--el-color-danger);
  background: var(--el-color-danger-light-9);
}

.ai-brief-link {
  padding: 0;
  margin-left: 6px;
  font-size: inherit;
  color: var(--el-color-primary);
  cursor: pointer;
  background: none;
  border: none;
}
</style>
