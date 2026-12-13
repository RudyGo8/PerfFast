import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";
import AgentAvatar from "../AgentAvatar.vue";

describe("AgentAvatar", () => {
  it("only smiles once on live completion, never on history or remount", async () => {
    const avatar = mount(AgentAvatar, { props: { state: "completed", size: 24 } });
    expect(avatar.classes()).not.toContain("is-complete");
    for (const state of ["thinking", "tool_calling", "streaming"] as const) {
      await avatar.setProps({ state });
      expect(avatar.classes()).toContain("is-running");
    }
    await avatar.setProps({ state: "completed" });
    expect(avatar.classes()).toContain("is-complete");
    await avatar.get(".ai-expression--smile").trigger("animationend");
    expect(avatar.classes()).not.toContain("is-complete");
    avatar.unmount();
    expect(mount(AgentAvatar, { props: { state: "completed" } }).classes()).not.toContain(
      "is-complete"
    );
  });

  it("clears the failure ring and rotation on cancellation", async () => {
    const avatar = mount(AgentAvatar, { props: { state: "failed" } });
    expect(avatar.classes()).toContain("is-failed");
    await avatar.setProps({ state: "thinking" });
    await avatar.setProps({ state: "cancelled" });
    expect(avatar.classes()).not.toContain("is-running");
    expect(avatar.classes()).not.toContain("is-failed");
    expect(avatar.classes()).not.toContain("is-complete");
  });
});
