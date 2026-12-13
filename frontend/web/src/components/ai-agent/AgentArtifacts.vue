<template>
  <div class="agent-artifacts">
    <section
      v-for="artifact in artifacts"
      :key="artifact.artifact_id"
      class="agent-artifact"
      :class="`is-${artifact.type}`"
    >
      <header class="agent-artifact__head">
        <h5>{{ artifact.title }}</h5>
        <div class="agent-artifact__head-right">
          <span v-if="artifact.type === 'brief'" title="复制报告内容">
            <FaCopyButton :text="briefText(artifact)" />
          </span>
          <ElTag size="small" effect="plain" :type="statusType(artifact.status)">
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
          <span class="agent-metric__label">{{ item.label }}</span>
          <strong class="agent-metric__value"
            >{{ item.value }}<small>{{ item.unit }}</small></strong
          >
          <span class="agent-metric__meta">{{
            [item.subject, item.period].filter(Boolean).join(" · ")
          }}</span>
        </div>
      </div>

      <details
        v-else-if="artifact.type === 'table' || artifact.type === 'evidence_list'"
        class="agent-artifact__details"
        :open="!compact && artifact.type === 'table'"
      >
        <summary>
          {{ artifact.type === "table" ? "数据表格" : "查看引用依据" }} ·
          {{ (artifact.data.rows ?? artifact.data.items)?.length }} 条
        </summary>
        <div class="agent-table-scroll">
          <ElTable
            v-if="artifact.type === 'table'"
            :data="artifact.data.rows"
            size="small"
            class="agent-artifact__table"
          >
            <ElTableColumn
              v-for="column in artifact.data.columns"
              :key="column.key"
              :prop="column.key"
              :label="column.label"
              :align="column.align || 'left'"
              min-width="100"
              show-overflow-tooltip
            >
              <template #default="{ row }">{{
                column.key === "status" ? statusLabel(row.status) : row[column.key]
              }}</template>
            </ElTableColumn>
          </ElTable>

          <ElTable v-else :data="artifact.data.items" size="small" class="agent-artifact__table">
            <ElTableColumn prop="metric" label="指标" min-width="140" show-overflow-tooltip />
            <ElTableColumn prop="subject" label="对象" width="110" show-overflow-tooltip />
            <ElTableColumn prop="period" label="期间" width="100" />
            <ElTableColumn prop="value" label="数值" width="110" align="right" />
            <ElTableColumn prop="unit" label="单位" width="70" />
            <ElTableColumn prop="status" label="核验" width="90" align="center"
              ><template #default="{ row }">{{ statusLabel(row.status) }}</template></ElTableColumn
            >
            <ElTableColumn
              prop="evidence_id"
              label="依据编号"
              min-width="135"
              show-overflow-tooltip
            />
          </ElTable>
        </div>
      </details>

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
          <span class="agent-artifact__nav-main">
            <strong>{{ item.title }}</strong>
            <small>{{ [item.subtitle, item.path].filter(Boolean).join(" · ") }}</small>
          </span>
          <ElButton size="small" type="primary" plain @click="openPage(item.path)"> 打开 </ElButton>
        </li>
      </ul>

      <!-- 未知类型只降级这一张卡片，不影响同一条回答里的其他产物。 -->
      <p v-else class="agent-artifact__unsupported">
        暂不支持展示该产物类型（{{ artifact.type }}），请查看上方回答正文。
      </p>

      <p v-if="artifactSource(artifact)" class="agent-artifact__source">
        {{ artifactSource(artifact) }}
      </p>
    </section>
  </div>
</template>

<script setup lang="ts">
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
function openPage(path: string) {
  if (!path.startsWith("/")) return;
  void router.push(path);
}

/** 简报正文复制：只拼标题与段落，数字保持后端原文。 */
function briefText(artifact: AgentArtifact) {
  return (artifact.data.sections ?? [])
    .map((section: { title: string; content: string }) => `## ${section.title}\n${section.content}`)
    .join("\n\n");
}

/** 产物来源：证据条数与规则/数据版本，便于回溯到证据册。 */
function artifactSource(artifact: AgentArtifact) {
  const parts: string[] = [];
  if (artifact.evidence_ids?.length) parts.push(`依据 ${artifact.evidence_ids.length} 条证据`);
  if (artifact.version && Object.keys(artifact.version).length) {
    parts.push(
      Object.entries(artifact.version)
        .map(([key, value]) => `${key} ${value}`)
        .join(" · ")
    );
  }
  return parts.join(" · ");
}

const STATUS_LABEL: Record<string, string> = {
  verified: "已核验",
  partial: "部分核验",
  insufficient: "证据不足",
};

function statusLabel(status?: string) {
  return STATUS_LABEL[status || ""] || "证据";
}

function statusType(status?: string) {
  return status === "verified" ? "success" : status === "partial" ? "warning" : "info";
}

function isChart(artifact: AgentArtifact) {
  return artifact.type === "line_chart" || artifact.type === "bar_chart";
}

function severityLabel(severity?: string) {
  return (
    ({ block: "阻断", warn: "警告", info: "提示" } as Record<string, string>)[severity || ""] ||
    "提示"
  );
}

function severityType(severity?: string) {
  return severity === "block" ? "danger" : severity === "warn" ? "warning" : "info";
}

/** 只做坐标装配：数值与分类全部由后端给定，前端不参与计算。 */
function chartOptions(artifact: AgentArtifact): EChartsOption {
  const categories: string[] = artifact.data.categories ?? [];
  const series: { name: string; values: number[] }[] = artifact.data.series ?? [];
  const isBar = artifact.type === "bar_chart";
  return {
    animation: false,
    grid: { left: 8, right: 16, top: series.length > 1 ? 36 : 20, bottom: 8, containLabel: true },
    tooltip: { trigger: "axis", renderMode: "richText" },
    legend: { show: series.length > 1, top: 0, itemHeight: 8, textStyle: { fontSize: 11 } },
    xAxis: {
      type: "category",
      data: categories,
      boundaryGap: isBar,
      axisLabel: { hideOverlap: true, fontSize: 11 },
    },
    yAxis: { type: "value", axisLabel: { fontSize: 11 } },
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

.agent-artifact__details > summary {
  padding: 2px 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-regular);
  cursor: pointer;
}

.agent-artifact {
  min-width: 0;
  padding: var(--ai-pad-card);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: var(--ai-radius-card);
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

.agent-artifact__source {
  margin: 8px 0 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-placeholder);
  text-align: right;
}

.agent-artifact__head h5 {
  margin: 0;
  font-size: var(--ai-font-title);
  font-weight: var(--font-weight-semibold);
  color: var(--el-text-color-primary);
}

.agent-metrics {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--ai-gap-card);
}

/* 与 AgentResultRenderer 同一口径：按结果容器宽度 1 / 2 / 4 列。 */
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
  background: var(--el-fill-color-lighter);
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

/* 宽表局部横向滚动，避免把对话容器撑开。 */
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
  padding: 8px 0;
}

.agent-artifact__nav li + li {
  border-top: 1px dashed var(--el-border-color-lighter);
}

.agent-artifact__nav-main {
  display: flex;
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
  white-space: nowrap;
}

.agent-artifact__unsupported {
  margin: 0;
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}
</style>
