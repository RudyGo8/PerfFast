import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { AgentScene } from "../context";
import AgentAvatar from "../AgentAvatar.vue";
import { AGENT_BRANDS, type AgentIdentity } from "../scenes";

const SCENES: AgentScene[] = [
  "floating",
  "assistant",
  "workbench",
  "embedded",
  "strategy",
  "data",
  "index",
  "contract",
  "evaluation",
];

const SCENE_AGENTS: Record<AgentScene, AgentIdentity> = {
  floating: "manager",
  assistant: "manager",
  workbench: "analytics",
  embedded: "analytics",
  strategy: "analytics",
  data: "data",
  index: "index",
  contract: "contract",
  evaluation: "evaluation",
};

const IDENTITIES = Object.keys(AGENT_BRANDS) as AgentIdentity[];

function mountAvatar(props: Record<string, unknown>) {
  return mount(AgentAvatar, { props });
}

describe("AgentAvatar 场景与状态", () => {
  it("每个入口按归属 Agent 渲染身份类，八个身份互不串色", () => {
    for (const scene of SCENES) {
      const agent = SCENE_AGENTS[scene];
      const wrapper = mountAvatar({ scene });
      expect(wrapper.classes()).toContain(`is-${scene}`);
      expect(wrapper.classes()).toContain(`is-agent-${agent}`);
      for (const item of IDENTITIES.filter((name) => name !== agent)) {
        expect(wrapper.classes()).not.toContain(`is-agent-${item}`);
      }
    }
  });

  it("回答头像可显式传入真实执行 Agent，覆盖入口场景配色", () => {
    const wrapper = mountAvatar({ scene: "assistant", agent: "analytics" });
    expect(wrapper.classes()).toContain("is-assistant");
    expect(wrapper.classes()).toContain("is-agent-analytics");
    expect(wrapper.classes()).not.toContain("is-agent-manager");
  });

  it("八种身份都能独立渲染", () => {
    for (const agent of IDENTITIES) {
      const wrapper = mountAvatar({ agent });
      expect(wrapper.classes()).toContain(`is-agent-${agent}`);
    }
  });

  it("运行、失败与完成动效跟随同一个场景实例", async () => {
    const wrapper = mountAvatar({ scene: "strategy", state: "thinking" });
    expect(wrapper.classes()).toContain("is-strategy");
    expect(wrapper.classes()).toContain("is-agent-analytics");
    expect(wrapper.classes()).toContain("is-running");

    await wrapper.setProps({ state: "completed" });
    expect(wrapper.classes()).toContain("is-complete");
    expect(wrapper.attributes("data-state")).toBe("completed");

    const failed = mountAvatar({ scene: "data", state: "failed" });
    expect(failed.classes()).toContain("is-data");
    expect(failed.classes()).toContain("is-agent-data");
    expect(failed.classes()).toContain("is-failed");
  });

  it("默认没有运行态，历史会话回挂载不会误触发完成微笑", () => {
    const wrapper = mountAvatar({ scene: "floating", state: "completed" });
    expect(wrapper.classes()).not.toContain("is-complete");
  });
});
