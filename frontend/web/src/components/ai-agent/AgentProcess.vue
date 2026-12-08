<template>
  <details v-if="steps.length" class="agent-process" :open="open">
    <summary>
      <span class="ap-dot" :class="running ? 'is-running' : 'is-done'" aria-hidden="true" />
      <span class="ap-summary">{{ summary }}</span>
      <span class="ap-toggle">{{ open ? "收起" : "查看分析过程" }}</span>
    </summary>
    <ol class="ap-list" aria-label="分析过程">
      <li v-for="step in visible" :key="stepKey(step)" class="ap-item" :class="`is-${step.status}`">
        <span class="ap-icon" aria-hidden="true">{{ symbols[step.status || ""] || "·" }}</span>
        <span class="ap-body">
          <span class="ap-line">
            <span class="ap-label">{{ label(step) }}</span>
            <span class="ap-meta">{{ meta(step) }}</span>
          </span>
          <span v-if="detail(step)" class="ap-detail">{{ detail(step) }}</span>
        </span>
      </li>
    </ol>
    <p v-if="hiddenCount > 0" class="ap-more">
      另有 {{ hiddenCount }} 个已完成步骤，完成后可查看完整记录。
    </p>
  </details>
</template>
<script setup lang="ts">
import { computed, ref, watch } from "vue";
import type { AgentTraceStep } from "@/api/module_ai/agent";

const props = withDefaults(
  defineProps<{
    steps: AgentTraceStep[];
    running?: boolean;
    /** 运行中只显示最近的关键步骤，避免长流程把窗口撑满。 */
    limit?: number;
  }>(),
  { running: false, limit: 6 }
);
// 运行中默认展开，完成后默认折叠；用户手动展开/收起后不被状态变化打断。
const open = ref(props.running);
watch(
  () => props.running,
  (value) => {
    open.value = value;
  }
);
const symbols: Record<string, string> = {
  pending: "·",
  running: "▶",
  completed: "✓",
  failed: "!",
  skipped: "–",
  cancelled: "×",
};
const completedCount = computed(
  () => props.steps.filter((step) => step.status === "completed").length
);
const current = computed(
  () => props.steps.find((step) => step.status === "running") ?? props.steps.at(-1)
);
const summary = computed(() => {
  if (props.running) return current.value ? `正在${label(current.value)}…` : "正在分析…";
  return `已完成 ${completedCount.value} 步分析`;
});
const visible = computed(() =>
  props.running && props.steps.length > props.limit ? props.steps.slice(-props.limit) : props.steps
);
const hiddenCount = computed(() => props.steps.length - visible.value.length);
const STATUS_LABELS: Record<string, string> = {
  pending: "等待",
  running: "进行中",
  completed: "完成",
  failed: "失败",
  skipped: "已跳过",
  cancelled: "已取消",
};
function stepKey(step: AgentTraceStep) {
  return `${step.type}:${step.step_id || ""}:${step.tool || ""}:${step.node || ""}`;
}
/** 步骤名称优先用节点名，其次工具名，最后退回步骤标识。 */
function label(step: AgentTraceStep) {
  return step.node || step.tool || step.step_id || "步骤";
}
/** 智能体、状态与原因同时展示：用户能区分哪一步由哪个专业智能体执行、失败还是被跳过。 */
function meta(step: AgentTraceStep) {
  const parts = [
    step.domain || step.agent,
    STATUS_LABELS[step.status || ""],
    step.error_type,
  ].filter(Boolean);
  if (parts.length) return parts.join(" · ");
  return step.duration_ms == null ? "" : `${(step.duration_ms / 1000).toFixed(1)}s`;
}
/** 展开后的执行细节：真实工具名与错误原因，均来自后端事件。 */
function detail(step: AgentTraceStep) {
  const values = [step.tool, step.error].filter(Boolean);
  const unique = [...new Set(values)];
  return unique.join(" · ");
}
</script>
<style scoped>
.agent-process {
  padding: 8px 10px;
  margin: 0 0 10px;
  font-size: var(--font-size-caption, 12px);
  line-height: 1.5;
  color: var(--el-text-color-secondary);
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 8px;
}

summary {
  display: flex;
  gap: 6px;
  align-items: center;
  cursor: pointer;
  list-style: none;
}

summary::-webkit-details-marker {
  display: none;
}

.ap-summary {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

.ap-toggle {
  flex-shrink: 0;
  color: var(--brand-orange, var(--el-color-primary));
}

.ap-dot {
  flex-shrink: 0;
  width: 6px;
  height: 6px;
  background: var(--el-text-color-placeholder);
  border-radius: 50%;
}

.ap-dot.is-running {
  background: var(--brand-orange, var(--el-color-primary));
  animation: ap-pulse 1.2s ease-in-out infinite;
}

.ap-dot.is-done {
  background: var(--el-color-success);
}

.ap-list {
  display: flex;
  flex-direction: column;
  gap: 4px;
  padding: 8px 0 0;
  margin: 0;
  list-style: none;
}

.ap-item {
  display: flex;
  gap: 6px;
  align-items: baseline;
}

.ap-body {
  display: flex;
  flex: 1;
  flex-direction: column;
  min-width: 0;
}

.ap-line {
  display: flex;
  gap: 6px;
  align-items: baseline;
}

.ap-detail {
  overflow: hidden;
  text-overflow: ellipsis;
  font-size: var(--font-size-caption, 12px);
  color: var(--el-text-color-placeholder);
  white-space: nowrap;
}

.ap-icon {
  flex-shrink: 0;
  width: 12px;
  text-align: center;
}

.ap-item.is-completed .ap-icon {
  color: var(--el-color-success);
}

.ap-item.is-running .ap-icon {
  color: var(--brand-orange, var(--el-color-primary));
}

.ap-item.is-failed .ap-icon {
  color: var(--el-color-danger);
}

.ap-label {
  flex: 1;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

.ap-meta {
  flex-shrink: 0;
  font-variant-numeric: tabular-nums;
}

.ap-more {
  margin: 6px 0 0;
}

@keyframes ap-pulse {
  50% {
    opacity: 0.35;
  }
}

@media (prefers-reduced-motion: reduce) {
  .ap-dot.is-running {
    animation: none;
  }
}
</style>
