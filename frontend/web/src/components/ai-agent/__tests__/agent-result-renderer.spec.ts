import ElementPlus from "element-plus";
import { mount } from "@vue/test-utils";
import { describe, expect, it } from "vitest";

import AgentResultRenderer from "../AgentResultRenderer.vue";

const evidence = [
  {
    metric: "销售额",
    subject: "A1",
    period: "2026-10",
    value: "120",
    unit: "万",
    verification_status: "verified",
  },
  {
    metric: "销售额",
    subject: "A1",
    period: "2026-11",
    value: "150",
    unit: "万",
    verification_status: "verified",
  },
  {
    metric: "库存",
    subject: "A1",
    period: "2026-11",
    value: "30",
    unit: "件",
    verification_status: "partial",
  },
];

function mountRenderer(props: Record<string, any>) {
  return mount(AgentResultRenderer, {
    props,
    global: {
      plugins: [ElementPlus],
      stubs: { FaECharts: { template: '<div class="chart-stub" />' } },
    },
  });
}

describe("AgentResultRenderer", () => {
  it("renders metric cards, evidence table and a line chart for period series", () => {
    const wrapper = mountRenderer({ evidence });
    expect(wrapper.text()).toContain("销售额");
    expect(wrapper.text()).toContain("120");
    expect(wrapper.find(".agent-metrics").exists()).toBe(true);
    expect(wrapper.find(".agent-evidence-table").exists()).toBe(true);
    expect(wrapper.find(".chart-stub").exists()).toBe(true);
    expect(wrapper.text()).toContain("部分核验");
  });

  it("renders nothing without evidence or knowledge", () => {
    const wrapper = mountRenderer({});
    expect(wrapper.find(".agent-result").exists()).toBe(false);
  });

  it("shows knowledge references with verification status", () => {
    const wrapper = mountRenderer({
      knowledge: [
        {
          evidence_id: "k1",
          filename: "制度.pdf",
          page_number: 2,
          verification_status: "verified",
        },
      ],
    });
    expect(wrapper.text()).toContain("制度.pdf");
    expect(wrapper.text()).toContain("第 2 页");
    expect(wrapper.text()).toContain("原文支持");
  });
});
