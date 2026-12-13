/**
 * AI Agent 会话状态：问答页面与全局悬浮助手共用同一份状态。
 *
 * - 会话/消息由 P2 后端持久化，store 只做当前轮与列表缓存；
 * - SSE 事件写入运行中的助手消息，Trace/证据同时保留在消息上供渲染；
 * - 主动取消只中断本地请求，后端每段落库独立提交。
 */
import { defineStore } from "pinia";
import { computed, reactive, ref } from "vue";

import AgentAPI, {
  streamAgentChat,
  type AgentArtifact,
  type AgentBudget,
  type AgentEvidenceItem,
  type AgentMemoryTrace,
  type AgentPlanStep,
  type AgentRunEvent,
  type AgentSession,
  type AgentSessionMessage,
  type AgentSkillLoad,
  type AgentStageEvent,
  type AgentSubTask,
  type AgentSuggestion,
  type AgentTask,
  type AgentTrace,
  type AgentTraceStep,
} from "@/api/module_ai/agent";
import type { AgentState } from "@/components/ai-agent/state";
import { agentPageContext, getAgentScene, type AgentScene } from "@/components/ai-agent/context";

export interface AgentChatMessage extends Omit<AgentSessionMessage, "id"> {
  id?: string | number;
  state?: AgentState;
  pending?: boolean;
  stopped?: boolean;
  retryContext?: Record<string, unknown>;
  error?: string;
  trace?: AgentTrace | null;
  evidence?: AgentEvidenceItem[];
  verification?: AgentEvidenceItem[];
  knowledge?: Record<string, any>[];
  steps?: AgentTraceStep[];
  plan?: AgentPlanStep[];
  /** Manager 拆出的子任务：只有真正启动的专业智能体才会有状态变化。 */
  tasks?: AgentSubTask[];
  artifacts?: AgentArtifact[];
  memory?: AgentMemoryTrace | null;
  stages?: AgentStageEvent[];
  accepted?: boolean;
  budget?: AgentBudget;
  question?: string;
}

const newId = () => `tmp_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

function mergeStep(target: AgentChatMessage, step: AgentTraceStep) {
  const list = target.steps ?? [];
  // 以计划步骤为准，部分 step 帧还没有工具名。同一工具的不同步骤不能合并。
  const key = (item: AgentTraceStep) => item.step_id || item.tool || item.node;
  const index = list.findIndex((item) => key(item) === key(step));
  const existing = index >= 0 ? list[index] : undefined;
  if (existing) {
    // 修复重跑时清除上一轮耗时和错误。
    list[index] =
      step.status === "running" && existing.status !== "running"
        ? step
        : { ...existing, ...step, type: existing.type };
  } else list.push(step);
  target.steps = [...list];
}

/** 阶段事件按名称合并，只保留最新状态；用于展示真实执行进度。 */
function mergeStage(target: AgentChatMessage, stage: AgentStageEvent) {
  const list = [...(target.stages ?? [])];
  const index = list.findIndex((item) => item.stage === stage.stage);
  if (index >= 0) list[index] = { ...list[index], ...stage };
  else list.push(stage);
  target.stages = list;
}

/** 智能体事件只更新真实子任务的状态；Manager 轮的起止不构成子任务。 */
function mergeAgentRun(target: AgentChatMessage, event: AgentRunEvent) {
  if (!event.task_id) return;
  const list = [...(target.tasks ?? [])];
  const index = list.findIndex((item) => item.task_id === event.task_id);
  if (index < 0) return;
  const current = list[index] as AgentSubTask;
  list[index] = {
    ...current,
    status: event.status ?? current.status,
    duration_ms: event.duration_ms ?? current.duration_ms,
    evidence_count: event.evidence_count ?? current.evidence_count,
    tool_names: event.tools ?? current.tool_names,
    error: event.error ?? current.error,
  };
  target.tasks = list;
}

function toMessage(row: AgentSessionMessage): AgentChatMessage {
  const message: AgentChatMessage = {
    ...row,
    state: row.role === "assistant" ? (row.extra?.error ? "failed" : "completed") : undefined,
    trace: row.extra?.trace ?? null,
    memory: (row.extra?.trace as any)?.memory ?? null,
    evidence: row.extra?.verification?.length
      ? row.extra.verification
      : (row.extra?.evidence ?? []),
    verification: row.extra?.verification ?? row.extra?.trace?.verification ?? [],
    knowledge: row.extra?.trace?.citations ?? [],
    artifacts: row.extra?.artifacts ?? [],
    plan: row.extra?.plan ?? [],
    tasks: row.extra?.trace?.tasks ?? [],
    error: row.extra?.error ?? "",
  };
  for (const step of row.extra?.trace?.steps ?? []) mergeStep(message, step);
  for (const stage of row.extra?.trace?.stages ?? []) mergeStage(message, stage);
  return message;
}

export const useAgentStore = defineStore("agentStore", () => {
  const sessions = ref<AgentSession[]>([]);
  const sessionsLoading = ref(false);
  const activeSessionId = ref("");
  const sessionTitle = ref("");
  const messages = ref<AgentChatMessage[]>([]);
  // 入口只跟当前真实请求联动。历史记录保留各自的终态，不驱动入口动效。
  const liveReplyId = ref<AgentChatMessage["id"]>();
  const liveReply = computed(() => {
    const last = messages.value.at(-1);
    return last?.role === "assistant" && last.id === liveReplyId.value ? last : undefined;
  });
  const runState = computed<AgentState>(() => liveReply.value?.state ?? "idle");
  function stateForScene(scene: AgentScene): AgentState {
    return liveReply.value?.retryContext?.scene === scene ? runState.value : "idle";
  }
  const busy = ref(false);
  const error = ref("");
  const tasks = ref<AgentTask[]>([]);
  const tasksLoading = ref(false);
  const identityKey = ref("");
  // 当前 store 归属的登录账号；账号切换后必须清空，避免上一账号的会话与消息残留。
  const ownerId = ref(0);
  // 工作台简报缓存：记录生成时的身份/周期键与数据修订号，数据或身份变化后自动失效。
  const brief = ref<{ key: string; revision: number } | null>(null);
  // 角色化快捷提问：由后端按当前身份权限与页面场景给出，前端只负责展示与发送。
  const suggestions = ref<AgentSuggestion[]>([]);
  // 当前快捷提问对应的页面键：同一页面重复打开不重复请求。
  const suggestionsKey = ref("");
  const trace = computed(
    () => [...messages.value].reverse().find((item) => item.role === "assistant")?.trace ?? null
  );
  const activeSession = computed(() =>
    sessions.value.find((item) => item.session_id === activeSessionId.value)
  );

  let sessionVersion = 0;
  let controller: AbortController | null = null;

  function contextPayload(): Record<string, any> {
    const page = agentPageContext as Record<string, any>;
    return {
      ...Object.fromEntries(
        Object.entries(page).filter(([, value]) => value !== undefined && value !== "")
      ),
      // 场景只描述入口来源；会话归属与授权仍由后端按登录会话判定。
      scene: getAgentScene(),
      identity_key: identityKey.value,
    };
  }

  /** 会话所属场景：旧会话没有该字段时按完整问答页归类。 */
  function sceneOf(session: AgentSession): string {
    return String(session.page_context?.scene || "assistant");
  }

  async function ensureIdentity() {
    if (identityKey.value) return;
    await syncIdentity();
  }

  /** 重新读取当前业务身份；身份变化时丢弃旧会话，防止跨身份读取历史消息。 */
  async function syncIdentity(): Promise<void> {
    const owner = ownerId.value;
    try {
      const { default: PerfIdentityAPI } = await import("@/api/module_perf/identity");
      const response = await PerfIdentityAPI.options();
      if (owner !== ownerId.value) return;
      const active = response.data?.data?.active || "";
      if (identityKey.value && identityKey.value !== active) {
        stop();
        activeSessionId.value = "";
        sessionTitle.value = "";
        messages.value = [];
        error.value = "";
        brief.value = null;
        // 身份变化可能改变可用能力，快捷提问需要按新身份重新获取。
        suggestionsKey.value = "";
      }
      identityKey.value = active;
    } catch {
      // 身份查询失败不影响问答；后端仍按登录会话鉴权，身份变更会返回 409。
    }
  }

  /** 绑定登录账号；账号变化即清空会话、消息、任务与身份缓存。 */
  function bindOwner(userId: number) {
    if (ownerId.value && ownerId.value !== userId) reset();
    ownerId.value = userId;
  }

  /** 记录本次简报对应的身份/周期键与数据修订号；数据或身份变化后不再命中。 */
  function setBrief(key: string, revision: number) {
    brief.value = { key, revision };
  }

  function reset() {
    stop();
    controller = null;
    sessions.value = [];
    sessionsLoading.value = false;
    activeSessionId.value = "";
    sessionTitle.value = "";
    messages.value = [];
    busy.value = false;
    error.value = "";
    tasks.value = [];
    tasksLoading.value = false;
    identityKey.value = "";
    brief.value = null;
    suggestions.value = [];
    suggestionsKey.value = "";
  }

  /** 快捷提问只由页面决定；身份/权限仍由后端按登录会话过滤。 */
  function suggestionKey(): string {
    const page = agentPageContext as Record<string, any>;
    return JSON.stringify({
      page: page.page ?? "",
      path: page.path ?? "",
      scene: getAgentScene(),
      filters: page.filters ?? {},
    });
  }

  /** 重新获取当前页面的快捷提问；失败时保持空列表，不影响正常问答。 */
  async function loadSuggestions(force = false): Promise<void> {
    const key = suggestionKey();
    if (!force && key === suggestionsKey.value) return;
    let ok = false;
    try {
      const response = await AgentAPI.suggestions(contextPayload());
      suggestions.value = response.data?.data?.items ?? [];
      ok = true;
    } catch {
      suggestions.value = [];
    } finally {
      // 失败不记住页面键，下次打开或切页仍会重试。
      suggestionsKey.value = ok ? key : "";
    }
  }

  async function loadSessions() {
    sessionsLoading.value = true;
    try {
      const response = await AgentAPI.listSessions({ page_no: 1, page_size: 50 });
      sessions.value = response.data?.data?.items ?? [];
    } finally {
      sessionsLoading.value = false;
    }
  }

  async function createSession(title = "", scene: unknown = getAgentScene()): Promise<string> {
    const version = sessionVersion;
    const response = await AgentAPI.createSession({
      title,
      page_context: { ...contextPayload(), scene },
    });
    const session = response.data?.data;
    if (version !== sessionVersion) return "";
    if (!session) throw new Error("创建会话失败");
    sessions.value = [session, ...sessions.value];
    activeSessionId.value = session.session_id;
    sessionTitle.value = session.title || "";
    messages.value = [];
    return session.session_id;
  }

  async function openSession(sessionId: string) {
    // 切换会话即终止上一轮：旧流的事件不得写入新会话的消息列表。
    stop();
    const version = sessionVersion;
    const response = await AgentAPI.sessionDetail(sessionId);
    if (version !== sessionVersion) return;
    const session = response.data?.data;
    if (!session) throw new Error("会话不存在");
    activeSessionId.value = session.session_id;
    sessionTitle.value = session.title || "";
    const rows = session.messages ?? [];
    messages.value = rows.map((row, i) => {
      const message = toMessage(row);
      const previous = rows[i - 1];
      // 浏览器断开时后端可能只持久化了问题。保留手动重发入口，不自动重复执行。
      if (message.role === "user" && i === rows.length - 1) {
        message.question = message.content;
        message.retryContext = session.page_context;
      } else if (message.role === "assistant" && previous?.role === "user") {
        message.question = previous.content;
        message.retryContext = session.page_context;
      }
      return message;
    });
    error.value = "";
  }

  function newSession() {
    stop();
    activeSessionId.value = "";
    sessionTitle.value = "";
    messages.value = [];
    error.value = "";
  }

  async function removeSession(sessionId: string) {
    await AgentAPI.deleteSessions([sessionId]);
    sessions.value = sessions.value.filter((item) => item.session_id !== sessionId);
    if (activeSessionId.value === sessionId) newSession();
  }

  async function renameSession(sessionId: string, title: string) {
    const response = await AgentAPI.updateSession(sessionId, { title });
    const updated = response.data?.data;
    sessions.value = sessions.value.map((item) =>
      item.session_id === sessionId ? { ...item, ...updated } : item
    );
    if (activeSessionId.value === sessionId) sessionTitle.value = title;
  }

  async function refreshSessions() {
    const owner = ownerId.value;
    try {
      const response = await AgentAPI.listSessions({ page_no: 1, page_size: 50 });
      if (owner !== ownerId.value) return;
      sessions.value = response.data?.data?.items ?? [];
      const active = sessions.value.find((item) => item.session_id === activeSessionId.value);
      if (active) sessionTitle.value = active.title || sessionTitle.value;
    } catch {
      // 列表刷新失败不打断对话
    }
  }

  async function send(text: string, extraContext: Record<string, unknown> = {}) {
    const content = text.trim();
    if (!content || busy.value) return;
    error.value = "";
    busy.value = true;
    const activeController = new AbortController();
    controller = activeController;
    sessionVersion++;
    const isCurrent = () => controller === activeController;
    let setupFailed = false;
    try {
      await ensureIdentity();
      if (!isCurrent()) return;
      if (!activeSessionId.value) await createSession("", extraContext.scene);
    } catch {
      setupFailed = true;
    }
    if (!isCurrent()) return;
    const sessionId = activeSessionId.value;
    const pageContext = { ...contextPayload(), ...extraContext, identity_key: identityKey.value };
    const userMessage = reactive<AgentChatMessage>({
      id: newId(),
      session_id: sessionId,
      role: "user",
      content,
      extra: {},
    });
    // 必须使用 reactive 代理：SSE 回调直接改写消息字段，原始对象不会触发视图更新。
    const assistant = reactive<AgentChatMessage>({
      id: newId(),
      session_id: sessionId,
      role: "assistant",
      content: "",
      extra: {},
      pending: true,
      state: "thinking",
      question: content,
      retryContext: pageContext,
      steps: [],
      stages: [],
      tasks: [],
      artifacts: [],
      evidence: [],
      verification: [],
    });
    liveReplyId.value = assistant.id;
    messages.value = [...messages.value, userMessage, assistant];
    // 页面可补充周期、范围等上下文；仍以服务端身份与权限为准。
    const payload = {
      session_id: sessionId,
      message: content,
      page_context: pageContext,
    };

    // 流式正文按动画帧合并刷新：分片只进缓冲，每帧最多触发一次 Markdown 重渲染。
    let buffered = "";
    let frame: number | null = null;
    const flush = () => {
      frame = null;
      if (!buffered) return;
      assistant.content += buffered;
      buffered = "";
    };
    const schedule = () => {
      if (frame !== null) return;
      frame =
        typeof requestAnimationFrame === "function"
          ? requestAnimationFrame(flush)
          : (setTimeout(flush, 16) as unknown as number);
    };
    const cancelFrame = () => {
      if (frame === null) return;
      if (typeof cancelAnimationFrame === "function") cancelAnimationFrame(frame);
      else clearTimeout(frame);
      frame = null;
    };

    // 旧请求可能在用户停止并重新提问后才结束；只有当前请求能改写全局忙碌状态。
    const finish = () => {
      // 收尾前必须落盘最后一帧缓冲，否则流式正文与最终答案不一致。
      cancelFrame();
      flush();
      assistant.state = assistant.stopped ? "cancelled" : assistant.error ? "failed" : "completed";
      assistant.pending = false;
      if (!isCurrent()) return;
      busy.value = false;
      controller = null;
      if (sessionId) void refreshSessions();
    };

    if (setupFailed) {
      assistant.error = error.value = "会话准备失败，请重试。";
      finish();
      return;
    }
    activeController.signal.addEventListener("abort", finish, { once: true });
    try {
      await streamAgentChat(
        payload,
        {
          onEvent(event) {
            if (!isCurrent()) return;
            if (event.type === "accepted") assistant.accepted = true;
            else if (event.type === "stage")
              mergeStage(assistant, event as unknown as AgentStageEvent);
            else if (event.type === "intent")
              assistant.trace = { ...(assistant.trace ?? {}), intent: event.intent };
            else if (event.type === "skills")
              assistant.trace = {
                ...(assistant.trace ?? {}),
                skills: (event.items ?? []) as AgentSkillLoad[],
              };
            else if (event.type === "plan") assistant.plan = event.steps ?? [];
            else if (event.type === "subtask")
              assistant.tasks = (event.tasks ?? []) as AgentSubTask[];
            else if (event.type === "artifact" && event.artifact?.artifact_id) {
              const artifact = event.artifact as AgentArtifact;
              const list = assistant.artifacts!;
              const index = list.findIndex((item) => item.artifact_id === artifact.artifact_id);
              if (index < 0) list.push(artifact);
              else list[index] = artifact;
            }
            // agent 事件只代表真实执行主体：Manager 的起止不生成子任务，专业智能体按 task_id 回填。
            else if (event.type === "agent")
              mergeAgentRun(assistant, event as unknown as AgentRunEvent);
            else if (event.type === "step" || event.type === "tool") {
              mergeStep(assistant, event as AgentTraceStep);
              // 多工具可并行，最后一个工具结束才退出调用态。
              if (!assistant.error && assistant.state !== "streaming") {
                assistant.state = assistant.steps?.some(
                  (step) => step.tool && step.status === "running"
                )
                  ? "tool_calling"
                  : "thinking";
              }
            } else if (event.type === "memory")
              assistant.memory = event as unknown as AgentMemoryTrace;
            else if (event.type === "evidence") {
              assistant.evidence = event.items ?? [];
              assistant.verification = event.items ?? [];
              assistant.knowledge = event.knowledge ?? [];
            } else if (event.type === "done") {
              assistant.trace = event.trace ?? assistant.trace ?? null;
              assistant.budget = assistant.trace?.budget ?? event.budget;
              assistant.tasks = assistant.trace?.tasks ?? assistant.tasks;
              assistant.verification = assistant.trace?.verification ?? assistant.verification;
              for (const stage of assistant.trace?.stages ?? []) mergeStage(assistant, stage);
              if (event.error && !assistant.error) {
                assistant.state = "failed";
                assistant.error = String(event.error);
                error.value = assistant.error;
              }
            }
          },
          onContent(delta) {
            if (!isCurrent()) return;
            if (!delta) return;
            if (!assistant.error) assistant.state = "streaming";
            buffered += delta;
            schedule();
          },
          onReplace(text) {
            if (!isCurrent()) return;
            // 服务端判定正文含证据外数值：丢弃未刷新缓冲，整体替换为新正文。
            cancelFrame();
            buffered = "";
            if (!assistant.error) assistant.state = "streaming";
            assistant.content = text;
          },
          onError(message) {
            if (!isCurrent()) return;
            assistant.state = "failed";
            assistant.error = message;
            error.value = message;
          },
          onDone() {
            finish();
          },
          onIncomplete() {
            if (!isCurrent()) return;
            assistant.error ||=
              assistant.content || buffered
                ? "连接中断，回答可能不完整，请重试。"
                : "连接中断，请重试。";
            error.value = assistant.error;
            finish();
          },
        },
        activeController.signal
      );
    } catch (exc: any) {
      if (!isCurrent()) return;
      assistant.error ||=
        exc instanceof TypeError ? "连接中断，请重试。" : exc?.message || "请求失败，请稍后重试。";
      error.value = assistant.error || "";
      finish();
    }
  }

  function stop() {
    sessionVersion++;
    const active = controller;
    controller = null;
    const pending = messages.value.find((item) => item.pending);
    if (pending) {
      pending.stopped = true;
      pending.error ||= "已停止生成";
    }
    active?.abort();
    busy.value = false;
  }

  async function retry(messageId?: string | number) {
    if (messageId == null) return;
    const index = messages.value.findIndex((item) => String(item.id) === String(messageId));
    const message = messages.value[index];
    if (!message?.question || busy.value) return;
    messages.value = messages.value.filter(
      (_, position) => position !== index && (message.role === "user" || position !== index - 1)
    );
    await send(message.question, message.retryContext);
  }

  async function loadTasks() {
    tasksLoading.value = true;
    try {
      const response = await AgentAPI.tasks.list();
      tasks.value = response.data?.data ?? [];
    } finally {
      tasksLoading.value = false;
    }
  }

  async function createTask(text: string) {
    const content = text.trim();
    if (!content) return;
    await ensureIdentity();
    if (!activeSessionId.value) await createSession();
    await AgentAPI.tasks.create({
      session_id: activeSessionId.value,
      message: content,
      page_context: contextPayload(),
    });
    await loadTasks();
  }

  async function cancelTask(taskId: string) {
    await AgentAPI.tasks.cancel(taskId);
    await loadTasks();
  }

  async function resumeTask(taskId: string) {
    await AgentAPI.tasks.resume(taskId);
    await loadTasks();
  }

  return {
    sessions,
    sessionsLoading,
    activeSessionId,
    sessionTitle,
    activeSession,
    messages,
    runState,
    stateForScene,
    busy,
    error,
    trace,
    tasks,
    tasksLoading,
    identityKey,
    ownerId,
    brief,
    suggestions,
    sceneOf,
    loadSuggestions,
    setBrief,
    bindOwner,
    reset,
    syncIdentity,
    loadSessions,
    createSession,
    openSession,
    newSession,
    removeSession,
    renameSession,
    refreshSessions,
    send,
    stop,
    retry,
    loadTasks,
    createTask,
    cancelTask,
    resumeTask,
  };
});
