/**
 * AI Agent 会话状态：按入口场景隔离的多会话 Store。
 *
 * - 会话/消息由后端持久化，store 只做当前轮与列表缓存；
 * - 每个入口场景（full assistant / floating / workbench / embedded / strategy / data）
 *   拥有独立的会话、消息、生成状态与 SSE 控制器，互不继承；
 * - SSE 事件只写入发起它的那个场景频道，旧请求不会污染新会话；
 * - 主动取消只中断本入口的请求，后端每段落库独立提交。
 */
import { defineStore } from "pinia";
import { computed, reactive, ref } from "vue";
import i18n, { $t } from "@/locales";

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
import { agentPageContext, type AgentScene } from "@/components/ai-agent/context";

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

/** 一个入口场景的独立会话状态；切换入口不共享任何一项。 */
export interface AgentChannel {
  scene: AgentScene;
  sessionId: string;
  title: string;
  messages: AgentChatMessage[];
  busy: boolean;
  error: string;
  /** 当前真实请求对应的回复消息 id，仅驱动本入口的头像动效。 */
  liveReplyId?: AgentChatMessage["id"];
  /** 会话代次：切换/取消后自增，旧流的回调据此丢弃。 */
  version: number;
  controller: AbortController | null;
  tasks: AgentTask[];
  tasksLoading: boolean;
  suggestions: AgentSuggestion[];
  suggestionsKey: string;
  brief: { key: string; revision: number } | null;
  /** 从其他入口显式带过来的必要上下文，只用于下一次提问。 */
  handoff?: Record<string, unknown> | null;
}

const newId = () => `tmp_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

/** 每个入口最近一次使用的会话，刷新后仍能恢复；按账号隔离，避免串号。 */
const CHANNEL_STORAGE_KEY = "perf-ai-channel-sessions";

function readChannelSessions(ownerId: number): Record<string, string> {
  try {
    const all = JSON.parse(sessionStorage.getItem(CHANNEL_STORAGE_KEY) || "{}");
    return (all[String(ownerId)] as Record<string, string>) || {};
  } catch {
    return {};
  }
}

function writeChannelSession(ownerId: number, scene: string, sessionId: string): void {
  if (!ownerId) return;
  try {
    const all = JSON.parse(sessionStorage.getItem(CHANNEL_STORAGE_KEY) || "{}");
    const current = (all[String(ownerId)] as Record<string, string>) || {};
    if (sessionId) current[scene] = sessionId;
    else delete current[scene];
    all[String(ownerId)] = current;
    sessionStorage.setItem(CHANNEL_STORAGE_KEY, JSON.stringify(all));
  } catch {
    // 浏览器禁用存储时只影响刷新恢复，不影响本次会话
  }
}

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

function emptyChannel(scene: AgentScene): AgentChannel {
  return {
    scene,
    sessionId: "",
    title: "",
    messages: [],
    busy: false,
    error: "",
    liveReplyId: undefined,
    version: 0,
    controller: null,
    tasks: [],
    tasksLoading: false,
    suggestions: [],
    suggestionsKey: "",
    brief: null,
    handoff: null,
  };
}

export const useAgentStore = defineStore("agentStore", () => {
  /** 会话列表是账号级索引；每个入口用 sessionsFor(scene) 取自己的历史。 */
  const sessions = ref<AgentSession[]>([]);
  const sessionsLoading = ref(false);
  const identityKey = ref("");
  // 当前 store 归属的登录账号；账号切换后必须清空，避免上一账号的会话与消息残留。
  const ownerId = ref(0);

  const channels = reactive<Record<string, AgentChannel>>({});

  function channel(scene: AgentScene): AgentChannel {
    if (!channels[scene]) channels[scene] = reactive(emptyChannel(scene));
    return channels[scene]!;
  }

  function channelList(): AgentChannel[] {
    return Object.values(channels);
  }

  function liveReplyOf(state: AgentChannel): AgentChatMessage | undefined {
    const last = state.messages.at(-1);
    return last?.role === "assistant" && last.id === state.liveReplyId ? last : undefined;
  }

  /** 本入口的真实运行状态；其他入口的请求不会改变它。 */
  function runStateOf(scene: AgentScene): AgentState {
    return liveReplyOf(channel(scene))?.state ?? "idle";
  }

  /** 保留旧名称：头像与入口按钮只跟随本入口的请求。 */
  function stateForScene(scene: AgentScene): AgentState {
    return runStateOf(scene);
  }

  function traceOf(scene: AgentScene): AgentTrace | null {
    const state = channel(scene);
    return [...state.messages].reverse().find((item) => item.role === "assistant")?.trace ?? null;
  }

  function activeSessionOf(scene: AgentScene): AgentSession | undefined {
    const state = channel(scene);
    return sessions.value.find((item) => item.session_id === state.sessionId);
  }

  function contextPayload(scene: AgentScene): Record<string, any> {
    const page = agentPageContext as Record<string, any>;
    const filters = page.filters ?? {};
    // 页面上下文与筛选里的范围字段统一成同一组键，后端按同一协议读取。
    const periodCode = page.period_code ?? filters.period_code ?? "";
    const periodName = page.period_name ?? filters.period_name ?? "";
    const year = page.year ?? filters.year ?? "";
    const quarter = page.quarter ?? filters.quarter ?? "";
    const deptId = page.dept_id ?? filters.dept_id ?? "";
    const deptName = page.dept_name ?? filters.dept_name ?? "";
    return {
      ...Object.fromEntries(
        Object.entries(page).filter(([, value]) => value !== undefined && value !== "")
      ),
      filters: Object.keys(filters).length ? filters : undefined,
      period_code: periodCode || undefined,
      period_name: periodName || undefined,
      year: year || undefined,
      quarter: quarter || undefined,
      dept_id: deptId || undefined,
      dept_name: deptName || undefined,
      // 场景只描述入口来源；会话归属与授权仍由后端按登录会话判定。
      scene,
      identity_key: identityKey.value,
    };
  }

  /** 会话所属场景：旧会话没有该字段时按完整问答页归类。 */
  function sceneOf(session: AgentSession): string {
    return String(session.page_context?.scene || "assistant");
  }

  /** 某个入口自己的会话索引：不继承其他入口的聊天记录。 */
  function sessionsFor(scene: AgentScene): AgentSession[] {
    return sessions.value.filter((item) => sceneOf(item) === scene);
  }

  async function ensureIdentity() {
    if (identityKey.value) return;
    await syncIdentity();
  }

  /** 重新读取当前业务身份；身份变化时丢弃所有入口的会话，防止跨身份读取历史消息。 */
  async function syncIdentity(): Promise<void> {
    const owner = ownerId.value;
    try {
      const { default: PerfIdentityAPI } = await import("@/api/module_perf/identity");
      const response = await PerfIdentityAPI.options();
      if (owner !== ownerId.value) return;
      const active = response.data?.data?.active || "";
      if (identityKey.value && identityKey.value !== active) {
        stopAll();
        sessions.value = [];
        for (const state of channelList()) {
          state.sessionId = "";
          state.title = "";
          state.messages = [];
          state.error = "";
          state.suggestions = [];
          state.suggestionsKey = "";
          state.brief = null;
        }
      }
      identityKey.value = active;
    } catch {
      // 身份查询失败不影响问答；后端仍按登录会话鉴权，身份变更会返回 409。
    }
  }

  /** 绑定登录账号；账号变化即清空所有入口的会话、消息、任务与身份缓存。 */
  function bindOwner(userId: number) {
    if (ownerId.value && ownerId.value !== userId) reset();
    ownerId.value = userId;
  }

  /** 记录本次简报对应的身份/周期键与数据修订号；数据或身份变化后不再命中。 */
  function setBrief(scene: AgentScene, key: string, revision: number) {
    channel(scene).brief = { key, revision };
  }

  function reset() {
    stopAll();
    for (const state of channelList()) Object.assign(state, emptyChannel(state.scene));
    channelsStateClear();
    sessions.value = [];
    sessionsLoading.value = false;
    identityKey.value = "";
    try {
      const all = JSON.parse(sessionStorage.getItem(CHANNEL_STORAGE_KEY) || "{}");
      delete all[String(ownerId.value)];
      sessionStorage.setItem(CHANNEL_STORAGE_KEY, JSON.stringify(all));
    } catch {
      // 存储不可用时忽略
    }
  }

  function channelsStateClear() {
    for (const key of Object.keys(channels)) delete channels[key];
  }

  function stopAll() {
    for (const state of channelList()) {
      state.version++;
      state.controller?.abort();
      state.controller = null;
      state.busy = false;
    }
  }

  /** 快捷提问只由页面决定；身份/权限仍由后端按登录会话过滤。 */
  function suggestionKey(scene: AgentScene): string {
    const page = agentPageContext as Record<string, any>;
    return JSON.stringify({
      page: page.page ?? "",
      path: page.path ?? "",
      scene,
      filters: page.filters ?? {},
    });
  }

  function localizeSuggestion(item: AgentSuggestion): AgentSuggestion {
    const labelKey = `aiAgent.suggestions.${item.id}.label`;
    const promptKey = `aiAgent.suggestions.${item.id}.prompt`;
    return {
      ...item,
      label: i18n.global.te(labelKey) ? $t(labelKey) : item.label,
      prompt: i18n.global.te(promptKey) ? $t(promptKey) : item.prompt,
    };
  }

  /** 重新获取某个入口的快捷提问；失败时保持空列表，不影响正常问答。 */
  async function loadSuggestions(scene: AgentScene, force = false): Promise<void> {
    const state = channel(scene);
    const key = suggestionKey(scene);
    if (!force && key === state.suggestionsKey) return;
    let ok = false;
    try {
      const response = await AgentAPI.suggestions(contextPayload(scene));
      if (channel(scene) !== state) return;
      state.suggestions = (response.data?.data?.items ?? []).map(localizeSuggestion);
      ok = true;
    } catch {
      state.suggestions = [];
    } finally {
      // 失败不记住页面键，下次打开或切页仍会重试。
      state.suggestionsKey = ok ? key : "";
    }
  }

  async function loadSessions() {
    sessionsLoading.value = true;
    try {
      const response = await AgentAPI.listSessions({ page_no: 1, page_size: 50 });
      sessions.value = response.data?.data?.items ?? [];
      restoreChannels();
    } finally {
      sessionsLoading.value = false;
    }
  }

  /** 刷新后按账号记忆恢复各入口的会话；只恢复仍存在且场景匹配的会话。 */
  function restoreChannels() {
    const saved = readChannelSessions(ownerId.value);
    for (const [scene, sessionId] of Object.entries(saved)) {
      const state = channel(scene as AgentScene);
      if (state.sessionId || !sessionId) continue;
      const row = sessions.value.find((item) => item.session_id === sessionId);
      if (row && sceneOf(row) === scene) state.sessionId = sessionId;
    }
  }

  async function createSession(
    scene: AgentScene,
    title = "",
    extraContext: Record<string, unknown> = {}
  ): Promise<string> {
    const state = channel(scene);
    const version = state.version;
    const response = await AgentAPI.createSession({
      title,
      page_context: { ...contextPayload(scene), ...extraContext, scene },
    });
    const session = response.data?.data;
    if (version !== state.version) return "";
    if (!session) throw new Error($t("aiAgent.errors.createSession"));
    sessions.value = [session, ...sessions.value];
    state.sessionId = session.session_id;
    state.title = session.title || "";
    writeChannelSession(ownerId.value, scene, session.session_id);
    state.messages = [];
    writeChannelSession(ownerId.value, scene, session.session_id);
    return session.session_id;
  }

  async function openSession(scene: AgentScene, sessionId: string) {
    const state = channel(scene);
    // 切换会话即终止本入口上一轮：旧流的事件不得写入新会话的消息列表。
    stop(scene);
    const version = state.version;
    const response = await AgentAPI.sessionDetail(sessionId);
    if (version !== state.version) return;
    const session = response.data?.data;
    if (!session) throw new Error($t("aiAgent.errors.sessionNotFound"));
    if (sceneOf(session) !== scene) {
      throw new Error($t("aiAgent.errors.sessionOtherEntry"));
    }
    state.sessionId = session.session_id;
    state.title = session.title || "";
    writeChannelSession(ownerId.value, scene, session.session_id);
    const rows = session.messages ?? [];
    state.messages = rows.map((row, i) => {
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
    state.error = "";
  }

  function newSession(scene: AgentScene) {
    const state = channel(scene);
    stop(scene);
    state.sessionId = "";
    state.title = "";
    state.messages = [];
    state.error = "";
    writeChannelSession(ownerId.value, scene, "");
  }

  async function removeSession(sessionId: string) {
    await AgentAPI.deleteSessions([sessionId]);
    sessions.value = sessions.value.filter((item) => item.session_id !== sessionId);
    for (const state of channelList()) {
      if (state.sessionId === sessionId) newSession(state.scene);
    }
  }

  async function renameSession(sessionId: string, title: string) {
    const response = await AgentAPI.updateSession(sessionId, { title });
    const updated = response.data?.data;
    sessions.value = sessions.value.map((item) =>
      item.session_id === sessionId ? { ...item, ...updated } : item
    );
    for (const state of channelList()) {
      if (state.sessionId === sessionId) state.title = title;
    }
  }

  async function refreshSessions(scene: AgentScene) {
    const owner = ownerId.value;
    try {
      const response = await AgentAPI.listSessions({ page_no: 1, page_size: 50 });
      if (owner !== ownerId.value) return;
      sessions.value = response.data?.data?.items ?? [];
      const state = channel(scene);
      const active = sessions.value.find((item) => item.session_id === state.sessionId);
      if (active) state.title = active.title || state.title;
    } catch {
      // 列表刷新失败不打断对话
    }
  }

  /** 显式转交：只带必要的上一条问答与页面范围，不复制整段聊天历史。 */
  function handoffTo(scene: AgentScene, to: AgentScene) {
    const source = channel(scene);
    const lastUser = [...source.messages].reverse().find((item) => item.role === "user");
    const lastAssistant = [...source.messages]
      .reverse()
      .find((item) => item.role === "assistant" && item.content.trim());
    if (!lastUser) return null;
    const target = channel(to);
    target.handoff = {
      from: scene,
      question: lastUser.content.slice(0, 1000),
      answer: (lastAssistant?.content ?? "").slice(0, 2000),
      context: contextPayload(scene),
    };
    return target.handoff;
  }

  async function send(scene: AgentScene, text: string, extraContext: Record<string, unknown> = {}) {
    const state = channel(scene);
    const content = text.trim();
    if (!content || state.busy) return;
    state.error = "";
    state.busy = true;
    const activeController = new AbortController();
    state.controller = activeController;
    state.version++;
    const version = state.version;
    const isCurrent = () => state.controller === activeController && state.version === version;
    // 一次性上下文：显式转交内容只服务这一次提问，避免长期污染后续请求。
    const handoff = state.handoff;
    state.handoff = null;
    let setupFailed = false;
    try {
      await ensureIdentity();
      if (!isCurrent()) return;
      // 一次性上下文（如风险追问标记）只服务本轮请求，不写入新会话的 page_context；
      // 否则后续无关提问会一直继承 followup 标记。
      if (!state.sessionId) await createSession(scene, "");
    } catch {
      setupFailed = true;
    }
    if (!isCurrent()) return;
    const sessionId = state.sessionId;
    const pageContext = {
      ...contextPayload(scene),
      ...extraContext,
      ...(handoff ? { handoff } : {}),
      identity_key: identityKey.value,
    };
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
    state.liveReplyId = assistant.id;
    state.messages = [...state.messages, userMessage, assistant];
    // 页面可补充周期、范围等上下文；本轮用户显式指定的范围优先于页面默认值。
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

    // 旧请求可能在用户停止并重新提问后才结束；只有本入口的当前请求能改写忙碌状态。
    const finish = () => {
      // 收尾前必须落盘最后一帧缓冲，否则流式正文与最终答案不一致。
      cancelFrame();
      flush();
      assistant.state = assistant.stopped ? "cancelled" : assistant.error ? "failed" : "completed";
      assistant.pending = false;
      if (!isCurrent()) return;
      state.busy = false;
      state.controller = null;
      if (sessionId) void refreshSessions(scene);
    };

    if (setupFailed) {
      assistant.error = state.error = $t("aiAgent.errors.setupFailed");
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
              mergeStep(assistant, event as unknown as AgentTraceStep);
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
                state.error = assistant.error;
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
            state.error = message;
          },
          onDone() {
            finish();
          },
          onIncomplete() {
            if (!isCurrent()) return;
            assistant.error ||=
              assistant.content || buffered
                ? $t("aiAgent.errors.disconnectedPartial")
                : $t("aiAgent.errors.disconnected");
            state.error = assistant.error;
            finish();
          },
        },
        activeController.signal
      );
    } catch (exc: any) {
      if (!isCurrent()) return;
      assistant.error ||=
        exc instanceof TypeError
          ? $t("aiAgent.errors.disconnected")
          : exc?.message || $t("aiAgent.errors.requestFailed");
      state.error = assistant.error || "";
      finish();
    }
  }

  function stop(scene: AgentScene) {
    const state = channel(scene);
    state.version++;
    const active = state.controller;
    state.controller = null;
    const pending = state.messages.find((item) => item.pending);
    if (pending) {
      pending.stopped = true;
      pending.error ||= $t("aiAgent.errors.stopped");
    }
    active?.abort();
    state.busy = false;
  }

  async function retry(scene: AgentScene, messageId?: string | number) {
    if (messageId == null) return;
    const state = channel(scene);
    const index = state.messages.findIndex((item) => String(item.id) === String(messageId));
    const message = state.messages[index];
    if (!message?.question || state.busy) return;
    state.messages = state.messages.filter(
      (_, position) => position !== index && (message.role === "user" || position !== index - 1)
    );
    // 重试沿用原始范围，但不重复投递已经消费过的一次性转交上下文。
    const retryContext = { ...((message.retryContext ?? {}) as Record<string, unknown>) };
    delete retryContext.handoff;
    await send(scene, message.question, retryContext);
  }

  async function loadTasks(scene: AgentScene) {
    const state = channel(scene);
    state.tasksLoading = true;
    try {
      const response = await AgentAPI.tasks.list();
      state.tasks = response.data?.data ?? [];
    } finally {
      state.tasksLoading = false;
    }
  }

  async function createTask(scene: AgentScene, text: string) {
    const state = channel(scene);
    const content = text.trim();
    if (!content) return;
    await ensureIdentity();
    if (!state.sessionId) await createSession(scene);
    await AgentAPI.tasks.create({
      session_id: state.sessionId,
      message: content,
      page_context: contextPayload(scene),
    });
    await loadTasks(scene);
  }

  async function cancelTask(scene: AgentScene, taskId: string) {
    await AgentAPI.tasks.cancel(taskId);
    await loadTasks(scene);
  }

  async function resumeTask(scene: AgentScene, taskId: string) {
    await AgentAPI.tasks.resume(taskId);
    await loadTasks(scene);
  }

  const assistantChannel = computed(() => channel("assistant"));

  return {
    sessions,
    sessionsLoading,
    identityKey,
    ownerId,
    channels,
    channel,
    channelList,
    sessionsFor,
    activeSessionOf,
    sceneOf,
    runStateOf,
    stateForScene,
    traceOf,
    assistantChannel,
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
    handoffTo,
    send,
    stop,
    retry,
    loadTasks,
    createTask,
    cancelTask,
    resumeTask,
  };
});
