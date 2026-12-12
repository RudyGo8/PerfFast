import type { ContractAiCheck } from "@/api/module_perf/contract-ai";
import type { AnalyticsReport } from "@/api/module_perf/analytics-ai";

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
    if (section.source) lines.push(`_来源：${section.source}_`, "");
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
  lines.push(`_数据快照 ${report.scope.data_version}；规则 ${report.scope.rule_version}_`);
  return lines.join("\n");
}

export function checkAsRule(check: ContractAiCheck) {
  return { ...check, name: check.label, facts: [check.detail, check.basis].filter(Boolean) };
}
