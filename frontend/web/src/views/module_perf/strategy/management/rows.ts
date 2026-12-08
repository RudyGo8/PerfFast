/**
 * 策略管理表格的行转换、展示过滤与统计（纯函数）。
 *
 * - `lazy=true`：首屏两层树，一级策略作为懒节点（`hasChildren` 由后端 `child_count` 决定），
 *   二级策略在展开时按需加载；
 * - `lazy=false`：完整树（关键词搜索时使用），子节点全部来自 `children`。
 * 关键词与风险只做展示过滤；进度 / 风险 / 下属数量等业务口径全部来自后端。
 */
import type {
  PerfStrategyDeptRef,
  PerfStrategyIndexRef,
  PerfStrategyL1,
  PerfStrategyL2,
  PerfStrategyNode,
  PerfStrategyRiskStatus,
  PerfTrackingBrief,
} from "@/api/module_perf/strategy";

export type ManageLevel = "theme" | "l1" | "l2";
export type RiskFilter = PerfStrategyRiskStatus | "not_reported";

export interface ManageRow {
  key: string;
  id: number;
  level: ManageLevel;
  name: string;
  owner_name: string | null;
  dept_name: string | null;
  annual_target: string | null;
  measurement_dimension: string | null;
  index_id: number | null;
  index: PerfStrategyIndexRef | null;
  version: number | null;
  year: number | null;
  theme: string | null;
  overview: string | null;
  progress_percent: number | null;
  risk_status: PerfStrategyRiskStatus | null;
  status: string;
  reported: boolean | null;
  latest: PerfTrackingBrief | null;
  depts: PerfStrategyDeptRef[];
  children?: ManageRow[];
  hasChildren?: boolean;
  /** 下属二级策略数：懒加载取后端统计，完整树取实际子节点数 */
  childCount: number;
  record: PerfStrategyNode | PerfStrategyL1 | PerfStrategyL2;
}

const ownerName = (value?: string | null) => value || null;

export function toRow(node: PerfStrategyNode, lazy: boolean): ManageRow {
  const children = (node.children ?? []).map((item) => toL1Row(item, lazy));
  return {
    key: `theme:${node.id}`,
    id: node.id ?? 0,
    level: "theme",
    name: node.name,
    owner_name: ownerName(node.leader_name),
    dept_name: null,
    annual_target: null,
    measurement_dimension: null,
    index_id: null,
    index: null,
    version: null,
    year: node.year ?? null,
    theme: node.theme ?? null,
    overview: node.overview ?? null,
    progress_percent: node.progress_percent ?? null,
    risk_status: node.risk_status ?? null,
    status: node.status ?? "active",
    reported: (node.children ?? []).some((item) => item.latest_tracking),
    latest: null,
    depts: [],
    children,
    hasChildren: false,
    childCount: children.length,
    record: node,
  };
}

export function toL1Row(node: PerfStrategyL1, lazy: boolean): ManageRow {
  // 懒加载：一级策略作为懒节点（hasChildren 标记可展开），子节点由表格 load 回调提供
  const children = lazy ? undefined : (node.children ?? []).map((item) => toL2Row(item));
  const childCount = node.child_count ?? children?.length ?? 0;
  return {
    key: `l1:${node.id}`,
    id: node.id ?? 0,
    level: "l1",
    name: node.name,
    owner_name: ownerName(node.owner_name),
    dept_name: null,
    annual_target: node.annual_target ?? null,
    measurement_dimension: node.measurement_dimension ?? null,
    index_id: null,
    index: null,
    version: null,
    year: null,
    theme: null,
    overview: null,
    progress_percent: node.progress_percent ?? null,
    risk_status: node.risk_status ?? null,
    status: node.status ?? "active",
    reported: node.reported ?? null,
    latest: node.latest_tracking ?? null,
    depts: [],
    children,
    hasChildren: lazy && childCount > 0,
    childCount,
    record: node,
  };
}

export function toL2Row(node: PerfStrategyL2): ManageRow {
  const depts = node.depts ?? [];
  const hostNames = depts.filter((item) => item.relation === "host").map((item) => item.dept_name);
  return {
    key: `l2:${node.id}`,
    id: node.id ?? 0,
    level: "l2",
    name: node.name,
    owner_name: null,
    dept_name: hostNames.join("、") || node.dept_name || null,
    annual_target: node.annual_target ?? null,
    measurement_dimension: node.measurement_dimension ?? null,
    index_id: node.index_id ?? null,
    index: node.index ?? null,
    version: node.version ?? null,
    year: null,
    theme: null,
    overview: null,
    progress_percent: null,
    risk_status: null,
    status: node.status ?? "active",
    reported: null,
    latest: null,
    depts,
    hasChildren: false,
    childCount: 0,
    record: node,
  };
}

export function isReported(row: ManageRow): boolean {
  return row.reported ?? Boolean(row.latest);
}

/** 关键词与风险过滤：无条件时原样返回，避免无谓的重建与重渲染。 */
export function filterRows(list: ManageRow[], kw: string, riskStatus?: RiskFilter): ManageRow[] {
  if (!kw && !riskStatus) return list;
  const keep = (row: ManageRow, forced: boolean): ManageRow | null => {
    if (row.level === "l2") {
      return forced || !kw || row.name.toLowerCase().includes(kw) ? row : null;
    }
    const selfMatch = !kw || row.name.toLowerCase().includes(kw);
    const childForced = forced || selfMatch;
    const kept = (row.children ?? [])
      .map((child) => keep(child, childForced))
      .filter((child): child is ManageRow => child !== null);
    if (riskStatus) {
      const actual = isReported(row) ? row.risk_status : "not_reported";
      if (row.level === "l1" && actual !== riskStatus) return null;
      if (row.level === "theme" && actual !== riskStatus && kept.length === 0) {
        return null;
      }
    }
    if (!selfMatch && kept.length === 0) return null;
    // 懒加载的一级策略没有已加载的子节点：保持懒节点标记与后端统计的下属数量
    if (row.children === undefined) return row;
    return { ...row, children: kept, childCount: kept.length };
  };
  return list.map((row) => keep(row, false)).filter((row): row is ManageRow => row !== null);
}

/** 统计口径与当前展示一致：二级策略数取各一级策略的 childCount（懒加载时来自后端）。 */
export function countRows(list: ManageRow[]): { themes: number; l1: number; l2: number } {
  let l1 = 0;
  let l2 = 0;
  for (const row of list) {
    const children = row.children ?? [];
    l1 += children.length;
    for (const child of children) l2 += child.childCount;
  }
  return { themes: list.length, l1, l2 };
}
