/**
 * ElTable 的内容自适应列宽（渲染后测量真实 DOM）。
 *
 * FaTable 的列宽在渲染前按列配置测宽，但插槽/标签/按钮等渲染产物拿不到列配置；
 * 声明式 <ElTableColumn> 的表（评审汇总、合约目标、详情抽屉、AI 结果面板等）更是只有 DOM。
 * 因此所有 ElTable 挂载后都按真实文本校正一遍：
 *   - 表头与正文都参与，插槽/标签/日期格式化后的文字才算数
 *   - 只加宽不缩窄：有 width 的列抬高 width，其余列抬高 minWidth
 *   - 长文本封顶 AUTO_WIDTH_MAX 后仍正常换行，避免单列吞掉整张表
 *   - 单行且未溢出的单元格说明当前列宽已经排得下，直接跳过，不逐个文本节点测宽
 * 仅在表格 DOM 结构变化（换页、切列、弹层打开）后重算，行内文字编辑不会反复触发。
 * 依赖 Element Plus 暴露的 store / doLayout（2.x）；拿不到时直接跳过，不影响原布局。
 */
import type { App } from "vue";
import { measureTextWidth } from "@/utils/table/textMeasure";

/** 单列自适应上限：超过后视为长文本，允许换行 */
const AUTO_WIDTH_MAX = 480;
/** 测宽缓冲：字体栅格化、缩放与边框带来的误差 */
const CELL_BUFFER = 10;
/** 排序/筛选图标占位 */
const ICON_ALLOWANCE = 18;
const SKIP_LABELS = new Set(["操作"]);

interface TableColumnLike {
  id?: string;
  type?: string;
  label?: string;
  property?: string;
  width?: number | string;
  minWidth?: number | string;
  realWidth?: number | null;
  isColumnGroup?: boolean;
  sortable?: unknown;
  filterable?: unknown;
  showOverflowTooltip?: boolean;
}

interface ElTableInstance {
  $el?: HTMLElement;
  $options?: { name?: string };
  $?: {
    exposed?: {
      store?: { states?: { columns?: { value?: TableColumnLike[] } } };
      doLayout?: () => void;
    };
  };
}

const observers = new WeakMap<object, MutationObserver>();
const timers = new WeakMap<object, ReturnType<typeof setTimeout>>();
const frames = new WeakMap<object, number>();
const rounds = new WeakMap<object, number>();

/** 本轮测量内按父元素缓存字体串，避免每个文本节点都取一次计算样式 */
let parentFonts = new WeakMap<Element, string>();

function fontOf(element: HTMLElement): string {
  let font = parentFonts.get(element);
  if (!font) {
    const style = getComputedStyle(element);
    font = `${style.fontWeight} ${style.fontSize} ${style.fontFamily}`;
    parentFonts.set(element, font);
  }
  return font;
}

/** 单元格单行所需宽度：取可见文本节点的最大自然宽度，等宽内容用溢出宽度兜底；已排得下返回 0 */
function cellNaturalWidth(cell: HTMLElement): number {
  const style = getComputedStyle(cell);
  const paddingLeft = parseFloat(style.paddingLeft) || 0;
  const paddingRight = parseFloat(style.paddingRight) || 0;
  const padding = paddingLeft + paddingRight;
  // 单行且未溢出：当前列宽已经排得下，不必逐个文本节点测宽（两行文本必然超过 1.3 倍行高）
  const lineHeight = parseFloat(style.lineHeight) || (parseFloat(style.fontSize) || 13) * 1.5;
  const paddingY = (parseFloat(style.paddingTop) || 0) + (parseFloat(style.paddingBottom) || 0);
  if (
    cell.scrollWidth <= cell.clientWidth &&
    cell.offsetHeight <= lineHeight * 1.3 + paddingY + 2
  ) {
    return 0;
  }
  const available = cell.clientWidth - padding;
  let widest = 0;
  let wrapped = false;
  const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
  let node: Node | null;
  while ((node = walker.nextNode())) {
    const text = node.nodeValue?.trim();
    if (!text) continue;
    const parent = node.parentElement;
    if (!parent || parent.getClientRects().length === 0) continue;
    const width = measureTextWidth(text, fontOf(parent));
    widest = Math.max(widest, width);
    // 只有超过可用宽度才可能换行，这时才读 Range 矩形
    if (width > available + 1) {
      const range = document.createRange();
      range.selectNodeContents(node);
      const lines = new Set(
        [...range.getClientRects()]
          .filter((rect) => rect.width > 1 && rect.height > 1)
          .map((rect) => Math.round(rect.top))
      );
      if (lines.size > 1) wrapped = true;
    }
  }
  // 标签、按钮等不换行内容：内容比单元格宽时用 scrollWidth 补足
  if (cell.scrollWidth > cell.clientWidth + 1) {
    widest = Math.max(widest, cell.scrollWidth - paddingLeft);
  }
  // 已换行的单元格至少再补一个缓冲，确保下一轮排到单行
  return widest + padding + (wrapped ? CELL_BUFFER : 0);
}

/** 返回 true 表示本轮有列被加宽，需要重排后再测一轮 */
function fitTableWidths(table: ElTableInstance): boolean {
  const root = table.$el;
  const exposed = table.$?.exposed;
  const columns = exposed?.store?.states?.columns?.value;
  if (!root || !exposed?.doLayout || !columns?.length) return false;
  if (root.getBoundingClientRect().width === 0) return false;

  const headers = [...root.querySelectorAll<HTMLElement>("thead tr:last-child th.el-table__cell")];
  const rows = [...root.querySelectorAll<HTMLElement>("tbody tr.el-table__row")].slice(0, 30);
  let changed = false;
  parentFonts = new WeakMap();

  headers.forEach((th, index) => {
    const column = columns.find((item) => item?.id && th.classList.contains(item.id));
    if (!column || column.type !== "default" || column.isColumnGroup) return;
    if (SKIP_LABELS.has(column.label ?? "") || column.property === "operation") return;

    const current =
      Number(column.realWidth) || Number(column.width) || Number(column.minWidth) || 80;
    // 已到上限的列不可能再加宽，整列跳过测量
    if (current >= AUTO_WIDTH_MAX) return;

    const headerCell = th.querySelector<HTMLElement>(".cell") ?? th;
    const icon = column.sortable || column.filterable ? ICON_ALLOWANCE : 0;
    let need = cellNaturalWidth(headerCell) + icon;
    // tooltip 截断列的正文不参与：它们不靠加宽展示
    if (!column.showOverflowTooltip) {
      for (const row of rows) {
        const cell = row.children[index]?.querySelector<HTMLElement>(".cell");
        if (cell) need = Math.max(need, cellNaturalWidth(cell) + icon);
      }
    }
    need = Math.min(Math.ceil(need + CELL_BUFFER), AUTO_WIDTH_MAX);

    if (need <= current) return;
    if (Number(column.width) > 0) column.width = need;
    else column.minWidth = need;
    changed = true;
  });

  if (changed) exposed.doLayout();
  return changed;
}

function schedule(table: ElTableInstance) {
  const key = table as object;
  const timer = timers.get(key);
  if (timer) clearTimeout(timer);
  timers.set(
    key,
    setTimeout(() => {
      timers.delete(key);
      const changed = fitTableWidths(table);
      const round = (rounds.get(key) ?? 0) + 1;
      rounds.set(key, round);
      // 加宽后其它列会重新分配，再测一轮收敛；最多 3 轮
      if (changed && round < 3) {
        frames.set(
          key,
          requestAnimationFrame(() => {
            frames.delete(key);
            schedule(table);
          })
        );
      } else rounds.delete(key);
    }, 120)
  );
}

function observe(table: ElTableInstance) {
  const root = table.$el;
  if (!root) return;
  const observer = new MutationObserver(() => schedule(table));
  // 只监听结构变化（换页、切列、弹层渲染），文字编辑不触发
  observer.observe(root, { childList: true, subtree: true });
  observers.set(table as object, observer);
  schedule(table);
}

/** 注册到 ElTable 的 mounted / beforeUnmount，覆盖所有声明式表格 */
export function initTableAutoWidth(app: App): void {
  app.mixin({
    mounted(this: ElTableInstance) {
      if (this.$options?.name === "ElTable") observe(this);
    },
    beforeUnmount(this: ElTableInstance) {
      if (this.$options?.name !== "ElTable") return;
      const key = this as object;
      observers.get(key)?.disconnect();
      observers.delete(key);
      const timer = timers.get(key);
      if (timer) clearTimeout(timer);
      timers.delete(key);
      const frame = frames.get(key);
      if (frame) cancelAnimationFrame(frame);
      frames.delete(key);
      rounds.delete(key);
    },
  });
}
