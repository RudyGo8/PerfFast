import { computed } from "vue";
import { useI18n } from "vue-i18n";
import type { PerfStrategyProgressGrade, PerfTrackingRiskStatus } from "@/api/module_perf/strategy";

/** 战略维护通用文案，词条见 `module_perf.strategy.field.*` */
const LABEL_KEYS = [
  "name",
  "theme",
  "qTarget",
  "hostDepts",
  "contractDepts",
  "createChild",
  "createTitle",
  "editTitle",
  "saveSuccess",
  "deleteConfirm",
  "deleteSuccess",
] as const;

export type StrategyLabelKey = (typeof LABEL_KEYS)[number];

/**
 * 一级策略 6 态风险色标（P4 1211 文档口径）。
 * 战略地图图例/节点、仪表盘图表、季度监控徽章共用同一组颜色，避免各页自配色。
 */
export const STRATEGY_RISK_COLORS = {
  normal: "var(--vi-risk-normal)",
  attention: "var(--vi-risk-attention)",
  warning: "var(--vi-risk-warning)",
  risk: "var(--vi-risk-risk)",
  severe: "var(--vi-risk-severe)",
  closed: "var(--vi-risk-closed)",
} as const;

export type StrategyRiskState = keyof typeof STRATEGY_RISK_COLORS | "not_reported";

export const STRATEGY_RISK_STATES: StrategyRiskState[] = [
  "normal",
  "attention",
  "warning",
  "risk",
  "severe",
  "closed",
  "not_reported",
];

/** 已关闭与未填报在深色底上需要保留层级差异：未填报用中性灰，不占用 6 态色。 */
export function strategyRiskColor(state: StrategyRiskState): string {
  return state === "not_reported" ? "var(--el-border-color-dark)" : STRATEGY_RISK_COLORS[state];
}

/** 彩色徽章的文字色：浅色灯态用深字，深色灯态用白字，保证 4.5:1。 */
export function strategyRiskInk(state: StrategyRiskState): string {
  return state === "normal" || state === "attention" || state === "warning"
    ? "var(--vi-risk-ink)"
    : "var(--vi-white)";
}

/** 季度监控 5 态风险状态（P4.3 1215 评审修改版）的徽章色标。 */
export const TRACKING_RISK_STATUSES: PerfTrackingRiskStatus[] = [
  "ahead",
  "normal",
  "risk",
  "severe_delay",
  "paused",
];

export const TRACKING_RISK_STYLE: Record<PerfTrackingRiskStatus, { bg: string; tc: string }> = {
  ahead: { bg: "var(--vi-kpi3-icon-bg)", tc: "var(--vi-kpi3-icon-fg)" },
  normal: { bg: "var(--vi-kpi4-icon-bg)", tc: "var(--vi-kpi4-icon-fg)" },
  risk: { bg: "var(--vi-primary-soft)", tc: "var(--brand-orange-ink)" },
  severe_delay: { bg: "var(--vi-danger-soft)", tc: "var(--vi-danger-ink)" },
  paused: { bg: "var(--vi-kpi2-icon-bg)", tc: "var(--vi-ink-2)" },
};

/** 需要填写风险应对 / 暂停原因说明的 5 态风险。 */
export const TRACKING_RISKY_STATUSES = new Set<PerfTrackingRiskStatus>([
  "risk",
  "severe_delay",
  "paused",
]);

/** 7 态进度评价顺序与展示色（P4.3 1215 文档区间标准）。 */
export const TRACKING_PROGRESS_GRADES: PerfStrategyProgressGrade[] = [
  "not_started",
  "planning",
  "mid_execution",
  "steady_progress",
  "final_stage",
  "completed",
  "exceeded",
];

export const TRACKING_PROGRESS_COLORS: Record<PerfStrategyProgressGrade, string> = {
  not_started: "var(--vi-ink-4)",
  planning: "var(--vi-ink-3)",
  mid_execution: "var(--vi-kpi3-icon-fg)",
  steady_progress: "var(--vi-kpi4-icon-fg)",
  final_stage: "var(--brand-blue-ink)",
  completed: "var(--vi-kpi4-icon-fg)",
  exceeded: "var(--vi-brand-orange)",
};

/** 百分比 → 7 态进度评价（与后端 progress_grade_from_percent 同一区间口径）。 */
export function trackingGradeFromPercent(percent: number): PerfStrategyProgressGrade {
  if (percent > 100) return "exceeded";
  if (percent >= 100) return "completed";
  if (percent > 75) return "final_stage";
  if (percent > 50) return "steady_progress";
  if (percent > 25) return "mid_execution";
  if (percent > 0) return "planning";
  return "not_started";
}

/** 承接部门筛选项：后端展示名可能带历史换行拼接，统一取首行去重。 */
export function strategyDeptFilterOptions(values: string[] = []): string[] {
  const names = new Set<string>();
  values.forEach((value) => {
    const name = value.split(/\r?\n/)[0]?.trim();
    if (name) names.add(name);
  });
  return [...names];
}

export function useStrategyFieldLabels() {
  const { t } = useI18n();
  return computed<Record<StrategyLabelKey, string>>(
    () =>
      Object.fromEntries(
        LABEL_KEYS.map((key) => [key, t(`module_perf.strategy.field.${key}`)])
      ) as Record<StrategyLabelKey, string>
  );
}
