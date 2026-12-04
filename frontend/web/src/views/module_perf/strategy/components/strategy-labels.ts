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

export function useStrategyFieldLabels() {
  const { t } = useI18n();
  return computed<Record<StrategyLabelKey, string>>(
    () =>
      Object.fromEntries(
        LABEL_KEYS.map((key) => [key, t(`module_perf.strategy.field.${key}`)])
      ) as Record<StrategyLabelKey, string>
  );
}
