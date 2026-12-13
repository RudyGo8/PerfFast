<template>
  <section v-if="visible" class="agent-result" :class="{ 'agent-ai-compact': compact }">
    <AgentArtifacts v-if="artifacts.length" :artifacts="artifacts" :compact="compact" />
    <template v-else-if="items.length">
      <header class="agent-result__head">
        <div>
          <h4>数据结果</h4>
          <p class="agent-result__hint">
            仅展示证据册核验过的事实；来源批次与版本随行展示，不适用的结论不会出现在这里。
          </p>
        </div>
        <ElTag v-if="status" :type="statusTagType" effect="plain" round>{{ statusLabel }}</ElTag>
      </header>

      <ElAlert
        v-if="conflicting.length"
        class="agent-result__conflict"
        type="warning"
        :closable="false"
        show-icon
        :title="`同一指标存在多来源数值冲突，未展示确定数值：${conflicting.join('、')}`"
      />

      <div v-if="metrics.length && !evidenceOnly" class="agent-metrics" role="list">
        <div v-for="item in metrics" :key="item.key" class="agent-metric" role="listitem">
          <span class="agent-metric__label" :title="item.label">{{ item.label }}</span>
          <strong class="agent-metric__value"
            >{{ item.value }}<small>{{ item.unit }}</small></strong
          >
          <span class="agent-metric__meta" :title="item.meta">{{ item.meta }}</span>
        </div>
      </div>

      <div v-if="chart && !evidenceOnly" class="agent-chart" role="img" :aria-label="chart.title">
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

      <!-- 指标卡已表达同一批事实时，明细默认折叠；没有指标卡时直接展开，证据仍可逐行核对。 -->
      <details
        v-if="rows.length"
        class="agent-result__details"
        :open="!collapseDetails && (evidenceOnly || !metrics.length)"
      >
        <summary>数据明细 · {{ rows.length }} 条</summary>
        <div class="agent-table-scroll">
          <ElTable :data="rows" size="small" class="agent-evidence-table">
            <ElTableColumn prop="metric" label="指标" min-width="140" show-overflow-tooltip />
            <ElTableColumn prop="subject" label="对象" width="110" show-overflow-tooltip />
            <ElTableColumn prop="period" label="期间" width="100" />
            <ElTableColumn prop="value" label="数值" width="110" align="right" />
            <ElTableColumn prop="unit" label="单位" width="70" />
            <ElTableColumn prop="status" label="核验" width="90" align="center">
              <template #default="{ row }">
                <ElTag size="small" :type="row.tag" effect="plain">{{ row.status }}</ElTag>
              </template>
            </ElTableColumn>
          </ElTable>
        </div>
      </details>
    </template>

    <div v-if="citations.length" class="agent-knowledge">
      <strong>知识引用</strong>
      <ul>
        <li v-for="item in citations" :key="item.evidence_id || item.chunk_id">
          <span>{{ item.filename }}</span>
          <span v-if="item.page_number">第 {{ item.page_number }} 页</span>
          <ElTag
            v-if="item.verification_status"
            size="small"
            effect="plain"
            :type="item.verification_status === 'verified' ? 'success' : 'warning'"
          >
            {{ item.verification_status === "verified" ? "原文支持" : "仅供参考" }}
          </ElTag>
        </li>
      </ul>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { EChartsOption } from "@/plugins/echarts";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import type { AgentArtifact, AgentEvidenceItem } from "@/api/module_ai/agent";
import AgentArtifacts from "./AgentArtifacts.vue";

const props = withDefaults(
  defineProps<{
    /** 悬浮助手 / 抽屉内嵌：收紧字号、间距与卡片列数 */
    compact?: boolean;
    /** 分析依据视图：只给证据明细与引用，指标卡与图表留给分析结果，避免同一份数据两处展示 */
    evidenceOnly?: boolean;
    /** 完整证据默认折叠：工作台洞察等对话入口先给结论，明细按需展开 */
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
const TREND_QUESTION = /趋势|变化|走势|环比|同比|对比|分布/;
const RISK_QUESTION = /风险|异常|问题|缺口|校验|失败/;

/** 洞察对话按问题裁掉无关产物：图表只在问趋势时出现，风险卡片只在问风险时出现，同类只留一张。 */
function pickArtifacts(list: AgentArtifact[], question: string): AgentArtifact[] {
  const picks: AgentArtifact[] = [];
  const seen = new Set<string>();
  for (const artifact of list) {
    if (artifact.type === "line_chart" || artifact.type === "bar_chart") {
      if (!TREND_QUESTION.test(question) || seen.has("chart")) continue;
      seen.add("chart");
    } else if (artifact.type === "checklist") {
      if (!RISK_QUESTION.test(question)) continue;
      const key = `checklist:${artifact.title}`;
      if (seen.has(key)) continue;
      seen.add(key);
    } else if (artifact.type === "evidence_list") {
      if (seen.has("evidence_list")) continue;
      seen.add("evidence_list");
    } else if (artifact.type === "metric_cards" || artifact.type === "table") {
      if (seen.has(artifact.type)) continue;
      seen.add(artifact.type);
    }
    picks.push(artifact);
    if (picks.length >= 4) break;
  }
  return picks;
}

const artifacts = computed(() => {
  const list = props.pending
    ? props.artifacts.filter((item) => item.status === "verified")
    : props.artifacts;
  return props.focusArtifacts ? pickArtifacts(list, props.question) : list;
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
  () => artifacts.value.length > 0 || items.value.length > 0 || citations.value.length > 0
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
const statusLabel = computed(
  () =>
    (
      ({ verified: "已核验", partial: "部分核验", insufficient: "证据不足" }) as Record<
        string,
        string
      >
    )[status.value] || "证据"
);
const statusTagType = computed(() =>
  status.value === "verified" ? "success" : status.value === "partial" ? "warning" : "info"
);

const numberFormat = new Intl.NumberFormat("zh-CN", { maximumFractionDigits: 2 });
function formatValue(value?: string) {
  if (value === undefined || value === null || value === "") return "—";
  const number = Number(value);
  return Number.isFinite(number) ? numberFormat.format(number) : String(value);
}

const conflicting = computed(() => [
  ...new Set(
    items.value
      .filter((item) => item.conflicting)
      .map((item) => `${item.metric ?? "指标"}（${item.subject ?? "未标注对象"}）`)
  ),
]);

const metrics = computed(() => {
  const seen = new Set<string>();
  return (
    items.value
      // 只有已核验事实能进指标卡；部分核验、冲突与证据不足仍可在明细表查看。
      .filter((item) => item.verification_status === "verified" && !item.conflicting && item.metric)
      .filter((item) => {
        const key = `${item.metric}|${item.subject}|${item.period}|${item.unit}`;
        if (seen.has(key)) return false;
        seen.add(key);
        return true;
      })
      .slice(0, 8)
      .map((item) => ({
        key: `${item.metric}|${item.subject}|${item.period}`,
        label: item.metric,
        value: formatValue(item.value),
        unit: item.unit || "",
        meta: [item.subject, item.period].filter(Boolean).join(" · "),
      }))
  );
});

const rows = computed(() =>
  items.value.slice(0, 30).map((item) => ({
    ...item,
    // 冲突事实不展示任何确定数值，避免读者误取其中一条。
    value: item.conflicting ? "—" : formatValue(item.value),
    status: item.conflicting
      ? "数值冲突"
      : item.verification_status === "verified"
        ? "已核验"
        : item.verification_status === "partial"
          ? "部分"
          : item.verification_status === "failed"
            ? "不一致"
            : "证据不足",
    tag:
      item.verification_status === "verified" && !item.conflicting
        ? "success"
        : item.verification_status === "partial" && !item.conflicting
          ? "warning"
          : "danger",
  }))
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
    .find((entry) => entry.points.length >= 2);
  if (!candidate) return null;
  const options: EChartsOption = {
    animation: false,
    grid: { left: 8, right: 16, top: 20, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", renderMode: "richText" },
    xAxis: {
      type: "category",
      data: candidate.points.map((point) => point.period),
      boundaryGap: false,
      axisLabel: { hideOverlap: true, fontSize: 11 },
    },
    yAxis: { type: "value", axisLabel: { fontSize: 11 } },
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
  min-width: 0;
  padding: var(--ai-pad-card);
  /* 结构化结果按自身可用宽度自适应列数，不跟随视口，抽屉 / 悬浮窗 / 完整问答共用一套规则。 */
  container-type: inline-size;
  font-size: var(--ai-font-body);
  line-height: var(--ai-line-tight);
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--ai-radius-card);
}

.agent-result:has(.agent-artifacts) {
  padding: 0;
  background: transparent;
  border: 0;
}

.agent-result__head {
  display: flex;
  gap: 12px;
  align-items: flex-start;
  justify-content: space-between;
  margin-bottom: 10px;
}

.agent-result__head h4 {
  margin: 0;
  font-size: var(--font-size-body);
  font-weight: var(--font-weight-semibold);
}

.agent-result__hint {
  margin: 3px 0 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}

.agent-result__conflict {
  margin-bottom: 10px;
}

.agent-metrics {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--ai-gap-card);
  margin-bottom: var(--ai-gap-section);
}

/* 指标卡按容器宽度 1 / 2 / 4 列：窄屏单列，悬浮助手常驻 2 列，宽面板 4 列。 */
@container (min-width: 300px) {
  .agent-metrics {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@container (min-width: 640px) {
  .agent-metrics {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.agent-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
  padding: var(--ai-pad-card);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--ai-radius-card);
}

.agent-metric__label {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.agent-metric__value {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ai-font-metric);
  font-weight: var(--font-weight-semibold);
  line-height: var(--line-height-title);
  color: var(--el-text-color-primary);
  white-space: nowrap;
}

.agent-metric__value small {
  margin-left: 4px;
  font-size: var(--ai-font-meta);
  font-weight: var(--font-weight-regular);
  color: var(--el-text-color-secondary);
}

.agent-metric__meta {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.agent-chart {
  padding: var(--ai-pad-card);
  margin-bottom: var(--ai-gap-section);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--ai-radius-card);
}

.agent-chart__head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  padding: 0 4px 4px;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}

.agent-result__details > summary {
  padding: 2px 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-regular);
  cursor: pointer;
}

.agent-result__details[open] > summary {
  margin-bottom: 6px;
}

/* 宽表只在表内横向滚动，绝不撑开对话容器。 */
.agent-table-scroll {
  max-width: 100%;
  overflow-x: auto;
}

.agent-table-scroll :deep(.el-table) {
  min-width: 520px;
  font-size: var(--ai-font-table-body);
}

.agent-table-scroll :deep(th.el-table__cell) {
  font-size: var(--ai-font-table-head);
  font-weight: var(--font-weight-semibold);
}

.agent-table-scroll :deep(td.el-table__cell) {
  font-weight: var(--font-weight-regular);
}

.agent-evidence-table {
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
