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
        <ElTag size="small" effect="plain" :type="statusType(artifact.status)">
          {{ statusLabel(artifact.status) }}
        </ElTag>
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

      <ElTable
        v-else-if="artifact.type === 'table'"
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
        />
      </ElTable>

      <ElTable
        v-else-if="artifact.type === 'evidence_list'"
        :data="artifact.data.items"
        size="small"
        class="agent-artifact__table"
      >
        <ElTableColumn prop="metric" label="指标" min-width="140" show-overflow-tooltip />
        <ElTableColumn prop="subject" label="对象" width="110" show-overflow-tooltip />
        <ElTableColumn prop="period" label="期间" width="100" />
        <ElTableColumn prop="value" label="数值" width="110" align="right" />
        <ElTableColumn prop="unit" label="单位" width="70" />
        <ElTableColumn prop="status" label="核验" width="90" align="center" />
      </ElTable>

      <FaECharts
        v-else-if="isChart(artifact)"
        :options="chartOptions(artifact)"
        height="220px"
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
    </section>
  </div>
</template>

<script setup lang="ts">
import { useRouter } from "vue-router";
import type { EChartsOption } from "@/plugins/echarts";
import FaECharts from "@/components/charts/fa-echarts/index.vue";
import type { AgentArtifact } from "@/api/module_ai/agent";

withDefaults(defineProps<{ artifacts?: AgentArtifact[] }>(), {
  artifacts: () => [],
});

const router = useRouter();

/** 跳转动作只消费后端下发的站内路径，前端不拼路由、不判断权限。 */
function openPage(path: string) {
  if (!path.startsWith("/")) return;
  void router.push(path);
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
  gap: 12px;
}

.agent-artifact {
  padding: 12px 14px;
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.agent-artifact__head {
  display: flex;
  gap: 12px;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 10px;
}

.agent-artifact__head h5 {
  margin: 0;
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.agent-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(130px, 1fr));
  gap: 10px;
}

.agent-metric {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 10px 12px;
  background: var(--el-fill-color-lighter);
  border-radius: 8px;
}

.agent-metric__label {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}

.agent-metric__value {
  font-size: 20px;
  font-weight: 650;
  color: var(--el-text-color-primary);
}

.agent-metric__value small {
  margin-left: 4px;
  font-size: 11px;
  font-weight: 400;
  color: var(--el-text-color-secondary);
}

.agent-metric__meta {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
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
  font-size: 12px;
  color: var(--el-text-color-regular);
}

.agent-artifact__brief section + section {
  margin-top: 10px;
}

.agent-artifact__brief h6 {
  margin: 0 0 4px;
  font-size: 12px;
  font-weight: 600;
  color: var(--el-text-color-regular);
}

.agent-artifact__brief p {
  margin: 0;
  font-size: 12px;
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
  font-size: 13px;
  font-weight: 600;
  color: var(--el-text-color-primary);
}

.agent-artifact__nav-main small {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: 11px;
  color: var(--el-text-color-secondary);
  white-space: nowrap;
}
</style>
