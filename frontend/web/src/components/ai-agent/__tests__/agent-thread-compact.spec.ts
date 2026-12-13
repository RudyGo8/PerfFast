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
        AgentTrace: { template: '<div class="trace-stub" />' },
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
});
