import ElementPlus from "element-plus";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it, vi } from "vitest";

import AgentThread from "../AgentThread.vue";
import { useAgentStore } from "@stores";

const evidence = [
  {
    metric: "销售额",
    subject: "A1",
    period: "2026-10",
    value: "120",
    unit: "万",
    verification_status: "verified",
  },
];

function mountThread(compact: boolean) {
  const store = useAgentStore();
  store.channel("floating").messages = [
    { id: "m1", role: "user", content: "本月销售如何", session_id: "s1", extra: {} },
    {
      id: "m2",
      role: "assistant",
      content: "销售额如下",
      evidence,
      pending: false,
      session_id: "s1",
      extra: {},
    },
  ];
  return mount(AgentThread, {
    props: { compact, scene: "floating" },
    global: {
      plugins: [ElementPlus],
      stubs: {
        FaMarkdownRenderer: { template: '<div class="markdown-stub" />' },

        FaECharts: { template: '<div class="chart-stub" />' },
      },
    },
  });
}

describe("AgentThread compact propagation", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      }
    );
    setActivePinia(createPinia());
  });

  it("marks the compact surface and forwards compact to the result renderer", () => {
    const wrapper = mountThread(true);
    expect(wrapper.classes()).toContain("agent-ai-compact");
    const renderer = wrapper.findComponent({ name: "AgentResultRenderer" });
    expect(renderer.exists()).toBe(true);
    expect(renderer.props("compact")).toBe(true);
  });

  it("keeps the full assistant surface at the default density", () => {
    const wrapper = mountThread(false);
    expect(wrapper.classes()).not.toContain("agent-ai-compact");
    expect(wrapper.findComponent({ name: "AgentResultRenderer" }).props("compact")).toBe(false);
  });

  it("uses the real executing agent for the answer avatar and completion label", () => {
    const store = useAgentStore();
    store.channel("floating").messages = [
      { id: "m1", role: "user", content: "当前有什么风险", session_id: "s1", extra: {} },
      {
        id: "m2",
        role: "assistant",
        content: "风险如下",
        pending: false,
        session_id: "s1",
        extra: {},
        trace: { agents: ["manager", "analytics"] },
        steps: [{ type: "tool", step_id: "s1", agent: "analytics", status: "completed" }],
      },
    ];
    const wrapper = mount(AgentThread, {
      props: { compact: true, scene: "floating" },
      global: {
        plugins: [ElementPlus],
        stubs: {
          FaMarkdownRenderer: { template: '<div class="markdown-stub" />' },

          FaECharts: { template: '<div class="chart-stub" />' },
        },
      },
    });
    const avatar = wrapper.find(".agent-chat__assistant .agent-thread__avatar");
    expect(avatar.classes()).toContain("is-agent-analytics");
    expect(avatar.classes()).not.toContain("is-agent-manager");
    // 完成状态由 Trace 摘要展示，避免回答底部重复一份身份文案。
    expect(wrapper.find(".agent-chat__done").exists()).toBe(false);
  });
});
