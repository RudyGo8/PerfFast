import { computed } from "vue";
import { useI18n } from "vue-i18n";

/**
 * 指标库新增字段的临时文案。
 *
 * 公共翻译文件 `locales/langs/zh.json` / `en.json` 由集成分支统一维护，本分支不直接修改；
 * 待集成分支补 `module_perf.index.*` 词条后，改用 `t()` 并删除本文件。
 */
const LABELS = {
  code: { zh: "指标编号", en: "Index Code" },
  attribute: { zh: "指标属性", en: "Attribute" },
  attributePlaceholder: { zh: "选填：底限型 / 权重指标 / 红黑榜", en: "Optional attribute" },
  sourceDept: { zh: "取数源", en: "Data Source" },
  sourceDeptPlaceholder: { zh: "选择一级部门", en: "Select first-level department" },
  version: { zh: "版本", en: "Version" },
  usageCount: { zh: "历史使用频次", en: "Usage Count" },
  effectiveAt: { zh: "生效时间", en: "Effective At" },
  expiredAt: { zh: "失效时间", en: "Expired At" },
  versionHistory: { zh: "版本历史", en: "Version History" },
  noVersion: { zh: "暂无版本记录", en: "No version records" },
  operator: { zh: "操作人", en: "Operator" },
  changeReason: { zh: "变更原因", en: "Change Reason" },
  changeReasonPlaceholder: { zh: "选填：说明本次变更原因", en: "Optional: describe this change" },
  baseVersion: { zh: "基准版本", en: "Base Version" },
} as const;

export type IndexLabelKey = keyof typeof LABELS;

export function useIndexFieldLabels() {
  const { locale } = useI18n();
  return computed<Record<IndexLabelKey, string>>(() => {
    const lang = locale.value.startsWith("zh") ? "zh" : "en";
    return Object.fromEntries(
      Object.entries(LABELS).map(([key, value]) => [key, value[lang]])
    ) as Record<IndexLabelKey, string>;
  });
}
