import { describe, expect, it } from "vitest";
import { adoptionIssue, manualTypes } from "../components/advisor";

const policy = { types: manualTypes, library: true, manual: true, dimension: true };
const row = {
  source: "manual",
  index_type: "业务指标",
  index_name: "交付率",
  attribute: "权重指标",
  weight: "",
} as const;
describe("智约勾选加入", () => {
  it("按来源、类型与字段授权校验", () => {
    for (const overrides of [{ manual: false }, { types: ["财务指标"] }, { dimension: false }]) {
      expect(
        adoptionIssue([], [{ ...row, measure_dimension: "数量" }], { ...policy, ...overrides })
      ).toBe("adoptSkipped");
    }
    expect(adoptionIssue([], [{ ...row, source: "library" }], policy)).toBe("adoptSkipped");
    expect(
      adoptionIssue([], [{ ...row, source: "library", index_library_id: "1" }], {
        ...policy,
        library: false,
      })
    ).toBe("adoptSkipped");
  });
  it("拒绝与当前草稿或同批重复的名称及库引用", () => {
    expect(adoptionIssue([row], [{ ...row, index_name: " 交 付率 " }], policy)).toBe(
      "alreadyInDraft"
    );
    expect(adoptionIssue([], [row, row], policy)).toBe("alreadyInDraft");
    expect(
      adoptionIssue(
        [{ index_library_id: "1" }],
        [{ ...row, source: "library", index_library_id: "1" }],
        policy
      )
    ).toBe("alreadyInDraft");
  });
  it("整批检查总权重与团队上限，保留空值", () => {
    const other = { ...row, index_name: "完成率", weight: "10" };
    for (const rows of [
      [row, other],
      [other, row],
    ])
      expect(adoptionIssue([{ weight: "90" }], rows, policy)).toBe("invalidWeight");
    expect(adoptionIssue([{ weight: "99.99" }], [row], policy)).toBe("");
    expect(row.weight).toBe("");
    expect(
      adoptionIssue([], [{ ...row, index_type: "团队管理指标", weight: "10.01" }], policy)
    ).toBe("teamLimit");
    expect(adoptionIssue([], [{ ...row, attribute: "红黑榜", weight: "1" }], policy)).toBe(
      "invalidAttribute"
    );
    expect(adoptionIssue([], [{ ...row, attribute: "底限型指标" }], policy)).toBe("");
  });
});
