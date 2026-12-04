import { describe, expect, it } from "vitest";
import { buildVersionDiff, formatVersionValue } from "../components/index-version-diff";

describe("buildVersionDiff", () => {
  it("优先使用后端 diff 的 fieldsAdded / fieldsUpdated / fieldsDeleted", () => {
    const rows = buildVersionDiff({
      diff: {
        previousVersion: 2,
        fieldsAdded: [{ name: "attribute", newValue: "权重指标" }],
        fieldsUpdated: [{ name: "definition", oldValue: "旧口径", newValue: "新口径" }],
        fieldsDeleted: [{ name: "targetRef", oldValue: "参考值" }],
      },
      before_snapshot: null,
      snapshot: {},
    });
    expect(rows).toEqual([
      { key: "attribute", change: "added", before: undefined, after: "权重指标" },
      { key: "definition", change: "updated", before: "旧口径", after: "新口径" },
      { key: "targetRef", change: "deleted", before: "参考值", after: undefined },
    ]);
  });

  it("存量版本没有 diff 时按前后快照比对，并忽略 capturedAt", () => {
    const rows = buildVersionDiff({
      diff: null,
      before_snapshot: {
        name: "收入",
        status: 0,
        capturedAt: "2026-12-01T00:00:00",
        deptNames: ["财务部"],
      },
      snapshot: {
        name: "收入",
        status: 1,
        capturedAt: "2026-12-02T00:00:00",
        deptNames: ["财务部", "销售部"],
        code: "F001",
      },
    });
    expect(rows).toEqual([
      { key: "code", change: "added", before: undefined, after: "F001" },
      { key: "deptNames", change: "updated", before: ["财务部"], after: ["财务部", "销售部"] },
      { key: "status", change: "updated", before: 0, after: 1 },
    ]);
  });

  it("V1 没有上一版本快照时返回空差异", () => {
    expect(
      buildVersionDiff({ diff: null, before_snapshot: null, snapshot: { name: "收入" } })
    ).toEqual([]);
  });

  it("diff 为空数组时不做快照回退比较", () => {
    expect(
      buildVersionDiff({
        diff: { fieldsAdded: [], fieldsUpdated: [], fieldsDeleted: [] },
        before_snapshot: { name: "旧" },
        snapshot: { name: "新" },
      })
    ).toEqual([]);
  });
});

describe("formatVersionValue", () => {
  it("空值、数组与对象按展示口径格式化", () => {
    expect(formatVersionValue(null)).toBe("—");
    expect(formatVersionValue("")).toBe("—");
    expect(formatVersionValue([])).toBe("—");
    expect(formatVersionValue(["财务部", "销售部"])).toBe("财务部、销售部");
    expect(formatVersionValue({ a: 1 })).toBe('{"a":1}');
    expect(formatVersionValue(0)).toBe("0");
  });
});
