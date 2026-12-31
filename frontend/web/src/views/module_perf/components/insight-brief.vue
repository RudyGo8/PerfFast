<!--
  工作台「智析 · 智能洞察」智能简报：结论先行，数据全部来自确定性统计与规则引擎。
  - 指标卡、核心洞察、重点风险、行动建议、推荐追问五段结构；
  - 「已确认事实」与「风险判断」分开展示，不把分析判断写成事实；
  - 行动建议与风险条目都可以直接发起 AI 追问或跳转对应业务页面。
-->
<template>
  <div class="brief">
    <ElSkeleton v-if="loading" class="brief-skeleton" :rows="5" animated />

    <ElAlert
      v-else-if="failed"
      type="error"
      :closable="false"
      show-icon
      :title="t('workbench.insight.failed')"
    >
      <ElButton link type="primary" @click="emit('retry')">
        {{ t("workbench.insight.retry") }}
      </ElButton>
    </ElAlert>

    <template v-else>
      <ElAlert
        v-if="warnings.length"
        type="warning"
        :closable="false"
        show-icon
        :title="warnings.join('；')"
      />
      <div v-if="!briefOnly" class="brief-metrics">
        <FaStatsCard
          v-for="metric in metrics"
          :key="metric.key"
          compact
          :title="metric.label"
          :value="metric.value"
          :tone="metric.tone"
        />
      </div>

      <section class="brief-section">
        <h3 class="brief-section__title">{{ t("workbench.insight.sectionInsight") }}</h3>
        <ul class="brief-insights">
          <li v-for="(line, index) in insights" :key="index" class="brief-insights__item">
            <span class="brief-kind" :class="`is-${line.kind}`">
              {{
                line.kind === "fact"
                  ? t("workbench.insight.factLabel")
                  : t("workbench.insight.judgmentLabel")
              }}
            </span>
            <span>{{ line.text }}</span>
          </li>
        </ul>
      </section>

      <section v-if="!briefOnly" class="brief-section">
        <h3 class="brief-section__title">{{ t("workbench.insight.sectionRisks") }}</h3>
        <p v-if="!risks.length" class="brief-empty">{{ t("workbench.insight.noRisk") }}</p>
        <ul v-else class="brief-risks">
          <li
            v-for="item in risks"
            :key="`${item.code}-${item.object}`"
            class="brief-risk"
            :class="`is-${item.status}`"
          >
            <FaSvgIcon :icon="riskIcon(item.status)" class="brief-risk__icon" />
            <div class="brief-risk__body">
              <div class="brief-risk__head">
                <strong>{{ item.name }}</strong>
                <span v-if="item.object" class="brief-risk__object">{{ item.object }}</span>
              </div>
              <p v-if="item.facts.length" class="brief-risk__fact">{{ item.facts[0] }}</p>
            </div>
            <button type="button" class="brief-link" @click="askRisk(item)">
              {{ t("workbench.insight.askRisk") }}
            </button>
          </li>
        </ul>
      </section>

      <section v-if="actions.length" class="brief-section">
        <h3 class="brief-section__title">{{ t("workbench.insight.sectionActions") }}</h3>
        <ul class="brief-actions">
          <li v-for="action in actions" :key="action.code" class="brief-action">
            <p>{{ action.text }}</p>
            <button
              v-if="action.route && hasRoute(action.route)"
              type="button"
              class="brief-link"
              @click="emit('navigate', action.route)"
            >
              {{ t("workbench.insight.goHandle") }}
              <FaSvgIcon icon="ri:arrow-right-line" />
            </button>
          </li>
        </ul>
      </section>

      <section v-if="followUps.length" class="brief-section">
        <h3 class="brief-section__title">{{ t("workbench.insight.sectionFollowUps") }}</h3>
        <div class="brief-followups">
          <button
            v-for="item in followUps"
            :key="item.id"
            type="button"
            class="brief-followup"
            @click="emit('ask', item.prompt, { followup: 'insight', followup_id: item.id })"
          >
            {{ item.prompt }}
          </button>
        </div>
      </section>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { useI18n } from "vue-i18n";
import { useRouter } from "vue-router";
import type {
  AnalyticsOverview,
  AnalyticsRisk,
  AnalyticsRuleResult,
} from "@/api/module_perf/analytics-ai";
import FaStatsCard from "@/components/cards/fa-stats-card/index.vue";
import { briefActions, briefMetrics, briefRisks, riskIcon } from "./insight-ai";

defineOptions({ name: "PerfInsightBrief" });

const props = defineProps<{
  overview: AnalyticsOverview | null;
  risk: AnalyticsRisk | null;
  signingRate: number | null;
  periodName: string;
  briefText: string;
  loading: boolean;
  failed: boolean;
  /** 无分析权限时只展示工作台确定性摘要，不请求分析接口 */
  briefOnly: boolean;
}>();

const emit = defineEmits<{
  ask: [prompt: string, context?: Record<string, unknown>];
  navigate: [route: string];
  retry: [];
}>();

const { t } = useI18n();
const router = useRouter();

const metrics = computed(() =>
  briefMetrics(props.overview, props.risk, props.signingRate, {
    score: t("workbench.insight.metricScore"),
    signing: t("workbench.insight.metricSigning"),
    missing: t("workbench.insight.metricMissing"),
    failed: t("workbench.insight.metricFailed"),
  })
);

const risks = computed(() => briefRisks(props.risk));
const actions = computed(() => briefActions(props.risk));
const warnings = computed(() => [
  ...new Set([...(props.overview?.warnings ?? []), ...(props.risk?.warnings ?? [])]),
]);

/** 已确认事实来自服务端确定性统计；风险判断是规则结论，两者分开标注。 */
const insights = computed(() => {
  const list: { kind: "fact" | "judgment"; text: string }[] = [];
  const overview = props.overview;
  if (props.briefOnly) {
    list.push({ kind: "fact", text: props.briefText || t("workbench.noData") });
    return list;
  }
  if (!overview) return list;
  const counts = overview.counts;
  list.push({
    kind: "fact",
    text: t("workbench.insight.insightCounts", {
      total: counts.total,
      effective: counts.effective,
      pending: counts.pending,
      missing: counts.missing,
    }),
  });
  // 没有纳入统计的部门时不给覆盖结论，避免输出「覆盖 0/0」这类空话。
  if (counts.total > 0) {
    const lowCoverage = counts.effective * 2 < counts.total;
    list.push({
      kind: "judgment",
      text: lowCoverage
        ? t("workbench.insight.insightCoverageLow", { effective: counts.effective })
        : t("workbench.insight.insightCoverageOk", {
            effective: counts.effective,
            total: counts.total,
          }),
    });
  }
  const average = overview.scores.comprehensive.average;
  list.push(
    average == null
      ? { kind: "judgment", text: t("workbench.insight.insightScoreEmpty") }
      : {
          kind: "fact",
          text: t("workbench.insight.insightScore", {
            average,
            count: overview.scores.comprehensive.count,
            rate: overview.achievement.achievement_rate ?? "—",
          }),
        }
  );
  const failed = props.risk?.summary.fail ?? 0;
  if (failed > 0) {
    list.push({
      kind: "judgment",
      text: t("workbench.insight.insightAnomaly", { count: failed }),
    });
  } else if (overview.strategy?.completion_rate != null) {
    list.push({
      kind: "fact",
      text: t("workbench.insight.insightStrategy", {
        rate: overview.strategy.completion_rate,
        completed: overview.strategy.completed,
        total: overview.strategy.total,
      }),
    });
  }
  return list.slice(0, 4);
});

/** 推荐追问按当前数据缺口生成；id 供后端走确定性工具，不再重新识别意图。 */
const followUps = computed(() => {
  if (props.briefOnly) return [{ id: "summary", prompt: t("workbench.insight.followUpSummary") }];
  const list: { id: string; prompt: string }[] = [];
  if ((props.risk?.summary.fail ?? 0) > 0)
    list.push({ id: "fail", prompt: t("workbench.insight.followUpFail") });
  if ((props.overview?.counts.missing ?? 0) > 0)
    list.push({ id: "missing", prompt: t("workbench.insight.followUpMissing") });
  if ((props.overview?.achievement.below ?? 0) > 0)
    list.push({ id: "target", prompt: t("workbench.insight.followUpTarget") });
  if (!list.length) list.push({ id: "summary", prompt: t("workbench.insight.followUpSummary") });
  return list.slice(0, 3);
});

function hasRoute(name: string): boolean {
  return router.hasRoute(name);
}

function askRisk(item: AnalyticsRuleResult) {
  const period = props.periodName || t("workbench.noPeriod");
  // 提问保持简短；对象、已有证据与建议作为结构化上下文随请求发送，不在气泡里展开。
  emit("ask", t("workbench.insight.askRiskPrompt", { name: item.name, period }), {
    followup: "risk",
    risk_name: item.name,
    risk_object: item.object,
    risk_facts: item.facts.slice(0, 3),
    risk_suggestion: item.suggestion,
  });
}
</script>

<style scoped>
.brief {
  display: flex;
  flex-direction: column;
  gap: 20px;
  padding-bottom: 8px;
}

.brief-skeleton {
  padding: 8px 0;
}

.brief-metrics {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
}

.brief-section {
  padding-top: 16px;
  border-top: 1px solid var(--el-border-color-lighter);
}

.brief-section__title {
  margin: 0 0 10px;
  font-size: var(--font-size-h3);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.brief-empty {
  margin: 0;
  font-size: var(--font-size-data);
  color: var(--el-text-color-secondary);
}

.brief-insights {
  display: flex;
  flex-direction: column;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.brief-insights__item {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  font-size: var(--font-size-body);
  line-height: var(--line-height-body);
  color: var(--el-text-color-regular);
}

.brief-kind {
  flex: none;
  padding: 0 6px;
  margin-top: 2px;
  font-size: var(--font-size-caption);
  line-height: 18px;
  border-radius: 4px;
}

.brief-kind.is-fact {
  color: var(--brand-blue-ink);
  background: var(--brand-blue-soft);
}

.brief-kind.is-judgment {
  color: var(--el-color-warning-dark-2);
  background: var(--el-color-warning-light-9);
}

.brief-risks {
  display: flex;
  flex-direction: column;
  padding: 0;
  margin: 0;
  list-style: none;
}

.brief-risk {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  padding: 10px 0;
  border-bottom: 1px dashed var(--el-border-color-lighter);
}

.brief-risk:last-child {
  border-bottom: 0;
}

.brief-risk__icon {
  flex: none;
  margin-top: 2px;
  font-size: var(--font-size-h3);
  color: var(--el-text-color-secondary);
}

.brief-risk.is-fail .brief-risk__icon {
  color: var(--el-color-danger);
}

.brief-risk.is-warn .brief-risk__icon {
  color: var(--el-color-warning);
}

.brief-risk__body {
  flex: 1;
  min-width: 0;
}

.brief-risk__head {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: baseline;
  font-size: var(--font-size-body);
  color: var(--el-text-color-primary);
}

.brief-risk__object {
  font-size: var(--font-size-caption);
  color: var(--el-text-color-secondary);
}

.brief-risk__fact {
  margin: 2px 0 0;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-secondary);
}

.brief-actions {
  display: grid;
  gap: 8px;
  padding: 0;
  margin: 0;
  list-style: none;
}

.brief-action {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  padding: 10px 12px;
  font-size: var(--font-size-data);
  line-height: var(--line-height-data);
  color: var(--el-text-color-regular);
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.brief-action p {
  margin: 0;
}

.brief-link {
  display: inline-flex;
  flex: none;
  gap: 2px;
  align-items: center;
  padding: 0;
  font-size: var(--font-size-data);
  color: var(--insight-accent, var(--brand-green-ink));
  cursor: pointer;
  background: none;
  border: 0;
}

.brief-link:hover {
  text-decoration: underline;
}

.brief-followups {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}

.brief-followup {
  padding: 6px 12px;
  font-size: var(--font-size-data);
  color: var(--el-text-color-regular);
  cursor: pointer;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color);
  border-radius: 999px;
  transition:
    color 0.15s ease,
    border-color 0.15s ease,
    background-color 0.15s ease;
}

.brief-followup:hover {
  color: var(--insight-accent, var(--brand-green-ink));
  background: var(--brand-green-soft);
  border-color: var(--insight-accent, var(--brand-green-ink));
}

@container (width < 560px) {
  .brief-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
</style>
