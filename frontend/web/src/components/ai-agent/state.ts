/** 对话和业务分析共用的执行状态。审批结论、风险等级不是请求失败。 */
export type AgentState =
  | "idle"
  | "thinking"
  | "tool_calling"
  | "streaming"
  | "completed"
  | "failed"
  | "cancelled";

export function isAgentRunning(state: AgentState) {
  return state === "thinking" || state === "tool_calling" || state === "streaming";
}

/** 非流式面板沿用自己的请求和后台任务状态，不另起轮询。 */
export function taskState(status?: string): AgentState {
  switch (status) {
    case "queued":
    case "running":
      return "thinking";
    case "completed":
    case "failed":
    case "cancelled":
      return status;
    default:
      return "idle";
  }
}

export function requestState(loading: boolean, failed: boolean, ready: boolean): AgentState {
  if (loading) return "thinking";
  if (failed) return "failed";
  return ready ? "completed" : "idle";
}
