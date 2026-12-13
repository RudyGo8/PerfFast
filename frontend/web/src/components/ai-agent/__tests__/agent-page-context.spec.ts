import { mount } from "@vue/test-utils";
import { defineComponent, h, nextTick, ref } from "vue";
import { describe, expect, it } from "vitest";

import { agentPageContext, resetAgentPageContext, useAgentBusinessContext } from "../context";

describe("useAgentBusinessContext", () => {
  it("发布页面当前筛选，并在筛选变化时更新快照", async () => {
    resetAgentPageContext();
    const period = ref("26H1");
    const dept = ref<number | undefined>(7);
    const Host = defineComponent({
      setup() {
        useAgentBusinessContext(() => ({
          period_code: period.value,
          dept_id: dept.value,
          filters: dept.value ? { dept_id: String(dept.value) } : undefined,
        }));
        return () => h("div");
      },
    });
    const wrapper = mount(Host);
    expect(agentPageContext.period_code).toBe("26H1");
    expect(agentPageContext.dept_id).toBe(7);

    period.value = "26H2";
    dept.value = 22;
    await nextTick();
    expect(agentPageContext.period_code).toBe("26H2");
    expect(agentPageContext.filters).toEqual({ dept_id: "22" });

    // 离开页面即清空业务范围，防止旧筛选污染下一个页面
    wrapper.unmount();
    expect(agentPageContext.period_code).toBeUndefined();
    expect(agentPageContext.dept_id).toBeUndefined();
  });

  it("忽略空值与空数组，不把占位符发给后端", async () => {
    resetAgentPageContext();
    const Host = defineComponent({
      setup() {
        useAgentBusinessContext(() => ({
          period_code: "  ",
          dept_id: undefined,
          org_scope: [],
        }));
        return () => h("div");
      },
    });
    mount(Host);
    expect(agentPageContext.period_code).toBeUndefined();
    expect(agentPageContext.dept_id).toBeUndefined();
    expect(agentPageContext.org_scope).toBeUndefined();
  });
});
