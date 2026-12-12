import { $t } from "@/locales";

/** 1210 原型组织类型口径与历史库字段顺序的映射，筛选值仍使用库内值。 */
export function orgTypeOptions() {
  return [
    { value: "经营体", label: $t("module_perf.perfSummary.orgType.business") },
    {
      value: "有战略指标-非经营体",
      label: $t("module_perf.perfSummary.orgType.nonBusinessWithStrategy"),
    },
    {
      value: "无战略指标-非经营体",
      label: $t("module_perf.perfSummary.orgType.nonBusinessWithoutStrategy"),
    },
  ];
}

export function orgTypeLabel(value?: string | null) {
  return orgTypeOptions().find((item) => item.value === value)?.label ?? value ?? "";
}
