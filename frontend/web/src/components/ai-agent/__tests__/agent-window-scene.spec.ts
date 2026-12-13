import ElementPlus from "element-plus";
import { mount } from "@vue/test-utils";
import { createPinia, setActivePinia } from "pinia";
import { beforeEach, describe, expect, it } from "vitest";
import { createMemoryHistory, createRouter } from "vue-router";

import AgentFloatingWindow from "../AgentFloatingWindow.vue";
import { useAgentStore } from "@stores";
import { sceneMeta } from "../scenes";

const router = createRouter({ history: createMemoryHistory(), routes: [] });

function mountWindow(props: Record<string, unknown>) {
  return mount(AgentFloatingWindow, {
    props: { visible: true, target: "body", ...props },
    global: {
      plugins: [ElementPlus, router],
      stubs: {
        teleport: true,
        AgentThread: {
          name: "AgentThread",
          props: ["scene", "compact"],
          template: '<div class="thread-stub" :data-scene="scene" />',
        },
        AgentTrace: { template: '<div class="trace-stub" />' },
        AgentResultRenderer: { template: '<div class="result-stub" />' },
      },
    },
  });
}

describe("悬浮助手场景身份", () => {
  beforeEach(() => {
    setActivePinia(createPinia());
  });

  it("从入口显式接收场景，标题、头像与回复线程保持同一身份", () => {
    const store = useAgentStore();
    store.channel("strategy").messages = [
      { id: "m1", role: "user", content: "当前页面有什么风险", session_id: "s1", extra: {} },
    ];
    const wrapper = mountWindow({ scene: "strategy" });
    const headAvatar = wrapper.find(".ai-head__avatar .agent-ai-avatar");
    expect(headAvatar.classes()).toContain("is-strategy");
    expect(headAvatar.classes()).toContain("is-agent-analytics");
    expect(wrapper.find("#agent-ai-title").text()).toBe(sceneMeta("strategy").panelTitle);
    expect(wrapper.find(".thread-stub").attributes("data-scene")).toBe("strategy");
  });

  it("不再按挂载位置推断场景：teleport 到 body 也不强制 floating", () => {
    const wrapper = mountWindow({ scene: "data", target: "body" });
    expect(wrapper.find(".ai-head__avatar .agent-ai-avatar").classes()).toContain("is-data");
    expect(wrapper.find(".ai-head__avatar .agent-ai-avatar").classes()).toContain("is-agent-data");
    expect(wrapper.find(".ai-head__avatar .agent-ai-avatar").classes()).not.toContain(
      "is-floating"
    );
  });

  it("默认入口仍是悬浮场景", () => {
    const wrapper = mountWindow({});
    expect(wrapper.find(".ai-head__avatar .agent-ai-avatar").classes()).toContain("is-floating");
    expect(wrapper.find(".ai-head__avatar .agent-ai-avatar").classes()).toContain(
      "is-agent-manager"
    );
  });
});
