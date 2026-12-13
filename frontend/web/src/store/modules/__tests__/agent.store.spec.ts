import { flushPromises } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { resetAgentPageContext, setAgentPageContext } from "@/components/ai-agent/context";

const {
  createSession,
  listSessions,
  sessionDetail,
  updateSession,
  deleteSessions,
  streamAgentChat,
  suggestions,
  tasksCreate,
  tasksList,
  identityOptions,
} = vi.hoisted(() => ({
  createSession: vi.fn(),
  listSessions: vi.fn(),
  sessionDetail: vi.fn(),
  updateSession: vi.fn(),
  deleteSessions: vi.fn(),
  streamAgentChat: vi.fn(),
  suggestions: vi.fn(),
  tasksCreate: vi.fn(),
  tasksList: vi.fn(),
  identityOptions: vi.fn(),
}));

vi.mock("@/api/module_ai/agent", () => ({
  default: {
    createSession,
    listSessions,
    sessionDetail,
    updateSession,
    deleteSessions,
    suggestions,
    tasks: { create: tasksCreate, list: tasksList, cancel: vi.fn(), resume: vi.fn() },
  },
  streamAgentChat,
}));

vi.mock("@/api/module_perf/identity", () => ({
  default: { options: identityOptions },
}));

import { useAgentStore } from "../agent.store";

const session = {
  session_id: "s1",
  title: "",
  identity: {},
  page_context: {},
  context: {},
  status: 0,
  message_count: 0,
  messages: [],
};

describe("agent store", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
    resetAgentPageContext();
    vi.clearAllMocks();
    listSessions.mockResolvedValue({ data: { data: { items: [] } } });
    createSession.mockResolvedValue({ data: { data: session } });
    identityOptions.mockResolvedValue({ data: { data: { active: "role:hrbp:2" } } });
  });

  it("tracks parallel tools, streaming and interrupted replies by scene", async () => {
    const store = useAgentStore();
    const seen: string[] = [];
    streamAgentChat.mockImplementationOnce(async (_, handlers) => {
      seen.push(store.runStateOf("data"));
      for (const [tool, status] of [
        ["a", "running"],
        ["b", "running"],
        ["a", "completed"],
        ["b", "completed"],
      ]) {
        handlers.onEvent({ type: "tool", step_id: tool, tool, status });
        seen.push(store.stateForScene("data"));
      }
      handlers.onContent("结果");
      seen.push(store.runStateOf("data"), store.stateForScene("strategy"));
      handlers.onIncomplete();
    });
    await store.send("data", "诊断");
    expect(seen).toEqual([
      "thinking",
      "tool_calling",
      "tool_calling",
      "tool_calling",
      "thinking",
      "streaming",
      "idle",
    ]);
    expect(store.runStateOf("data")).toBe("failed");
  });

  it("streams a turn and keeps trace/evidence on the assistant message", async () => {
    setAgentPageContext({ page: "perf-index", entity: "A1", title: "指标库" });
    streamAgentChat.mockImplementation(async (_payload, handlers) => {
      handlers.onEvent({ type: "intent", intent: { intent: "execute" } });
      handlers.onEvent({ type: "plan", steps: [{ step_id: "s1", tool: "search" }] });
      handlers.onEvent({ type: "tool", tool: "search", step_id: "s1", status: "running" });
      handlers.onEvent({
        type: "tool",
        tool: "search",
        step_id: "s1",
        status: "completed",
        duration_ms: 12,
      });
      handlers.onContent("结论");
      handlers.onEvent({
        type: "evidence",
        items: [{ metric: "销售额", subject: "A1", value: "10", verification_status: "verified" }],
      });
      handlers.onEvent({
        type: "done",
        trace: { model: "fake", duration_ms: 20 },
        budget: { tokens: 3 },
      });
      handlers.onDone();
    });

    const store = useAgentStore();
    await store.send("assistant", "查一下");

    const payload = streamAgentChat.mock.calls[0]![0];
    expect(payload.page_context).toMatchObject({
      page: "perf-index",
      entity: "A1",
      identity_key: "role:hrbp:2",
    });
    expect(store.channel("assistant").messages).toHaveLength(2);
    const assistant = store.channel("assistant").messages[1]!;
    expect(assistant.content).toBe("结论");
    expect(assistant.pending).toBe(false);
    expect(assistant.evidence?.[0]?.metric).toBe("销售额");
    expect(assistant.trace?.model).toBe("fake");
    expect(assistant.steps).toHaveLength(1);
    expect(assistant.steps?.[0]?.status).toBe("completed");
    expect(store.channel("assistant").busy).toBe(false);
  });

  it("keeps memory citations from the SSE event on the assistant message", async () => {
    streamAgentChat.mockImplementation(async (_payload, handlers) => {
      handlers.onEvent({
        type: "memory",
        retrieved: 2,
        injected: 1,
        filtered: 0,
        tokens: 12,
        vector_used: false,
        items: [
          {
            memory_id: "m1",
            title: "报表单位",
            kind: "semantic",
            scope: "personal",
            trust_level: "user_confirmed",
            version: 1,
            score: 0.9,
          },
        ],
      });
      handlers.onContent("结论");
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });

    const store = useAgentStore();
    await store.send("assistant", "按记忆回答");

    const assistant = store.channel("assistant").messages[1]!;
    expect(assistant.memory?.injected).toBe(1);
    expect(assistant.memory?.items[0]?.title).toBe("报表单位");
  });

  it("tracks accepted, stage and artifact events without faking agents", async () => {
    streamAgentChat.mockImplementation(async (_payload, handlers) => {
      handlers.onEvent({ type: "accepted", session_id: "s1" });
      handlers.onEvent({ type: "stage", stage: "intent", status: "running" });
      handlers.onEvent({ type: "stage", stage: "intent", status: "completed" });
      handlers.onEvent({ type: "stage", stage: "execute", status: "running" });
      handlers.onEvent({
        type: "artifact",
        artifact: {
          artifact_id: "a1",
          type: "metric_cards",
          title: "数据结果",
          status: "verified",
          data: { items: [] },
        },
      });
      // agent 事件是真实执行主体，不得并入「专业智能体」步骤列表。
      handlers.onEvent({ type: "agent", agent: "manager", status: "running" });
      handlers.onEvent({ type: "tool", tool: "search", step_id: "s1", status: "completed" });
      handlers.onContent("结论");
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });

    const store = useAgentStore();
    await store.send("assistant", "查一下");
    const assistant = store.channel("assistant").messages[1]!;
    expect(assistant.accepted).toBe(true);
    expect(assistant.stages?.map((item) => `${item.stage}:${item.status}`)).toEqual([
      "intent:completed",
      "execute:running",
    ]);
    expect(assistant.artifacts?.[0]?.type).toBe("metric_cards");
    expect(assistant.steps).toHaveLength(1);
    expect(assistant.steps?.[0]?.tool).toBe("search");
    expect(assistant.tasks).toEqual([]);
  });

  it("merges real subagent dispatch and completion by task id", async () => {
    streamAgentChat.mockImplementation(async (_payload, handlers) => {
      handlers.onEvent({ type: "accepted", session_id: "s1" });
      handlers.onEvent({
        type: "subtask",
        tasks: [
          {
            task_id: "a1",
            agent: "index",
            title: "智标",
            step_ids: ["s1"],
            dependencies: [],
            status: "pending",
            tool_names: [],
            evidence_count: 0,
            duration_ms: 0,
          },
          {
            task_id: "a2",
            agent: "contract",
            title: "智约",
            step_ids: ["s2"],
            dependencies: ["a1"],
            status: "pending",
            tool_names: [],
            evidence_count: 0,
            duration_ms: 0,
          },
        ],
      });
      handlers.onEvent({ type: "agent", agent: "index", status: "running", task_id: "a1" });
      handlers.onEvent({
        type: "agent",
        agent: "index",
        status: "completed",
        task_id: "a1",
        duration_ms: 120,
        evidence_count: 2,
        tools: ["index_query"],
      });
      // Manager 的起止不生成子任务，避免把汇总者伪装成一个执行单元。
      handlers.onEvent({ type: "agent", agent: "manager", status: "completed" });
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });

    const store = useAgentStore();
    await store.send("assistant", "跨域查询");
    const tasks = store.channel("assistant").messages[1]!.tasks ?? [];
    expect(tasks.map((item) => `${item.title}:${item.status}`)).toEqual([
      "智标:completed",
      "智约:pending",
    ]);
    expect(tasks[0]?.duration_ms).toBe(120);
    expect(tasks[0]?.evidence_count).toBe(2);
    expect(tasks[1]?.dependencies).toEqual(["a1"]);
  });

  it("stop aborts the request and marks the pending message", async () => {
    streamAgentChat.mockImplementation(
      (_payload, _handlers, signal: AbortSignal) =>
        new Promise((_resolve, reject) => {
          signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
        })
    );
    const store = useAgentStore();
    const pending = store.send("assistant", "长任务");
    await flushPromises();
    store.stop("assistant");
    await pending;
    expect(store.channel("assistant").busy).toBe(false);
    expect(store.channel("assistant").messages[1]!.pending).toBe(false);
    expect(store.channel("assistant").messages[1]!.error).toBe("已停止生成");
  });

  it("clears session and messages when account or business identity changes", async () => {
    streamAgentChat.mockImplementation(async (_payload, handlers) => {
      handlers.onContent("回答");
      handlers.onDone();
    });
    const store = useAgentStore();
    store.bindOwner(1);
    await store.send("assistant", "问题");
    expect(store.channel("assistant").messages).toHaveLength(2);
    expect(store.channel("assistant").sessionId).toBe("s1");

    store.bindOwner(2);
    expect(store.channel("assistant").messages).toHaveLength(0);
    expect(store.channel("assistant").sessionId).toBe("");
    expect(store.identityKey).toBe("");

    await store.send("assistant", "新账号问题");
    identityOptions.mockResolvedValueOnce({ data: { data: { active: "role:other:3" } } });
    await store.syncIdentity();
    expect(store.channel("assistant").messages).toHaveLength(0);
    expect(store.channel("assistant").sessionId).toBe("");
    expect(store.identityKey).toBe("role:other:3");
  });

  it("ignores late events from a stopped request after a new turn starts", async () => {
    let firstHandlers: any;
    let releaseFirst: () => void = () => {};
    const firstStream = new Promise<void>((resolve) => {
      releaseFirst = resolve;
    });
    streamAgentChat.mockImplementationOnce(async (_payload, handlers) => {
      firstHandlers = handlers;
      await firstStream;
    });
    streamAgentChat.mockImplementationOnce(async (_payload, handlers) => {
      handlers.onContent("第二答");
      handlers.onDone();
    });

    const store = useAgentStore();
    const first = store.send("assistant", "第一问");
    await flushPromises();
    expect(firstHandlers).toBeTruthy();
    store.stop("assistant");
    await store.send("assistant", "第二问");
    expect(store.channel("assistant").messages[3]!.content).toBe("第二答");

    // 旧请求在用户已停止并重新提问后才返回：不得污染新回答或全局忙碌状态。
    firstHandlers.onContent("旧答");
    firstHandlers.onError("旧错误");
    firstHandlers.onDone();
    releaseFirst();
    await first;
    expect(store.channel("assistant").messages[1]!.content).toBe("");
    expect(store.channel("assistant").messages[3]!.content).toBe("第二答");
    expect(store.channel("assistant").busy).toBe(false);
    expect(store.channel("assistant").error).toBe("");
  });

  it("deduplicates suggestions for the same page and refreshes after navigation", async () => {
    suggestions.mockResolvedValue({
      data: { data: { items: [{ id: "todo", label: "我的待办", prompt: "我的待办" }] } },
    });
    setAgentPageContext({ page: "p1", path: "/p1" });
    const store = useAgentStore();
    await store.loadSuggestions("assistant");
    await store.loadSuggestions("assistant");
    expect(suggestions).toHaveBeenCalledTimes(1);
    expect(store.channel("assistant").suggestions).toHaveLength(1);

    setAgentPageContext({ page: "p2", path: "/p2" });
    await store.loadSuggestions("assistant");
    expect(suggestions).toHaveBeenCalledTimes(2);
  });

  it("opens an existing session and maps persisted trace", async () => {
    sessionDetail.mockResolvedValue({
      data: {
        data: {
          ...session,
          title: "历史会话",
          messages: [
            { session_id: "s1", role: "user", content: "问题", extra: {} },
            {
              session_id: "s1",
              role: "assistant",
              content: "回答",
              extra: { trace: { model: "m" }, evidence: [{ metric: "x" }], verification: [] },
            },
          ],
        },
      },
    });
    const store = useAgentStore();
    await store.openSession("assistant", "s1");
    expect(store.channel("assistant").messages).toHaveLength(2);
    expect(store.channel("assistant").messages[1]!.trace?.model).toBe("m");
    expect(store.channel("assistant").messages[1]!.evidence).toEqual([{ metric: "x" }]);
  });

  it("flushes pending text on stop and retries with the original scope", async () => {
    const store = useAgentStore();
    streamAgentChat
      .mockImplementationOnce(async (_, handlers) => {
        handlers.onContent("未核验");
        handlers.onReplace("依据");
        handlers.onContent("原文");
        store.stop("data");
        handlers.onContent("迟到");
      })
      .mockImplementationOnce(async (_, handlers) => handlers.onDone());
    await store.send("data", "统计", { period_code: "26H2" });
    const reply = store.channel("data").messages[1]!;
    expect(reply).toMatchObject({
      pending: false,
      stopped: true,
      content: "依据原文",
      state: "cancelled",
    });
    await store.retry("data", reply.id);
    expect(store.runStateOf("data")).toBe("completed");
    expect(streamAgentChat.mock.calls[1]![0].page_context).toMatchObject({
      period_code: "26H2",
      scene: "data",
    });
  });

  it("ignores session creation after stop and prevents double send", async () => {
    const store = useAgentStore();
    let resolve!: (value: unknown) => void;
    createSession.mockReturnValueOnce(
      new Promise((done) => {
        resolve = done;
      })
    );
    const first = store.send("assistant", "第一问");
    await store.send("assistant", "第二问");
    await flushPromises();
    expect(createSession).toHaveBeenCalledOnce();
    store.stop("assistant");
    resolve({ data: { data: session } });
    await first;
    expect(store.channel("assistant").sessionId).toBe("");
    expect(streamAgentChat).not.toHaveBeenCalled();
  });

  it("merges persisted tool events and restores citations and verification", async () => {
    const step = { step_id: "x", tool: "query" };
    const trace = {
      steps: [
        { ...step, type: "step", status: "running" },
        { ...step, type: "tool", status: "completed", duration_ms: 13 },
      ],
      stages: [
        { stage: "intent", status: "running" },
        { stage: "intent", status: "completed" },
      ],
      citations: [{ filename: "依据.pdf" }],
    };
    sessionDetail.mockResolvedValueOnce({
      data: {
        data: {
          ...session,
          messages: [
            { role: "user", content: "问题" },
            {
              role: "assistant",
              extra: { trace, verification: [{ metric: "X", verification_status: "verified" }] },
            },
          ],
        },
      },
    });
    const store = useAgentStore();
    await store.openSession("assistant", "s1");
    expect(store.channel("assistant").messages[1]).toMatchObject({
      question: "问题",
      steps: [{ status: "completed", duration_ms: 13 }],
      stages: [{ stage: "intent", status: "completed" }],
      knowledge: trace.citations,
      evidence: [{ verification_status: "verified" }],
    });
  });

  it("can retry a persisted question left without a response after disconnect", async () => {
    sessionDetail.mockResolvedValueOnce({
      data: {
        data: {
          ...session,
          messages: [
            { id: 1, role: "user", content: "旧问题" },
            { id: 2, role: "assistant", content: "旧回答" },
            { id: 3, role: "user", content: "中断的问题" },
          ],
        },
      },
    });
    const store = useAgentStore();
    await store.openSession("assistant", "s1");
    expect(streamAgentChat).not.toHaveBeenCalled();
    streamAgentChat.mockImplementationOnce(async (_, handlers) => {
      handlers.onEvent({ type: "step", step_id: "x", status: "running" });
      handlers.onEvent({ type: "tool", step_id: "x", tool: "query", status: "completed" });
      handlers.onContent("部分正文");
      handlers.onIncomplete();
    });
    await store.retry("assistant", 3);
    expect(store.channel("assistant").messages.map((item) => item.content)).toEqual([
      "旧问题",
      "旧回答",
      "中断的问题",
      "部分正文",
    ]);
    expect(store.channel("assistant").messages.at(-1)?.steps).toHaveLength(1);
    expect(store.channel("assistant").messages.at(-1)?.error).toContain("可能不完整");
    expect(store.channel("assistant").busy).toBe(false);
  });

  it("六种入口的运行状态互不串用，会话切换后回到 idle", async () => {
    let release!: () => void;
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    streamAgentChat.mockImplementationOnce(async (_payload, handlers) => {
      handlers.onEvent({ type: "intent", intent: { intent: "execute" } });
      await gate;
      handlers.onContent("完成");
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });

    const store = useAgentStore();
    const turning = store.send("workbench", "分析当前战略");
    await flushPromises();

    for (const scene of ["floating", "assistant", "embedded", "strategy", "data"] as const) {
      expect(store.stateForScene(scene)).toBe("idle");
    }
    expect(store.stateForScene("workbench")).toBe("thinking");

    release();
    await turning;
    expect(store.stateForScene("workbench")).toBe("completed");
    expect(store.stateForScene("data")).toBe("idle");

    // 在问答入口切换会话只影响自己的频道，不会重置或继承其他入口的状态
    sessionDetail.mockResolvedValue({ data: { data: { ...session, messages: [] } } });
    await store.openSession("assistant", "s1");
    expect(store.channel("assistant").messages).toHaveLength(0);
    expect(store.stateForScene("assistant")).toBe("idle");
    expect(store.stateForScene("workbench")).toBe("completed");
    expect(store.channel("workbench").messages).toHaveLength(2);
  });

  it("每个入口拥有独立会话索引，创建会话不会串到其他入口", async () => {
    createSession.mockResolvedValue({
      data: { data: { ...session, session_id: "s-data", page_context: { scene: "data" } } },
    });
    const store = useAgentStore();
    await store.createSession("data");
    expect(store.channel("data").sessionId).toBe("s-data");
    expect(store.channel("assistant").sessionId).toBe("");
    expect(store.sessionsFor("data").map((item) => item.session_id)).toEqual(["s-data"]);
    expect(store.sessionsFor("assistant")).toHaveLength(0);
  });

  it("转交完整助手只带必要问答与范围，且只注入一次", async () => {
    const store = useAgentStore();
    store.channel("floating").messages = [
      { id: "u1", role: "user", content: "本月风险", session_id: "s-floating", extra: {} },
      {
        id: "a1",
        role: "assistant",
        content: "有三项风险",
        session_id: "s-floating",
        extra: {},
      },
    ];
    const handoff = store.handoffTo("floating", "assistant");
    expect(handoff).toMatchObject({ from: "floating", question: "本月风险", answer: "有三项风险" });
    // 不复制原始聊天历史
    expect(store.channel("assistant").messages).toHaveLength(0);

    streamAgentChat.mockImplementationOnce(async (_, handlers) => {
      handlers.onContent("继续");
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });
    await store.send("assistant", "继续分析");
    const payload = streamAgentChat.mock.calls.at(-1)![0];
    expect(payload.page_context.handoff).toMatchObject({ from: "floating" });
    expect(store.channel("assistant").handoff).toBeNull();

    streamAgentChat.mockImplementationOnce(async (_, handlers) => handlers.onDone());
    await store.send("assistant", "再问一次");
    expect(streamAgentChat.mock.calls.at(-1)![0].page_context.handoff).toBeUndefined();
  });

  it("每次发送都取最新页面范围，旧请求保留自己的上下文快照", async () => {
    setAgentPageContext({ page: "perf-score", period_code: "26H1", dept_id: "7" });
    let firstPayload: Record<string, any> | null = null;
    let releaseFirst!: () => void;
    const firstGate = new Promise<void>((resolve) => {
      releaseFirst = resolve;
    });
    streamAgentChat
      .mockImplementationOnce(async (payload, handlers) => {
        firstPayload = payload;
        await firstGate;
        handlers.onContent("第一期结论");
        handlers.onEvent({ type: "done", trace: {}, budget: {} });
        handlers.onDone();
      })
      .mockImplementationOnce(async (_payload, handlers) => {
        handlers.onEvent({ type: "done", trace: {}, budget: {} });
        handlers.onDone();
      });

    const store = useAgentStore();
    const first = store.send("assistant", "第一期怎么看");
    await flushPromises();
    // 页面切换周期/部门后立即生效，下一次提问使用新范围
    setAgentPageContext({ page: "perf-score", period_code: "26H2", dept_id: "22" });
    releaseFirst();
    await first;
    expect(firstPayload!.page_context).toMatchObject({ period_code: "26H1", dept_id: "7" });

    await store.send("assistant", "第二期怎么看");
    const secondPayload = streamAgentChat.mock.calls.at(-1)![0];
    expect(secondPayload.page_context).toMatchObject({ period_code: "26H2", dept_id: "22" });
  });

  it("本轮显式指定的范围优先于页面筛选", async () => {
    setAgentPageContext({ page: "perf-score", period_code: "26H2", dept_id: "22" });
    streamAgentChat.mockImplementationOnce(async (_payload, handlers) => {
      handlers.onEvent({ type: "done", trace: {}, budget: {} });
      handlers.onDone();
    });
    const store = useAgentStore();
    await store.send("assistant", "看审计部", { dept_id: 4 });
    const payload = streamAgentChat.mock.calls.at(-1)![0];
    expect(payload.page_context).toMatchObject({ period_code: "26H2", dept_id: 4 });
  });
});
