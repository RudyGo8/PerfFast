import { computed } from "vue";
import { useI18n } from "vue-i18n";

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
  normal: "#A7E0C6",
  attention: "#FDD835",
  warning: "#F59E0B",
  risk: "#DF603B",
  severe: "#E53935",
  closed: "#2E5763",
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
  return state === "normal" || state === "attention" || state === "warning" ? "#1f2937" : "#ffffff";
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
