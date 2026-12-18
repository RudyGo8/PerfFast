<template>
  <section v-if="visible" class="agent-result" :class="{ 'agent-ai-compact': compact }">
    <AgentArtifacts
      v-if="artifacts.length && !evidenceOnly"
      :artifacts="artifacts"
      :compact="compact"
    />
    <ElAlert
      v-if="conflicting.length"
      class="agent-result__conflict"
      type="warning"
      :closable="false"
      show-icon
      :title="
        $t('aiAgent.result.conflict', {
          values: conflicting.join($t('aiAgent.common.listSeparator')),
        })
      "
    />

    <template v-if="!artifacts.length && !evidenceOnly">
      <AgentArtifacts
        v-if="fallbackMetrics.length"
        :artifacts="fallbackMetrics"
        :compact="compact"
      />
      <div v-if="chart" class="agent-chart" role="img" :aria-label="chart.title">
        <div class="agent-chart__head">
          <strong>{{ chart.title }}</strong>
          <span>{{ chart.unit }}</span>
        </div>
        <FaECharts
          :options="chart.options"
          :height="compact ? '170px' : '220px'"
          inherit-theme
          not-merge
        />
      </div>
    </template>
    <details v-if="evidenceCount || versions.length" class="agent-result__details">
      <summary>
        {{ $t("aiAgent.result.basis") }}
        <template v-if="evidenceCount">
          · {{ $t("aiAgent.result.evidenceCount", { count: evidenceCount }) }}</template
        >
      </summary>
      <AgentArtifacts v-if="sources.length" :artifacts="sources" :compact="compact" />
      <p v-for="version in versions" :key="version">{{ version }}</p>
      <div v-if="citations.length" class="agent-knowledge">
        <strong>{{ $t("aiAgent.result.knowledgeCitations") }}</strong>
        <ul>
          <li v-for="item in citations" :key="item.evidence_id || item.chunk_id">
            <span>{{ item.filename }}</span>
            <span v-if="item.page_number">{{
              $t("aiAgent.result.pageNumber", { page: item.page_number })
            }}</span>
            <ElTag
              v-if="item.verification_status"
              size="small"
              effect="plain"
              :type="item.verification_status === 'verified' ? 'success' : 'warning'"
            >
              {{
                item.verification_status === "verified"
                  ? $t("aiAgent.result.supported")
                  : $t("aiAgent.result.referenceOnly")
              }}
            </ElTag>
          </li>
        </ul>
      </div>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { $t, requestLanguage } from "@/locales";
import type { EChartsOption } from "@/plugins/echarts";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import type { AgentArtifact, AgentEvidenceItem } from "@/api/module_ai/agent";
import AgentArtifacts from "./AgentArtifacts.vue";
import { availableArtifacts, selectArtifacts, metricRows } from "./resultSelection";

const props = withDefaults(
  defineProps<{
    /** 悬浮助手 / 抽屉内嵌：收紧字号、间距与卡片列数 */
    compact?: boolean;
    /** 仅展示证据明细与引用。 */
    evidenceOnly?: boolean;
    /** 兼容现有调用方，所有场景的证据均默认折叠。 */
    collapseDetails?: boolean;
    /** 按本轮问题挑选结构化产物：只留有助回答的卡片/表格/图表 */
    focusArtifacts?: boolean;
    question?: string;
    pending?: boolean;
    evidence?: AgentEvidenceItem[];
    verification?: AgentEvidenceItem[];
    knowledge?: Record<string, any>[];
    artifacts?: AgentArtifact[];
  }>(),
  {
    compact: false,
    evidenceOnly: false,
    collapseDetails: false,
    focusArtifacts: false,
    question: "",
    evidence: () => [],
    verification: () => [],
    knowledge: () => [],
    artifacts: () => [],
  }
);

const items = computed(() => {
  const rows = props.verification.length ? props.verification : props.evidence;
  return props.pending
    ? rows.filter((item) => item.verification_status === "verified" && !item.conflicting)
    : rows;
});
type Fact = Record<string, unknown>;
function factKey(row: Fact) {
  return JSON.stringify([
    row.metric ?? row.label,
    row.subject || "",
    row.period || "",
    String(row.value),
    row.unit || "",
  ]);
}
const available = computed(() => availableArtifacts(props.artifacts, props.pending));
const versions = computed(() => [
  ...new Set(
    available.value.flatMap((a) =>
      Object.entries(a.version ?? {}).map(([key, value]) => key + " " + value)
    )
  ),
]);
const artifacts = computed(() => {
  const selected = selectArtifacts(available.value, props.focusArtifacts, props.question);
  const cards = selected
    .filter((a) => a.type === "metric_cards")
    .flatMap((a) => a.data.items as Fact[]);
  const facts = new Set(cards.map(factKey));
  const seen = new Set<string>();
  return selected.filter((a) => {
    const key = JSON.stringify([a.type, a.status, a.data]);
    if (seen.has(key)) return false;
    seen.add(key);
    if (
      a.type === "table" &&
      a.data.columns.every((c: { key: string }) =>
        ["metric", "subject", "period", "value", "unit", "status"].includes(c.key)
      ) &&
      a.data.rows.every(
        (row: Fact) => (!row.status || row.status === "verified") && facts.has(factKey(row))
      )
    )
      return false;
    if (
      (a.type === "bar_chart" || a.type === "line_chart") &&
      a.data.series.every((s: { values: number[] }) => s.values.every((v) => v === 0)) &&
      cards.length &&
      cards.every((c) => Number(c.value) === 0)
    )
      return false;
    return true;
  });
});
const citations = computed(() =>
  props.knowledge.filter(
    (item) =>
      typeof item.filename === "string" &&
      item.filename.trim() &&
      (!props.pending || item.verification_status === "verified")
  )
);
const visible = computed(
  () =>
    (!props.evidenceOnly && artifacts.value.length > 0) ||
    evidenceCount.value > 0 ||
    versions.value.length > 0
);

const status = computed(() => {
  const list = items.value;
  if (!list.length) return "";
  const values = list.map((item) => item.verification_status).filter(Boolean);
  if (values.length === list.length && values.every((value) => value === "verified"))
    return "verified";
  if (values.some((value) => value === "verified" || value === "partial")) return "partial";
  return "insufficient";
});
const numberFormat = computed(
  () => new Intl.NumberFormat(requestLanguage(), { maximumFractionDigits: 2 })
);
function formatValue(value?: string) {
  if (value === undefined || value === null || value === "") return "—";
  const number = Number(value);
  return Number.isFinite(number) ? numberFormat.value.format(number) : String(value);
}

const conflicting = computed(() => [
  ...new Set(
    items.value
      .filter((item) => item.conflicting)
      .map((item) =>
        $t("aiAgent.common.withSubject", {
          metric: item.metric ?? $t("aiAgent.common.metric"),
          subject: item.subject ?? $t("aiAgent.common.unlabeledSubject"),
        })
      )
  ),
]);

const metrics = computed(() =>
  metricRows(items.value).map((item) => ({
    key: `${item.metric}|${item.subject}|${item.period}`,
    label: item.metric,
    value: formatValue(item.value),
    unit: item.unit || "",
    subject: item.subject,
    period: item.period,
  }))
);

const fallbackMetrics = computed<AgentArtifact[]>(() =>
  metrics.value.length
    ? [
        {
          artifact_id: "metrics",
          type: "metric_cards",
          title: $t("aiAgent.common.dataResults"),
          status: status.value || "insufficient",
          data: { items: metrics.value },
        },
      ]
    : []
);
const sources = computed<AgentArtifact[]>(() => {
  // 重复帧共用一份证据，来源编号不同的事实仍分别保留。
  const seen = new Set<string>();
  const lists: AgentArtifact[] = available.value
    .filter((a) => a.type === "evidence_list")
    .map((a) => ({
      ...a,
      data: {
        ...a.data,
        items: a.data.items.filter((row: Fact) => {
          const key = JSON.stringify([factKey(row), row.evidence_id, row.status]);
          if (seen.has(key)) return false;
          seen.add(key);
          return true;
        }),
      },
    }))
    .filter((a) => a.data.items.length);
  const existing = new Set(lists.flatMap((a) => a.data.items.map(factKey)));
  const extra = items.value
    .filter((item) => !existing.has(factKey({ ...item })) || item.conflicting)
    .map((item) => ({
      ...item,
      value: item.conflicting ? "—" : formatValue(item.value),
      status: item.conflicting
        ? $t("aiAgent.common.valueConflict")
        : item.verification_status === "failed"
          ? $t("aiAgent.common.inconsistent")
          : item.verification_status || "insufficient",
      evidence_id: item.evidence_ids?.join("、") || item.claim_id,
    }));
  if (extra.length)
    lists.push({
      artifact_id: "facts",
      type: "evidence_list",
      title: $t("aiAgent.common.analysisBasis"),
      status: status.value || "insufficient",
      data: { items: extra },
    });
  return lists;
});
const evidenceCount = computed(
  () => sources.value.reduce((sum, a) => sum + a.data.items.length, 0) + citations.value.length
);
const chart = computed(() => {
  const seriesMap = new Map<
    string,
    { metric: string; unit: string; points: { period: string; value: number }[] }
  >();
  for (const item of items.value) {
    // 图表只画已核验且无冲突的数值；其余条目在明细表中如实标注状态。
    if (item.verification_status !== "verified" || item.conflicting) continue;
    if (!item.metric || !item.period || !item.value) continue;
    const numeric = Number(item.value);
    if (!Number.isFinite(numeric)) continue;
    const key = `${item.metric}|${item.subject ?? ""}|${item.unit ?? ""}`;
    const entry = seriesMap.get(key) ?? { metric: item.metric, unit: item.unit || "", points: [] };
    entry.points.push({ period: item.period, value: numeric });
    seriesMap.set(key, entry);
  }
  const candidate = [...seriesMap.values()]
    .map((entry) => ({
      ...entry,
      points: [...new Map(entry.points.map((point) => [point.period, point])).values()].sort(
        (a, b) => a.period.localeCompare(b.period)
      ),
    }))
    .find((entry) => entry.points.length >= 2 && entry.points.some((point) => point.value !== 0));
  if (!candidate) return null;
  const options: EChartsOption = {
    animation: false,
    grid: { left: 8, right: 16, top: 20, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", renderMode: "richText" },
    xAxis: {
      type: "category",
      data: candidate.points.map((point) => point.period),
      boundaryGap: false,
      axisLabel: { hideOverlap: true, fontSize: 12 },
    },
    yAxis: { type: "value", axisLabel: { fontSize: 12 } },
    series: [
      {
        name: candidate.metric,
        type: "line",
        smooth: true,
        symbolSize: 5,
        data: candidate.points.map((point) => point.value),
        areaStyle: { opacity: 0.08 },
      },
    ],
  };
  return { title: candidate.metric, unit: candidate.unit, options };
});
</script>

<style scoped>
.agent-result {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 10px;
  min-width: 0;
  /* 结构化结果按自身可用宽度自适应列数，不跟随视口，抽屉 / 悬浮窗 / 完整问答共用一套规则。 */
  container-type: inline-size;
  font-size: var(--ai-font-body);
  line-height: var(--ai-line-tight);
  color: var(--el-text-color-primary);
}

.agent-chart__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 0 4px 4px;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}

.agent-result__details {
  min-width: 0;
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.agent-result__details > summary {
  padding: 6px 10px;
  font-size: 13px;
  line-height: 20px;
  cursor: pointer;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.agent-result__details[open] > summary {
  margin-bottom: 8px;
}

.agent-knowledge {
  padding-top: var(--ai-gap-card);
  border-top: 1px dashed var(--el-border-color-light);
}

.agent-knowledge ul {
  padding: 0;
  margin: 6px 0 0;
  list-style: none;
}

.agent-knowledge li {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 2px 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-regular);
}
</style>
