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

  it("selects artifacts by the question when focusArtifacts is set", () => {
    const artifacts = [
      {
        artifact_id: "m",
        type: "metric_cards",
        title: "数据结果",
        status: "verified",
        data: { items: [{ label: "总分", value: "87", unit: "分" }] },
      },
      {
        artifact_id: "t",
        type: "table",
        title: "明细",
        status: "verified",
        data: { columns: [{ key: "name", label: "对象" }], rows: [{ name: "甲" }] },
      },
      {
        artifact_id: "c",
        type: "bar_chart",
        title: "对比",
        status: "verified",
        data: { categories: ["甲"], series: [{ name: "得分", values: [87] }] },
      },
      {
        artifact_id: "e",
        type: "evidence_list",
        title: "证据清单",
        status: "verified",
        data: { items: [] },
      },
      {
        artifact_id: "k",
        type: "checklist",
        title: "风险诊断",
        status: "verified",
        data: { items: [{ severity: "warn", message: "权重不等于 100%" }] },
      },
    ];

    const risk = mountRenderer({ artifacts, focusArtifacts: true, question: "有哪些风险？" });
    expect(risk.find(".chart-stub").exists()).toBe(false);
    expect(risk.text()).toContain("风险诊断");

    const trend = mountRenderer({ artifacts, focusArtifacts: true, question: "得分趋势如何？" });
    expect(trend.find(".chart-stub").exists()).toBe(true);
    expect(trend.text()).not.toContain("风险诊断");
    expect(trend.findAll(".agent-artifact")).toHaveLength(3);
    expect(trend.find(".agent-result__details").exists()).toBe(false);
  });

  it("keeps evidence collapsed even when only partial facts are available", () => {
    const partialOnly = [evidence[2]];
    const standard = mountRenderer({ evidence: partialOnly });
    expect(standard.find(".agent-result__details").attributes("open")).toBeUndefined();

    const collapsed = mountRenderer({ evidence: partialOnly, collapseDetails: true });
    expect(collapsed.find(".agent-result__details").attributes("open")).toBeUndefined();
  });

  it("renders backend artifacts instead of deriving from evidence", () => {
    const wrapper = mountRenderer({
      evidence,
      artifacts: [
        {
          artifact_id: "a1",
          type: "metric_cards",
          title: "数据结果",
          status: "verified",
          data: {
            items: [
              { label: "合约数量", value: "3", unit: "份", subject: "甲部门", period: "2026H2" },
            ],
          },
        },
        {
          artifact_id: "a2",
          type: "line_chart",
          title: "得分趋势",
          status: "verified",
          data: {
            categories: ["2026H1", "2026H2"],
            series: [{ name: "甲部门", values: [80, 86] }],
          },
        },
      ],
    });
    expect(wrapper.find(".agent-artifacts").exists()).toBe(true);
    expect(wrapper.text()).toContain("合约数量");
    expect(wrapper.text()).toContain("得分趋势");
    expect(wrapper.find(".chart-stub").exists()).toBe(true);
    // 有后端产物时不再用 evidence 反推旧卡片，避免重复展示。
    expect(wrapper.findAll(".agent-metric")).toHaveLength(1);
    expect(wrapper.get(".agent-result__details").attributes("open")).toBeUndefined();
    expect(wrapper.get(".agent-evidence-table").text()).toContain("销售额");
  });

  it("keeps zero statistics, omits redundant rows and empty charts, and preserves distinct details", () => {
    const row = { metric: "数量", value: "0", unit: "条" };
    const base = { status: "verified", title: "结果" };
    const table = {
      ...base,
      type: "table",
      data: { columns: [{ key: "metric" }, { key: "value" }, { key: "unit" }], rows: [row] },
    };
    const detail = {
      ...base,
      type: "table",
      data: { columns: [{ key: "name" }], rows: [{ name: "对象" }] },
    };
    const wrapper = mountRenderer({
      artifacts: [
        {
          ...base,
          type: "metric_cards",
          data: { items: [{ label: "数量", value: "0", unit: "条" }] },
        },
        table,
        detail,
        detail,
        { ...base, type: "bar_chart", data: { categories: ["甲"], series: [{ values: [0] }] } },
      ].map((a, i) => ({ ...a, artifact_id: String(i) })),
    });
    expect(wrapper.get(".agent-metric").text()).toContain("0");
    expect(wrapper.findAll("table")).toHaveLength(1);
    expect(wrapper.get("table").text()).toContain("对象");
    expect(wrapper.find(".chart-stub").exists()).toBe(false);
    expect(wrapper.findAll(".agent-artifact__head .el-tag")).toHaveLength(1);
  });

  it("hides empty knowledge placeholders", () => {
    const wrapper = mountRenderer({ knowledge: [{}, { filename: "  " }] });
    expect(wrapper.find(".agent-result").exists()).toBe(false);
  });

  it("renders nothing without evidence or knowledge", () => {
    const wrapper = mountRenderer({});
    expect(wrapper.find(".agent-result").exists()).toBe(false);
  });

  it("never presents conflicting facts as metric cards, chart points or a definite value", () => {
    const wrapper = mountRenderer({
      evidence: [
        {
          metric: "销售额",
          subject: "A1",
          period: "2026-11",
          value: "120",
          unit: "万",
          verification_status: "insufficient",
          conflicting: true,
        },
      ],
    });
    const text = wrapper.text();
    expect(text).toContain("数值冲突");
    expect(text).toContain("未展示确定数值");
    expect(wrapper.get(".agent-evidence-table tbody td:nth-child(2)").text()).toBe("—");
    expect(wrapper.find(".agent-metrics").exists()).toBe(false);
    expect(wrapper.find(".chart-stub").exists()).toBe(false);
  });

  it("degrades an unknown artifact type without hiding known artifacts", () => {
    const wrapper = mountRenderer({
      artifacts: [
        {
          artifact_id: "a1",
          type: "future_chart",
          title: "未来图表",
          status: "verified",
          data: {},
        },
        {
          artifact_id: "a2",
          type: "metric_cards",
          title: "数据结果",
          status: "verified",
          data: { items: [{ label: "合约数量", value: "3", unit: "份" }] },
        },
      ],
    });
    const text = wrapper.text();
    expect(text).toContain("暂不支持展示该产物类型");
    expect(text).toContain("future_chart");
    expect(text).toContain("合约数量");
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

  it("only streams verified facts, artifacts and citations", async () => {
    const wrapper = mountRenderer({
      pending: true,
      evidence,
      knowledge: [
        { filename: "已核验.pdf", verification_status: "verified" },
        { filename: "未核验.pdf", verification_status: "partial" },
      ],
    });
    expect(wrapper.text()).toContain("已核验.pdf");
    expect(wrapper.text()).not.toContain("未核验.pdf");
    expect(wrapper.text()).not.toContain("库存");
    await wrapper.setProps({
      artifacts: [
        {
          artifact_id: "1",
          type: "metric_cards",
          status: "verified",
          title: "实时结果",
          data: { items: [{ label: "数量", value: "1" }] },
        },
        {
          artifact_id: "2",
          type: "metric_cards",
          status: "partial",
          title: "部分结果",
          data: { items: [{ label: "数量", value: "1" }] },
        },
      ],
    });
    expect(wrapper.text()).toContain("实时结果");
    expect(wrapper.text()).not.toContain("部分结果");
  });
});

describe("AgentResultRenderer compact density", () => {
  it("marks the compact surface and forwards it to artifacts", () => {
    const wrapper = mountRenderer({
      compact: true,
      artifacts: [
        {
          artifact_id: "t1",
          type: "table",
          title: "明细",
          status: "verified",
          data: { columns: [{ key: "name", label: "名称" }], rows: [{ name: "甲" }] },
        },
      ],
    });
    expect(wrapper.find(".agent-result").classes()).toContain("agent-ai-compact");
    const artifacts = wrapper.findComponent({ name: "AgentArtifacts" });
    expect(artifacts.props("compact")).toBe(true);
  });

  it("collapses the detail table when metric cards already cover the facts", () => {
    const withCards = mountRenderer({ evidence });
    const details = withCards.find(".agent-result__details");
    expect(details.exists()).toBe(true);
    expect(details.attributes("open")).toBeUndefined();

    const withoutCards = mountRenderer({
      evidence: [{ ...evidence[2] }],
    });
    const openDetails = withoutCards.find(".agent-result__details");
    expect(openDetails.exists()).toBe(true);
    expect(openDetails.attributes("open")).toBeUndefined();
  });

  it("keeps wide tables inside a local scroll container", () => {
    const wrapper = mountRenderer({ evidence });
    expect(wrapper.find(".agent-table-scroll").exists()).toBe(true);
    expect(wrapper.find(".agent-table-scroll .agent-evidence-table").exists()).toBe(true);
  });
});
