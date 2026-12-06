/**
 * 页面主动唤起悬浮助手（工作台「查看分析」等）。
 * 只负责发出请求；是否可展开由 AgentLauncher 按权限与当前页面判定。
 */
import { ref } from "vue";

export const agentOpenRequest = ref(0);

export function requestAgentOpen(): void {
  agentOpenRequest.value += 1;
}
