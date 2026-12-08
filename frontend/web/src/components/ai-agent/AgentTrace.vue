<template>
  <section v-if="hasContent" class="agent-trace">
    <div v-if="pending" class="agent-trace__live">
      <span class="agent-trace__dot" />
      <span>{{ liveLabel }}</span>
      <span v-if="elapsed">{{ elapsed }}</span>
    </div>
    <details class="agent-trace__details" :open="pending && steps.length > 0">
      <summary>
        <span>执行过程</span>
        <span class="agent-trace__meta">{{ summary }}</span>
      </summary>
      <div v-if="intent" class="agent-trace__row">
        <span class="agent-trace__key">意图</span>
        <span>{{ intentLabel }}</span>
      </div>
      <ol v-if="steps.length" class="agent-trace__steps">
        <li v-for="step in steps" :key="`${step.type}-${step.step_id}-${step.tool}`">
          <ElTag size="small" effect="plain" :type="statusTag(step.status)">{{
            statusLabel(step.status)
          }}</ElTag>
          <span v-if="step.domain || step.agent" class="agent-trace__agent">{{
            step.domain || step.agent
          }}</span>
          <span class="agent-trace__step-name">{{ step.node || step.tool || step.step_id }}</span>
          <span v-if="step.duration_ms !== undefined" class="agent-trace__duration"
            >{{ step.duration_ms }} ms</span
          >
          <span v-if="step.error_type" class="agent-trace__error">{{ step.error_type }}</span>
        </li>
      </ol>
      <div v-if="verification.length" class="agent-trace__row">
        <span class="agent-trace__key">证据</span>
        <span>{{ verificationSummary }}</span>
      </div>
      <div v-if="trace?.error" class="agent-trace__row agent-trace__error">
        <span class="agent-trace__key">异常</span>
        <span>{{ trace.error }}</span>
      </div>
    </details>
  </section>
</template>

<script setup lang="ts">
import { computed } from "vue";
import type { AgentChatMessage } from "@stores";
import type { AgentTraceStep } from "@/api/module_ai/agent";

const props = defineProps<{ message: AgentChatMessage }>();

const steps = computed<AgentTraceStep[]>(() => props.message.steps ?? []);
const trace = computed(() => props.message.trace ?? null);
const intent = computed(() => trace.value?.intent ?? null);
const verification = computed(() => props.message.verification ?? []);
const pending = computed(() => !!props.message.pending);
const elapsed = computed(() => {
  const duration = trace.value?.duration_ms;
  return typeof duration === "number" ? `${(duration / 1000).toFixed(1)} s` : "";
});
const hasContent = computed(
  () =>
    pending.value ||
    steps.value.length > 0 ||
    !!intent.value ||
    verification.value.length > 0 ||
    !!trace.value
);
const STAGE_LABEL: Record<string, string> = {
  intent: "正在识别意图",
  plan: "正在制定计划",
  execute: "正在查询业务数据",
  verify: "正在核验证据",
  synthesize: "正在组织回答",
};
const liveLabel = computed(() => {
  // 阶段事件来自服务端真实执行进度，优先于步骤推断。
  const stage = [...(props.message.stages ?? [])]
    .reverse()
    .find((item) => item.status === "running");
  if (stage) return STAGE_LABEL[stage.stage] ?? "正在分析";
  const running = [...steps.value].reverse().find((step) => step.status === "running");
  return running?.node || running?.tool || "正在分析";
});
const summary = computed(() => {
  const parts: string[] = [];
  if (trace.value?.model) parts.push(trace.value.model);
  if (typeof trace.value?.duration_ms === "number")
    parts.push(`${(trace.value.duration_ms / 1000).toFixed(1)} s`);
  if (typeof trace.value?.token_usage?.total_tokens === "number")
    parts.push(`${trace.value.token_usage.total_tokens} tokens`);
  return parts.join(" · ");
});
const intentLabel = computed(() => {
  const value = intent.value ?? {};
  const kind = value.intent ? String(value.intent) : "";
  const goals = Array.isArray(value.business_goals) ? value.business_goals.join("、") : "";
  return [kind, goals].filter(Boolean).join(" · ") || "已识别";
});
const verificationSummary = computed(() => {
  const values = verification.value
    .map((item: { verification_status?: string }) => item.verification_status)
    .filter((value): value is string => Boolean(value));
  const verified = values.filter((value: string) => value === "verified").length;
  return `${verified} / ${values.length} 项已核验`;
});
function statusLabel(status?: string) {
  return (
    (
      {
        running: "进行中",
        completed: "完成",
        failed: "失败",
        skipped: "跳过",
        pending: "等待",
      } as Record<string, string>
    )[status ?? ""] ??
    status ??
    "等待"
  );
}
function statusTag(status?: string) {
  if (status === "completed") return "success";
  if (status === "failed") return "danger";
  if (status === "running") return "primary";
  return "info";
}
</script>

<style scoped>
.agent-trace {
  margin-bottom: 8px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.agent-trace__live {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 6px 10px;
  margin-bottom: 6px;
  color: var(--el-text-color-primary);
  background: var(--el-fill-color-light);
  border-radius: 8px;
}

.agent-trace__dot {
  width: 6px;
  height: 6px;
  background: var(--el-color-primary);
  border-radius: 50%;
  animation: agent-pulse 1.2s ease-in-out infinite;
}

@keyframes agent-pulse {
  0%,
  100% {
    opacity: 0.35;
    transform: scale(0.8);
  }

  50% {
    opacity: 1;
    transform: scale(1.15);
  }
}

.agent-trace__details > summary {
  display: flex;
  gap: 8px;
  align-items: baseline;
  cursor: pointer;
  list-style: none;
}

.agent-trace__details > summary::-webkit-details-marker {
  display: none;
}

.agent-trace__details > summary::before {
  content: "▸";
  transition: transform 0.15s ease;
}

.agent-trace__details[open] > summary::before {
  transform: rotate(90deg);
}

.agent-trace__meta {
  font-size: 11px;
  color: var(--el-text-color-placeholder);
}

.agent-trace__row {
  display: flex;
  gap: 8px;
  padding: 4px 0;
}

.agent-trace__key {
  flex: none;
  width: 44px;
  color: var(--el-text-color-placeholder);
}

.agent-trace__steps {
  padding: 4px 0 4px 18px;
  margin: 0;
  list-style: decimal;
}

.agent-trace__steps li {
  display: flex;
  gap: 8px;
  align-items: center;
  padding: 2px 0;
}

.agent-trace__step-name {
  overflow: hidden;
  text-overflow: ellipsis;
  color: var(--el-text-color-regular);
  white-space: nowrap;
}

.agent-trace__agent {
  flex: none;
  padding: 0 5px;
  color: var(--brand-orange, var(--el-color-primary));
  background: color-mix(in srgb, var(--brand-orange, var(--el-color-primary)) 10%, transparent);
  border-radius: 4px;
}

.agent-trace__duration {
  margin-left: auto;
  font-variant-numeric: tabular-nums;
  color: var(--el-text-color-placeholder);
}

.agent-trace__error {
  color: var(--el-color-danger);
}
</style>
