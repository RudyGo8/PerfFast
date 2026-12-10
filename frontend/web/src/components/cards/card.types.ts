/** 分类主题（四大核心色系）：品牌橙 / 科技紫 / 深海蓝 / 石墨灰 */
export type CardTheme = "brand" | "ai" | "data" | "neutral";

/** 业务状态色：只用于成功、警告、异常等状态，不作为普通卡片装饰色 */
export type CardTone = "success" | "warning" | "danger" | "info";

export type CardValue = number | string | null;

export interface StatGroupItem<Key extends string = string> {
  key: Key;
  label: string;
  value?: CardValue;
  description?: string;
  theme?: CardTheme;
  tone?: CardTone;
  /** Providing a pressed state turns this metric into a filter button. */
  active?: boolean;
  disabled?: boolean;
}

export interface DistributionItem {
  key: string;
  label: string;
  value: number;
  theme?: CardTheme;
  tone?: CardTone;
  /** Preserve a percentage calculated by the source, including its denominator. */
  percent?: number;
}

/** 指标类型 → 分类主题：指标库与工作台分布卡共用，保证同一类型到处同色 */
export const INDEX_TYPE_THEMES: Record<string, CardTheme> = {
  战略指标: "brand",
  财务指标: "neutral",
  业务指标: "data",
  团队管理指标: "ai",
  团队管理与个人成长指标: "ai",
};
