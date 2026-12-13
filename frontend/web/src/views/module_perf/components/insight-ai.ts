import type { ContractAiCheck } from "@/api/module_perf/contract-ai";
import type {
  AnalyticsOverview,
  AnalyticsReport,
  AnalyticsRisk,
  AnalyticsRuleResult,
} from "@/api/module_perf/analytics-ai";
import { $t } from "@/locales";

const t = $t;

export type TagType = "success" | "warning" | "danger" | "info" | "primary";

/** 进度条百分比：非法值按 0，超过 100 截断，避免布局被脏数据撑破 */
export function barPercent(value: string): number {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? Math.min(100, Math.max(0, parsed)) : 0;
}

/** 变化值 → 标签色：正增长绿色、下降红色、无变化/缺失灰色 */
export function trendTagType(change: string | null): TagType {
  if (change === null) return "info";
  const value = Number(change);
  return value > 0 ? "success" : value < 0 ? "danger" : "info";
}

export function ruleTagType(status: string): TagType {
  return status === "pass"
    ? "success"
    : status === "warn"
      ? "warning"
      : status === "fail"
        ? "danger"
        : "info";
}

export function achievementTagType(status: string): TagType {
  return status === "achieved" ? "success" : status === "below" ? "warning" : "info";
}

export function coverageTagType(status: string): TagType {
  return status === "confirmed"
    ? "success"
    : status === "pending"
      ? "warning"
      : status === "conflict"
        ? "danger"
        : "info";
}

function cell(value: string | undefined): string {
  return (value ?? "").replace(/\|/g, "\\|").replace(/\n/g, " ");
}

/** 报告 → Markdown：只导出报告已有内容，不新增数字或结论 */
export function reportToMarkdown(report: AnalyticsReport, allScopeLabel: string): string {
  const lines: string[] = [`# ${report.title}`, ""];
  lines.push(
    `> ${report.scope.period_code} · ${report.scope.dept_name || allScopeLabel} · ${report.scope.generated_at}`,
    ""
  );
  for (const section of report.sections) {
    lines.push(`## ${section.title}`, "", section.content, "");
    if (section.items.length) {
      lines.push(
        ...section.items.map((item) => `- ${item.label}：${item.value}${item.unit ?? ""}`),
        ""
      );
    }
    if (section.source)
      lines.push(t("module_perf.insightAi.markdown.sourceLine", { source: section.source }), "");
  }
  for (const table of report.tables) {
    lines.push(`## ${table.title}`, "");
    lines.push(`| ${table.columns.map((column) => column.label).join(" | ")} |`);
    lines.push(`| ${table.columns.map(() => "---").join(" | ")} |`);
    for (const row of table.rows) {
      lines.push(`| ${table.columns.map((column) => cell(row[column.key])).join(" | ")} |`);
    }
    lines.push("");
  }
  lines.push(
    t("module_perf.insightAi.markdown.footer", {
      dataVersion: report.scope.data_version,
      ruleVersion: report.scope.rule_version,
    })
  );
  return lines.join("\n");
}

export function checkAsRule(check: ContractAiCheck) {
  return { ...check, name: check.label, facts: [check.detail, check.basis].filter(Boolean) };
}

/* ==================== 工作台「智析 · 智能洞察」简报 ==================== */

export interface InsightMetric {
  key: string;
  label: string;
  value: number | string | null;
  tone?: "primary" | "success" | "warning" | "danger" | "info";
}

export interface InsightAction {
  code: string;
  text: string;
  route: string;
}

const RISK_RANK: Record<string, number> = { fail: 0, warn: 1, unassessed: 2, pass: 3 };
const SEVERITY_RANK: Record<string, number> = { fail: 0, warn: 1, info: 2 };

/** 简报里的风险图标：失败、提示、未评估分三档，沿用规则状态。 */
export function riskIcon(status: string): string {
  return status === "fail"
    ? "ri:error-warning-line"
    : status === "warn"
      ? "ri:alert-line"
      : "ri:information-line";
}

/**
 * 重点风险：只取未通过项，按失败 → 提示 → 未评估排序；
 * 同一状态内再按严重级别排序，保证阻断性问题先出现。
 */
export function briefRisks(risk: AnalyticsRisk | null, limit = 5): AnalyticsRuleResult[] {
  if (!risk) return [];
  return [...risk.results]
    .filter((item) => item.status !== "pass")
    .sort(
      (a, b) =>
        (RISK_RANK[a.status] ?? 9) - (RISK_RANK[b.status] ?? 9) ||
        (SEVERITY_RANK[a.severity] ?? 9) - (SEVERITY_RANK[b.severity] ?? 9)
    )
    .slice(0, limit);
}

/** 规则编号 → 可跳转的业务页面；没有对应页面时不给链接，避免跳到无关模块。 */
const RISK_ROUTE_RULES: ReadonlyArray<[RegExp, string]> = [
  [
    /^perf-(anomaly:|result-present|rule-config|target-miss|score-decline|trend-uncomparable)/,
    "ModulePerfPerfSummary",
  ],
  [/^perf-(status-missing|status-pending|progress-lag)/, "ModulePerfAssessmentSchedule"],
  [/^perf-(evidence-gap|data-quality)/, "ModulePerfDataQuality"],
  [/^perf-self-review-diff/, "ModulePerfScoreReview"],
  [/^perf-strategy-unlinked/, "ModulePerfQuarterlyTracking"],
];

export function riskRoute(code: string): string {
  return RISK_ROUTE_RULES.find(([pattern]) => pattern.test(code))?.[1] ?? "";
}

/** 行动建议：取规则给出的确定性建议，按严重程度去重，同类建议只保留一条。 */
export function briefActions(risk: AnalyticsRisk | null, limit = 3): InsightAction[] {
  const seen = new Set<string>();
  const actions: InsightAction[] = [];
  for (const item of briefRisks(risk, 8)) {
    const text = item.suggestion.trim();
    if (!text || seen.has(text)) continue;
    seen.add(text);
    actions.push({ code: item.code, text, route: riskRoute(item.code) });
    if (actions.length >= limit) break;
  }
  return actions;
}

/** 简报指标卡：数据缺失保持 null，由界面显示占位符，不用 0 冒充。 */
export function briefMetrics(
  overview: AnalyticsOverview | null,
  risk: AnalyticsRisk | null,
  signingRate: number | null,
  labels: { score: string; signing: string; missing: string; failed: string }
): InsightMetric[] {
  return [
    {
      key: "score",
      label: labels.score,
      value: overview?.scores.comprehensive.average ?? null,
    },
    {
      key: "signing",
      label: labels.signing,
      value: signingRate == null ? null : `${signingRate}%`,
      tone: "success",
    },
    {
      key: "missing",
      label: labels.missing,
      value: overview ? overview.counts.missing : null,
      tone: "warning",
    },
    {
      key: "failed",
      label: labels.failed,
      value: risk ? (risk.summary.fail ?? 0) : null,
      tone: "danger",
    },
  ];
}
