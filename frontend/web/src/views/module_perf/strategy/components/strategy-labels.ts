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
