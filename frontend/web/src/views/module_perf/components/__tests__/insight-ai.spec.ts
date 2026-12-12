import { describe, expect, it } from "vitest";
import type {
  AnalyticsOverview,
  AnalyticsReport,
  AnalyticsRisk,
} from "@/api/module_perf/analytics-ai";
import {
  achievementTagType,
  barPercent,
  briefActions,
  briefMetrics,
  briefRisks,
  coverageTagType,
  reportToMarkdown,
  riskRoute,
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

function riskResult(
  code: string,
  status: "pass" | "warn" | "fail" | "unassessed",
  severity: "info" | "warn" | "fail",
  suggestion = ""
) {
  return {
    code,
    name: code,
    version: "performance-analysis/v1",
    scenario: "performance-analysis",
    object: "",
    status,
    blocking: false,
    facts: [`${code} 依据`],
    location: "",
    suggestion,
    severity,
    parameter_source: "business" as const,
  };
}

describe("workbench insight brief helpers", () => {
  const risk: AnalyticsRisk = {
    scope: report().scope,
    rule_version: "performance-analysis/v1",
    summary: { pass: 1, warn: 2, fail: 1, unassessed: 0 },
    results: [
      riskResult("perf-result-present", "pass", "info", "无需处理"),
      riskResult("perf-status-missing", "warn", "warn", "核对评价排期"),
      riskResult("perf-anomaly:weight", "fail", "fail", "按校验提示人工核对"),
      riskResult("perf-evidence-gap", "warn", "warn", "核对评价排期"),
      riskResult("perf-special-attribute", "unassessed", "info", "由业务确认规则"),
    ],
    key_checks: [],
    warnings: [],
  };

  it("keeps only failed checks and ranks fail before warn before unassessed", () => {
    expect(briefRisks(risk).map((item) => item.code)).toEqual([
      "perf-anomaly:weight",
      "perf-status-missing",
      "perf-evidence-gap",
      "perf-special-attribute",
    ]);
    expect(briefRisks(null)).toEqual([]);
    expect(briefRisks(risk, 2)).toHaveLength(2);
  });

  it("maps rule codes to business pages and leaves unknown codes unlinked", () => {
    expect(riskRoute("perf-anomaly:weight")).toBe("ModulePerfPerfSummary");
    expect(riskRoute("perf-status-missing")).toBe("ModulePerfAssessmentSchedule");
    expect(riskRoute("perf-data-quality")).toBe("ModulePerfDataQuality");
    expect(riskRoute("perf-special-attribute")).toBe("");
  });

  it("dedupes suggestions and keeps the most severe ones", () => {
    const actions = briefActions(risk);
    expect(actions.map((item) => item.text)).toEqual([
      "按校验提示人工核对",
      "核对评价排期",
      "由业务确认规则",
    ]);
    expect(actions[0]?.route).toBe("ModulePerfPerfSummary");
    expect(briefActions(null)).toEqual([]);
  });

  it("keeps missing metrics as null instead of zero", () => {
    const empty = briefMetrics(null, null, null, {
      score: "综合得分",
      signing: "签约率",
      missing: "未发起评价",
      failed: "校验失败",
    });
    expect(empty.map((item) => item.value)).toEqual([null, null, null, null]);

    const overview = {
      ...({} as AnalyticsOverview),
      counts: { total: 10, effective: 2, pending: 3, draft: 0, missing: 5 },
      scores: {
        comprehensive: {
          count: 2,
          average: "87.22",
          median: null,
          minimum: null,
          maximum: null,
          total: null,
        },
        final: { count: 0, average: null, median: null, minimum: null, maximum: null, total: null },
      },
    } as AnalyticsOverview;
    const filled = briefMetrics(overview, risk, 66.67, {
      score: "综合得分",
      signing: "签约率",
      missing: "未发起评价",
      failed: "校验失败",
    });
    expect(filled.map((item) => item.value)).toEqual(["87.22", "66.67%", 5, 1]);
    expect(filled[3]?.tone).toBe("danger");
  });
});
