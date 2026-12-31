import { mount } from "@vue/test-utils";
import { defineComponent, ref } from "vue";
import { describe, expect, it, vi } from "vitest";
import AgentDockDrawer from "../AgentDockDrawer.vue";
import AgentWorkspace from "../AgentWorkspace.vue";

vi.mock("../AgentLauncher.vue", () => ({
  default: { props: ["suspended"], template: '<button v-if="!suspended" class="launcher" />' },
}));

describe("专业助手停靠", () => {
  it("只占用一个侧栏，关闭或卸载时释放空间", async () => {
    const wrapper = mount(
      defineComponent({
        components: { AgentWorkspace, AgentDockDrawer },
        setup: () => ({ first: ref(false), second: ref(false), mounted: ref(true) }),
        template: `<AgentWorkspace>
        <button id="first" @click="first = true" />
        <button id="second" @click="second = true" />
        <button id="remove" @click="mounted = false" />
        <AgentDockDrawer v-model="first" title="智析" />
        <AgentDockDrawer v-if="mounted" v-model="second" title="智数" />
      </AgentWorkspace>`,
      }),
      { attachTo: document.body, global: { stubs: { FaSvgIcon: true } } }
    );
    try {
      const dock = wrapper.get(".agent-ai-dock");
      expect(dock.isVisible()).toBe(false);
      await wrapper.get("#first").trigger("click");
      expect(dock.isVisible()).toBe(true);
      expect(dock.text()).toContain("智析");
      expect(wrapper.find(".launcher").exists()).toBe(false);
      await wrapper.get("#second").trigger("click");
      expect(dock.findAll(".agent-drawer")).toHaveLength(1);
      expect(dock.text()).toContain("智数");
      await dock.get("button").trigger("click");
      expect(dock.isVisible()).toBe(false);
      expect(wrapper.find(".launcher").exists()).toBe(true);
      await wrapper.get("#second").trigger("click");
      await wrapper.get("#remove").trigger("click");
      expect(dock.isVisible()).toBe(false);
    } finally {
      wrapper.unmount();
    }
  });
});
