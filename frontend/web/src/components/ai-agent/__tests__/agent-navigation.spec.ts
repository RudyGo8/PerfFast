import ElementPlus from "element-plus";
import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";

const push = vi.fn();
vi.mock("vue-router", () => ({ useRouter: () => ({ push }) }));

import AgentArtifacts from "../AgentArtifacts.vue";

function mountArtifacts(items: Record<string, any>[]) {
  return mount(AgentArtifacts, {
    props: {
      artifacts: [
        {
          artifact_id: "nav-1",
          type: "navigation",
          title: "可以打开这些页面",
          status: "verified",
          data: { items },
        },
      ],
    },
    global: { plugins: [ElementPlus] },
  });
}

describe("AgentArtifacts navigation", () => {
  it("renders backend navigation items and jumps to the given path", async () => {
    const wrapper = mountArtifacts([
      { title: "指标库", path: "/index/library", subtitle: "指标管理", reason: "菜单名称匹配" },
    ]);
    expect(wrapper.text()).toContain("指标库");
    expect(wrapper.text()).toContain("指标管理 / 指标库");
    expect(wrapper.get("small").attributes("title")).toBe("/index/library");
    await wrapper.find("button").trigger("click");
    expect(push).toHaveBeenCalledWith("/index/library");
  });

  it("never jumps to a non-absolute path", async () => {
    push.mockClear();
    const wrapper = mountArtifacts([{ title: "站外", path: "https://example.com" }]);
    await wrapper.find("button").trigger("click");
    expect(push).not.toHaveBeenCalled();
  });
});
