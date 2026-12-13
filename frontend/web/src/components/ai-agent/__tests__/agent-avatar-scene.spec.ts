import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import type { AgentScene } from "../context";
import AgentAvatar from "../AgentAvatar.vue";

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

function mountAvatar(props: Record<string, unknown>) {
  return mount(AgentAvatar, { props });
}

describe("AgentAvatar 场景与状态", () => {
  it("每个入口各渲染自己的场景类，配色互不串用", () => {
    for (const scene of SCENES) {
      const wrapper = mountAvatar({ scene });
      expect(wrapper.classes()).toContain(`is-${scene}`);
      const other = SCENES.filter((item) => item !== scene);
      for (const item of other) expect(wrapper.classes()).not.toContain(`is-${item}`);
    }
  });

  it("运行、失败与完成动效跟随同一个场景实例", async () => {
    const wrapper = mountAvatar({ scene: "strategy", state: "thinking" });
    expect(wrapper.classes()).toContain("is-strategy");
    expect(wrapper.classes()).toContain("is-running");

    await wrapper.setProps({ state: "completed" });
    expect(wrapper.classes()).toContain("is-complete");
    expect(wrapper.attributes("data-state")).toBe("completed");

    const failed = mountAvatar({ scene: "data", state: "failed" });
    expect(failed.classes()).toContain("is-data");
    expect(failed.classes()).toContain("is-failed");
  });

  it("默认没有运行态，历史会话回挂载不会误触发完成微笑", () => {
    const wrapper = mountAvatar({ scene: "floating", state: "completed" });
    expect(wrapper.classes()).not.toContain("is-complete");
  });
});
