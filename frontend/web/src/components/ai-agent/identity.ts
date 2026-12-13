/**
 * 回答身份解析：只读 Trace/任务/步骤里的真实执行主体，不推测、不把专业回答归给智汇。
 *
 * - 单专业 Agent 执行：primary 取该 Agent；
 * - 两个及以上专业 Agent 参与：primary 取 Manager（智汇 · 协同完成）；
 * - 只有 Manager：普通问答归智汇；
 * - 未知标识忽略，避免把后端新 Agent 误标成别人。
 */
import type { AgentSubTask, AgentTraceStep } from "@/api/module_ai/agent";
import { AGENT_BRANDS, isAgentIdentity, type AgentIdentity } from "./scenes";

export interface RunIdentity {
  /** 实际参与的智能体（含 manager），按 manager → 任务 → 步骤 → trace 去重排序。 */
  participants: AgentIdentity[];
  /** 回答头像与主身份：单专业 Agent 取该 Agent，其余取 manager。 */
  primary: AgentIdentity;
  /** 真正执行的专业智能体（不含 manager）。 */
  specialty: AgentIdentity[];
  /** 两个及以上专业智能体参与，属于协同执行。 */
  multi: boolean;
}

type AgentStatusRow = Pick<AgentSubTask, "agent"> & { status?: string };

export function resolveRunIdentity(parts: {
  agents?: string[];
  tasks?: AgentStatusRow[];
  steps?: Pick<AgentTraceStep, "agent">[];
}): RunIdentity {
  const participants: AgentIdentity[] = [];
  const seen = new Set<AgentIdentity>();
  const add = (agent?: string) => {
    if (!isAgentIdentity(agent) || seen.has(agent)) return;
    seen.add(agent);
    participants.push(agent);
  };
  add("manager");
  for (const task of parts.tasks ?? []) add(task.agent);
  for (const step of parts.steps ?? []) add(step.agent);
  for (const agent of parts.agents ?? []) add(agent);
  const specialty = participants.filter((agent) => agent !== "manager");
  return {
    participants,
    primary: specialty.length === 1 ? (specialty[0] ?? "manager") : "manager",
    specialty,
    multi: specialty.length > 1,
  };
}

/** 回答身份的完成文案；失败/降级状态由调用方先行覆盖。 */
export function agentDoneLabel(identity: RunIdentity, hasSteps: boolean): string {
  if (identity.multi) return `${AGENT_BRANDS.manager.name} · 协同完成`;
  const agent = identity.primary;
  if (agent === "manager") {
    return `${AGENT_BRANDS.manager.name} · ${hasSteps ? "分析完成" : "回答完成"}`;
  }
  return `${AGENT_BRANDS[agent].name} · ${AGENT_BRANDS[agent].done}`;
}

export interface RunStatusFacts {
  pending?: boolean;
  stopped?: boolean;
  error?: string;
  grounding?: string;
  hasSteps?: boolean;
  taskStatuses?: (string | undefined)[];
  stepStatuses?: (string | undefined)[];
}

/** 回答状态词：失败/部分完成/降级如实展示，不把未完成写成完成。 */
export function runStatusWord(identity: RunIdentity, facts: RunStatusFacts): string {
  if (facts.stopped) return "已停止";
  if (facts.error) return "失败";
  const statuses = [...(facts.taskStatuses ?? []), ...(facts.stepStatuses ?? [])].filter(
    (status): status is string => Boolean(status)
  );
  if (facts.pending) return "进行中";
  const hasCompleted = statuses.includes("completed");
  if (statuses.some((status) => ["failed", "cancelled"].includes(status))) {
    return hasCompleted ? "部分完成" : "失败";
  }
  // 已结束但仍有 running 帧：按未完成展示，不能写成执行成功。
  if (statuses.includes("running")) return hasCompleted ? "部分完成" : "未完成";
  if (statuses.some((status) => ["partial", "skipped", "pending"].includes(status))) {
    return hasCompleted ? "部分完成" : "未完成";
  }
  if (["fallback", "fallback_error"].includes(facts.grounding ?? "")) return "已降级";
  return agentDoneLabel(identity, Boolean(facts.hasSteps)).split(" · ").at(-1) ?? "完成";
}

/** 回答身份摘要，如「智析 · 分析完成」「智汇 · 协同完成」。 */
export function runSummaryLabel(identity: RunIdentity, facts: RunStatusFacts): string {
  return `${AGENT_BRANDS[identity.primary].name} · ${runStatusWord(identity, facts)}`;
}
