/**
 * 页面主动唤起悬浮助手（工作台「生成简报」等）。
 * 只负责发出请求；是否可展开由 AgentLauncher 按权限与当前页面判定。
 */
import { ref } from "vue";

export interface AgentLaunchRequest {
  /** 打开后自动提交的问题；为空时只展开窗口 */
  prompt?: string;
  /** 与页面上下文合并后随请求发送的额外上下文（周期、范围等） */
  context?: Record<string, unknown>;
}

export const agentOpenRequest = ref<(AgentLaunchRequest & { nonce: number }) | null>(null);

export function requestAgentOpen(request: AgentLaunchRequest = {}): void {
  agentOpenRequest.value = { ...request, nonce: (agentOpenRequest.value?.nonce ?? 0) + 1 };
}
