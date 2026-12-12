/**
 * 策略管理三张主表（公司战略 / 一级策略 / 二级策略）的行转换、树导航与展示过滤（纯函数）。
 *
 * - `flattenTree` 把后端完整树摊平成三张表的行，编号、主将、承接部门、同步状态都取后端字段；
 * - 左侧树选中节点只过滤一级 / 二级策略表（点击战略看其一级策略，点击一级策略看其二级策略）；
 * - 关键词过滤只作用于展示，统计口径跟随当前可见行。
 */
import type { PerfStrategyL1, PerfStrategyL2, PerfStrategyNode } from "@/api/module_perf/strategy";

export type ManageLevel = "theme" | "l1" | "l2";

export interface ManageRow {
  key: string;
  id: number;
  level: ManageLevel;
  /** 战略 / 一级策略 / 二级策略编号 */
  code: string | null;
  name: string;
  /** 主将 */
  owner_name: string | null;
  /** 上级 ID（所属战略 / 上级一级策略） */
  parent_id: number | null;
  /** 上级名称 */
  parent_name: string | null;
  year: number | null;
  /** 指标编号（P3 指标库战略指标编码） */
  indicator_code: string | null;
  dept_name: string | null;
  annual_target: string | null;
  q1_target: string | null;
  q2_target: string | null;
  q3_target: string | null;
  q4_target: string | null;
  /** 已同步的经营合约周期编码 */
  synced_periods: string[];
  /** 下属数量：公司战略 → 一级策略数，一级策略 → 二级策略数 */
  child_count: number;
  status: string;
  record: PerfStrategyNode | PerfStrategyL1 | PerfStrategyL2;
}

export interface ManageTables {
  strategies: ManageRow[];
  level1: ManageRow[];
  level2: ManageRow[];
}

/** 左侧树选中节点：全部年度战略 / 某个战略 / 某个一级策略 */
export interface TreeSelection {
  type: "all" | "theme" | "l1";
  id: number | null;
}

export interface TreeNodeOption {
  key: string;
  label: string;
  level: "root" | ManageLevel;
  id: number | null;
  children?: TreeNodeOption[];
}

export interface ManageCounts {
  strategies: number;
  level1: number;
  level2: number;
  /** 已同步到上半年 / 下半年合约的二级策略数 */
  h1Synced: number;
  h2Synced: number;
}

const text = (value?: string | null) => value || null;

export function toStrategyRow(node: PerfStrategyNode): ManageRow {
  return {
    key: `theme:${node.id}`,
    id: node.id ?? 0,
    level: "theme",
    code: text(node.code),
    name: node.name,
    owner_name: text(node.leader_name),
    parent_id: null,
    parent_name: null,
    year: node.year ?? null,
    indicator_code: null,
    dept_name: null,
    annual_target: null,
    q1_target: null,
    q2_target: null,
    q3_target: null,
    q4_target: null,
    synced_periods: [],
    child_count: (node.children ?? []).length,
    status: node.status ?? "active",
    record: node,
  };
}

export function toL1Row(node: PerfStrategyL1, parent: PerfStrategyNode): ManageRow {
  return {
    key: `l1:${node.id}`,
    id: node.id ?? 0,
    level: "l1",
    code: text(node.code),
    name: node.name,
    owner_name: text(node.owner_name),
    parent_id: node.strategy_id,
    parent_name: parent.name,
    year: parent.year ?? null,
    indicator_code: null,
    dept_name: null,
    annual_target: text(node.annual_target),
    q1_target: text(node.q1_target),
    q2_target: text(node.q2_target),
    q3_target: text(node.q3_target),
    q4_target: text(node.q4_target),
    synced_periods: [],
    child_count: (node.children ?? []).length,
    status: node.status ?? "active",
    record: node,
  };
}

export function toL2Row(node: PerfStrategyL2, parent: PerfStrategyL1): ManageRow {
  const depts = node.depts ?? [];
  const names = (relation: "host" | "contract") =>
    depts.filter((item) => item.relation === relation).map((item) => item.dept_name);
  return {
    key: `l2:${node.id}`,
    id: node.id ?? 0,
    level: "l2",
    code: text(node.code),
    name: node.name,
    owner_name: null,
    parent_id: node.level1_id,
    parent_name: parent.name,
    year: null,
    indicator_code: text(node.index?.code),
    // 承接部门优先取结构化的承接关系，缺失时回落到展示快照
    dept_name: names("host").join("、") || names("contract").join("、") || text(node.dept_name),
    annual_target: text(node.annual_target),
    q1_target: text(node.q1_target),
    q2_target: text(node.q2_target),
    q3_target: text(node.q3_target),
    q4_target: text(node.q4_target),
    synced_periods: node.synced_periods ?? [],
    child_count: 0,
    status: node.status ?? "active",
    record: node,
  };
}

/** 完整战略树 → 三张主表的行 */
export function flattenTree(nodes: PerfStrategyNode[]): ManageTables {
  const tables: ManageTables = { strategies: [], level1: [], level2: [] };
  for (const node of nodes) {
    tables.strategies.push(toStrategyRow(node));
    for (const l1 of node.children ?? []) {
      tables.level1.push(toL1Row(l1, node));
      for (const l2 of l1.children ?? []) tables.level2.push(toL2Row(l2, l1));
    }
  }
  return tables;
}

/** 左侧树数据：全部年度战略 → 公司战略 → 一级策略 */
export function toTreeOptions(nodes: PerfStrategyNode[], rootLabel: string): TreeNodeOption[] {
  return [
    {
      key: "all",
      label: rootLabel,
      level: "root",
      id: null,
      children: nodes.map((node) => ({
        key: `theme:${node.id}`,
        label: node.name,
        level: "theme" as const,
        id: node.id ?? 0,
        children: (node.children ?? []).map((l1) => ({
          key: `l1:${l1.id}`,
          label: l1.name,
          level: "l1" as const,
          id: l1.id ?? 0,
        })),
      })),
    },
  ];
}

export function parseTreeKey(key: string): TreeSelection {
  const [type, rawId] = key.split(":");
  if (type === "theme" || type === "l1") return { type, id: Number(rawId) };
  return { type: "all", id: null };
}

/** 关键词过滤：编号 / 名称 / 主将 / 上级 / 承接部门 / 指标编号；无条件时原样返回同一数组 */
export function filterRows(rows: ManageRow[], keyword: string): ManageRow[] {
  const kw = keyword.trim().toLowerCase();
  if (!kw) return rows;
  return rows.filter((row) =>
    [row.code, row.name, row.owner_name, row.parent_name, row.dept_name, row.indicator_code].some(
      (value) => value?.toLowerCase().includes(kw)
    )
  );
}

/** 一级策略表：选中战略时只留其下属，选中一级策略时只留自身 */
export function scopeLevel1(rows: ManageRow[], selection: TreeSelection): ManageRow[] {
  if (selection.type === "theme") return rows.filter((row) => row.parent_id === selection.id);
  if (selection.type === "l1") return rows.filter((row) => row.id === selection.id);
  return rows;
}

/** 二级策略表：选中战略时留其全部一级策略的下属，选中一级策略时只留其下属 */
export function scopeLevel2(
  rows: ManageRow[],
  level1: ManageRow[],
  selection: TreeSelection
): ManageRow[] {
  if (selection.type === "l1") return rows.filter((row) => row.parent_id === selection.id);
  if (selection.type === "theme") {
    const l1Ids = new Set(
      level1.filter((row) => row.parent_id === selection.id).map((row) => row.id)
    );
    return rows.filter((row) => row.parent_id != null && l1Ids.has(row.parent_id));
  }
  return rows;
}

/** 统计口径与当前展示一致；同步进度按年度后缀（26H1 / 26H2）统计 */
export function countRows(tables: ManageTables, year: number | null): ManageCounts {
  const suffix = year == null ? "" : `${String(year).slice(-2)}H`;
  return {
    strategies: tables.strategies.length,
    level1: tables.level1.length,
    level2: tables.level2.length,
    h1Synced: tables.level2.filter((row) => row.synced_periods.includes(`${suffix}1`)).length,
    h2Synced: tables.level2.filter((row) => row.synced_periods.includes(`${suffix}2`)).length,
  };
}
