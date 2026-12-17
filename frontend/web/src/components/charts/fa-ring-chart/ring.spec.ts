import { mount } from "@vue/test-utils";
import { computed, nextTick } from "vue";
import { describe, expect, it, vi } from "vitest";
import FaRingChart from "./index.vue";

const on = vi.hoisted(() => vi.fn());
vi.mock("vue-i18n", () => ({ useI18n: () => ({ t: (key: string) => key }) }));
vi.mock("@/hooks/core/useChart", () => ({
  useChartOps: () => ({ colors: [] }),
  useChartComponent(options: {
    chartOptions: { onInit: (chart: { on: typeof on }) => void };
    checkEmpty: () => boolean;
  }) {
    options.chartOptions.onInit({ on });
    return { isEmpty: computed(options.checkEmpty) };
  },
}));

function renderRing(hoverCenter: boolean) {
  on.mockClear();
  const wrapper = mount(FaRingChart, {
    props: {
      data: [
        { name: "正常", value: 26 },
        { name: "风险", value: 9 },
      ],
      centerText: "26%",
      centerCaption: "风险及严重占比",
      valueUnit: "项",
      showLegend: false,
      hoverCenter,
    },
    global: { directives: { loading: () => {} } },
  });
  const hover = async (index: number | null) => {
    const event = index === null ? "mouseout" : "mouseover";
    const handler = on.mock.calls.find(([name]) => name === event)?.[2];
    handler({ dataIndex: index });
    await nextTick();
  };
  return { wrapper, hover };
}

describe("FaRingChart", () => {
  it("shows a slice summary and restores the default on leave or data replacement", async () => {
    const { wrapper, hover } = renderRing(true);
    const center = wrapper.get(".fa-ring-center");
    expect(center.text()).toBe("26%风险及严重占比");
    await hover(0);
    expect(center.text()).toBe("74%正常 · 26 项");
    await hover(null);
    expect(center.text()).toBe("26%风险及严重占比");
    await hover(1);
    await wrapper.setProps({ data: [{ name: "正常", value: 5 }], centerText: "0%" });
    expect(center.text()).toBe("0%风险及严重占比");
    await wrapper.setProps({ data: [{ name: "正常", value: 0 }] });
    expect(wrapper.find(".fa-ring-center").exists()).toBe(false);
  });

  it("keeps static centers and leaves charts without center text empty", async () => {
    const { wrapper, hover } = renderRing(false);
    await wrapper.setProps({ centerCaption: "", centerText: "100.0%" });
    await hover(0);
    expect(wrapper.get(".fa-ring-center").text()).toBe("100.0%");
    await wrapper.setProps({ centerText: "" });
    expect(wrapper.find(".fa-ring-center").exists()).toBe(false);
  });
});
