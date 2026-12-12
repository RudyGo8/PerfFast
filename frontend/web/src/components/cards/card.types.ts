export type CardTone = "primary" | "emphasis" | "success" | "warning" | "danger" | "info";

export type CardValue = number | string | null;

export interface StatGroupItem<Key extends string = string> {
  key: Key;
  label: string;
  value?: CardValue;
  description?: string;
  tone?: CardTone;
  /** 图例与图表使用相同的系列颜色。 */
  color?: string;
  /** Providing a pressed state turns this metric into a filter button. */
  active?: boolean;
  disabled?: boolean;
}

export interface DistributionItem {
  key: string;
  label: string;
  value: number;
  tone?: CardTone;
  /** 业务自带的语义色（CSS 颜色或 var()），优先于 tone。 */
  color?: string;
  /** Preserve a percentage calculated by the source, including its denominator. */
  percent?: number;
}
