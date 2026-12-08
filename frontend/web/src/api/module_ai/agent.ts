import { request } from "@utils";
import { Auth } from "@/utils/auth";

import { parseAgentSse, type AgentStreamHandlers } from "./agent-sse";

const API_PATH = "/ai/agent";

export interface AgentSessionMessage {
  id?: number;
  session_id: string;
  role: "user" | "assistant";
  content: string;
  extra: AgentMessageExtra;
  created_time?: string;
}

export interface AgentMessageExtra {
  trace?: AgentTrace | null;
  plan?: AgentPlanStep[];
  evidence?: AgentEvidenceItem[];
  verification?: AgentEvidenceItem[];
  outcome?: string;
  error?: string;
}

export interface AgentTrace {
  model?: string;
  prompt_code?: string;
  duration_ms?: number;
  token_usage?: { model?: string; total_tokens?: number };
  budget?: Record<string, number>;
  intent?: Record<string, any>;
  plan?: { steps?: AgentPlanStep[] };
  steps?: AgentTraceStep[];
  verification_status?: string;
  verification?: AgentEvidenceItem[];
  /** 规划方式：fast 表示按意图直接生成计划，model 表示由模型规划。 */
  plan_mode?: "fast" | "model" | "provider" | "none";
  /** 本轮参与的专业智能体。 */
  agents?: string[];
  skills?: string[];
  /** 回答来源：deterministic/evidence 为服务端确定文本，verified 通过数值核验，fallback 为回退。 */
  grounding?: string;
  error?: string;
}

export interface AgentPlanStep {
  step_id: string;
  tool: string;
  status?: string;
  error?: string;
  error_type?: string;
  duration_ms?: number;
  dependencies?: string[];
  /** 承担该步骤的专业智能体。 */
  agent?: string;
}

export interface AgentTraceStep {
  type: "step" | "tool" | "agent";
  step_id?: string;
  tool?: string;
  node?: string;
  agent?: string;
  status?: string;
  duration_ms?: number;
  error?: string;
  error_type?: string;
}

export interface AgentEvidenceItem {
  claim_id?: string;
  evidence_ids?: string[];
  verification_status?: string;
  metric?: string;
  subject?: string;
  period?: string;
  value?: string;
  unit?: string;
  source_batch?: string;
  as_of_date?: string;
  issues?: string[];
}

export interface AgentSession {
  id?: number;
  session_id: string;
  title: string;
  identity: Record<string, any>;
  page_context: Record<string, any>;
  context: Record<string, any>;
  status: number;
  last_active_time?: string;
  message_count: number;
  messages: AgentSessionMessage[];
  created_time?: string;
  updated_time?: string;
}

export interface AgentChatResult {
  session_id: string;
  answer: string;
  plan: AgentPlanStep[];
  evidence: AgentEvidenceItem[];
  verification: AgentEvidenceItem[];
  outcome: string;
  trace: AgentTrace;
  budget: Record<string, number>;
  error?: string | null;
}

export interface AgentTask {
  task_id: string;
  session_id: string;
  status: string;
  prompt: string;
  error?: string | null;
  result?: Record<string, any> | null;
  created_at?: string;
  updated_at?: string;
  finished_at?: string | null;
  generation?: number;
  steps?: AgentPlanStep[];
}

export interface AgentStreamPayload {
  session_id: string;
  message: string;
  page_context?: Record<string, any>;
}

export const AgentAPI = {
  createSession(data: { title?: string; page_context?: Record<string, any> }) {
    return request<ApiResponse<AgentSession>>({
      url: `${API_PATH}/session/create`,
      method: "post",
      data,
    });
  },
  listSessions(params: { page_no?: number; page_size?: number; status?: number }) {
    return request<
      ApiResponse<{
        items: AgentSession[];
        total: number;
        page_no: number;
        page_size: number;
        has_next: boolean;
      }>
    >({
      url: `${API_PATH}/session/list`,
      method: "get",
      params,
    });
  },
  sessionDetail(sessionId: string) {
    return request<ApiResponse<AgentSession>>({
      url: `${API_PATH}/session/detail/${sessionId}`,
      method: "get",
    });
  },
  updateSession(sessionId: string, data: { title?: string; status?: number }) {
    return request<ApiResponse<AgentSession>>({
      url: `${API_PATH}/session/update/${sessionId}`,
      method: "put",
      data,
    });
  },
  deleteSessions(sessionIds: string[]) {
    return request<ApiResponse<null>>({
      url: `${API_PATH}/session/delete`,
      method: "delete",
      data: sessionIds,
    });
  },
  chat(data: AgentStreamPayload) {
    return request<ApiResponse<AgentChatResult>>({
      url: `${API_PATH}/chat`,
      method: "post",
      data,
      timeout: 0,
    });
  },
  tasks: {
    create(data: {
      session_id: string;
      message: string;
      request_key?: string;
      page_context?: Record<string, any>;
    }) {
      return request<ApiResponse<AgentTask>>({
        url: `${API_PATH}/task/create`,
        method: "post",
        data,
      });
    },
    list(limit = 50) {
      return request<ApiResponse<AgentTask[]>>({
        url: `${API_PATH}/task/list`,
        method: "get",
        params: { limit },
      });
    },
    detail(taskId: string) {
      return request<ApiResponse<AgentTask>>({
        url: `${API_PATH}/task/detail/${taskId}`,
        method: "get",
      });
    },
    cancel(taskId: string) {
      return request<ApiResponse<AgentTask>>({
        url: `${API_PATH}/task/cancel/${taskId}`,
        method: "post",
      });
    },
    resume(taskId: string) {
      return request<ApiResponse<AgentTask>>({
        url: `${API_PATH}/task/resume/${taskId}`,
        method: "post",
      });
    },
  },
};

/** POST SSE：浏览器 EventSource 不支持 POST，这里用 fetch + 流解析。 */
export async function streamAgentChat(
  data: AgentStreamPayload,
  handlers: AgentStreamHandlers,
  signal?: AbortSignal
): Promise<void> {
  const token = Auth.getAccessToken();
  const base = (import.meta.env.VITE_APP_BASE_API || "").replace(/\/$/, "");
  const response = await fetch(`${base}${API_PATH}/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(data),
    signal,
  });
  if (!response.ok) {
    let message = `请求失败（${response.status}）`;
    try {
      const body = await response.json();
      message = body?.msg || body?.detail || message;
    } catch {
      // 非 JSON 错误体保持通用文案
    }
    throw new Error(message);
  }
  if (!response.body) throw new Error("浏览器不支持流式响应");
  await parseAgentSse(response.body, handlers, signal);
}

export default AgentAPI;
