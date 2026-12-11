/** 1210 原型组织类型口径与历史库字段顺序的映射，筛选值仍使用库内值。 */
export const ORG_TYPE_OPTIONS = [
  { value: "经营体", label: "经营体" },
  { value: "有战略指标-非经营体", label: "非经营体-有战略指标" },
  { value: "无战略指标-非经营体", label: "非经营体-无战略指标" },
];

export function orgTypeLabel(value?: string | null) {
  return ORG_TYPE_OPTIONS.find((item) => item.value === value)?.label ?? value ?? "";
}
