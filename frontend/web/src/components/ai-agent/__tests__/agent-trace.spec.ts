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
    // 子任务尚未全部结束，不能写成协同完成。
    expect(text).toContain("AI 智汇部分完成");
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

  it("shows a normal result summary and keeps technical details in the advanced layer", () => {
    const wrapper = mountTrace({
      pending: false,
      evidence: [
        {
          metric: "销售额",
          subject: "A1",
          value: "120",
          unit: "万",
          verification_status: "verified",
        },
      ],
      trace: {
        agents: ["manager", "index"],
        execution_level: "L2",
        plan_mode: "fast",
        model: "glm-5.3",
        duration_ms: 1500,
        token_usage: { model: "glm-5.3", total_tokens: 321 },
        budget: {
          max_models: 12,
          max_tools: 24,
          max_tokens: 64000,
          max_seconds: 180,
          used: { models: 1, tools: 2, tokens: 321, seconds: 1.5 },
        },
        deduped_steps: 1,
        grounding: "fallback_error",
        memory: {
          retrieved: 3,
          matched: 2,
          injected: 1,
          filtered: 1,
          source_invalid: 1,
          cited: 1,
          tokens: 45,
          vector_used: false,
          items: [
            {
              memory_id: "m1",
              title: "报表单位",
              kind: "semantic",
              scope: "personal",
              trust_level: "user_confirmed",
              version: 1,
              score: 1,
            },
          ],
        },
      },
    });
    const text = wrapper.text();
    expect(text).toContain("AI 智标已降级");
    expect(text).toContain("证据 1 项");
    expect(text).toContain("回答模型异常");
    expect(text).toContain("L2 · 跨域协作");
    expect(text).toContain("模型 1 次 · 工具 2 次");
    expect(text).toContain("模型 1/12");
    expect(text).toContain("来源失效 1");
    expect(text).toContain("1 个只读步骤复用了已有结果");
  });

  it("single specialty agent shows its own identity, not 智汇", () => {
    const wrapper = mountTrace({
      pending: false,
      steps: [
        {
          type: "tool",
          step_id: "s1",
          tool: "perf_analytics_risks",
          agent: "analytics",
          status: "completed",
        },
      ],
      trace: { agents: ["manager", "analytics"], plan_mode: "fast", execution_level: "L0" },
    });
    const text = wrapper.text();
    expect(text).toContain("AI 智析分析完成");
    expect(text).not.toContain("由 智汇");
  });

  it("multi-agent collaboration is coordinated by 智汇 and lists real participants", () => {
    const wrapper = mountTrace({
      pending: false,
      tasks: [
        task({ status: "completed" }),
        task({
          task_id: "a2",
          agent: "contract",
          title: "智约",
          step_ids: ["s2"],
          status: "completed",
        }),
      ],
      steps: [
        { type: "tool", step_id: "s1", agent: "index", status: "completed" },
        { type: "tool", step_id: "s2", agent: "contract", status: "completed" },
      ],
      trace: { agents: ["manager", "index", "contract"] },
    });
    const text = wrapper.text();
    expect(text).toContain("AI 智汇协同完成");
    expect(text).toContain("参与");
    expect(text).toContain("智标");
    expect(text).toContain("智约");
    expect(wrapper.findAll(".agent-trace__participant .agent-ai-avatar")).toHaveLength(3);
    expect(wrapper.find(".agent-trace__participant .is-agent-index").exists()).toBe(true);
    expect(wrapper.find(".agent-trace__participant .is-agent-contract").exists()).toBe(true);
  });

  it("manager-only general answer shows 智汇 · 回答完成", () => {
    const wrapper = mountTrace({
      pending: false,
      trace: { agents: ["manager"], intent: { intent: "general" } },
    });
    expect(wrapper.text()).toContain("AI 智汇回答完成");
  });

  it("partial failures keep the real status instead of a fake success", () => {
    const partial = mountTrace({
      pending: false,
      steps: [
        { type: "tool", step_id: "s1", agent: "analytics", status: "completed" },
        { type: "tool", step_id: "s2", agent: "analytics", status: "failed" },
      ],
      trace: { agents: ["manager", "analytics"] },
    });
    expect(partial.text()).toContain("AI 智析部分完成");
    expect(partial.text()).not.toContain("AI 智析分析完成");

    const failed = mountTrace({
      pending: false,
      steps: [{ type: "tool", step_id: "s1", agent: "analytics", status: "failed" }],
      trace: { agents: ["manager", "analytics"] },
    });
    expect(failed.text()).toContain("AI 智析失败");
  });

  it("manager-only tool execution shows analysis, not a generic answer", () => {
    const wrapper = mountTrace({
      pending: false,
      steps: [{ type: "tool", step_id: "s1", agent: "manager", status: "completed" }],
      trace: { agents: ["manager"] },
    });
    expect(wrapper.text()).toContain("AI 智汇分析完成");
  });

  it("keeps trace folded while streaming and merges verification stages", async () => {
    const wrapper = mountTrace({
      pending: true,
      stages: [{ stage: "verify", status: "running" }],
      steps: [
        { type: "step", step_id: "verify", node: "核验", status: "running" },
        {
          type: "tool",
          step_id: "x",
          tool: "query",
          status: "failed",
          duration_ms: 12,
          error: "private",
        },
      ],
    });
    expect(wrapper.find("details").element.open).toBe(false);
    expect(wrapper.get(".agent-trace__live").text()).toBeTruthy();
    expect(wrapper.findAll("li")).toHaveLength(2);
    expect(wrapper.text()).toContain("12 ms");
    expect(wrapper.text()).not.toContain("private");
    await wrapper.setProps({ message: { ...wrapper.props("message"), pending: false } });
    expect(wrapper.find("details").element.open).toBe(false);
    expect(wrapper.text()).not.toContain("进行中");
  });
});
