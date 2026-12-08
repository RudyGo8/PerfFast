<!--
  EMT / 运营审核简报（P7.4）。

  - 确定性统计立即返回；「AI 风险分析」默认关闭，开启时明确提示会把合约字段发送给模型；
  - 版本绑定缓存：内容/规则版本变化后旧结果失效；手动刷新可重算；
  - 审核意见只生成草稿，必须由审批人编辑并走原有审批动作提交。
-->
<template>
  <ElCard class="fa-card-xs mt-3" :body-style="{ padding: '12px 16px' }">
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

      <div v-if="brief.key_checks.length" class="mt-3">
        <b class="text-xs">{{ t("module_perf.contractAi.keyChecks") }}</b>
        <ul class="mt-1 list-disc pl-5 text-xs leading-5">
          <li v-for="item in brief.key_checks" :key="item">{{ item }}</li>
        </ul>
      </div>

      <div v-if="brief.risks.length" class="mt-2">
        <div
          v-for="risk in brief.risks"
          :key="`${risk.code}-${risk.location}`"
          class="mt-1 text-xs"
        >
          <ElTag size="small" :type="risk.status === 'fail' ? 'danger' : 'warning'">
            {{ risk.label }}
          </ElTag>
          <span class="ml-2">{{ risk.detail }}</span>
        </div>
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
  </ElCard>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref } from "vue";
import PerfContractAiAPI, { type ContractAiBrief } from "@/api/module_perf/contract-ai";

defineOptions({ name: "PerfContractAiBrief" });

const props = defineProps<{ contractId?: number | null }>();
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
const opinionDraft = computed(() => {
  if (!brief.value) return "";
  const lines = [
    `${t("module_perf.contractAi.briefTitle")}（${brief.value.rule_version}）：`,
    `${t("module_perf.contractAi.targetCount")} ${brief.value.structure.count ?? 0} 条，` +
      `${t("module_perf.contractAi.weightTotalLabel")} ${brief.value.weights.total ?? "0"}%。`,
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
</script>
