import { describe, expect, it } from "vitest";
import { autoAdoptAiKeys, buildAiDraftRows, formatAiValue, hasAiValue } from "../ai-draft-assist";

const fields = [
  { key: "index_name", label: "指标名称" },
  { key: "annual_target", label: "目标值" },
  {
    key: "attribute",
    label: "指标属性",
    format: (value: unknown) => (value === "权重指标" ? "权重指标（默认）" : String(value)),
  },
];

describe("buildAiDraftRows", () => {
  it("只展示有建议值的字段并应用展示格式", () => {
    const rows = buildAiDraftRows(
      {
        draft: { index_name: "交付及时率", annual_target: "", attribute: "权重指标" },
      },
      {},
      undefined,
      fields,
      {}
    );
    expect(rows.map((row) => row.key)).toEqual(["index_name", "attribute"]);
    expect(rows[1]!.suggested).toBe("权重指标（默认）");
  });

  it("用户手填且与建议不同标记为人工内容", () => {
    const rows = buildAiDraftRows(
      { draft: { index_name: "AI建议名称" } },
      { index_name: "我填的名称" },
      { index_name: "" },
      fields,
      {}
    );
    expect(rows[0]!.edited).toBe(true);
    expect(rows[0]!.current).toBe("我填的名称");
  });

  it("系统默认值不视为人工内容，允许自动填充覆盖", () => {
    const rows = buildAiDraftRows(
      { draft: { index_name: "交付及时率" } },
      { index_name: "业务指标" },
      { index_name: "业务指标" },
      fields,
      {}
    );
    expect(rows[0]!.edited).toBe(false);
    expect(autoAdoptAiKeys(rows)).toEqual(["index_name"]);
  });

  it("已采纳字段不重复自动采纳", () => {
    const rows = buildAiDraftRows(
      { draft: { index_name: "交付及时率" } },
      { index_name: "" },
      undefined,
      fields,
      { index_name: "" }
    );
    expect(rows[0]!.adopted).toBe(true);
    expect(autoAdoptAiKeys(rows)).toEqual([]);
  });
});

describe("formatAiValue", () => {
  it("空值统一返回空串", () => {
    expect(hasAiValue(undefined)).toBe(false);
    expect(hasAiValue("  ")).toBe(false);
    expect(formatAiValue(fields[0]!, null)).toBe("");
  });
});
