<template>
  <div class="agent-artifacts">
    <section
      v-for="(artifact, index) in artifacts"
      :key="artifact.artifact_id"
      class="agent-artifact"
      :class="`is-${artifact.type}`"
    >
      <header
        v-if="artifact.type !== 'evidence_list' && artifact.type !== 'navigation'"
        class="agent-artifact__head"
      >
        <h5>
          <ElIcon v-if="artifact.type === 'metric_cards'"><Tickets /></ElIcon>{{ artifact.title }}
        </h5>
        <div class="agent-artifact__head-right">
          <span v-if="artifact.type === 'brief'" :title="$t('aiAgent.artifact.copyReport')">
            <FaCopyButton :text="briefText(artifact)" />
          </span>
          <ElTag
            v-if="
              !artifacts
                .slice(0, index)
                .some((a) => a.type !== 'navigation' && a.status === artifact.status)
            "
            size="small"
            effect="light"
            :type="statusType(artifact.status)"
          >
            <ElIcon v-if="artifact.status === 'verified'"><CircleCheckFilled /></ElIcon>
            {{ statusLabel(artifact.status) }}
          </ElTag>
        </div>
      </header>

      <div v-if="artifact.type === 'metric_cards'" class="agent-metrics" role="list">
        <div
          v-for="(item, index) in artifact.data.items"
          :key="index"
          class="agent-metric"
          role="listitem"
        >
          <ElIcon class="agent-metric__icon"><component :is="metricIcon(item.label)" /></ElIcon
          ><span class="agent-metric__label">{{ item.label }}</span>
          <strong class="agent-metric__value"
            >{{ item.value }}<small>{{ item.unit }}</small></strong
          >
          <span v-if="item.subject || item.period" class="agent-metric__meta">{{
            [item.subject, item.period].filter(Boolean).join(" · ")
          }}</span>
        </div>
      </div>

      <div
        v-else-if="artifact.type === 'table' || artifact.type === 'evidence_list'"
        class="agent-table-scroll"
        tabindex="0"
      >
        <table
          class="agent-artifact__table"
          :class="{ 'agent-evidence-table': artifact.type === 'evidence_list' }"
        >
          <thead>
            <tr>
              <th
                v-for="column in artifact.data.columns || evidenceColumns"
                :key="column.key"
                :style="{ textAlign: column.align }"
              >
                {{ column.label }}
              </th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="(row, i) in artifact.data.rows || artifact.data.items" :key="i">
              <td
                v-for="column in artifact.data.columns || evidenceColumns"
                :key="column.key"
                :style="{ textAlign: column.align }"
              >
                {{ column.key === "status" ? statusLabel(row.status) : row[column.key] }}
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <FaECharts
        v-else-if="isChart(artifact)"
        :options="chartOptions(artifact)"
        :height="compact ? '170px' : '220px'"
        inherit-theme
        not-merge
      />

      <ul v-else-if="artifact.type === 'checklist'" class="agent-artifact__list">
        <li v-for="(item, index) in artifact.data.items" :key="index">
          <ElTag size="small" effect="plain" :type="severityType(item.severity)">
            {{ severityLabel(item.severity) }}
          </ElTag>
          <span>{{ item.message }}</span>
        </li>
      </ul>

      <article v-else-if="artifact.type === 'brief'" class="agent-artifact__brief">
        <section v-for="(section, index) in artifact.data.sections" :key="index">
          <h6>{{ section.title }}</h6>
          <p>{{ section.content }}</p>
        </section>
      </article>

      <ul v-else-if="artifact.type === 'navigation'" class="agent-artifact__nav">
        <li v-for="item in artifact.data.items" :key="item.path">
          <ElIcon class="nav-icon"><Menu /></ElIcon
          ><span class="agent-artifact__nav-main">
            <strong>{{ item.title }}</strong>
            <small :title="item.path">{{
              item.subtitle ? [item.subtitle, item.title].join(" / ") : item.reason || item.path
            }}</small>
          </span>
          <ElButton
            size="small"
            type="primary"
            :disabled="!isLocal(item.path)"
            @click="openPage(item.path)"
          >
            {{ $t("aiAgent.artifact.openPage") }} <ElIcon><TopRight /></ElIcon>
          </ElButton>
        </li>
      </ul>

      <!-- 未知类型只降级这一张卡片，不影响同一条回答里的其他产物。 -->
      <p v-else class="agent-artifact__unsupported">
        {{ $t("aiAgent.artifact.unsupported", { type: artifact.type }) }}
      </p>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed } from "vue";
import { $t } from "@/locales";
import {
  CircleCheckFilled,
  Menu,
  TopRight,
  Tickets,
  DataAnalysis,
  Calendar,
  Flag,
  Clock,
} from "@element-plus/icons-vue";
import { useRouter } from "vue-router";
import type { EChartsOption } from "@/plugins/echarts";
import FaCopyButton from "@/components/actions/fa-copy-button/index.vue";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import type { AgentArtifact } from "@/api/module_ai/agent";

withDefaults(defineProps<{ artifacts?: AgentArtifact[]; compact?: boolean }>(), {
  artifacts: () => [],
  compact: false,
});

const router = useRouter();

/** 跳转动作只消费后端下发的站内路径，前端不拼路由、不判断权限。 */
function isLocal(path: string) {
  return /^\/(?![/\\])/.test(path);
}
function openPage(path: string) {
  if (!isLocal(path)) return;
  void router.push(path);
}

/** 简报正文复制：只拼标题与段落，数字保持后端原文。 */
function briefText(artifact: AgentArtifact) {
  return (artifact.data.sections ?? [])
    .map((section: { title: string; content: string }) => `## ${section.title}\n${section.content}`)
    .join("\n\n");
}

const evidenceColumns = computed(() => [
  { key: "metric", label: $t("aiAgent.common.metric") },
  { key: "value", label: $t("aiAgent.common.value"), align: "right" },
  { key: "unit", label: $t("aiAgent.common.unit") },
  { key: "status", label: $t("aiAgent.common.verification") },
  { key: "subject", label: $t("aiAgent.common.subject") },
  { key: "period", label: $t("aiAgent.common.period") },
  { key: "evidence_id", label: $t("aiAgent.common.evidenceId") },
]);
function metricIcon(label: string) {
  if (/逾期|超时|overdue|late/i.test(label)) return Clock;
  if (/到期|日期|due|date|expire/i.test(label)) return Calendar;
  if (/优先|目标|priority|target|goal/i.test(label)) return Flag;
  return DataAnalysis;
}

const STATUS_KEYS: Record<string, string> = {
  verified: "aiAgent.artifact.verified",
  partial: "aiAgent.artifact.partial",
  insufficient: "aiAgent.artifact.insufficient",
};

function statusLabel(status?: string) {
  const key = STATUS_KEYS[status || ""];
  return key ? $t(key) : status || "—";
}

function statusType(status?: string) {
  return status === "verified" ? "success" : status === "partial" ? "warning" : "info";
}

function isChart(artifact: AgentArtifact) {
  return artifact.type === "line_chart" || artifact.type === "bar_chart";
}

function severityLabel(severity?: string) {
  const keys: Record<string, string> = {
    block: "aiAgent.artifact.block",
    warn: "aiAgent.artifact.warn",
    info: "aiAgent.artifact.info",
  };
  return $t(keys[severity || ""] || "aiAgent.artifact.info");
}

function severityType(severity?: string) {
  return severity === "block" ? "danger" : severity === "warn" ? "warning" : "info";
}

/** 只做坐标装配：数值与分类全部由后端给定，前端不参与计算。 */
function chartOptions(artifact: AgentArtifact): EChartsOption {
  const categories: string[] = artifact.data.categories ?? [];
  const series: { name: string; values: number[] }[] = artifact.data.series ?? [];
  const isBar = artifact.type === "bar_chart" || categories.length === 1;
  return {
    animation: false,
    grid: { left: 8, right: 16, top: series.length > 1 ? 36 : 20, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", renderMode: "richText" },
    legend: {
      type: "scroll",
      show: series.length > 1,
      top: 0,
      itemHeight: 8,
      textStyle: { fontSize: 12 },
    },
    xAxis: {
      type: "category",
      data: categories,
      boundaryGap: isBar,
      axisLabel: { hideOverlap: true, fontSize: 12 },
    },
    yAxis: { type: "value", axisLabel: { fontSize: 12 } },
    series: series.map((item) => ({
      name: item.name,
      type: isBar ? "bar" : "line",
      smooth: !isBar,
      symbolSize: 5,
      data: item.values,
    })),
  };
}
</script>

<style scoped>
.agent-artifacts {
  display: flex;
  flex-direction: column;
  gap: var(--ai-gap-card);
}

.agent-artifact {
  min-width: 0;
}

.agent-artifact__head {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.agent-artifact__head-right {
  display: flex;
  flex: none;
  gap: 6px;
  align-items: center;
}

.agent-artifact__head h5 {
  display: flex;
  gap: 6px;
  align-items: center;
  margin: 0;
  font-size: 14px;
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.agent-artifact__head h5 .el-icon {
  font-size: 17px;
  color: var(--el-color-primary);
}

.agent-artifact__head .el-tag--success {
  --el-tag-text-color: color-mix(
    in srgb,
    var(--el-color-success) 47%,
    var(--el-text-color-primary)
  );

  border: none;
  border-radius: 8px;
}

.agent-artifact__head .el-tag .el-icon {
  margin-right: 2px;
  vertical-align: -1px;
}

.agent-metrics {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px;
}
@container (width < 260px) {
  .agent-metrics {
    grid-template-columns: 1fr;
  }
}
@container (width >= 624px) {
  .agent-metrics {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}

.agent-metric {
  --tone: var(--brand-chart-1);

  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 2px 8px;
  align-items: center;
  padding: 10px;
  background: linear-gradient(
    125deg,
    color-mix(in srgb, var(--tone) 3%, var(--el-bg-color)),
    color-mix(in srgb, var(--tone) 9%, var(--el-bg-color))
  );
  border: 1px solid color-mix(in srgb, var(--tone) 12%, transparent);
  border-radius: 10px;
}

.agent-metric:only-child {
  grid-column: 1/-1;
}

.agent-metric:nth-child(4n + 2) {
  --tone: var(--brand-chart-2);
}

.agent-metric:nth-child(4n + 3) {
  --tone: var(--brand-chart-3);
}

.agent-metric:nth-child(4n) {
  --tone: var(--brand-chart-4);
}

.agent-metric__icon {
  font-size: 18px;
  color: var(--tone);
}

.agent-metric__label {
  font-size: var(--ai-font-body);
}

.agent-metric__value,
.agent-metric__meta {
  grid-column: 2;
  overflow-wrap: anywhere;
}

.agent-metric__value {
  font-size: var(--ai-font-metric);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
  line-height: 1.25;
}

.agent-metric__meta,
.agent-metric__value small {
  font-size: 12px;
  font-weight: 400;
  color: var(--el-text-color-regular);
}

.agent-metric__value small {
  margin-left: 5px;
}

.agent-table-scroll {
  overflow-x: auto;
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

.agent-artifact__table {
  width: 100%;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  text-align: left;
  white-space: nowrap;
  border-collapse: collapse;
}

th,
td {
  padding: 6px 8px;
}

th {
  font-weight: 600;
  text-align: inherit;
  background: var(--el-fill-color-light);
}

td {
  border-top: 1px solid var(--el-border-color-lighter);
}

tbody tr:hover {
  background: var(--el-fill-color-lighter);
}

.agent-artifact__list {
  padding: 0;
  margin: 0;
  list-style: none;
}

.agent-artifact__list li {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 4px 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-regular);
}

.agent-artifact__brief section + section {
  margin-top: 10px;
}

.agent-artifact__brief h6 {
  margin: 0 0 4px;
  font-size: var(--ai-font-meta);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-regular);
}

.agent-artifact__brief p {
  margin: 0;
  font-size: var(--ai-font-meta);
  line-height: 1.7;
  color: var(--el-text-color-secondary);
  white-space: pre-wrap;
}

.agent-artifact__nav {
  padding: 0;
  margin: 0;
  list-style: none;
}

.agent-artifact__nav li {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  padding: 10px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.agent-artifact__nav .el-button {
  flex: none;
  gap: 4px;
  border-radius: 6px;
}

.agent-artifacts:has(.is-metric_cards) .agent-artifact__nav .el-button {
  color: color-mix(in srgb, var(--brand-orange) 65%, var(--el-text-color-primary));
  background: var(--brand-orange-soft);
  border-color: transparent;
}

.agent-artifacts:has(.is-metric_cards) .agent-artifact__nav .el-button:hover {
  background: color-mix(in srgb, var(--brand-orange) 18%, transparent);
}

.agent-artifact__nav li + li {
  margin-top: 8px;
}

.nav-icon {
  flex: none;
  width: 32px;
  height: 32px;
  font-size: 17px;
  color: var(--brand-orange);
  background: var(--brand-orange-soft);
  border-radius: 10px;
}

.agent-artifact__nav-main {
  display: flex;
  flex: 1;
  flex-direction: column;
  gap: 2px;
  min-width: 0;
}

.agent-artifact__nav-main strong {
  font-size: var(--ai-font-body);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.agent-artifact__nav-main small {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
  white-space: normal;
}

.agent-artifact__unsupported {
  margin: 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}
</style>
