import { describe, expect, it } from "vitest";
import type { AnalyticsReport } from "@/api/module_perf/analytics-ai";
import {
  achievementTagType,
  barPercent,
  coverageTagType,
  reportToMarkdown,
  ruleTagType,
  trendTagType,
} from "../insight-ai";

function report(): AnalyticsReport {
  return {
    scope: {
      period_id: 3,
      period_code: "26H1",
      period_name: "2026年上半年",
      dept_id: null,
      dept_name: "",
      org_type: "",
      generated_at: "2026-12-09T12:00:00+00:00",
      data_version: "abc123",
      rule_version: "performance-analysis/v1",
      field_restricted: false,
      status_scope: ["calculating"],
    },
    report_type: "org",
    title: "组织绩效汇总报告",
    sections: [
      {
        code: "conclusion",
        title: "核心结论",
        content: "已生效 2 个部门。",
        items: [{ label: "综合得分均值", value: "85.25", unit: "分" }],
        source: "biz_perf_summary",
      },
      { code: "checks", title: "待核查事项", content: "", items: [], source: "" },
    ],
    charts: [],
    tables: [
      {
        code: "dept_compare",
        title: "部门得分对比",
        columns: [
          { key: "dept_name", label: "部门" },
          { key: "final_score", label: "最终分" },
        ],
        rows: [
          { dept_name: "研发部|A", final_score: "1.0500" },
          { dept_name: "市场部", final_score: "1.0200" },
        ],
      },
    ],
    sources: [],
    key_checks: ["指标数值未达目标"],
    semantic: false,
    cache: "miss",
    warnings: [],
  };
}

describe("insight ai presentation helpers", () => {
  it("clamps progress percentages", () => {
    expect(barPercent("85.25")).toBe(85.25);
    expect(barPercent("120")).toBe(100);
    expect(barPercent("-1")).toBe(0);
    expect(barPercent("not-a-number")).toBe(0);
  });

  it("maps statuses to tag types", () => {
    expect(achievementTagType("achieved")).toBe("success");
    expect(achievementTagType("below")).toBe("warning");
    expect(achievementTagType("missing")).toBe("info");
    expect(trendTagType("2.50")).toBe("success");
    expect(trendTagType("-2.50")).toBe("danger");
    expect(trendTagType(null)).toBe("info");
    expect(ruleTagType("fail")).toBe("danger");
    expect(ruleTagType("unassessed")).toBe("info");
    expect(coverageTagType("confirmed")).toBe("success");
    expect(coverageTagType("conflict")).toBe("danger");
  });

  it("exports report without inventing numbers and escapes table cells", () => {
    const markdown = reportToMarkdown(report(), "全部授权部门");
    expect(markdown).toContain("# 组织绩效汇总报告");
    expect(markdown).toContain("> 26H1 · 全部授权部门");
    expect(markdown).toContain("## 核心结论");
    expect(markdown).toContain("- 综合得分均值：85.25分");
    expect(markdown).toContain("_来源：biz_perf_summary_");
    expect(markdown).toContain("| 部门 | 最终分 |");
    expect(markdown).toContain("| 研发部\\|A | 1.0500 |");
    expect(markdown).toContain("_数据快照 abc123；规则 performance-analysis/v1_");
    // 只导出报告已有内容，不新增结论
    expect(markdown).not.toContain("建议");
  });
});
