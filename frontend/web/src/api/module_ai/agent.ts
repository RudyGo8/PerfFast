import { request, type ExtendedRequestConfig } from "@utils";
import { Auth } from "@/utils/auth";
import { $t, requestLanguage } from "@/locales";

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
  artifacts?: AgentArtifact[];
  evidence?: AgentEvidenceItem[];
  verification?: AgentEvidenceItem[];
  outcome?: string;
  error?: string;
}

/** 后端确定性生成的结构化产物；前端只渲染，不参与任何业务计算。 */
export type AgentArtifactType =
  | "metric_cards"
  | "table"
  | "line_chart"
  | "bar_chart"
  | "checklist"
  | "brief"
  | "evidence_list"
  | "navigation";

/** 导航条目：path 由后端按真实菜单与权限解析，前端只负责跳转。 */
export interface AgentNavigationItem {
  title: string;
  path: string;
  subtitle?: string;
  reason?: string;
  permission?: string;
}

export interface AgentArtifact {
  artifact_id: string;
  type: AgentArtifactType;
  title: string;
  status: "verified" | "partial" | "insufficient";
  data: Record<string, any>;
  evidence_ids?: string[];
  version?: Record<string, string>;
}

/** 执行阶段事件：模型调用前即可展示「已受理 / 正在识别」等真实状态。 */
export interface AgentStageEvent {
  evidence_counts?: Record<string, number>;
  stage: "intent" | "plan" | "execute" | "verify" | "synthesize";
  status: "running" | "completed";
  [key: string]: any;
}

/** 本轮引用的组织记忆：只展示来源，内容由后端注入并受权限过滤。 */
export interface AgentMemoryItem {
  memory_id: string;
  title: string;
  kind: string;
  scope: string;
  trust_level: string;
  version: number;
  score: number;
  source_type?: string;
}

export interface AgentMemoryTrace {
  /** 作用域内加载的候选数。 */
  retrieved: number;
  /** 相关性大于 0、进入排序的候选数。 */
  matched?: number;
  /** 实际渲染进本轮上下文的条数（受字符预算裁剪）。 */
  injected: number;
  /** 权限不足被过滤的条数。 */
  filtered: number;
  /** 来源缺失/变更/无法验证而排除的条数。 */
  source_invalid?: number;
  /** 回答正文中实际引用的条数。 */
  cited?: number;
  tokens: number;
  vector_used: boolean;
  cited_ids?: string[];
  items: AgentMemoryItem[];
}

/** 执行预算：新的 Trace 同时给出上限与 used；旧会话可能只有扁平用量。 */
export interface AgentBudget {
  used?: Record<string, number>;
  max_models?: number;
  max_tools?: number;
  max_steps?: number;
  max_tokens?: number;
  max_seconds?: number;
  [key: string]: number | Record<string, number> | undefined;
}

export interface AgentTrace {
  model?: string;
  model_route?: string;
  model_fallback_reason?: string;
  model_calls?: {
    config_id: number | null;
    model: string;
    purpose: string;
    route_reason: string;
    source: string;
    duration_ms: number;
    total_tokens: number | null;
    status: "ok" | "error";
    error?: string;
    fallback_reason?: string;
  }[];
  prompt_code?: string;
  duration_ms?: number;
  token_usage?: { model?: string; total_tokens?: number; measured_calls?: number };
  budget?: AgentBudget;
  budget_usage?: Record<string, number>;
  /** 服务端统一判定的执行等级：L0 确定性快路径、L1 单智能体、L2 跨域、L3 复杂/持久任务。 */
  execution_level?: "L0" | "L1" | "L2" | "L3";
  /** 本轮因「工具 + 参数」完全相同而复用的只读步骤数。 */
  deduped_steps?: number;
  intent?: Record<string, any>;
  plan?: { steps?: AgentPlanStep[] };
  stages?: AgentStageEvent[];
  citations?: Record<string, unknown>[];
  steps?: AgentTraceStep[];
  verification_status?: string;
  verification?: AgentEvidenceItem[];
  /** 规划方式：fast 表示按意图直接生成计划，model 表示由模型规划。 */
  plan_mode?: "fast" | "model" | "provider" | "none";
  /** 本轮真实参与执行的智能体（manager 与真正启动的专业智能体）。 */
  agents?: string[];
  /** 任务拆解与每个子任务的真实执行结果。 */
  tasks?: AgentSubTask[];
  /** 实际加载的 Skill 记录（名称、版本与归属智能体）。 */
  skills?: AgentSkillLoad[];
  /** 本轮引用的组织记忆（仅已确认）；为空表示没有可用记忆。 */
  memory?: AgentMemoryTrace;
  artifacts?: string[];
  /** 回答来源：deterministic/evidence 为服务端确定文本，verified 通过数值核验，fallback 为回退。 */
  grounding?: string;
  error?: string;
}

/** Manager 拆出的子任务：由某个专业智能体负责的步骤集合。 */
export interface AgentSubTask {
  task_id: string;
  agent: string;
  title: string;
  step_ids: string[];
  dependencies: string[];
  status: "pending" | "running" | "completed" | "partial" | "failed" | "skipped";
  tool_names: string[];
  evidence_count: number;
  duration_ms: number;
  error?: string | null;
}

export interface AgentSkillLoad {
  name: string;
  version: string;
  agent: string;
}

/** 智能体事件：只代表真实执行主体；带 task_id 时对应一个真实子任务。 */
export interface AgentRunEvent {
  agent: string;
  title?: string;
  status: "running" | "completed" | "partial" | "failed";
  task_id?: string;
  duration_ms?: number;
  evidence_count?: number;
  tools?: string[];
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
  /** 负责执行的智能体标识与展示名。 */
  agent?: string;
  domain?: string;
}

export interface AgentTraceStep {
  type: "step" | "tool" | "agent";
  step_id?: string;
  tool?: string;
  node?: string;
  domain?: string;
  agent?: string;
  status?: string;
  duration_ms?: number;
  error?: string;
  error_type?: string;
  empty?: boolean;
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
  version?: string;
  dimensions?: Record<string, string>;
  issues?: string[];
  /** 同一事实键存在不同数值；即使状态是 insufficient，也要向用户明确说明冲突。 */
  conflicting?: boolean;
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
  artifacts: AgentArtifact[];
  evidence: AgentEvidenceItem[];
  verification: AgentEvidenceItem[];
  outcome: string;
  trace: AgentTrace;
  budget: AgentBudget;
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

/** 角色化快捷提问：后端按当前身份权限与页面场景生成，已过滤无权能力。 */
export interface AgentSuggestion {
  id: string;
  label: string;
  prompt: string;
}

export const AgentAPI = {
  createSession(data: { title?: string; page_context?: Record<string, any> }) {
    return request<ApiResponse<AgentSession>>({
      url: `${API_PATH}/session/create`,
      method: "post",
      data,
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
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
  suggestions(pageContext: Record<string, any>) {
    return request<ApiResponse<{ items: AgentSuggestion[] }>>({
      url: `${API_PATH}/suggestions`,
      method: "post",
      data: { page_context: pageContext },
      // 进入页面时的后台预取，不弹全局成功提示
      showSuccessMessage: false,
    } as ExtendedRequestConfig);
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
      "Accept-Language": requestLanguage(),
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: JSON.stringify(data),
    signal,
  });
  if (!response.ok) {
    let message = $t("aiAgent.errors.requestStatus", { status: response.status });
    try {
      const body = await response.json();
      message = body?.msg || body?.detail || message;
    } catch {
      // 非 JSON 错误体保持通用文案
    }
    throw new Error(message);
  }
  if (!response.headers.get("content-type")?.toLowerCase().startsWith("text/event-stream")) {
    throw new Error($t("aiAgent.errors.noStream"));
  }
  if (!response.body) throw new Error($t("aiAgent.errors.browserNoStream"));
  await parseAgentSse(response.body, handlers, signal);
}

export default AgentAPI;
