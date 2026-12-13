<template>
  <header class="agent-byline" role="status">
    <slot name="avatar" />
    <strong>AI {{ agentName(identity.primary) }}</strong>
    <ElIcon
      v-if="!pending && status.endsWith('完成') && status !== '部分完成' && status !== '未完成'"
      color="var(--el-color-success)"
      ><Check
    /></ElIcon>
    <span :class="{ 'agent-trace__live': pending }"
      >{{ pending ? liveLabel : status }}<template v-if="elapsed"> · {{ elapsed }}</template></span
    >
    <span v-if="!pending && resultKind" class="agent-byline__kind" :class="'is-' + resultKind">
      {{ $t("agentResult." + resultKind) }}
    </span>
  </header>
  <slot :body="body" />
  <div class="agent-output">
    <slot name="result" />
    <section v-if="hasContent" class="agent-trace">
      <details class="agent-trace__details">
        <summary>执行详情（Trace）</summary>
        <ol v-if="timeline.length" class="agent-trace__steps" aria-label="执行过程">
          <li v-for="row in timeline" :key="row.key" :class="'is-' + row.status">
            <span>{{ row.label }}</span>
            <span class="agent-trace__meta"
              >{{ statusLabel(row.status) }}{{ row.detail ? " · " + row.detail : "" }}</span
            >
          </li>
        </ol>
        <div v-if="intent && !message.stages?.length" class="agent-trace__row">
          <span class="agent-trace__key">意图</span>
          <span>{{ intentLabel }}</span>
        </div>
        <div v-if="tasks.length" class="agent-trace__row">
          <span class="agent-trace__key">分工</span>
          <span class="agent-trace__tasks">
            <span
              v-for="task in tasks"
              :key="task.task_id"
              class="agent-trace__task"
              :class="`is-${task.status}`"
            >
              {{ task.title || agentName(task.agent) }}
              <span class="agent-trace__task-meta">
                {{ statusLabel(task.status) }} · {{ task.step_ids.length }} 步
                <template v-if="task.evidence_count"> · 证据 {{ task.evidence_count }} 项</template>
                <template v-if="task.duration_ms"> · {{ seconds(task.duration_ms) }}</template>
                <template v-if="task.dependencies.length">
                  · 等待 {{ task.dependencies.map(dependencyLabel).join("、") }}
                </template>
              </span>
            </span>
          </span>
        </div>
        <div v-if="identity.multi && participants.length" class="agent-trace__row">
          <span class="agent-trace__key">参与</span>
          <span class="agent-trace__participants">
            <span v-for="item in participants" :key="item.agent" class="agent-trace__participant">
              <AgentAvatar :agent="item.agent" :size="30" />
              {{ item.name }}
            </span>
          </span>
        </div>
        <div v-if="skills.length" class="agent-trace__row">
          <span class="agent-trace__key">技能</span>
          <span>{{ skills.map((item) => `${item.name} v${item.version}`).join("、") }}</span>
        </div>
        <div v-if="memory?.injected" class="agent-trace__row">
          <span class="agent-trace__key">记忆</span>
          <span>{{ memorySummary }}</span>
        </div>
        <div v-if="evidence.length || knowledge.length" class="agent-trace__row">
          <span class="agent-trace__key">来源</span>
          <span>{{ sourceSummary }}</span>
        </div>
        <div v-if="verification.length" class="agent-trace__row">
          <span class="agent-trace__key">证据</span>
          <span>{{ verificationSummary }}</span>
        </div>
        <details v-if="hasAdvanced" class="agent-trace__details agent-trace__advanced">
          <summary>
            <span>高级详情</span>
            <span class="agent-trace__meta">执行等级、模型调用与预算</span>
          </summary>
          <div v-if="level" class="agent-trace__row">
            <span class="agent-trace__key">等级</span>
            <span>{{ level }} · {{ LEVEL_LABEL[level] }}</span>
          </div>
          <div v-if="planModeLabel" class="agent-trace__row">
            <span class="agent-trace__key">规划</span>
            <span>{{ planModeLabel }}</span>
          </div>
          <div v-if="trace?.model" class="agent-trace__row">
            <span class="agent-trace__key">模型</span>
            <span>{{ trace.model }}</span>
          </div>
          <div v-if="trace?.model_route" class="agent-trace__row">
            <span class="agent-trace__key">{{ $t("modelRouting.route") }}</span>
            <span>{{ $t(`modelRouting.reasons.${trace.model_route}`) }}</span>
          </div>
          <div v-for="(call, index) in trace?.model_calls" :key="index" class="agent-trace__row">
            <span class="agent-trace__key">{{ $t(`modelRouting.purposes.${call.purpose}`) }}</span>
            <span>
              {{ call.model }} · {{ $t(`modelRouting.reasons.${call.route_reason}`) }} ·
              {{ $t(`modelRouting.sources.${call.source}`) }} · {{ call.duration_ms }} ms ·
              {{
                call.total_tokens === null
                  ? $t("modelRouting.tokensUnknown")
                  : `${call.total_tokens} Token`
              }}
              <template v-if="call.error"> · 调用失败</template>
              <template v-if="call.fallback_reason">
                · {{ $t("modelRouting.fallbackReason", { reason: call.fallback_reason }) }}
              </template>
            </span>
          </div>
          <div v-if="modelCalls || toolCalls" class="agent-trace__row">
            <span class="agent-trace__key">调用</span>
            <span>模型 {{ modelCalls }} 次 · 工具 {{ toolCalls }} 次</span>
          </div>
          <div v-if="tokens" class="agent-trace__row">
            <span class="agent-trace__key">Token</span>
            <span>{{ tokens }}</span>
          </div>
          <div v-if="trace?.duration_ms !== undefined" class="agent-trace__row">
            <span class="agent-trace__key">耗时</span>
            <span>{{ seconds(trace.duration_ms) }}</span>
          </div>
          <div v-if="budgetSummary" class="agent-trace__row">
            <span class="agent-trace__key">预算</span>
            <span>{{ budgetSummary }}</span>
          </div>
          <div v-if="trace?.deduped_steps" class="agent-trace__row">
            <span class="agent-trace__key">去重</span>
            <span>{{ trace.deduped_steps }} 个只读步骤复用了已有结果</span>
          </div>
          <div v-if="evidence.length || artifacts.length" class="agent-trace__row">
            <span class="agent-trace__key">产物</span>
            <span>证据 {{ evidence.length }} 项 · 结构化产物 {{ artifacts.length }} 个</span>
          </div>
          <div v-if="memoryDetail" class="agent-trace__row">
            <span class="agent-trace__key">记忆</span>
            <span>{{ memoryDetail }}</span>
          </div>
        </details>
      </details>
      <div v-for="label in riskLabels" :key="label" class="agent-trace__warn">{{ label }}</div>
    </section>
  </div>
</template>

<script setup lang="ts">
import { Check } from "@element-plus/icons-vue";
import { computed } from "vue";
import type { AgentChatMessage } from "@stores";
import type { AgentBudget, AgentTraceStep } from "@/api/module_ai/agent";
import AgentAvatar from "./AgentAvatar.vue";
import { resolveRunIdentity, runStatusWord } from "./identity";
import { AGENT_BRANDS, agentName } from "./scenes";

import { answerText } from "./answerText";

const props = defineProps<{ message: AgentChatMessage; focusArtifacts?: boolean }>();
const body = computed(() => answerText(props.message, props.focusArtifacts));

const steps = computed<AgentTraceStep[]>(() => props.message.steps ?? []);
const trace = computed(() => props.message.trace ?? null);
const intent = computed(() => trace.value?.intent ?? null);
const verification = computed(() => props.message.verification ?? []);
const evidence = computed(() => props.message.evidence ?? []);
const knowledge = computed(() => props.message.knowledge ?? []);
const artifacts = computed(() => props.message.artifacts ?? []);
// 结果类型只标注主产物。混合回答中的附带导航不覆盖指标摘要。
const resultKind = computed(() => {
  const primary =
    artifacts.value.find((a) => a.type !== "evidence_list" && a.type !== "navigation") ??
    artifacts.value.find((a) => a.type === "navigation");
  if (primary?.type === "line_chart" || primary?.type === "bar_chart") return "chart";
  if (primary?.type === "navigation" || primary?.type === "table") return primary.type;
  return undefined;
});
const tasks = computed(() => props.message.tasks ?? []);
const skills = computed(() => trace.value?.skills ?? []);
const memory = computed(() => props.message.memory ?? trace.value?.memory ?? null);
const level = computed(() => trace.value?.execution_level ?? "");
const memorySummary = computed(() => {
  const value = memory.value;
  if (!value?.injected) return "";
  const scopeLabel: Record<string, string> = { personal: "个人", dept: "部门", org: "组织" };
  const names = (value.items ?? [])
    .map((item) => `${item.title}（${scopeLabel[item.scope] ?? item.scope}）`)
    .join("、");
  // 注入是进入上下文，引用是回答正文真的用到；两者分开显示，不虚报使用量。
  const cited = value.cited ?? 0;
  const usage = cited
    ? `注入 ${value.injected} 条，回答引用 ${cited} 条`
    : `注入 ${value.injected} 条`;
  return `${usage}：${names}`;
});
const pending = computed(() => !!props.message.pending);
const elapsed = computed(() => {
  const duration = trace.value?.duration_ms;
  return typeof duration === "number" ? seconds(duration) : "";
});
const hasContent = computed(
  () =>
    pending.value ||
    !!props.message.stages?.length ||
    steps.value.length > 0 ||
    tasks.value.length > 0 ||
    !!intent.value ||
    verification.value.length > 0 ||
    !!trace.value
);

const LEVEL_LABEL: Record<string, string> = {
  L0: "规则快路径",
  L1: "单智能体",
  L2: "跨域协作",
  L3: "复杂任务",
};
const PLAN_MODE_LABEL: Record<string, string> = {
  fast: "按意图快速生成",
  model: "模型规划",
  fallback: "结构化失败后回退到意图工具",
  provider: "业务提供器",
  none: "无需执行计划",
};
const GROUNDING_LABEL: Record<string, string> = {
  deterministic: "确定性规则回答",
  evidence: "按证据原文回答",
  fallback: "数值未通过核验，已回退为证据原文",
  fallback_error: "回答模型异常，已降级为证据原文",
};

const identity = computed(() =>
  resolveRunIdentity({
    agents: trace.value?.agents,
    tasks: tasks.value,
    steps: steps.value,
  })
);
const participants = computed(() =>
  identity.value.participants.map((agent) => ({ agent, name: AGENT_BRANDS[agent].name }))
);
const status = computed(() =>
  runStatusWord(identity.value, {
    pending: props.message.pending,
    stopped: props.message.stopped,
    error: props.message.error,
    grounding: trace.value?.grounding,
    hasSteps: steps.value.length > 0,
    taskStatuses: tasks.value.map((item) => item.status),
    stepStatuses: steps.value.map((item) => item.status),
  })
);
const riskLabels = computed<string[]>(() => {
  const labels: string[] = [];
  const grounding = trace.value?.grounding ?? "";
  if (grounding === "fallback" || grounding === "fallback_error") {
    labels.push(GROUNDING_LABEL[grounding] ?? grounding);
  }
  const insufficient = verification.value.filter((item) =>
    ["insufficient", "failed", "conflicting"].includes(String(item.verification_status ?? ""))
  ).length;
  if (insufficient) labels.push(`证据不足或不一致 ${insufficient} 项`);

  return labels;
});
const sourceSummary = computed(() => {
  const parts: string[] = [];
  if (evidence.value.length) parts.push(`核验证据 ${evidence.value.length} 项`);
  if (knowledge.value.length) parts.push(`知识来源 ${knowledge.value.length} 篇`);
  return parts.join(" · ");
});

const budget = computed<AgentBudget | null>(
  () => props.message.budget ?? trace.value?.budget ?? null
);
const used = computed<Record<string, number>>(() => {
  const value = budget.value;
  if (!value) return {};
  return value.used && typeof value.used === "object"
    ? value.used
    : (value as Record<string, number>);
});
const modelCalls = computed(() =>
  Number(used.value.models ?? trace.value?.budget_usage?.models ?? 0)
);
const toolCalls = computed(() => Number(used.value.tools ?? trace.value?.budget_usage?.tools ?? 0));
const tokens = computed(() =>
  Number(trace.value?.token_usage?.total_tokens ?? used.value.tokens ?? 0)
);
const planModeLabel = computed(() => {
  const mode = trace.value?.plan_mode ?? "";
  return PLAN_MODE_LABEL[mode] ?? "";
});
const budgetSummary = computed(() => {
  const value = budget.value;
  if (!value) return "";
  const limits: string[] = [];
  const pairs: Array<[string, string]> = [
    ["models", "模型"],
    ["tools", "工具"],
    ["tokens", "Token"],
  ];
  for (const [key, label] of pairs) {
    const max = Number((value as Record<string, unknown>)[`max_${key}`] ?? 0);
    if (!max) continue;
    limits.push(`${label} ${used.value[key] ?? 0}/${max}`);
  }
  const secondsLimit = Number(value.max_seconds ?? 0);
  // 用时在「耗时」行单独展示；预算行只说明上限，避免把未计量的秒数写成 0。
  if (secondsLimit) limits.push(`时长上限 ${secondsLimit}s`);
  return limits.join(" · ");
});
const memoryDetail = computed(() => {
  const value = memory.value;
  if (!value || !value.retrieved) return "";
  const parts = [
    `检索 ${value.retrieved}`,
    `命中 ${value.matched ?? 0}`,
    `注入 ${value.injected}`,
    `过滤 ${value.filtered}`,
    `来源失效 ${value.source_invalid ?? 0}`,
    `引用 ${value.cited ?? 0}`,
  ];
  if (value.tokens) parts.push(`${value.tokens} tokens`);
  parts.push(value.vector_used ? "向量检索" : "关键词检索");
  return parts.join(" · ");
});
const hasAdvanced = computed(
  () =>
    !!level.value ||
    !!planModeLabel.value ||
    !!trace.value?.model ||
    modelCalls.value > 0 ||
    toolCalls.value > 0 ||
    tokens.value > 0 ||
    !!budgetSummary.value ||
    !!trace.value?.deduped_steps ||
    evidence.value.length + artifacts.value.length > 0 ||
    !!memoryDetail.value
);

const STAGE_LABEL: Record<string, string> = {
  intent: "识别意图",
  plan: "制定计划",
  execute: "执行任务",
  verify: "核验证据",
  synthesize: "生成回答",
};
function toolSummary(step: AgentTraceStep, counts?: Record<string, number>) {
  if (step.status === "failed") return "未取得有效结果";
  if (step.empty) return "未查到记录";
  const count = step.step_id && counts?.[step.step_id];
  if (count) return "取得 " + count + " 项依据";
  return step.tool && step.status === "completed" && step.empty === false ? "已返回结果" : "";
}
const timeline = computed(() => {
  const stages = props.message.stages ?? [];
  const counts = stages.find((item) => item.stage === "execute")?.evidence_counts;
  const rows = stages.map((stage) => ({
    key: stage.stage as string,
    status: stage.status as string,
    label: STAGE_LABEL[stage.stage] || stage.stage,
    detail:
      stage.stage === "intent" && intent.value
        ? intentLabel.value
        : stage.stage === "plan" && props.message.plan?.length
          ? props.message.plan.length + " 步"
          : "",
  }));
  const tools = steps.value
    .filter((step) => step.tool || !rows.some((row) => row.key === step.step_id))
    .map((step) => ({
      key: "step-" + step.step_id + "-" + step.tool,
      status: step.status || "",
      label: [step.domain, step.node || step.tool || step.step_id].filter(Boolean).join(" · "),
      detail: [step.duration_ms != null ? step.duration_ms + " ms" : "", toolSummary(step, counts)]
        .filter(Boolean)
        .join(" · "),
    }));
  const after = rows.findIndex((row) => row.key === "verify" || row.key === "synthesize");
  rows.splice(after < 0 ? rows.length : after, 0, ...tools);
  return rows;
});
const liveLabel = computed(() => {
  const task = tasks.value.find((item) => item.status === "running");
  if (task) return (task.title || agentName(task.agent)) + "正在执行";
  // 规则快路径没有子任务事件：按执行步骤的真实归属显示业务助手。
  if (
    identity.value.primary !== "manager" &&
    steps.value.some((step) => step.status === "running")
  ) {
    return `${AGENT_BRANDS[identity.value.primary].name}正在执行`;
  }
  const active = [...timeline.value].reverse().find((row) => row.status === "running");
  return active ? "正在" + active.label : props.message.accepted ? "已受理" : "等待响应";
});
const intentLabel = computed(() => {
  const value = intent.value ?? {};
  const kind = value.intent ? String(value.intent) : "";
  const labels: Record<string, string> = {
    general: "通用问答",
    clarify: "需要补充信息",
    execute: "业务查询",
    knowledge: "知识检索",
    mixed: "综合查询",
  };
  return labels[kind] || "已识别";
});
const verificationSummary = computed(() => {
  const values = verification.value
    .map((item: { verification_status?: string }) => item.verification_status)
    .filter((value): value is string => Boolean(value));
  const verified = values.filter((value: string) => value === "verified").length;
  return `${verified} / ${values.length} 项已核验`;
});
function seconds(duration: number) {
  return duration < 1000 ? duration + " ms" : `${(duration / 1000).toFixed(1)}s`;
}
/** 依赖展示用子任务标题，不暴露内部任务标识。 */
function dependencyLabel(taskId: string) {
  const task = tasks.value.find((item) => item.task_id === taskId);
  return task?.title || agentName(task?.agent) || taskId;
}
function statusLabel(status?: string) {
  if (!pending.value && status === "running") return props.message.stopped ? "已停止" : "未完成";
  return (
    (
      {
        running: "进行中",
        completed: "完成",
        partial: "部分完成",
        failed: "失败",
        skipped: "跳过",
        pending: "等待",
        cancelled: "已取消",
      } as Record<string, string>
    )[status ?? ""] ??
    status ??
    "等待"
  );
}
</script>

<style scoped>
.agent-output {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
}

.agent-output:not(:has(> *)) {
  display: none;
}

.agent-output:has(.agent-artifact:not(.is-navigation, .is-evidence_list)) {
  padding: var(--ai-pad-card);
  background: var(--el-bg-color);
  border: 1px solid var(--el-border-color-light);
  border-radius: var(--ai-radius-card);
}

.agent-trace__live {
  color: var(--el-color-primary);
}

.agent-byline {
  display: flex;
  gap: 6px;
  align-items: center;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}

.agent-byline__kind {
  display: none;
  flex: none;
  padding: 2px 8px;
  margin-left: auto;
  font-size: var(--ai-font-meta);
  color: color-mix(in srgb, var(--brand-orange) 65%, var(--el-text-color-primary));
  background: var(--brand-orange-soft);
  border-radius: 12px;
}
@container (width >= 340px) {
  .agent-byline:has(~ .agent-output .is-navigation) .agent-byline__kind.is-navigation,
  .agent-byline:has(~ .agent-output .is-table) .agent-byline__kind.is-table,
  .agent-byline:has(~ .agent-output :is(.is-bar_chart, .is-line_chart))
    .agent-byline__kind.is-chart {
    display: inline-flex;
  }
}

.agent-byline strong {
  flex: none;
  margin-right: 4px;
  font-size: 14px;
  color: var(--el-text-color-primary);
}

.agent-byline .el-icon {
  font-size: 16px;
}

.agent-trace > details > summary {
  padding: 6px 10px;
  font-size: 13px;
  line-height: 20px;
  background: var(--el-fill-color-lighter);
  border: 1px solid var(--el-border-color-lighter);
  border-radius: 10px;
}

.agent-trace {
  min-width: 0;
  max-width: 100%;
  font-size: var(--ai-font-meta);
  line-height: 1.75;
  color: var(--el-text-color-regular);
}

.agent-trace__warn {
  color: var(--el-color-warning);
}

.agent-trace__steps {
  padding: 0 0 0 13px;
  margin: 8px 0 8px 5px;
  list-style: none;
  border-left: 1px solid var(--el-border-color);
}

.agent-trace__steps li {
  position: relative;
  display: flex;
  flex-wrap: wrap;
  gap: 0 8px;
  align-items: baseline;
  padding: 3px 0;
}

.agent-trace__steps li::before {
  position: absolute;
  top: 0.87em;
  left: -17px;
  width: 7px;
  height: 7px;
  content: "";
  background: var(--el-text-color-secondary);
  border-radius: 50%;
  box-shadow: 0 0 0 3px var(--el-bg-color);
}

.agent-trace__steps li.is-completed::before {
  background: var(--el-color-success);
}

.agent-trace__steps li.is-running::before {
  background: var(--brand-orange);
}

.agent-trace__steps li.is-failed::before {
  background: var(--el-color-danger);
}

.agent-trace__details > summary {
  display: flex;
  gap: 8px;
  align-items: baseline;
  min-height: 24px;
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

.agent-trace__advanced {
  margin-top: 4px;
}

.agent-trace__meta {
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}

.agent-trace__row {
  display: flex;
  gap: 8px;
  padding: 4px 0;
}

.agent-trace__key {
  flex: none;
  width: 44px;
  color: var(--el-text-color-secondary);
}

.agent-trace__tasks {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.agent-trace__participants {
  display: flex;
  flex-wrap: wrap;
  gap: 6px 12px;
  align-items: center;
}

.agent-trace__participant {
  display: inline-flex;
  gap: 5px;
  align-items: center;
}

.agent-trace__task {
  display: flex;
  gap: 6px;
  align-items: baseline;
  color: var(--el-text-color-regular);
}

.agent-trace__task::before {
  flex: none;
  width: 6px;
  height: 6px;
  content: "";
  background: var(--el-text-color-secondary);
  border-radius: 50%;
  transform: translateY(-1px);
}

.agent-trace__task.is-running::before {
  background: var(--brand-orange, var(--el-color-primary));
}

.agent-trace__task.is-completed::before {
  background: var(--el-color-success);
}

.agent-trace__task.is-failed::before {
  background: var(--el-color-danger);
}

.agent-trace__task-meta {
  font-size: var(--ai-font-meta);
  color: var(--el-text-color-secondary);
}
</style>
