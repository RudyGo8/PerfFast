import { describe, expect, it } from "vitest";
import { metricEntries, shortChecksum } from "../components/data-center-labels";

describe("data center labels helpers", () => {
  it("splits scalar metrics from grouped counters", () => {
    const { scalars, groups } = metricEntries({
      total: 12,
      by_type: { 战略指标: 3, 业务指标: 9 },
      latest_batch: "sync_1",
    });
    expect(scalars.map((item) => item.key)).toEqual(["total", "latest_batch"]);
    expect(groups).toHaveLength(1);
    expect(groups[0]?.value).toEqual({ 战略指标: 3, 业务指标: 9 });
  });

  it("shortens checksums for table display", () => {
    expect(shortChecksum("")).toBe("—");
    expect(shortChecksum("abcdef1234567890")).toBe("abcdef123456…");
    expect(shortChecksum("short")).toBe("short");
  });
});
