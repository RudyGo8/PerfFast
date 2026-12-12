import { mount } from "@vue/test-utils";
import { describe, expect, it, vi } from "vitest";
import FaStatsCard from "./fa-stats-card/index.vue";
import FaStatGroup from "./fa-stat-group/index.vue";
import FaDistributionCard from "./fa-distribution-card/index.vue";
import FaChartCard from "./fa-chart-card/index.vue";

vi.mock("@/components/base/fa-svg-icon/index.vue", () => ({
  default: { name: "FaSvgIcon", template: "<i />" },
}));

const global = {
  mocks: { $t: (key: string) => key },
  stubs: { ElAlert: true, ElEmpty: true, ElSkeleton: true },
};

describe("card primitives", () => {
  it("renders zero, then a placeholder for a missing metric", async () => {
    const card = mount(FaStatsCard, { props: { title: "Count", value: 0 }, global });
    expect(card.get(".fa-stat-value").text()).toBe("0");
    await card.setProps({ value: null });
    expect(card.get(".fa-stat-value").text()).toBe("—");
    await card.setProps({ clickable: true, loading: true });
    expect(card.get("button").attributes("disabled")).toBeDefined();
    expect(card.attributes("aria-busy")).toBe("true");
    await card.setProps({ loading: false, value: "99999999999999.25", unit: "%" });
    expect(card.get(".fa-stat-value").text()).toBe("99999999999999.25%");
    await card.get("button").trigger("click");
    expect(card.emitted("activate")).toHaveLength(1);
  });

  it("keeps a metric tip separate from the always-visible caption", () => {
    const card = mount(FaStatsCard, {
      props: { title: "Progress", tip: "Current period", description: "3 of 5" },
      global: {
        ...global,
        stubs: { ...global.stubs, ElTooltip: { template: "<slot />" } },
      },
    });
    expect(card.get(".fa-info-tip").attributes("aria-label")).toBe("Current period");
    expect(card.get(".fa-stats-caption").text()).toBe("3 of 5");
  });

  it("keeps zero values and selection in chart legends", async () => {
    const group = mount(FaStatGroup, {
      props: {
        legend: true,
        items: [{ key: "pending", label: "Pending", color: "#123456", value: 0, active: false }],
      },
      global,
    });
    const button = group.get("button");
    expect(button.attributes("style")).toContain("#123456");
    expect(button.text()).toContain("0");
    await button.trigger("click");
    expect(group.emitted("select")).toEqual([["pending"]]);
  });

  it("emits the selected filter key and exposes the pressed state", async () => {
    const group = mount(FaStatGroup, {
      props: {
        items: [
          { key: "all", label: "All", value: 4, active: true },
          { key: "open", label: "Open", value: 0, active: false },
        ],
      },
      global,
    });
    const all = group.get("button:first-child");
    const open = group.get("button:last-child");
    expect(all.attributes("aria-pressed")).toBe("true");
    expect(open.attributes("aria-pressed")).toBe("false");
    await open.trigger("click");
    expect(group.emitted("select")).toEqual([["open"]]);
  });

  it("preserves reported percentages and handles an all-zero distribution", async () => {
    const card = mount(FaDistributionCard, {
      props: {
        title: "Grades",
        items: [
          { key: "a", label: "A", value: 0 },
          { key: "b", label: "B", value: 0 },
        ],
      },
      global,
    });
    expect(card.findAll(".fa-distribution-segment")).toHaveLength(0);
    expect(card.text()).toContain("0%");
    await card.setProps({
      items: [{ key: "a", label: "A", value: 2, percent: 40 }],
    });
    expect(card.get(".fa-distribution-segment").attributes("style")).toContain("width: 40%");
    await card.setProps({ items: [] });
    expect(card.get(".fa-distribution-total strong").text()).toBe("—");
    await card.setProps({ total: 0 });
    expect(card.get(".fa-distribution-total strong").text()).toBe("0");
  });

  it("keeps value semantics across the hero and kpi presentation variants", async () => {
    const hero = mount(FaStatsCard, {
      props: { title: "Visits", value: 12, layout: "hero", icon: "ri:eye-line" },
      global,
    });
    expect(hero.classes()).toContain("is-hero");
    expect(hero.get(".fa-stat-value").text()).toBe("12");
    expect(hero.find(".fa-stats-icon").exists()).toBe(true);

    const kpi = mount(FaStatsCard, {
      props: { title: "Open", value: 3, layout: "kpi", plain: true },
      global,
    });
    expect(kpi.classes()).toEqual(expect.arrayContaining(["is-kpi", "is-plain"]));
    expect(kpi.get(".fa-stat-value").text()).toBe("3");
    expect(kpi.get(".fa-stat-value").classes()).not.toContain("is-empty");
    await kpi.setProps({ value: null });
    expect(kpi.get(".fa-stat-value").classes()).toContain("is-empty");
  });

  it("keeps the classic look opt-in for home and workbench", () => {
    const hero = mount(FaStatsCard, {
      props: {
        title: "Visits",
        value: 1,
        layout: "hero",
        tone: "primary",
        classic: true,
        halo: false,
      },
      global,
    });
    expect(hero.classes()).toEqual(expect.arrayContaining(["is-classic", "fa-card-tone-primary"]));
    expect(hero.classes()).not.toContain("has-halo");

    const kpi = mount(FaStatsCard, {
      props: { title: "Open", value: 1, layout: "kpi", tone: "warning", classic: true },
      global,
    });
    expect(kpi.classes()).toContain("has-halo");
  });

  it("gives loading and errors precedence over mounting the chart", async () => {
    const card = mount(FaChartCard, {
      props: { loading: true, empty: true, error: "Unavailable" },
      slots: { default: '<canvas data-test="chart" />' },
      global,
    });
    expect(card.find("el-skeleton-stub").exists()).toBe(true);
    await card.setProps({ loading: false });
    expect(card.find("el-alert-stub").exists()).toBe(true);
    await card.setProps({ error: undefined });
    expect(card.find("el-empty-stub").exists()).toBe(true);
    await card.setProps({ empty: false });
    expect(card.find('[data-test="chart"]').exists()).toBe(true);
  });
});
