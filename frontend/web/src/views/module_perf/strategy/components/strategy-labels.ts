import { computed } from "vue";
import { useI18n } from "vue-i18n";

/**
 * 战略维护新增文案（临时）。
 *
 * 公共翻译文件由集成分支统一维护；待补充 `module_perf.strategy.*` 词条后改用 `t()`。
 */
const LABELS = {
  name: { zh: "名称", en: "Name" },
  theme: { zh: "战略主题", en: "Theme" },
  qTarget: { zh: "季度目标", en: "Quarterly Target" },
  hostDepts: { zh: "承接部门", en: "Host Departments" },
  contractDepts: { zh: "对应签订经营合约部门", en: "Contract Departments" },
  createChild: { zh: "新增下级", en: "Add Child" },
  createTitle: { zh: "新增", en: "Create" },
  editTitle: { zh: "编辑", en: "Edit" },
  saveSuccess: { zh: "保存成功", en: "Saved" },
  deleteConfirm: { zh: "确认删除「{name}」？", en: 'Delete "{name}"?' },
  deleteSuccess: { zh: "已删除", en: "Deleted" },
} as const;

export type StrategyLabelKey = keyof typeof LABELS;

export function useStrategyFieldLabels() {
  const { locale } = useI18n();
  return computed<Record<StrategyLabelKey, string>>(() => {
    const lang = locale.value.startsWith("zh") ? "zh" : "en";
    return Object.fromEntries(
      Object.entries(LABELS).map(([key, value]) => [key, value[lang]])
    ) as Record<StrategyLabelKey, string>;
  });
}
