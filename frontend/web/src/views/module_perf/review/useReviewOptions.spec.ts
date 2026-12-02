/**
 * 评价域默认周期选择回归测试。
 *
 * 默认周期必须取后端标记的当前周期（is_current），不得再硬编码 26H1，
 * 否则跨周期后默认值会停留在演示周期。
 */
import { ref } from "vue";
import { describe, it, expect, vi } from "vitest";

// vitest 不做 unplugin-auto-import 转换，composable 里的裸 ref 运行时解析为全局；
// 注入真实 ref 即可在不改源码的前提下测试纯选择逻辑。
vi.stubGlobal("ref", ref);
vi.mock("@/api/module_perf/review", () => ({ default: { options: vi.fn() } }));

import { useReviewOptions } from "./useReviewOptions";

describe("useReviewOptions.defaultPeriodCode", () => {
  it("优先取后端标记的当前周期，而非固定 26H1", () => {
    const { periods, defaultPeriodCode } = useReviewOptions();
    periods.value = [
      { id: 1, period_code: "26H1", name: "26H1", is_current: false },
      { id: 2, period_code: "27H1", name: "27H1", is_current: true },
    ];
    expect(defaultPeriodCode()).toBe("27H1");
  });

  it("无当前周期时回退列表首个", () => {
    const { periods, defaultPeriodCode } = useReviewOptions();
    periods.value = [
      { id: 1, period_code: "26H2", name: "26H2", is_current: false },
      { id: 2, period_code: "27H1", name: "27H1", is_current: false },
    ];
    expect(defaultPeriodCode()).toBe("26H2");
  });

  it("空列表返回空串", () => {
    const { periods, defaultPeriodCode } = useReviewOptions();
    periods.value = [];
    expect(defaultPeriodCode()).toBe("");
  });
});
