/**
 * 表格自动列宽共用的 Canvas 文本测宽。
 *
 * - 表格字体按字重缓存，相同字体不重复设置 `ctx.font`（设置字体比测量本身更贵）；
 * - 「字体 + 文本 → 宽度」结果缓存：状态、日期、编号等重复文本只测一次；
 * - 表格字体取 Data 档字号与品牌字体栈，与单元格计算样式同源。
 */

/** 结果缓存上限；超过后整体清空，避免长时间停留的页面无限增长 */
const MAX_CACHE_ENTRIES = 4000;

let context: CanvasRenderingContext2D | null = null;
let appliedFont = "";
const widths = new Map<string, number>();
const tableFonts = new Map<number, string>();

/** 表格实际字体（Data 档 + 品牌字体栈），按字重缓存 */
export function tableMeasureFont(weight: number): string {
  const cached = tableFonts.get(weight);
  if (cached) return cached;
  const rootStyle = getComputedStyle(document.documentElement);
  const fontSize = rootStyle.getPropertyValue("--table-font-size").trim() || "13px";
  const fontFamily = getComputedStyle(document.body).fontFamily || "sans-serif";
  const font = `${weight} ${fontSize} ${fontFamily}`;
  tableFonts.set(weight, font);
  return font;
}

/** 指定字体下文本的单行宽度（px）；结果按「字体 + 文本」缓存 */
export function measureTextWidth(text: string, font: string): number {
  if (!text) return 0;
  const key = `${font}\n${text}`;
  const cached = widths.get(key);
  if (cached !== undefined) return cached;
  context ??= document.createElement("canvas").getContext("2d");
  if (!context) return 0;
  if (appliedFont !== font) {
    context.font = font;
    appliedFont = font;
  }
  const width = context.measureText(text).width;
  if (widths.size >= MAX_CACHE_ENTRIES) widths.clear();
  widths.set(key, width);
  return width;
}
