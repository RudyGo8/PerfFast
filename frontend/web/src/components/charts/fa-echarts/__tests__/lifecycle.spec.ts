import { mount } from "@vue/test-utils";
import { defineComponent, h, KeepAlive, nextTick, ref } from "vue";
import { afterEach, expect, it, vi } from "vitest";
import FaECharts from "../index.vue";

const { chart, init } = vi.hoisted(() => {
  const chart = { setOption: vi.fn(), resize: vi.fn(), dispose: vi.fn() };
  return { chart, init: vi.fn(() => chart) };
});
vi.mock("echarts/core", () => ({ use: vi.fn(), init }));

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("defers initialization while cached and releases the chart on unmount", async () => {
  const intersectionCallbacks: IntersectionObserverCallback[] = [];
  const disconnect = vi.fn();
  vi.stubGlobal(
    "IntersectionObserver",
    class {
      constructor(callback: IntersectionObserverCallback) {
        intersectionCallbacks.push(callback);
      }
      observe = vi.fn();
      disconnect = disconnect;
    }
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(400);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(200);
  const visible = ref(true);
  const host = mount(
    defineComponent({
      setup: () => () =>
        h(KeepAlive, null, {
          default: () => (visible.value ? h(FaECharts, { options: {} }) : h("div")),
        }),
    })
  );
  const intersect = (index: number) => {
    const callback = intersectionCallbacks[index];
    if (!callback) throw new Error("Missing observation");
    callback([{ isIntersecting: true } as IntersectionObserverEntry], {} as IntersectionObserver);
  };

  expect(init).not.toHaveBeenCalled();
  visible.value = false;
  await nextTick();
  intersect(0);
  expect(disconnect).toHaveBeenCalled();
  expect(init).not.toHaveBeenCalled();

  visible.value = true;
  await nextTick();
  intersect(1);
  expect(init).toHaveBeenCalledTimes(1);
  host.unmount();
  expect(chart.dispose).toHaveBeenCalledTimes(1);
});
