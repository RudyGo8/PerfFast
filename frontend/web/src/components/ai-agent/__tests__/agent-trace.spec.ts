import ElementPlus from "element-plus";
import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AgentTrace from "../AgentTrace.vue";

const task = (overrides: Record<string, any>) => ({
  task_id: "a1",
  agent: "index",
  title: "智标",
  step_ids: ["s1"],
  dependencies: [],
  status: "pending",
  tool_names: [],
  evidence_count: 0,
  duration_ms: 0,
  ...overrides,
});

function mountTrace(message: Record<string, any>) {
  return mount(AgentTrace, {
    props: {
      message: { session_id: "s1", role: "assistant", content: "结论", extra: {}, ...message },
    },
    global: { plugins: [ElementPlus] },
  });
}

describe("agent trace", () => {
  it("shows the real task decomposition with dependencies and skill versions", () => {
    const wrapper = mountTrace({
      pending: false,
      tasks: [
        task({ status: "completed", duration_ms: 1200, evidence_count: 2 }),
        task({
          task_id: "a2",
          agent: "contract",
          title: "智约",
          step_ids: ["s2"],
          dependencies: ["a1"],
        }),
      ],
      trace: { skills: [{ name: "index-management", version: "1.0.0", agent: "index" }] },
    });
    const text = wrapper.text();
    expect(text).toContain("分工");
    expect(text).toContain("智标");
    expect(text).toContain("智约");
    expect(text).toContain("等待 智标");
    expect(text).toContain("1.2s");
    expect(text).toContain("index-management v1.0.0");
  });

  it("labels the running subagent instead of a generic stage", () => {
    const wrapper = mountTrace({
      pending: true,
      tasks: [task({ status: "running" })],
      stages: [{ stage: "execute", status: "running" }],
      steps: [
        {
          type: "tool",
          step_id: "s1",
          tool: "perf_query_indexes",
          agent: "index",
          status: "running",
        },
      ],
    });
    expect(wrapper.text()).toContain("智标正在执行");
  });
});
